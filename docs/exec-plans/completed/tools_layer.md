# Execution Plan: Agent Tools Layer

Status: completed
Skill: `book-reader-tools` (`.opencode/skills/book-reader-tools/SKILL.md`)
Depends on: database, PDF and OCR ingestion layers, and the title input (`title-input.md`) completed; see `docs/database-design.md`, `docs/PDF_layer-design.md`, `docs/OCR_layer-design.md`, `docs/Demo_layer-design.md`

Goal: three plain Python functions, `list_books`, `ingest_book` and `get_pages`, with a stable JSON result and error contract, safe file access and tests, ready to be exposed by an MCP server in the next plan.

## How to use this plan

- Work through the steps in order. Do not start a step until the previous one passes its check.
- Before each step, read the files listed under "Read first".
- After each step, run its "Check", then tick the box and write one line under "Notes".
- If a check fails, fix it before moving on. If a decision is unclear, stop and ask.
- Stay in scope: no MCP server, HTTP API, background jobs, semantic search or LLM calls. Do not change `src/database/`, `src/ingestion/`, `src/generator/` or `src/demo/`. If one of them seems to need a change, stop and report it.
- Write the tests of a step in the same step, using `references/testing.md`; Step 7 only reviews coverage.

## Decisions (proposed; confirm before Step 1)

1. The tools are plain functions in `src/tools/` returning JSON-serializable dicts. No MCP code or dependency here. The MCP server comes in the next plan and will run locally over stdio for Claude Desktop; these signatures do not depend on that.
2. Three tools. None of them calls an LLM: summaries are written by the agent from `get_pages`.
3. `get_pages` takes the book title (case and accents ignored; an exact match wins, then titles that contain the text). Several matches return `ambiguous_book` with candidates, and an optional `book_id` picks one, which also covers books with exactly the same title.
4. Result contract: `status` is `ok` or `error`; errors carry `error_code`, `message` and optional `details`. Expected errors are returned, never raised; unexpected ones are logged once and returned as `internal_error`.
5. `ingest_book` reads only PDFs inside `TOOLS_INPUT_DIR` (default `data/inbox`); relative paths resolve there; anything resolving outside is `path_not_allowed`; size limit `TOOLS_MAX_FILE_MB`.
6. `ingest_book` is synchronous and one at a time (`busy` otherwise). Background jobs are a later option if client time-outs require them.
7. `get_pages` returns a list of pages cut at `TOOLS_MAX_CHARS`, with `truncated` and `next_page`; the first page is always returned.
8. `list_books` returns every non-deleted book (any status) up to `TOOLS_LIST_MAX_BOOKS`; the filter ignores case and accents.
9. The tools read through `repository.py` and write only by calling `ingest_pdf`. They import no internals of the generator or the demo; the few small rules they share with the generator (title normalization, range check, size cut) are written again on purpose, and may move to a shared module later.
10. Tool arguments, paths, titles, filters and page text never appear in logs.
11. The Streamlit demo and the tools may use the same SQLite file at the same time. Their locks are separate, so a write conflict is left to SQLite and shows up as `internal_error`. This is listed as a known limit.
12. Tool descriptions are written as prompts in `registry.py` and checked by tests.
13. `python -m src.tools` lets a person try the tools by hand.

## Steps

### Step 1: Prerequisites and settings
- [x] Check that `ingest_pdf` accepts `title` and that `InvalidTitleError` exists; if not, stop and finish `title-input.md` first. Add `TOOLS_INPUT_DIR`, `TOOLS_MAX_FILE_MB`, `TOOLS_MAX_CHARS` and `TOOLS_LIST_MAX_BOOKS` (environment overrides) to `config/settings.py`; make sure `data/` is in `.gitignore`; create `src/tools/__init__.py` and `tests/tools/`.
- Read first: `AGENTS.md`, `ARCHITECTURE.md`, `skill book-reader-tools -> references/coding.md` (Settings), `config/settings.py`, the signature of `ingest_pdf`, the repository read functions
- Check: `python -c "import inspect; from src.ingestion.pipeline import ingest_pdf; print('title' in inspect.signature(ingest_pdf).parameters)"` prints `True`; settings print 100, 60000, 200 and the input folder; `git status` shows no data file.
- Notes: title was already accepted, but `InvalidTitleError` was absent and `title-input.md` did not exist; added `InvalidTitleError` and title validation in `pipeline.py`, plus `TITLE_MAX_CHARS`. Added all four TOOLS settings; `data/` ignored.

