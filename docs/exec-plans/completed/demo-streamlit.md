# Execution Plan: Streamlit Demo

Status: completed
Skill: `book-reader-demo` (`.opencode/skills/book-reader-demo/SKILL.md`)
Depends on: ingestion and generator layers (completed; see `docs/database-design.md`, `docs/PDF_layer-design.md`, `docs/OCR_layer-design.md`, `docs/Generator_layer-design.md`)

Goal: a Streamlit app (`python -m streamlit run src/demo/app.py`) with two flows: (1) ingestion of a PDF or images, with OCR for scanned pages, and (2) question answering with two tasks, get text and summarize. It validates input, handles every error with a friendly message, and logs actions.

## How to use this plan

- Work through the steps in order. Do not start a step until the previous one passes its check.
- Before each step, read the files listed under "Read first".
- After each step, run its "Check", then tick the box and write one line under "Notes".
- If a check fails, fix it before moving on. If a decision is unclear, stop and ask.
- Stay in scope: no HTTP API, MCP tools, accounts, caching or changes to `src/database/`, `src/ingestion/` or `src/generator/`. If a layer seems to need a change, stop and report it.
- Write the tests of a step in the same step, using `references/testing.md`; Step 7 only reviews coverage.

## Decisions (proposed; confirm before Step 1)

1. Streamlit, started with `python -m streamlit run src/demo/app.py` from the project root.
2. Presentation only: `app.py` calls `services.py`, which calls `ingest_pdf`, `images_to_pdf`, `answer_query` and read-only repository functions. No SQL, no business rules. See decision 15 for the one approved public-API addition in ingestion.
3. The interface is in Vietnamese; all text lives in `messages.py`.
4. Two tabs (ingestion, questions) and a sidebar with the book library and status.
5. Upload rules: one PDF, or one to `DEMO_MAX_IMAGES` images that become one PDF (pages in natural file name order, with a required book name field for both kinds). PDF and images are never mixed. Size limit `DEMO_MAX_UPLOAD_MB`.
6. The questions tab has one free-text box (Gemini parses it) with example buttons for the two tasks. It is disabled when `GEMINI_API_KEY` is missing.
7. Demo validation is a friendly early check; the layers remain the authority and their errors are all handled.
8. Uploads live in a temporary directory under a sanitized name and are deleted afterwards. One ingestion runs at a time (lock; others get "busy").
9. Unexpected errors never show a traceback: one `ERROR` log record and a generic message.
10. Logs never contain file contents, uploaded file names, question text, answers or the key.
11. Results are kept in `st.session_state` so they survive reruns; a truncated text offers a button that fills the question box to continue.
12. The database is initialized at startup (idempotent).
13. Tests run headless with Streamlit `AppTest`, `FakeLlm` and `FakeOcrEngine`; tests with the real Tesseract or Gemini are optional and marked.
14. The book name field is required for PDF and images. PDF (including scanned/OCR PDF) uploads pass it as `ingest_pdf(title=...)`; image uploads name the converted PDF from it, so the stored title comes from that safe stem. Original decision was metadata/file-name for PDFs; changed on user request after completion.
15. `ingest_pdf` gains an optional `title` override; `None` keeps the metadata/file-name fallback. This is the only ingestion-layer change, added to support the demo.

## Steps

### Step 1: Dependencies and settings
- [x] Add `streamlit` to `requirements.txt`; add `DEMO_MAX_UPLOAD_MB` and `DEMO_MAX_IMAGES` (env overrides) to `config/settings.py`; create `.streamlit/config.toml`; add `.streamlit/secrets.toml` to `.gitignore`; create `src/demo/__init__.py` and `tests/demo/`.
- Read first: `AGENTS.md`, `ARCHITECTURE.md`, `skill book-reader-demo -> references/coding.md` (Dependencies and configuration), `config/settings.py`
- Check: `python -c "import streamlit; from streamlit.testing.v1 import AppTest"` works; settings print 50 and 30; `git status` shows no secret file.
- Notes: All settings and dependency changes were already present in the working tree; created the demo and test package directories. The check command printed `50 30`; no secret file is tracked. Proposed decisions confirmed by the user before starting.

### Step 2: Validation and messages
- [x] Create `src/demo/validation.py` and `src/demo/messages.py`; write `tests/demo/test_validation.py` and `tests/demo/test_messages.py`.
- Read first: `references/coding.md` (Validation, Messages), `references/testing.md` (Validation, Messages), the exception classes of the ingestion and generator layers
- Check: `python -m pytest tests/demo/test_validation.py tests/demo/test_messages.py -v` green; every validation code and every error class or code has a message.
- Notes: 49 tests pass. Validation is pure; `messages.py` holds all Vietnamese UI text and maps every ingestion exception and generator error code.

### Step 3: Services
- [x] Create `src/demo/services.py` with the getters, `ingest_upload`, `safe_stem`, `list_library`, `ask`, `generator_available`; write `tests/demo/test_services.py`.
- Read first: the real signatures of `ingest_pdf`, `images_to_pdf`, `answer_query` and the repository read functions; `references/coding.md` (Services); `references/testing.md` (Services)
- Check: `python -m pytest tests/demo/test_services.py -v` green; after every test run no temporary directory is left; the lock is free after errors.
- Notes: 25 tests pass. Temporary directories and the non-blocking lock are released on success, domain errors and unexpected errors. Image order uses a natural sort (`img2` before `img10`).

### Step 4: Ingestion tab
- [x] Create `src/demo/app.py` with the page setup, cached startup, sidebar, and the ingestion tab; write the AppTest tests for startup and ingestion.
- Read first: `references/coding.md` (Running and startup, App structure, Tab 1), `references/testing.md` (App: startup and layout, App: ingestion tab)
- Check: `python -m pytest tests/demo -k "startup or ingestion" -v` green; `python -m streamlit run src/demo/app.py` starts and the page loads without an error box.
- Notes: 24 selected tests pass; AppTest covers startup, layout, successful ingestion, session-state reruns, all upload validation codes, image title defaulting, blank names, chunk settings and domain errors. The image title default now preserves an explicitly edited book name.

