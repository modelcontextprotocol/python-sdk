"""Render the blocks of a reference page as HTML and as Markdown."""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from textwrap import indent

import griffe
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup, escape

from docs_site.highlight import CodeLink, highlight
from docs_site.model import BuildError, Heading
from docs_site.reference import docstrings
from docs_site.reference.blocks import Block, Guides, Header, Index, Intro, Member, Prose, Row, Rows, Signature
from docs_site.reference.entries import Reference, url_of
from docs_site.reference.signatures import Code, plain

# The first alternatives match the text to leave unchanged.
_CROSS_REFERENCE = re.compile(r"```.*?```|`[^`]*`|\[([^\[\]]+)\]\[([\w.]*)\]", re.DOTALL)
_CLASS_NAME = re.compile(r"<pre\b.*?</pre>|<a\b.*?</a>|<code[^>]*>([A-Z][\w.]+)</code>", re.DOTALL)


def _wrappable(name: str) -> Markup:
    """Let a long identifier wrap between its words."""
    return Markup("<wbr>").join(re.split(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z][._])(?=[A-Za-z])", name))


def _code_spans(text: str) -> Markup:
    return Markup(re.sub(r"`([^`]+)`", r"<code>\1</code>", str(escape(text))))


def _block_name(block: Block) -> str:
    return type(block).__name__


_templates = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)
_templates.filters.update(
    block_name=_block_name,
    code_spans=_code_spans,
    deprecation=docstrings.deprecation,
    plain=plain,
    summary=docstrings.summary,
    wrappable=_wrappable,
)


@dataclass(frozen=True)
class Renderer:
    reference: Reference
    markdown_to_html: Callable[[str], str]
    external: Mapping[str, str]
    site_url: str
    source_url: str
    page_url: str = ""

    def html(self, blocks: Sequence[Block]) -> str:
        return _templates.get_template("page.html").render(blocks=blocks, renderer=self)

    def markdown(self, title: str, blocks: Sequence[Block]) -> str:
        paragraphs = [f"# {title}", *(paragraph for block in blocks for paragraph in self._paragraphs(block))]
        return "\n\n".join(filter(None, paragraphs)) + "\n"

    def _paragraphs(self, block: Block) -> list[str]:
        match block:
            case Intro(text, cards):
                return [text, "\n".join(self._list_item(link.label, link.url, about) for link, about, _ in cards)]
            case Header(bases=bases):
                return ["Inherits from " + ", ".join(f"`{plain(base)}`" for base in bases)] if bases else []
            case Heading(text=text):
                return [f"## {text}"]
            case Prose(label=label):
                return [label and f"**{label}**", self._prose_markdown(block, self.site_url)]
            case Signature(code):
                return [f"```python\n{plain(code)}\n```"]
            case Rows(rows, label):
                return [label and f"**{label}**", "\n".join(self._row(row) for row in rows)]
            case Index(items):
                return [
                    "\n".join(self._list_item(item.label, item.url, docstrings.summary(item.obj)) for item in items)
                ]
            case Guides():
                links = [*block.links, *block.collapsed]
                return ["Used in these guides: " + ", ".join(f"[{to.label}]({self.site_url}{to.url})" for to in links)]
            case Member(entry, blocks=blocks):
                return [f"### {entry.qualified_name}", *(text for child in blocks for text in self._paragraphs(child))]

    def _list_item(self, label: str, url: str, description: str) -> str:
        return f"- [`{label}`]({self.site_url}{url}) {description}".rstrip()

    def _row(self, row: Row) -> str:
        term = ": ".join(filter(None, [row.name, plain(row.annotation)])) + (row.default and f" = {row.default}")
        description = indent(self._prose_markdown(row.description, self.site_url), "  ").lstrip()
        return f"- `{term}`{' (required)' if row.required else ''} {description}".rstrip()

    def link(self, path: str) -> str | None:
        """The URL where a name is documented, or `None` if it has no URL or the URL is this page's."""
        if entry := self.reference.find(path):
            return None if entry.url == self.page_url else entry.url
        # A name without a dot is a builtin. Linking every `str` would hide the useful links.
        return self.external.get(path) if "." in path else None

    def source(self, obj: griffe.Object) -> str:
        assert isinstance(obj.filepath, Path)
        url = f"{self.source_url}/{obj.filepath.relative_to(self.reference.root).as_posix()}"
        return url if obj.is_module else f"{url}#L{obj.lineno}-L{obj.endlineno}"

    def signature(self, code: Code) -> Markup:
        links: list[CodeLink] = []
        start = 0
        for text, path in code:
            if url := self.link(path):
                entry = self.reference.find(path)
                links.append((start, start + len(text), url, entry.path if entry else None))
            start += len(text)
        return highlight(plain(code), "python", links, tabbable=True)

    def _prose_markdown(self, prose: Prose, origin: str) -> str:
        """Turn each `[text][dotted.path]` into a link."""

        def link(match: re.Match[str]) -> str:
            if not match[1]:
                return match[0]
            path = match[2] or match[1].strip("`")
            if path in self.external:
                return f"[{match[1]}]({self.external[path]})"
            url = url_of(path) if path in self.reference.modules else self.reference.require(path, prose.scope.path).url
            return f"[{match[1]}]({origin}{url})"

        return _CROSS_REFERENCE.sub(link, docstrings.to_markdown(prose.markdown)).strip()

    def prose_html(self, prose: Prose) -> Markup:
        """Render prose as HTML, linking each class name in backticks that the docstring's module defines or imports."""

        def link(match: re.Match[str]) -> str:
            url = match[1] and self.link(f"{prose.scope.module.path}.{match[1]}")
            return f'<a href="{url}">{match[0]}</a>' if url else match[0]

        markdown = self._prose_markdown(prose, origin="")
        try:
            return Markup(_CLASS_NAME.sub(link, self.markdown_to_html(markdown)))
        except BuildError as error:
            raise BuildError(f"{prose.scope.path}: {error}") from error
