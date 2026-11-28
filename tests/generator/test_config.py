from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from config import settings
from src.generator.errors import ConfigError
from src.generator.gemini_client import GeminiClient


def test_import_and_settings_work_without_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with monkeypatch.context() as patch:
        patch.setenv("BOOK_READER_ENV_FILE", str(tmp_path / "missing.env"))
        patch.delenv("GEMINI_API_KEY", raising=False)
        module = importlib.reload(settings)
        assert module.GEMINI_API_KEY is None
    importlib.reload(settings)


def test_gemini_client_without_key_raises_config_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with monkeypatch.context() as patch:
        patch.setenv("BOOK_READER_ENV_FILE", str(tmp_path / "missing.env"))
        patch.delenv("GEMINI_API_KEY", raising=False)
        importlib.reload(settings)
        with pytest.raises(ConfigError) as exc_info:
            GeminiClient()
        assert "GEMINI_API_KEY" in exc_info.value.message
    importlib.reload(settings)


def test_env_file_populates_missing_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / "test.env"
    env_file.write_text("GEMINI_API_KEY=fake-key-from-env-file\n", encoding="utf-8")
    with monkeypatch.context() as patch:
        patch.setenv("BOOK_READER_ENV_FILE", str(env_file))
        patch.delenv("GEMINI_API_KEY", raising=False)
        module = importlib.reload(settings)
        assert module.GEMINI_API_KEY == "fake-key-from-env-file"
    importlib.reload(settings)


def test_environment_overrides_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    overrides = {
        "GEMINI_MODEL": "gemini-test-model",
        "LLM_TIMEOUT_SECONDS": "12",
        "LLM_MAX_RETRIES": "4",
        "QUERY_MAX_CHARS": "321",
        "CONTENT_MAX_CHARS": "4321",
        "SUMMARY_BATCH_CHARS": "5432",
    }
    with monkeypatch.context() as patch:
        for name, value in overrides.items():
            patch.setenv(name, value)
        module = importlib.reload(settings)
        assert module.GEMINI_MODEL == "gemini-test-model"
        assert module.LLM_TIMEOUT_SECONDS == 12
        assert module.LLM_MAX_RETRIES == 4
        assert module.QUERY_MAX_CHARS == 321
        assert module.CONTENT_MAX_CHARS == 4321
        assert module.SUMMARY_BATCH_CHARS == 5432
    importlib.reload(settings)
