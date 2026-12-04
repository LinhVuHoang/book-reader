from __future__ import annotations

import inspect

from src.tools.registry import TOOLS


def test_registry_contains_the_three_tools() -> None:
    assert set(TOOLS) == {"list_books", "ingest_book", "get_pages"}


def test_params_match_function_signatures() -> None:
    for spec in TOOLS.values():
        assert spec.params == tuple(inspect.signature(spec.func).parameters)


def test_descriptions_cover_agent_rules() -> None:
    assert "exact titles" in TOOLS["list_books"].description
    assert "completed" in TOOLS["list_books"].description
    ingest = TOOLS["ingest_book"].description
    assert "OCR" in ingest
    assert "several minutes" in ingest
    assert "80" in ingest
    assert "busy" in ingest
    pages = TOOLS["get_pages"].description
    assert "title" in pages
    assert "ambiguous_book" in pages
    assert "book_id" in pages
    assert "truncated" in pages
    assert "next_page" in pages
    assert "whole book" in pages
