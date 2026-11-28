from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from config import settings
from src.database.repository import BookRecord, PageRecord

from .errors import EmptyContentError, LlmError
from .gemini_client import LlmClient
from .prompts import (
    REDUCE_SYSTEM_PROMPT,
    SUMMARY_SYSTEM_PROMPT,
    build_reduce_prompt,
    build_summary_prompt,
)

logger = logging.getLogger(__name__)

_MAX_REDUCE_LEVELS = 3


@dataclass(frozen=True)
class _Part:
    start_page: int
    end_page: int
    text: str


def _page_text(page: PageRecord) -> str:
    return f"[Page {page.page_number}]\n{page.content or ''}"


def _group_pages(
    pages: Sequence[PageRecord], batch_chars: int
) -> list[list[PageRecord]]:
    groups: list[list[PageRecord]] = []
    current: list[PageRecord] = []
    used = 0

    for page in pages:
        addition = len(_page_text(page)) + (2 if current else 0)
        if current and used + addition > batch_chars:
            groups.append(current)
            current = []
            used = 0
            addition = len(_page_text(page))
        current.append(page)
        used += addition

    if current:
        groups.append(current)
    return groups


def _group_parts(parts: Sequence[_Part], batch_chars: int) -> list[list[_Part]]:
    groups: list[list[_Part]] = []
    current: list[_Part] = []
    used = 0

    for part in parts:
        addition = len(part.text) + (2 if current else 0)
        if current and used + addition > batch_chars:
            groups.append(current)
            current = []
            used = 0
            addition = len(part.text)
        current.append(part)
        used += addition

    if current:
        groups.append(current)
    return groups


def _reply_text(reply: str | None) -> str:
    text = reply.strip() if reply else ""
    if not text:
        raise LlmError("LLM returned an empty summary")
    return text


def summarize(
    book: BookRecord,
    start: int,
    end: int,
    pages: Sequence[PageRecord],
    llm: LlmClient,
    batch_chars: int | None = None,
    language_hint: str | None = None,
) -> str:
    usable = [page for page in pages if (page.content or "").strip()]
    if not usable:
        raise EmptyContentError("No content in the requested page range")

    limit = max(1, settings.SUMMARY_BATCH_CHARS if batch_chars is None else batch_chars)
    page_groups = _group_pages(usable, limit)
    logger.debug(
        "summary batches count=%d sizes=%s",
        len(page_groups),
        [sum(len(_page_text(page)) for page in group) for group in page_groups],
    )

    parts: list[_Part] = []
    for group in page_groups:
        group_start = group[0].page_number
        group_end = group[-1].page_number
        prompt = build_summary_prompt(
            book.title,
            group_start,
            group_end,
            "\n\n".join(_page_text(page) for page in group),
            language_hint,
        )
        text = _reply_text(llm.generate_text(SUMMARY_SYSTEM_PROMPT, prompt))
        parts.append(_Part(group_start, group_end, text))

    if len(parts) == 1:
        return parts[0].text

    for level in range(1, _MAX_REDUCE_LEVELS + 1):
        groups = _group_parts(parts, limit)
        reduced: list[_Part] = []
        for group in groups:
            prompt = build_reduce_prompt(
                book.title,
                [(part.start_page, part.end_page, part.text) for part in group],
            )
            text = _reply_text(llm.generate_text(REDUCE_SYSTEM_PROMPT, prompt))
            reduced.append(
                _Part(group[0].start_page, group[-1].end_page, text)
            )
        parts = reduced
        logger.debug("summary reduce level=%d parts=%d", level, len(parts))
        if len(parts) == 1:
            return parts[0].text

    raise LlmError(f"Summary reduce exceeded {_MAX_REDUCE_LEVELS} levels")
