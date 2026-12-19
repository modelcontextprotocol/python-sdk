"""Sending files to upload targets and fetching them from download targets."""

from __future__ import annotations

import ipaddress
import secrets
import socket
import zlib
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

import anyio
import httpx2

from mcp.extensions.files.types import (
    DEFAULT_MIME_TYPE,
    DownloadTarget,
    FileInput,
    FileTransferError,
    InvalidTargetError,
    UploadForm,
    UploadTarget,
    base_name,
    is_loopback,
    is_media_type,
)

CHUNK_SIZE = 64 * 1024
_USER_AGENT = "mcp-python-sdk"
_TIMEOUT = httpx2.Timeout(30, read=60)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_GLOBAL_UNICAST = ipaddress.ip_network("2000::/3")


@dataclass(frozen=True, kw_only=True)
class TransferClient:
    """Sends requests to the targets that one MCP server chose, as far as its application allows them."""

    server_url: str | None
    authorization: Callable[[str], Awaitable[str | None]] | None
    allowed_origins: frozenset[str]
    only_allowed_origins: bool
    transport: httpx2.AsyncBaseTransport | None

    def resolve(self, target: UploadTarget | DownloadTarget) -> httpx2.URL:
        """Return the URL of a target.

        Raises:
            InvalidTargetError: The client may not send a request to this target.
        """
        if target.credentials == "include" and self.authorization is None:
            raise InvalidTargetError("the target asks for the credential of the MCP server, which is not configured")
        server_url = None if self.server_url is None else httpx2.URL(self.server_url)
        if target.path is not None:
            if server_url is None:
                raise InvalidTargetError("the target is on the MCP server, whose URL is not known without server_url")
            path, _, query = server_url.raw_path.decode("ascii").partition("?")
            raw_path = path.rstrip("/") + target.path + (f"?{query}" if query else "")
            url = server_url.copy_with(raw_path=raw_path.encode("ascii"), userinfo=b"", fragment=None)
            if url.scheme != "https" and not is_loopback(url) and origin(url) not in self.allowed_origins:
                raise InvalidTargetError("the target is on an http server that is not in allowed_origins")
            return url

        assert target.url is not None
        url = httpx2.URL(target.url).copy_with(fragment=None)
        allowed = origin(url) in self.allowed_origins
        if url.scheme != "https" and not (allowed and is_loopback(url)):
            raise InvalidTargetError("the URL is not https")
        if target.credentials == "include" and (server_url is None or origin(url) != origin(server_url)):
            raise InvalidTargetError("the target asks for the credential of the MCP server on another origin")
        if self.only_allowed_origins and not allowed:
            raise InvalidTargetError("the URL's origin is not in allowed_origins")
        return url

    async def upload(self, target: UploadTarget, file: FileInput, chunks: AsyncIterator[bytes]) -> None:
        """Send a file to a target. `chunks` must yield exactly `file.size` bytes, or raise.

        Raises:
            FileTransferError: The target did not respond with a `2xx` status.
        """
        headers = httpx2.Headers(target.headers, encoding="latin-1")
        prefix = suffix = b""
        if target.form is not None:
            boundary = secrets.token_hex(32)
            prefix, suffix = _form_parts(target.form, file, boundary)
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        headers["Content-Length"] = str(len(prefix) + file.size + len(suffix))

        async def content() -> AsyncGenerator[bytes]:
            yield prefix
            async for chunk in chunks:
                yield chunk
            yield suffix

        async with self._send(target.method, target, headers, content()) as response:
            if not response.is_success:
                raise FileTransferError(f"the target responded with HTTP status {response.status_code}")

    @asynccontextmanager
    async def download(self, target: DownloadTarget) -> AsyncGenerator[AsyncIterator[bytes]]:
        """Fetch a file. The iterator raises `FileTransferError` unless it yields `target.size` bytes."""
        headers = httpx2.Headers(target.headers, encoding="latin-1")
        # The file is wanted as it is. A target can still compress it.
        headers["Accept-Encoding"] = "identity"
        async with self._send("GET", target, headers, None) as response:
            if response.status_code != 200:
                raise FileTransferError(f"the target responded with HTTP status {response.status_code}")
            yield _limited(response, target.size)

    @asynccontextmanager
    async def _send(
        self,
        method: str,
        target: UploadTarget | DownloadTarget,
        headers: httpx2.Headers,
        content: AsyncIterator[bytes] | None,
    ) -> AsyncGenerator[httpx2.Response]:
        """Send one request. It carries no cookies, and a redirect is not followed.

        This uses the transport and not an `AsyncClient`, because a client logs the URL, which can be a secret.
        """
        url = self.resolve(target)
        if target.expires_at is not None and datetime.now(UTC) >= target.expires_at:
            raise FileTransferError("the target has expired")
        if target.credentials == "include" and self.authorization is not None and self.server_url is not None:
            # The application can have stored its tokens under the exact string.
            credential = await self.authorization(self.server_url)
            if credential is not None:
                headers["Authorization"] = credential
        headers.setdefault("User-Agent", _USER_AGENT)
        extensions = {"timeout": _TIMEOUT.as_dict()}
        request = httpx2.Request(method, url, headers=headers, content=content, extensions=extensions)
        try:
            async with self._connect(
                trusted=target.path is not None or origin(url) in self.allowed_origins
            ) as transport:
                response = await transport.handle_async_request(request)
                try:
                    yield response
                finally:
                    with anyio.CancelScope(shield=True), anyio.move_on_after(5):
                        await response.aclose()
        except httpx2.TransportError as exc:
            # Only the type: the message can contain the URL.
            raise FileTransferError(f"the connection to the target failed ({type(exc).__name__})") from None

    @asynccontextmanager
    async def _connect(self, *, trusted: bool) -> AsyncGenerator[httpx2.AsyncBaseTransport]:
        if self.transport is not None:
            yield self.transport
            return
        async with httpx2.AsyncHTTPTransport() as transport:
            yield transport if trusted else _PublicTransport(transport)


