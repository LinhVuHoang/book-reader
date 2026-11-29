from __future__ import annotations

from pathlib import Path

from src.ingestion.validators import IMAGE_SUFFIXES

from .messages import VALIDATION_MESSAGES

PDF_SUFFIX = ".pdf"


class DemoValidationError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(VALIDATION_MESSAGES.get(code, VALIDATION_MESSAGES["generic_error"]))


def validate_uploads(
    files: list[tuple[str, bytes]], max_mb: int, max_images: int
) -> str:
    if not files:
        raise DemoValidationError("no_file")

    kinds: set[str] = set()
    for name, data in files:
        if not data:
            raise DemoValidationError("empty_file")
        suffix = Path(name).suffix.lower()
        if suffix == PDF_SUFFIX:
            kinds.add("pdf")
        elif suffix in IMAGE_SUFFIXES:
            kinds.add("images")
        else:
            raise DemoValidationError("unsupported_type")

    if len(kinds) > 1:
        raise DemoValidationError("mixed_types")
    if "pdf" in kinds and len(files) > 1:
        raise DemoValidationError("too_many_pdfs")
    if "images" in kinds and len(files) > max_images:
        raise DemoValidationError("too_many_images")

    max_bytes = max_mb * 1024 * 1024
    for _, data in files:
        if len(data) > max_bytes:
            raise DemoValidationError("file_too_large")

    if "pdf" in kinds and not files[0][1].startswith(b"%PDF-"):
        raise DemoValidationError("not_a_pdf")
    return next(iter(kinds))


def validate_book_name(name: str | None) -> str:
    cleaned = (name or "").strip()
    if not cleaned or len(cleaned) > 100:
        raise DemoValidationError("invalid_book_name")
    return cleaned


def validate_chunk_settings(chunk_size: object, overlap_size: object) -> tuple[int, int]:
    if not _is_int(chunk_size) or not _is_int(overlap_size):
        raise DemoValidationError("invalid_chunk_settings")
    if chunk_size <= 0 or overlap_size < 0 or overlap_size >= chunk_size:
        raise DemoValidationError("invalid_chunk_settings")
    return chunk_size, overlap_size


def validate_question(text: str | None, max_chars: int) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        raise DemoValidationError("empty_question")
    if len(cleaned) > max_chars:
        raise DemoValidationError("question_too_long")
    return cleaned


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)
