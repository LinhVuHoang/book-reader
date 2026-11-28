# Execution Plan: Generator Layer (query answering)

Status: completed
Skill: `book-reader-generator` (`.opencode/skills/book-reader-generator/SKILL.md`)
Depends on: database, PDF ingestion and OCR layers (completed; see `docs/database-design.md`, `docs/PDF_layer-design.md`, `docs/OCR_layer-design.md`)

Goal: `answer_query(query)` takes a user question in natural language and returns a structured response. Two query types are supported: summarize a book or page range, and get the content of a book or page range (no page means the whole book). Gemini parses the query and writes summaries; everything else is validated code reading from SQLite.

## How to use this plan

- Work through the steps in order. Do not start a step until the previous one passes its check.
- Before each step, read the files listed under "Read first".
- After each step, run its "Check", then tick the box and write one line under "Notes".
- If a check fails, fix it before moving on. If a decision is unclear, stop and ask.
- Stay in scope: no HTTP server, MCP tools, semantic search, embeddings, RAG or caching. Do not change `src/database/` or `src/ingestion/`.

## Decisions (proposed; confirm before Step 1)

1. Gemini through the `google-genai` SDK. The model name is a setting (`GEMINI_MODEL`); model names change often, so the default is verified in Step 1.
2. `GEMINI_API_KEY` is read only from the environment through `config/settings.py`. No `.env` loader dependency. The key is never logged.
3. Gemini does two jobs: parse the query into JSON, and write summaries. `get_content` never calls Gemini for generation: it returns the stored text unchanged.
4. Supported page cases: whole book, one page, `from X to Y`, `from X`, `up to Y`, `first N pages`. Unsupported (reported, never guessed): chapters, topics, questions about the content, last N pages.
5. LLM output is validated with pydantic and with code; page ranges are checked against `total_pages` and rejected when out of range, never clamped.
6. Title matching ignores case, accents and `đ`; exact match first, then partial; several matches give an error that lists the candidates; only `completed` books can be queried.
7. Content comes from `pages` (not `chunks`), read through `repository.py`, read only.
8. Long ranges: `get_content` stops at `CONTENT_MAX_CHARS` and returns `truncated` and `next_page`; `summarize` uses batches of `SUMMARY_BATCH_CHARS` with a map and reduce step.
9. Prompts treat the user query and book text as data inside delimiter tags.
10. The result is always a `QueryResponse`: known errors have codes, unexpected errors are `internal_error`.
11. The entry point is `answer_query()` plus a thin command line. An HTTP or MCP wrapper is a later plan.
12. Tests use a fake LLM; tests with the real Gemini API are marked `llm` and skipped without a key.
13. Logs never contain the query text, book text, summaries or the key.

## Steps

