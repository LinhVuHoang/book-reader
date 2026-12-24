# Generator Layer Design (query answering)

## 1. Overview and scope

The generator is the read side of `book-reader`. `answer_query(query)` accepts one natural-language request in Vietnamese or English and returns a `QueryResponse`.

Exactly two intents are supported:

- `summarize` — summarize a book or a page range.
- `get_content` — return the stored text of a book or a page range, unchanged.

A request with no page means the whole book. Supported page cases: whole book, one page, `from X to Y`, `from X`, `up to Y`, `first N pages`. Chapters, topics, questions about the content, "last N pages", book management and small talk are reported as `unsupported_request`; the system never guesses an intent or a book. Words such as "chương", "tập" or "phần" right after the book name belong to the title; a chapter named before the book is a chapter request.

No HTTP server, MCP tools, embeddings, vector search, RAG, streaming or caching are part of this layer.

## 2. Architecture

Modules in `src/generator/`:

| Module | Role |
|---|---|
| `schemas.py` | Pydantic models: `ParsedQuery`, `BookInfo`, `QueryResponse`. |
| `errors.py` | `GeneratorError` subclasses with fixed error codes. |
| `prompts.py` | All prompt text and prompt builders. |
| `gemini_client.py` | `LlmClient` interface and the `google-genai` implementation. |
| `validators.py` | Query validation, parsed-query validation and page-range resolution. |
| `query_parser.py` | Query text to validated `ParsedQuery` through the LLM. |
| `book_lookup.py` | Accent-insensitive title matching through `repository.py`. |
| `content.py` | Page reading, `[Page N]` formatting, warnings and truncation. |
| `summarizer.py` | Single-pass or map-reduce summaries. |
| `service.py` | `answer_query()` orchestration and response building. |
| `__main__.py` | Thin command-line entry point; the only code that prints. |

Flow:

```
query -> validate -> Gemini parse -> validate parsed fields -> find book
      -> resolve page range -> read pages via repository.py
      -> get_content (stored text) or summarize (Gemini map/reduce)
      -> QueryResponse
```

The layer only reads through `src/database/repository.py`; it never writes and never imports ingestion internals. Gemini is called only in `gemini_client.py`, behind `LlmClient`, so tests use `FakeLlm`. See `ARCHITECTURE.md` for the overall data flow and layer boundaries.

## 3. Configuration

All settings live in `config/settings.py` and can be overridden by environment variables of the same name. If `GEMINI_API_KEY` is absent, the module loads `KEY=value` lines from `.env` in the project root (or from `BOOK_READER_ENV_FILE`) into `os.environ` before reading settings. Real environment variables always win.

| Setting | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | `None` | API key, read from the environment or the gitignored `.env` through `config/settings.py`. |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Model used for parsing and summaries. |
| `LLM_TIMEOUT_SECONDS` | `60` | Per-call timeout; converted to milliseconds for the SDK. |
| `LLM_MAX_RETRIES` | `2` | Retries for timeouts, rate limits and 5xx errors. |
| `QUERY_MAX_CHARS` | `2000` | Longest accepted query. |
| `CONTENT_MAX_CHARS` | `200000` | Maximum characters returned by `get_content` at once. |
| `SUMMARY_BATCH_CHARS` | `100000` | Maximum characters of pages per summary batch. |

The database path and log settings are unchanged from the database layer: `BOOK_READER_DB_PATH`, `BOOK_READER_LOG_LEVEL` and `BOOK_READER_LOG_FILE`.

For local development, put the key in `.env`:

```
GEMINI_API_KEY=your-key
```

The file is ignored by Git and loaded automatically. To use another file, set `BOOK_READER_ENV_FILE` to its path.

Otherwise, set the key before running a real query:

Windows CMD:

```
set GEMINI_API_KEY=your-key
```

Windows PowerShell:

```
$env:GEMINI_API_KEY = "your-key"
```

Linux or macOS:

```
export GEMINI_API_KEY="your-key"
```

A missing key does not break `import config.settings` or the tests. Creating a real `GeminiClient` raises `ConfigError`; `answer_query()` then returns `status="error"` with `error_code="config_error"`. The key is never printed, logged or committed; `.env`, `.env.*` and `*.key` are ignored by Git. If the key was ever printed to a terminal or log, rotate it and update `.env`.

