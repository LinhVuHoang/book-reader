from __future__ import annotations

import logging
import re
import time
from pathlib import Path

from . import content, summarizer
from .book_lookup import find_book
from .errors import AmbiguousBookError, GeneratorError, LlmError
from .gemini_client import GeminiClient, LlmClient
from .query_parser import parse_query
from .schemas import BookInfo, QueryResponse
from .validators import resolve_page_range, validate_query

logger = logging.getLogger(__name__)

_VIETNAMESE_CHARS = set("ăâđèéêìíòóôơùúưỳýỵ")
_VIETNAMESE_WORDS = {
    "tóm",
    "tắt",
    "sách",
    "trang",
    "nội",
    "dung",
    "của",
    "từ",
    "đến",
    "cho",
    "toàn",
    "bộ",
    "có",
    "gì",
}


def _language_hint(query: str) -> str:
    lowered = query.lower()
    if any(char in _VIETNAMESE_CHARS for char in lowered):
        return "Vietnamese"
    tokens = set(re.findall(r"\w+", lowered, flags=re.UNICODE))
    return "Vietnamese" if tokens & _VIETNAMESE_WORDS else "English"


def answer_query(
    query: str,
    db_path: Path | None = None,
    llm: LlmClient | None = None,
) -> QueryResponse:
    started = time.monotonic()
    logger.info(
        "query received query_chars=%d", len(query) if isinstance(query, str) else 0
    )
    try:
        clean_query = validate_query(query)
        client = llm if llm is not None else GeminiClient()
        parsed = parse_query(clean_query, client)
        logger.info(
            "query parsed intent=%s pages_mentioned=%s",
            parsed.intent,
            parsed.start_page is not None or parsed.end_page is not None,
        )

        book = find_book(str(parsed.book_title), db_path=db_path)
        start, end = resolve_page_range(parsed, book.total_pages)
        logger.info(
            "book resolved book_id=%d start_page=%d end_page=%d", book.id, start, end
        )

        pages = content.get_pages(book, start, end, db_path=db_path)
        parts, warnings = content.format_pages(pages)
        book_info = BookInfo(
            book_id=book.id,
            title=book.title,
            total_pages=book.total_pages,
        )

        if parsed.intent == "get_content":
            text, truncated, next_page = content.limit_content(parts)
            response = QueryResponse(
                status="ok",
                intent=parsed.intent,
                book=book_info,
                start_page=start,
                end_page=end,
                content=text,
                truncated=truncated,
                next_page=next_page,
                warnings=warnings,
            )
        else:
            summary = summarizer.summarize(
                book,
                start,
                end,
                pages,
                client,
                language_hint=_language_hint(clean_query),
            )
            response = QueryResponse(
                status="ok",
                intent=parsed.intent,
                book=book_info,
                start_page=start,
                end_page=end,
                summary=summary,
                warnings=warnings,
            )

        logger.info(
            "response sent status=ok intent=%s book_id=%d elapsed_seconds=%.3f",
            parsed.intent,
            book.id,
            time.monotonic() - started,
        )
        return response
    except GeneratorError as exc:
        candidates = exc.candidates if isinstance(exc, AmbiguousBookError) else []
        response = QueryResponse(
            status="error",
            error_code=exc.code,
            error_message=exc.message,
            candidates=candidates,
        )
        elapsed = time.monotonic() - started
        if isinstance(exc, LlmError):
            logger.exception(
                "response sent status=error error_code=%s elapsed_seconds=%.3f",
                exc.code,
                elapsed,
            )
        elif exc.code in {"ambiguous_book", "unsupported_request"}:
            logger.warning(
                "response sent status=error error_code=%s elapsed_seconds=%.3f",
                exc.code,
                elapsed,
            )
        else:
            logger.info(
                "response sent status=error error_code=%s elapsed_seconds=%.3f",
                exc.code,
                elapsed,
            )
        return response
    except Exception:
        logger.exception(
            "response sent status=error error_code=internal_error elapsed_seconds=%.3f",
            time.monotonic() - started,
        )
        return QueryResponse(
            status="error",
            error_code="internal_error",
            error_message="Something went wrong",
        )
