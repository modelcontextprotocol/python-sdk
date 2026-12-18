"""Loads skills from directories and from memory.

Provisional: the extension is in Beta, so this API may change in a 2.x minor release.
"""

from __future__ import annotations

import hashlib
import logging
import mimetypes
import os
import textwrap
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any, final
from urllib.parse import quote

from mcp_types import Resource
from pydantic import ValidationError

from mcp.extensions.skills.types import MAX_RESOURCES_PER_SKILL, MAX_TOTAL_SIZE, Skill, SkillResource, is_skill_name

__all__ = ["SkillCatalog", "SkillDefinition", "SkillSource"]

logger = logging.getLogger(__name__)

_Files = dict[PurePosixPath, bytes]

# Python's own table, because the system's differs between machines.
_MIME_TYPES = {**mimetypes.MimeTypes().types_map[True], ".md": "text/markdown"}


@final
class SkillDefinition:
    """A skill written in Python, to pass to `Skills` or `SkillCatalog`. Needs the `mcp[skills]` extra.

    Args:
        name: Up to 64 lowercase letters, digits and hyphens.
        description: What the skill does and when to use it.
        instructions: The Markdown body of `SKILL.md`. Indentation common to every line is removed.
        files: The content of each supporting file, by its path within the skill.
        frontmatter: Other frontmatter fields, such as `license`. The values must be JSON serializable.

    Raises:
        ValueError: If the skill is invalid.
    """

    def __init__(
        self,
        *,
        name: str,
        description: str,
        instructions: str,
        files: Mapping[str, str | bytes] | None = None,
        frontmatter: Mapping[str, Any] | None = None,
    ) -> None:
        from mcp.extensions.skills._frontmatter import render_frontmatter  # PyYAML is optional

        files, frontmatter = files or {}, frontmatter or {}
        if not is_skill_name(name):
            raise ValueError(f"name {name!r} must be 1-64 lowercase letters, digits, or hyphens, like 'stock-import'")
        if "SKILL.md" in files:
            raise ValueError("files cannot include SKILL.md, which is created from instructions")
        if frontmatter.keys() & {"name", "description"}:
            raise ValueError("frontmatter cannot include name or description")

        header = render_frontmatter({"name": name, "description": description, **frontmatter})
        body = textwrap.dedent(instructions).strip("\n")
        files = {"SKILL.md": f"{header}\n{body}\n", **files}
        self._name = name
        self._catalog = SkillCatalog({name + "/" + path: content for path, content in files.items()})

    @property
    def name(self) -> str:
        """The skill's name."""
        return self._name


@final
class SkillCatalog:
    """A fixed set of skills, read once and held in memory. Needs the `mcp[skills]` extra.

    Every directory with a `SKILL.md` is a skill, and `refunds/SKILL.md` is served as
    `skill://refunds/SKILL.md`. An invalid `SKILL.md` inside another skill is served as a plain file.

    `Skills(catalog)` serves the catalog.

    Args:
        *sources: Each is a directory, a `SkillDefinition`, a mapping of `/`-separated paths to file
            contents, or another catalog. A directory can be a single skill or contain several. Its
            dotfiles and `__pycache__` are left out.
        follow_symlinks: Follow symlinks, including those that point outside the source directory.

    Raises:
        OSError: If a directory or one of its files cannot be read.
        ValueError: If a skill is invalid, a directory has no skills, or two sources have the same file.
    """

    skills: Mapping[str, Skill]
    """Each skill's entry, by the URI of its `SKILL.md`."""
    files: Mapping[str, str | bytes]
    """Each file's content, by path: `str` for UTF-8 text and `bytes` for anything else."""
    resources: Mapping[str, Resource]
    """Each file's resource metadata, by URI."""
    directories: Mapping[str, Sequence[Resource]]
    """Each directory's direct children, by the directory's URI."""

    def __init__(self, *sources: SkillSource, follow_symlinks: bool = False) -> None:
        data: _Files = {}
        for source in sources:
            for name, content in sorted(_read(source, follow_symlinks).items()):
                path = _relative_path(name)
                if path in data:
                    raise ValueError(f"{path} is in more than one source")
                data[path] = content.encode("utf-8") if isinstance(content, str) else content

        self.skills = {skill.uri: skill for skill in _find_skills(data)}
        self.files = {str(path): _text_or_bytes(content) for path, content in data.items()}
        self.resources = {_uri(path): self._describe(path) for path in data}

        directories: dict[str, dict[str, Resource]] = {}
        for path in data:
            child = self.resources[_uri(path)]
            # `resources/list` names a supporting file by its path, to be unique. A directory uses the filename.
            if child.uri not in self.skills:
                child = child.model_copy(update={"name": path.name})
            for folder in path.parents[:-1]:
                if folder in data:
                    raise ValueError(f"{folder} is both a file and a directory")
                directories.setdefault(_uri(folder), {})[child.uri] = child
                child = Resource(uri=_uri(folder), name=folder.name, mime_type="inode/directory")
        self.directories = {uri: list(children.values()) for uri, children in directories.items()}

    def _describe(self, path: PurePosixPath) -> Resource:
        uri = _uri(path)
        if skill := self.skills.get(uri):
            return Resource(uri=uri, name=skill.name, description=skill.description, mime_type="text/markdown")
        fallback = "text/plain" if isinstance(self.files[str(path)], str) else "application/octet-stream"
        return Resource(uri=uri, name=str(path), mime_type=_MIME_TYPES.get(path.suffix.lower(), fallback))


