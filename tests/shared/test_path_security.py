"""Tests for filesystem path safety primitives."""

import sys
from pathlib import Path

import pytest

from mcp.shared.path_security import (
    PathEscapeError,
    contains_path_traversal,
    is_absolute_path,
    safe_join,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        # Safe: no traversal
        ("a/b/c", False),
        ("readme.txt", False),
        ("", False),
        (".", False),
        ("./a/b", False),
        # Safe: .. balanced by prior descent
        ("a/../b", False),
        ("a/b/../c", False),
        ("a/b/../../c", False),
        # Unsafe: net escape
        ("..", True),
        ("../etc", True),
        ("../../etc/passwd", True),
        ("a/../../b", True),
        ("./../../etc", True),
        # .. as substring, not component — safe
        ("1.0..2.0", False),
        ("foo..bar", False),
        ("..foo", False),
        ("foo..", False),
        # Backslash separator
        ("..\\etc", True),
        ("a\\..\\..\\b", True),
        ("a\\b\\c", False),
        # Mixed separators
        ("a/..\\..\\b", True),
    ],
)
def test_contains_path_traversal(value: str, expected: bool):
    assert contains_path_traversal(value) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        # Relative
        ("relative/path", False),
        ("file.txt", False),
        ("", False),
        (".", False),
        ("..", False),
        # POSIX absolute
        ("/", True),
        ("/etc/passwd", True),
        ("/a", True),
        # Windows drive
        ("C:", True),
        ("C:\\Windows", True),
        ("c:/foo", True),
        ("Z:\\", True),
        # Windows UNC / backslash-absolute
        ("\\\\server\\share", True),
        ("\\foo", True),
        # Windows drive-relative — discards the join base when drives differ
        ("C:relative", True),
        ("x:y", True),
        ("a:debug", True),
        # Not a drive: digit before colon
        ("1:foo", False),
        # Colon not in position 1
        ("ab:c", False),
        # Non-ASCII letter is not a drive letter
        ("Ω:namespace", False),
        ("é:foo", False),
    ],
)
def test_is_absolute_path(value: str, expected: bool):
    assert is_absolute_path(value) is expected


def test_safe_join_simple(tmp_path: Path):
    result = safe_join(tmp_path, "docs", "readme.txt")
    assert result == tmp_path / "docs" / "readme.txt"


def test_safe_join_resolves_relative_base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)
    result = safe_join(".", "file.txt")
    assert result == tmp_path / "file.txt"


def test_safe_join_rejects_dotdot_escape(tmp_path: Path):
    with pytest.raises(PathEscapeError, match="escapes base"):
        safe_join(tmp_path, "../../../etc/passwd")


def test_safe_join_rejects_balanced_then_escape(tmp_path: Path):
    with pytest.raises(PathEscapeError, match="escapes base"):
        safe_join(tmp_path, "a/../../etc")


def test_safe_join_allows_balanced_dotdot(tmp_path: Path):
    result = safe_join(tmp_path, "a/../b")
    assert result == tmp_path / "b"


def test_safe_join_rejects_absolute_part(tmp_path: Path):
    with pytest.raises(PathEscapeError, match="is absolute"):
        safe_join(tmp_path, "/etc/passwd")


def test_safe_join_rejects_absolute_in_later_part(tmp_path: Path):
    with pytest.raises(PathEscapeError, match="is absolute"):
        safe_join(tmp_path, "docs", "/etc/passwd")


def test_safe_join_rejects_windows_drive(tmp_path: Path):
    with pytest.raises(PathEscapeError, match="is absolute"):
        safe_join(tmp_path, "C:\\Windows\\System32")


def test_safe_join_rejects_null_byte(tmp_path: Path):
    with pytest.raises(PathEscapeError, match="null byte"):
        safe_join(tmp_path, "file\0.txt")


def test_safe_join_rejects_null_byte_in_later_part(tmp_path: Path):
    with pytest.raises(PathEscapeError, match="null byte"):
        safe_join(tmp_path, "docs", "file\0.txt")


