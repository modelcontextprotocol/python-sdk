"""Wire types and SEP-2640 conformance checks for the Skills extension.

Provisional: the extension is in Beta, so this API may change in a 2.x minor release.

Shared by the server (`mcp.extensions.skills.server`) and client (`mcp.extensions.skills.client`).
See https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2640.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal
from urllib.parse import SplitResult, unquote, urlsplit

from mcp_types import CacheableResult, PaginatedRequestParams, PaginatedResult, RequestParams, Resource
from mcp_types._wire_base import enable_collection_fail_fast
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, GetCoreSchemaHandler, model_validator
from pydantic.alias_generators import to_camel
from pydantic_core import CoreSchema

from mcp import Method
from mcp.shared.uri_template import DEFAULT_MAX_URI_LENGTH

__all__ = [
    "Frontmatter",
    "SkillResource",
    "SkillResources",
    "Skill",
    "ListSkillsRequestParams",
    "ListSkillsResult",
    "GetSkillRequestParams",
    "GetSkillResult",
    "ReadResourceDirectoryRequestParams",
    "ReadResourceDirectoryResult",
    "LIST_SKILLS",
    "GET_SKILL",
    "READ_RESOURCE_DIRECTORY",
]

EXTENSION_ID = "io.modelcontextprotocol/skills"
"""The Skills extension identifier, advertised under `ServerCapabilities.extensions`."""

MAX_RESOURCES_PER_SKILL = 512
"""SEP-2640's limit on the number of files in a skill (`SKILL.md` included).

Servers SHOULD NOT exceed it, but hosts MAY support larger skills, so `Skill` does not enforce it."""

MAX_TOTAL_SIZE = 16 * 1024 * 1024
"""SEP-2640's limit on the total size of a skill's files (16 MiB).

As with `MAX_RESOURCES_PER_SKILL`, `Skill` does not enforce it."""

_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def _check_digest(value: str) -> str:
    if not _DIGEST_RE.fullmatch(value):
        raise ValueError(f"invalid SHA-256 digest {value!r}; expected 'sha256:' + 64 lowercase hex characters")
    return value


class _SkillModel(BaseModel):
    """Base for Skills value types: matches `mcp_types`' internal `MCPModel` config.

    `MCPModel` itself isn't public; every field defined below is already a
    single word, so this only matters if a future field needs camelCase.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    @classmethod
    def __get_pydantic_core_schema__(cls, source: type[BaseModel], handler: GetCoreSchemaHandler) -> CoreSchema:
        return enable_collection_fail_fast(handler(source))


class SkillResource(_SkillModel):
    """One file in a skill's manifest: `{uri, digest, size}`.

    Validation fails if `digest` isn't `sha256:` + 64 lowercase hex characters,
    or if `size` is negative.
    """

    uri: str
    digest: Annotated[str, AfterValidator(_check_digest)]
    """SHA-256 digest of the file's raw bytes, formatted `sha256:{64 hex chars}`."""
    size: Annotated[int, Field(ge=0)]
    """Length in bytes of the file's raw content."""


Frontmatter = dict[str, Any]
"""A skill's `SKILL.md` YAML frontmatter, rendered verbatim as JSON."""

SkillResources = list[SkillResource] | Literal["dynamic"]
"""Every file in a skill, or `"dynamic"` if the files have no stable digests."""


