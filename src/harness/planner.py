from __future__ import annotations

import hashlib
import logging
import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pymupdf as fitz

from config import settings
from src.generator.gemini_client import (
    ConfigError as GeneratorConfigError,
    LlmError as GeneratorLlmError,
    LlmClient,
)
from src.tools import runtime

from .errors import (
    AmbiguousBookError,
    BookNotFoundError,
    BookNotReadyError,
    DuplicateBookError,
    EmptyInputError,
    FileTooLargeError,
    HarnessError,
    IngestFileNotFoundError,
    InvalidFormatError,
    InvalidPageRangeError,
    InvalidRequestError,
    InvalidTitleError,
    LlmError,
    PageOutOfRangeError,
    ParseError,
    PathNotAllowedError,
    PdfUnreadableError,
    TooManyBatchesError,
    ToolError,
    UnsupportedRequestError,
)
from .prompts import PARSER_SYSTEM_PROMPT, build_parser_prompt
from .readonly import ReadOnlyRepo
from .schemas import (
    Batch,
    BookRef,
    IngestPlan,
    LibraryPlan,
    ParsedRequest,
    ReadPlan,
)
from .text import normalize_text
from .tool_client import ToolClient

logger = logging.getLogger(__name__)

_TITLE_FILTER_MAX = 200
_VI_CHARS = set(
    "ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ"
)


def _is_page_number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _clean_title(title: str) -> str:
    return " ".join(title.split())


def plan_library(
    title_contains: str | None = None, only_completed: bool = False
) -> LibraryPlan:
    if title_contains is not None and not isinstance(title_contains, str):
        raise InvalidRequestError("The title filter must be text.")
    if isinstance(title_contains, str):
        if len(title_contains) > _TITLE_FILTER_MAX:
            raise InvalidRequestError("The title filter is too long.")
        cleaned = _clean_title(title_contains)
        title_contains = cleaned or None
    return LibraryPlan(
        title_contains=title_contains,
        only_completed=bool(only_completed),
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _count_ocr_pages(path: Path) -> int:
    document = fitz.open(path)
    try:
        count = 0
        for page in document:
            if not page.get_text().strip():
                count += 1
        return count
    finally:
        document.close()


def plan_ingest(
    file_name: str,
    title: str | None = None,
    *,
    input_dir: Path | None = None,
    repo: ReadOnlyRepo | None = None,
) -> IngestPlan:
    if not isinstance(file_name, str) or not file_name.strip():
        raise InvalidFormatError("The file name must be a PDF name.")
    if "/" in file_name or "\\" in file_name or ".." in file_name:
        raise PathNotAllowedError("The file name must be a plain name.")
    if not file_name.lower().endswith(".pdf"):
        raise InvalidFormatError("Only PDF files can be ingested.")

    root = input_dir if input_dir is not None else runtime.get_input_dir()
    path = Path(root) / file_name
    if not path.exists() or not path.is_file():
        raise IngestFileNotFoundError("The file was not found in the input folder.")

    size_bytes = path.stat().st_size
    if size_bytes == 0:
        raise EmptyInputError("The PDF is empty.")
    if size_bytes > settings.TOOLS_MAX_FILE_MB * 1024 * 1024:
        raise FileTooLargeError("The PDF is larger than the allowed size limit.")
    with path.open("rb") as handle:
        if handle.read(5) != b"%PDF-":
            raise InvalidFormatError("The file is not a valid PDF.")

    cleaned_title: str | None = None
    if title is not None:
        if not isinstance(title, str):
            raise InvalidTitleError("The title must be text.")
        cleaned_title = _clean_title(title)
        if not cleaned_title or len(cleaned_title) > settings.TITLE_MAX_CHARS:
            raise InvalidTitleError("The title is invalid or too long.")

    read_repo = repo if repo is not None else ReadOnlyRepo()
    if read_repo.find_book_by_hash(_sha256(path)) is not None:
        raise DuplicateBookError("This book is already in the library.")

    try:
        total_pages = fitz.open(path).page_count
        if total_pages <= 0:
            raise EmptyInputError("The PDF has no pages.")
        estimated_ocr_pages = _count_ocr_pages(path)
    except HarnessError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise PdfUnreadableError(
            "The PDF could not be read; it may be damaged or encrypted."
        ) from exc

    return IngestPlan(
        file_name=file_name,
        title=cleaned_title,
        size_bytes=size_bytes,
        total_pages=total_pages,
        estimated_ocr_pages=estimated_ocr_pages,
        expectations={
            "total_pages": total_pages,
            "title": cleaned_title,
            "ocr_threshold": settings.OCR_MIN_CONFIDENCE,
        },
    )


def _detect_language(request: str) -> str:
    lowered = request.lower()
    return "vi" if any(char in _VI_CHARS for char in lowered) else "en"


def _validate_parsed(parsed: ParsedRequest, has_book_id: bool) -> None:
    if parsed.intent == "unsupported":
        raise UnsupportedRequestError(
            parsed.unsupported_reason or "Only summaries and page content are supported."
        )
    if parsed.intent not in ("summarize", "get_content"):
        raise ParseError("The request could not be understood.")

    if not has_book_id:
        title = parsed.book_title.strip() if parsed.book_title else ""
        if not title:
            raise UnsupportedRequestError("Please specify which book you mean.")

    for value in (parsed.start_page, parsed.end_page):
        if value is not None and not _is_page_number(value):
            raise InvalidPageRangeError("Page values must be integers.")
        if _is_page_number(value) and value < 1:
            raise InvalidPageRangeError("Page numbers must be at least 1.")

    if (
        _is_page_number(parsed.start_page)
        and _is_page_number(parsed.end_page)
        and parsed.start_page > parsed.end_page
    ):
        raise InvalidPageRangeError("Start page must not be after end page.")


def _candidates(books: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "book_id": book["book_id"],
            "title": book["title"],
            "total_pages": book["total_pages"],
        }
        for book in books[:10]
    ]


