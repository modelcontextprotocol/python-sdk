"""Wire types and target rules for the file transfer extension (`io.modelcontextprotocol/files`).

Provisional: the extension is a draft, so this API may change in a 2.x minor release.

Shared by the server (`mcp.extensions.files.server`) and client (`mcp.extensions.files.client`) surfaces. They implement
https://github.com/modelcontextprotocol/experimental-ext-file-uploads/blob/de5d3fb/specification/draft/file-uploads.md.
"""

from __future__ import annotations

import base64
import ipaddress
import mimetypes
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal, TypeVar, cast

import httpx2
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    ValidationError,
    model_validator,
)
from pydantic.alias_generators import to_camel
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema

__all__ = [
    "DownloadTarget",
    "FileDigest",
    "FileInput",
    "FileInputDescriptor",
    "FileTransferError",
    "FormField",
    "InvalidTargetError",
    "UploadForm",
    "UploadTarget",
    "has_file_input",
]

EXTENSION_ID = "io.modelcontextprotocol/files"
"""The file transfer extension's identifier."""

X_MCP_FILE = "x-mcp-file"
"""The JSON Schema keyword that marks an object as a `FileInput`."""

DEFAULT_MIME_TYPE = "application/octet-stream"

_TOKEN = r"[!#$%&'*+.^_`|~0-9A-Za-z-]+"
_HEADER_NAME_RE = re.compile(_TOKEN)
_HEADER_VALUE_RE = re.compile(r"(?:[\x21-\x7e\x80-\xff](?:[\t \x21-\x7e\x80-\xff]*[\x21-\x7e\x80-\xff])?)?")
_PARAMETER = rf'{_TOKEN}=(?:{_TOKEN}|"(?:[^"\\\x00-\x08\x0a-\x1f\x7f]|\\[\t -~])*")'
# A parameter can be empty, as in `text/plain;`: https://www.rfc-editor.org/rfc/rfc9110#name-parameters
_MEDIA_TYPE_RE = re.compile(rf"{_TOKEN}/{_TOKEN}(?:[ \t]*;[ \t]*(?:{_PARAMETER})?)*")
_PATH_RE = re.compile(r"(?:/(?!\.{1,2}(?:/|\Z))[A-Za-z0-9\-_~.]+)+")
_URL_RE = re.compile(r"https?://(?P<authority>[A-Za-z0-9\-._~!$&'()*+,;=:@\[\]]+)(?:[/?#][!-\[\]-~]*)?", re.IGNORECASE)
_RFC3339_RE = re.compile(r"\d{4}-\d\d-\d\d[Tt]\d\d:\d\d:\d\d(?:\.\d+)?(?:[Zz]|[+-]\d\d:\d\d)")
_SHA256_RE = re.compile(r"[A-Za-z0-9_-]{43}")
_FORM_NAME_RE = re.compile(r'[^"\\\x00-\x1f\x7f-\x9f]+')

# https://fetch.spec.whatwg.org/#forbidden-request-header, plus `Authorization`.
_FORBIDDEN_HEADERS = frozenset(
    {
        "accept-charset",
        "accept-encoding",
        "access-control-request-headers",
        "access-control-request-method",
        "authorization",
        "connection",
        "content-length",
        "cookie",
        "cookie2",
        "date",
        "dnt",
        "expect",
        "host",
        "keep-alive",
        "origin",
        "referer",
        "set-cookie",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "via",
    }
)
_METHOD_OVERRIDE_HEADERS = frozenset({"x-http-method", "x-http-method-override", "x-method-override"})
_REWRITE_HEADERS = _METHOD_OVERRIDE_HEADERS | {"forwarded", "x-original-url", "x-rewrite-url"}
_FORM_CONTENT_HEADERS = frozenset(
    {"content-type", "content-encoding", "content-range", "content-digest", "repr-digest"}
)


class FileTransferError(Exception):
    """A file could not be transferred. The message never contains a target's URL or headers."""


class InvalidTargetError(FileTransferError):
    """A target breaks one of the extension's rules, so no request was sent to it."""


def _whole_number(value: Any) -> Any:
    # JSON has one number type, so `5.0` is an integer. A string or a boolean is not.
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("must be an integer")
    return value


