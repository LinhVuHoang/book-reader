from __future__ import annotations

import pytest

from config import settings
from src.database import repository
from src.harness.evaluator import evaluate_ingest
from src.harness.generator import generate_ingest
from src.harness.planner import plan_ingest
from src.harness.readonly import ReadOnlyRepo
from src.harness.schemas import GeneratorOutput
from src.harness.tool_client import DirectToolClient
from src.ingestion.Extract_OCR import OcrResult


def _ingest(make_pdf, monkeypatch, name, texts, title=None):
    monkeypatch.setattr(settings, "CHUNK_SIZE", 30)
    monkeypatch.setattr(settings, "CHUNK_OVERLAP", 0)
    make_pdf(texts, name=name)
    plan = plan_ingest(name, title)
    repo = ReadOnlyRepo()
    output = generate_ingest(plan, DirectToolClient(), repo)
    return plan, output, repo, output.tool_result["book"]["book_id"]


def _failed(report) -> set[str]:
    return {check.name for check in report.checks if not check.passed}


def test_correct_ingest_passes(make_pdf, monkeypatch) -> None:
    plan, output, repo, _ = _ingest(
        make_pdf, monkeypatch, "ok.pdf", ["alpha beta gamma", "delta"]
    )
    assert evaluate_ingest(plan, output, repo).passed is True


def test_deleted_page_fails(make_pdf, monkeypatch, tamper) -> None:
    plan, output, repo, book_id = _ingest(
        make_pdf, monkeypatch, "page.pdf", ["one", "two"]
    )
    tamper("DELETE FROM pages WHERE book_id = ? AND page_number = 2", (book_id,))
    report = evaluate_ingest(plan, output, repo)
    assert "page_count_matches" in _failed(report)


def test_changed_chunk_fails(make_pdf, monkeypatch, tamper) -> None:
    plan, output, repo, book_id = _ingest(
        make_pdf, monkeypatch, "chunk.pdf", ["alpha beta gamma delta"]
    )
    tamper("UPDATE chunks SET content = 'broken' WHERE book_id = ?", (book_id,))
    report = evaluate_ingest(plan, output, repo)
    assert "chunks_reconstruct" in _failed(report)


def test_bad_confidence_fails(make_pdf, monkeypatch, tamper) -> None:
    plan, output, repo, book_id = _ingest(
        make_pdf, monkeypatch, "conf.pdf", ["alpha beta"]
    )
    tamper(
        "UPDATE pages SET method = 'ocr', confidence = 0.5 WHERE book_id = ?",
        (book_id,),
    )
    report = evaluate_ingest(plan, output, repo)
    assert "ocr_confidence_valid" in _failed(report)


def test_skipped_chunk_index_fails(make_pdf, monkeypatch, tamper) -> None:
    plan, output, repo, book_id = _ingest(
        make_pdf, monkeypatch, "gap.pdf", ["word " * 40]
    )
    tamper(
        "UPDATE chunks SET chunk_index = chunk_index + 10 "
        "WHERE book_id = ? AND chunk_index = 1",
        (book_id,),
    )
    report = evaluate_ingest(plan, output, repo)
    assert "chunks_contiguous" in _failed(report)


def test_bad_offset_fails(make_pdf, monkeypatch, tamper) -> None:
    plan, output, repo, book_id = _ingest(
        make_pdf, monkeypatch, "offset.pdf", ["alpha beta gamma"]
    )
    tamper(
        "UPDATE page_chunk SET end_offset = end_offset + 1000 "
        "WHERE chunk_id IN (SELECT id FROM chunks WHERE book_id = ?)",
        (book_id,),
    )
    report = evaluate_ingest(plan, output, repo)
    assert "chunk_offsets_valid" in _failed(report)


def test_uncovered_page_fails(make_pdf, monkeypatch, tamper) -> None:
    plan, output, repo, book_id = _ingest(
        make_pdf, monkeypatch, "cover.pdf", ["alpha beta gamma delta"]
    )
    tamper(
        "DELETE FROM page_chunk WHERE rowid IN ("
        "SELECT max(rowid) FROM page_chunk WHERE chunk_id IN "
        "(SELECT id FROM chunks WHERE book_id = ?))",
        (book_id,),
    )
    report = evaluate_ingest(plan, output, repo)
    assert "pages_fully_covered" in _failed(report)


def test_processing_book_fails(make_pdf, monkeypatch, tamper) -> None:
    plan, output, repo, book_id = _ingest(
        make_pdf, monkeypatch, "proc.pdf", ["alpha"]
    )
    tamper("UPDATE books SET status = 'processing' WHERE id = ?", (book_id,))
    report = evaluate_ingest(plan, output, repo)
    assert "book_exists_completed" in _failed(report)


def test_changed_title_fails(make_pdf, monkeypatch, tamper) -> None:
    plan, output, repo, book_id = _ingest(
        make_pdf, monkeypatch, "title.pdf", ["alpha"], title="Typed"
    )
    tamper("UPDATE books SET title = 'Other' WHERE id = ?", (book_id,))
    report = evaluate_ingest(plan, output, repo)
    assert "title_as_requested" in _failed(report)


def test_report_count_mismatch_fails(make_pdf, monkeypatch) -> None:
    plan, output, repo, _ = _ingest(
        make_pdf, monkeypatch, "count.pdf", ["alpha"]
    )
    output.tool_result["pages"]["text"] = 99
    report = evaluate_ingest(plan, output, repo)
    assert "report_matches_database" in _failed(report)


def test_low_ocr_confidence_leaves_no_rows(
    make_scanned_pdf, monkeypatch, fake_engine
) -> None:
    from src.tools import runtime

    monkeypatch.setattr(runtime, "get_ocr_engine", lambda: fake_engine)
    fake_engine.default = OcrResult("blur", 79.0)
    make_scanned_pdf(["hello"], name="blur.pdf")
    plan = plan_ingest("blur.pdf")
    repo = ReadOnlyRepo()
    output = generate_ingest(plan, DirectToolClient(), repo)

    assert output.ok is False
    assert output.error_code == "low_confidence"
    report = evaluate_ingest(plan, output, repo)
    assert report.passed is False
    checks = {check.name: check.passed for check in report.checks}
    assert checks["books_unchanged"] is True
    assert checks["failure_is_clean"] is True


def test_partial_book_fails_unchanged_check(db_path) -> None:
    from src.database.repository import create_book

    repo = ReadOnlyRepo()
    plan = type(
        "Plan",
        (),
        {
            "file_name": "planned.pdf",
            "title": None,
            "total_pages": 1,
            "estimated_ocr_pages": 0,
            "size_bytes": 10,
            "model_dump": lambda self: {},
        },
    )()
    create_book(
        "Partial",
        "planned.pdf",
        "hash-partial",
        1,
        "failed",
        db_path,
    )
    output = GeneratorOutput(flow="ingest", ok=False, books_before=[])
    report = evaluate_ingest(plan, output, repo)
    checks = {check.name: check.passed for check in report.checks}
    assert checks["books_unchanged"] is False
    assert checks["failure_is_clean"] is False
