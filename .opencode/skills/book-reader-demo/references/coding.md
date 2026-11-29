# Coding Guide: Streamlit Demo

## Contents
- Dependencies and configuration
- Modules
- Running and startup
- Validation (`validation.py`)
- Messages (`messages.py`)
- Services (`services.py`)
- App structure (`app.py`)
- Tab 1: ingestion
- Tab 2: questions
- Error handling
- Logging

## Dependencies and configuration

Add `streamlit` to `requirements.txt`. Nothing else is needed: headless tests use Streamlit's own `AppTest`.

Add to `config/settings.py` (each overridable by an environment variable of the same name):

| Setting | Default | Meaning |
|---|---|---|
| `DEMO_MAX_UPLOAD_MB` | `50` | Largest accepted upload (per file) |
| `DEMO_MAX_IMAGES` | `30` | Most images accepted in one upload |

Create `.streamlit/config.toml` with `[server] maxUploadSize = 50` (same value as the default above) and `[browser] gatherUsageStats = false`. Add `.streamlit/secrets.toml` to `.gitignore`. The demo reads the API key from the environment through `config/settings.py`, as everywhere else.

## Modules

```
src/demo/
    app.py          page layout; calls only services.py, validation.py, messages.py
    services.py     the only module that calls the pipelines and the repository
    validation.py   pure checks, no Streamlit imports
    messages.py     all user-facing text (Vietnamese) and the error to message map
```

The interface language is Vietnamese. Every visible string lives in `messages.py`, not in `app.py`.

## Running and startup

- Start with `python -m streamlit run src/demo/app.py` from the project root. Running through `python -m` puts the project root on the import path and avoids the `PATH` problem seen with other commands on Windows.
- At the top of `app.py`, before other project imports, make sure the project root is on `sys.path` (insert it if missing), so `import config...` and `import src...` work however the app is started.
- `st.set_page_config(...)` must be the first Streamlit call.
- One-time setup runs in a function decorated with `@st.cache_resource`: call `setup_logging()` and `init_db(...)` (idempotent). Warn once in the log if the API key is missing.

## Validation (`validation.py`)

Pure functions; raise `DemoValidationError(code)` (the message is looked up in `messages.py`). These are quick pre-checks for friendly messages, not a copy of the layers' rules.

`validate_uploads(files, max_mb, max_images)` where each file is `(name, data: bytes)`:
1. No file: `no_file`.
2. A file with 0 bytes: `empty_file`.
3. Extension (case-insensitive) must be `.pdf` or an image extension (`.png .jpg .jpeg .tif .tiff .bmp .webp`); else `unsupported_type`.
4. Mixing a PDF with images: `mixed_types`. More than one PDF: `too_many_pdfs`. More than `max_images` images: `too_many_images`.
5. A file above `max_mb`: `file_too_large`.
6. A `.pdf` whose data does not start with `%PDF-`: `not_a_pdf`.
Return the kind: `"pdf"` or `"images"`.

`validate_book_name(name)`: required for every upload (PDF and images); strip; 1 to 100 characters; else `invalid_book_name`.

`validate_chunk_settings(chunk_size, overlap_size)`: integers; `chunk_size > 0`, `overlap_size >= 0`, `overlap_size < chunk_size`; else `invalid_chunk_settings`.

`validate_question(text, max_chars)`: strip; not empty (`empty_question`); at most `max_chars` (`question_too_long`), where `max_chars` is `QUERY_MAX_CHARS`.

## Messages (`messages.py`)

- UI labels, headings, help texts, examples and every message.
- `VALIDATION_MESSAGES`: code to text for the validation codes above.
- `message_for_exception(exc) -> (code, text)` for ingestion errors, matched by class:

| Exception | Message idea (Vietnamese) |
|---|---|
| `InvalidFormatError` | The file is not valid; only PDF, or images that are converted to PDF |
| `EmptyInputError` | The file is empty or the PDF has no pages |
| `PdfReadError` | The PDF cannot be read (damaged or password protected) |
| `DuplicateBookError` | This book is already in the library |
| `NoTextError` | No text found, even after OCR |
| `LowConfidenceError` | Page N scored X of 100, the minimum is Y; nothing was saved; use a clearer scan (use the values carried by the exception) |
| `OcrEngineError` | OCR is not ready; check that Tesseract and the `vie` and `eng` language data are installed |
| other `IngestionError` | A general ingestion failure message |
| busy (from `services.py`) | Another file is being processed; try again soon |
| anything else | A generic message that something went wrong |

- `message_for_response(response) -> str` for `QueryResponse` errors, by `error_code`: `invalid_query`, `parse_error`, `unsupported_request` (add short examples of supported questions), `invalid_page_range`, `book_not_found`, `ambiguous_book`, `book_not_ready`, `page_out_of_range`, `empty_content`, `llm_error`, `config_error` (say the API key is missing), `internal_error`. Unknown codes use a generic message. Messages never contain tracebacks, file paths or secrets.

## Services (`services.py`)

The only module that imports `ingest_pdf`, `images_to_pdf`, `answer_query` and the repository. Define small getters that tests can replace:

```python
def get_db_path() -> Path: ...        # settings database path
def get_llm() -> LlmClient | None: ...# None means the generator builds its default client
def get_ocr_engine() -> OcrEngine | None: ...  # None means the default Tesseract engine
```

Data types (dataclasses):
- `UploadedItem(name: str, data: bytes)`
- `BookSummary(book_id, title, total_pages, status, text_pages, ocr_pages, empty_pages, mean_ocr_confidence: float | None, pages: list[PageInfo])`, with `PageInfo(page_number, method, confidence)`. Add a chunk count only if an existing repository function gives it; do not add SQL or change the database layer.
- `IngestResult(status: "ok" | "error", book: BookSummary | None, error_code: str | None, message: str | None)`

