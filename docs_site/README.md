# Documentation site generator

This package builds <https://py.sdk.modelcontextprotocol.io> from the pages in `docs/`, the examples in
`docs_src/`, the translations in `i18n/` and the SDK's docstrings. It is not part of the SDK.

```bash
uv run --frozen python -m docs_site serve            # English, at http://127.0.0.1:8000
uv run --frozen python -m docs_site serve --lang ja  # English and Japanese
uv run --frozen python -m docs_site build            # every language, written to site/
```

`serve` reloads the browser when you save a file. Restart it after you edit this package's Python code.

## Add or move a page

Write the page under `docs/`, and add it to `nav` in [`docs/site.yml`](../docs/site.yml):

```yaml
- page: servers/tools.md
  description: The summary that search engines show.
```

`Guide` in [`config.py`](config.py) describes the optional keys. When you move or delete a page, add its old URL to
`redirects`, and move or delete its translations in `i18n/*/pages/`.

## Add to the API reference

`VERSIONING.md` treats everything in the API reference as public API. To list a class, function or field, give it a
docstring. To list all of a class's constructor parameters or fields, add the class to `public_constructors` or
`public_fields` in `docs/site.yml`. A docstring on `__init__` also lists all of its parameters.

## Markdown syntax

| To add | Write |
| --- | --- |
| A link to a page | `[Tools](../servers/tools.md#recap)` |
| A link to the API reference | `[Client](../api/mcp/client/client/Client.md)` |
| An example from `docs_src/` | `--8<-- "docs_src/tools/tutorial001.py"` in a code block |
| A file name and highlighted lines | `title="server.py" hl_lines="1 4-6"` after the code block's language |
| A numbered note on a line of code | `# (1)!` on the line, and a numbered list under the code block |
| An admonition | `!!! note`, `tip`, `info`, `check` or `warning`, or `??? note` to collapse it |
| Tabs | `=== "uv"` |
| A diagram | A `mermaid` code block |

## What fails the build

- A link to a page, anchor or file that does not exist.
- An included file that does not exist, or an example that raises when the build runs it.
- A page under `docs/` that `docs/site.yml` does not list.
- A cross-reference in a docstring that does not resolve.
- In CI only, a failed download of another project's `objects.inv`.

A broken link or include in a translation is only a warning, so you can change the English pages first.

## Where the code is

| Path | Purpose |
| --- | --- |
| `build.py` | Runs each step of the build. Start reading here. |
| `syntax.py`, `render.py`, `highlight.py` | Convert Markdown to HTML. |
| `guides.py`, `home.py` | Build the guides, navigation and home page of one language. |
| `examples.py` | Runs the example servers for "What the client receives". |
| `reference/` | Builds the API reference, and finds SDK names in examples. |
| `search.py`, `seo.py`, `llms.py` | Write the search indexes, the sitemap and `llms.txt`. |
| `templates/`, `assets/` | The HTML, CSS and JavaScript. |
| `translations.py` | The translation tool. See [`i18n/README.md`](../i18n/README.md). |
| `browser_tests/` | Accessibility, keyboard and search tests that run on the built site. |

## Run the tests

The browser tests need Node.js, Google Chrome and a build of every language.

```bash
uv run --frozen pytest tests/docs
uv run --frozen python -m docs_site build
cd docs_site/browser_tests && npm ci && npx playwright test
```
