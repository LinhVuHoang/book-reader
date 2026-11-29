from __future__ import annotations

import pytest

from src.demo import messages
from src.generator.schemas import QueryResponse
from src.ingestion.errors import (
    DuplicateBookError,
    EmptyInputError,
    IngestionError,
    InvalidFormatError,
    LowConfidenceError,
    NoTextError,
    OcrEngineError,
    PdfReadError,
)


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (InvalidFormatError("bad"), "invalid_format"),
        (EmptyInputError("empty"), "empty_input"),
        (PdfReadError("broken"), "pdf_read"),
        (DuplicateBookError("duplicate"), "duplicate_book"),
        (NoTextError("blank"), "no_text"),
        (OcrEngineError("missing"), "ocr_engine"),
        (IngestionError("other"), "ingestion_error"),
        (RuntimeError("unexpected"), "internal_error"),
    ],
)
def test_message_for_exception_maps_errors(exc: Exception, code: str) -> None:
    actual_code, text = messages.message_for_exception(exc)
    assert actual_code == code
    assert text.strip()


def test_low_confidence_message_uses_exception_values() -> None:
    code, text = messages.message_for_exception(LowConfidenceError(7, 79.5, 80.0))
    assert code == "low_confidence"
    assert "7" in text and "79.5" in text and "80" in text


@pytest.mark.parametrize(
    "code",
    [
        "invalid_query",
        "parse_error",
        "unsupported_request",
        "invalid_page_range",
        "book_not_found",
        "ambiguous_book",
        "book_not_ready",
        "page_out_of_range",
        "empty_content",
        "llm_error",
        "config_error",
        "internal_error",
    ],
)
def test_message_for_response_handles_every_code(code: str) -> None:
    response = QueryResponse(status="error", error_code=code)
    assert messages.message_for_response(response).strip()


def test_message_for_response_falls_back_for_unknown_code() -> None:
    response = QueryResponse(status="error", error_code="mystery")
    assert messages.message_for_response(response) == messages.VALIDATION_MESSAGES[
        "generic_error"
    ]


def test_message_for_code_handles_busy_and_missing_code() -> None:
    assert messages.message_for_code("busy") == messages.VALIDATION_MESSAGES["busy"]
    assert messages.message_for_code(None).strip()
    assert messages.message_for_code("unknown").strip()


def test_messages_do_not_contain_traces_paths_or_secrets() -> None:
    texts: list[str] = []
    for value in vars(messages).values():
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, dict):
            texts.extend(item for item in value.values() if isinstance(item, str))
    combined = "\n".join(texts)
    for marker in ("Traceback", "C:\\", "/home/", "test-key-123"):
        assert marker not in combined
