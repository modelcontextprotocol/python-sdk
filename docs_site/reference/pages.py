"""What goes on the landing page, a module's page and a class's page."""

import ast
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import replace

import griffe

from docs_site.model import Heading, Link, NavGroup, Page
from docs_site.reference import docstrings
from docs_site.reference.blocks import (
    Block,
    Guides,
    Header,
    Index,
    IndexItem,
    Intro,
    Member,
    Prose,
    Row,
    Rows,
    Signature,
)
from docs_site.reference.classes import ClassInterface, base_names, has_args_section
from docs_site.reference.entries import Entry, Reference, parent_of, url_of
from docs_site.reference.render import Renderer
from docs_site.reference.signatures import (
    default_of,
    expression,
    field_arguments,
    function_signature,
    join,
    literal,
    plain,
)

HOME = Link("API reference", "/api/")
INTRO = "The classes, functions and types in the SDK, generated from its source."
MODULE_SECTIONS = {griffe.Kind.CLASS: "Classes", griffe.Kind.FUNCTION: "Functions", griffe.Kind.ATTRIBUTE: "Attributes"}
SHORT_LIST = 4
"""A list longer than this is collapsed, or gets an index."""
COMMON_METHODS = 8
SIDEBAR_CLASSES = 20


def _heading(text: str, id_prefix: str = "") -> Heading:
    return Heading(2, id_prefix + text.lower().replace(" ", "-"), text)


def _section(title: str, blocks: Iterable[Block]) -> list[Block]:
    return [_heading(title), *content] if (content := list(blocks)) else []


def _title(entry: Entry) -> str:
    return f"{entry.name}()" if entry.obj.is_function else entry.name


def _index(entries: Iterable[Entry], label: Callable[[Entry], str] = _title) -> list[Block]:
    items = [IndexItem(label(entry), entry.url, entry.obj) for entry in entries]
    return [Index(items)] if items else []


def _contents(blocks: Iterable[Block]) -> Iterator[Heading]:
    for block in blocks:
        if isinstance(block, Heading):
            yield block
        elif isinstance(block, Member):
            yield Heading(3, block.entry.path, block.title)
        elif isinstance(block, Rows) and len(block.rows) > SHORT_LIST:
            yield from (Heading(3, row.id, row.name) for row in block.rows if row.id)


def _row(obj: griffe.Object, item: griffe.DocstringElement) -> Row:
    name = item.name if isinstance(item, griffe.DocstringNamedElement) else ""
    row = Row(name, expression(item.annotation), Prose(item.description, obj))
    if isinstance(item, griffe.DocstringParameter) and not name.startswith("*"):
        return replace(row, default=plain(expression(item.default)), required=item.default is None)
    return row


def _docstring(obj: griffe.Object, skip: Collection[str] = ()) -> Iterator[Block]:
    """A docstring's sections, without the parameters and attributes named in `skip`."""
    if notice := docstrings.deprecation(obj):
        yield Prose(notice, obj, is_deprecation=True)
    for section in docstrings.sections(obj):
        kind = section.kind.value.capitalize()
        label = section.title or kind
        match section:
            case griffe.DocstringSectionText():
                for part in docstrings.split_at_headings(section.value):
                    yield _heading(part[3:], f"{obj.path}--") if part.startswith("## ") else Prose(part, obj)
            case griffe.DocstringSectionAdmonition():
                yield Prose(section.value.description, obj, label)
            case (
                griffe.DocstringSectionParameters()
                | griffe.DocstringSectionAttributes()
                | griffe.DocstringSectionRaises()
            ):
                if rows := [row for item in section.value if (row := _row(obj, item)).name not in skip]:
                    yield Rows(rows, label)
            case _:
                yield Prose(docstrings.section_text(obj, kind), obj, kind)


def _fields(path: str, cls: griffe.Class, interface: ClassInterface) -> Iterator[Block]:
    rows: list[Row] = []
    for field in interface.fields:
        text = docstrings.full_text(field) or docstrings.descriptions(cls).get(field.name, "")
        if not text and isinstance(description := field_arguments(field).get("description"), str):
            text = ast.literal_eval(description)
        default = plain(expression(default_of(field)))
        required = not default and "TypedDict" not in base_names(cls)
        annotation = expression(field.annotation)
        rows.append(Row(field.name, annotation, Prose(text, field), default, required, f"{path}.{field.name}"))
    if rows:
        yield Rows(sorted(rows, key=lambda row: not row.required))
        if interface.has_unlisted_fields:
            yield Prose("This class has other fields, which are listed only in its source.", cls)