def _create_dir_link(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target)
    except OSError as exc:  # pragma: lax no cover
        if sys.platform != "win32" or exc.winerror != 1314:  # ERROR_PRIVILEGE_NOT_HELD; a junction needs no privilege
            raise
        import _winapi

        _winapi.CreateJunction(str(target), str(link))


def test_safe_join_rejects_symlink_escape(tmp_path: Path):
    outside = tmp_path / "outside"
    outside.mkdir()
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    _create_dir_link(sandbox / "escape", outside)

    with pytest.raises(PathEscapeError, match="escapes base"):
        safe_join(sandbox, "escape", "secret.txt")


def test_safe_join_base_equals_target(tmp_path: Path):
    # Joining nothing (or ".") should return the base itself
    assert safe_join(tmp_path) == tmp_path
    assert safe_join(tmp_path, ".") == tmp_path


def test_path_escape_error_is_value_error():
    with pytest.raises(ValueError):
        safe_join("/tmp", "/etc")


def test_safe_join_deep_nonexistent_path(tmp_path: Path):
    """Deep non-existent paths resolve accurately without an artificial length cap."""
    deep = "/".join(["a"] * 5000)
    expected = tmp_path.resolve().joinpath(*(["a"] * 5000))
    assert safe_join(tmp_path, deep) == expected


def test_safe_join_rejects_sibling_prefix_directory(tmp_path: Path):
    """A sibling directory sharing the base path as a string prefix still escapes."""
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    sibling = tmp_path / "sandbox_other"
    sibling.mkdir()
    with pytest.raises(PathEscapeError) as exc_info:
        safe_join(sandbox, "..", "sandbox_other", "secret.txt")
    assert str(exc_info.value) == f"Path {sibling.resolve() / 'secret.txt'} escapes base {sandbox.resolve()}"


def test_safe_join_repeated_existing_and_missing_segments(tmp_path: Path):
    """Bouncing via '..' across existing and missing segments stays consistent."""
    (tmp_path / "sub").mkdir()
    assert safe_join(tmp_path, "sub", "..", "sub", "file.txt") == tmp_path.resolve() / "sub" / "file.txt"
    assert safe_join(tmp_path, "missing", "..", "missing", "file.txt") == tmp_path.resolve() / "missing" / "file.txt"


def test_safe_join_rechecks_symlinks_after_popping_missing_segments(tmp_path: Path):
    """Popping all non-existent segments via '..' resumes symlink resolution on existing entries."""
    outside = tmp_path / "outside"
    outside.mkdir()
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    _create_dir_link(sandbox / "escape", outside)

    with pytest.raises(PathEscapeError) as exc_info:
        safe_join(sandbox, "missing", "..", "escape", "secret.txt")
    assert str(exc_info.value) == f"Path {outside.resolve() / 'secret.txt'} escapes base {sandbox.resolve()}"


@pytest.mark.skipif(
    sys.platform != "win32" or sys.version_info < (3, 12),
    reason="Windows Python 3.12+ treats any '<char>:' prefix as a drive anchor",
)
def test_safe_join_rejects_windows_non_letter_drive_part(tmp_path: Path):  # pragma: lax no cover
    """Windows Python 3.12+ treats '1:' as a drive anchor that would discard earlier parts."""
    with pytest.raises(PathEscapeError) as exc_info:
        safe_join(tmp_path, "user_dir", "1:../other/secret.txt")
    assert (
        str(exc_info.value)
        == f"Path component '1:../other/secret.txt' is absolute; refusing to join onto {tmp_path.resolve()}"
    )


def test_safe_join_root_base(tmp_path: Path):
    """Root bases ending with a path separator resolve existing and missing children."""
    root = Path(tmp_path.anchor)
    assert safe_join(root, "nonexistent_mcp_test_dir", "file.txt") == root / "nonexistent_mcp_test_dir" / "file.txt"
