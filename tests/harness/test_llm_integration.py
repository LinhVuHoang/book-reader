from __future__ import annotations

import pytest

from src.harness.evaluator import evaluate_read
from src.harness.generator import generate_read
from src.harness.llm import build_llms
from src.harness.planner import plan_read
from src.harness.readonly import ReadOnlyRepo
from src.harness.tool_client import DirectToolClient

pytestmark = pytest.mark.llm


def test_planner_parses_requests(library) -> None:
    llms = build_llms()
    repo = ReadOnlyRepo()
    tools = DirectToolClient()

    whole = plan_read("Tóm tắt sách Python Cơ Bản", llms.planner_llm, tools, repo)
    assert whole.intent == "summarize"
    assert (whole.start_page, whole.end_page) == (1, 8)

    range_plan = plan_read(
        "Cho nội dung sách Python Cơ Bản trang 2 đến 4",
        llms.planner_llm,
        tools,
        repo,
    )
    assert range_plan.intent == "get_content"
    assert (range_plan.start_page, range_plan.end_page) == (2, 4)


def test_planner_keeps_volume_words_in_title(add_book) -> None:
    llms = build_llms()
    book = add_book("Đấu la đại lục chương cuối", ["one", "two"])
    plan = plan_read(
        "Tóm tắt sách Đấu la đại lục chương cuối",
        llms.planner_llm,
        DirectToolClient(),
        ReadOnlyRepo(),
    )
    assert plan.intent == "summarize"
    assert plan.book.book_id == book.id


def test_summary_passes_with_real_model(add_book) -> None:
    add_book(
        "Real Summary",
        [
            "The first page talks about the sun and the moon.",
            "The second page explains how plants grow from seeds.",
            "The third page lists simple ways to save water.",
        ],
    )
    llms = build_llms()
    repo = ReadOnlyRepo()
    tools = DirectToolClient()
    plan = plan_read(
        "Tóm tắt sách Real Summary", llms.planner_llm, tools, repo
    )
    output = generate_read(plan, tools, llms.generator_llm)
    report = evaluate_read(plan, output, repo, llms.evaluator_llm)
    assert report.passed is True