class _Pages:
    def __init__(self, renderer: Renderer, used_in: Mapping[str, Sequence[Link]]) -> None:
        self.renderer = renderer
        self.used_in = used_in
        self.reference = reference = renderer.reference
        self.main = {reference.require(path, "reference.main"): text for path, text in reference.config.main.items()}
        self.groups = {
            label: [reference.require(path, "reference.groups") for path in paths]
            for label, paths in reference.config.groups.items()
        }
        self.class_names = Counter(entry.name for entry in reference.classes)
        self.subclasses: defaultdict[Entry | None, list[Entry]] = defaultdict(list)
        for entry in sorted(reference.classes, key=lambda entry: entry.name):
            assert isinstance(entry.obj, griffe.Class)
            for base in entry.obj.resolved_bases:
                self.subclasses[reference.find(base.path)].append(entry)

    def landing_page(self) -> Page:
        cards = [
            (Link(entry.name, entry.url), text, self.reference.import_line(entry)) for entry, text in self.main.items()
        ]
        blocks: list[Block] = [Intro(INTRO, cards)]
        for label, entries in self.groups.items():
            blocks += _section(label, _index(entries))

        packages: defaultdict[str, list[IndexItem]] = defaultdict(list)
        for path, module in self.reference.modules.items():
            package = path if module.is_init_module else parent_of(path)
            packages[".".join(package.split(".")[:2])].append(IndexItem(path, url_of(path), module))
        blocks += _section("All modules", (Index(items, package) for package, items in packages.items()))
        return self._render(Page(url=HOME.url, title=HOME.label, description=INTRO, nav=self._nav(None)), blocks)

    def module_page(self, module: griffe.Module) -> Page:
        path = module.path
        blocks: list[Block] = [Header(path, "module", module), *_docstring(module)]
        if children := self._submodules(path):
            blocks += _section(
                "Modules", [Index([IndexItem(child.name, url_of(child.path), child) for child in children])]
            )

        contents = sorted(self.reference.contents[path].items(), key=lambda item: item[0].lower())
        moved: dict[str, str] = {}
        for kind, title in MODULE_SECTIONS.items():
            here: list[Block] = []
            elsewhere: list[IndexItem] = []
            for name, entry in (item for item in contents if item[1].obj.kind is kind):
                anchor = f"{path}.{name}"
                if entry.url == f"{url_of(path)}#{anchor}":
                    here.append(self._member(entry))
                else:
                    # Links from other sites expect a class and its members to be anchors on the module's page.
                    anchors = {anchor: entry.url} | {f"{anchor}.{member.name}": member.url for member in entry.members}
                    moved |= anchors
                    elsewhere.append(IndexItem(name, entry.url, entry.obj, ids=list(anchors)))
            blocks += _section(title, [Index(elsewhere), *here] if elsewhere else here)
        if len(blocks) == 1:
            blocks.append(Prose("This module has no documented members.", module))

        siblings = [Link(sibling.name, url_of(sibling.path)) for sibling in self._submodules(parent_of(path))]
        has_own_text = "\n" in docstrings.full_text(module) or any(isinstance(block, Member) for block in blocks)
        page = Page(
            url=url_of(path),
            title=path,
            search_title=f"{path} module",
            description=f"API reference for {path}. {docstrings.plain_summary(module)}".strip(),
            # A page that only lists a few names is a worse search result than the pages it links to.
            noindex=not has_own_text and len(children) + len(contents) <= SHORT_LIST,
            nav=self._nav(NavGroup(parent_of(path) or "Packages", siblings)),
            crumbs=self._crumbs(path),
            moved=moved,
        )
        return self._render(page, blocks)

    def class_page(self, entry: Entry, interface: ClassInterface) -> Page:
        cls = entry.obj
        assert isinstance(cls, griffe.Class)
        blocks: list[Block] = [
            Header(entry.path, entry.kind, cls, [expression(base) for base in cls.bases]),
            Prose(f"```python\n{self.reference.import_line(entry)}\n```", cls),
        ]
        constructor: list[Block] = []
        if interface.init is not None:
            heading = Heading(2, f"{entry.path}.__init__", "Constructor")
            constructor += [heading, Signature(interface.signature), *_docstring(interface.init)]
        for block in _docstring(cls, skip=[field.name for field in interface.fields if not field.has_docstring]):
            describes_call = isinstance(block, Rows) and block.label != "Attributes" and has_args_section(cls)
            (constructor if constructor and describes_call else blocks).append(block)

        members = [
            member for member in entry.members if member.name != "__init__" and member.obj not in interface.fields
        ]
        methods = sorted(
            (member for member in members if member.obj.is_function),
            key=lambda method: (method.obj.is_special, bool(docstrings.deprecation(method.obj)), method.name),
        )
        method_index = _index(methods) if len(methods) > SHORT_LIST else []
        found = (self.reference.find(f"{cls.path}.{name}") for name in cls.inherited_members if name != "__init__")
        inherited = [member for member in found if member and member.obj not in interface.fields]
        blocks += [
            *self._guides(entry),
            *_section("Common methods", _index(self._common_methods(methods))),
            *constructor,
            *_section("Fields", _fields(entry.path, cls, interface)),
            *_section("Methods", [*method_index, *map(self._member, methods)]),
            *_section("Attributes", (self._member(member) for member in members if member.obj.is_attribute)),
            *_section("Inherited members", _index(inherited, lambda member: member.qualified_name)),
            *_section("Subclasses", _index(self.subclasses[entry])),
        ]

        on_landing_page = any(entry in entries for entries in [self.main, *self.groups.values()])
        page = Page(
            url=entry.url,
            title=entry.name,
            search_title=f"{entry.path if self.class_names[entry.name] > 1 else entry.name} class",
            description=f"API reference for {entry.path}. {docstrings.plain_summary(cls)}".strip(),
            nav=self._nav(None if on_landing_page else self._nearby_classes(entry)),
            crumbs=self._crumbs(entry.path),
        )
        return self._render(page, blocks)

    def _render(self, page: Page, blocks: Sequence[Block]) -> Page:
        renderer = replace(self.renderer, page_url=page.url)
        html, markdown = renderer.html(blocks), renderer.markdown(page.title, blocks)
        return replace(page, html=html, markdown=markdown, headings=list(_contents(blocks)))

    def _member(self, entry: Entry) -> Member:
        obj = entry.obj
        tags = [
            tag for tag in ("async", "classmethod", "staticmethod", "abstractmethod", "property") if tag in obj.labels
        ]
        if docstrings.decorator(obj, "asynccontextmanager"):
            tags = ["async context manager" if tag == "async" else tag for tag in tags]

        code = [] if entry.owner else [literal(self.reference.import_line(entry))]
        if isinstance(obj, griffe.Function) and obj.overloads:
            for overload in obj.overloads:
                comment = "# Deprecated\n" if docstrings.deprecation(overload) else ""
                code.append(literal(comment) + function_signature(overload))
        else:
            code.append(self.reference.signature(entry))
        return Member(
            entry, _title(entry), tags, [Signature(join("\n\n", code)), *_docstring(obj), *self._guides(entry)]
        )

    def _guides(self, entry: Entry) -> list[Block]:
        first_use: dict[str, Link] = {}
        for link in self.used_in.get(entry.path, ()):
            first_use.setdefault(link.url.partition("#")[0], link)
        # A guide whose title contains the name, such as Tools for `tool`, comes first.
        links = sorted(first_use.values(), key=lambda link: entry.name.lower() not in link.label.lower())
        return [Guides(links[:SHORT_LIST], links[SHORT_LIST:])] if links else []

    def _common_methods(self, methods: Sequence[Entry]) -> list[Entry]:
        """The methods that several guides use, for a class that has many."""
        uses = Counter(
            {
                method: len(self.used_in.get(method.path, ()))
                for method in methods
                if not docstrings.deprecation(method.obj)
            }
        )
        common = [method for method, count in uses.most_common(COMMON_METHODS) if count > 1]
        return common if len(methods) > COMMON_METHODS and len(common) > SHORT_LIST else []

    def _submodules(self, path: str) -> list[griffe.Module]:
        return [module for module in self.reference.modules.values() if parent_of(module.path) == path]

    def _nearby_classes(self, entry: Entry) -> NavGroup:
        module = parent_of(entry.path)
        classes = [other for _, other in sorted(self.reference.contents[module].items()) if other.obj.is_class]
        start = max(0, min(classes.index(entry) - SIDEBAR_CLASSES // 2, len(classes) - SIDEBAR_CLASSES))
        links = [Link(other.name, other.url) for other in classes[start : start + SIDEBAR_CLASSES]]
        return NavGroup(module, [Link("All classes", f"{url_of(module)}#classes"), *links])

    def _nav(self, nearby: NavGroup | None) -> list[NavGroup]:
        """The sidebar. It ends with `nearby`, or else with the landing page's groups."""
        overview = NavGroup(HOME.label, [Link("Overview", HOME.url), Link("All modules", f"{HOME.url}#all-modules")])
        main, *groups = (
            NavGroup(label, [Link(entry.name, entry.url) for entry in entries])
            for label, entries in {"Main classes": self.main, **self.groups}.items()
        )
        return [overview, main, nearby] if nearby else [overview, main, *groups]

    def _crumbs(self, path: str) -> list[Link]:
        parent = parent_of(path)
        return [*self._crumbs(parent), Link(self.reference.modules[parent].name, url_of(parent))] if parent else [HOME]


def reference_pages(
    reference: Reference,
    *,
    markdown: Callable[[str], str],
    used_in: Mapping[str, Sequence[Link]],
    external: Mapping[str, str],
    site_url: str,
    source_url: str,
) -> list[Page]:
    """Every page of the reference.

    Args:
        reference: What to document.
        markdown: Converts Markdown to HTML.
        used_in: The guides whose examples use each name, keyed by its dotted path.
        external: The URLs of other projects' names, from `load_inventories`.
        site_url: The site's URL, for the links in the Markdown version of each page.
        source_url: The base URL for links to source files.

    Raises:
        BuildError: A docstring or the configuration refers to a name that is not in the reference.
    """
    pages = _Pages(Renderer(reference, markdown, external, site_url.rstrip("/"), source_url), used_in)
    return [
        pages.landing_page(),
        *(pages.module_page(module) for module in reference.modules.values()),
        *(pages.class_page(entry, interface) for entry, interface in reference.classes.items()),
    ]
