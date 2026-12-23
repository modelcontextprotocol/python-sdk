"""Convert between source paths and URLs, and check the links of the built site."""

import posixpath
import re
from collections.abc import Collection, Iterator, Mapping
from functools import cache
from html import unescape
from urllib.parse import unquote, urlsplit

_TAG = re.compile(r"<[a-z][^>]*>")
_SITE_URL = re.compile(r'(\s(?:href|src|data-root)=")(/(?!/)[^"#?]*)')
_LINK = re.compile(r'<[a-z][^>]*?\s(?:href|src)="((?:/(?!/)|#)[^"]*)"')
_ID = re.compile(r'<[a-z][^>]*?\sid="([^"]+)"')


def page_url(source: str) -> str:
    """The English URL of a page under `docs/`: `servers/tools.md` is `/servers/tools/`."""
    return f"/{source}".removesuffix(".md").removesuffix("/index") + "/"


def resolve(href: str, source: str, prefix: str = "") -> str:
    """The URL of a link written in the page `source`, on the site of the language with this `prefix`."""
    if href.startswith(("/", "#")) or urlsplit(href).scheme:
        return href
    target, mark, anchor = href.partition("#")
    path = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
    if not path.endswith(".md"):
        return f"/{path}{mark}{anchor}"
    # The API reference exists only in English.
    return ("" if path.startswith("api/") else prefix) + page_url(path) + mark + anchor


@cache
def relative(url: str, base: str) -> str:
    """`url` as a link from the page at `base`."""
    if not url.startswith("/"):
        return url
    path, mark, anchor = url.partition("#")
    return posixpath.relpath(path, base) + ("/" if path.endswith("/") else "") + mark + anchor


def make_relative(html: str, base: str) -> str:
    """Make the URLs in a page relative, so that the same files work at `/` and at `/v2/`."""
    return _TAG.sub(lambda tag: _SITE_URL.sub(lambda url: url[1] + relative(url[2], base), tag[0]), html)


def broken_links(pages: Mapping[str, str], files: Collection[str]) -> Iterator[tuple[str, str]]:
    """Yield the page URL and the link, for each link to a page, anchor or file that does not exist."""
    ids = {url: {"", *map(unescape, _ID.findall(html))} for url, html in pages.items()}
    for url, html in pages.items():
        for link in dict.fromkeys(_LINK.findall(html)):
            parts = urlsplit(unescape(link))
            path = unquote(parts.path) or url
            if path not in files and unquote(parts.fragment) not in ids.get(path, ()):
                yield url, link
