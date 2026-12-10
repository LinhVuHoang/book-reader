from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from src.harness.schemas import ParsedRequest
from src.ingestion.Extract_OCR import OcrResult


class FakeOcrEngine:
    def __init__(
        self,
        results: list[OcrResult] | None = None,
        default: OcrResult | None = None,
    ) -> None:
        self.results = list(results or [])
        self.default = default or OcrResult("OCR text", 92.0)
        self.calls: list[tuple[int, int]] = []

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
        json_outputs: list[Any] | None = None,
        text_outputs: list[Any] | None = None,
        json_error: Exception | None = None,
        text_error: Exception | None = None,
    ) -> None:
        self.json_outputs = list(json_outputs or [])
        self.text_outputs = list(text_outputs or [])
        self.json_error = json_error
        self.text_error = text_error
        self.calls: list[LlmCall] = []
        self.json_calls = 0
        self.text_calls = 0

    def generate_json(
        self, system_prompt: str, user_prompt: str, schema: type[BaseModel]
    ) -> Any:
        self.calls.append(LlmCall(system_prompt, user_prompt, schema))
        self.json_calls += 1
        if self.json_error is not None:
            raise self.json_error
        if not self.json_outputs:
            raise AssertionError("no scripted json output")
        output = self.json_outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        if isinstance(output, BaseModel):
            return output
        return schema.model_validate(output)

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append(LlmCall(system_prompt, user_prompt))
        self.text_calls += 1
        if self.text_error is not None:
            raise self.text_error
        if not self.text_outputs:
            return "summary"
        output = self.text_outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        return output


def parsed_request(
    intent: str = "summarize",
    title: str | None = "Đắc Nhân Tâm",
    start: Any = None,
    end: Any = None,
    reason: str | None = None,
) -> ParsedRequest:
    return ParsedRequest(
        intent=intent,
        book_title=title,
        start_page=start,
        end_page=end,
        unsupported_reason=reason,
    )
