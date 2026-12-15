"""Check a skill's files against its entry, however they were fetched."""

import hashlib
import posixpath
from urllib.parse import quote, unquote

from pydantic import JsonValue

from mcp.extensions.skills.types import Skill
from mcp.shared.path_security import is_absolute_path


class SkillVerificationError(ValueError):
    """A file is not what its skill's entry describes, and must not be used."""


def resolve_file(skill: Skill, path: str, *, allow_dynamic: bool = False) -> str:
    """Return the URI of one of a skill's files, or raise `SkillVerificationError`."""
    if skill.resources == "dynamic" and not allow_dynamic:
        raise SkillVerificationError(f"{skill.uri!r} is dynamic and has no digests; pass allow_dynamic=True to read it")

    root = skill.uri.removesuffix("SKILL.md")
    resources = [] if skill.resources == "dynamic" else skill.resources
    # Servers differ in what they escape, so match on the decoded path and return the URI as listed.
    listed = {unquote(resource.uri.removeprefix(root)): resource.uri for resource in resources}
    if len(listed) != len(resources):
        raise SkillVerificationError(f"the entry for {skill.uri!r} lists a file twice")

    is_link = path.startswith(root) or posixpath.normpath(path) not in listed
    decoded = unquote(path.removeprefix(root).partition("#")[0]) if is_link else path
    relative = posixpath.normpath(decoded)
    if "://" in decoded or "\\" in decoded or is_absolute_path(relative) or relative.split("/")[0] in (".", ".."):
        raise SkillVerificationError(f"{path!r} is not a file inside the skill {skill.uri!r}")

    if skill.resources == "dynamic":
        return root + quote(relative, safe="/!$&'()*+,;=:@")
    if relative not in listed:
        raise SkillVerificationError(f"{path!r} is not listed in the entry for {skill.uri!r}")
    return listed[relative]


def verify_file(skill: Skill, path: str, content: bytes, *, allow_dynamic: bool = False) -> None:
    """Check a file's size and digest, and the frontmatter of `SKILL.md`, against a skill's entry.

    Checking `SKILL.md` needs the `mcp[skills]` extra.

    Args:
        skill: The skill's entry.
        path: The file's path within the skill, a link to it from `SKILL.md`, or its full URI.
        content: The file's bytes.
        allow_dynamic: Accept a `"dynamic"` skill, whose files have no size or digest to check.

    Raises:
        SkillVerificationError: If the entry doesn't list the file, or the file doesn't match it.
    """
    uri = resolve_file(skill, path, allow_dynamic=allow_dynamic)
    if skill.resources != "dynamic":
        [listed] = [resource for resource in skill.resources if resource.uri == uri]
        if len(content) != listed.size:
            raise SkillVerificationError(f"{uri!r} is {len(content)} bytes, but its entry says {listed.size}")
        if f"sha256:{hashlib.sha256(content).hexdigest()}" != listed.digest:
            raise SkillVerificationError(f"{uri!r} does not match the digest in its entry")

    if uri == skill.uri:
        from mcp.extensions.skills._frontmatter import parse_frontmatter  # PyYAML is optional

        try:
            frontmatter = parse_frontmatter(content)
        except ValueError as exc:
            raise SkillVerificationError(f"{uri!r} is invalid: {exc}") from exc
        if not _same_json(frontmatter, skill.frontmatter):
            raise SkillVerificationError(f"{uri!r} does not match the frontmatter in its entry")


def _same_json(a: JsonValue, b: JsonValue) -> bool:
    """Like `==`, except that `true` is not `1`."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same_json(a[key], b[key]) for key in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same_json, a, b))
    return a == b and isinstance(a, bool) == isinstance(b, bool)
