"""Load the templates, stylesheets and scripts."""

import hashlib
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, nodes
from markupsafe import Markup

from docs_site.config import Config
from docs_site.highlight import highlight
from docs_site.model import Heading

ASSETS = Path(__file__).parent / "assets"
TEMPLATES = Path(__file__).parent / "templates"


class Assets:
    """The files under `/assets/`. Their URLs include a hash, so a new page never uses an old cached file."""

    def __init__(self) -> None:
        paths = sorted(path for path in ASSETS.rglob("[!.]*") if path.is_file())
        sources = {path.relative_to(ASSETS).as_posix(): path.read_bytes() for path in paths}
        self._query = "?v=" + hashlib.sha256(b"".join(sources.values())).hexdigest()[:8]
        self.files = {"/assets/site.css": b""}
        for name, content in sources.items():
            if name.startswith("css/"):
                self.files["/assets/site.css"] += content
            elif name.startswith("js/"):
                self.files[f"/assets/{name}"] = self._version_imports(content)
            else:
                self.files[f"/assets/{name}"] = content

    def _version_imports(self, script: bytes) -> bytes:
        return re.sub(rb'"\.\.?/[^"]+\.js(?=")', lambda path: path[0] + self._query.encode(), script)

    def url(self, name: str) -> str:
        return f"/assets/{name}{self._query}"


def icon(name: str) -> Markup:
    return Markup('<svg class="icon" aria-hidden="true"><use href="#i-{}"></use></svg>').format(name)


def breakable(name: str) -> Markup:
    """Let a long identifier wrap at its dots, underscores and capitals."""
    return Markup("<wbr>").join(re.split(r"(?<=\w)(?=[A-Z][a-z])|(?<=[._])", name))


def outline(headings: Sequence[Heading]) -> list[tuple[Heading, list[Heading]]]:
    """Each `##` heading, with the `###` headings under it."""
    result: list[tuple[Heading, list[Heading]]] = []
    for heading in headings:
        if result and heading.level > result[-1][0].level:
            result[-1][1].append(heading)
        else:
            result.append((heading, []))
    return result


def ui_strings(config: Config) -> dict[str, str]:
    """The English text that `ui.json` translates, each with a description of where the site shows it."""
    strings = dict.fromkeys(["Check", "Info", "Note", "Tip", "Warning"], "the title of an admonition")
    for file in sorted(TEMPLATES.rglob("*.html")):
        source = file.read_text(encoding="utf-8")
        for call in Environment(autoescape=True).parse(source).find_all(nodes.Call):
            if isinstance(call.node, nodes.Name) and call.node.name == "t":
                strings[call.args[0].as_const()] = f"{file.name}: {source.splitlines()[call.lineno - 1].strip()}"
    if config.home.search_title:
        strings[config.home.search_title] = "the title of the home page"
    for tab, groups in config.nav.items():
        for group, guides in groups.items():
            strings.update({guide.label: "a short sidebar link" for guide in guides if guide.label})
            strings[group] = f"the sidebar heading above {', '.join(guide.page for guide in guides)}"
        strings[tab] = f"a tab in the header, and {strings[tab]}" if tab in groups else "a tab in the header"
    return strings


class Templates:
    """Renders the templates with the interface text of one language."""

    def __init__(self, config: Config, assets: Assets, strings: Mapping[str, str]) -> None:
        self._strings = strings
        self._environment = Environment(
            loader=FileSystemLoader(TEMPLATES),
            autoescape=True,
            undefined=StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
            auto_reload=False,
        )
        self._globals = {
            "site": config,
            "asset": assets.url,
            "t": self.translate,
            "breakable": breakable,
            "highlight": highlight,
            "icon": icon,
            "outline": outline,
        }

    def translate(self, english: str, default: str | None = None) -> str:
        return self._strings.get(english, english if default is None else default)

    def render(self, template: str, /, **context: object) -> Markup:
        return Markup(self._environment.get_template(template, globals=self._globals).render(context))

    def component(self, macro: str, **arguments: object) -> Markup:
        """Call a macro in `components.html`."""
        components = self._environment.get_template("components.html", globals=self._globals).module
        return getattr(components, macro)(**arguments)