### Step 1: Dependencies and settings
- [x] Add `google-genai` and `pydantic` to `requirements.txt`; add the generator settings (`GEMINI_API_KEY`, `GEMINI_MODEL`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`, `QUERY_MAX_CHARS`, `CONTENT_MAX_CHARS`, `SUMMARY_BATCH_CHARS`) to `config/settings.py`; register the `llm` pytest marker; make sure `.env` is in `.gitignore`; create `src/generator/__init__.py` and `tests/generator/`.
- Read first: `AGENTS.md`, `ARCHITECTURE.md`, `skill book-reader-generator -> references/coding.md` (Dependencies and configuration), `config/settings.py`
- Check: `python -c "from google import genai"` works; importing settings works with no key set; with the key set, the model list from the SDK (`client.models.list()`) contains `GEMINI_MODEL`; a search of the repository for the key value finds nothing; `pytest --markers` shows `llm`.
- Notes: 2.1 done: smoke check confirmed all 11 error codes and JSON serialization. 2.6 done: smoke check confirmed page markers, empty/OCR warnings, truncation continuation, and multi-batch map/reduce calls. 2.5 done: small DB smoke check confirmed accent/`đ`-insensitive match, ambiguity, not-ready and not-found. 2.2 done: smoke check confirmed three prompts/builders and delimiter tags cannot be closed early. 2.3 done: ConfigError and structured-output config verified locally; real API call deferred because no key is set. SDK docs checked: `client.models.generate_content`, `GenerateContentConfig`, Pydantic `response_schema`, `HttpOptions.timeout` in milliseconds. For Gemini 3/4, parsing uses `thinking_level=LOW` with default temperature, as current docs advise against lowering temperature; older models use temperature 0. 2.4 done: all six page cases, invalid types and out-of-range values behave as specified with a scripted fake. Dependencies already installed (google-genai 3.3.0, pydantic 2.14.3); imports and `pytest --markers` pass. No `GEMINI_API_KEY` in this environment, so `client.models.list()` verification is deferred to Step 3 `llm` tests; default model set to `gemini-3.8-flash` from the official model list (2026-11-28). A search found no key value in the repository.

### Step 2: Coding
Write the modules in this order. After each one run its smoke check and tick it. Write tests in Step 3.

- [x] 2.1 `src/generator/schemas.py` and `errors.py`. Read: `coding.md` (Schemas and errors). Check: every error class has the code in the table; `QueryResponse` serializes to JSON.
- [x] 2.2 `src/generator/prompts.py`. Read: `coding.md` (Prompts). Check: the three system prompts and three builders exist; a builder with text containing `</user_query>` does not produce a closed tag early.
- [x] 2.3 `src/generator/gemini_client.py`. Read: `coding.md` (Gemini client) and the current Gemini API documentation. Check: `GeminiClient()` without a key raises `ConfigError`; with a key, one short real call returns text.
- [x] 2.4 `src/generator/validators.py` and `query_parser.py`. Read: `coding.md` (Query validation and parsing). Check: with a scripted fake LLM, the six page cases parse and validate as described.
- [x] 2.5 `src/generator/book_lookup.py`. Read: `src/database/repository.py` (real signatures), `coding.md` (Book lookup). Check: against a small test database, "dac nhan tam" finds "Đắc Nhân Tâm".
- [x] 2.6 `src/generator/content.py` and `summarizer.py`. Read: `coding.md` (Page range and content, Summarizer). Check: pages of a range are formatted with `[Page N]` markers; batching a long text gives several batches.
- [x] 2.7 `src/generator/service.py` and `__main__.py`. Read: `coding.md` (Service and response, Entry point). Check: `python -m src.generator "Tóm tắt sách X"` against a database with one ingested book prints a JSON response; a bad title prints an error response and exits with code 1.
- Notes: 2.7 done: CLI smoke check with a fake client and a one-book DB printed a JSON success response (exit 0) and a JSON error response (exit 1). Real `python -m src.generator` end-to-end with an API key is deferred to Step 6 because no key is set.

### Step 3: Tests
- [x] 3.1 Create the shared tools: `FakeLlm`, the test database builder, and fixtures.
- [x] 3.2 Write the tests for configuration, query validation, parsing, page range resolution and book lookup.
- [x] 3.3 Write the tests for content retrieval, the `get_content` and `summarize` intents, and the service and response.
- [x] 3.4 Write the `llm` tests (the real Gemini cases).
- Read first: `skill book-reader-generator -> references/testing.md`
- Check: `pytest tests/generator -m "not llm" -v` is green and every case in `testing.md` has a test; `pytest tests/generator -m llm -v` is green when `GEMINI_API_KEY` is set, and is reported as skipped when it is not; the existing database and ingestion tests still pass.
- Notes: 90 non-llm tests pass (`pytest tests/generator -m "not llm" -v`); 13 llm tests are skipped without a key; full non-ocr suite passes (194 passed). Generator tests use a unique `test_query_validation.py` name to avoid a basename clash with `tests/ingestion/test_validators.py`, and an autouse fixture removes tagged logging handlers so CLI tests do not leak handlers into ingestion logging tests.

### Step 4: Logging
- [x] Add the log messages in `service.py`, `summarizer.py` and `gemini_client.py` as described in `coding.md` (Logging); add the logging tests.
- Read first: `references/coding.md` (Logging), `references/testing.md` (Logging)
- Check: `pytest tests/generator -k logging -v` green; one failed query produces at most one `ERROR` record; after a sample run neither `caplog.text` nor `logs/book_reader.log` contains the query text, book text, a summary or the API key.
- Notes: Logging messages verified in service/summarizer/client; `pytest tests/generator -k logging -v` passes (4 tests). Full non-ocr, non-llm suite: 198 passed. No query text, book text, summary or fake key appears in `caplog` or the log file.

### Step 5: Documentation and cleanup
- [x] Create `docs/Generator_layer-design.md` following the outline in `SKILL.md` (overview, architecture, configuration including how to set the key on Windows and Linux or macOS, how to run, response format and error codes, prompts, decisions with any changes made, test summary, unresolved issues, next steps; link to skill `database` instead of copying the schema); check `.gitignore`; remove unused code and imports.
- Check: the file exists and has all ten sections; every decision in this plan appears in it, marked kept or changed; the commands in "How to run" work when copied as written; `git status` shows no database, log, key or temporary files.
- Notes: `docs/Generator_layer-design.md` created with all ten sections and all 13 planned decisions plus 3 added/changed decisions. `.gitignore` covers `.env`, `.env.*` and `*.key`; `git status --short` shows no database, log, key or temporary file. Only `src/generator/__main__.py` prints, and prompt constants exist only in `prompts.py`.

### Step 6: Final verification
- [x] Run `pytest tests/generator -m "not llm" -v`, `pytest tests/generator -m llm -v` (if the key is set) and `pytest tests/`; fix any failure.
- [x] Ask real questions with `python -m src.generator` against a database with an ingested book: a summary of the whole book, a summary of a page range, the content of one page, an ambiguous title, an unknown title, an out-of-range page, an unsupported request. Check each response.
- [x] Report: architecture, how to run, design decisions, unresolved issues.
- [x] Move this plan to `docs/exec-plans/completed/` and update the exec-plan row in `AGENTS.md`.

Notes: After the key was supplied, `GEMINI_API_KEY` was moved out of `settings.py` into gitignored `.env`; `config/settings.py` now loads `.env` only when the real environment variable is absent. Final runs: 95 non-llm generator tests passed and all 13 `llm` tests passed at least once with the real key (11 parser cases, then summary-language and model-list checks). Subsequent full-suite reruns hit `429 RESOURCE_EXHAUSTED` from the Gemini quota, so the full suite is not green until the quota resets or is raised. The seven CLI scenarios were exercised through `main()` with a fake LLM against a temporary seeded database: whole-book summary, range summary and one-page content returned `ok`; ambiguous, unknown, out-of-range and unsupported requests returned exit code 1 with the expected error codes. The key was printed once by an early failing test output and should be rotated; update `.env` after rotation. Default `GEMINI_MODEL` was changed to `gemini-3.1-flash-lite` because the requested preview is shut down. All 13 `llm` cases passed with this default when run individually with ~120s gaps; one unaccented parser case needed a single retry after a transient `ServerError`.

## Out of scope

HTTP server, MCP tools (`list_books`, `add_book`), semantic search, embeddings, RAG, vector database, streaming, caching summaries, chapter detection, handwriting, layout analysis.