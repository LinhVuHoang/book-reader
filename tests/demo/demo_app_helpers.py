from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from streamlit.testing.v1 import AppTest

from config import settings
from src.demo import services
from src.ingestion.Extract_OCR import OcrResult

APP_PATH = Path(__file__).resolve().parents[2] / "src" / "demo" / "app.py"


@dataclass
class FakeOcrEngine:
    results: list[OcrResult] = field(default_factory=list)
    default: OcrResult = OcrResult("OCR text", 92.0)
    calls: list[tuple[int, int]] = field(default_factory=list)

    def recognize(self, image: Any) -> OcrResult:
        self.calls.append(image.size)
        index = len(self.calls) - 1
        return self.results[index] if index < len(self.results) else self.default


@dataclass
class LlmCall:
    system_prompt: str
    user_prompt: str
    schema: type[BaseModel] | None = None


class FakeLlm:
    def __init__(
        self,
        parsed: BaseModel | None = None,
        texts: list[str | Exception] | None = None,
    ) -> None:
        self.parsed = parsed
        self.texts = list(texts) if texts is not None else ["Tóm tắt giả"]
        self.calls: list[LlmCall] = []

    def generate_json(
        self, system_prompt: str, user_prompt: str, schema: type[BaseModel]
    ) -> BaseModel:
        self.calls.append(LlmCall(system_prompt, user_prompt, schema))
        if self.parsed is None:
            raise AssertionError("no scripted ParsedQuery")
        return self.parsed

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append(LlmCall(system_prompt, user_prompt))
        index = min(len(self.calls) - 1, len(self.texts) - 1)
        result = self.texts[index]
        if isinstance(result, Exception):
            raise result
        return result


def make_app(
    db_path: Path,
    tmp_path: Path,
    monkeypatch: Any,
    api_key: str | None = None,
) -> AppTest:
    monkeypatch.setattr(services, "get_db_path", lambda: db_path)
    monkeypatch.setattr(settings, "LOG_FILE", str(tmp_path / "logs" / "demo.log"))
    monkeypatch.setattr(settings, "GEMINI_API_KEY", api_key)
    return AppTest.from_file(str(APP_PATH), default_timeout=10)
