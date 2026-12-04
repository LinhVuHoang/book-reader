from __future__ import annotations

from pathlib import Path

from .schemas import ToolFailure

_MAX_PATH_CHARS = 1024


def resolve_input_path(file_path: object, base_dir: Path) -> Path:
    if not isinstance(file_path, str):
        raise ToolFailure("invalid_argument", "file_path must be a string.")
    if "\x00" in file_path:
        raise ToolFailure("invalid_argument", "file_path contains an invalid character.")
    if len(file_path) > _MAX_PATH_CHARS:
        raise ToolFailure("invalid_argument", "file_path is too long.")

    raw = file_path.strip()
    if not raw:
        raise ToolFailure("invalid_argument", "file_path must not be empty.")

    try:
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = Path(base_dir) / candidate
        resolved = candidate.resolve()
        allowed_root = Path(base_dir).resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise ToolFailure(
            "path_not_allowed",
            "The file path must be inside the input folder.",
        ) from exc

    if not resolved.is_relative_to(allowed_root):
        raise ToolFailure(
            "path_not_allowed",
            "The file path must be inside the input folder.",
        )
    return resolved
