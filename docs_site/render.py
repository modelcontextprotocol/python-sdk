"""Convert Markdown to the HTML of an article."""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from bs4 import BeautifulSoup, Tag
from markupsafe import Markup

from docs_site.config import Guide, Language
from docs_site.highlight import highlight
from docs_site.links import page_url, resolve
from docs_site.model import BuildError, Heading, Page, Symbol
from docs_site.syntax import INCLUDE, Fence, Parser, expand_includes
from docs_site.theme import Templates, icon

_FENCE = re.compile(r'<div data-fence="(\d+)"></div>')
_ANNOTATION = re.compile(r'<span class="c"># \((\d+)\)!</span>')
_CAPTION = re.compile(r"(?P<title>(?:Before|After) \((?P<version>v\d)\)[^:]{0,60}):")
_ADMONITION_ICONS = {"check": "check", "danger": "warning", "tip": "tip", "warning": "warning"}
# What is left in the text when the parser does not understand an include, a code block or a reference link.
_UNPARSED = re.compile(r"--8<--|```|\]\[[\w.-]*\]")


def parse_html(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def _line_numbers(hl_lines: str) -> set[int]:
    """Parse `1 4-6`."""
    ranges = re.findall(r"(\d+)(?:-(\d+))?", hl_lines)
    return {number for first, last in ranges for number in range(int(first), int(last or first) + 1)}


def _resolve_links(soup: Tag, source: str, language: Language) -> None:
    for attribute in ("href", "src"):
        for tag in soup.select(f"[{attribute}]"):
            tag[attribute] = resolve(str(tag[attribute]), source, language.prefix)


def _link_headings(soup: BeautifulSoup) -> list[Heading]:
    """Make each heading a link to itself, and return the `##` and `###` headings for the table of contents."""
    headings: list[Heading] = []
    for tag in soup.select("h2[id], h3[id], h4[id]"):
        headings.append(Heading(int(tag.name[1]), str(tag["id"]), tag.get_text()))
        if not tag.a:
            link = soup.new_tag("a", attrs={"class": "anchor", "href": f"#{tag['id']}"})
            link.extend(list(tag.contents))
            tag.append(link)
    return [heading for heading in headings if heading.level < 4]


def _mark_lead_and_recap(soup: Tag) -> None:
    """Mark a short opening paragraph and the list under "Recap", which the stylesheet emphasizes."""
    first = soup.find(["p", "h2"], recursive=False)
    if first and first.name == "p" and len(first.get_text()) < 240:
        first["class"] = "lead"
    for recap in soup.select("h2#recap + ul"):
        recap["class"] = "recap"


@dataclass(frozen=True)
class Renderer:
    root: Path
    source_url: str
    templates: Templates
    find_symbols: Callable[[str], Sequence[tuple[int, int, Symbol]]]
    list_results: Callable[[Path], Mapping[str, str]]
    parser: Parser

    def guide(self, guide: Guide, markdown: str, language: Language) -> Page:
        """Render a guide, in English or translated, for the site of `language`."""
        soup = parse_html(self.parser.convert(markdown))
        for text in soup.find_all(string=_UNPARSED):
            if not text.find_parent("code"):
                raise BuildError(f"cannot parse {text.strip()!r}")
        if (title := soup.h1) is None:
            raise BuildError("the page needs a `#` heading")
        title.extract()
        _resolve_links(soup, guide.page, language)
        headings = _link_headings(soup)
        _mark_lead_and_recap(soup)
        opening = " ".join(paragraph.get_text() for paragraph in soup.find_all("p", recursive=False, limit=2))
        symbols = {symbol for fence in self.parser.fences for _, _, symbol in self._symbols(fence, guide)}
        return Page(
            url=language.prefix + page_url(guide.page),
            title=title.get_text(),
            title_id=str(title.get("id", "")),
            html=self._html(soup, guide),
            markdown=expand_includes(markdown, self.root, name_files=True),
            headings=headings,
            description=opening,
            source=guide.page,
            symbols=sorted((s for s in symbols if s.kind != "module"), key=lambda s: (s.name, s.path)),
        )

    def with_notice(self, page: Page, markdown: str, language: Language) -> Page:
        """Start a page with the notice that says whether it is translated."""
        soup = parse_html(self.parser.convert(markdown))
        _resolve_links(soup, page.source, language)
        for tag in soup.find_all(recursive=False):
            tag.attrs.update({"lang": language.hreflang, "data-notice": "", "data-nosearch": ""})
        return replace(page, html=self._html(soup, None) + page.html)

    def docstring(self, markdown: str) -> str:
        return self._html(parse_html(self.parser.convert(markdown)), None)

    def _symbols(self, fence: Fence, guide: Guide | None) -> Sequence[tuple[int, int, Symbol]]:
        if not guide or fence.language != "python" or (guide.shows_other_apis and not INCLUDE.fullmatch(fence.code)):
            return ()
        return self.find_symbols(expand_includes(fence.code, self.root))

    def code_block(self, fence: Fence, guide: Guide | None, version: str = "") -> Markup:
        """Highlight a code block. In a guide, link its SDK names, and with `run_examples` show its list results."""
        if fence.language == "mermaid":
            return self.templates.component("diagram", source=fence.code)
        links = [(start, end, symbol.url, symbol.path) for start, end, symbol in self._symbols(fence, guide)]
        code = highlight(expand_includes(fence.code, self.root), fence.language, links, _line_numbers(fence.hl_lines))
        file = include["path"] if (include := INCLUDE.fullmatch(fence.code)) else ""
        runs = guide and guide.run_examples and file.endswith(".py")
        return self.templates.component(
            "code_block",
            fence=fence,
            code=Markup(_ANNOTATION.sub(r'<span class="note-ref" data-n="\1"></span>', str(code))),
            version=version,
            source_url=file and f"{self.source_url}/{file}",
            results=self.list_results(self.root / file) if runs else {},
        )

    def _code_block_at(self, slot: Tag, guide: Guide | None) -> Markup:
        """Render a code block, with a "Before (v1):" paragraph above it as its title."""
        fence, version = self.parser.fences[int(str(slot["data-fence"]))], ""
        above, below = slot.find_previous_sibling(), slot.find_next_sibling()
        if above and not fence.title and (caption := _CAPTION.fullmatch(above.get_text())):
            fence, version = replace(fence, title=caption["title"]), caption["version"]
            above.decompose()
        block = self.code_block(fence, guide, version)
        if below and below.name == "ol" and 'class="note-ref"' in block:
            below["class"] = "code-notes"
        return block

    def _html(self, soup: BeautifulSoup, guide: Guide | None) -> str:
        """Replace the parser's HTML with the site's components."""
        for box in soup.select("div.admonition"):
            box["role"] = "note"
            kind = box.get_attribute_list("class")[-1]
            for title in box.select(":scope > .admonition-title"):
                if title.string == kind.capitalize():
                    title.string = self.templates.translate(kind.capitalize())
                title.insert(0, parse_html(icon(_ADMONITION_ICONS.get(kind, "info"))))
        for table in soup.select("table"):
            table.wrap(soup.new_tag("div", attrs={"class": "table", "tabindex": "0"}))
        for cell in soup.select("th:empty"):
            cell.name = "td"
        for number, tabs in enumerate(soup.select(".tabbed-set"), 1):
            labels = [label.get_text() for label in tabs.select(".tabbed-labels > label")]
            panels = [Markup(panel.decode_contents()) for panel in tabs.select(".tabbed-block")]
            tabs.replace_with(parse_html(self.templates.component("tabs", number=number, labels=labels, panels=panels)))
        # Highlighted code has many elements, so it is faster to insert it as text than to parse it.
        blocks = {str(slot["data-fence"]): self._code_block_at(slot, guide) for slot in soup.select("[data-fence]")}
        return _FENCE.sub(lambda match: blocks[match[1]], soup.decode())
