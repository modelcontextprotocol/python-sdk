"""The data that the build passes to the templates.

Every URL here starts at the site root (`/servers/tools/`). It is made relative when the page is written.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field


class BuildError(Exception):
    """A problem in the docs or their configuration. The command line prints it without a traceback."""


@dataclass(frozen=True)
class Link:
    label: str
    url: str


@dataclass(frozen=True)
class NavGroup:
    """A list of links in the sidebar."""

    label: str
    links: Sequence[Link]


@dataclass(frozen=True)
class NavSection:
    """A tab in the header, and the sidebar of its pages."""

    label: str
    url: str
    groups: Sequence[NavGroup] = ()


@dataclass(frozen=True)
class Heading:
    level: int
    id: str
    text: str


@dataclass(frozen=True)
class Symbol:
    """A name in the API reference."""

    path: str
    name: str
    """The name without its module, such as `MCPServer.tool`."""
    kind: str
    url: str
    signature: str = ""
    summary: str = ""
    import_line: str = ""


@dataclass(frozen=True, kw_only=True)
class Page:
    url: str
    title: str
    title_id: str = ""
    html: str = ""
    """The article, without its `<h1>`."""
    markdown: str = ""
    """The article as Markdown, published beside the HTML as `index.md`."""
    headings: Sequence[Heading] = ()

    search_title: str = ""
    """The title for search engines, if it differs from `title`."""
    description: str = ""
    noindex: bool = False

    section: str = ""
    label: str = ""
    nav: Sequence[NavGroup] = ()
    crumbs: Sequence[Link] = ()

    source: str = ""
    """The path of a guide under `docs/`."""
    in_english: bool = False
    """Whether a translated site shows this guide in English, because it has no translation."""
    symbols: Sequence[Symbol] = ()
    """The SDK names that the examples use."""
    moved: Mapping[str, str] = field(default_factory=dict[str, str])
    """Anchors on this page that forward to another URL."""
