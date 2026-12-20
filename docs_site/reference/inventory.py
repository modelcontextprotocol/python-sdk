"""Read and write Sphinx `objects.inv` files, which documentation sites use to link to each other."""

import hashlib
import re
import zlib
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import urljoin

import httpx2

from docs_site.model import BuildError
from docs_site.reference.entries import Reference, url_of

_HEADER_LINES = 4
_PYTHON_OBJECT = re.compile(r"^(\S+) py:\S+ -?\d+ (\S+) ", re.MULTILINE)


def _parse(data: bytes, url: str) -> dict[str, str]:
    rows = zlib.decompress(data.split(b"\n", _HEADER_LINES)[-1]).decode()
    return {name: urljoin(url, location.replace("$", name)) for name, location in _PYTHON_OBJECT.findall(rows)}


def load_inventories(
    urls: Iterable[str], cache_dir: Path, transport: httpx2.BaseTransport | None = None
) -> dict[str, str]:
    """The URL of each Python name that the inventories list. Each inventory is downloaded once."""
    links: dict[str, str] = {}
    cache_dir.mkdir(parents=True, exist_ok=True)
    with httpx2.Client(transport=transport, follow_redirects=True, timeout=30) as http:
        for url in urls:
            cached = cache_dir / f"{hashlib.sha256(url.encode()).hexdigest()}.inv"
            try:
                data = cached.read_bytes() if cached.exists() else http.get(url).raise_for_status().content
                links |= _parse(data, url)
            except (httpx2.HTTPError, zlib.error) as error:
                raise BuildError(f"Could not load {url}: {error}") from error
            cached.write_bytes(data)
    return links


def write_inventory(reference: Reference, project: str) -> bytes:
    """An inventory that lists each object under every path it can be imported from."""
    rows = {path: f"py:module 1 {url_of(path)[1:]}#{path}" for path in reference.modules}

    paths = {member.path for module in reference.modules.values() for member in module.members.values()}
    paths.update(reference.entries)
    for cls in reference.classes:
        paths.update(f"{path}.{name}" for path in [cls.obj.path, *cls.import_paths] for name in cls.obj.all_members)
    for path in paths:
        if entry := reference.find(path):
            if entry.owner:
                role = "attribute" if entry.obj.is_attribute else "method"
            else:
                role = "data" if entry.obj.is_attribute else entry.obj.kind.value
            priority = 1 if path == entry.path else 2
            rows[path] = f"py:{role} {priority} {entry.url[1:]}"

    header = (
        "# Sphinx inventory version 2\n"
        f"# Project: {project}\n"
        "# Version: 0.0.0\n"
        "# The remainder of this file is compressed using zlib.\n"
    )
    return header.encode() + zlib.compress("".join(f"{path} {rows[path]} -\n" for path in sorted(rows)).encode())
