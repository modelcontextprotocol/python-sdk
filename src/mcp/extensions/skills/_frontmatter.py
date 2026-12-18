"""Converts between the YAML frontmatter of a `SKILL.md` and JSON.

A skill only loads if server and host read its frontmatter identically. `yaml.safe_load` follows
YAML 1.1, where `yes` is a boolean and `2026-01-01` a date, so PyYAML only parses the syntax
here and values are typed by the YAML 1.2 core schema.
"""

import json
import math
import re
from collections.abc import Iterator
from typing import Any

from pydantic import JsonValue

try:
    import yaml
except ImportError as exc:
    raise ImportError("Reading SKILL.md needs PyYAML. Install 'mcp[skills]', or launch with --with pyyaml") from exc

# Hosts parse frontmatter from untrusted servers, so limit its length and nesting depth.
_MAX_LENGTH = 65_536
_MAX_DEPTH = 32

_BLOCK = re.compile(r"\ufeff?(---[ \t]*\r?\n.*?)^---[ \t]*\r?$", re.DOTALL | re.MULTILINE)


def parse_frontmatter(content: bytes) -> dict[str, JsonValue]:
    """Return the frontmatter of a `SKILL.md`, or raise `ValueError`."""
    block = _BLOCK.match(content.decode("utf-8"))
    if block is None:
        raise ValueError("the file must start with YAML frontmatter between two '---' lines")
    if len(block[1]) > _MAX_LENGTH:
        raise ValueError(f"frontmatter is longer than {_MAX_LENGTH} characters")
    # YAML parsers disagree about these characters, so a field could be hidden from one of them.
    if ambiguous := re.search(r"[\x85\u2028\u2029\ufeff]|\r(?!\n)", block[1]):
        raise ValueError(f"frontmatter cannot contain {ambiguous[0]!r}")
    try:
        documents = _children(_events(block[1]), depth=0)
    except (yaml.YAMLError, UnicodeError, OverflowError) as exc:
        raise ValueError(f"frontmatter is not valid YAML: {exc}") from exc
    if len(documents) != 1 or not isinstance(documents[0], dict):
        raise ValueError("frontmatter must be a YAML mapping")
    return documents[0]


class _Dumper(yaml.SafeDumper):
    def represent_str(self, data: str) -> yaml.ScalarNode:
        # PyYAML would leave `1e3` unquoted, which is a number in YAML 1.2.
        style = None if re.fullmatch(r"[a-z][a-z0-9-]+", data) else '"'
        return yaml.ScalarNode("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _Dumper.represent_str)


def render_frontmatter(fields: dict[str, JsonValue]) -> str:
    """Return a frontmatter block that YAML 1.1 and 1.2 both read as `fields`."""
    # Copying through JSON leaves nothing that PyYAML would write as an alias or a tag.
    fields = json.loads(json.dumps(fields))
    text = yaml.dump(fields, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=_MAX_LENGTH)
    return f"---\n{text}---\n"


def _events(text: str) -> Iterator[yaml.Event]:
    # Prefer libyaml: the pure Python parser rejects some valid YAML, such as a tab in a value.
    loader: Any = getattr(yaml, "CBaseLoader", yaml.BaseLoader)
    return iter(loader(text).get_event, None)


def _children(events: Iterator[yaml.Event], depth: int, *, keyed: bool = False) -> list[JsonValue]:
    """Read values up to the end of the current collection. If `keyed`, every other one is a key."""
    if depth > _MAX_DEPTH:
        raise ValueError("frontmatter is nested too deeply")
    values: list[JsonValue] = []
    for event in events:
        if isinstance(event, yaml.CollectionEndEvent):
            break
        if isinstance(event, yaml.AliasEvent) or getattr(event, "tag", None):
            raise ValueError("frontmatter cannot use YAML aliases or tags")
        if isinstance(event, yaml.ScalarEvent):
            event.value.encode("utf-8")  # Raises for an escaped surrogate, which could not be sent.
            is_key = keyed and len(values) % 2 == 0
            values.append(event.value if is_key or event.style else _unquoted(event.value))
        elif isinstance(event, yaml.SequenceStartEvent):
            values.append(_children(events, depth + 1))
        elif isinstance(event, yaml.MappingStartEvent):
            values.append(_mapping(_children(events, depth + 1, keyed=True)))
    return values


def _mapping(items: list[JsonValue]) -> dict[str, JsonValue]:
    mapping: dict[str, JsonValue] = {}
    for key, value in zip(items[::2], items[1::2]):
        if not isinstance(key, str) or key in mapping:
            raise ValueError(f"frontmatter key {key!r} must be a unique string")
        mapping[key] = value
    return mapping


def _unquoted(text: str) -> JsonValue:
    """Type an unquoted scalar: https://yaml.org/spec/1.2.2/#1032-tag-resolution."""
    if text in ("", "~", "null", "Null", "NULL"):
        return None
    if text in ("true", "True", "TRUE", "false", "False", "FALSE"):
        return text.lower() == "true"
    if re.fullmatch(r"[-+]?[0-9]+", text):
        return int(text)
    if re.fullmatch(r"0o[0-7]+|0x[0-9a-fA-F]+", text):
        return int(text, 0)
    if re.fullmatch(r"[-+]?(\.[0-9]+|[0-9]+(\.[0-9]*)?)([eE][-+]?[0-9]+)?", text):
        if math.isfinite(number := float(text)):
            return number
    elif not re.fullmatch(r"[-+]?\.(inf|Inf|INF)|\.(nan|NaN|NAN)", text):
        return text
    raise ValueError(f"frontmatter value {text} is not a JSON number; put it in quotes")
