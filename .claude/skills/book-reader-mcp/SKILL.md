---
name: book-reader-mcp
description: Builds the MCP server of the book-reader project with the official MCP Python SDK. The three tools list_books, ingest_book and get_pages from src/tools are registered with @mcp.tool() and served over stdio so Claude Desktop can use them. Covers the thin wrapper design (descriptions and parameter names from registry.py, blocking tools run in a worker thread), keeping stdout clean for the protocol (logs to stderr and file, log path independent of the current directory), SDK version differences, a Claude Desktop configuration example, and pytest tests with an in-memory client and a real stdio process. Use this skill whenever the task involves MCP, @mcp.tool, FastMCP or MCPServer, connecting to Claude Desktop, claude_desktop_config.json, stdio servers, or the src/mcp_server modules, even if the user does not say "MCP skill".
---

# Book Reader — MCP Server

Build `src/mcp_server/`: a local MCP server that exposes the three tools of `src/tools/` to Claude Desktop over stdio.

| Tool | Source |
|---|---|
| `list_books(title_contains?)` | `src/tools/list_books.py` |
| `ingest_book(file_path, title?)` | `src/tools/ingest_book.py` |
| `get_pages(title?, start_page?, end_page?, book_id?)` | `src/tools/get_pages.py` |

The server is a thin adapter. The person connects Claude Desktop and tests the connection by hand; the agent's job is to deliver a server that passes the automated tests and a ready configuration example.

## Before writing code

- Read `AGENTS.md`, `ARCHITECTURE.md` and the active plan `docs/exec-plans/active/mcp-server.md`.
- Read `docs/Tools_layer-design.md`, `src/tools/registry.py` and `config/logging_config.py`.
- Check which version of the `mcp` package is installed and read the README of that exact version. Its import path and class name differ between versions (see `references/coding.md`, "SDK version"). Never mix the examples of two versions.

## Route the work

| You are about to... | Read first |
|---|---|
| Write or change code in `src/mcp_server/`, `config/logging_config.py`, dependency files, or the configuration example | `references/coding.md` |
| Write or change tests in `tests/mcp_server/` | `references/testing.md` |

Follow the order given by the plan.

## Rules that must hold

- **Thin adapter.** `src/mcp_server/` imports only `src/tools/`. No logic, no SQL, no settings of its own. If a tool needs a change, stop and report it.
- **Explicit `@mcp.tool()` wrappers**, one per tool, with the exact names `list_books`, `ingest_book`, `get_pages`. Descriptions come from `registry.py` (pass them to the decorator), and parameter names and order equal `registry.py`. Each parameter has a short description.
- **Wrappers are `async` and call the blocking tool function with `asyncio.to_thread`**, so a long ingestion never blocks the protocol.
- **Return the tool's dict unchanged.** Expected errors keep `status: "error"` and their `error_code`; they are not turned into protocol errors.
- **stdout belongs to the protocol.** No `print`. The console log handler writes to stderr. The server must not log to stdout in any case.
- **Independent of the current directory.** Claude Desktop starts the server from a directory you do not control. Relative log, database and input paths resolve against the project root (settings already do this for the database and input folder; fix the log path).
- **No work at import time.** Importing the server module must be quick and must not need Tesseract, the database or a network. The database is initialized on the first tool call, by the tools layer.
- **No secrets.** The configuration example has placeholders only. `GEMINI_API_KEY` is not needed by this server.
- Do not build HTTP transport, authentication, MCP resources or prompts.

## Engineering principles

- Use Python type hints; keep functions small and focused.
- Pin the `mcp` version in `requirements.txt` to the one you tested.
- Add only the dependencies named in the active plan.
- Do not implement unrelated modules.

## Deliverables

- `src/mcp_server/__init__.py`, `server.py`, `__main__.py`
- a fix in `config/logging_config.py` if the console handler or the log path needs it, and `mcp` in `requirements.txt`
- `docs/claude_desktop_config.example.json`
- tests under `tests/mcp_server/`
- `docs/MCP_layer-design.md`

## Before finishing

1. Run `python -m pytest tests/mcp_server -v`, then `python -m pytest tests/`.
2. Start `python -m src.mcp_server` from a different directory with the example environment and check, with the real stdio test, that stdout carries only protocol messages.
3. Fix any failures.
4. Write `docs/MCP_layer-design.md` after the code and tests are done (outline below).
5. Give the person the checklist for testing with Claude Desktop (in the plan). The agent cannot do this test.
6. Report design decisions and unresolved issues.

## Outline of `docs/MCP_layer-design.md`

Write it from what was actually built.

1. **Overview and scope**: what the server exposes and what it does not.
2. **Architecture**: the modules, the flow of a call, the worker thread.
3. **SDK**: which package and version, which import path, and why it was pinned.
4. **How to run and connect**: running by hand, the Claude Desktop configuration (every field explained), where the configuration file is, restarting the client, where to find logs.
5. **Tools as the client sees them**: names, descriptions, parameter schemas.
6. **Logging and stdout rules**: what goes where and why.
7. **Decisions**: a table with the decision, the reason and the alternatives. Start from the plan's Decisions and record every change.
8. **Test summary**: what is covered automatically and what was checked by hand with Claude Desktop (with the result).
9. **Unresolved issues and limitations**: for example client time-out on long ingestion, result size, two processes using one SQLite file, tool errors not marked as protocol errors.
10. **Next steps**: remote HTTP server and authentication, `isError` marking, a shared module for repeated rules, background ingestion.