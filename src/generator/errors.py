from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .schemas import BookInfo


class GeneratorError(Exception):
    code = "generator_error"

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class ConfigError(GeneratorError):
    code = "config_error"


class InvalidQueryError(GeneratorError):
    code = "invalid_query"


class QueryParseError(GeneratorError):
    code = "parse_error"


class UnsupportedRequestError(GeneratorError):
    code = "unsupported_request"


class InvalidPageRangeError(GeneratorError):
    code = "invalid_page_range"


class BookNotFoundError(GeneratorError):
    code = "book_not_found"


class AmbiguousBookError(GeneratorError):
    code = "ambiguous_book"

    def __init__(self, message: str, candidates: list[BookInfo]) -> None:
        super().__init__(message)
        self.candidates = candidates


class BookNotReadyError(GeneratorError):
    code = "book_not_ready"


class PageRangeError(GeneratorError):
    code = "page_out_of_range"


class EmptyContentError(GeneratorError):
    code = "empty_content"


class LlmError(GeneratorError):
    code = "llm_error"