### Step 5: Generator tab
- [x] Add the questions tab to `app.py` (examples, form, rendering of text, summary and errors, download, continue button); write the AppTest tests for it.
- Read first: `references/coding.md` (Tab 2), `references/testing.md` (App: questions tab)
- Check: `python -m pytest tests/demo -k "question or answer" -v` green; the tab is disabled and warns when no key is set.
- Notes: 27 selected tests pass. The tab warns and disables submission without a key; examples and continuation buttons fill the question box; content, summary, errors, candidates, download data, warnings and rerun persistence are covered.

### Step 6: Logging and error handling
- [x] Add the log messages and the last-resort error handling in `services.py` and `app.py` as in `coding.md` (Error handling, Logging); add the logging tests and the unexpected-error tests.
- Read first: `references/coding.md` (Error handling, Logging), `references/testing.md` (Logging)
- Check: `python -m pytest tests/demo -k "logging or unexpected" -v` green; after a forced `RuntimeError` the page shows the generic message, no traceback text, and exactly one `ERROR` record exists; no file name, file text, question, answer or key appears in `caplog.text` or in `logs/book_reader.log`.
- Notes: 7 selected tests pass. The app has a last-resort handler that logs one `ERROR` with the exception type only and shows a generic message; logging assertions cover counts, codes, ids, timings and absence of private text in both `caplog` and the log file.

### Step 7: Tests review
- [x] Add the end-to-end tests (real pipelines with fakes) and any missing case; compare `tests/demo/` with every section of `references/testing.md`.
- Read first: `references/testing.md` (End to end, Optional real tests)
- Check: each listed case has a test; `python -m pytest tests/demo -m "not ocr and not llm" -v` green; `python -m pytest tests/` still green.
- Notes: 129 headless demo tests pass; the latest full suite is 348 passed. Added real-pipeline AppTest flows for native PDF, scanned PDF, images, duplicate, low confidence and row-count safety, plus optional marked OCR/LLM tests; renamed the demo logging test file to avoid a pytest basename collision with the ingestion logging test.

### Step 8: Documentation and cleanup
- [x] Create `docs/Demo_layer-design.md` following the outline in `SKILL.md` (overview, architecture, how to run, configuration, inputs and validation, errors and messages, logging, decisions kept or changed, test summary, unresolved issues, next steps); check `.gitignore`; remove unused code and imports.
- Check: the file exists and has all eleven sections; every decision in this plan appears in it; the commands in "How to run" work when copied as written; `git status` shows no database, log, key or temporary files.
- Notes: `docs/Demo_layer-design.md` has all eleven sections and all plan decisions plus the log-redaction change. `.gitignore` already covers data, databases, logs, `.env`, key files and Streamlit secrets; no such file appears in `git status`. Unused helper imports were removed and `compileall` passes. Added a logging filter so upstream `file_name=...` values are redacted in demo logs.

### Step 9: Final verification
- [x] Run `python -m pytest tests/demo -m "not ocr and not llm" -v`, the optional marked tests if Tesseract and the key are available, and `python -m pytest tests/`; fix any failure.
- [x] Manual checklist in a browser (`python -m streamlit run src/demo/app.py`):
  1. The page loads; the sidebar shows the library and the key and OCR status.
  2. Upload a text PDF: success, pages read as text, the book appears in the library.
  3. Upload a scanned PDF: OCR pages and confidence are shown.
  4. Upload two or three images with a book name: one book, pages in name order.
  5. Upload a wrong file (a `.txt`, an empty file): a friendly error, nothing stored.
  6. Upload a blurry scan: the low confidence message, nothing stored.
  7. Upload the same PDF again: the duplicate message.
  8. Ask for a summary of a whole book and of a page range; ask for the text of a page range and of a whole book (download works).
  9. Ask with an unknown title, an ambiguous title, a page beyond the end, and an unsupported question: each shows its message.
  10. Remove the key and restart: the questions tab is disabled and ingestion still works.
  11. Check `logs/book_reader.log`: events are there, no private text.
- [x] Report: architecture, how to run, design decisions, unresolved issues.
- [x] Move this plan to `docs/exec-plans/completed/` and update the exec-plan row in `AGENTS.md`.

Notes: 129 headless demo tests pass; the latest full suite is 348 passed. The optional demo `llm` and `ocr` tests pass with the locally configured key and Tesseract. A headless Streamlit startup smoke check passes. The user confirmed the in-browser checklist is complete.

## Post-completion update: explicit book title

- [x] Require the book name for PDF and image uploads in `app.py`.
- [x] Add optional `title` to `ingest_pdf()` and pass it from `services.ingest_upload()` for PDF uploads; images keep the sanitized name of the converted PDF.
- [x] Update `messages.py`, the demo skill references and the layer-design docs.
- [x] Update service, AppTest, end-to-end and pipeline tests for explicit titles, including blank-name rejection for PDFs.
- [x] Run `python -m pytest tests/demo -m "not ocr and not llm" -q` and `python -m pytest tests/ -q`.

Notes: the user requested this change after the original plan was completed. It is recorded as decisions 14 and 15 above. Verification: 129 headless demo tests passed; the full suite passed 348 tests in 225.57s with one unrelated `anyio` warning.

## Out of scope

HTTP API, MCP tools (`list_books`, `add_book`), user accounts, progress bar during OCR, editing or deleting books, caching summaries, semantic search, embeddings, RAG, handwriting, layout analysis.