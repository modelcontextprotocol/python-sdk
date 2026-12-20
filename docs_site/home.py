"""Split `docs/index.md` into the parts that the home page template lays out."""

from collections.abc import Sequence
from dataclasses import dataclass

from bs4 import Tag
from markupsafe import Markup

from docs_site.examples import Call
from docs_site.render import parse_html


@dataclass(frozen=True)
class HomeSection:
    id: str
    heading: Markup
    body: Markup


@dataclass(frozen=True)
class Home:
    example: Markup
    calls: Sequence[Call]
    intro: Markup
    sections: Sequence[HomeSection]


def _html(*tags: Tag) -> Markup:
    return Markup("".join(map(str, tags)))


def split_home(html: str, example: Markup, calls: Sequence[Call]) -> Home:
    """Split the page at its `##` headings.

    The template starts with its own summary, so only admonitions are kept from before the first heading.
    """
    intro: list[Tag] = []
    sections: list[list[Tag]] = []
    for tag in parse_html(html).find_all(recursive=False):
        if tag.name == "h2":
            sections.append([tag])
        elif sections:
            sections[-1].append(tag)
        elif tag.name == "details" or tag.css.match(".admonition"):
            intro.append(tag)
    parts = [HomeSection(str(heading["id"]), _html(heading), _html(*body)) for heading, *body in sections]
    return Home(example, calls, _html(*intro), parts)
