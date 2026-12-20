"""The docs site generator, run on a small repository. All of this behaviour is defined by the generator."""

import json
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, TypeVar

import httpx2
import pytest
import yaml
from bs4 import BeautifulSoup
from inline_snapshot import snapshot

from docs_site.__main__ import create_builder, main
from docs_site.model import BuildError
from docs_site.serve import DevServer
from docs_site.translations import load_repo, section_hashes, with_provenance

# The templates link to the last three pages.
CONFIG = """\
name: Test SDK
version: v2
url: https://docs.example
repo: https://git.example/sdk
home: {page: index.md, description: About the SDK.}
demo: {example: docs_src/server.py, tool_arguments: {n: 2}, resource_uri: "test://version"}
reference: {packages: [src/shop]}
nav:
  Guides:
    All:
      - {page: servers/tools.md, search_title: Define tools, description: About tools., run_examples: true}
      - {page: translations.md, description: About translations.}
      - {page: migration.md, description: About v1., shows_other_apis: true}
      - {page: get-started/first-steps.md, description: About servers.}
      - {page: client/index.md, description: About clients.}
"""

SERVER = '''\
from mcp.server import MCPServer

mcp = MCPServer("Demo")


@mcp.tool(structured_output=False)
def double(n: int) -> int:
    """Double a number."""
    return n * 2


@mcp.resource("test://version")
def version() -> str:
    return "1.0"
'''

NOTICES = """\
# Notices

## Translated {#translated}

See the [English page](ENGLISH_PAGE) and [Translations](TRANSLATIONS_PAGE).

## Outdated {#outdated}

Compare the [English page](ENGLISH_PAGE).

## In English {#english}

There is no translation.
"""

EXAMPLE = '```python\n--8<-- "docs_src/server.py"\n```\n'

T = TypeVar("T")


def in_thread(build: Callable[[], T]) -> T:
    """A build calls `anyio.run`, after which Python 3.11 loses coverage of the caller (python/cpython#106749)."""
    with ThreadPoolExecutor() as executor:
        return executor.submit(build).result()


class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root

    def write(self, path: str, text: str) -> None:
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text, encoding="utf-8", newline="\n")

    def configure(self, **keys: Any) -> None:
        self.write("docs/site.yml", yaml.safe_dump(yaml.safe_load(CONFIG) | keys))

    def translate(self, page: str, japanese: str) -> None:
        english = (self.root / "docs" / page).read_text(encoding="utf-8")
        self.write(f"i18n/ja/pages/{page}", with_provenance(japanese, section_hashes(english)))

    def build(self, *languages: str) -> dict[str, bytes]:
        return in_thread(lambda: create_builder(self.root, languages).build())

    def command(self, *args: str) -> int:
        return in_thread(lambda: main(list(args), root=self.root))


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    repo = Repo(tmp_path / "sdk")
    repo.write("docs/site.yml", CONFIG)
    repo.write("docs/favicon.svg", "<svg/>")
    repo.write("docs/index.md", "# Home\n")
    repo.write("docs/servers/tools.md", "# Tools\n")
    repo.write("docs/translations.md", "# Translations\n")
    repo.write("docs/migration.md", "# Migration\n")
    repo.write("docs/get-started/first-steps.md", "# First steps\n")
    repo.write("docs/client/index.md", "# Clients\n\n## Connect\n")
    repo.write("docs_src/server.py", SERVER)
    repo.write("src/shop/__init__.py", '"""A shop."""\n\n\nclass Cart:\n    """Holds items."""\n')
    repo.write("i18n/languages.yml", "{model: m, exclude: [], languages: [{code: ja, name: 日本語, hreflang: ja}]}")
    repo.write("i18n/notices.md", NOTICES)
    return repo


def select(site: dict[str, bytes], url: str, selector: str, attribute: str | None = None) -> list[str]:
    """The text, or an attribute, of each element on a page that matches a CSS selector."""
    tags = BeautifulSoup(site[f"{url}index.html"].decode(), "html.parser").select(selector)
    return [str(tag[attribute]) if attribute else tag.get_text().strip() for tag in tags]


