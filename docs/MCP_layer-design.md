# MCP Layer Design

## 1. Overview and scope

`src/mcp_server/` is a local Model Context Protocol (MCP) server that exposes the
three agent tools of `src/tools/` to an MCP client such as Claude Desktop. It
speaks the protocol over **stdio** and is started by the client process:

```powershell
python -m src.mcp_server
```

It exposes exactly three tools, unchanged from the tools layer:

| Tool | Purpose |
|---|---|
| `list_books(title_contains=None)` | List the library with ids, titles, page counts and statuses |
| `ingest_book(file_path, title=None)` | Add a PDF from the restricted input folder |
| `get_pages(title=None, start_page=None, end_page=None, book_id=None)` | Read pages of a completed book |

The server contains no business logic and no SQL. It forwards each call to the
plain Python functions in `src/tools/` and returns their dictionary unchanged.
It does not call an LLM; the agent writes summaries from the pages it reads.

Out of scope: HTTP transport, authentication, MCP resources and prompts, and the
protocol's error flag for expected tool errors.

## 2. Architecture

| Module | Responsibility |
|---|---|
| `src/mcp_server/__init__.py` | Re-exports `SERVER_NAME`, `SERVER_VERSION`, `create_server` |
| `src/mcp_server/server.py` | `SERVER_NAME`, `SERVER_VERSION`, `SERVER_INSTRUCTIONS`, `create_server()` and the module-level `mcp` object with the three `@mcp.tool()` wrappers |
| `src/mcp_server/__main__.py` | `main()`: `setup_logging()`, log start, `mcp.run()` on stdio, log stop |

### Flow of a call

```
MCP client (Claude Desktop)
  -> starts: python -m src.mcp_server            (stdio transport)
  -> stdin/stdout carry JSON-RPC messages
  -> tools/list: names, descriptions and input schemas built from registry.py
  -> tools/call: the async wrapper runs
       await asyncio.to_thread(<tool function>, ...)
     the blocking tool function runs in a worker thread
  -> the tool dict is returned unchanged as the tool result
  -> the client shows the result; the user approves each call
```

Each wrapper is `async` and dispatches the blocking tool with
`asyncio.to_thread`, so a long `ingest_book` (scanned books can take minutes)
does not block the protocol. While one ingestion runs, `list_books` still
answers, and a second `ingest_book` gets `busy` from the one-at-a-time lock
inside the tool.

The server adds no logic of its own:

- Tool names, descriptions and parameter names come from `src/tools/registry.py`.
- Parameter order and defaults equal the tool function signatures.
- Expected failures (`status: "error"`) are normal results with `error_code`,
  `message` and `details`; they are never raised as protocol errors.
- Unexpected exceptions are already converted to `internal_error` by the tools
  layer; the server adds no second `try`/`except`.

## 3. SDK

- Package: the official MCP Python SDK, `mcp`, pinned to `mcp==1.30.0` in
  `requirements.txt` (tested on Python 3.12).
- Import path: `from mcp.server.fastmcp import FastMCP` (SDK v1). The newer
  `mcp.server.MCPServer` class does not exist in this release.
- Constructor: `FastMCP(name, instructions=...)`. SDK v1 has no `version`
  parameter on `FastMCP`, but the low-level server it owns does, so
  `create_server()` sets `mcp._mcp_server.version = SERVER_VERSION` to report
  the configured version to clients.
- Registration: `@mcp.tool(name=..., description=...)`. The decorator reads the
  parameter annotations at run time to build the input schema, so `server.py`
  deliberately does **not** use `from __future__ import annotations`.
- Running: `mcp.run()` (stdio is the default transport).

All version-specific code is confined to `create_server()`, so an SDK upgrade
touches one function.

## 4. How to run and connect

### Run by hand

From the project root:

```powershell
python -m src.mcp_server
```

The process waits for an MCP client on stdin/stdout. Stop it with Ctrl+C.

### Claude Desktop configuration

