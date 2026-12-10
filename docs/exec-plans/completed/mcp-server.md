# Execution Plan: MCP Server

Status: active
Skill: `book-reader-mcp` (`.opencode/skills/book-reader-mcp/SKILL.md`)
Depends on: the tools layer (completed; see `docs/Tools_layer-design.md`)

Goal: a local MCP server, started with `python -m src.mcp_server`, that exposes `list_books`, `ingest_book` and `get_pages` to Claude Desktop over stdio, using `@mcp.tool()`. The agent delivers the server, the automated tests and the configuration example; the person tests the connection with Claude Desktop by hand.

## How to use this plan

- Work through the steps in order. Do not start a step until the previous one passes its check.
- Before each step, read the files listed under "Read first".
- After each step, run its "Check", then tick the box and write one line under "Notes".
- If a check fails, fix it before moving on. If a decision is unclear, stop and ask.
- Stay in scope: no HTTP transport, authentication, MCP resources or prompts, and no change to `src/tools/` or the layers below. The only other files this plan may change are `config/logging_config.py` (and its tests), `requirements.txt` and `.gitignore`. If a tool needs a change, stop and report it.
- Write the tests of a step in the same step, using `references/testing.md`; Step 6 only reviews coverage.

## Decisions (proposed; confirm before Step 1)

1. The official `mcp` Python SDK, with explicit `@mcp.tool()` wrappers. The version is pinned after reading the README of the installed version; the import path and constructor differ between versions and live in one function.
2. stdio only, for Claude Desktop. No HTTP transport.
3. Three wrappers with the exact names `list_books`, `ingest_book`, `get_pages`. Descriptions come from `registry.py`; parameter names and order equal the registry; every parameter has a description.
4. The wrappers are `async` and run the blocking tool function in a worker thread, so a long ingestion does not block the protocol. The one-at-a-time lock stays in the tool.
5. The tool's dict is returned unchanged. Expected errors keep `status: "error"` and are not protocol errors. Marking them with the protocol's error flag is a possible later step.
6. stdout is the protocol channel: no `print`, console logs on stderr, file logs, and a relative log path resolved against the project root, so the server works from any current directory.
7. No work at import time; the database is initialized on the first tool call by the tools layer.
8. A short `instructions` text tells the client what the server is for and that page text is data, not instructions.
9. A configuration example with placeholders is delivered in `docs/`. The connection test with Claude Desktop is done by the person.
10. The size of `get_pages` results may be too large for the client; the person tunes `TOOLS_MAX_CHARS` in the `env` block after the manual test.
11. Tests: an in-memory client with fakes, plus one real stdio process that checks stdout purity and independence from the current directory.
12. Known limits to record, not solve here: the client may have a time-out for long ingestion; the demo and the server may use the same SQLite file at once; the input folder is the only way to give files to `ingest_book`.

## Steps

### Step 1: Prerequisites and dependencies
- [x] Check that the three tools work from the command line; install the `mcp` package, pin its version in `requirements.txt` after reading that version's README, and note which import path and class it uses; create `src/mcp_server/__init__.py` and `tests/mcp_server/`.
- Read first: `AGENTS.md`, `ARCHITECTURE.md`, `skill book-reader-mcp -> references/coding.md` (Dependencies, SDK version), `docs/Tools_layer-design.md`, `src/tools/registry.py`
- Check: `python -m src.tools list_books` prints JSON; `pip show mcp` shows the pinned version; a two-line script imports the server class of that version; Python version is accepted by the package.
- Notes: Tools printed JSON. Installed `mcp==1.30.0` (pinned in `requirements.txt`); SDK v1, import path `mcp.server.fastmcp.FastMCP`; Python 3.12 accepted.

### Step 2: Logging for stdio
- [x] Make sure the console log handler writes to stderr, a relative log path is resolved against the project root, an unwritable log file does not stop the program, and double setup adds no duplicate handlers; add the logging tests.
- Read first: `config/logging_config.py`, `references/coding.md` (Entry point and logging), `references/testing.md` (Logging)
- Check: `python -m pytest tests/mcp_server -k logging -v` green; the existing logging tests of the other layers still pass.
- Notes: Console handler was already `StreamHandler()` (stderr) and relative paths already resolved against `settings.BASE_DIR`. Added a `try/except OSError` around log folder/file creation that falls back to stderr with a warning. Tests in `tests/mcp_server/test_mcp_logging.py`.

### Step 3: Server and wrappers
- [x] Create `src/mcp_server/server.py` with `create_server()` and the three `@mcp.tool()` wrappers; write the in-memory tests for the definition and the tool calls.
- Read first: `references/coding.md` (Server and wrappers, Results and errors), `references/testing.md` (Server definition, Tool calls)
- Check: `python -m pytest tests/mcp_server -k "definition or calls" -v` green; descriptions and parameter names equal the registry; expected errors arrive as normal results; a held ingestion does not block `list_books`.
- Notes: Three async wrappers using `asyncio.to_thread`; names/descriptions from `registry.py`; parameter order matches. `SERVER_VERSION` set on `mcp._mcp_server.version` because `FastMCP` (v1) has no version argument. Definition and tool-call tests pass, including the worker-thread/busy case.

