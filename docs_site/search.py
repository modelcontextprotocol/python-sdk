"""Build the search indexes. The scripts in `assets/js/search` split them into words and rank the results."""

import re
import textwrap
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from html.parser import HTMLParser

from docs_site.model import Link, Page, Symbol

_HEADINGS = {"h2", "h3", "h4"}
_INLINE = {"a", "abbr", "b", "code", "em", "i", "mark", "span", "strong"}
_VOID = {"br", "col", "hr", "img", "input", "source", "wbr"}


class _Sections(HTMLParser):
    """Split an article at its headings into `anchor`, `heading`, `prose` and `code`."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.sections = [defaultdict[str, str](str)]
        self._fields = ["prose"]  # The field that the text of each open element goes to.
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _INLINE:
            self.handle_data(" ")
        if tag in _VOID:
            return
        attributes, field = dict(attrs), self._fields[-1]
        if field == "ignored" or "data-nosearch" in attributes:
            field = "ignored"
        elif tag in _HEADINGS and (anchor := attributes.get("id")):
            self.sections.append(defaultdict(str, anchor=anchor))
            field = "heading"
        elif tag == "pre":
            field = "code"
        self._fields.append(field)

    def handle_endtag(self, tag: str) -> None:
        if tag not in _INLINE or self._fields[-1] == "code":
            self.handle_data(" ")
        if tag not in _VOID:
            self._fields.pop()

    def handle_data(self, data: str) -> None:
        self.sections[-1][self._fields[-1]] += data


def guide_index(pages: Iterable[Page]) -> list[object]:
    """One row per page: URL, title, tab, sections and sidebar label."""
    rows: list[object] = []
    for page in pages:
        sections = [
            [
                section["anchor"],
                " ".join(section["heading"].split()),
                " ".join(section["prose"].split()),
                " ".join(dict.fromkeys(re.findall(r"\w{3,}", section["code"]))),
            ]
            for section in _Sections(page.html).sections
        ]
        rows.append([page.url, page.title, page.section, sections, page.label])
    return rows


def api_index(symbols: Iterable[Symbol], used_in: Mapping[str, Sequence[Link]]) -> list[object]:
    """One row per symbol: name, kind, URL, the module to import it from, summary and how many guides use it."""
    rows: list[object] = []
    for symbol in symbols:
        imported = re.match(r"from (\S+) import", symbol.import_line)
        module = imported[1] if imported else symbol.path.removesuffix(symbol.name).rstrip(".")
        summary = textwrap.shorten(symbol.summary, 160, placeholder="…")
        rows.append([symbol.name, symbol.kind, symbol.url, module, summary, len(used_in.get(symbol.path, ()))])
    return rows