def _contains_words(text: str, words: str) -> bool:
    """True when words appears in text as whole words ("tap 1" is not in "tap 10")."""
    if not words:
        return False
    return re.search(rf"(?<!\w){re.escape(words)}(?!\w)", text) is not None


def _resolve_book_with_tool(
    title: str, tools: ToolClient, repo: ReadOnlyRepo
) -> BookRef:
    result = tools.call("list_books", {"title_contains": title})
    if result.get("status") != "ok":
        raise ToolError(
            "Listing books failed.", result.get("error_code")
        )

    books = result.get("books") or []
    wanted = normalize_text(title)
    exact = [book for book in books if normalize_text(book["title"]) == wanted]
    matches = exact
    if not matches:
        matches = [
            book
            for book in books
            if _contains_words(normalize_text(book["title"]), wanted)
        ]
        # The tool filter only finds titles that contain the request; also look
        # for stored titles that the request contains.
        found = {book["book_id"] for book in matches}
        matches += [
            {
                "book_id": book.id,
                "title": book.title,
                "total_pages": book.total_pages,
                "status": book.status,
            }
            for book in repo.list_books()
            if book.id not in found
            and _contains_words(wanted, normalize_text(book.title))
        ]

    if not matches:
        raise BookNotFoundError("No book matches that title.")
    if len(matches) > 1:
        raise AmbiguousBookError(
            "Several books match that title.",
            _candidates(matches),
        )

    chosen = matches[0]
    return BookRef(
        book_id=chosen["book_id"],
        title=chosen["title"],
        total_pages=chosen["total_pages"],
        status=chosen["status"],
    )


def _resolve_book_with_id(book_id: int, repo: ReadOnlyRepo) -> BookRef:
    book = repo.get_book(book_id)
    if book is None or book.status == "deleted":
        raise BookNotFoundError("No book matches that book_id.")
    return BookRef(
        book_id=book.id,
        title=book.title,
        total_pages=book.total_pages,
        status=book.status,
    )


