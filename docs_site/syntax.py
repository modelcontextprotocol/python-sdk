"""The Markdown syntax that pages and docstrings are written in."""

import re
import textwrap
from dataclasses import dataclass
from pathlib import Path

from markdown import Markdown
from markdown.preprocessors import Preprocessor

from docs_site.model import BuildError

INCLUDE = re.compile(r'^(?P<indent>[ \t]*)--8<-- "(?P<path>[^"\n]+)"$', re.MULTILINE)
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)((?:(?!\n[ \t]*\n).)+?)(?<!`)\1(?!`)", re.DOTALL)
FRONT_MATTER = re.compile(r"\A---[ \t]*\n(?P<block>.*?)^(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.MULTILINE | re.DOTALL)
_LIST_ITEM = re.compile(r"(?:[-*+]|\d+\.) ")

_EXTENSIONS = [
    "admonition",
    "attr_list",
    "def_list",
    "footnotes",
    "md_in_html",
    "sane_lists",
    "tables",
    "toc",
    "pymdownx.betterem",
    "pymdownx.details",
    "pymdownx.superfences",
    "pymdownx.tabbed",
]


def expand_includes(text: str, root: Path, *, name_files: bool = False) -> str:
    """Replace each `--8<-- "path"` line with that file. `name_files` adds a `# path` comment to Python files."""

    def include(match: re.Match[str]) -> str:
        path = match["path"]
        file = (root / path).resolve()
        if not file.is_relative_to(root.resolve()) or not file.is_file():
            raise BuildError(f"cannot include {path}: not a file in the repository")
        comment = f"# {path}\n" if name_files and path.endswith(".py") else ""
        return textwrap.indent(comment + file.read_text(encoding="utf-8").rstrip("\n"), match["indent"])

    if "--8<--" in INCLUDE.sub("", text):
        raise BuildError('write an include as --8<-- "path" on a line of its own')
    return INCLUDE.sub(include, text)


@dataclass(frozen=True)
class Fence:
    """A fenced code block."""

    code: str
    language: str
    title: str = ""
    hl_lines: str = ""


class _ListIndents(Preprocessor):
    """Indent the content of each list item by four spaces.

    Python-Markdown needs four. GitHub accepts two, and our markdownlint configuration requires two.
    """

    def run(self, lines: list[str]) -> list[str]:
        items: list[tuple[int, int]] = []  # The old and new indent of each item that the line is inside.
        result: list[str] = []
        for line in lines:
            if text := line.lstrip(" "):
                old = new = len(line) - len(text)
                while items and old < items[-1][0] + 2:
                    items.pop()
                if items:
                    item_old, item_new = items[-1]
                    new = item_new + 4 * ((old - item_old + 2) // 4)  # The nearest multiple of four.
                if _LIST_ITEM.match(text):
                    items.append((old, new))
                line = " " * new + text
            result.append(line)
        return result


class Parser(Markdown):
    """Converts Markdown to HTML, with `<div data-fence="n">` in place of the code block `fences[n]`.

    Code blocks are rendered afterwards because superfences discards a formatter's exceptions.
    """

    def __init__(self) -> None:
        self.fences: list[Fence] = []
        any_fence = {"name": "*", "class": "", "validator": self._read_options, "format": self._store_fence}
        super().__init__(
            extensions=_EXTENSIONS,
            extension_configs={
                "pymdownx.superfences": {"custom_fences": [any_fence]},
                "pymdownx.tabbed": {"alternate_style": True},
            },
        )
        # A low priority runs it after the code blocks have been taken out.
        self.preprocessors.register(_ListIndents(), "list_indents", 5)

    def convert(self, source: str) -> str:
        self.reset()
        self.fences = []
        return super().convert(source)

    def _read_options(
        self, language: str, inputs: dict[str, str], options: dict[str, str], *_: object, **__: object
    ) -> bool:
        options.update(inputs)
        return True

    def _store_fence(
        self, code: str, language: str | None, css_class: str, options: dict[str, str], *_: object, **__: object
    ) -> str:
        fence = Fence(code.strip("\n"), language or "text", options.get("title", ""), options.get("hl_lines", ""))
        self.fences.append(fence)
        return f'<div data-fence="{len(self.fences) - 1}"></div>'
