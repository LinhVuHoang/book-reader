from __future__ import annotations

from typing import Any


class HarnessError(Exception):
    code = "harness_error"

    def __init__(
        self,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.details = details
        super().__init__(message)


class _CodedError(HarnessError):
    default_code = "harness_error"

    def __init__(
        self, message: str, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(self.default_code, message, details)


class InvalidRequestError(_CodedError):
    default_code = "invalid_request"


class UnsupportedRequestError(_CodedError):
    default_code = "unsupported_request"


class ParseError(_CodedError):
    default_code = "parse_error"


class BookNotFoundError(_CodedError):
    default_code = "book_not_found"


class AmbiguousBookError(_CodedError):
    default_code = "ambiguous_book"

    def __init__(self, message: str, candidates: list[dict[str, Any]]) -> None:
        super().__init__(message, {"candidates": candidates})


class BookNotReadyError(_CodedError):
    default_code = "book_not_ready"


class InvalidPageRangeError(_CodedError):
    default_code = "invalid_page_range"


class PageOutOfRangeError(_CodedError):
    default_code = "page_out_of_range"


class TooManyBatchesError(_CodedError):
    default_code = "too_many_batches"


class IngestFileNotFoundError(_CodedError):
    default_code = "file_not_found"


class PathNotAllowedError(_CodedError):
    default_code = "path_not_allowed"


class InvalidFormatError(_CodedError):
    default_code = "invalid_format"


class EmptyInputError(_CodedError):
    default_code = "empty_input"


class FileTooLargeError(_CodedError):
    default_code = "file_too_large"


class PdfUnreadableError(_CodedError):
    default_code = "pdf_unreadable"


class DuplicateBookError(_CodedError):
    default_code = "duplicate_book"


class InvalidTitleError(_CodedError):
    default_code = "invalid_title"


class ToolError(_CodedError):
    default_code = "tool_error"

    def __init__(self, message: str, tool_error_code: str | None = None) -> None:
        super().__init__(message, {"error_code": tool_error_code})


class LlmError(_CodedError):
    default_code = "llm_error"


class ConfigError(_CodedError):
    default_code = "config_error"


class BudgetExceededError(_CodedError):
    default_code = "budget_exceeded"


class EvaluatorError(_CodedError):
    default_code = "evaluator_error"


class InternalError(_CodedError):
    default_code = "internal_error"
