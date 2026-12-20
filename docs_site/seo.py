"""What search engines and link previews read: the tags in each page's head, the sitemap and robots.txt."""

import re
from collections.abc import Iterable, Mapping

from markupsafe import Markup

from docs_site.config import Config
from docs_site.guides import Guides
from docs_site.links import page_url
from docs_site.model import Page

_DESCRIPTION_LIMIT = 160


def _title(config: Config, page: Page, home: Page) -> str:
    if page is home:
        return f"{config.name}: {page.search_title}" if page.search_title else config.name
    # Two sections can have pages with the same heading, such as "Middleware".
    parts = [page.search_title] if page.search_title else [page.title, page.section]
    return " · ".join(dict.fromkeys(filter(None, [*parts, config.name])))


def _description(page: Page) -> str:
    text = " ".join(page.description.split())
    if len(text) <= _DESCRIPTION_LIMIT:
        return text
    # textwrap.shorten would drop whole sentences in a language that has no spaces.
    return re.sub(r" \S{0,20}$", "", text[: _DESCRIPTION_LIMIT - 1]) + "…"


def _structured_data(config: Config, page: Page, home: Page) -> dict[str, object]:
    if page is home:
        return {"@type": "WebSite", "name": config.name, "url": f"{config.url}/"}
    trail = {home.url: config.name, **{link.url: link.label for link in page.crumbs}, page.url: page.title}
    items = [
        {"@type": "ListItem", "position": position, "name": label, "item": config.url + url}
        for position, (url, label) in enumerate(trail.items(), 1)
    ]
    return {"@type": "BreadcrumbList", "itemListElement": items}


def alternate_urls(languages: Iterable[Guides]) -> dict[str, dict[str, str]]:
    """Map each URL of a translated guide to that guide's URLs in all its languages, keyed by hreflang."""
    by_source: dict[str, dict[str, str]] = {}
    for guides in languages:
        for page in [guides.home, *guides.pages]:
            if not page.in_english:
                by_source.setdefault(page.source, {})[guides.language.hreflang] = page.url
    translated = [urls for urls in by_source.values() if len(urls) > 1]
    return {url: {**urls, "x-default": urls["en"]} for urls in translated for url in urls.values()}


def head(config: Config, page: Page, guides: Guides, alternates: Mapping[str, str]) -> Markup:
    return guides.renderer.templates.render(
        "head.html",
        title=_title(config, page, guides.home),
        description=_description(page),
        noindex=page.noindex,
        canonical=page_url(page.source) if page.in_english else page.url,
        alternates=alternates,
        structured_data={"@context": "https://schema.org", **_structured_data(config, page, guides.home)},
    )


def sitemap(config: Config, pages: Iterable[Page]) -> str:
    urls = [config.url + page.url for page in pages if not page.noindex and not page.in_english]
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        *(f"<url><loc>{url}</loc></url>" for url in urls),
        "</urlset>",
    ]
    return "\n".join(lines) + "\n"


def robots_txt(config: Config) -> str:
    return f"User-agent: *\nAllow: /\n\nSitemap: {config.url}/sitemap.xml\n"
