from __future__ import annotations

from types import SimpleNamespace

from src.harness.evaluator import evaluate_ingest
from src.harness.schemas import GeneratorOutput, IngestPlan


class StubRepo:
    def __init__(self, book, pages, chunks, offsets):
        self._book = book
        self._pages = pages
        self._chunks = chunks
        self._offsets = offsets

    def get_book(self, book_id):
        return self._book

    def pages_of_book(self, book_id):
        return self._pages

    def chunks_of_book(self, book_id):
        return self._chunks

    def pages_of_chunk(self, chunk_id):
        return self._offsets.get(chunk_id, [])

    def list_books(self, include_deleted=False):
        return []


def _plan(total_pages=2) -> IngestPlan:
    return IngestPlan(
        file_name="book.pdf",
        size_bytes=123,
        total_pages=total_pages,
        estimated_ocr_pages=0,
    )


def _output() -> GeneratorOutput:
    return GeneratorOutput(
        flow="ingest",
        ok=True,
        tool_result={
            "book": {
                "book_id": 1,
                "title": "Book",
                "total_pages": 2,
                "status": "completed",
            },
            "pages": {"text": 1, "ocr": 1, "empty": 0},
            "mean_ocr_confidence": 0.9,
        },
    )


def _book() -> SimpleNamespace:
    return SimpleNamespace(title="Book", status="completed", total_pages=2)


def _page(page_id, number, content, method, confidence=None):
    return SimpleNamespace(
        id=page_id,
        page_number=number,
        content=content,
        method=method,
        confidence=confidence,
    )


def _pages():
    return [
        _page(1, 1, "abcdef", "text"),
        _page(2, 2, "uvwxyz", "ocr", 0.9),
    ]


def _chunk(chunk_id=1, index=0, content="abcdefuvwxyz"):
    return SimpleNamespace(id=chunk_id, chunk_index=index, content=content)


def _offset(page, start=0, end=6):
    return SimpleNamespace(
        page=page, start_offset=start, end_offset=end
    )


def _full_repo():
    pages = _pages()
    return StubRepo(
        _book(),
        pages,
        [_chunk()],
        {1: [_offset(pages[0]), _offset(pages[1])]},
    )


def test_evaluate_ingest_happy_path() -> None:
    report = evaluate_ingest(_plan(), _output(), _full_repo())
    assert report.passed is True
    assert report.repairable is False
    assert all(check.passed for check in report.checks)


def test_evaluate_ingest_flags_bad_chunk_offsets() -> None:
    pages = _pages()
    repo = StubRepo(
        _book(),
        pages,
        [_chunk(content="abc")],
        {1: [_offset(pages[0], 0, 10)]},
    )
    report = evaluate_ingest(_plan(), _output(), repo)
    assert report.passed is False
    assert any(
        check.name == "chunk_offsets_valid" and not check.passed
        for check in report.checks
    )


def test_evaluate_ingest_flags_bad_confidence() -> None:
    pages = _pages()
    pages[1].confidence = 1.5
    repo = StubRepo(
        _book(),
        pages,
        [_chunk()],
        {1: [_offset(pages[0]), _offset(pages[1])]},
    )
    report = evaluate_ingest(_plan(), _output(), repo)
    assert report.passed is False
    assert any(
        check.name == "ocr_confidence_valid" and not check.passed
        for check in report.checks
    )


def test_evaluate_ingest_flags_missing_pages() -> None:
    pages = _pages()[:1]
    repo = StubRepo(
        _book(),
        pages,
        [_chunk(content="abcdef")],
        {1: [_offset(pages[0])]},
    )
    report = evaluate_ingest(_plan(), _output(), repo)
    assert report.passed is False
    assert any(
        check.name == "page_count_matches" and not check.passed
        for check in report.checks
    )
