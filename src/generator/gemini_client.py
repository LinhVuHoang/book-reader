from __future__ import annotations

import logging
import time
from typing import Protocol

from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

from config import settings

from .errors import ConfigError, LlmError, QueryParseError

logger = logging.getLogger(__name__)

_TRANSIENT_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}
_TRANSIENT_MARKERS = (
    "timeout",
    "timed out",
    "rate limit",
    "temporarily unavailable",
    "overloaded",
    "deadline exceeded",
)


class LlmClient(Protocol):
    def generate_text(self, system_prompt: str, user_prompt: str) -> str: ...

    def generate_json(
        self, system_prompt: str, user_prompt: str, schema: type[BaseModel]
    ) -> BaseModel: ...


def _is_transient(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    code = getattr(exc, "code", None)
    if isinstance(code, int) and code in _TRANSIENT_STATUS_CODES:
        return True
    message = str(exc).lower()
    return any(marker in message for marker in _TRANSIENT_MARKERS)


class GeminiClient:
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        key = settings.GEMINI_API_KEY if api_key is None else api_key
        if not key:
            raise ConfigError("GEMINI_API_KEY is not set")

        resolved_timeout = settings.LLM_TIMEOUT_SECONDS if timeout is None else timeout
        if resolved_timeout <= 0:
            raise ConfigError("LLM_TIMEOUT_SECONDS must be positive")

        self.model = settings.GEMINI_MODEL if model is None else model
        self.max_retries = (
            settings.LLM_MAX_RETRIES if max_retries is None else max_retries
        )
        if self.max_retries < 0:
            raise ConfigError("LLM_MAX_RETRIES must not be negative")

        self._client = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(timeout=int(resolved_timeout * 1000)),
        )

    def _config(
        self, system_prompt: str, schema: type[BaseModel] | None = None
    ) -> types.GenerateContentConfig:
        if schema is None:
            return types.GenerateContentConfig(system_instruction=system_prompt)
        if self.model.startswith(("gemini-3", "gemini-4")):
            return types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=schema,
                thinking_config=types.ThinkingConfig(thinking_level="LOW"),
            )
        return types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0.0,
        )

    def _call(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[BaseModel] | None = None,
    ) -> str:
        config = self._config(system_prompt, schema)
        started = time.monotonic()
        for attempt in range(self.max_retries + 1):
            try:
                response = self._client.models.generate_content(
                    model=self.model,
                    contents=user_prompt,
                    config=config,
                )
                usage = getattr(response, "usage_metadata", None)
                logger.debug(
                    "llm call completed attempt=%d retries=%d duration_seconds=%.3f "
                    "prompt_tokens=%s output_tokens=%s",
                    attempt + 1,
                    attempt,
                    time.monotonic() - started,
                    getattr(usage, "prompt_token_count", None),
                    getattr(usage, "candidate_token_count", None),
                )
                return response.text or ""
            except Exception as exc:
                if _is_transient(exc) and attempt < self.max_retries:
                    logger.warning(
                        "llm retry scheduled attempt=%d error_type=%s",
                        attempt + 1,
                        type(exc).__name__,
                    )
                    time.sleep(min(2**attempt, 4))
                    continue
                raise LlmError(
                    f"Gemini call failed after {attempt + 1} attempt(s)"
                ) from None

        raise LlmError("Gemini call failed")

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        return self._call(system_prompt, user_prompt)

    def generate_json(
        self, system_prompt: str, user_prompt: str, schema: type[BaseModel]
    ) -> BaseModel:
        text = self._call(system_prompt, user_prompt, schema)
        try:
            return schema.model_validate_json(text)
        except ValidationError:
            raise QueryParseError("LLM output failed schema validation") from None
