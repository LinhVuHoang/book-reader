from __future__ import annotations

import json
import logging

import pytest

from src.database import repository
from src.tools.list_books import list_books


def test_unexpected_exception_returns_internal_error(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail(*args, **kwargs):
        raise RuntimeError("boom secret")

    monkeypatch.setattr(repository, "list_books", fail)
    caplog.set_level(logging.INFO)

    result = list_books()

    assert result["status"] == "error"
    assert result["error_code"] == "internal_error"
    assert result["message"] == "Something went wrong while running the tool."
    assert "traceback" not in json.dumps(result).lower()
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].exc_info is not None


def test_tool_logs_started_and_finished_without_arguments(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    secret = "SECRET_FILTER_VALUE"

    list_books(title_contains=secret)

    assert "tool started name=list_books" in caplog.text
    assert "tool finished name=list_books" in caplog.text
    assert "status=ok" in caplog.text
    assert secret not in caplog.text
