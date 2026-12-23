"""The parts of a reference page. `pages.py` arranges them and `render.py` renders them."""

from collections.abc import Sequence
from dataclasses import dataclass

import griffe

from docs_site.model import Heading, Link
from docs_site.reference.entries import Entry
from docs_site.reference.signatures import Code


@dataclass(frozen=True)
class Intro:
    """The top of the landing page."""

    text: str
    cards: Sequence[tuple[Link, str, str]]
    """A link, description and import line for each main class."""


@dataclass(frozen=True)
class Header:
    """The line under the title of a module or class."""

    path: str
    kind: str
    obj: griffe.Object
    bases: Sequence[Code] = ()


@dataclass(frozen=True)
class Prose:
    markdown: str
    scope: griffe.Object
    """The object whose docstring this is from. Names in the text are looked up in its module."""
    label: str = ""
    is_deprecation: bool = False


@dataclass(frozen=True)
class Signature:
    code: Code


@dataclass(frozen=True)
class Row:
    name: str
    annotation: Code
    description: Prose
    default: str = ""
    required: bool = False
    id: str = ""


@dataclass(frozen=True)
class Rows:
    """A list of parameters, fields or exceptions."""

    rows: Sequence[Row]
    label: str = ""


@dataclass(frozen=True)
class IndexItem:
    label: str
    url: str
    obj: griffe.Object
    ids: Sequence[str] = ()


@dataclass(frozen=True)
class Index:
    """A list of links, each with the first sentence of its docstring."""

    items: Sequence[IndexItem]
    collapsed_under: str = ""


@dataclass(frozen=True)
class Guides:
    """The guides whose examples use a name."""

    links: Sequence[Link]
    collapsed: Sequence[Link]


@dataclass(frozen=True)
class Member:
    """A function, method or attribute."""

    entry: Entry
    title: str
    tags: Sequence[str]
    blocks: Sequence["Block"]


Block = Intro | Header | Heading | Prose | Signature | Rows | Index | Guides | Member
