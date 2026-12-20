"""Find the SDK's names in an example by type inference, so that `mcp.tool` links to `MCPServer.tool`."""

# Jedi has no type annotations.
# pyright: basic

import hashlib
import os
import sys
import tempfile
from itertools import accumulate
from pathlib import Path

import jedi
from jedi.api.classes import Name
from pydantic import TypeAdapter

from docs_site.reference.entries import Reference

Occurrence = tuple[int, int, str]
"""The start and end of a name in the code, and its path in the reference."""

_occurrences = TypeAdapter(list[Occurrence])

# The examples are unrelated files, not edits of one file.
jedi.settings.fast_parser = False
# Guessing a parameter's type from its callers can produce a wrong link.
jedi.settings.dynamic_params = False


class SymbolFinder:
    """Inference is slow, so its results are kept in `.cache/` until the SDK's source changes."""

    def __init__(self, reference: Reference) -> None:
        self._packages = reference.packages
        # The documented packages come first, in case another copy of them is installed.
        search_path = [*(str(package.parent) for package in self._packages), *sys.path]
        self._project = jedi.Project(reference.root, sys_path=search_path)
        self._paths: dict[tuple[str, str | None, str], str] = {
            (str(entry.obj.filepath), entry.owner and entry.owner.name, entry.name): entry.path
            for entry in reference.entries.values()
            if entry.path in reference.symbols
        }
        self._names = {name for _, _, name in self._paths}

        digest = hashlib.sha256(" ".join(sorted(reference.symbols)).encode())
        for file in [Path(__file__), *sorted(file for package in self._packages for file in package.rglob("*.py"))]:
            digest.update(file.read_bytes())
        self._cache = reference.root / ".cache" / "symbols" / digest.hexdigest()[:16]
        self._cache.mkdir(parents=True, exist_ok=True)

    def find(self, code: str) -> list[Occurrence]:
        """Each name in the code that has exactly one definition, if that definition is in the reference."""
        if "import" not in code or not any(package.name in code for package in self._packages):
            return []
        file = self._cache / f"{hashlib.sha256(code.encode()).hexdigest()[:16]}.json"
        if not file.exists():
            # Another build process may read the file, so it must never be half written.
            partial = file.with_suffix(f".{os.getpid()}")
            partial.write_bytes(_occurrences.dump_json(self._infer(code)))
            partial.replace(file)
        return _occurrences.validate_json(file.read_bytes())

    def _infer(self, code: str) -> list[Occurrence]:
        line_starts = [0, *accumulate(len(line) + 1 for line in code.split("\n"))]
        occurrences: set[Occurrence] = set()
        # Jedi's own disk cache is not safe to share between build processes.
        with tempfile.TemporaryDirectory() as directory:
            jedi.settings.cache_directory = directory
            script = jedi.Script(code, project=self._project, environment=jedi.InterpreterEnvironment())
            for name in script.get_names(all_scopes=True, references=True):
                assert name.line is not None and name.column is not None
                start = line_starts[name.line - 1] + name.column
                end = start + len(name.name)
                is_keyword_argument = code.startswith("=", end)
                if name.name in self._names and not is_keyword_argument:
                    paths = {self._path(definition) for definition in name.goto(follow_imports=True)}
                    if len(paths) == 1 and (path := paths.pop()):
                        occurrences.add((start, end, path))
        return sorted(occurrences)

    def _path(self, definition: Name) -> str | None:
        if definition.type in ("module", "namespace", "param") or definition.module_path is None:
            return None
        parent = definition.parent()
        owner = None if parent is None or parent.type == "module" else parent.name
        return self._paths.get((str(definition.module_path), owner, definition.name))
