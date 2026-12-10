from __future__ import annotations

import logging
from typing import Any, Protocol

from src.tools.registry import TOOLS

logger = logging.getLogger(__name__)


class ToolClient(Protocol):
    calls: int

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...


class DirectToolClient:
    def __init__(self) -> None:
        self.calls = 0

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        spec = TOOLS.get(name)
        if spec is None:
            raise ValueError(f"unknown tool: {name}")

        result = spec.func(**arguments)
        self.calls += 1
        if not isinstance(result, dict) or "status" not in result:
            raise ValueError(f"tool {name} returned an invalid result")

        logger.debug("tool call finished name=%s", name)
        return result
