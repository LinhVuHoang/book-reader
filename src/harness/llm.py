from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from config import settings
from src.generator.gemini_client import GeminiClient, LlmClient

from .errors import BudgetExceededError

logger = logging.getLogger(__name__)


class CallBudget:
    def __init__(self, limit: int) -> None:
        self.limit = max(0, int(limit))
        self.calls = 0

    def spend(self) -> None:
        if self.calls >= self.limit:
            raise BudgetExceededError("The run used its whole LLM call budget.")
        self.calls += 1


class BudgetedLlm:
    def __init__(self, inner: LlmClient, budget: CallBudget) -> None:
        self._inner = inner
        self._budget = budget

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        self._budget.spend()
        return self._inner.generate_text(system_prompt, user_prompt)

    def generate_json(
        self, system_prompt: str, user_prompt: str, schema: type[BaseModel]
    ) -> Any:
        self._budget.spend()
        return self._inner.generate_json(system_prompt, user_prompt, schema)


@dataclass
class Llms:
    planner_llm: LlmClient
    generator_llm: LlmClient
    evaluator_llm: LlmClient


def build_llms(budget: CallBudget | None = None) -> Llms:
    evaluator_model = settings.HARNESS_EVALUATOR_MODEL
    planner = GeminiClient()
    generator = GeminiClient()
    evaluator = (
        GeminiClient(model=evaluator_model)
        if evaluator_model
        else GeminiClient()
    )
    logger.debug("llm clients built evaluator_model_configured=%s", bool(evaluator_model))
    return Llms(
        planner_llm=planner,
        generator_llm=generator,
        evaluator_llm=evaluator,
    )