class Skill(_SkillModel):
    """An entry returned by `skills/list` or `skills/get`.

    Constructing or parsing a `Skill` validates the frontmatter's `name` and `description`.
    Unless `resources` is `"dynamic"`, it must include `SKILL.md`, have no duplicates and
    list only files in the skill's directory. `Skill` does not enforce SEP-2640's
    recommended limits of 512 files and 16 MiB.
    """

    uri: str
    """Resource URI of the skill's `SKILL.md`."""
    frontmatter: Frontmatter
    resources: SkillResources
    meta: dict[str, Any] | None = Field(alias="_meta", default=None)
    """Opaque `_meta` the server attaches to this entry."""

    @property
    def name(self) -> str:
        """The skill's name. Two skills can share one, so identify a skill by its server and `uri`."""
        return self.frontmatter["name"]

    @property
    def description(self) -> str:
        """What the skill does and when to use it."""
        return self.frontmatter["description"]

    @model_validator(mode="after")
    def _check_conformance(self) -> Skill:
        name = skill_name_from_uri(self.uri)
        frontmatter_name = self.frontmatter.get("name")
        if not is_skill_name(frontmatter_name):
            raise ValueError(f"skill {self.uri!r} frontmatter name must be 1-64 lowercase letters, digits, or hyphens")
        if frontmatter_name != name:
            raise ValueError(
                f"skill {self.uri!r} frontmatter name {frontmatter_name!r} does not match URI name {name!r}"
            )
        description = self.frontmatter.get("description")
        if not isinstance(description, str) or not (1 <= len(description) <= 1024):
            raise ValueError(f"skill {self.uri!r} frontmatter description must contain 1 to 1024 characters")
        if self.resources == "dynamic":
            return self
        seen: set[str] = set()
        for resource in self.resources:
            _validate_resource_uri_in_skill(self.uri, resource.uri)
            if resource.uri in seen:
                raise ValueError(f"skill {self.uri!r} lists resource {resource.uri!r} more than once")
            seen.add(resource.uri)
        if self.uri not in seen:
            raise ValueError(f"skill {self.uri!r} resources does not include its own SKILL.md")
        return self


class ListSkillsRequestParams(PaginatedRequestParams):
    """Parameters for `skills/list`."""


class ListSkillsResult(PaginatedResult, CacheableResult):
    """Result of `skills/list`.

    Validation fails if two skills have the same `uri`.
    """

    skills: list[Skill]

    @model_validator(mode="after")
    def _check_unique_uris(self) -> ListSkillsResult:
        seen: set[str] = set()
        for skill in self.skills:
            if skill.uri in seen:
                raise ValueError(f"skills/list result lists skill {skill.uri!r} more than once")
            seen.add(skill.uri)
        return self


class GetSkillRequestParams(RequestParams):
    """Parameters for `skills/get`."""

    uri: str
    """URI of the skill's `SKILL.md`."""


class GetSkillResult(CacheableResult):
    """Result of `skills/get`."""

    skill: Skill


class ReadResourceDirectoryRequestParams(PaginatedRequestParams):
    """Parameters for `resources/directory/read`."""

    uri: str
    """URI of the directory resource whose direct children are listed."""


class ReadResourceDirectoryResult(PaginatedResult, CacheableResult):
    """Result of `resources/directory/read`."""

    resources: list[Resource]


LIST_SKILLS = Method("skills/list", ListSkillsRequestParams, ListSkillsResult)
"""The `skills/list` method. Pass it to `Client.request` to fetch a single page."""

GET_SKILL = Method("skills/get", GetSkillRequestParams, GetSkillResult)
"""The `skills/get` method."""

READ_RESOURCE_DIRECTORY = Method(
    "resources/directory/read", ReadResourceDirectoryRequestParams, ReadResourceDirectoryResult
)
"""The `resources/directory/read` method."""


def _check_length(role: str, uri: str) -> None:
    # Call this first: `urlsplit` caches its input, and the other errors repeat the URI.
    if len(uri) > DEFAULT_MAX_URI_LENGTH:
        raise ValueError(f"{role} is longer than {DEFAULT_MAX_URI_LENGTH} characters")


def _split_resource_uri(role: str, uri: str) -> SplitResult:
    """Split an absolute resource URI, which error messages refer to as `role`.

    Raises:
        ValueError: If `uri` is too long, has no scheme, has a query, a fragment or a control character,
            or has a `.`, `..` or empty segment once percent-decoded.
    """
    _check_length(role, uri)
    parts = urlsplit(uri)
    # `urlsplit` silently drops leading spaces, some control characters, and an empty query or fragment.
    if not parts.scheme or re.search(r"^ |[\x00-\x1f?#]", uri):
        raise ValueError(f"{role} {uri!r} is not a valid absolute resource URI")
    # The authority is the first skill path segment (SEP-2640), whether read whole or as a host.
    pieces = (parts.netloc, parts.hostname, parts.path.removeprefix("/"))
    # Windows also splits on backslashes.
    segments = [segment for piece in pieces if piece for segment in re.split(r"[/\\]", unquote(piece))]
    if "." in segments or ".." in segments:
        raise ValueError(f"{role} {uri!r} contains a traversal segment")
    # What follows an empty segment reads as an absolute path when joined onto a directory.
    if "" in segments:
        raise ValueError(f"{role} {uri!r} contains an empty segment")
    return parts


