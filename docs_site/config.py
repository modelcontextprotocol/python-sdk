"""Load `docs/site.yml` and `i18n/languages.yml`."""

from collections import Counter
from pathlib import Path
from typing import Annotated, Any, TypeVar

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from docs_site.links import page_url
from docs_site.model import BuildError
from docs_site.reference import ReferenceConfig

ROOT = Path(__file__).parent.parent
CONFIG_FILE = "docs/site.yml"
LANGUAGES_FILE = "i18n/languages.yml"


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Guide(Settings):
    """A Markdown page."""

    page: str
    """The path under `docs/`."""
    description: str
    """The summary that search engines, link previews and `llms.txt` show."""
    search_title: str = ""
    """The title that search engines show. The default is the page's heading."""
    label: str = ""
    """The text of the sidebar link. The default is the page's heading."""
    run_examples: bool = False
    """Run each example server on the page, and show what it returns for `tools/list` and the other list methods."""
    shows_other_apis: bool = False
    """Whether the page shows code for v1 or another library. If so, only included files get API reference links."""


class Demo(Settings):
    """The server at the top of the home page, which has one tool and one resource."""

    example: str
    tool_arguments: dict[str, Any]
    resource_uri: str


class Config(Settings):
    name: str
    version: str
    url: str
    repo: str
    home: Guide
    demo: Demo
    nav: dict[str, dict[str, Annotated[list[Guide], Field(min_length=1)]]]
    redirects: dict[
        Annotated[str, Field(pattern=r"^(/[\w-]+)+/$")], Annotated[str, Field(pattern="^(/|https://)")]
    ] = {}
    """The old URL of each page that moved, and its new URL."""
    reference: ReferenceConfig

    @property
    def guides(self) -> list[Guide]:
        return [self.home, *(guide for groups in self.nav.values() for group in groups.values() for guide in group)]


class Language(Settings):
    code: str
    name: str
    hreflang: str

    @property
    def prefix(self) -> str:
        """The start of every URL on this language's site."""
        return "" if self.code == "en" else f"/{self.code}"


ENGLISH = Language(code="en", name="English", hreflang="en")


class Registry(Settings):
    model: str
    exclude: list[str]
    languages: list[Language]


SettingsT = TypeVar("SettingsT", bound=Settings)


def _load(model: type[SettingsT], root: Path, file: str) -> SettingsT:
    try:
        return model.model_validate(yaml.safe_load((root / file).read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise BuildError(f"{file}: {exc}") from exc


def load_registry(root: Path) -> Registry:
    return _load(Registry, root, LANGUAGES_FILE)


def docs_files(root: Path) -> list[str]:
    """The pages and images under `docs/`, except in `api/`, whose URLs belong to the API reference."""
    docs = root / "docs"
    files = (path.relative_to(docs) for path in docs.rglob("*") if path.is_file() and path != root / CONFIG_FILE)
    visible = (file for file in files if not any(part.startswith(".") for part in file.parts))
    return sorted(file.as_posix() for file in visible if file.parts[0] != "api")


def load_config(root: Path) -> Config:
    """Load the configuration, and check that it lists each page under `docs/` once."""
    config = _load(Config, root, CONFIG_FILE)
    listed = [guide.page for guide in config.guides]
    urls = Counter(map(page_url, listed))
    on_disk = {file for file in docs_files(root) if file.endswith(".md")}
    problems = [
        *(f"{CONFIG_FILE} does not list docs/{page}" for page in sorted(on_disk) if page not in listed),
        *(f"{CONFIG_FILE} lists docs/{page}, which does not exist" for page in listed if page not in on_disk),
        *(f"{CONFIG_FILE} lists more than one page with the URL {url}" for url in urls if urls[url] > 1),
    ]
    if problems:
        raise BuildError("\n".join(problems))
    return config
