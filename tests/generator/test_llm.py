from __future__ import annotations

import os

import pytest

from config import settings
from src.generator.errors import UnsupportedRequestError
from src.generator.gemini_client import GeminiClient
from src.generator.prompts import (
    QUERY_PARSER_SYSTEM_PROMPT,
    SUMMARY_SYSTEM_PROMPT,
    build_parser_prompt,
    build_summary_prompt,
)
from src.generator.book_lookup import normalize_title
from src.generator.schemas import ParsedQuery
from src.generator.validators import validate_parsed_query

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(
        not os.getenv("GEMINI_API_KEY"), reason="GEMINI_API_KEY is not set"
    ),
]


@pytest.fixture(scope="module")
def client() -> GeminiClient:
    return GeminiClient(api_key=os.getenv("GEMINI_API_KEY"))


@pytest.mark.parametrize(
    ("query", "intent", "title", "start", "end"),
    [
        ("Tóm tắt sách Đắc Nhân Tâm", "summarize", "Đắc Nhân Tâm", None, None),
        ("tom tat sach dac nhan tam", "summarize", "dac nhan tam", None, None),
        ("Cho tôi toàn bộ nội dung cuốn Sapiens", "get_content", "Sapiens", None, None),
        ("Cho nội dung trang 20 đến 25 của Sapiens", "get_content", "Sapiens", 20, 25),
        ("Summarize Clean Code page 7", "summarize", "Clean Code", 7, 7),
        ("Tóm tắt từ trang 50 sách Sapiens", "summarize", "Sapiens", 50, None),
        ("Tóm tắt Sapiens đến trang 10", "summarize", "Sapiens", None, 10),
        ("Tóm tắt 10 trang đầu của Clean Code", "summarize", "Clean Code", 1, 10),
        (
            "Tóm tắt sách Đấu la đại lục chương cuối",
            "summarize",
            "Đấu la đại lục chương cuối",
            None,
            None,
        ),
        (
            "Cho nội dung sách Harry Potter phần 2 từ trang 1 đến trang 5",
            "get_content",
            "Harry Potter phần 2",
            1,
            5,
        ),
        ("Tóm tắt chương 3 của Sapiens", "unsupported", "", None, None),
        ("Tóm tắt chương cuối của Sapiens", "unsupported", "", None, None),
        ("Sapiens nói gì về nông nghiệp?", "unsupported", "", None, None),
        ("Hello", "unsupported", "", None, None),
    ],
)
def test_real_parser(
    client: GeminiClient,
    query: str,
    intent: str,
    title: str,
    start: int | None,
    end: int | None,
) -> None:
    parsed = client.generate_json(
        QUERY_PARSER_SYSTEM_PROMPT, build_parser_prompt(query), ParsedQuery
    )
    assert isinstance(parsed, ParsedQuery)
    assert parsed.intent == intent
    if intent == "unsupported":
        with pytest.raises(UnsupportedRequestError):
            validate_parsed_query(parsed)
        return

    checked = validate_parsed_query(parsed)
    assert normalize_title(checked.book_title or "") == normalize_title(title)
    assert checked.start_page == start
    assert checked.end_page == end


def test_real_summary_is_in_query_language(client: GeminiClient) -> None:
    prompt = build_summary_prompt(
        "Test Book",
        1,
        3,
        "[Page 1]\nTrang một nói về thời tiết.",
        "Vietnamese",
    )
    summary = client.generate_text(SUMMARY_SYSTEM_PROMPT, prompt)
    assert summary.strip()
    assert any(char in summary for char in "ăâđèéêìíòóôơùúưỳýỵ")


def test_default_model_is_available(client: GeminiClient) -> None:
    names = [model.name or "" for model in client._client.models.list()]
    assert any(settings.GEMINI_MODEL in name for name in names)