SkillSource = str | os.PathLike[str] | SkillDefinition | Mapping[str, str | bytes] | SkillCatalog
"""Where skills come from: a directory, a `SkillDefinition`, a mapping of paths to file contents, or a catalog."""


def _uri(path: PurePosixPath) -> str:
    # Escape only what a URI requires, since hosts also build these URIs from links in `SKILL.md`.
    authority, slash, rest = str(path).partition("/")
    return "skill://" + quote(authority, safe="!$&'()*+,;=") + slash + quote(rest, safe="/!$&'()*+,;=:@")


def _relative_path(path: str) -> PurePosixPath:
    if "/" not in path or "\\" in path or {"", ".", ".."} & set(path.split("/")):
        raise ValueError(f"{path!r} must be a relative path like 'my-skill/SKILL.md'")
    return PurePosixPath(path)


def _text_or_bytes(content: bytes) -> str | bytes:
    try:
        return content if b"\0" in content else content.decode("utf-8")
    except UnicodeDecodeError:
        return content


def _read(source: SkillSource, follow_symlinks: bool) -> Mapping[str, str | bytes]:
    if isinstance(source, SkillDefinition):
        return source._catalog.files  # pyright: ignore[reportPrivateUsage]
    if not isinstance(source, str | os.PathLike):
        return source.files if isinstance(source, SkillCatalog) else source
    root = Path(source).resolve()
    files = {path.relative_to(root).as_posix(): path.read_bytes() for path in _walk(root, follow_symlinks)}
    if not files:
        raise ValueError(f"No SKILL.md found under {root}")
    if "SKILL.md" in files:
        # Not `root.name`: if `source` is a link, its target may be called anything.
        name = Path(os.path.abspath(source)).name
        return {f"{name}/{path}": content for path, content in files.items()}
    return files


def _walk(folder: Path, follow_symlinks: bool, in_skill: bool = False, above: tuple[Path, ...] = ()) -> Iterator[Path]:
    """Yield the files under the resolved path `folder` that belong to a skill."""
    if folder.resolve() in above:
        raise ValueError(f"{folder} is a symlink to a directory that contains it")
    paths = [path for path in folder.iterdir() if not path.name.startswith(".") and path.name != "__pycache__"]
    in_skill = in_skill or any(path.name == "SKILL.md" for path in paths)
    for path in paths:
        if not in_skill and not path.is_dir():
            continue
        # A link could publish any file on the machine. Resolving also catches Windows junctions.
        if not follow_symlinks and (path.is_symlink() or path.resolve() != path):
            raise ValueError(f"{path} is a symlink; use SkillCatalog(..., follow_symlinks=True) to follow it")
        if path.is_dir():
            yield from _walk(path, follow_symlinks, in_skill, (*above, folder.resolve()))
        elif path.is_file():
            yield path
        else:
            raise ValueError(f"{path} is not a regular file")


def _find_skills(files: _Files) -> Iterator[Skill]:
    folders: dict[PurePosixPath, _Files] = {path.parent: {} for path in files if path.name == "SKILL.md"}
    for path, content in files.items():
        # A nested skill's files also belong to the skills around it.
        owners = folders.keys() & path.parents
        if not owners:
            raise ValueError(f"{path} is not in a directory with a SKILL.md")
        for folder in owners:
            folders[folder][path] = content

    for folder, skill_files in folders.items():
        try:
            yield _build_skill(folder, skill_files)
        except ValueError as exc:
            reason = exc.errors()[0]["msg"].removeprefix("Value error, ") if isinstance(exc, ValidationError) else exc
            if folders.keys().isdisjoint(folder.parents):
                raise ValueError(f"{folder}/SKILL.md: {reason}") from None
            # Inside another skill it may just be a template.
            logger.warning("%s/SKILL.md is served only as a file: %s", folder, reason)


def _build_skill(folder: PurePosixPath, files: _Files) -> Skill:
    from mcp.extensions.skills._frontmatter import parse_frontmatter  # PyYAML is optional

    frontmatter = parse_frontmatter(files[folder / "SKILL.md"])
    if frontmatter.get("name") != folder.name:
        raise ValueError(f"name must be {folder.name!r}, to match its directory")
    # `Skill` doesn't validate the optional fields, but some hosts reject the whole listing if one is invalid.
    if not isinstance(frontmatter.get("license", ""), str):
        raise ValueError("license must be a string")
    if not isinstance(frontmatter.get("allowed-tools", ""), str):
        raise ValueError("allowed-tools must be a space-separated string, like 'Read Grep'")
    metadata = frontmatter.get("metadata", {})
    if not isinstance(metadata, dict) or not all(isinstance(value, str) for value in metadata.values()):
        raise ValueError("metadata must map names to strings; put numbers and booleans in quotes")
    if "compatibility" in frontmatter:
        compatibility = frontmatter["compatibility"]
        if not isinstance(compatibility, str) or not 1 <= len(compatibility) <= 500:
            raise ValueError("compatibility must be a string of 1 to 500 characters")
    if len(files) > MAX_RESOURCES_PER_SKILL or sum(map(len, files.values())) > MAX_TOTAL_SIZE:
        logger.warning("Skill %s is over 512 files or 16 MiB, so hosts may refuse to load it", folder)
    return Skill(
        uri=_uri(folder / "SKILL.md"),
        frontmatter=frontmatter,
        resources=[
            SkillResource(uri=_uri(path), digest=f"sha256:{hashlib.sha256(content).hexdigest()}", size=len(content))
            for path, content in files.items()
        ],
    )