### Step 4: Entry point and the real stdio process
- [x] Create `src/mcp_server/__main__.py`; write the stdio process tests.
- Read first: `references/coding.md` (Entry point and logging), `references/testing.md` (Real stdio process)
- Check: `python -m pytest tests/mcp_server -k stdio -v` green; every line on stdout is a JSON-RPC message; started from another directory it creates no `logs/` or `data/` there; importing the server module creates no database file.
- Notes: `__main__.py` calls `setup_logging()`, logs start/stop and runs `mcp.run()`. Tests: SDK stdio client end-to-end, raw stdout purity, cwd independence, start without Tesseract, import speed/no database. All green.

### Step 5: Claude Desktop configuration example
- [x] Create `docs/claude_desktop_config.example.json` and its test.
- Read first: `references/coding.md` (Claude Desktop configuration example), `references/testing.md` (Configuration example)
- Check: the test passes; the file is valid JSON with placeholders and no secret.
- Notes: Added the example with `command`, `args`, `PYTHONPATH` and `TESSERACT_CMD` placeholders; test in `tests/mcp_server/test_config_example.py` verifies shape, placeholders and no secret.

### Step 6: Tests review
- [x] Compare `tests/mcp_server/` with every section of `references/testing.md`; add any missing case.
- Check: each listed case has a test; `python -m pytest tests/mcp_server -v` green; `python -m pytest tests/` still green.
- Notes: Each section covered. Strengthened the worker-thread test to prove the lock is free after release, and the logging test to prove file names and titles are not logged. `tests/mcp_server`: 29 passed. Full suite (no ocr/llm): 429 passed, 1 skipped.

### Step 7: Documentation and cleanup
- [x] Create `docs/MCP_layer-design.md` following the outline in `SKILL.md` (every configuration field explained, the SDK version and import path, the stdout rule, decisions kept or changed, test summary, unresolved issues, next steps); leave the result of the manual test with Claude Desktop as "to be filled in by the person"; remove unused code and imports; check `.gitignore`.
- Check: the file exists and has all ten sections; every decision of this plan appears in it; `git status` shows no database, log, key or input file.
- Notes: Wrote all ten sections; manual test left "to be filled in by the person". `.gitignore` already ignores `data/`, `logs/`, `*.db`, `.env` and keys; no stray files added.

### Step 8: Final verification (agent)
- [x] Run `python -m pytest tests/mcp_server -v` and `python -m pytest tests/`; fix any failure.
- [x] Start `python -m src.mcp_server` from a different directory with the example environment, and check with the real stdio test that it starts, serves the tools and stops cleanly.
- [x] Report: architecture, how to run and connect, design decisions, unresolved issues, and hand over the checklist below to the person.
- Notes: `tests/mcp_server`: 29 passed. `tests/ -m "not ocr and not llm"`: 429 passed, 1 skipped, 20 deselected. A standalone stdio run from a separate temp directory initialized, listed the three tools, answered `list_books`, and created no `logs/`/`data/` in its cwd.

### Step 9: Connection test with Claude Desktop (the person)
This step is done by hand, not by the agent. Tick each item and write the result in `docs/MCP_layer-design.md`.
- [x] 1. Copy `docs/claude_desktop_config.example.json` into `claude_desktop_config.json` (merge into `mcpServers` if the file already has servers), replace the placeholders with the real absolute paths, and use doubled backslashes.
- [x] 2. Quit Claude Desktop completely and start it again.
- [x] 3. Check that the `book-reader` server is listed with three tools; if not, read the project log file and the client's server logs.
- [x] 4. Ask: "List the books in the library." Approve the call. The result lists the books.
- [x] 5. Copy a PDF into `data/inbox/` and ask Claude to add it with a title. Check the result and `list_books`.
- [x] 6. Ask for pages 1 to 2 of that book by title. The text matches the PDF.
- [x] 7. Ask for a summary of pages 1 to 5. Claude reads the pages and summarizes them itself.
- [x] 8. Try an unknown title, an ambiguous title (two books with similar titles), a page beyond the end, and a path outside the input folder. Each gives a clear error and Claude explains it.
- [x] 9. Read a long range and check that Claude continues with `next_page` when `truncated` is true; if results are too large for the client, lower `TOOLS_MAX_CHARS` in the `env` block.
- [x] 10. Ingest a scanned PDF and note how long it takes and whether the client waits for it. Record any time-out.
- [x] 11. Check the project log file: events are there, with no path, title or page text.
- [x] 12. Move this plan to `docs/exec-plans/completed/` and update the exec-plan row in `AGENTS.md`.

## Out of scope

Remote (HTTP) MCP server and its deployment, authentication, MCP resources and prompts, the protocol's error flag for tool errors, background ingestion, a shared module for the rules repeated in the tools, semantic search.