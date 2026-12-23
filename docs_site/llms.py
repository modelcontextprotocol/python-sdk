"""The Markdown version of each guide, `llms.txt` and `llms-full.txt`. See https://llmstxt.org."""

import re
from itertools import groupby

from docs_site.config import Config
from docs_site.guides import API_SECTION, Guides
from docs_site.links import resolve
from docs_site.model import Page
from docs_site.translations import mask_code

_LINK_TARGET = re.compile(r"(?<=\]\()[^)\s#]+")


def page_markdown(config: Config, page: Page) -> str:
    """The page's Markdown, with absolute links to the Markdown of other pages."""
    prose = mask_code(page.markdown)

    def absolute(match: re.Match[str]) -> str:
        if not prose.startswith(match[0], match.start()):
            return match[0]
        url = resolve(match[0], page.source)
        if not url.startswith("/"):
            return url
        return config.url + url + ("index.md" if url.endswith("/") else "")

    return _LINK_TARGET.sub(absolute, page.markdown)


def llms_txt(config: Config, guides: Guides) -> str:
    lines = [f"# {config.name}", "", f"> {guides.home.description}"]
    for section, pages in groupby([guides.home, *guides.pages], lambda page: page.section):
        lines += ["", f"## {section}", ""]
        lines += [f"- [{page.title}]({config.url}{page.url}index.md): {page.description}" for page in pages]
    lines += ["", "## Optional", "", f"- [{API_SECTION}]({config.url}/api/index.md): Every public module and class."]
    return "\n".join(lines) + "\n"


def llms_full_txt(config: Config, guides: Guides) -> str:
    parts: list[str] = []
    for page in [guides.home, *guides.pages]:
        body = re.sub(r"\A\s*# .*", "", page_markdown(config, page)).strip()
        parts.append(f"# {page.title}\n\nSource: {config.url}{page.url}\n\n{body}\n")
    return "\n".join(parts)
