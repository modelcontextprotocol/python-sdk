"""A development server that rebuilds the site and reloads the browser when a file changes."""

import mimetypes
import threading
import traceback
from collections.abc import Callable
from contextlib import suppress
from html import escape
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response
from starlette.routing import Route

from docs_site.build import NOT_FOUND, Builder, file_at
from docs_site.config import CONFIG_FILE
from docs_site.model import BuildError

_SDK_FILES = ["src/**/*.py", CONFIG_FILE]
_PAGE_FILES = ["docs/**/*.*", "docs_src/**/*.py", "i18n/**/*.*", "docs_site/assets/**/*.*", "docs_site/**/*.html"]

# Python's built-in table. The module-level one includes the Windows registry, which can map `.js` to plain text.
_MIME_TYPES = mimetypes.MimeTypes()

_RELOAD_SCRIPT = """<script>
  const reloadTimer = setInterval(async () => {
    if ((await (await fetch("/_version")).text()) === "%s") return;
    clearInterval(reloadTimer);
    location.reload();
  }, 500);
</script>"""


class DevServer:
    """Each open page polls `/_version` and reloads when it changes. The reload is what starts the build."""

    def __init__(self, root: Path, new_builder: Callable[[], Builder]) -> None:
        self.app = Starlette(routes=[Route("/_version", self._get_version), Route("/{path:path}", self._get_file)])
        self._root = root
        self._new_builder = new_builder
        self._lock = threading.Lock()
        self._builder: tuple[str, Builder] | None = None
        self._site: tuple[str, dict[str, bytes]] | None = None

    def _version(self, *patterns: str) -> str:
        paths = (path for pattern in patterns for path in self._root.glob(pattern) if not path.name.startswith("."))
        stats: set[tuple[Path, int, int]] = set()
        for path in paths:
            with suppress(FileNotFoundError):  # An editor or git can remove a file during the scan.
                stat = path.lstat()
                stats.add((path, stat.st_mtime_ns, stat.st_size))
        return str(hash(frozenset(stats)))

    def _files(self, version: str) -> dict[str, bytes]:
        with self._lock:
            if self._site is None or self._site[0] != version:
                sdk_version = self._version(*_SDK_FILES)
                if self._builder is None or self._builder[0] != sdk_version:
                    self._builder = sdk_version, self._new_builder()
                self._site = version, self._builder[1].build()
            return self._site[1]

    def _get_version(self, request: Request) -> Response:
        return Response(self._version(*_SDK_FILES, *_PAGE_FILES))

    def _get_file(self, request: Request) -> Response:
        version = self._version(*_SDK_FILES, *_PAGE_FILES)
        script = _RELOAD_SCRIPT % version
        try:
            files = self._files(version)
        except Exception as exc:  # An example can raise anything, and the page must still reload after the fix.
            message = str(exc) if isinstance(exc, BuildError) else traceback.format_exc()
            return HTMLResponse(f'<link rel="icon" href="data:,"><pre>{escape(message)}</pre>{script}', 500)

        file = file_at(request.url.path)
        if file_at(f"{file}/") in files:
            return RedirectResponse(f"{file}/")
        if file not in files:
            return HTMLResponse(files[NOT_FOUND.url].decode() + script, 404)
        if file.endswith(".html"):
            return HTMLResponse(files[file].decode() + script)
        return Response(files[file], media_type=_MIME_TYPES.guess_type(file)[0] or "text/plain")
