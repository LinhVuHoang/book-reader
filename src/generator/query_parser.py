from __future__ import annotations

from .errors import GeneratorError, LlmError, QueryParseError
from .gemini_client import LlmClient
from .prompts import QUERY_PARSER_SYSTEM_PROMPT, build_parser_prompt
from .schemas import ParsedQuery
from .validators import validate_parsed_query


def parse_query(query: str, llm: LlmClient) -> ParsedQuery:
    prompt = build_parser_prompt(query)
    try:
        parsed = llm.generate_json(QUERY_PARSER_SYSTEM_PROMPT, prompt, ParsedQuery)
    except GeneratorError:
        raise
    except Exception:
        raise LlmError("LLM query parsing failed") from None
    if not isinstance(parsed, ParsedQuery):
        raise QueryParseError("LLM output is not a ParsedQuery")
    return validate_parsed_query(parsed)