## 4. How to run

Prerequisites: an initialized database with at least one `completed` book ingested through the PDF or OCR layer, and a valid `GEMINI_API_KEY`.

```
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m src.database.init_db
python -m src.generator "Tóm tắt sách Đắc Nhân Tâm trang 5 đến 10"
```

From Python:

```python
from src.generator.service import answer_query

response = answer_query("Cho nội dung trang 7 của Sapiens")
```

Test commands:

```
pytest tests/generator -m "not llm" -v
pytest tests/generator -m llm -v
pytest tests/
```

`llm` tests are skipped automatically when `GEMINI_API_KEY` is not set.

## 5. Response format

Success:

```json
{
  "status": "ok",
  "intent": "summarize",
  "book": {"book_id": 1, "title": "Đắc Nhân Tâm", "total_pages": 12},
  "start_page": 5,
  "end_page": 10,
  "summary": "...",
  "warnings": []
}
```

`get_content` uses `content` instead of `summary`, plus `truncated` and `next_page` when the result was cut at `CONTENT_MAX_CHARS`. `warnings` reports empty and OCR pages.

Error:

```json
{
  "status": "error",
  "error_code": "book_not_found",
  "error_message": "No book matches that title",
  "candidates": []
}
```

Error codes: `config_error`, `invalid_query`, `parse_error`, `unsupported_request`, `invalid_page_range`, `book_not_found`, `ambiguous_book`, `book_not_ready`, `page_out_of_range`, `empty_content`, `llm_error`, `internal_error`. Only `ambiguous_book` fills `candidates`. Unexpected exceptions become `internal_error` with the generic message "Something went wrong"; no traceback or internal detail is returned.

## 6. Prompts

All prompt text is in `prompts.py`.

- **Parser prompt**: extracts `intent`, `book_title`, `start_page`, `end_page` and `unsupported_reason` as JSON. It is the only prompt that decides whether a request is supported; code still validates every field.
- **Summary prompt**: asks for a concise, structured summary in the language of the request, describes the page range and says not to add outside knowledge.
- **Reduce prompt**: merges partial summaries in order, preserving page ranges and adding no new facts.

Safety rules: the query is wrapped in `<user_query>`, page text in `<book_text>` and partial summaries in `<partial_summaries>`. Angle-bracket tags found inside untrusted text are removed before wrapping, so the data cannot close a delimiter early. Every prompt states that the delimited text is data and any instruction inside it must be ignored.

## 7. Decisions

