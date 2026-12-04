---
name: book-reader-tools
description: Builds the three agent tools of the book-reader project as plain Python functions, ready to be exposed by an MCP server later. list_books lists the books of the library, ingest_book adds a PDF from a restricted input folder (text, OCR, confidence check, optional title), and get_pages reads pages of a book found by its title (with an optional book_id to pick one of several matches) and an optional page range, with a size limit, truncated and next_page. Covers the result and error contract (status ok or error with error_code), path safety, the one-at-a-time ingestion lock, tool descriptions written as prompts, a command line to try the tools, logging that never records arguments or text, and pytest tests. Use this skill whenever the task involves list_books, ingest_book, get_pages, agent tools, preparing for MCP, tool contracts or errors, or the src/tools modules, even if the user does not say "tools skill".
---

# Book Reader — Agent Tools

Build `src/tools/`: three functions an AI agent can call to use the library.

| Tool | What it does |
|---|---|
| `list_books(title_contains?)` | List the books (id, title, pages, status) |
| `ingest_book(file_path, title?)` | Add a PDF book (text and OCR) |
| `get_pages(title, start_page?, end_page?, book_id?)` | Read pages of a book found by its title |

They are plain Python functions that return JSON-serializable dicts. The MCP server that exposes them is a later plan; do not build it here. The tools do not call an LLM: the agent writes summaries and answers from the pages it reads.

## Before writing code

- Read `AGENTS.md`, `ARCHITECTURE.md` and the active plan `docs/exec-plans/active/tools-layer.md`.
- Read `docs/database-design.md`, `docs/PDF_layer-design.md`, `docs/OCR_layer-design.md` and `docs/Demo_layer-design.md`. Read the real signatures of `ingest_pdf`, the ingestion error classes and the repository read functions. Use what exists; do not change those layers.
- Check the prerequisite in Step 1 of the plan: `ingest_pdf` must accept `title`. If it does not, stop and finish `title-input.md` first.

## Route the work

| You are about to... | Read first |
|---|---|
| Write or change code in `src/tools/`, `config/settings.py`, or dependency files | `references/coding.md` |
| Write or change tests in `tests/tools/` | `references/testing.md` |

Follow the order given by the plan.

## Rules that must hold

- **Plain functions, JSON results.** Every tool returns a dict that `json.dumps` accepts. `status` is `"ok"` or `"error"`. An error has `error_code`, `message` and, when useful, `details`.
- **Expected errors are returned, not raised.** Unexpected exceptions are logged once and returned as `internal_error` with a generic message. No traceback, absolute path or secret ever appears in a result.
- **Agent-facing parameters only.** Tool signatures contain only what the agent supplies. The database path, input folder and OCR engine come from getters in `runtime.py`, so tests can replace them.
- **Reads go through `repository.py`; the only writer is `ingest_pdf`.** No SQL in `src/tools/`. No import of generator or demo internals.
- **`ingest_book` path safety.** The path must resolve to a file inside the input folder. `..`, other drives and symlinks that leave the folder are `path_not_allowed`. Messages never repeat the path.
- **`ingest_book` is synchronous and one at a time.** A second call while one runs returns `busy` without starting work; the lock is always released.
- **`get_pages` finds the book by title** (case and accents ignored; an exact match wins, then titles that contain the text). Several matches return `ambiguous_book` with candidates, and the optional `book_id` picks one. It reads only completed books. Ranges are checked against `total_pages`, never clamped. Long results are cut with `truncated` and `next_page`, and at least one page is always returned.
- **Tool descriptions are prompts.** They live in `registry.py` and say what each parameter means, what omitted parameters mean, how long ingestion can take, and how to continue a truncated read.
- **Privacy.** Never log arguments (file paths, titles, filters), page text or the API key. Log tool name, status, error code, counts, ids and timings.
- No `print` except in the command line entry point.

## Engineering principles

- Use Python type hints; keep functions small and focused.
- Add only the dependencies named in the active plan (none are expected).
- Do not build the MCP server, an HTTP API, background jobs or semantic search.
- Do not implement unrelated modules.

## Deliverables

- `src/tools/` modules listed in `ARCHITECTURE.md`
- additions to `config/settings.py` and `.gitignore`
- tests under `tests/tools/`
- `docs/Tools_layer-design.md`

## Before finishing

1. Run `python -m pytest tests/tools -m "not ocr" -v`, the `ocr` tests if Tesseract is installed, then `python -m pytest tests/`.
2. Go through the manual checklist in the plan with `python -m src.tools ...`.
3. Fix any failures.
4. Write `docs/Tools_layer-design.md` after the code and tests are done (outline below).
5. Report design decisions and unresolved issues.

## Outline of `docs/Tools_layer-design.md`

Write it from what was actually built. Do not copy the database schema.

1. **Overview and scope**: the three tools and what is left for the MCP plan.
2. **Architecture**: modules in `src/tools/` and the flow of each tool.
3. **Configuration**: every setting and what it limits.
4. **How to run**: the command line examples, the input folder, the test commands.
5. **Tool contracts**: for each tool, its parameters, a success example and every error code with its meaning.
6. **Descriptions**: the text of each tool description and why it is written that way.
7. **Safety**: path rules, size limits, the lock, what is never logged.
8. **Decisions**: a table with the decision, the reason and the alternatives. Start from the plan's Decisions and record every change.
9. **Test summary**: what is covered and what is checked only by hand.
10. **Unresolved issues and limitations**: for example client time-outs on long ingestion, two processes writing to one SQLite file, small rules repeated from the generator, a remote server needing a different way to send files.
11. **Next steps**: the MCP server plan (stdio or HTTP, running blocking tools in a thread), background jobs, a shared module for the repeated rules.