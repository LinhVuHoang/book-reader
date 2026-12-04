from __future__ import annotations

from pathlib import Path

import pytest

from src.tools.paths import resolve_input_path
from src.tools.schemas import ToolFailure


def test_relative_path_resolves_inside(input_dir: Path) -> None:
    expected = (input_dir / "book.pdf").resolve()
    assert resolve_input_path("book.pdf", input_dir) == expected


def test_absolute_path_inside_is_allowed(input_dir: Path) -> None:
    path = input_dir / "book.pdf"
    assert resolve_input_path(str(path), input_dir) == path.resolve()


def test_parent_path_is_rejected(input_dir: Path) -> None:
    with pytest.raises(ToolFailure) as exc_info:
        resolve_input_path("../book.pdf", input_dir)
    assert exc_info.value.error_code == "path_not_allowed"
    assert str(input_dir) not in exc_info.value.message


def test_absolute_path_outside_is_rejected(tmp_path: Path, input_dir: Path) -> None:
    with pytest.raises(ToolFailure) as exc_info:
        resolve_input_path(str(tmp_path / "book.pdf"), input_dir)
    assert exc_info.value.error_code == "path_not_allowed"


def test_invalid_path_values_are_rejected(input_dir: Path) -> None:
    for value in (None, 3, "", "   ", "a\x00b", "x" * 1025):
        with pytest.raises(ToolFailure) as exc_info:
            resolve_input_path(value, input_dir)
        assert exc_info.value.error_code == "invalid_argument"


def test_symlink_leaving_folder_is_rejected(
    tmp_path: Path, input_dir: Path
) -> None:
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"%PDF-1.4\n")
    link = input_dir / "link.pdf"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are not available")

    with pytest.raises(ToolFailure) as exc_info:
        resolve_input_path("link.pdf", input_dir)
    assert exc_info.value.error_code == "path_not_allowed"
