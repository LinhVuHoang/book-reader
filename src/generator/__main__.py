from __future__ import annotations

import json
import sys
from pathlib import Path

from config.logging_config import setup_logging

from .gemini_client import LlmClient
from .schemas import QueryResponse
from .service import answer_query


def main(
    argv: list[str] | None = None,
    llm: LlmClient | None = None,
    db_path: Path | None = None,
) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    setup_logging()
    query = " ".join(args)
    response = (
        answer_query(query, db_path=db_path, llm=llm)
        if query.strip()
        else QueryResponse(
            status="error",
            error_code="invalid_query",
            error_message="Query must not be empty",
        )
    )
    print(json.dumps(response.model_dump(), ensure_ascii=False, indent=2))
    return 0 if response.status == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
