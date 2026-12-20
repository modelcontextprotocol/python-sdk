"""Build every file of the site, in memory."""

import json
import re
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import replace
from functools import cache, partial
from pathlib import Path
from urllib.parse import urljoin

import anyio

from docs_site import examples, links, llms, search, seo
from docs_site.config import Config, Language, docs_files
from docs_site.guides import API_SECTION, Guides, english_guides, translated_guides
from docs_site.highlight import highlight
from docs_site.home import split_home
from docs_site.model import BuildError, Link, Page, Symbol
from docs_site.reference import Reference, SymbolFinder, reference_pages, write_inventory
from docs_site.render import Renderer
from docs_site.syntax import Fence, Parser
from docs_site.theme import Assets, Templates

NOT_FOUND = Page(url="/404.html", title="Page not found", noindex=True)


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def file_at(url: str) -> str:
    """The file that a web server returns for `url`."""
    return f"{url}index.html" if url.endswith("/") else url


class Builder:
    """Builds the site. It reads the SDK's source once, so a second build is faster than the first."""

    def __init__(
        self,
        root: Path,
        config: Config,
        translations: Sequence[Language],
        *,
        revision: str,
        external: Mapping[str, str],
        warn: Callable[[str], None],
    ) -> None:
        self._root = root
        self._config = config
        self._translations = translations
        self._source_url = f"{config.repo}/blob/{revision}"
        self._external = external
        self._warn = warn
        self._reference = Reference(root, config.reference)
        self._find = cache(SymbolFinder(self._reference).find)

    def build(self) -> dict[str, bytes]:
        """Return the content of each file by its URL.

        Raises:
            BuildError: An English page has a problem. A problem in a translation is only a warning, because
                translations are updated after the English pages.
        """
        assets = Assets()
        languages = self._guides(assets)
        english = languages[0]
        used_in = self._used_in(english)
        api = reference_pages(
            self._reference,
            markdown=english.renderer.docstring,
            used_in=used_in,
            external=self._external,
            site_url=self._config.url,
            source_url=self._source_url,
        )
        api = [replace(page, section=API_SECTION) for page in api]

        html = dict(self._html_pages(languages, api))
        html.update(self._redirects(english.renderer.templates, html))
        files = {
            **assets.files,
            **{
                f"/{file}": (self._root / "docs" / file).read_bytes()
                for file in docs_files(self._root)
                if not file.endswith(".md")
            },
            **{url: text.encode() for url, text in self._text_files(languages, api, used_in)},
            "/assets/symbols.json": _json(self._hover_cards(html)).encode(),
            "/objects.inv": write_inventory(self._reference, self._config.name),
        }
        self._check_links(html, files)

        for url, page in html.items():
            # The 404 page is served at any URL, so its links cannot be relative.
            files[file_at(url)] = (page if url == NOT_FOUND.url else links.make_relative(page, url)).encode()
        return files

    def _find_symbols(self, code: str) -> list[tuple[int, int, Symbol]]:
        return [(start, end, self._reference.symbols[path]) for start, end, path in self._find(code)]

    def _guides(self, assets: Assets) -> list[Guides]:
        """The guides in each language, with English first."""
        config = self._config
        english = Renderer(
            root=self._root,
            source_url=self._source_url,
            templates=Templates(config, assets, {}),
            find_symbols=self._find_symbols,
            list_results=cache(partial(anyio.run, examples.list_results)),
            parser=Parser(),
        )
        languages = [english_guides(config, english)]
        for language in self._translations:
            file = self._root / "i18n" / language.code / "ui.json"
            strings: dict[str, str] = json.loads(file.read_bytes()) if file.exists() else {}
            renderer = replace(english, templates=Templates(config, assets, strings))
            languages.append(translated_guides(config, language, renderer, english, self._warn))
        return languages

    def _used_in(self, english: Guides) -> dict[str, list[Link]]:
        """The guides that use each symbol. Guides that also show code for v1 or another library come last."""
        last = {guide.page for guide in self._config.guides if guide.shows_other_apis}
        titles = Counter(page.title for page in english.pages)
        used_in: dict[str, list[Link]] = {}
        for page in sorted(english.pages, key=lambda page: page.source in last):
            label = page.title if titles[page.title] == 1 else f"{page.title} ({page.section})"
            for symbol in page.symbols:
                used_in.setdefault(symbol.path, []).append(Link(label, page.url))
        return used_in

    def _html_pages(self, languages: Sequence[Guides], api: Sequence[Page]) -> Iterator[tuple[str, str]]:
        config, english = self._config, languages[0]
        alternates = seo.alternate_urls(languages)

        def render(template: str, guides: Guides, page: Page, **context: object) -> tuple[str, str]:
            english_url = page.source and links.page_url(page.source)
            html = guides.renderer.templates.render(
                template,
                page=page,
                language=guides.language,
                languages=[other.language for other in languages],
                sections=guides.sections,
                english_url=english_url,
                markdown_url=page.markdown and f"{english_url or page.url}index.md",
                is_api=page.url.startswith("/api/"),
                head=seo.head(config, page, guides, alternates.get(page.url, {})),
                **context,
            )
            return page.url, str(html)

        calls = anyio.run(examples.demo_calls, self._root, config.demo)
        demo = Fence(f'--8<-- "{config.demo.example}"', "python", title="server.py", hl_lines=calls[0].lines)
        for guides in languages:
            example = guides.renderer.code_block(demo, config.home)
            yield render("home.html", guides, guides.home, home=split_home(guides.home.html, example, calls))
            for previous, page, following in zip([None, *guides.pages], guides.pages, [*guides.pages[1:], None]):
                yield render("page.html", guides, page, previous=previous, next=following)
        for page in api:
            yield render("page.html", english, page, previous=None, next=None)
        yield render("404.html", english, NOT_FOUND)

    def _redirects(self, templates: Templates, pages: Mapping[str, str]) -> Iterator[tuple[str, str]]:
        translated = {
            language.prefix + old: language.prefix + new
            for old, new in self._config.redirects.items()
            for language in self._translations
            if language.prefix + new.partition("#")[0] in pages
        }
        for old, new in (self._config.redirects | translated).items():
            if old in pages:
                raise BuildError(f"{old} is both a page and a redirect")
            canonical = urljoin(self._config.url, new)
            yield (
                old,
                str(templates.render("redirect.html", url=new, target=links.relative(new, old), canonical=canonical)),
            )

    def _text_files(
        self, languages: Sequence[Guides], api: Sequence[Page], used_in: Mapping[str, Sequence[Link]]
    ) -> Iterator[tuple[str, str]]:
        config, english = self._config, languages[0]
        for page in [english.home, *english.pages]:
            yield f"{page.url}index.md", llms.page_markdown(config, page)
        for page in api:
            yield f"{page.url}index.md", page.markdown
        yield "/llms.txt", llms.llms_txt(config, english)
        yield "/llms-full.txt", llms.llms_full_txt(config, english)

        all_guides = [page for guides in languages for page in [guides.home, *guides.pages]]
        yield "/sitemap.xml", seo.sitemap(config, [*all_guides, *api])
        yield "/robots.txt", seo.robots_txt(config)

        for guides in languages:
            yield f"/assets/search-{guides.language.code}.json", _json(search.guide_index([guides.home, *guides.pages]))
        yield "/assets/search-api.json", _json(search.api_index(self._reference.symbols.values(), used_in))

    def _hover_cards(self, html: Mapping[str, str]) -> dict[str, object]:
        """The content of the hover card for each SDK name that is a link in a code block."""
        linked = {path for page in html.values() for path in re.findall(r' data-symbol="([^"]+)"', page)}
        return {
            path: {
                "name": symbol.name,
                "kind": symbol.kind,
                "summary": symbol.summary,
                "url": symbol.url,
                "html": highlight(symbol.signature),
            }
            for path, symbol in self._reference.symbols.items()
            if path in linked
        }

    def _check_links(self, html: Mapping[str, str], files: Mapping[str, bytes]) -> None:
        translated = tuple(f"{language.prefix}/" for language in self._translations)
        errors: list[str] = []
        for url, link in links.broken_links(html, files):
            report = self._warn if url.startswith(translated) else errors.append
            report(f"{url} links to {link}, which does not exist")
        if errors:
            raise BuildError("\n".join(errors))
