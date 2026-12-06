from __future__ import annotations

import pytest
from mcp.shared.memory import create_connected_server_and_client_session as connect

from src.mcp_server.server import (
    SERVER_INSTRUCTIONS,
    SERVER_NAME,
    SERVER_VERSION,
    create_server,
)
from src.tools import registry

pytestmark = pytest.mark.anyio

EXPECTED_TYPES = {
    "list_books": {"title_contains": "string"},
    "ingest_book": {"file_path": "string", "title": "string"},
    "get_pages": {
        "title": "string",
        "start_page": "integer",
        "end_page": "integer",
        "book_id": "integer",
    },
}


def _declared_types(prop: dict) -> set[str]:
    if "anyOf" in prop:
        return {item.get("type") for item in prop["anyOf"]}
    return {prop.get("type")}


async def test_server_reports_identity_and_instructions() -> None:
    async with connect(create_server()) as session:
        init = await session.initialize()
        assert init.serverInfo.name == SERVER_NAME == "book-reader"
        assert init.serverInfo.version == SERVER_VERSION
        assert init.instructions == SERVER_INSTRUCTIONS


async def test_tools_list_has_the_three_registered_tools() -> None:
    async with connect(create_server()) as session:
        listed = await session.list_tools()
        assert [tool.name for tool in listed.tools] == list(registry.TOOLS)
        for tool in listed.tools:
            assert tool.description == registry.TOOLS[tool.name].description


async def test_tool_schemas_match_the_registry() -> None:
    async with connect(create_server()) as session:
        listed = await session.list_tools()
        for tool in listed.tools:
            spec = registry.TOOLS[tool.name]
            required = set(tool.inputSchema.get("required", []))
            properties = tool.inputSchema["properties"]
            assert list(properties) == list(spec.params)
            for name, prop in properties.items():
                expected = {EXPECTED_TYPES[tool.name][name]}
                if name not in required:
                    expected.add("null")
                assert _declared_types(prop) == expected
                assert prop.get("description")

        required = {
            tool.name: tool.inputSchema.get("required", [])
            for tool in listed.tools
        }
        assert required["ingest_book"] == ["file_path"]
        assert not required["list_books"]
        assert not required["get_pages"]
