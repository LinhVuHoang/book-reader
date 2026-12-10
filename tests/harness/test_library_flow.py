from __future__ import annotations

import pytest

from src.harness.errors import InvalidRequestError
from src.harness.evaluator import evaluate_library
from src.harness.generator import generate_library
from src.harness.planner import plan_library
from src.harness.readonly import ReadOnlyRepo
from src.harness.tool_client import DirectToolClient


def test_plan_library_validates_title_filter() -> None:
    plan = plan_library("  Python  ")
    assert plan.title_contains == "Python"
    assert plan.only_completed is False

    assert plan_library("   ").title_contains is None
    assert plan_library(None, only_completed=True).only_completed is True


def test_plan_library_rejects_bad_inputs() -> None:
    with pytest.raises(InvalidRequestError):
        plan_library(123)  # type: ignore[arg-type]
    with pytest.raises(InvalidRequestError):
        plan_library("x" * 201)


def test_generate_library_lists_books(library) -> None:
    tools = DirectToolClient()
    output = generate_library(plan_library(), tools)

    titles = [book["title"] for book in output.books]
    assert "Đắc Nhân Tâm" in titles
    assert "Sách Đã Xóa" not in titles
    assert output.count == len(output.books)
    assert output.tool_calls == 1


def test_generate_library_filters_by_title(library) -> None:
    output = generate_library(plan_library("python"), DirectToolClient())
    titles = sorted(book["title"] for book in output.books)
    assert titles == ["Python Cơ Bản", "Python Nâng Cao"]


def test_generate_library_only_completed(library) -> None:
    output = generate_library(
        plan_library(None, only_completed=True), DirectToolClient()
    )
    assert all(book["status"] == "completed" for book in output.books)
    assert all("Đang Xử Lý" not in book["title"] for book in output.books)


def test_library_flow_passes_evaluation(library) -> None:
    plan = plan_library("python")
    output = generate_library(plan, DirectToolClient())
    report = evaluate_library(plan, output, ReadOnlyRepo())
    assert report.passed is True
    assert report.repairable is True
    assert all(check.passed for check in report.checks)


def _failed_names(report) -> set[str]:
    return {check.name for check in report.checks if not check.passed}


def test_library_evaluation_detects_count_mismatch(library) -> None:
    plan = plan_library()
    output = generate_library(plan, DirectToolClient())
    output.count = output.count + 1
    report = evaluate_library(plan, output, ReadOnlyRepo())
    assert "count_matches" in _failed_names(report)


def test_library_evaluation_detects_missing_book(library) -> None:
    plan = plan_library()
    output = generate_library(plan, DirectToolClient())
    output.books = output.books[:-1]
    output.count = len(output.books)
    report = evaluate_library(plan, output, ReadOnlyRepo())
    assert "matches_database" in _failed_names(report)


def test_library_evaluation_detects_bad_filter(library) -> None:
    plan = plan_library("python")
    output = generate_library(plan, DirectToolClient())
    output.books[0]["title"] = "Cooking"
    report = evaluate_library(plan, output, ReadOnlyRepo())
    assert "filter_respected" in _failed_names(report)


def test_library_evaluation_detects_deleted_book(library) -> None:
    plan = plan_library()
    output = generate_library(plan, DirectToolClient())
    output.books.append(
        {
            "book_id": library.deleted.id,
            "title": "Sách Đã Xóa",
            "total_pages": 4,
            "status": "completed",
        }
    )
    output.count = len(output.books)
    report = evaluate_library(plan, output, ReadOnlyRepo())
    assert "no_deleted_books" in _failed_names(report)


def test_library_evaluation_detects_bad_order(library) -> None:
    plan = plan_library()
    output = generate_library(plan, DirectToolClient())
    output.books = list(reversed(output.books))
    report = evaluate_library(plan, output, ReadOnlyRepo())
    assert "ordered_by_id" in _failed_names(report)
