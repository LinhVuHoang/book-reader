from __future__ import annotations

from pathlib import Path

import pytest

from src.harness.errors import (
    DuplicateBookError,
    EmptyInputError,
    IngestFileNotFoundError,
    InvalidFormatError,
    PathNotAllowedError,
)
from src.harness.evaluator import evaluate_ingest
from src.harness.generator import generate_ingest
from src.harness.planner import plan_ingest
from src.harness.readonly import ReadOnlyRepo
from src.harness.tool_client import DirectToolClient


def test_plan_ingest_missing_file(input_dir: Path) -> None:
    with pytest.raises(IngestFileNotFoundError):
        plan_ingest("nope.pdf", input_dir=input_dir)


def test_plan_ingest_rejects_path_tricks(input_dir: Path) -> None:
    with pytest.raises(PathNotAllowedError):
        plan_ingest("../book.pdf", input_dir=input_dir)
    with pytest.raises(PathNotAllowedError):
        plan_ingest("..\\book.pdf", input_dir=input_dir)


def test_plan_ingest_rejects_non_pdf(input_dir: Path) -> None:
    with pytest.raises(InvalidFormatError):
        plan_ingest("book.txt", input_dir=input_dir)


def test_plan_ingest_rejects_empty_file(input_dir: Path) -> None:
    path = input_dir / "empty.pdf"
    path.write_bytes(b"")
    with pytest.raises(EmptyInputError):
        plan_ingest("empty.pdf", input_dir=input_dir)


def test_plan_ingest_rejects_bad_header(input_dir: Path) -> None:
    path = input_dir / "bad.pdf"
    path.write_bytes(b"not a pdf")
    with pytest.raises(InvalidFormatError):
        plan_ingest("bad.pdf", input_dir=input_dir)


def test_plan_ingest_reads_pdf(make_pdf) -> None:
    make_pdf(["page one", "page two", "page three"], name="book.pdf")
    plan = plan_ingest("book.pdf", title="  My   Book ")

    assert plan.total_pages == 3
    assert plan.estimated_ocr_pages == 0
    assert plan.title == "My Book"
    assert plan.size_bytes > 0
    assert plan.expectations["total_pages"] == 3


def test_plan_ingest_detects_scanned_pages(make_scanned_pdf) -> None:
    make_scanned_pdf(["hello", "world"], name="scan.pdf")
    plan = plan_ingest("scan.pdf", input_dir=None)
    assert plan.total_pages == 2
    assert plan.estimated_ocr_pages == 2


def test_ingest_flow_generates_and_passes(make_pdf) -> None:
    make_pdf(["alpha beta", "gamma delta"], name="book.pdf")
    plan = plan_ingest("book.pdf")
    tools = DirectToolClient()
    repo = ReadOnlyRepo()
    output = generate_ingest(plan, tools, repo)

    assert output.ok is True
    assert output.tool_calls == 1
    book_id = output.tool_result["book"]["book_id"]

    report = evaluate_ingest(plan, output, repo)
    assert report.passed is True
    assert report.repairable is False
    assert all(check.passed for check in report.checks)

    record = repo.get_book(book_id)
    assert record is not None
    assert record.status == "completed"


def test_ingest_flow_reports_tool_failure_cleanly(make_pdf) -> None:
    make_pdf(["alpha beta"], name="book.pdf")
    plan = plan_ingest("book.pdf")

    class FailingTool:
        calls = 0

        def call(self, name, arguments):
            self.calls += 1
            return {
                "status": "error",
                "error_code": "low_confidence",
                "message": "OCR confidence below threshold.",
            }

    repo = ReadOnlyRepo()
    output = generate_ingest(plan, FailingTool(), repo)
    assert output.ok is False
    assert output.error_code == "low_confidence"

    report = evaluate_ingest(plan, output, repo)
    assert report.passed is False
    by_name = {check.name: check.passed for check in report.checks}
    assert by_name["books_unchanged"] is True
    assert by_name["failure_is_clean"] is True


def test_plan_ingest_detects_duplicate(make_pdf) -> None:
    make_pdf(["alpha beta"], name="book.pdf")
    plan = plan_ingest("book.pdf")
    repo = ReadOnlyRepo()
    generate_ingest(plan, DirectToolClient(), repo)

    with pytest.raises(DuplicateBookError):
        plan_ingest("book.pdf", repo=repo)