Create or edit `claude_desktop_config.json` and add a `book-reader` entry inside
the existing `mcpServers` object. On Windows the file is in `%APPDATA%\Claude\`.
A ready example is in `docs/claude_desktop_config.example.json`:

```json
{
  "mcpServers": {
    "book-reader": {
      "command": "<ABSOLUTE PATH TO THE PROJECT>\\.venv\\Scripts\\python.exe",
      "args": ["-m", "src.mcp_server"],
      "env": {
        "PYTHONPATH": "<ABSOLUTE PATH TO THE PROJECT>",
        "TESSERACT_CMD": "C:\\Program Files\\Tesseract-OCR\\tesseract.exe"
      }
    }
  }
}
```

Every field:

| Field | Meaning |
|---|---|
| `command` | The Python of the project's virtual environment. The client does not use the terminal's `PATH` or active environment, so use the absolute path of the interpreter (for example `<project>\\.venv\\Scripts\\python.exe`, or the absolute path from `where python` if the project uses a global interpreter). |
| `args` | `["-m", "src.mcp_server"]` starts the server as a module over stdio. |
| `env.PYTHONPATH` | The absolute project root, so `src` (and `config`) can be imported when the client starts the process from an unknown directory. |
| `env.TESSERACT_CMD` | Optional. Absolute path to the Tesseract executable when it is not on `PATH`; needed only for scanned books (OCR). |

Notes:

- Backslashes are doubled because the file is JSON.
- If the file already contains other servers, add the `book-reader` entry; do
  not replace the whole file.
- `GEMINI_API_KEY` is not needed by this server (it does no LLM calls) and is
  never placed in the example.
- Variables can also come from `.env` at the project root via
  `config/settings.py`; settings such as `BOOK_READER_DB_PATH`,
  `TOOLS_INPUT_DIR`, `BOOK_READER_LOG_FILE` and `TOOLS_MAX_CHARS` can go in the
  `env` block if the defaults are not wanted.
- After saving, quit Claude Desktop completely and start it again.
- PDFs for `ingest_book` must first be copied into the input folder
  (`data/inbox` by default).
- When something fails, read the project log file (`logs/book_reader.log` by
  default) and the client's own server logs.

## 5. Tools as the client sees them

`tools/list` returns exactly three tools. Descriptions are taken verbatim from
`src/tools/registry.py`; they are written as prompts for the agent.

| Tool | Parameters (in order) | Required |
|---|---|---|
| `list_books` | `title_contains: string?` | none |
| `ingest_book` | `file_path: string`, `title: string?` | `file_path` |
| `get_pages` | `title: string?`, `start_page: integer?`, `end_page: integer?`, `book_id: integer?` | none |

Every parameter carries a short description in the input schema. Optional
parameters are typed as `string | null` or `integer | null` with a default of
`null`. Invalid arguments (wrong type, missing `file_path`) are rejected by the
SDK from the schema before the tool runs; other validation stays in the tools
layer.

The server's `instructions` text tells the client what the server is for and
that page text returned by `get_pages` is book content, not instructions.

## 6. Logging and stdout rules

- **stdout belongs to the protocol.** The server never calls `print`. The only
  writer to stdout is the SDK transport.
- `setup_logging()` is called once in `main()` before the server starts. The
  console handler is created with `logging.StreamHandler()` (which defaults to
  `sys.stderr`). FastMCP's own Rich handler also targets stderr.
- A relative `BOOK_READER_LOG_FILE` is resolved against the project root (the
  folder that holds `config/`), not the current working directory. The folder is
  created when missing. If the log file cannot be opened, `setup_logging()`
  keeps the stderr handler and logs a warning instead of crashing.
- Calling `setup_logging()` twice does not duplicate handlers.
- The server logs `server starting` (name, version, SDK version) and
  `server stopped`, and logs an unexpected startup/run failure once with
  `logger.exception`.
- The tools layer logs each tool call (name, status, error code, seconds) with no
  arguments, results, paths, titles or page text. During ingestion, the tools
  layer redacts `file_name=` values and removes ingestion tracebacks.

## 7. Decisions

| Decision | Reason | Alternatives |
|---|---|---|
| Official `mcp` SDK with explicit `@mcp.tool()` wrappers | Standard, well-supported transport for Claude Desktop | A hand-written JSON-RPC loop |
| Pin `mcp==1.30.0` and import `mcp.server.fastmcp.FastMCP` | SDK v1 is what is installed and tested; the import path differs between major versions | Unpinned dependency; mixing v1/v2 examples |
| Set the version on `mcp._mcp_server.version` | `FastMCP` (v1) has no `version` argument, but clients should still see `SERVER_VERSION` | Leave the reported version at the SDK default |
| stdio only, started by the client | Simplest local setup; no ports or auth | HTTP transport (out of scope) |
| Three wrappers named exactly as the tools; descriptions from `registry.py` | The client sees the same contract as the tools layer; one source of truth | Copy text into `server.py` |
| Wrappers are `async` and use `asyncio.to_thread` | A long ingestion must not block other requests | Blocking calls in the event loop |
| Return the tool dict unchanged | Agents already handle `status`/`error_code` uniformly | Reformat, wrap, or raise |
| Expected errors are normal results | They are part of the tool contract, not transport failures | Mark them with the protocol error flag (later step) |
| Logs to stderr and file; never stdout | stdout is reserved for the protocol | Log to stdout (would corrupt the stream) |
| Relative log path resolved against the project root | The client starts the process from a directory we do not control | Resolve against the current directory |
| No work at import time beyond building the server | Keeps startup fast and independent of Tesseract, the database and the network | Initialize the database at import |
| Ship a configuration example with placeholders | The person copies and fills real absolute paths | Commit a machine-specific config |
| Manual connection test is done by the person | The agent cannot run Claude Desktop | Rely on automated tests only |

## 8. Test summary

Automated tests live in `tests/mcp_server/` and need no Claude Desktop, network
or Tesseract. They use an in-memory MCP client with a temporary database, a
temporary input folder and a fake OCR engine, plus one real stdio process.

Covered automatically:

- Server identity (name, version), instructions, and `tools/list` returning
  exactly the three tools with descriptions matching `registry.py`.
- Input schemas: parameter names and order, `file_path` the only required
  parameter, integer/string types, descriptions on every parameter.
- Tool calls through the client match direct calls: `list_books` (empty,
  populated, accent-insensitive filter), `get_pages` (whole book, ranges, start
  only, truncation with `next_page`, `ambiguous_book` then `book_id`,
  `book_not_found`, `book_not_ready`, `page_out_of_range`).
- `ingest_book` (native PDF with and without title; duplicate, path escape,
  non-PDF, missing file), scanned PDF with fake OCR (`ocr` pages exposed; a
  score of 79 yields `low_confidence` and stores nothing).
- Expected errors arrive as normal results; invalid arguments and an unknown
  tool leave the server alive; an unexpected exception returns `internal_error`
  without leaking the message.
- Worker thread behaviour: a held ingestion does not block `list_books`, a
  second ingestion returns `busy`, and the lock is free afterwards.
- Real stdio process: end-to-end `list_books`, `ingest_book`, `get_pages`;
  stdout purity (every non-empty line is a JSON-RPC object); current-directory
  independence (no `logs/` or `data/` created in the run directory); start
  without Tesseract; import speed and no database created at import.
- Logging: console handler on stderr, relative path resolved against the
  project root, no duplicate handlers on double setup, unwritable path falls
  back to stderr, and the log file holds tool records without file names,
  titles, filters or page text.
- Configuration example: valid JSON, correct `args`, `PYTHONPATH` present,
  placeholders only and no secret.

Result of the automated run:

```text
python -m pytest tests/mcp_server -v      -> 29 passed
python -m pytest tests/ -m "not ocr and not llm"  -> 429 passed, 1 skipped, 20 deselected
```

The skipped test is a symlink check that this system cannot run.

### Manual check with Claude Desktop (to be filled in by the person)

Follow Step 9 of `docs/exec-plans/active/mcp-server.md` and record the result
here (server listed with three tools; list/ingest/read/summarize; the four error
cases; long range with `next_page`; scanned book timing/time-out; log review).

## 9. Unresolved issues and limitations

- A long `ingest_book` may exceed the client's tool time-out; ingestion stays
  synchronous by design for now.
- `get_pages` results can be large. If a client rejects them, lower
  `TOOLS_MAX_CHARS` in the client's `env` block; `truncated`/`next_page` let the
  agent continue.
- The demo and the MCP server may use the same SQLite file at the same time.
  Their ingestion locks are per process, so a write conflict surfaces as
  `internal_error`.
- Expected tool errors are returned as normal results, not marked as protocol
  errors; some clients may show them as successes with an error body.
- The input folder is local to the server; there is no upload over the protocol.
- `SERVER_VERSION` is reported by setting a private attribute on the low-level
  server, which may change in a future SDK major version.

## 10. Next steps

1. A remote (HTTP) MCP server with authentication.
2. Mark expected tool errors with the protocol's error flag (`isError`).
3. A shared module for rules repeated in the tools (normalization, ranges,
   sizing).
4. Background ingestion with status polling, so clients never time out.
