"""Render every guide in one language, and build the navigation from them."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

from docs_site import translations
from docs_site.config import ENGLISH, Config, Language
from docs_site.model import BuildError, Link, NavGroup, NavSection, Page
from docs_site.render import Renderer

API_SECTION = "API reference"


@dataclass(frozen=True)
class Guides:
    """The guides of one language, with `pages` in reading order."""

    language: Language
    renderer: Renderer
    home: Page
    pages: list[Page]
    sections: list[NavSection]


def _with_navigation(config: Config, language: Language, renderer: Renderer, pages: Mapping[str, Page]) -> Guides:
    translate = renderer.templates.translate
    ordered: list[Page] = []
    sections: list[NavSection] = []
    for tab, groups in config.nav.items():
        nav = [
            NavGroup(translate(group), [Link(pages[guide.page].label, pages[guide.page].url) for guide in guides])
            for group, guides in groups.items()
        ]
        section = NavSection(translate(tab), nav[0].links[0].url if nav else "/api/", nav)
        sections.append(section)
        for group, guides in zip(nav, groups.values()):
            crumbs = [Link(section.label, section.url)]
            if group.label != section.label:
                crumbs.append(Link(group.label, group.links[0].url))
            ordered += [replace(pages[guide.page], section=section.label, nav=nav, crumbs=crumbs) for guide in guides]
    return Guides(language, renderer, replace(pages[config.home.page], section=config.name), ordered, sections)


def english_guides(config: Config, renderer: Renderer) -> Guides:
    pages: dict[str, Page] = {}
    for guide in config.guides:
        try:
            page = renderer.guide(guide, translations.read_english(renderer.root / "docs" / guide.page), ENGLISH)
        except BuildError as exc:
            raise BuildError(f"docs/{guide.page}: {exc}") from exc
        pages[guide.page] = replace(
            page, label=guide.label or page.title, search_title=guide.search_title, description=guide.description
        )
    return _with_navigation(config, ENGLISH, renderer, pages)


def translated_guides(
    config: Config, language: Language, renderer: Renderer, english: Renderer, warn: Callable[[str], None]
) -> Guides:
    """Render the translations. Use the English page if a translation is missing or fails to render."""
    repo = translations.load_repo(renderer.root)
    stored = translations.stored_pages(repo, language)
    notices = translations.stored_notices(repo, language)
    translate = renderer.templates.translate
    pages: dict[str, Page] = {}
    for guide in config.guides:
        page, kind = None, "english"
        if guide.page in stored:
            markdown, status = stored[guide.page]
            try:
                page, kind = renderer.guide(guide, markdown, language), status
            except BuildError as exc:
                warn(f"i18n/{language.code}/pages/{guide.page} is shown in English: {exc}")
        if page is None:
            markdown = translations.read_english(repo.docs / guide.page)
            page = replace(english.guide(guide, markdown, language), in_english=True)
        # The translated heading is better than a label or search title that has no translation.
        page = replace(page, label=translate(guide.label, page.title), search_title=translate(guide.search_title, ""))
        notice = translations.render_notice(notices[kind], kind, guide.page)
        pages[guide.page] = renderer.with_notice(page, notice, language)
    return _with_navigation(config, language, renderer, pages)
