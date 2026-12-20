"""Read the source with griffe, and decide which names are in the reference and at which URLs.

A name is listed if it has no leading underscore, and it has a docstring or is in a package's `__all__`.
"""

import ast
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import griffe
from pydantic import BaseModel

from docs_site.model import BuildError, Symbol
from docs_site.reference import docstrings
from docs_site.reference.classes import ClassInterface, base_names, class_interface
from docs_site.reference.signatures import Code, attribute_signature, function_signature, plain

Definition = griffe.Class | griffe.Function | griffe.Attribute


class ReferenceConfig(BaseModel, extra="forbid", frozen=True):
    packages: list[Path]
    """The directories of the packages to document."""
    public_constructors: list[str] = []
    """Classes that users construct. All their constructor parameters and fields are listed."""
    public_fields: list[str] = []
    """Classes that the SDK constructs and users read. All their fields are listed."""
    exclude: list[str] = []
    """Modules and constructors (`path.Class.__init__`) to leave out."""
    mirrors: dict[str, str] = {}
    """Modules that re-export a whole package. Import lines use the module, but only the package gets pages."""
    inventories: list[str] = []
    """The `objects.inv` URLs of the other projects that signatures link to."""
    main: dict[str, str] = {}
    """The classes at the top of the landing page, each with a description."""
    groups: dict[str, list[str]] = {}
    """The other names on the landing page and in the sidebar, by heading."""


@dataclass(eq=False)
class Entry:
    """One documented class, function or attribute."""

    obj: Definition
    path: str
    """The public path it is documented at. `obj.path` can be in a private module."""
    url: str
    owner: "Entry | None" = None
    """The class, for a class member."""
    members: list["Entry"] = field(default_factory=list["Entry"])
    import_paths: list[str] = field(default_factory=list[str])

    @property
    def name(self) -> str:
        return self.obj.name

    @property
    def qualified_name(self) -> str:
        return f"{self.owner.name}.{self.name}" if self.owner else self.name

    @property
    def kind(self) -> str:
        if isinstance(self.obj, griffe.Class):
            if any(name.endswith(("Error", "Exception", "Warning")) for name in base_names(self.obj)):
                return "exception"
            return "protocol" if any(str(base).split("[")[0] == "Protocol" for base in self.obj.bases) else "class"
        if self.obj.is_function:
            return "method" if self.owner else "function"
        if self.owner or not self.name[0].isupper():
            return "property" if "property" in self.obj.labels else "attribute"
        return "constant" if self.name.isupper() else "type alias"


def url_of(path: str) -> str:
    """The URL of a module's or class's page."""
    return f"/api/{path.replace('.', '/')}/"


def parent_of(path: str) -> str:
    return path.rpartition(".")[0]


def _rename(path: str, old: str, new: str) -> str:
    return new + path.removeprefix(old) if path.startswith(f"{old}.") else path


def _definition(member: griffe.Object | griffe.Alias) -> griffe.Object:
    return member.final_target if isinstance(member, griffe.Alias) else member


def _example_imports(root: Path) -> Counter[str]:
    """How many times the examples import each dotted path."""
    return Counter(
        f"{node.module}.{alias.name}"
        for file in (root / "docs_src").rglob("*.py")
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    )