def origin(url: httpx2.URL) -> str:
    """Return `scheme://host:port`, always with the port."""
    port = url.port or {"http": 80, "https": 443}.get(url.scheme)
    return f"{url.scheme}://{url.raw_host.decode('ascii').lower()}:{port}"


def _is_public(address: str) -> bool:
    """Whether the IANA registries mark an IP address as globally reachable, and it is not multicast."""
    ip = ipaddress.ip_address(address.partition("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in _NAT64:
            # The network translates this to the IPv4 address in the last 32 bits.
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        elif ip not in _GLOBAL_UNICAST or ip.sixtofour is not None:
            return False
    return ip.is_global and not ip.is_multicast


async def _limited(response: httpx2.Response, size: int) -> AsyncGenerator[bytes]:
    received = 0
    async for chunk in _decoded(response):
        received += len(chunk)
        if received > size:
            raise FileTransferError("the file is larger than declared")
        yield chunk
    if received != size:
        raise FileTransferError("the file is smaller than declared")


async def _decoded(response: httpx2.Response) -> AsyncGenerator[bytes]:
    """Undo the `Content-Encoding` in pieces of limited size, because a few bytes can expand to gigabytes."""
    encoding = response.headers.get("content-encoding", "identity").strip().lower()
    if encoding == "identity":
        async for chunk in response.aiter_raw():
            yield chunk
        return
    if encoding not in ("gzip", "x-gzip"):
        raise FileTransferError("the target used a content encoding that is not supported")
    decoder = zlib.decompressobj(wbits=31)
    try:
        async for chunk in response.aiter_raw():
            piece = b""
            while chunk or (len(piece) == CHUNK_SIZE and not decoder.eof):
                if decoder.eof:
                    # A gzip file can consist of several members, one after the other.
                    decoder = zlib.decompressobj(wbits=31)
                piece = decoder.decompress(chunk, CHUNK_SIZE)
                yield piece
                chunk = decoder.unused_data or decoder.unconsumed_tail
    except zlib.error:
        raise FileTransferError("the target sent invalid gzip data") from None
    if not decoder.eof:
        raise FileTransferError("the target sent incomplete gzip data")


def _form_parts(form: UploadForm, file: FileInput, boundary: str) -> tuple[bytes, bytes]:
    """Return what goes before and after the file's bytes in a `multipart/form-data` body."""
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{field.name}"\r\n\r\n{field.value}\r\n'
        for field in form.fields
    ]
    filename = base_name(file.name).replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")
    content_type = file.mime_type if is_media_type(file.mime_type) else DEFAULT_MIME_TYPE
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{form.file_field}"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    )
    return "".join(parts).encode("utf-8", "replace"), f"\r\n--{boundary}--\r\n".encode()


class _PublicTransport(httpx2.AsyncBaseTransport):
    """Connects only to public addresses.

    It resolves the host itself and sends the request to an address that it checked, so a second DNS answer
    cannot change where the request goes. TLS still verifies the certificate for the host.
    """

    def __init__(self, transport: httpx2.AsyncBaseTransport) -> None:
        self._transport = transport

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        host = request.url.raw_host.decode("ascii")
        addresses = await _lookup(host, request.url.port or 443)
        if not all(_is_public(address) for address in addresses):
            raise InvalidTargetError("the URL's host has no public address, and its origin is not in allowed_origins")
        *others, last = addresses
        for address in others:
            try:
                return await self._send(request, host, address)
            except (httpx2.ConnectError, httpx2.ConnectTimeout):
                # Nothing was sent, so the next address can have the body.
                continue
        return await self._send(request, host, last)

    async def _send(self, request: httpx2.Request, host: str, address: str) -> httpx2.Response:
        pinned = httpx2.Request(
            request.method,
            request.url.copy_with(host=address),
            headers=request.headers,
            stream=request.stream,
            extensions={**request.extensions, "sni_hostname": host},
        )
        return await self._transport.handle_async_request(pinned)


async def _lookup(host: str, port: int) -> list[str]:
    try:
        found = await anyio.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise FileTransferError("the target's host was not found") from None
    return list(dict.fromkeys(entry[4][0] for entry in found))
