"""A fixed set of skills, and the request handlers that serve it.

Provisional: the extension is in Beta, so this API may change in a 2.x minor release.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import mimetypes
import os
from collections.abc import Iterator, Mapping
from pathlib import Path, PurePosixPath
from typing import Any, TypeVar, final
from urllib.parse import quote, unquote

from mcp_types import (
    INVALID_PARAMS,
    BlobResourceContents,
    ListResourcesResult,
    PaginatedRequestParams,
    ReadResourceRequestParams,
    ReadResourceResult,
    Resource,
    TextResourceContents,
)
from pydantic import ValidationError

from mcp.extensions.skills.types import (
    MAX_RESOURCES_PER_SKILL,
    MAX_TOTAL_SIZE,
    GetSkillParams,
    GetSkillResult,
    ListSkillsParams,
    ListSkillsResult,
    ReadDirectoryParams,
    ReadDirectoryResult,
    Skill,
    SkillResource,
)
from mcp.server.context import ServerRequestContext
from mcp.shared.exceptions import MCPError

__all__ = ["SkillCatalog", "SkillSource"]

logger = logging.getLogger(__name__)

_T = TypeVar("_T")
_Files = dict[PurePosixPath, bytes]

# Python's own table, because the system's differs between machines.
_MIME_TYPES = {**mimetypes.MimeTypes().types_map[True], ".md": "text/markdown"}


@final
class SkillCatalog:
    """A fixed set of skills, read once and held in memory. Needs the `mcp[skills]` extra.

    Every folder with a `SKILL.md` is a skill, and `refunds/SKILL.md` is served as
    `skill://refunds/SKILL.md`. An invalid `SKILL.md` inside another skill is served as a plain file.

    `Skills(catalog)` serves the catalog. On a low-level `Server`, also register `list_resources`
    and `read_resource` to serve the files.

    Args:
        *sources: Each is a directory, a mapping of `/`-separated paths to file contents, or another
            catalog. A directory may hold skills or be one. Its dotfiles and `__pycache__` are left out.
        follow_symlinks: Follow links inside the directories, wherever they lead.

    Raises:
        OSError: If a directory or one of its files cannot be read.
        ValueError: If a skill is invalid, a directory has no skills, or two sources have the same file.
    """

    skills: Mapping[str, Skill]
    """Each skill's entry, by the URI of its `SKILL.md`."""
    files: Mapping[str, str | bytes]
    """Each file's content, by path: `str` for UTF-8 text and `bytes` for anything else."""
    resources: Mapping[str, Resource]
    """Each file's resource metadata, by URI, in the same order as `files`."""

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

        self._directories: dict[str, dict[str, Resource]] = {}
        for path in data:
            child = self.resources[_uri(path)]
            for folder in path.parents[:-1]:
                self._directories.setdefault(_uri(folder), {})[child.uri] = child
                child = Resource(uri=_uri(folder), name=folder.name, mime_type="inode/directory")

    async def list_skills(self, ctx: ServerRequestContext[Any, Any], params: ListSkillsParams) -> ListSkillsResult:
        """The `skills/list` handler, for `Skills`."""
        return ListSkillsResult(skills=list(self.skills.values()))

    async def get_skill(self, ctx: ServerRequestContext[Any, Any], params: GetSkillParams) -> GetSkillResult:
        """The `skills/get` handler, for `Skills`."""
        return GetSkillResult(skill=_lookup(self.skills, "skill", params.uri))

    async def read_directory(
        self, ctx: ServerRequestContext[Any, Any], params: ReadDirectoryParams
    ) -> ReadDirectoryResult:
        """The `resources/directory/read` handler, for `Skills`."""
        return ReadDirectoryResult(resources=list(_lookup(self._directories, "directory", params.uri).values()))

    async def list_resources(
        self, ctx: ServerRequestContext[Any, Any], params: PaginatedRequestParams | None
    ) -> ListResourcesResult:
        """The `resources/list` handler, for a low-level `Server`."""
        return ListResourcesResult(resources=list(self.resources.values()))

    async def read_resource(
        self, ctx: ServerRequestContext[Any, Any], params: ReadResourceRequestParams
    ) -> ReadResourceResult:
        """The `resources/read` handler, for a low-level `Server`."""
        mime_type = _lookup(self.resources, "resource", params.uri).mime_type
        content = self.files[unquote(params.uri.removeprefix("skill://"))]
        if isinstance(content, str):
            item = TextResourceContents(uri=params.uri, mime_type=mime_type, text=content)
        else:
            item = BlobResourceContents(uri=params.uri, mime_type=mime_type, blob=base64.b64encode(content).decode())
        return ReadResourceResult(contents=[item])

    def _describe(self, path: PurePosixPath) -> Resource:
        uri = _uri(path)
        if skill := self.skills.get(uri):
            return Resource(uri=uri, name=skill.name, description=skill.description, mime_type="text/markdown")
        fallback = "text/plain" if isinstance(self.files[str(path)], str) else "application/octet-stream"
        return Resource(uri=uri, name=path.name, mime_type=_MIME_TYPES.get(path.suffix.lower(), fallback))


SkillSource = str | os.PathLike[str] | Mapping[str, str | bytes] | SkillCatalog
"""Where skills come from: a directory, a mapping of paths to file contents, or a catalog."""


def _lookup(items: Mapping[str, _T], kind: str, uri: str) -> _T:
    if uri not in items:
        raise MCPError(code=INVALID_PARAMS, message=f"Unknown {kind}: {uri}", data={"uri": uri})
    return items[uri]


def _uri(path: PurePosixPath) -> str:
    # Escape only what a URI requires, since hosts also build these URIs from links in `SKILL.md`.
    return "skill://" + quote(str(path), safe="/!$&'()*+,;=")


def _relative_path(path: str) -> PurePosixPath:
    if "/" not in path or {"", ".", ".."} & set(path.split("/")):
        raise ValueError(f"{path!r} must be a relative path like 'my-skill/SKILL.md'")
    return PurePosixPath(path)


def _text_or_bytes(content: bytes) -> str | bytes:
    try:
        return content if b"\0" in content else content.decode("utf-8")
    except UnicodeDecodeError:
        return content


def _read(source: SkillSource, follow_symlinks: bool) -> Mapping[str, str | bytes]:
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


def _walk(folder: Path, follow_symlinks: bool, in_skill: bool = False) -> Iterator[Path]:
    """Yield the files under the resolved path `folder` that belong to a skill."""
    paths = [path for path in folder.iterdir() if not path.name.startswith(".") and path.name != "__pycache__"]
    in_skill = in_skill or any(path.name == "SKILL.md" for path in paths)
    for path in paths:
        if not in_skill and not path.is_dir():
            continue
        # A link could publish any file on the machine. Resolving also catches Windows junctions.
        if not follow_symlinks and (path.is_symlink() or path.resolve() != path):
            raise ValueError(f"{path} is a link; use SkillCatalog(..., follow_symlinks=True) to follow it")
        if path.is_dir():
            yield from _walk(path, follow_symlinks, in_skill)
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
            raise ValueError(f"{path} is not in a folder with a SKILL.md")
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
        raise ValueError(f"name must be {folder.name!r}, to match its folder")
    # `Skill` tolerates these two from other servers, but stricter hosts reject the whole listing.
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
