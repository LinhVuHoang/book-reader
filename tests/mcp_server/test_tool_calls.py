from __future__ import annotations

import asyncio
import threading

import pytest
from mcp.shared.memory import create_connected_server_and_client_session as connect

from config import settings
from src.database import repository
from src.ingestion.Extract_OCR import OcrResult
from src.mcp_server.server import create_server
from src.tools.get_pages import get_pages as direct_get_pages
from src.tools.list_books import list_books as direct_list_books

pytestmark = pytest.mark.anyio


async def _call(session, name: str, args: dict, unwrap) -> dict:
    result = await session.call_tool(name, args)
    assert result.isError is False
    return unwrap(result)


async def test_list_books_empty_matches_direct(result_payload) -> None:
    async with connect(create_server()) as session:
        payload = await _call(session, "list_books", {}, result_payload)
        assert payload == direct_list_books()
        assert payload["status"] == "ok"
        assert payload["books"] == []


async def test_list_books_and_filter_match_direct(library, result_payload) -> None:
    async with connect(create_server()) as session:
        payload = await _call(session, "list_books", {}, result_payload)
        assert payload == direct_list_books()

        filtered = await _call(
            session,
            "list_books",
            {"title_contains": "dac nhan"},
            result_payload,
        )
        assert filtered == direct_list_books("dac nhan")
        assert [book["title"] for book in filtered["books"]] == ["Đắc Nhân Tâm"]

        accented = await _call(
            session,
            "list_books",
            {"title_contains": "Đắc"},
            result_payload,
        )
        assert [book["title"] for book in accented["books"]] == ["Đắc Nhân Tâm"]


async def test_get_pages_matches_direct(library, result_payload) -> None:
    async with connect(create_server()) as session:
        cases = [
            {"title": library.main.title},
            {"title": "Đắc", "start_page": 2, "end_page": 3},
            {"title": library.main.title, "start_page": 10},
            {"title": library.main.title, "end_page": 2},
        ]
        for args in cases:
            payload = await _call(session, "get_pages", args, result_payload)
            assert payload == direct_get_pages(**args)


async def test_get_pages_truncation_and_next_page(
    library, monkeypatch, result_payload
) -> None:
    monkeypatch.setattr(settings, "TOOLS_MAX_CHARS", 60)
    async with connect(create_server()) as session:
        payload = await _call(
            session,
            "get_pages",
            {"title": library.main.title, "start_page": 1, "end_page": 6},
            result_payload,
        )
        assert payload["truncated"] is True
        assert payload["next_page"] == payload["end_page"] + 1

        follow = await _call(
            session,
            "get_pages",
            {"title": library.main.title, "start_page": payload["next_page"]},
            result_payload,
        )
        assert follow["start_page"] == payload["next_page"]
        assert follow["pages"]


async def test_get_pages_ambiguous_then_book_id(library, result_payload) -> None:
    async with connect(create_server()) as session:
        payload = await _call(
            session, "get_pages", {"title": "Python"}, result_payload
        )
        assert payload["status"] == "error"
        assert payload["error_code"] == "ambiguous_book"
        candidate_ids = {
            candidate["book_id"]
            for candidate in payload["details"]["candidates"]
        }
        assert {library.basic.id, library.advanced.id} <= candidate_ids

        chosen = library.basic.id
        selected = await _call(
            session,
            "get_pages",
            {"title": "Python", "book_id": chosen},
            result_payload,
        )
        assert selected["status"] == "ok"
        assert selected["book"]["book_id"] == chosen


async def test_get_pages_error_codes(library, result_payload) -> None:
    async with connect(create_server()) as session:
        cases = [
            ({"title": "No Such Book"}, "book_not_found"),
            ({"title": library.processing.title}, "book_not_ready"),
            (
                {"title": library.main.title, "start_page": 999},
                "page_out_of_range",
            ),
        ]
        for args, code in cases:
            payload = await _call(session, "get_pages", args, result_payload)
            assert payload["status"] == "error"
            assert payload["error_code"] == code
            assert payload["message"]


async def test_ingest_book_native_with_and_without_title(
    make_pdf, result_payload
) -> None:
    make_pdf(["hello one", "hello two"], "with-title.pdf")
    make_pdf(["second book"], "no-title.pdf")
    async with connect(create_server()) as session:
        titled = await _call(
            session,
            "ingest_book",
            {"file_path": "with-title.pdf", "title": "My Title"},
            result_payload,
        )
        assert titled["status"] == "ok"
        assert titled["book"]["title"] == "My Title"
        assert titled["book"]["total_pages"] == 2

        untitled = await _call(
            session,
            "ingest_book",
            {"file_path": "no-title.pdf"},
            result_payload,
        )
        assert untitled["status"] == "ok"
        assert untitled["book"]["title"]


