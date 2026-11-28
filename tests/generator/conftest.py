from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel

from config.logging_config import HANDLER_TAG
from src.database.init_db import init_db
from src.database.repository import (
    PageData,
    create_book,
    insert_pages,
    soft_delete_book,
)
from src.generator.schemas import ParsedQuery


@dataclass
class LlmCall:
    system_prompt: str
    user_prompt: str
    schema: type[BaseModel] | None = None


class FakeLlm:
    def __init__(
        self,
        parsed: ParsedQuery | None = None,
        texts: list[str | Exception] | None = None,
        json_error: Exception | None = None,
        text_error: Exception | None = None,
    ) -> None:
        self.parsed = parsed
        self.texts = list(texts) if texts is not None else ["summary"]
        self.json_error = json_error
        self.text_error = text_error
        self.calls: list[LlmCall] = []
        self.json_calls = 0
        self.text_calls = 0

    def generate_json(
        self, system_prompt: str, user_prompt: str, schema: type[BaseModel]
    ) -> BaseModel:
        self.calls.append(LlmCall(system_prompt, user_prompt, schema))
        self.json_calls += 1
        if self.json_error is not None:
            raise self.json_error
        if self.parsed is None:
            raise AssertionError("no scripted ParsedQuery")
        return self.parsed

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append(LlmCall(system_prompt, user_prompt))
        self.text_calls += 1
        if self.text_error is not None:
            raise self.text_error
        index = min(self.text_calls - 1, len(self.texts) - 1)
        result = self.texts[index]
        if isinstance(result, Exception):
            raise result
        return result


def parsed_query(
    intent: str = "summarize",
    title: str = "Đắc Nhân Tâm",
    start: Any = None,
    end: Any = None,
    reason: str | None = None,
) -> ParsedQuery:
    return ParsedQuery(
        intent=intent,
        book_title=title,
        start_page=start,
        end_page=end,
        unsupported_reason=reason,
    )


@pytest.fixture(autouse=True)
def clean_generator_logging() -> Iterator[None]:
    root = logging.getLogger()
    previous_level = root.level
    yield
    for handler in list(root.handlers):
        if getattr(handler, HANDLER_TAG, False):
            root.removeHandler(handler)
            handler.close()
    root.setLevel(previous_level)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "generator.db"
    init_db(path)
    return path


@pytest.fixture
def library(db_path: Path) -> SimpleNamespace:
    main = create_book(
        "Đắc Nhân Tâm", "dac.pdf", "hash-dac", 12, "completed", db_path
    )
    pages = [
        PageData(number, f"SECRET_BOOK_TEXT_987 page {number}", "text")
        for number in range(1, 13)
    ]
    pages[3] = PageData(4, "", "text")
    pages[4] = PageData(5, "OCR page five", "ocr")
    pages[5] = PageData(6, "OCR page six", "ocr")
    insert_pages(main.id, pages, db_path)

    basic = create_book(
        "Python Cơ Bản", "basic.pdf", "hash-basic", 8, "completed", db_path
    )
    advanced = create_book(
        "Python Nâng Cao", "advanced.pdf", "hash-advanced", 9, "completed", db_path
    )
    processing = create_book(
        "Sách Đang Xử Lý", "processing.pdf", "hash-processing", 3, "processing", db_path
    )
    deleted = create_book(
        "Sách Đã Xóa", "deleted.pdf", "hash-deleted", 4, "completed", db_path
    )
    soft_delete_book(deleted.id, db_path)
    return SimpleNamespace(
        main=main,
        pages=pages,
        basic=basic,
        advanced=advanced,
        processing=processing,
        deleted=deleted,
    )