def test_links_are_relative_in_html_and_absolute_in_markdown_and_unchanged_in_code(repo: Repo) -> None:
    """Relative links let the same files work at `/` and `/v2/`. The Markdown is read away from the site."""
    repo.write(
        "docs/servers/tools.md",
        "# Tools\n\n[a](../client/index.md#connect)\n[b](../favicon.svg)\n"
        '[c](https://example.com/c.md)\n`[d](d.md) <a href="/d/">`\n',
    )

    site = repo.build()

    assert select(site, "/servers/tools/", "article a", "href") == snapshot(
        ["../../client/#connect", "../../favicon.svg", "https://example.com/c.md"]
    )
    assert select(site, "/servers/tools/", "article code") == snapshot(['[d](d.md) <a href="/d/">'])
    assert site["/servers/tools/index.md"].decode() == snapshot("""\
# Tools

[a](https://docs.example/client/index.md#connect)
[b](https://docs.example/favicon.svg)
[c](https://example.com/c.md)
`[d](d.md) <a href="/d/">`
""")


@pytest.mark.parametrize("link", ["gone.md", "client/index.md#gone", "#gone", "gone.png", "api/gone.md"])
def test_broken_link_in_an_english_page_fails_the_build(repo: Repo, link: str) -> None:
    """The error names the page and the link."""
    repo.write("docs/migration.md", f"# Migration\n\n[link]({link})\n")

    with pytest.raises(BuildError) as error:
        repo.build()

    assert re.fullmatch(r"/migration/ links to \S*gone\S*, which does not exist", str(error.value))


@pytest.mark.parametrize(
    ("markdown", "message"),
    [
        (
            '# Home\n\n```\n--8<-- "gone.py"\n```',
            snapshot("docs/index.md: cannot include gone.py: not a file in the repository"),
        ),
        (
            '# Home\n\n--8<-- "docs_src/server.py"',
            snapshot("docs/index.md: cannot parse '--8<-- \"docs_src/server.py\"'"),
        ),
        ("# Home\n\n```pyhton\nx\n```", snapshot("docs/index.md: unknown code block language 'pyhton'")),
        ("# Home\n\n```python\nx", snapshot("docs/index.md: cannot parse '```python\\nx'")),
        ("# Home\n\n[Cart][shop.Cart]", snapshot("docs/index.md: cannot parse '[Cart][shop.Cart]'")),
        ("No heading.", snapshot("docs/index.md: the page needs a `#` heading")),
    ],
    ids=["missing-include", "include-outside-code", "language", "unclosed-code", "reference-link", "no-heading"],
)
def test_markdown_that_would_render_wrongly_fails_the_build(repo: Repo, markdown: str, message: str) -> None:
    """Python-Markdown itself accepts all of these."""
    repo.write("docs/index.md", markdown)

    with pytest.raises(BuildError) as error:
        repo.build()

    assert str(error.value) == message


def test_include_of_a_file_outside_the_repository_fails_the_build(repo: Repo) -> None:
    """The site must build the same on every machine."""
    (repo.root.parent / "outside.py").write_text("x = 1\n", encoding="utf-8")
    repo.write("docs/index.md", '# Home\n\n```\n--8<-- "../outside.py"\n```\n')

    with pytest.raises(BuildError) as error:
        repo.build()

    assert str(error.value) == snapshot("docs/index.md: cannot include ../outside.py: not a file in the repository")


def test_error_in_a_docstring_names_the_object(repo: Repo) -> None:
    """A docstring has no page under `docs/` to name."""
    repo.write("src/shop/cart.py", 'def pay():\n    """Pay.\n\n    ```pyhton\n    x\n    ```\n    """\n')

    with pytest.raises(BuildError) as error:
        repo.build()

    assert str(error.value) == snapshot("shop.cart.pay: unknown code block language 'pyhton'")