async def test_ingest_book_error_codes(
    make_pdf, input_dir, result_payload
) -> None:
    make_pdf(["duplicate me"], "dup.pdf")
    (input_dir / "note.txt").write_text("not a pdf", encoding="utf-8")
    async with connect(create_server()) as session:
        first = await _call(
            session, "ingest_book", {"file_path": "dup.pdf"}, result_payload
        )
        assert first["status"] == "ok"

        cases = [
            ({"file_path": "dup.pdf"}, "duplicate_book"),
            ({"file_path": "../evil.pdf"}, "path_not_allowed"),
            ({"file_path": "note.txt"}, "invalid_format"),
            ({"file_path": "missing.pdf"}, "file_not_found"),
        ]
        for args, code in cases:
            payload = await _call(
                session, "ingest_book", args, result_payload
            )
            assert payload["status"] == "error"
            assert payload["error_code"] == code


async def test_ingest_scanned_pdf_uses_ocr(
    make_scanned_pdf, fake_engine, result_payload
) -> None:
    make_scanned_pdf(["scanned page"], "scan.pdf")
    fake_engine.default = OcrResult("OCR text from scan", 92.0)
    async with connect(create_server()) as session:
        payload = await _call(
            session, "ingest_book", {"file_path": "scan.pdf"}, result_payload
        )
        assert payload["status"] == "ok"
        assert payload["pages"]["ocr"] == 1

        pages = await _call(
            session,
            "get_pages",
            {"title": payload["book"]["title"], "start_page": 1, "end_page": 1},
            result_payload,
        )
        assert pages["pages"][0]["method"] == "ocr"
        assert pages["pages"][0]["confidence"] == pytest.approx(0.92)


async def test_ingest_low_confidence_stores_nothing(
    make_scanned_pdf, fake_engine, result_payload
) -> None:
    make_scanned_pdf(["blurry page"], "blur.pdf")
    fake_engine.default = OcrResult("unclear", 79.0)
    async with connect(create_server()) as session:
        payload = await _call(
            session, "ingest_book", {"file_path": "blur.pdf"}, result_payload
        )
        assert payload["status"] == "error"
        assert payload["error_code"] == "low_confidence"

        listed = await _call(session, "list_books", {}, result_payload)
        assert listed["books"] == []


async def test_invalid_arguments_do_not_crash(library, result_payload) -> None:
    async with connect(create_server()) as session:
        for name, args in [
            ("get_pages", {"book_id": "abc"}),
            ("get_pages", {"start_page": [1, 2]}),
            ("ingest_book", {}),
        ]:
            result = await session.call_tool(name, args)
            assert result.isError is True

        ok = await _call(session, "list_books", {}, result_payload)
        assert ok["status"] == "ok"


async def test_unknown_tool_keeps_server_alive(library, result_payload) -> None:
    async with connect(create_server()) as session:
        result = await session.call_tool("does_not_exist", {})
        assert result.isError is True
        ok = await _call(session, "list_books", {}, result_payload)
        assert ok["status"] == "ok"


async def test_unexpected_exception_returns_internal_error(
    library, monkeypatch, result_payload
) -> None:
    def boom(*args, **kwargs):
        raise RuntimeError("BOOM_SHOULD_NOT_LEAK")

    async with connect(create_server()) as session:
        with monkeypatch.context() as patch:
            patch.setattr(repository, "list_books", boom)
            payload = await _call(
                session, "list_books", {}, result_payload
            )
        assert payload["status"] == "error"
        assert payload["error_code"] == "internal_error"
        assert "BOOM_SHOULD_NOT_LEAK" not in payload["message"]

        ok = await _call(session, "list_books", {}, result_payload)
        assert ok["status"] == "ok"


async def test_worker_thread_keeps_server_responsive(
    make_scanned_pdf, make_pdf, fake_engine, result_payload
) -> None:
    started = threading.Event()
    release = threading.Event()
    fake_engine.started = started
    fake_engine.release = release
    fake_engine.default = OcrResult("held ocr text", 92.0)
    make_scanned_pdf(["held page"], "held.pdf")
    make_pdf(["after the lock is free"], "after-release.pdf")

    async with connect(create_server()) as session:
        first_task = asyncio.create_task(
            session.call_tool("ingest_book", {"file_path": "held.pdf"})
        )
        assert await asyncio.to_thread(started.wait, 5)

        listed = await _call(session, "list_books", {}, result_payload)
        assert listed["status"] == "ok"

        busy = await _call(
            session, "ingest_book", {"file_path": "held.pdf"}, result_payload
        )
        assert busy["error_code"] == "busy"

        release.set()
        first = result_payload(await first_task)
        assert first["status"] == "ok"

        after = await _call(
            session,
            "ingest_book",
            {"file_path": "after-release.pdf"},
            result_payload,
        )
        assert after["status"] == "ok"


async def test_results_contain_all_fields(library, result_payload) -> None:
    async with connect(create_server()) as session:
        pages = await _call(
            session,
            "get_pages",
            {"title": library.main.title, "start_page": 1, "end_page": 2},
            result_payload,
        )
        assert {
            "status",
            "book",
            "start_page",
            "end_page",
            "pages",
            "truncated",
            "next_page",
            "warnings",
        } <= set(pages)
        assert set(pages["book"]) == {"book_id", "title", "total_pages"}
        assert set(pages["pages"][0]) == {
            "page_number",
            "text",
            "method",
            "confidence",
        }
