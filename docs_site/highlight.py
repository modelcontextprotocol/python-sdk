"""Syntax highlighting, with links from names in the code to the API reference."""

import re
from collections.abc import Collection, Sequence
from functools import cache
from html import escape
from itertools import groupby

from markupsafe import Markup
from pygments.lexers import find_lexer_class_by_name
from pygments.token import Comment, Keyword, Name, Number, Operator, String
from pygments.util import ClassNotFound

from docs_site.model import BuildError

CodeLink = tuple[int, int, str, str | None]
"""The start and end of a name in the code, its URL, and its dotted path if it has a hover card."""

_PLAIN_LANGUAGES = {"console", "markdown", "text"}
# The first match is used.
_CSS_CLASSES = {
    Comment: "c",
    String.Interpol: "n",
    String: "s",
    Number: "n",
    Keyword.Constant: "n",
    Keyword: "k",
    Operator.Word: "k",
    Name.Class: "f",
    Name.Decorator: "f",
    Name.Function: "f",
    Name.Builtin: "b",
    Name.Exception: "b",
    Name.Tag: "b",
}


@cache
def _css_classes(code: str, lang: str) -> Sequence[str]:
    """The CSS class of each character."""
    classes = [""] * len(code)
    if lang in _PLAIN_LANGUAGES:
        return classes
    try:
        lexer = find_lexer_class_by_name(lang)()
    except ClassNotFound as exc:
        raise BuildError(f"unknown code block language {lang!r}") from exc
    for start, token, text in lexer.get_tokens_unprocessed(code + "\n"):
        css_class = next((name for parent, name in _CSS_CLASSES.items() if token in parent), "")
        classes[start : start + len(text)] = [css_class] * len(text)
    # Pygments treats only the `@mcp` of `@mcp.tool` as the decorator.
    for match in re.finditer(r"@[\w.]+", code):
        classes[match.start() : match.end()] = [classes[match.start()]] * len(match[0])
    return classes


def highlight(
    code: str,
    lang: str = "python",
    links: Sequence[CodeLink] = (),
    marked: Collection[int] = (),
    *,
    tabbable: bool = False,
) -> Markup:
    """Return one `<span>` for each line, and highlight the line numbers in `marked`.

    By default the Tab key skips the links, because a guide lists the same links at its end.
    """
    classes = _css_classes(code, lang)
    targets = {i: (url, path) for start, end, url, path in links for i in range(start, end)}
    html: list[str] = []
    offset = 0
    for number, line in enumerate(code.splitlines(keepends=True), 1):
        # The stylesheet uses the indent to align the rest of a line that wraps.
        indent = len(line) - len(line.lstrip(" "))
        style = f' style="--i:{indent}"' if indent else ""
        html.append(f'<span class="{"l hl" if number in marked else "l"}"{style}>')
        positions = range(offset, offset + len(line))
        for (css_class, target), run in groupby(positions, lambda i: (classes[i], targets.get(i))):
            text = escape("".join(code[i] for i in run), quote=False)
            if css_class:
                text = f'<span class="{css_class}">{text}</span>'
            if target:
                url, path = target
                symbol = f' data-symbol="{path}"' if path else ""
                tabindex = "" if tabbable else ' tabindex="-1"'
                text = f'<a href="{escape(url)}"{symbol}{tabindex}>{text}</a>'
            html.append(text)
        html.append("</span>")
        offset += len(line)
    return Markup("".join(html))