def test_two_pages_with_the_same_url_fail_the_build(repo: Repo) -> None:
    """`client.md` would otherwise overwrite `client/index.md`."""
    repo.write("docs/client.md", "# Client\n")
    repo.write("docs/site.yml", CONFIG + "      - {page: client.md, description: About the client.}\n")

    with pytest.raises(BuildError) as error:
        repo.build()

    assert str(error.value) == snapshot("docs/site.yml lists more than one page with the URL /client/")


def test_html_in_code_titles_and_summaries_is_shown_as_text(repo: Repo) -> None:
    """Python-Markdown does not render these three, so the generator escapes them."""
    text = "<b>&amp;"
    repo.write("docs/migration.md", f'# Migration\n\n```text title="{text}"\n{text}\n```\n')
    repo.write("src/shop/__init__.py", f'class Cart:\n    """Holds `{text}`."""\n')

    site = repo.build()

    assert select(site, "/migration/", "article .code-head span, article pre") == [text, text]
    assert select(site, "/api/shop/", "article dd code") == [text]


def test_not_found_page_has_absolute_links(repo: Repo) -> None:
    """The web server returns this page at any URL."""
    page = BeautifulSoup(repo.build()["/404.html"].decode(), "html.parser")

    assert "/servers/tools/" in [link["href"] for link in page.select("a")]