Functions:
- `ingest_upload(items, kind, book_name, chunk_size, overlap_size) -> IngestResult`
  1. Try to take the module-level `threading.Lock` without waiting; if it is taken, return an error result with code `busy`.
  2. Create a `tempfile.TemporaryDirectory()` (always removed, also on error).
  3. PDF: write the data to `<tmp>/<safe_stem>.pdf`. Images: write each to `<tmp>/img_<NNN><ext>` in natural order of the original names, then call `images_to_pdf` to create `<tmp>/<safe book name>.pdf`.
   4. Call `ingest_pdf(path, db_path=get_db_path(), chunk_size=..., overlap_size=..., ocr_engine=get_ocr_engine(), title=book_name)`. For images, pass `title=None`: the converted PDF file name supplies the title. Check the real signature first.

  5. Build the `BookSummary` through read-only repository calls and return `ok`.
  6. Catch `IngestionError` subclasses and map them with `message_for_exception`; catch any other `Exception`, log it once with `logger.exception`, and return `internal_error` with the generic message.
  7. Release the lock in `finally`.
- `safe_stem(name) -> str`: take only the base name (drop any directory part, including `..` and drive letters), remove the extension, replace characters other than letters, digits, space, `-`, `_`, `.`, `(`, `)` with `_`, strip dots and spaces from the ends, cap at 100 characters, fall back to `"book"`.
- `list_library() -> list[BookSummary-lite]`: id, title, total pages, status from the repository (soft-deleted books excluded, as the repository already does).
- `ask(query) -> QueryResponse`: call `answer_query(query, db_path=get_db_path(), llm=get_llm())`. `answer_query` already returns structured errors; if anything unexpected escapes, log once and return a `QueryResponse(status="error", error_code="internal_error", ...)`.
- `generator_available() -> bool`: true when the API key setting is set.

## App structure (`app.py`)

```
set_page_config(title, layout="wide")
startup()                      # cached: logging, init_db
sidebar: library table, refresh button, status of API key and OCR settings
tab_ingest, tab_ask = st.tabs([...])
```

Streamlit rules to respect:
- Use `st.form` for the ingestion form and the question form, so widgets do not trigger a rerun on each change.
- Keep the last result in `st.session_state["ingest_result"]` and `["answer"]`, and render from state, so results survive other reruns (a download click, the sidebar refresh).
- A widget's value cannot be set by code after the widget was created in the same run. Buttons that fill the question box (examples, "continue") must use an `on_click` callback that sets `st.session_state["question"]`.
- Show long work inside `st.spinner` or `st.status` with a note that OCR can take minutes. Disable nothing by hand; rely on the service lock for double submits.
- Call `main()` at the bottom of the script so `AppTest.from_file` can run it.

## Tab 1: ingestion

- Form fields: `st.file_uploader` (types: pdf and the image extensions, `accept_multiple_files=True`), a required book name text input (used for both PDF and images; default from the first image name), an expander with `chunk_size` and `overlap_size` number inputs (defaults from settings), and a submit button.
- On submit: `validate_uploads`, `validate_book_name`, `validate_chunk_settings`; on a `DemoValidationError` show `st.error` with the mapped text and stop. Otherwise call `services.ingest_upload` and store the result.
- Success: `st.success`, then metrics (total pages, pages read as text, pages read by OCR, empty pages, mean OCR confidence shown as a percentage), and an expander with a table `page, method, confidence`. Show the stored title and the book id, and a hint that questions refer to this title.
- Error: `st.error` with the mapped message. For `LowConfidenceError` show the page, score and minimum.
- Note under the uploader: images become pages in file name order; the entered book name is stored as the title for PDFs and images.

## Tab 2: questions

- If `generator_available()` is false: `st.warning` explaining that `GEMINI_API_KEY` is missing and how to set it, and disable the submit button.
- Four example buttons (callbacks that fill the question box): summarize a whole book, summarize a page range, get the text of a page range, get the text of a whole book. Examples use a title from the library when one exists.
- Form: `st.text_area` (key `question`) and a submit button. On submit: `validate_question`, then `services.ask` in a spinner, then store the response.
- Render from the stored response:
  - `ok`, intent `get_content`: header with book title and resolved pages; the text in a read-only `st.text_area` (height about 400); `st.download_button` (UTF-8 `.txt`); warnings. If `truncated`, an info box with `next_page` and a callback button that fills the question box with a request starting at that page.
  - `ok`, intent `summarize`: the summary with `st.markdown`; header with book and pages; warnings.
  - `error`: `st.error(message_for_response(...))`. For `ambiguous_book` also show the candidates in a table (id, title, pages). For `unsupported_request` show the supported examples.

## Error handling

- Validation errors: friendly message, no pipeline call.
- Domain errors from the layers: friendly message from `messages.py`.
- Unexpected errors: caught in `services.py` and, as a last resort, around the rendering code in `app.py`; logged once with `logger.exception`; shown as a generic message. The user never sees a traceback or a file path, and the app keeps working afterwards.
- Never leave temporary files behind and never leave the lock held.

## Logging

Use `logging.getLogger(__name__)`; `setup_logging()` is called once in the cached startup. Log actions, not reruns.
- `INFO`: upload received (`kind`, `files`, `total_bytes`); ingestion started and finished (`status`, `book_id`, `seconds`); question submitted (`chars` only); answer returned (`status`, `intent`, `error_code`, `seconds`).
- `WARNING`: validation failure (`code`), busy rejection, missing API key at startup.
- `ERROR`: `logger.exception` once per unexpected exception.
- Never log file contents, uploaded file names, the question text, answers, book text or the API key.