from __future__ import annotations

from src.harness.readonly import ReadOnlyRepo
from src.harness.runner import HarnessDeps, run_ingest, run_library, run_read

from harness_helpers import FakeLlm, parsed_request


def _grade():
    return {
        "faithfulness": 5,
        "coverage": 4,
        "outside_knowledge": False,
        "language_ok": True,
        "notes": "",
    }


def _final():
    return {
        "faithful_to_parts": 5,
        "language_ok": True,
        "structure_ok": True,
        "notes": "",
    }


def test_ingest_then_read_then_library(make_pdf, jsonable) -> None:
    make_pdf(["alpha page one", "beta page two", "gamma page three"], "book.pdf")
    ingest = run_ingest("book.pdf", title="Book")
    jsonable(ingest)
    assert ingest.status == "passed"

    content_planner = FakeLlm(
        json_outputs=[parsed_request("get_content", "Book", 1, 3)]
    )
    content = run_read(
        "Cho nội dung sách Book",
        deps=HarnessDeps(planner_llm=content_planner),
    )
    jsonable(content)
    assert content.status == "passed"
    assert "alpha page one" in content.answer["content"]

    planner = FakeLlm(json_outputs=[parsed_request("summarize", "Book", 1, 3)])
    generator = FakeLlm(text_outputs=["Tom tat"])
    evaluator = FakeLlm(json_outputs=[_grade()])
    summary = run_read(
        "Tóm tắt sách Book",
        deps=HarnessDeps(
            planner_llm=planner,
            generator_llm=generator,
            evaluator_llm=evaluator,
        ),
    )
    jsonable(summary)
    assert summary.status == "passed"
    assert summary.answer["summary"] == "Tom tat"

    library = run_library()
    jsonable(library)
    assert library.status == "passed"
    assert any(book["title"] == "Book" for book in library.answer["books"])


def test_scanned_book_uses_ocr(
    make_scanned_pdf, fake_engine, monkeypatch, jsonable
) -> None:
    from src.tools import runtime

    monkeypatch.setattr(runtime, "get_ocr_engine", lambda: fake_engine)
    make_scanned_pdf(["scan one", "scan two"], name="scan.pdf")
    ingest = run_ingest("scan.pdf", title="Scan")
    assert ingest.status == "passed"

    book_id = ingest.answer["book"]["book_id"]
    pages = ReadOnlyRepo().get_pages(book_id)
    assert all(page.method == "ocr" for page in pages)

    planner = FakeLlm(
        json_outputs=[parsed_request("get_content", "Scan", 1, 2)]
    )
    content = run_read(
        "Cho nội dung sách Scan",
        deps=HarnessDeps(planner_llm=planner),
    )
    jsonable(content)
    assert content.status == "passed"
    assert "OCR text" in content.answer["content"]


def test_twenty_five_pages_three_batches(make_pdf, jsonable) -> None:
    make_pdf([f"page {number} body" for number in range(1, 26)], "long.pdf")
    ingest = run_ingest("long.pdf", title="Long")
    assert ingest.status == "passed"

    planner = FakeLlm(json_outputs=[parsed_request("summarize", "Long", None, None)])
    generator = FakeLlm(text_outputs=["S1", "S2", "S3", "MERGE"])
    evaluator = FakeLlm(
        json_outputs=[_grade(), _grade(), _grade(), _final()]
    )
    result = run_read(
        "Tóm tắt sách Long",
        deps=HarnessDeps(
            planner_llm=planner,
            generator_llm=generator,
            evaluator_llm=evaluator,
        ),
    )
    jsonable(result)

    assert result.status == "passed"
    assert len(result.plan["batches"]) == 3
    assert len(result.generator["batches"]) == 3
    assert result.answer["summary"] == "MERGE"
    assert result.stats["llm_calls"] == result.plan["estimated_llm_calls"]
    assert result.stats["llm_calls"] == 9