def test_build_command_exits_with_1_when_the_configuration_and_the_pages_differ(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    """A page that is not listed would otherwise be left off the site with no error."""
    (repo.root / "docs/migration.md").rename(repo.root / "docs/upgrade.md")

    assert repo.command("build") == 1
    assert capsys.readouterr().err == snapshot("""\
error: docs/site.yml does not list docs/upgrade.md
docs/site.yml lists docs/migration.md, which does not exist
""")


def test_build_command_replaces_an_earlier_build_but_no_other_directory(repo: Repo) -> None:
    """A mistyped `--out` must not delete anything."""
    repo.write("site/old.html", "")
    repo.write("website/sitemap.xml", "")

    assert repo.command("build") == 0
    assert (repo.root / "site/ja/servers/tools/index.html").exists()
    assert not (repo.root / "site/old.html").exists()

    earlier = (repo.root / "site").rename(repo.root / "earlier")
    assert repo.command("build", "--lang", "en", "--out", str(earlier)) == 0
    assert not (earlier / "ja").exists()

    assert repo.command("build", "--lang", "en", "--out", str(repo.root / "website")) == 1
    assert [file.name for file in (repo.root / "website").iterdir()] == ["sitemap.xml"]


@pytest.mark.parametrize("indent", ["  ", "    "])
def test_list_nests_with_two_or_four_spaces(repo: Repo, indent: str) -> None:
    """Both nest on GitHub, and Python-Markdown alone flattens the first."""
    repo.write("docs/migration.md", f"# Migration\n\n* a\n{indent}* b\n{indent * 2}* c\n* d\n")

    site = repo.build()

    assert select(site, "/migration/", "article > ul > li > ul > li > ul > li") == ["c"]
    assert select(site, "/migration/", "article > ul > li + li") == ["d"]


@pytest.mark.parametrize("indent", ["  ", "   ", "    "])
def test_note_inside_a_list_item_contains_its_text(repo: Repo, indent: str) -> None:
    """The text is four spaces further in than the note, whatever the list's indent is."""
    repo.write("docs/migration.md", f"# Migration\n\n* a\n\n{indent}!!! tip\n{indent}    b\n")

    assert select(repo.build(), "/migration/", "li [role=note] p:last-child") == ["b"]


def test_code_blocks_render_inside_tabs_and_notes(repo: Repo) -> None:
    """Code blocks are rendered after the blocks around them, and keep their options."""
    repo.write(
        "docs/migration.md",
        """\
# Migration

=== "uv"

    ```bash title="install.sh" hl_lines="2-3"
    one
    two
    three
    ```

=== "pip"

    !!! tip
        ```mermaid
        a --> b
        ```
""",
    )

    site = repo.build()

    assert select(site, "/migration/", "article [role=tab]") == ["uv", "pip"]
    assert select(site, "/migration/", "[role=tabpanel] .code-head span") == ["install.sh"]
    assert select(site, "/migration/", "[role=tabpanel] .hl") == ["two", "three"]
    assert select(site, "/migration/", "[role=tabpanel][hidden] [role=note] .mermaid") == ["a --> b"]


def test_code_block_takes_its_caption_and_numbered_notes_from_the_text_around_it(repo: Repo) -> None:
    """The note's number is not text, so it is not copied with the code."""
    repo.write("docs/migration.md", "# Migration\n\n**Before (v1):**\n\n```python\nx  # (1)!\n```\n\n1. A note.\n")

    site = repo.build()

    assert select(site, "/migration/", ".code.v1 .code-head") == ["Before (v1)"]
    assert select(site, "/migration/", "article > p") == []
    assert select(site, "/migration/", "article pre:has([data-n='1'])") == ["x"]
    assert select(site, "/migration/", ".code-notes") == ["A note."]


def test_names_in_code_link_to_the_reference_unless_the_page_shows_other_apis(repo: Repo) -> None:
    """A name in v1 code can be the same as a v2 name and mean something else."""
    code = "```python\nfrom shop import Cart\n```\n"
    repo.write("docs/servers/tools.md", f"# Tools\n\n{code}")
    repo.write("docs/migration.md", f"# Migration\n\n{code}")

    site = repo.build()

    assert select(site, "/servers/tools/", "article pre a", "href") == snapshot(["../../api/shop/Cart/"])
    assert json.loads(site["/assets/symbols.json"])["shop.Cart"]["summary"] == "Holds items."
    assert select(site, "/migration/", "article pre a") == []


def test_class_links_to_the_guides_that_use_it_and_is_in_the_search_index_and_sitemap(repo: Repo) -> None:
    """Its module's page only lists the class, so that page is left out of the sitemap."""
    repo.write("docs/servers/tools.md", "# Tools\n\n```python\nfrom shop import Cart\n```\n")

    site = repo.build()

    assert select(site, "/api/shop/Cart/", "article a[href$='servers/tools/']") == ["Tools"]
    assert json.loads(site["/assets/search-api.json"]) == snapshot(
        [["Cart", "class", "/api/shop/Cart/", "shop", "Holds items.", 1]]
    )
    assert re.findall(r"/api/[^<]*", site["/sitemap.xml"].decode()) == ["/api/", "/api/shop/Cart/"]


def test_example_shows_what_a_client_receives_only_on_a_page_that_runs_examples(repo: Repo) -> None:
    """List methods with an empty result are left out."""
    repo.write("docs/servers/tools.md", f"# Tools\n\n{EXAMPLE}")
    repo.write("docs/migration.md", f"# Migration\n\n{EXAMPLE}")

    site = repo.build()

    assert select(site, "/servers/tools/", ".received p") == ["tools/list", "resources/list"]
    assert select(site, "/servers/tools/", ".received pre")[0] == snapshot("""\
{
  "tools": [
    {
      "name": "double",
      "description": "Double a number.",
      "inputSchema": {
        "type": "object",
        "properties": {"n": {"type": "integer"}},
        "required": ["n"]
      }
    }
  ]
}\
""")
    assert select(site, "/migration/", ".received") == []


def test_home_page_demo_replaces_the_opening_text_and_shows_real_results(repo: Repo) -> None:
    """The highlighted lines come from the example's source, so they follow an edit to it."""
    repo.write("docs/index.md", "# Home\n\nA summary.\n\n!!! info\n    For v2.\n\n## Install\n\nUse uv.\n")

    site = repo.build()

    assert select(site, "/", ".intro p") == ["Info", "For v2."]
    assert select(site, "/", ".band p") == ["Use uv."]
    assert select(site, "/", ".demo [role=tab]", "data-lines") == snapshot(["6 7 8", "7 8 9", "12 13 14"])
    assert select(site, "/", "#demo-panel-2 pre") == snapshot(
        [
            'await client.call_tool("double", {"n": 2})',
            """\
{
  "content": [{"type": "text", "text": "4"}],
  "isError": false
}\
""",
        ]
    )


def test_search_index_has_the_prose_and_code_of_each_section(repo: Repo) -> None:
    """Interface text, such as a code block's title, is left out."""
    repo.write("docs/servers/tools.md", '# Tools\n\nA *tool*.\n\n## Run\n\n```bash title="x.sh"\nmcp run\n```\n')

    assert json.loads(repo.build()["/assets/search-en.json"])[1] == snapshot(
        ["/servers/tools/", "Tools", "Guides", [["", "", "A tool.", ""], ["run", "Run", "", "mcp run"]], "Tools"]
    )


def test_llms_txt_lists_every_guide_and_llms_full_txt_includes_the_examples(repo: Repo) -> None:
    """The format is the one at llmstxt.org."""
    repo.write("docs/servers/tools.md", f"# Tools\n\n{EXAMPLE}")

    site = repo.build()

    assert site["/llms.txt"].decode() == snapshot("""\
# Test SDK

> About the SDK.

## Test SDK

- [Home](https://docs.example/index.md): About the SDK.

## Guides

- [Tools](https://docs.example/servers/tools/index.md): About tools.
- [Translations](https://docs.example/translations/index.md): About translations.
- [Migration](https://docs.example/migration/index.md): About v1.
- [First steps](https://docs.example/get-started/first-steps/index.md): About servers.
- [Clients](https://docs.example/client/index.md): About clients.

## Optional

- [API reference](https://docs.example/api/index.md): Every public module and class.
""")
    tools = f"# Tools\n\nSource: https://docs.example/servers/tools/\n\n```python\n# docs_src/server.py\n{SERVER}```"
    assert tools in site["/llms-full.txt"].decode()


def test_old_url_redirects_to_the_new_page_in_each_language(repo: Repo) -> None:
    """The canonical link tells search engines the new URL."""
    repo.configure(redirects={"/tools/": "/servers/tools/"})

    site = repo.build("ja")

    assert select(site, "/tools/", "[http-equiv=refresh]", "content") == ["0; url=../servers/tools/"]
    assert select(site, "/tools/", "[rel=canonical]", "href") == ["https://docs.example/servers/tools/"]
    assert select(site, "/ja/tools/", "[rel=canonical]", "href") == ["https://docs.example/ja/servers/tools/"]


@pytest.mark.parametrize(
    ("redirects", "message"),
    [
        ({"/tools/": "/gone/"}, snapshot("/tools/ links to /gone/, which does not exist")),
        ({"/client/": "/"}, snapshot("/client/ is both a page and a redirect")),
    ],
    ids=["to", "from"],
)
def test_redirect_to_a_missing_page_or_from_an_existing_page_fails_the_build(
    repo: Repo, redirects: dict[str, str], message: str
) -> None:
    """Both happen when a page moves a second time."""
    repo.configure(redirects=redirects)

    with pytest.raises(BuildError) as error:
        repo.build()

    assert str(error.value) == message


def test_translated_home_page_has_the_translation_of_its_search_title(repo: Repo) -> None:
    """Unlike other pages, the home page has no heading of its own to use as a title."""
    repo.configure(home={"page": "index.md", "description": "About the SDK.", "search_title": "Build servers"})
    repo.write("i18n/ja/ui.json", '{"Build servers": "サーバーの構築"}')

    assert "Build servers" in load_repo(repo.root).ui
    assert select(repo.build("ja"), "/ja/", "head title") == snapshot(["Test SDK: サーバーの構築"])


def test_translated_page_links_to_its_own_language_and_to_the_english_reference(repo: Repo) -> None:
    """The notice is collapsed, and links to the English page."""
    repo.translate("servers/tools.md", "# ツール\n\n[a](../client/index.md) [b](../api/shop/Cart.md)\n")
    repo.write("i18n/ja/ui.json", '{"Guides": "ガイド"}')

    site = repo.build("ja")

    assert select(site, "/ja/servers/tools/", "head title") == snapshot(["ツール · ガイド · Test SDK"])
    assert select(site, "/ja/servers/tools/", "article > p a", "href") == snapshot(
        ["../../client/", "../../../api/shop/Cart/"]
    )
    assert select(site, "/ja/servers/tools/", "details[data-notice] a", "href") == snapshot(
        ["../../../servers/tools/", "../../translations/"]
    )


def test_search_engines_are_given_only_the_pages_that_are_translated(repo: Repo) -> None:
    """A page shown in English on a translated site is a duplicate of the English page."""
    repo.translate("servers/tools.md", "# ツール\n")

    site = repo.build("ja")

    assert select(site, "/servers/tools/", "head title") == snapshot(["Define tools · Test SDK"])
    assert select(site, "/servers/tools/", "link[hreflang=ja]", "href") == ["https://docs.example/ja/servers/tools/"]
    assert select(site, "/ja/servers/tools/", "link[hreflang=en]", "href") == ["https://docs.example/servers/tools/"]
    assert select(site, "/migration/", "link[hreflang]") == []
    assert select(site, "/ja/migration/", "[rel=canonical]", "href") == ["https://docs.example/migration/"]
    assert re.findall(r"/ja/[^<]*", site["/sitemap.xml"].decode()) == ["/ja/servers/tools/"]


def test_outdated_translation_is_shown_unchanged_under_a_translated_notice(repo: Repo) -> None:
    """Its prose describes its own code, so neither is replaced by the newer English."""
    repo.write("i18n/ja/notices.md", with_provenance(NOTICES.replace("Outdated", "古い"), section_hashes(NOTICES)))
    repo.translate("migration.md", "# 移行\n\n```\nold\n```\n")
    repo.write("docs/migration.md", "# Migration\n\n```\nnew\n```\n")

    site = repo.build("ja")

    assert select(site, "/ja/migration/", "[data-notice] .admonition-title") == ["古い"]
    assert select(site, "/ja/migration/", "article pre") == ["old"]


def test_broken_link_or_include_in_a_translation_is_only_a_warning(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    """A pull request that deletes an English page or example does not have to update the translations."""
    repo.translate("migration.md", "# 移行\n\n[a](gone.md)\n")
    repo.translate("servers/tools.md", '# ツール\n\n```python\n--8<-- "gone.py"\n```\n')

    site = repo.build("ja")

    assert capsys.readouterr().err == snapshot("""\
warning: i18n/ja/pages/servers/tools.md is shown in English: cannot include gone.py: not a file in the repository
warning: /ja/migration/ links to /ja/gone/, which does not exist
""")
    assert select(site, "/ja/migration/", "h1") == ["移行"]
    assert select(site, "/ja/servers/tools/", "h1[lang=en], .admonition-title") == ["Tools", "In English"]


def test_files_in_a_hidden_directory_are_not_published(repo: Repo) -> None:
    """Editors keep their settings and notes in such directories."""
    repo.write("docs/.editor/note.md", "# Note\n")
    repo.write("docs/.editor/settings.json", "{}")

    assert [url for url in repo.build() if ".editor" in url] == []


@pytest.mark.anyio
async def test_dev_server_shows_a_build_error_and_then_the_fixed_page(repo: Repo) -> None:
    """A page reloads when `/_version` differs from the version in its script."""
    transport = httpx2.ASGITransport(DevServer(repo.root, lambda: create_builder(repo.root, [])).app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://localhost", follow_redirects=True) as http:
        repo.write("docs/migration.md", "No heading.")
        broken = await http.get("/migration/")
        assert broken.status_code == 500
        assert "docs/migration.md" in broken.text
        assert (await http.get("/_version")).text in broken.text

        repo.write("docs/migration.md", "# The fixed page\n")
        assert (await http.get("/_version")).text not in broken.text
        assert "The fixed page" in (await http.get("/migration")).text
        assert (await http.get("/favicon.svg")).text == "<svg/>"
        assert (await http.get("/gone/")).status_code == 404
