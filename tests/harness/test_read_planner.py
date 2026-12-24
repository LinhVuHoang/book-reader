from __future__ import annotations

import pytest

from config import settings
from src.harness.errors import (
    AmbiguousBookError,
    BookNotFoundError,
    BookNotReadyError,
    InvalidPageRangeError,
    PageOutOfRangeError,
    UnsupportedRequestError,
)
from src.harness.planner import plan_read
from src.harness.readonly import ReadOnlyRepo
from src.harness.tool_client import DirectToolClient

from harness_helpers import FakeLlm, parsed_request


def _plan(request: str, parsed, library, book_id=None):
    llm = FakeLlm(json_outputs=[parsed])
    plan = plan_read(
        request,
        llm,
        DirectToolClient(),
        ReadOnlyRepo(),
        book_id=book_id,
    )
    return plan, llm


def test_plan_read_summarize_whole_book(library) -> None:
    plan, llm = _plan(
        "Tóm tắt sách Đắc Nhân Tâm",
        parsed_request("summarize", "Đắc Nhân Tâm"),
        library,
    )
    assert llm.json_calls == 1
    assert plan.intent == "summarize"
    assert plan.book.book_id == library.main.id
    assert plan.start_page == 1
    assert plan.end_page == 12
    assert [(b.start_page, b.end_page) for b in plan.batches] == [(1, 10), (11, 12)]
    assert plan.language_hint == "vi"
    assert plan.estimated_llm_calls == 7


def test_plan_read_page_range_get_content(library) -> None:
    plan, _ = _plan(
        "Cho tôi nội dung trang 5 đến 10 của Đắc Nhân Tâm",
        parsed_request("get_content", "Đắc Nhân Tâm", 5, 10),
        library,
    )
    assert plan.intent == "get_content"
    assert plan.start_page == 5
    assert plan.end_page == 10
    assert [(b.start_page, b.end_page) for b in plan.batches] == [(5, 10)]
    assert plan.estimated_llm_calls == 1


def test_plan_read_resolves_accent_insensitive_title(library) -> None:
    plan, _ = _plan(
        "Summarize the book dac nhan tam",
        parsed_request("summarize", "dac nhan tam"),
        library,
    )
    assert plan.book.book_id == library.main.id
    assert plan.language_hint == "en"


def test_plan_read_uses_explicit_book_id(library) -> None:
    plan, _ = _plan(
        "Summarize this",
        parsed_request("summarize", None),
        library,
        book_id=library.basic.id,
    )
    assert plan.book.book_id == library.basic.id
    assert plan.book.title == "Python Cơ Bản"


def test_plan_read_ambiguous_title(library) -> None:
    with pytest.raises(AmbiguousBookError) as info:
        _plan(
            "Tóm tắt sách Python",
            parsed_request("summarize", "Python"),
            library,
        )
    candidates = info.value.details["candidates"]
    assert len(candidates) == 2


def test_plan_read_unsupported(library) -> None:
    with pytest.raises(UnsupportedRequestError):
        _plan(
            "Tóm tắt chương 3",
            parsed_request("unsupported", "Đắc Nhân Tâm", reason="no chapters"),
            library,
        )


def test_plan_read_missing_book(library) -> None:
    with pytest.raises(BookNotFoundError):
        _plan(
            "Tóm tắt sách Không Có",
            parsed_request("summarize", "Không Có"),
            library,
        )


def test_plan_read_book_not_ready(library) -> None:
    with pytest.raises(BookNotReadyError):
        _plan(
            "Tóm tắt sách Sách Đang Xử Lý",
            parsed_request("summarize", "Sách Đang Xử Lý"),
            library,
        )


def test_plan_read_deleted_book_is_not_found(library) -> None:
    with pytest.raises(BookNotFoundError):
        _plan(
            "Tóm tắt sách Sách Đã Xóa",
            parsed_request("summarize", "Sách Đã Xóa"),
            library,
        )


def test_plan_read_invalid_range(library) -> None:
    with pytest.raises(InvalidPageRangeError):
        _plan(
            "Tóm tắt trang 10 đến 5",
            parsed_request("summarize", "Đắc Nhân Tâm", 10, 5),
            library,
        )


def test_plan_read_non_integer_page(library) -> None:
    with pytest.raises(InvalidPageRangeError):
        _plan(
            "Tóm tắt trang 2.5",
            parsed_request("summarize", "Đắc Nhân Tâm", 2.5, None),
            library,
        )