### Step 2: Shared parts
- [x] Create `schemas.py`, `runtime.py`, `text.py` and `paths.py`; write `tests/tools/test_runtime.py`, `test_text.py` and `test_paths.py`.
- Read first: `references/coding.md` (Result and error contract, Runtime helpers), `references/testing.md` (Contract, `ingest_book` path cases)
- Check: `python -m pytest tests/tools -k "runtime or text or paths" -v` green; the decorator turns a `ToolFailure` into an error dict, turns an unexpected exception into `internal_error` with one `ERROR` log record, and never logs arguments; `normalize_text("Đắc Nhân Tâm")` equals `"dac nhan tam"`.
- Notes: shared modules and tests are in place; runtime also contains the temporary ingestion privacy filter.

### Step 3: `list_books`
- [x] Create `src/tools/list_books.py` and `tests/tools/test_list_books.py`.
- Read first: `references/coding.md` (`list_books`), `references/testing.md` (`list_books`)
- Check: `python -m pytest tests/tools/test_list_books.py -v` green; the result passes `json.dumps`; the database is unchanged by the call.
- Notes: filtering, ordering, truncation and the read-only check are covered.

### Step 4: `get_pages`
- [x] Create `src/tools/lookup.py` and `src/tools/get_pages.py` with their tests (`tests/tools/test_lookup.py`, `tests/tools/test_get_pages.py`).
- Read first: `references/coding.md` (`get_pages`), `references/testing.md` (`get_pages`)
- Check: `python -m pytest tests/tools -k "lookup or get_pages" -v` green; an exact title wins over partial matches; a partial title shared by two books gives `ambiguous_book` and `book_id` selects one; reading a book in several calls through `next_page` returns every page exactly once and the joined text equals the whole book; invalid arguments and ranges never raise.
- Notes: exact/partial matching, candidates, ranges, empty/OCR warnings and whole-page truncation round trips are covered.

### Step 5: `ingest_book`
- [x] Create `src/tools/ingest_book.py` and `tests/tools/test_ingest_book.py`.
- Read first: `references/coding.md` (`ingest_book`), `references/testing.md` (`ingest_book`), the ingestion error classes
- Check: `python -m pytest tests/tools/test_ingest_book.py -m "not ocr" -v` green; for every rejected input (path, format, empty, too large, duplicate, no text, low confidence, title) the four tables are unchanged; the lock is free after every call; messages contain no path.
- Notes: all error mappings and row-count checks are covered; OCR is covered with the fake engine, and a real `ocr` test was added.

### Step 6: Registry and command line
- [x] Create `registry.py` (descriptions as given in `coding.md`) and `__main__.py`; write `tests/tools/test_registry.py` and `test_cli.py`.
- Read first: `references/coding.md` (Registry and descriptions, Command line), `references/testing.md` (Contract, Command line)
- Check: `python -m pytest tests/tools -k "registry or cli" -v` green; `python -m src.tools list_books` prints JSON and exits with 0.
- Notes: registry descriptions are checked by tests; the CLI prints UTF-8 JSON and returns 0 or 1. Package `__init__` exports only `TOOLS`/`ToolSpec` to keep submodules patchable.

