---
name: book-reader-demo
description: Builds a Streamlit demo for the book-reader project that runs both pipelines for a person. Tab 1 ingests books (one PDF, or several images converted to one PDF, with OCR for scanned pages) through ingest_pdf; tab 2 answers questions (get the text of a book or page range, or summarize it with Gemini) through answer_query. Covers upload and question validation, friendly error messages, temporary files, logging, session state, and headless pytest tests with Streamlit AppTest. Use this skill whenever the task involves the book-reader demo, a Streamlit app or user interface, file upload, showing ingestion or query results, or the src/demo modules, even if the user does not say "demo skill".
---

# Book Reader — Streamlit Demo

Build `src/demo/`, a small web app to try the two finished pipelines by hand:

1. **Ingestion**: upload a PDF (or images), and see how it was stored (pages read as text, pages read by OCR, OCR confidence).
2. **Generator**: ask a question and get either the text of a book or page range, or a summary.

The demo is presentation only. All real work is done by `ingest_pdf`, `images_to_pdf` and `answer_query`.

## Before writing code

- Read `AGENTS.md`, `ARCHITECTURE.md` and the active plan `docs/exec-plans/active/demo-streamlit.md`.
- Read `docs/PDF_layer-design.md`, `docs/OCR_layer-design.md`, `docs/Generator_layer-design.md` and the real signatures of `ingest_pdf`, `images_to_pdf`, `answer_query`, the exception classes, `QueryResponse` and the repository read functions. Use what exists; do not change those layers.
- Check the current Streamlit documentation for any widget you use (`st.file_uploader`, `st.form`, `st.tabs`, `st.status`, `st.download_button`, `st.session_state`).

## Route the work

| You are about to... | Read first |
|---|---|
| Write or change code in `src/demo/`, `config/settings.py`, `.streamlit/`, or dependency files | `references/coding.md` |
| Write or change tests in `tests/demo/` | `references/testing.md` |

Follow the order given by the plan.

## Rules that must hold

- **Presentation only.** `app.py` calls only functions in `services.py`; `services.py` is the only module that calls the pipelines and the repository (read only). No SQL, no business rules, no change to other layers.
- **Validate first, then call.** Check uploads and questions before any pipeline call, with friendly messages. The layers stay the authority, so the demo must also handle every error they raise.
- **Never show a traceback.** Known errors map to messages in `messages.py`. Unexpected errors are logged once and shown as a generic message.
- **Safe uploads.** Write uploads only to a temporary directory, under a sanitized file name built by the demo (never use the raw uploaded name as a path), and delete the directory afterwards, also on error.
- **One ingestion at a time.** A second request while one is running gets a "busy" message instead of starting.
- **Generator needs a key.** Without `GEMINI_API_KEY`, show a warning and disable the question button; ingestion keeps working.
- **Survive reruns.** Streamlit reruns the script on every interaction: keep results in `st.session_state`, use forms, and run one-time setup in `st.cache_resource`.
- **Secrets and privacy.** Never show or log the API key. Never log file contents, uploaded file names, query text or answers.
- No `print`. Use `logging` and `st.*` only.
- Start the app with `python -m streamlit run src/demo/app.py` from the project root.

## Engineering principles

- Use Python type hints; keep functions small and focused.
- Pass dependencies (LLM client, OCR engine, database path) through small getters in `services.py`, so tests can replace them.
- Add only the dependencies named in the active plan.
- Do not build an HTTP API, MCP tools, user accounts, caching or anything outside the plan.

## Deliverables

- `src/demo/app.py`, `services.py`, `validation.py`, `messages.py`
- additions to `config/settings.py`, `requirements.txt`, `.gitignore`, and `.streamlit/config.toml`
- tests under `tests/demo/`
- `docs/Demo_layer-design.md`

## Before finishing

1. Run `python -m pytest tests/demo -m "not ocr and not llm" -v`, then the whole suite `python -m pytest tests/`.
2. Run the app and go through the manual checklist in the plan (Step 9).
3. Fix any failures.
4. Write `docs/Demo_layer-design.md` after the code and tests are done (outline below).
5. Report design decisions and unresolved issues.

## Outline of `docs/Demo_layer-design.md`

Write it from what was actually built. Do not copy the database schema.

1. **Overview and scope**: what the demo shows and what it does not.
2. **Architecture**: modules in `src/demo/`, the flow of each tab, and the rule that only `services.py` calls the pipelines.
3. **How to run**: installing requirements, setting the key, `python -m streamlit run src/demo/app.py`, ports, and the test commands.
4. **Configuration**: demo settings, `.streamlit/config.toml`, upload limits.
5. **Inputs and validation**: accepted files, limits, and every rule with its message.
6. **Errors and messages**: the table from exceptions and error codes to user messages.
7. **Logging**: what is logged and what never is.
8. **Decisions**: a table with the decision, the reason and the alternatives. Start from the plan's Decisions and record every change.
9. **Test summary**: what is covered and what is checked only by hand.
10. **Unresolved issues and limitations**: for example no progress bar during OCR, no title editing after ingestion, single user, long summaries.
11. **Next steps**.