def test_plan_read_page_out_of_range(library) -> None:
    with pytest.raises(PageOutOfRangeError):
        _plan(
            "Tóm tắt đến trang 99",
            parsed_request("summarize", "Đắc Nhân Tâm", None, 99),
            library,
        )


def test_plan_read_too_many_batches(library, monkeypatch) -> None:
    monkeypatch.setattr(settings, "HARNESS_MAX_LLM_CALLS", 5)
    with pytest.raises(Exception) as info:
        _plan(
            "Tóm tắt sách Đắc Nhân Tâm",
            parsed_request("summarize", "Đắc Nhân Tâm"),
            library,
        )
    assert getattr(info.value, "code", "") == "too_many_batches"


def test_plan_read_exact_match_beats_partial(library) -> None:
    plan, _ = _plan(
        "Tóm tắt sách Python Cơ Bản",
        parsed_request("summarize", "Python Cơ Bản"),
        library,
    )
    assert plan.book.book_id == library.basic.id


def test_plan_read_case_insensitive_exact(library) -> None:
    plan, _ = _plan(
        "Tóm tắt sách python cơ bản",
        parsed_request("summarize", "python cơ bản"),
        library,
    )
    assert plan.book.book_id == library.basic.id


def test_plan_read_missing_title(library) -> None:
    from src.harness.errors import UnsupportedRequestError

    with pytest.raises(UnsupportedRequestError):
        _plan(
            "Tóm tắt sách này",
            parsed_request("summarize", None),
            library,
        )


def test_plan_read_invalid_request_text(library) -> None:
    from src.harness.errors import InvalidRequestError

    llm = FakeLlm(json_outputs=[parsed_request("summarize", "Đắc Nhân Tâm")])
    with pytest.raises(InvalidRequestError):
        plan_read(
            "   ", llm, DirectToolClient(), ReadOnlyRepo()
        )
    with pytest.raises(InvalidRequestError):
        plan_read(
            "x" * (settings.QUERY_MAX_CHARS + 1),
            llm,
            DirectToolClient(),
            ReadOnlyRepo(),
        )
    assert llm.json_calls == 0


def test_plan_read_zero_or_negative_page(library) -> None:
    for value in (0, -3):
        with pytest.raises(InvalidPageRangeError):
            _plan(
                "Tóm tắt trang 0",
                parsed_request("summarize", "Đắc Nhân Tâm", value, None),
                library,
            )


def test_plan_read_ninety_five_pages(add_book) -> None:
    add_book("Big", [f"page {n}" for n in range(1, 96)])
    plan = plan_read(
        "Tóm tắt sách Big",
        FakeLlm(json_outputs=[parsed_request("summarize", "Big")]),
        DirectToolClient(),
        ReadOnlyRepo(),
    )
    assert len(plan.batches) == 10
    assert (plan.batches[-1].start_page, plan.batches[-1].end_page) == (91, 95)
    assert plan.estimated_llm_calls == 18


def _plan_title(title: str, library):
    return _plan(f"Tóm tắt sách {title}", parsed_request("summarize", title), library)[0]


def test_plan_read_exact_volume_title_wins(library, add_book) -> None:
    add_book("Đấu La Đại Lục", ["one"])
    last = add_book("Đấu La Đại Lục chương cuối", ["two"])
    assert _plan_title("đấu la đại lục chương cuối", library).book.book_id == last.id


def test_plan_read_longer_request_finds_only_similar_book(library, add_book) -> None:
    book = add_book("Đấu La Đại Lục", ["one"])
    assert _plan_title("Đấu La Đại Lục chương cuối", library).book.book_id == book.id


def test_plan_read_offers_books_similar_in_both_directions(library, add_book) -> None:
    ids = {
        add_book("Đấu La Đại Lục", ["one"]).id,
        add_book("Đấu La Đại Lục chương cuối bản đẹp", ["two"]).id,
    }
    with pytest.raises(AmbiguousBookError) as exc_info:
        _plan_title("Đấu La Đại Lục chương cuối", library)
    candidates = exc_info.value.details["candidates"]
    assert {book["book_id"] for book in candidates} == ids


@pytest.mark.parametrize("wanted", ["tập 1", "tập 2"])
def test_plan_read_another_volume_is_not_similar(wanted, library, add_book) -> None:
    add_book("Đấu La Đại Lục tập 10", ["one"])
    with pytest.raises(BookNotFoundError):
        _plan_title(f"Đấu La Đại Lục {wanted}", library)
