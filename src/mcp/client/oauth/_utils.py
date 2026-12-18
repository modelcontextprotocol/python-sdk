import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import TypeVar

_T = TypeVar("_T")


def digest(*values: object) -> str:
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def without_none(values: Mapping[str, _T | None]) -> dict[str, _T]:
    return {name: value for name, value in values.items() if value is not None}


def check_scopes(scopes: Sequence[str] | None) -> None:
    if isinstance(scopes, str):
        raise ValueError("Pass scopes as a list, not a string")


def scope_param(scopes: Sequence[str]) -> str | None:
    check_scopes(scopes)
    return " ".join(scopes) or None


def check_id(name: str, value: object) -> None:
    """Reject a missing ID, which would make different users or sessions look the same."""
    if not (isinstance(value, str) and value):
        raise ValueError(f"{name}= must be a non-empty string")
