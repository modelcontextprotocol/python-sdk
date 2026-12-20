"""Read Google-style docstrings as Markdown."""

import ast
import re
from textwrap import dedent

import griffe

from docs_site.model import BuildError

_FENCE = re.compile(r"(^ *```.*?^ *``` *$)", re.MULTILINE | re.DOTALL)
_SPHINX_ROLE = re.compile(r":(?:meth|func|class|data|mod|attr|exc):`~?")
_DOUBLE_BACKTICKS = re.compile(r"``([^`]+)``")
_PARAGRAPH_LINE = r"^(?![-*] |\d\. )(\S.*)\n"
_INDENTED_LIST = re.compile(_PARAGRAPH_LINE + r"+( +[-*] .*(?:\n +.*)*)", re.MULTILINE)
_LINE_BEFORE_LIST = re.compile(_PARAGRAPH_LINE + r"(?=(?:[-*]|1\.) )", re.MULTILINE)
_INDENTED_CODE = re.compile(r"::?\n\n((?: {4}(?![-*] ).*(?:\n+|$))+)")
_UNDERLINED_HEADING = re.compile(r"^(\w.*)\n-{3,}$", re.MULTILINE)
_SENTENCE_END = re.compile(r"(?<!e\.g\.)(?<!i\.e\.)(?<=\.) (?=[A-Z])")
_LINK = re.compile(r"\[([^\[\]]+)\](?:\([^)]+\)|\[\w+\.[\w.]+\])")


def to_markdown(source: str) -> str:
    """Convert the reStructuredText, doctests and lists that Python-Markdown would render wrongly."""
    return "".join(dedent(part) if _FENCE.match(part) else _convert(part) for part in _FENCE.split(source))


def _convert(text: str) -> str:
    if text.startswith(">>>"):
        return f"```python\n{text}\n```"
    text = _SPHINX_ROLE.sub("`", text)
    text = _DOUBLE_BACKTICKS.sub(r"`\1`", text)
    text = _INDENTED_LIST.sub(lambda match: f"{match[1]}\n\n{dedent(match[2])}", text)
    text = _LINE_BEFORE_LIST.sub(r"\1\n\n", text)
    return _INDENTED_CODE.sub(lambda match: f":\n\n```python\n{dedent(match[1]).strip()}\n```\n\n", text)


def split_at_headings(text: str) -> list[str]:
    """Each heading becomes a part of its own that starts with `## `."""
    return re.split(r"^(## .+)$", _UNDERLINED_HEADING.sub(r"## \1", text), flags=re.MULTILINE)


def full_text(obj: griffe.Object) -> str:
    return obj.docstring.value if obj.docstring else ""


def summary(obj: griffe.Object) -> str:
    """The first sentence of the docstring. Backticks are its only markup."""
    paragraph = " ".join(to_markdown(full_text(obj)).split("\n\n")[0].split())
    return _LINK.sub(r"\1", _SENTENCE_END.split(paragraph)[0]).replace("**", "")


def plain_summary(obj: griffe.Object) -> str:
    return summary(obj).replace("`", "")


def sections(obj: griffe.Object) -> list[griffe.DocstringSection]:
    return obj.docstring.parsed if obj.docstring else []


def section_text(obj: griffe.Object, title: str) -> str:
    """A section as it was written. In `Returns:`, griffe parses any text before a colon as a type."""
    match = re.search(rf"^{title}: *(.*)\n((?: .*\n*)+)", full_text(obj), re.IGNORECASE | re.MULTILINE)
    if match is None:
        raise BuildError(f"{obj.path}: cannot render the docstring section {title!r}")
    return f"{match[1]}\n{dedent(match[2])}".strip()


def descriptions(cls: griffe.Class) -> dict[str, str]:
    """What the `Args:` and `Attributes:` sections say about each name."""
    return {
        item.name.lstrip("*"): item.description
        for section in sections(cls)
        if isinstance(section, griffe.DocstringSectionParameters | griffe.DocstringSectionAttributes)
        for item in section.value
    }


def decorator(obj: griffe.Object, name: str) -> griffe.Decorator | None:
    decorators = obj.decorators if isinstance(obj, griffe.Class | griffe.Function) else []
    return next((found for found in decorators if found.callable_path.endswith(f".{name}")), None)


def deprecation(obj: griffe.Object) -> str:
    """The notice to show for an object that has `@deprecated`, or an empty string."""
    match decorator(obj, "deprecated"):
        case None:
            return ""
        case griffe.Decorator(value=griffe.ExprCall(arguments=[str(message), *_])):
            return f"**Deprecated.** {ast.literal_eval(message)}"
        case _:
            return "**Deprecated.**"
