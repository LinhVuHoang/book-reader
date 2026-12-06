from __future__ import annotations

import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_PATH = PROJECT_ROOT / "docs" / "claude_desktop_config.example.json"


def _load() -> dict:
    return json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))


def test_example_is_valid_and_has_the_server_entry() -> None:
    document = _load()
    entry = document["mcpServers"]["book-reader"]
    assert entry["args"] == ["-m", "src.mcp_server"]
    assert entry["command"]
    assert entry["env"]["PYTHONPATH"]


def test_example_uses_placeholders_and_holds_no_secret() -> None:
    text = EXAMPLE_PATH.read_text(encoding="utf-8")
    entry = _load()["mcpServers"]["book-reader"]

    assert "<ABSOLUTE PATH TO THE PROJECT>" in entry["command"]
    assert entry["env"]["PYTHONPATH"] == "<ABSOLUTE PATH TO THE PROJECT>"

    lowered = text.lower()
    for secret in ("gemini_api_key", "api_key", "password", "secret", "token"):
        assert secret not in lowered