class Reference:
    """Everything that the API reference documents."""

    def __init__(self, root: Path, config: ReferenceConfig) -> None:
        self.root = root.resolve()
        self.config = config
        self.packages = [self.root / package for package in config.packages]
        self._loader = griffe.GriffeLoader(
            search_paths=[package.parent for package in self.packages],
            docstring_parser="google",
            docstring_options=griffe.GoogleOptions(warnings=False),
            allow_inspection=False,
        )
        loaded = [self._loader.load(package.name, try_relative_path=False) for package in self.packages]
        self._loader.resolve_aliases(external=False)
        modules = (module for package in loaded for module in self._public_modules(package))
        self.modules = {module.path: module for module in sorted(modules, key=lambda module: module.path)}

        self.entries: dict[str, Entry] = {}
        """Every entry, keyed by the dotted path of its definition."""
        self.contents: dict[str, dict[str, Entry]] = {path: {} for path in self.modules}
        """The entries that each module defines or re-exports, by the name they have there."""
        self.classes: dict[Entry, ClassInterface] = {}
        self._example_imports = _example_imports(self.root)

        self._add_module_members()
        self._public_constructors = {
            self.require(path, "reference.public_constructors") for path in config.public_constructors
        }
        self._public_fields = {self.require(path, "reference.public_fields") for path in config.public_fields}
        for entry in list(self.entries.values()):
            if isinstance(entry.obj, griffe.Class):
                self._add_class_members(entry, entry.obj)
        self.symbols = {entry.path: self._symbol(entry) for entry in self.entries.values() if entry.name != "__init__"}

    def find(self, path: str) -> Entry | None:
        """The entry that a dotted path leads to, through any re-exports."""
        for mirror, package in self.config.mirrors.items():
            path = _rename(path, mirror, package)
        try:
            return self.entries.get(_definition(self._loader.modules_collection[path]).path) if path else None
        except (KeyError, griffe.AliasResolutionError):
            return None

    def require(self, path: str, needed_by: str) -> Entry:
        if (entry := self.find(path)) is None:
            raise BuildError(f"{needed_by}: {path} is not in the API reference")
        return entry

    def signature(self, entry: Entry) -> Code:
        if isinstance(entry.obj, griffe.Function):
            return function_signature(entry.obj)
        if isinstance(entry.obj, griffe.Attribute):
            return attribute_signature(entry.obj)
        return self.classes[entry].signature

    def import_line(self, entry: Entry) -> str:
        """The import that the examples use most, or else the shortest one."""
        paths = (entry.owner or entry).import_paths
        for mirror, package in self.config.mirrors.items():
            paths = [_rename(path, package, mirror) for path in paths if path.startswith(f"{package}.")] or paths
        module, _, name = min(paths, key=lambda path: (-self._example_imports[path], path.count("."))).rpartition(".")
        return f"from {module} import {name}"

    def _public_modules(self, obj: griffe.Object | griffe.Alias) -> Iterator[griffe.Module]:
        excluded = obj.name.startswith("_") or obj.path in self.config.exclude or obj.path in self.config.mirrors
        if isinstance(obj, griffe.Module) and not excluded:
            yield obj
            for member in obj.members.values():
                yield from self._public_modules(member)

    def _public_members(self, module: griffe.Module) -> Iterator[tuple[str, Definition]]:
        exports = {str(name) for name in module.exports or ()}
        if missing := exports - module.members.keys():
            raise BuildError(f"{module.path}: __all__ has names that the module doesn't define: {sorted(missing)}")
        for name, member in module.members.items():
            if name.startswith("_") or (member.is_alias and name not in exports):
                continue
            try:
                obj = _definition(member)
            except griffe.AliasResolutionError as error:
                raise BuildError(f"{member.path} is exported from outside the documented packages") from error
            if isinstance(obj, Definition) and (obj.has_docstrings or name in exports):
                yield name, obj

    def _add_module_members(self) -> None:
        import_paths: defaultdict[Definition, list[str]] = defaultdict(list)
        for module in self.modules.values():
            for name, obj in self._public_members(module):
                import_paths[obj].append(f"{module.path}.{name}")

        for obj, paths in import_paths.items():
            if not (obj.has_docstrings or any(self.modules[parent_of(path)].is_init_module for path in paths)):
                continue
            # Document it once, in the public module nearest to its definition.
            path = max(paths, key=lambda path: (obj.path.startswith(f"{parent_of(path)}."), path.count(".")))
            url = url_of(path) if obj.is_class else f"{url_of(parent_of(path))}#{path}"
            entry = self.entries[obj.path] = Entry(obj, path, url, import_paths=paths)
            for module_path, _, name in (path.rpartition(".") for path in paths):
                self.contents[module_path][name] = entry

    def _add_class_members(self, entry: Entry, cls: griffe.Class) -> None:
        top_level = any(path.count(".") == 1 for path in entry.import_paths)
        interface = self.classes[entry] = class_interface(
            cls,
            public_constructor=top_level or entry in self._public_constructors,
            public_fields=entry in self._public_fields,
            hide_constructor=any(f"{path}.__init__" in self.config.exclude for path in entry.import_paths),
        )
        for obj in cls.members.values():
            if isinstance(obj, griffe.Function | griffe.Attribute) and not obj.is_private:
                if obj.has_docstring or obj in interface.fields:
                    path = f"{entry.path}.{obj.name}"
                    member = self.entries[obj.path] = Entry(obj, path, f"{entry.url}#{path}", owner=entry)
                    entry.members.append(member)

    def _symbol(self, entry: Entry) -> Symbol:
        return Symbol(
            path=entry.path,
            name=entry.qualified_name,
            kind=entry.kind,
            url=entry.url,
            signature=plain(self.signature(entry)),
            summary=docstrings.plain_summary(entry.obj),
            import_line=self.import_line(entry),
        )