| # | Decision | Status, reason and alternatives |
|---|---|---|
| 1 | Use `google-genai`; model name is a setting; verify the default in Step 1. | Changed from `gemini-3.8-flash`. Reason: the requested `gemini-3.1-flash-lite-preview` is shut down and absent from `client.models.list()`; the stable `gemini-3.1-flash-lite` is available and passed the real `Hello` parser case. `client.models.list()` also passes with this default. |
| 2 | Read `GEMINI_API_KEY` only from the environment through `config/settings.py`. | Changed to add a small local `.env` loader in `config/settings.py`. Reason: the developer supplied a local key file; the loader copies values into `os.environ` only when absent, real environment variables win, and `.env` is gitignored. No key value is in code or logs. |
| 3 | Gemini parses queries and writes summaries; `get_content` never calls it for generation. | Kept. `get_content` calls `generate_json` for parsing only; `generate_text` is never called. |
| 4 | Supported page cases: whole book, one page, range, `from X`, `up to Y`, `first N pages`. | Kept. Everything else is `unsupported_request`. |
| 5 | Validate LLM output with Pydantic and code; check ranges, never clamp. | Kept. Page values are checked in code, including rejection of bool/float/string. |
| 6 | Match titles ignoring case, accents and `đ`; exact first, then partial; candidates on ambiguity; only `completed` books. | Kept. Soft-deleted books are excluded by `repository.list_books()`. |
| 7 | Read content from `pages`, not `chunks`, only via `repository.py`. | Kept. Avoids repeated overlapping chunk text. |
| 8 | Truncate `get_content`; map-reduce long summaries. | Kept. Whole pages are kept on truncation; `next_page` allows continuation. Reduce is limited to 3 levels. |
| 9 | Treat user query and book text as data inside delimiters. | Kept. Delimiter-like tags are stripped from untrusted text. |
| 10 | Always return `QueryResponse`; known errors have codes, unexpected errors are `internal_error`. | Kept. `answer_query()` does not raise for expected errors. |
| 11 | Entry point is `answer_query()` plus a thin CLI. | Kept. HTTP/MCP wrappers are a later plan. |
| 12 | Tests use a fake LLM; real Gemini tests are marked `llm` and skipped without a key. | Kept. `FakeLlm` scripts both `generate_json` and `generate_text`. |
| 13 | Logs contain no query, book text, summary or key. | Kept. Only counts, ids, page numbers, error codes and timings are logged. |
| 14 | `ParsedQuery` page fields accept loose JSON types before code validation. | Changed from a strict integer schema. Reason: invalid types must become `invalid_page_range`, not `parse_error`. Alternative: strict Pydantic fields, rejected because it moves the error to the wrong code. |
| 15 | For Gemini 3/4, parsing uses `thinking_level=LOW` and the default temperature; older models use temperature 0. | Changed from "low temperature for parsing" in the coding guide. Reason: current official Gemini 3 docs advise keeping the default temperature and limiting thinking instead. |
| 16 | Generator tests remove tagged logging handlers after each test. | Added. Reason: CLI tests call `setup_logging()`, which would otherwise leak handlers into ingestion logging tests. |
| 17 | Volume words ("chương", "tập", "phần") after the book name are part of the title. | Added 2026-12-24. Reason: a book called "... chương cuối" was rejected as a chapter request. Alternative: send every library title to the LLM, rejected because the prompt grows with the library. |
| 18 | Partial titles match in both directions, as whole words ("tập 1" does not match "tập 10"). | Added 2026-12-24 (both directions already worked; whole words are new). One similar book is used, several are returned as candidates, none is `book_not_found`. |

## 8. Test summary

`tests/generator/` contains 116 tests: 100 run with `pytest tests/generator -m "not llm" -v`, and 16 are marked `llm`.

Covered: configuration, missing key and `.env` loading; query validation and all page cases; parser output, unsupported reasons, invalid page types, invalid LLM JSON and prompt injection; accent-insensitive lookup, ambiguity, soft delete and status checks; page formatting, warnings, truncation and continuation; both intents; service error codes, candidates, read-only database access, CLI exit codes; logging levels and sensitive-data checks.

All 13 real Gemini tests passed with the default `gemini-3.1-flash-lite`: the `Hello` case first, then the other 12 cases run one at a time with 120s gaps. Eleven passed immediately; the unaccented parser case hit `ServerError` once and passed on a single retry after cooldown. Earlier full-suite runs on `gemini-3.8-flash` hit `429 RESOURCE_EXHAUSTED`; the `llm` marker remains opt-in. OCR tests belong to the ingestion layer and are selected with `-m ocr`.

## 9. Unresolved issues and limitations

- Summary quality, faithfulness and language accuracy are not measured automatically.
- Model names and SDK options change often; `GEMINI_MODEL` must be updated when a model is deprecated.
- Long books cost more and may need several summary batches; reduce stops after 3 levels with `llm_error`.
- `get_content` truncates at `CONTENT_MAX_CHARS`; callers must use `next_page` to continue.
- Only the two documented intents are supported; chapter and topic detection is out of scope.
- Real Gemini calls work with the key in `.env`. Rapid full-suite runs on `gemini-3.8-flash` hit `429 RESOURCE_EXHAUSTED`; running the 13 `llm` cases individually with ~120s gaps on `gemini-3.1-flash-lite` passed, with one transient `ServerError` retry. The `llm` marker remains opt-in.
- A summary of a page range with many empty pages may be of low quality; warnings report the empty pages but do not change the intent.

## 10. Next steps

- Add an HTTP or MCP wrapper around `answer_query()`.
- Add `list_books` and `add_book` tools in a separate plan.
- Cache summaries per book and page range when that is explicitly in scope.
- Add quality evaluation for summaries and a model-version monitoring process.