def _check_sha256(value: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError("must be an unpadded base64url SHA-256")
    return value


def _rfc3339(value: Any) -> Any:
    if isinstance(value, str):
        if not _RFC3339_RE.fullmatch(value):
            raise ValueError("must be an RFC 3339 timestamp with a time zone")
        return datetime.fromisoformat(value.upper())
    return value


_Size = Annotated[int, BeforeValidator(_whole_number), Field(ge=0)]
_Timestamp = Annotated[AwareDatetime, BeforeValidator(_rfc3339)]


class _FilesModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, hide_input_in_errors=True)


class FileDigest(_FilesModel):
    """The SHA-256 of a file's bytes."""

    algorithm: Literal["sha-256"] = "sha-256"
    value: Annotated[str, AfterValidator(_check_sha256)]
    """The hash in base64url without padding."""

    @classmethod
    def from_hash(cls, sha256: bytes) -> FileDigest:
        """Create a digest from the 32 bytes of a SHA-256."""
        return cls(value=base64.urlsafe_b64encode(sha256).decode().rstrip("="))


class FileInput(_FilesModel):
    """A file argument of a tool.

    Annotate a tool's parameter with it, and read the bytes with `Files.read` or `Files.stream`.
    """

    id: Annotated[str, Field(min_length=1, max_length=128)]
    name: str | None = None
    """What the client calls the file. Never use it as a path."""
    mime_type: str
    """What the client says the file is."""
    size: _Size
    """The decoded size in bytes."""
    digest: FileDigest | None = None
    data: Annotated[str | None, Field(repr=False)] = None
    """The bytes in base64, if the client sent them in the call."""

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: GetCoreSchemaHandler) -> CoreSchema:
        """Drop the name under which the JSON schema would put this in `$defs`.

        `x-mcp-file` belongs on the argument's own schema, and not behind a `$ref`.
        """
        schema = handler.resolve_ref_schema(handler(source)).copy()
        schema.pop("ref", None)
        # Pydantic adds each parameter's annotations to these lists, so parameters must not share them.
        metadata = schema.get("metadata", {})
        schema["metadata"] = {key: [*item] if isinstance(item, list) else item for key, item in metadata.items()}
        return schema

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler) -> JsonSchemaValue:
        return {
            "type": "object",
            X_MCP_FILE: {},
            "properties": {
                "id": {"type": "string", "minLength": 1, "maxLength": 128},
                "name": {"type": "string"},
                "mimeType": {"type": "string"},
                "size": {"type": "integer", "minimum": 0},
                "digest": {
                    "type": "object",
                    "properties": {"algorithm": {"const": "sha-256"}, "value": {"type": "string"}},
                    "required": ["algorithm", "value"],
                },
                "data": {"type": "string"},
            },
            "required": ["id", "mimeType", "size"],
        }


@dataclass(frozen=True, kw_only=True)
class FileInputDescriptor:
    """Which files a parameter accepts, as in `Annotated[FileInput, FileInputDescriptor(accept=["image/*"])]`.

    It also works around `list[FileInput]` and `FileInput | None`.
    """

    accept: Sequence[str] = ()
    """Media types, such as `"application/pdf"` or `"image/*"`, and extensions, such as `".csv"`.

    The server compares them with the media type and the name that the client declared. It also checks that PDF,
    ZIP, gzip, GIF, JPEG and PNG files start the way that such files do. Check any other content in the tool.
    """
    max_size: int | None = None
    """The largest decoded size of the file in bytes."""
    require_digest: bool = False
    """Whether the client must send the SHA-256 of the file. The server checks it."""

    def __post_init__(self) -> None:
        if isinstance(self.accept, str):
            raise TypeError("accept takes a list of types")

    def __get_pydantic_json_schema__(self, core_schema: CoreSchema, handler: GetJsonSchemaHandler) -> JsonSchemaValue:
        descriptor: dict[str, Any] = {}
        if self.accept:
            descriptor["accept"] = list(self.accept)
        if self.max_size is not None:
            descriptor["maxSize"] = self.max_size
        schema = handler(core_schema)
        marked = list(_marked_schemas(schema))
        if not marked:
            raise TypeError("FileInputDescriptor describes a FileInput")
        for node in marked:
            node[X_MCP_FILE] = descriptor
            if self.require_digest:
                node["required"] = [*node["required"], "digest"]
        return schema

    def accepts(self, name: str | None, mime_type: str) -> bool:
        """Whether a file with this name and media type is of an accepted type."""
        media_type = essence(mime_type)
        for pattern in (entry.lower() for entry in self.accept):
            if pattern.startswith("."):
                if name is not None and name.lower().endswith(pattern):
                    return True
            elif pattern in (media_type, "*/*") or (pattern.endswith("/*") and media_type.startswith(pattern[:-1])):
                return True
        return not self.accept


