from __future__ import annotations

import re
from pathlib import Path

from src.tools import runtime

_UNSAFE_CHARS = re.compile(r"[^\w\s.()\-]")


def _safe_stem(name: str) -> str:
    base = Path(str(name).replace("\\", "/")).name
    stem = Path(base).stem
    cleaned = _UNSAFE_CHARS.sub("_", stem).strip(". ")
    cleaned = cleaned[:100].strip(". ")
    return cleaned or "book"


def stage_pdf(name: str, data: bytes) -> str:
    root = runtime.get_input_dir()
    stem = _safe_stem(name)
    candidate = root / f"{stem}.pdf"
    counter = 2
    while candidate.exists():
        candidate = root / f"{stem}-{counter}.pdf"
        counter += 1
    candidate.write_bytes(data)
    return candidate.name


def unstage(file_name: str) -> None:
    if not isinstance(file_name, str) or not file_name:
        return
    if file_name in (".", ".."):
        return
    if "/" in file_name or "\\" in file_name or Path(file_name).name != file_name:
        return

    root = runtime.get_input_dir().resolve()
    try:
        resolved = (root / file_name).resolve()
    except (OSError, RuntimeError, ValueError):
        return
    if not resolved.is_relative_to(root):
        return
    if resolved.is_file():
        resolved.unlink()
