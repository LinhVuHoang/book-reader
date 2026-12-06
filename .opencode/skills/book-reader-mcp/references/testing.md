# Testing Requirements: MCP Server

Use pytest in `tests/mcp_server/`. Tests need no Claude Desktop, no network and no Tesseract. Keep all existing tests passing. The connection with Claude Desktop itself is tested by hand by the person (see the plan).

## Test tools

- **In-memory client**: connect a client session to the server object in the same process using the SDK's in-memory transport. Check the SDK's README for the exact helper of the installed version. In this mode `get_db_path`, `get_input_dir` and `get_ocr_engine` of `src/tools/runtime.py` can be patched, so a fake OCR engine and a temporary database and input folder are used.
- **Real stdio process**: start `python -m src.mcp_server` with the SDK's stdio client (or `subprocess.Popen` for the raw checks). The environment points to temporary files: `BOOK_READER_DB_PATH`, `TOOLS_INPUT_DIR`, `BOOK_READER_LOG_FILE`, and `PYTHONPATH` set to the project root. The process runs with its current directory set to another temporary folder. Use native-text PDFs only (no OCR is available in this mode).
- **Sample files**: a native PDF with three pages of known text, generated with PyMuPDF into the temporary input folder.
- A helper that fills the database through `repository.py` with a few books (including two books with similar titles).
- Every result is parsed as JSON in a shared helper.

## Server definition (in memory)
- The server reports the name `book-reader` and the configured version, and has instructions text.
- `tools/list` returns exactly three tools named `list_books`, `ingest_book` and `get_pages`.
- Each description equals the text of `registry.py`.
- The input schema of each tool has exactly the parameter names of `registry.TOOLS[...].params`; `file_path` is the only required parameter of `ingest_book`; `list_books` and `get_pages` have no required parameter; page and id parameters are integers, the others strings; every parameter has a description.
- The wrapper does not change the signature order of the tool functions.

## Tool calls (in memory)
- `list_books` through the client returns the same data as calling the function directly (empty library, several books, a title filter with accents and `đ`).
- `get_pages` through the client: whole book, a range, only `start_page`, truncation with a small `TOOLS_MAX_CHARS` and following `next_page`, `ambiguous_book` with candidates and then `book_id`, `book_not_found`, `book_not_ready`, `page_out_of_range`. The result equals the direct function result.
- `ingest_book` through the client: a native PDF is added with a typed title and without a title; a duplicate, a path outside the input folder (`..`), a `.txt` file, and a missing file give their error codes.
- Expected errors arrive as normal results with `status` `error`, `error_code`, `message` and `details`; they are not protocol errors.
- A scanned PDF with the fake OCR engine (score 92) is added and `get_pages` shows `ocr` pages; a score of 79 gives `low_confidence` and nothing is stored.
- Invalid arguments (`book_id` as `"abc"`, `start_page` as a list, a missing `file_path`) are rejected without crashing the server, and the next call works.
- An unknown tool name gives an error and the server stays alive.
- An unexpected exception inside a tool function (patch a repository function to raise) returns `internal_error` without a traceback, and the server stays alive.
- Worker thread: while an `ingest_book` call is held inside a fake OCR engine (waiting on an event), a `list_books` call returns without waiting, and a second `ingest_book` returns `busy`; after the event is set the first call finishes and the lock is free.
- Results contain all fields of the tool result, whichever output form the SDK uses.

## Real stdio process
- The process starts, answers `initialize`, lists the three tools, and exits cleanly when stdin is closed.
- `list_books`, `ingest_book` (native PDF) and `get_pages` work end to end and the text equals the text written in the PDF.
- **stdout purity**: with raw pipes, send `initialize`, `tools/list` and a few `tools/call` messages. Every non-empty line on stdout is a valid JSON object with `"jsonrpc"`; nothing else appears, including during `ingest_book`. Log lines may appear on stderr.
- **Current directory independence**: the process runs from another directory; no `logs/` or `data/` folder is created there; the log file exists at the configured path; the database is the configured one.
- **No Tesseract needed to start**: with `TESSERACT_CMD` pointing to a missing file, the process still starts and `list_books` works.
- **Import speed**: importing `src.mcp_server.server` in a clean process takes under a few seconds and does not create the database file (assert it does not exist before the first call).

## Logging
- `setup_logging()` called as the server entry point adds a console handler whose stream is `sys.stderr`, never `sys.stdout`.
- A relative log file path is resolved against the project root; calling `setup_logging()` twice does not duplicate handlers; an unwritable log path does not stop the server.
- After several tool calls the log file contains the tool start and finish records and no file path, title, filter, page text or result value (use distinctive strings and assert they never appear).

## Configuration example
- `docs/claude_desktop_config.example.json` is valid JSON, has `mcpServers` with a `book-reader` entry, `command`, `args` equal to `["-m", "src.mcp_server"]` and an `env` with `PYTHONPATH`.
- It contains placeholders, not a real user path, and no secret (no API key, token or password strings).

## Manual check with Claude Desktop (by the person)
The checklist in the last step of the plan. Record the result in `docs/MCP_layer-design.md`.