def _marked_schemas(schema: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Yield the schemas of files that `schema` stands for, through unions and arrays."""
    if X_MCP_FILE in schema:
        yield schema
    items = [schema["items"]] if "items" in schema else []
    for branch in (*items, *schema.get("anyOf", ()), *schema.get("oneOf", ())):
        yield from _marked_schemas(branch)


class FormField(_FilesModel):
    """One field of an `UploadForm`."""

    name: str
    value: Annotated[str, Field(repr=False)]


class UploadForm(_FilesModel):
    """How to send a file as `multipart/form-data`."""

    fields: list[FormField]
    """Fields to send before the file, in order."""
    file_field: str
    """The name of the field that carries the file."""


class _Target(_FilesModel):
    url: Annotated[str | None, Field(repr=False)] = None
    """An absolute `https` URL."""
    path: Annotated[str | None, Field(repr=False)] = None
    """A path under the URL that the client sends MCP requests to."""
    headers: Annotated[dict[str, str] | None, Field(repr=False)] = None
    credentials: Literal["omit", "include"] = "omit"
    """With `"include"`, the client sends the `Authorization` header that it sends on MCP requests."""
    expires_at: _Timestamp | None = None
    """The latest time to start the transfer."""

    @model_validator(mode="after")
    def _one_address(self) -> _Target:
        if (self.url is None) == (self.path is None):
            raise ValueError("a target needs exactly one of url and path")
        return self

    def wire(self) -> dict[str, Any]:
        """Return the target as JSON values."""
        return self.model_dump(by_alias=True, mode="json", exclude_none=True)


class UploadTarget(_Target):
    """Where and how the client sends one file."""

    file_id: str
    """The `FileInput.id` of the file."""
    method: Literal["PUT", "POST"] = "PUT"
    form: UploadForm | None = None


class DownloadTarget(_Target):
    """Where and how the client fetches one file."""

    name: str | None = None
    mime_type: str
    size: _Size
    digest: FileDigest | None = None


_TargetT = TypeVar("_TargetT", UploadTarget, DownloadTarget)
_PROBLEMS = {"missing": "is missing", "extra_forbidden": "is not allowed"}


def parse_target(target_type: type[_TargetT], value: Any) -> _TargetT:
    """Validate a target from the wire against every rule that needs no knowledge of the connection.

    Raises:
        InvalidTargetError: The target breaks a rule.
    """
    cleaned = _without_nulls(value)
    if not isinstance(cleaned, dict):
        raise InvalidTargetError("the target is not an object")
    fields = cast(dict[str, Any], cleaned)
    if "credentials" not in fields:
        raise InvalidTargetError("the target's credentials is missing")
    try:
        target = target_type.model_validate(fields, strict=True, extra="forbid", by_name=False)
    except ValidationError as exc:
        error = exc.errors(include_url=False, include_input=False)[0]
        member = ".".join(str(part) for part in error["loc"])
        problem = _PROBLEMS.get(error["type"], "is not valid")
        raise InvalidTargetError(
            f"the target's {member} {problem}" if member else "the target needs exactly one of url and path"
        ) from None
    _check_address(target)
    _check_headers(target)
    if isinstance(target, UploadTarget) and target.form is not None:
        _check_form(target, target.form)
    return target


def _without_nulls(value: Any, *, in_headers: bool = False) -> Any:
    """Drop null members, which count as absent, and `_meta`, which clients ignore."""
    if isinstance(value, dict):
        members = cast(dict[str, Any], value)
        return {
            key: _without_nulls(item, in_headers=key == "headers")
            for key, item in members.items()
            if item is not None and (in_headers or key != "_meta")
        }
    if isinstance(value, list):
        return [_without_nulls(item) for item in cast(list[Any], value)]
    return value


def _check_address(target: UploadTarget | DownloadTarget) -> None:
    if target.path is not None:
        if not _PATH_RE.fullmatch(target.path):
            raise InvalidTargetError("the path is not valid")
        return
    assert target.url is not None
    address = _URL_RE.fullmatch(target.url)
    # `http` is refused later, unless the application allows the origin.
    if address is None:
        raise InvalidTargetError("the URL is not an absolute https URL")
    if "@" in address["authority"]:
        raise InvalidTargetError("the URL contains user information")
    try:
        port = httpx2.URL(target.url).port
    except httpx2.InvalidURL:
        raise InvalidTargetError("the URL is not valid") from None
    if port is not None and port > 65535:
        raise InvalidTargetError("the URL is not valid")


def _check_headers(target: UploadTarget | DownloadTarget) -> None:
    on_server = target.path is not None or target.credentials == "include"
    for name, value in (target.headers or {}).items():
        if not _HEADER_NAME_RE.fullmatch(name) or not _HEADER_VALUE_RE.fullmatch(value):
            raise InvalidTargetError("a header name or value is not valid")
        if _is_forbidden(name.lower(), value):
            raise InvalidTargetError(f"the header {name} is not allowed")
        if on_server and (name.lower() in _REWRITE_HEADERS or name.lower().startswith("x-forwarded-")):
            raise InvalidTargetError(f"the header {name} is not allowed on this target")


def _is_forbidden(name: str, value: str) -> bool:
    if name in _METHOD_OVERRIDE_HEADERS:
        return any(method.strip().upper() in ("CONNECT", "TRACE", "TRACK") for method in value.split(","))
    return name in _FORBIDDEN_HEADERS or name.startswith(("proxy-", "sec-"))


def _check_form(target: UploadTarget, form: UploadForm) -> None:
    if target.method != "POST":
        raise InvalidTargetError("a form needs the method POST")
    if any(name.lower() in _FORM_CONTENT_HEADERS for name in target.headers or {}):
        raise InvalidTargetError("a form target cannot describe the body in its headers")
    names = [field.name for field in form.fields]
    if not all(_FORM_NAME_RE.fullmatch(name) for name in [*names, form.file_field]):
        raise InvalidTargetError("a form field has a name that is not allowed")
    if form.file_field in names:
        raise InvalidTargetError("a form field has the name of the file's field")
    if any(char in field.value for field in form.fields for char in "\r\n\0"):
        raise InvalidTargetError("a form field has a value that is not allowed")


def is_loopback(url: httpx2.URL) -> bool:
    """Whether a URL can only lead to the machine that opens it."""
    try:
        return ipaddress.ip_address(url.host).is_loopback
    except ValueError:
        return url.host.lower() == "localhost"


def essence(mime_type: str) -> str:
    """Return a media type in lower case, without its parameters."""
    return mime_type.partition(";")[0].strip().lower()


def is_media_type(value: str) -> bool:
    """Whether `value` can be sent as a `Content-Type`."""
    return _MEDIA_TYPE_RE.fullmatch(value) is not None


def guess_mime_type(name: str | None) -> str:
    """Guess a file's media type from its name. The first call reads files of the operating system."""
    guess, compression = mimetypes.guess_type(name or "")
    if compression is not None:
        # The guess is the type of what is inside, as for `orders.csv.gz`.
        guess = {"gzip": "application/gzip"}.get(compression)
    return guess or DEFAULT_MIME_TYPE


def base_name(name: str | None) -> str:
    """Return the last part of a file name, or `"file"` if nothing usable is left."""
    base = re.split(r"[/\\]", name or "")[-1]
    return "file" if base in ("", ".", "..") else base


@dataclass(frozen=True)
class FileArgument:
    """An object in a tool call's arguments that the tool's schema marks with `x-mcp-file`."""

    value: dict[str, Any]
    descriptors: list[FileInputDescriptor]
    """One for each marked schema that describes the object, as in a union. The file has to fit one of them."""


def find_file_arguments(schema: Mapping[str, Any], arguments: Mapping[str, Any], *, limit: int) -> list[FileArgument]:
    """Return the file arguments in `arguments`, each object once, in document order. Stop after `limit`."""
    found: dict[int, FileArgument] = {}
    visited: set[tuple[int, int, bool]] = set()
    path: list[Iterator[tuple[Any, Any, bool]]] = [iter([(schema, arguments, False)])]
    while path and len(found) < limit:
        step = next(path[-1], None)
        if step is None:
            path.pop()
            continue
        node, value, in_union = step
        # Visiting each pair once keeps this fast also for a recursive schema.
        visit = (id(node), id(value), in_union)
        if visit in visited:
            continue
        visited.add(visit)
        if X_MCP_FILE not in node:
            nested = _subschemas(schema, node, value, in_union)
            path.append(it for it in nested if isinstance(it[0], Mapping) and isinstance(it[1], dict | list))
        elif isinstance(value, dict):
            file = cast(dict[str, Any], value)
            if not in_union or _is_complete(file):
                found.setdefault(id(file), FileArgument(file, [])).descriptors.append(_read_descriptor(node))
    return list(found.values())


def _is_complete(value: dict[str, Any]) -> bool:
    """Whether an object has what a `FileInput` needs. Otherwise it can belong to another branch of a union."""
    return {"id", "size"} <= value.keys() and ("mimeType" in value or "mime_type" in value)


def _subschemas(
    root: Mapping[str, Any], node: Mapping[str, Any], value: dict[str, Any] | list[Any], in_union: bool
) -> Iterator[tuple[Any, Any, bool]]:
    """Yield the schemas inside `node` with what they describe: `value` itself, or an item of it."""
    if isinstance(ref := node.get("$ref"), str):
        yield _resolve(root, ref), value, in_union
    for keyword in ("allOf", "anyOf", "oneOf"):
        for branch in node.get(keyword, ()):
            yield branch, value, in_union or keyword != "allOf"
    if isinstance(value, dict):
        properties = node.get("properties", {})
        for key, item in value.items():
            yield properties.get(key, node.get("additionalProperties")), item, False
    else:
        prefix = node.get("prefixItems", [])
        for index, item in enumerate(value):
            yield prefix[index] if index < len(prefix) else node.get("items"), item, False


def _read_descriptor(schema: Mapping[str, Any]) -> FileInputDescriptor:
    """Return what a marked schema says about accepted files. Members of the wrong type are ignored."""
    raw = schema.get(X_MCP_FILE)
    members = cast(Mapping[str, Any], raw if isinstance(raw, Mapping) else {})
    accept, max_size = members.get("accept"), members.get("maxSize")
    return FileInputDescriptor(
        accept=[entry for entry in cast(list[Any], accept) if isinstance(entry, str)]
        if isinstance(accept, list)
        else (),
        # JSON has one number type, so `150e6` is a limit too.
        max_size=int(max_size) if isinstance(max_size, int | float) else None,
        require_digest="digest" in schema.get("required", ()),
    )


def _resolve(root: Mapping[str, Any], ref: str) -> Any:
    """Follow a `$ref` inside the document, such as `#/$defs/Attachment`."""
    document, *path = ref.split("/")
    node: Any = root if document == "#" else None
    for part in path:
        key = part.replace("~1", "/").replace("~0", "~")
        node = cast(Mapping[str, Any], node).get(key) if isinstance(node, Mapping) else None
    return node


def has_file_input(input_schema: Any) -> bool:
    """Whether a tool's input schema has a file argument.

    Don't show such a tool to a model as it is: the model cannot write a `FileInput`.
    """
    if isinstance(input_schema, Mapping):
        node = cast(Mapping[str, Any], input_schema)
        return X_MCP_FILE in node or any(has_file_input(item) for item in node.values())
    return isinstance(input_schema, list) and any(has_file_input(item) for item in cast(list[Any], input_schema))