def is_skill_name(name: object) -> bool:
    """Whether `name` follows the Agent Skills naming rules."""
    return isinstance(name, str) and len(name) <= 64 and _NAME_RE.fullmatch(name) is not None


def skill_name_from_uri(uri: str) -> str:
    """Return the skill `name` encoded in a `SKILL.md` resource URI.

    Per SEP-2640 Resource Mapping, the final `<skill-path>` segment equals the
    skill's `name`; for a bare `skill://<name>/SKILL.md` (no organizational
    prefix) that segment is the authority.

    Raises:
        ValueError: If `uri` is not an absolute URI ending in `/SKILL.md`, or has a
            query, a fragment, a doubled slash or a traversal segment.
    """
    parts = _split_resource_uri("skill URI", uri)
    if not parts.path.endswith("/SKILL.md"):
        raise ValueError(f"skill URI {uri!r} must end in /SKILL.md")
    directory = parts.path[: -len("/SKILL.md")].strip("/")
    if directory:
        name = directory.rsplit("/", 1)[-1]
    else:
        name = parts.hostname or ""
    if not name:
        raise ValueError(f"skill URI {uri!r} has no skill name")
    return name


def _validate_resource_uri_in_skill(skill_uri: str, resource_uri: str) -> None:
    """Raise `ValueError` unless `resource_uri` names a file within `skill_uri`'s directory."""
    skill_parts = urlsplit(skill_uri)
    if resource_uri.endswith("/"):
        raise ValueError(f"resource URI {resource_uri!r} names a directory, not a file")
    resource_parts = _split_resource_uri("resource URI", resource_uri)
    if skill_parts.scheme != resource_parts.scheme or skill_parts.netloc != resource_parts.netloc:
        raise ValueError(f"resource URI {resource_uri!r} is outside the skill root {skill_uri!r}")
    root = skill_parts.path[: -len("/SKILL.md")]
    if resource_parts.path != skill_parts.path and not resource_parts.path.startswith(root + "/"):
        raise ValueError(f"resource URI {resource_uri!r} is outside the skill root {skill_uri!r}")


def parse_directory_uri(uri: str) -> tuple[str, str, str]:
    """Split a directory resource URI into `(scheme, netloc, path)`.

    Raises:
        ValueError: If `uri` has a trailing slash, a query, a fragment, a doubled slash
            or a traversal segment, or is otherwise not a valid absolute resource URI.
    """
    _check_length("directory URI", uri)
    if uri.endswith("/"):
        raise ValueError(f"directory URI {uri!r} must not have a trailing slash")
    parts = _split_resource_uri("directory URI", uri)
    return parts.scheme, parts.netloc, parts.path


def validate_directory_result(uri: str, result: ReadResourceDirectoryResult) -> None:
    """Validate that each entry in `result.resources` is a unique direct child of `uri`.

    It cannot check that the server listed every child.

    Raises:
        ValueError: If `uri` is malformed, or any entry is not a direct child,
            or two entries share a `uri`.
    """
    scheme, netloc, parent_path = parse_directory_uri(uri)
    seen_uris: set[str] = set()
    prefix = parent_path.rstrip("/") + "/" if parent_path.rstrip("/") else "/"
    for resource in result.resources:
        child = _split_resource_uri(f"directory {uri!r} child", resource.uri)
        if child.scheme != scheme or child.netloc != netloc:
            raise ValueError(f"resource {resource.uri!r} is not a child of directory {uri!r}")
        relative = child.path.removeprefix(prefix)
        if relative == child.path or not relative or "/" in relative:
            raise ValueError(f"resource {resource.uri!r} is not a direct child of directory {uri!r}")
        if resource.uri in seen_uris:
            raise ValueError(f"directory {uri!r} contains a duplicate child {resource.uri!r}")
        seen_uris.add(resource.uri)