def _split_batches(start: int, end: int) -> list[Batch]:
    size = max(1, int(settings.HARNESS_BATCH_PAGES))
    batches: list[Batch] = []
    batch_id = 1
    cursor = start
    while cursor <= end:
        batch_end = min(cursor + size - 1, end)
        batches.append(
            Batch(batch_id=batch_id, start_page=cursor, end_page=batch_end)
        )
        batch_id += 1
        cursor = batch_end + 1
    return batches


def _merge_calls(batch_count: int) -> int:
    if batch_count <= 1:
        return 0
    group = max(1, int(settings.HARNESS_REDUCE_GROUP))
    calls = 0
    remaining = batch_count
    levels = 0
    while remaining > 1 and levels < 3:
        remaining = math.ceil(remaining / group)
        calls += remaining
        levels += 1
    return calls


def _estimate_llm_calls(intent: str, batch_count: int) -> int:
    if intent == "get_content":
        return 1
    grading = min(batch_count, int(settings.HARNESS_EVAL_SAMPLE_BATCHES))
    if batch_count > 1:
        grading += 1
    return 1 + batch_count + _merge_calls(batch_count) + grading


def plan_read(
    request: str,
    llm: LlmClient,
    tools: ToolClient,
    repo: ReadOnlyRepo,
    book_id: int | None = None,
) -> ReadPlan:
    if not isinstance(request, str):
        raise InvalidRequestError("The request must be text.")
    stripped = request.strip()
    if not stripped:
        raise InvalidRequestError("The request must not be empty.")
    if len(stripped) > settings.QUERY_MAX_CHARS:
        raise InvalidRequestError("The request is too long.")

    try:
        parsed = llm.generate_json(
            PARSER_SYSTEM_PROMPT,
            build_parser_prompt(stripped),
            ParsedRequest,
        )
    except (GeneratorLlmError, GeneratorConfigError, HarnessError):
        raise
    except Exception as exc:  # noqa: BLE001
        raise ParseError("The request could not be parsed.") from exc

    if not isinstance(parsed, ParsedRequest):
        parsed = ParsedRequest.model_validate(parsed)

    _validate_parsed(parsed, book_id is not None)

    if book_id is not None:
        book = _resolve_book_with_id(book_id, repo)
        source_title = book.title
    else:
        source_title = parsed.book_title.strip() if parsed.book_title else ""
        book = _resolve_book_with_tool(source_title, tools, repo)

    if book.status != "completed":
        raise BookNotReadyError("That book is not ready to read yet.")

    start = parsed.start_page if parsed.start_page is not None else 1
    end = parsed.end_page if parsed.end_page is not None else book.total_pages
    if start > book.total_pages or end > book.total_pages:
        raise PageOutOfRangeError("The requested page is outside the book.")
    if start > end:
        raise InvalidPageRangeError("Start page must not be after end page.")

    batches = _split_batches(start, end)
    estimated = _estimate_llm_calls(parsed.intent, len(batches))
    if estimated > settings.HARNESS_MAX_LLM_CALLS:
        raise TooManyBatchesError(
            "This range needs too many LLM calls; ask for fewer pages."
        )

    expectations: dict[str, Any] = {
        "pages_total": end - start + 1,
        "each_page_once": True,
        "verbatim": parsed.intent == "get_content",
        "max_chars": (
            settings.HARNESS_CONTENT_MAX_CHARS
            if parsed.intent == "get_content"
            else None
        ),
    }

    logger.info(
        "read plan ready intent=%s batches=%d estimated_llm_calls=%d",
        parsed.intent,
        len(batches),
        estimated,
    )
    return ReadPlan(
        intent=parsed.intent,
        book=book,
        start_page=start,
        end_page=end,
        batches=batches,
        expectations=expectations,
        estimated_llm_calls=estimated,
        language_hint=_detect_language(stripped),
    )
