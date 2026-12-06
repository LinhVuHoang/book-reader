from __future__ import annotations

import logging
import sys

import pytest
from mcp.shared.memory import create_connected_server_and_client_session as connect

from config import settings
from config.logging_config import HANDLER_TAG, setup_logging
from src.mcp_server.server import create_server


def _tagged_handlers() -> list[logging.Handler]:
    return [
        handler
        for handler in logging.getLogger().handlers
        if getattr(handler, HANDLER_TAG, False)
    ]


def _flush_all() -> None:
    for handler in logging.getLogger().handlers:
        handler.flush()


def test_console_handler_targets_stderr(tmp_path) -> None:
    setup_logging("INFO", str(tmp_path / "logs" / "stderr.log"))
    console_handlers = [
        handler
        for handler in _tagged_handlers()
        if isinstance(handler, logging.StreamHandler)
        and not isinstance(handler, logging.FileHandler)
    ]
    assert console_handlers
    for handler in console_handlers:
        assert handler.stream is sys.stderr


def test_relative_log_path_resolved_against_project_root(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "BASE_DIR", tmp_path)
    monkeypatch.setattr(settings, "LOG_FILE", "logs/relative.log")

    setup_logging("INFO", None)

    assert (tmp_path / "logs" / "relative.log").exists()


def test_double_setup_does_not_duplicate_handlers(tmp_path) -> None:
    log_path = tmp_path / "logs" / "double.log"

    setup_logging("INFO", str(log_path))
    setup_logging("INFO", str(log_path))

    assert len(_tagged_handlers()) == 2
    logging.getLogger("mcp.test").info("once")
    _flush_all()
    assert len(log_path.read_text(encoding="utf-8").splitlines()) == 1


def test_unwritable_log_path_falls_back_to_stderr(tmp_path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    bad_path = blocker / "logs" / "server.log"

    setup_logging("INFO", str(bad_path))

    tagged = _tagged_handlers()
    assert tagged
    assert not any(
        isinstance(handler, logging.FileHandler) for handler in tagged
    )


@pytest.mark.anyio
async def test_log_file_has_records_without_private_data(
    tmp_path, library, make_pdf, result_payload
) -> None:
    log_path = tmp_path / "logs" / "privacy.log"
    setup_logging("INFO", str(log_path))
    make_pdf(["ZZPAGESECRETZZ logging page"], "ZZPRIVATEFILENAMEZZ.pdf")

    async with connect(create_server()) as session:
        result = await session.call_tool(
            "list_books", {"title_contains": "ZZPRIVATEFILTERZZ"}
        )
        assert result.isError is False
        result_payload(result)

        result = await session.call_tool(
            "ingest_book",
            {"file_path": "ZZPRIVATEFILENAMEZZ.pdf", "title": "ZZPRIVATETITLEZZ"},
        )
        assert result.isError is False
        result_payload(result)

        result = await session.call_tool(
            "get_pages",
            {"title": library.main.title, "start_page": 1, "end_page": 2},
        )
        assert result.isError is False
        result_payload(result)

    _flush_all()
    text = log_path.read_text(encoding="utf-8")

    assert "tool started" in text
    assert "tool finished" in text
    for secret in (
        "ZZPRIVATEFILTERZZ",
        "ZZPRIVATEFILENAMEZZ",
        "ZZPRIVATETITLEZZ",
        "ZZPAGESECRETZZ",
        "SECRET_BOOK_TEXT_987",
    ):
        assert secret not in text
