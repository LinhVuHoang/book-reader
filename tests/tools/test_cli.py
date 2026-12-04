from __future__ import annotations

import json

from src.tools.__main__ import main


def test_cli_list_books_prints_json(capsys) -> None:
    code = main(["list_books"])
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert code == 0
    assert result["status"] == "ok"


def test_cli_error_returns_one(capsys) -> None:
    code = main(["get_pages"])
    result = json.loads(capsys.readouterr().out)
    assert code == 1
    assert result["status"] == "error"