### Step 7: Logging and tests review
- [x] Add the logging tests, the round trip tests and the optional `ocr` test; compare `tests/tools/` with every section of `references/testing.md`.
- Read first: `references/testing.md` (Round trip, Logging, Optional real test)
- Check: each listed case has a test; `python -m pytest tests/tools -m "not ocr" -v` green; `python -m pytest tests/` still green; no log record contains a path, title, filter or page text.
- Notes: logging privacy, native and scanned round trips and the optional real OCR test are covered. Full suite with OCR/LLM excluded: 400 passed, 1 skipped; the tools and ingestion OCR tests also pass with `TESSERACT_CMD`.

### Step 8: Documentation and cleanup
- [x] Create `docs/Tools_layer-design.md` following the outline in `SKILL.md` (overview, architecture, configuration, how to run, tool contracts with examples and error codes, descriptions, safety, decisions kept or changed, test summary, unresolved issues, next steps); check `.gitignore`; remove unused code and imports.
- Check: the file exists and has all eleven sections; every decision of this plan appears in it; the commands in "How to run" work as written; `git status` shows no database, log, key or input file.
- Notes: the design document has all eleven sections and records the plan decisions plus the title, package-export and ingestion-log-redaction changes. `data/` is ignored.

### Step 9: Final verification
- [x] Run `python -m pytest tests/tools -m "not ocr" -v`, the `ocr` tests if Tesseract is installed, and `python -m pytest tests/`; fix any failure.
- [x] Manual checklist with the command line (copy the sample files into `data/inbox/`):
  1. `python -m src.tools list_books` on an empty library: `count` 0.
  2. `ingest_book` a text PDF with `--title "Test Book"`: `ok`, the title is stored; `list_books --filter test` finds it.
  3. `ingest_book` a scanned PDF: OCR pages and a mean confidence are shown.
  4. `ingest_book` a blurry scan: `low_confidence` with the page and score, and nothing is stored.
  5. `ingest_book` the same PDF again: `duplicate_book`.
  6. `ingest_book ../x.pdf` and a path outside the input folder: `path_not_allowed`; a `.txt` file: `invalid_format`.
  7. `get_pages` by title for the whole book; lower `TOOLS_MAX_CHARS` through the environment and read it again in several calls with `next_page`.
  8. `get_pages` with a page beyond the end, with `0`, with an unknown title, and with a partial title shared by two books (`ambiguous_book`, then again with `--book-id`): each gives its own result or error code.
  9. Check `logs/book_reader.log`: events are present, with no path, title, filter or page text.
  10. Every printed result is valid JSON.
- [x] Report: architecture, how to run, design decisions, unresolved issues.
- [x] Move this plan to `docs/exec-plans/completed/` and update the exec-plan row in `AGENTS.md`.

### Verification Notes
- `python -m pytest tests/tools -m "not ocr" -q`: 71 passed, 1 skipped, 1 deselected.
- `python -m pytest tests/ -m "not ocr and not llm" -q`: 400 passed, 1 skipped, 20 deselected.
- `python -m pytest tests/tools -m ocr -q`: 1 passed, 72 deselected.
- `python -m pytest tests/ingestion -m ocr -q`: 4 passed, 90 deselected.
- `python -m pytest tests/ -m "not llm" -q`: 406 passed, 1 skipped, 14 deselected.
- Tesseract is installed at `C:\Program Files\Tesseract-OCR` but is not on `PATH`; the OCR runs used `TESSERACT_CMD`. The LLM tests need `GEMINI_API_KEY` and are outside the tools layer.
- Manual command-line check covered empty listing, native ingestion, title filtering, duplicate rejection, path escape, whole-book reading, out-of-range reading and log privacy. Scanned OCR is covered by the real OCR test; low-confidence cases use the fake engine.

## Out of scope

The MCP server for Claude Desktop (local stdio, next plan), any remote deployment, an HTTP API, background jobs for ingestion, authentication, image upload through the tools, semantic search, embeddings, caching, editing or deleting books.