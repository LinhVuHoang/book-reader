from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path

from src.database import repository
from src.database.repository import BookRecord

from .errors import AmbiguousBookError, BookNotReadyError, BookNotFoundError
from .schemas import BookInfo

logger = logging.getLogger(__name__)

_PUNCTUATION_RE = re.compile(r"[^\w\s]+", re.UNICODE)


def normalize_title(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    without_marks = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    latin_d = without_marks.replace("đ", "d").replace("Đ", "d")
    lowercase = latin_d.lower()
    return " ".join(_PUNCTUATION_RE.sub(" ", lowercase).split())


def _contains_words(text: str, words: str) -> bool:
    """True when words appears in text as whole words ("tap 1" is not in "tap 10")."""
    if not words:
        return False
    return re.search(rf"(?<!\w){re.escape(words)}(?!\w)", text) is not None


def _candidates(books: list[BookRecord]) -> list[BookInfo]:
    return [
        BookInfo(
            book_id=book.id,
            title=book.title,
            total_pages=book.total_pages,
        )
        for book in books
    ]


def find_book(title: str, db_path: Path | None = None) -> BookRecord:
    wanted = normalize_title(title)
    books = repository.list_books(db_path=db_path)
    if not wanted:
        raise BookNotFoundError("No book title was given")

    exact = [book for book in books if normalize_title(book.title) == wanted]
    if len(exact) == 1:
        book = exact[0]
    elif len(exact) > 1:
        logger.warning("ambiguous book title candidates=%d", len(exact))
        raise AmbiguousBookError(
            "Several books match that title", _candidates(exact)
        )
    else:
        partial = [
            book
            for book in books
            if _contains_words(normalize_title(book.title), wanted)
            or _contains_words(wanted, normalize_title(book.title))
        ]
        if not partial:
            raise BookNotFoundError("No book matches that title")
        if len(partial) > 1:
            logger.warning("ambiguous book title candidates=%d", len(partial))
            raise AmbiguousBookError(
                "Several books match that title", _candidates(partial)
            )
        book = partial[0]

    if book.status != "completed":
        raise BookNotReadyError(f"Book is not ready (status={book.status})")
    return book
