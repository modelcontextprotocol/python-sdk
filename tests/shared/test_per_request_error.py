"""Which exception groups `ungroup_per_request_error` unwraps. `tests/client/oauth/test_transports.py` tests its use."""

from dataclasses import dataclass

import pytest

from mcp.shared._per_request_error import PerRequestError, ungroup_per_request_error


def test_a_single_per_request_error_is_unwrapped_from_nested_groups_with_its_cause() -> None:
    """SDK-defined: each task group that the error passes through adds one group."""
    error, cause = PerRequestError(), OSError()
    error.__cause__ = cause

    with pytest.raises(PerRequestError) as exc_info, ungroup_per_request_error():
        raise ExceptionGroup("outer", [ExceptionGroup("inner", [error])])

    assert exc_info.value is error
    assert error.__cause__ is cause
    assert error.__context__ is None  # `ExitStack` hangs if the `__context__` chain has a cycle.


@pytest.mark.parametrize(
    "errors", [[ValueError()], [PerRequestError(), ValueError()]], ids=["other type", "two errors"]
)
def test_any_other_group_is_raised_unchanged(errors: list[Exception]) -> None:
    """SDK-defined: no exception is dropped, and callers that catch a group of another type still get one."""
    group = ExceptionGroup("group", errors)

    with pytest.raises(ExceptionGroup) as exc_info, ungroup_per_request_error():
        raise group

    assert exc_info.value is group


def test_a_frozen_exception_is_raised_unchanged() -> None:
    """SDK-defined: the exceptions of a custom transport pass through this, even without `auth=`."""

    @dataclass(frozen=True)
    class FrozenError(Exception):
        pass

    with pytest.raises(FrozenError), ungroup_per_request_error():
        raise FrozenError
