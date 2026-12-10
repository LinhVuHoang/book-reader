# Demo Layer Design (Streamlit)

## 1. Overview and scope

The demo is a local Streamlit interface for trying the pipelines by hand. It has three tabs and a sidebar:

- **Nạp sách**: upload one PDF, or several images that are converted to one PDF, with a required book name used as the stored title; see stored title, id, page counts, OCR pages, mean OCR confidence and a per-page table.
- **Đặt câu hỏi**: ask for stored text or a summary of a book or page range; see the answer, warnings and a `.txt` download for text answers.
- **3. Harness**: run the planner, generator and evaluator flows (library, ingest, read); see each stage, the status, the checks that passed or failed, the answer and any candidates.

The sidebar lists non-deleted books and shows whether Gemini and OCR are configured. All work is done by `ingest_pdf`, `images_to_pdf`, `answer_query`, the harness entry points and read-only repository functions; the demo itself is presentation only.

Out of scope: HTTP API, MCP tools, accounts, editing or deleting books, caching, semantic search, embeddings, RAG and any change to the database, ingestion, generator or harness business logic.

## 2. Architecture

Modules in `src/demo/`:

| Module | Role |
|---|---|
| `app.py` | Page setup, cached `startup()`, sidebar, ingestion and question forms, session state, rendering and the last-resort error handler. |
| `services.py` | The only bridge to the other layers: safe temporary files, one-ingestion lock, pipeline calls, repository reads, LLM/OCR getters, error mapping and logging. |
| `validation.py` | Pure validation of uploads, book names, chunk settings and questions. |
| `messages.py` | All Vietnamese UI text, validation messages, response messages and mappings from domain errors to messages. |

Flow:

```
startup(db_path, log_file, key_present) -> setup_logging + init_db
ingest tab: upload + book name -> validate -> services.ingest_upload
         -> temporary sanitized files -> ingest_pdf(title=book_name) or images_to_pdf -> BookSummary
         -> st.session_state["ingest_result"] -> render
question tab: key check -> validate -> services.ask
         -> answer_query -> QueryResponse -> st.session_state["answer"] -> render
harness tab: mode + inputs -> services.harness_library / harness_ingest / harness_read
         -> run_library / run_ingest / run_read (events shown with st.status)
         -> HarnessResult -> st.session_state["harness_result"] -> render
```

`app.py` calls only `services.py`. `services.py` never imports ingestion or generator internals beyond their public entry points and read-only repository functions. There is no SQL and no business rule in the UI.

## 3. How to run

Install dependencies and initialize the database from the project root:

```
python -m pip install -r requirements.txt
python -m src.database.init_db
python -m streamlit run src/demo/app.py
```

Streamlit uses its default port, 8501. Set the Gemini key before asking questions; ingestion works without it:

```
$env:GEMINI_API_KEY = "your-key"
```

On Linux or macOS use `export GEMINI_API_KEY="your-key"`. The key may also be placed in the gitignored `.env` file; `config/settings.py` loads it into the environment without printing it.

Test commands:

```
python -m pytest tests/demo -m "not ocr and not llm" -v
python -m pytest tests/demo -m "not ocr and not llm"
python -m pytest tests/demo -m ocr
python -m pytest tests/demo -m llm
python -m pytest tests/
python -m streamlit run src/demo/app.py
```

The `ocr` tests need Tesseract with `eng` and `vie`; the `llm` tests need a real `GEMINI_API_KEY`. Both are opt-in.

## 4. Configuration

All settings live in `config/settings.py`; the demo adds only these settings:

| Setting | Default | Purpose |
|---|---|---|
| `DEMO_MAX_UPLOAD_MB` | `50` | Maximum size of each uploaded file. |
| `DEMO_MAX_IMAGES` | `30` | Maximum number of images converted to one book. |

Existing settings used by the demo:

| Setting | Default | Purpose |
|---|---|---|
| `DATABASE_PATH` / `BOOK_READER_DB_PATH` | `data/book_reader.db` | SQLite database initialized at startup. |
| `CHUNK_SIZE`, `CHUNK_OVERLAP` | `1000`, `200` | Defaults shown in the chunk-options expander. |
| `QUERY_MAX_CHARS` | `2000` | Longest accepted question. |
| `CONTENT_MAX_CHARS` | `200000` | Answer truncation limit from the generator. |
| `GEMINI_API_KEY` | `None` | Enables parsing and summaries; never printed, logged or stored by the demo. |
| `OCR_LANGUAGES`, `OCR_MIN_CONFIDENCE` | `vie+eng`, `80` | Shown in the sidebar and enforced by ingestion. |
| `LOG_FILE`, `LOG_LEVEL` | `logs/book_reader.log`, `INFO` | Log destination and level. |

`.streamlit/config.toml` sets `maxUploadSize = 50` and `gatherUsageStats = false`. `.streamlit/secrets.toml`, `.env`, `.env.*` and `*.key` are gitignored; no secret is stored in the demo.

## 5. Inputs and validation

Validation runs before any pipeline call. The layers remain the authority for domain errors.

| Rule | Message |
|---|---|
| No file selected. | `no_file`: "Chưa chọn file nào." |
| Empty file. | `empty_file`: "Có một file trống. Hãy chọn file khác." |
| Extension is not a PDF or supported image. | `unsupported_type`: "Định dạng file không được hỗ trợ. Chọn PDF hoặc ảnh." |
| PDF and images together. | `mixed_types`: "Không trộn PDF và ảnh trong cùng một lần nạp." |
| More than one PDF. | `too_many_pdfs`: "Chỉ nạp được một file PDF mỗi lần." |
| More than `DEMO_MAX_IMAGES` images. | `too_many_images`: "Số ảnh vượt quá giới hạn cho phép." |
| A file is larger than `DEMO_MAX_UPLOAD_MB`. | `file_too_large`: "Một file vượt quá giới hạn kích thước cho phép." |
| A `.pdf` whose bytes are not a PDF. | `not_a_pdf`: "File có đuôi .pdf nhưng không phải là PDF hợp lệ." |
| Book name for a PDF or images is empty, blank or over 100 chars. | `invalid_book_name`: "Tên sách phải có từ 1 đến 100 ký tự." |
| Chunk size is not positive, overlap is negative or overlap is not smaller than chunk size. | `invalid_chunk_settings`: "Kích thước đoạn phải lớn hơn 0 và độ chồng đoạn phải không âm, nhỏ hơn kích thước đoạn." |
| Empty or blank question. | `empty_question`: "Hãy nhập một câu hỏi." |
| Question over `QUERY_MAX_CHARS`. | `question_too_long`: "Câu hỏi quá dài. Hãy rút gọn lại." |
| Another ingestion is already running. | `busy`: "Có một file đang được xử lý. Vui lòng thử lại sau ít phút." |
| Unknown failure. | `internal_error`: "Đã xảy ra lỗi. Vui lòng thử lại sau." |
| Missing result data. | `generic_error`: "Dữ liệu chưa hợp lệ. Vui lòng kiểm tra lại." |

Upper-case extensions are accepted. One PDF gives kind `pdf`; several images give kind `images`. Image pages are written in natural file name order (`img2` before `img10`). For a PDF, the entered name is sent as `ingest_pdf(title=book_name)`, so native and OCR pages share that stored title. For images, the converted PDF file name is the sanitized book name and `title=None` lets ingestion use that stem. Uploaded bytes are written only inside a `TemporaryDirectory`, under a sanitized stem, and that directory is removed on success, domain errors and unexpected errors.

## 6. Errors and messages

Every message is in `messages.py`. Known ingestion exceptions map as follows:

| Ingestion exception | Code | User message |
|---|---|---|
| `InvalidFormatError` | `invalid_format` | "File không hợp lệ. Chỉ nhận PDF hoặc ảnh được chuyển thành PDF." |
| `EmptyInputError` | `empty_input` | "File trống hoặc PDF không có trang nào." |
| `PdfReadError` | `pdf_read` | "Không đọc được file PDF; file có thể bị hỏng hoặc được bảo vệ." |
| `DuplicateBookError` | `duplicate_book` | "Sách này đã có trong thư viện." |
| `NoTextError` | `no_text` | "Không tìm thấy văn bản của sách này." |
| `LowConfidenceError` | `low_confidence` | "Trang {page} chỉ đạt {score}/100; mức tối thiểu là {threshold}/100. Không có dữ liệu nào được lưu. Hãy dùng bản scan rõ hơn." |
| `OcrEngineError` | `ocr_engine` | "OCR chưa sẵn sàng. Hãy kiểm tra Tesseract và dữ liệu ngôn ngữ vie, eng." |
| Other `IngestionError` | `ingestion_error` | "Không nạp được sách này. Vui lòng thử lại." |
| Unexpected `Exception` | `internal_error` | "Đã xảy ra lỗi. Vui lòng thử lại sau." |

Every generator error code has a message:

| Code | User message |
|---|---|
| `invalid_query` | "Câu hỏi không hợp lệ. Hãy nhập lại." |
| `parse_error` | "Không hiểu được câu hỏi. Hãy viết lại rõ hơn." |
| `unsupported_request` | Examples for supported questions. |
| `invalid_page_range` | "Phạm vi trang không hợp lệ." |
| `book_not_found` | "Không tìm thấy sách với tiêu đề này trong thư viện." |
| `ambiguous_book` | "Hãy ghi rõ tên sách hơn trong câu hỏi." plus a table of candidates. |
| `book_not_ready` | "Sách này chưa sẵn sàng để trả lời. Hãy nạp lại hoặc thử sau." |
| `page_out_of_range` | "Số trang nằm ngoài phạm vi của sách." |
| `empty_content` | "Phạm vi trang này không có nội dung để trả lời." |
| `llm_error` | "Dịch vụ tóm tắt đang gặp sự cố. Vui lòng thử lại sau." |
| `config_error` | "Chưa cấu hình GEMINI_API_KEY. Hãy đặt khóa API rồi khởi động lại." |
| `internal_error` | "Đã xảy ra lỗi. Vui lòng thử lại sau." |

A missing key shows `KEY_WARNING` and disables the question button. A failed validation logs its code and shows the mapped message. An unexpected exception anywhere in rendering is logged once, shows `internal_error`, and never displays a traceback or internal values.

## 7. Logging

`startup()` calls `setup_logging()` once per cache key, then `init_db()`. The demo logs counts, ids, page numbers, confidence scores, error codes and timings. Examples: `upload received kind=pdf files=1 total_bytes=...`, `ingestion finished status=ok book_id=... pages=... elapsed_seconds=...`, `question submitted query_chars=...`, `answer returned status=... intent=... error_code=...`.

The demo never logs the API key, uploaded file names, file text, question text, answers or generated summaries. A filter on the tagged logging handlers replaces upstream `file_name=...` values with `file_name=<redacted>` and drops the attached exception information on those records. Unexpected errors raised by the demo itself still log one `ERROR` record with the exception type only.

Logging assertions check `caplog.text` and the on-disk log file. Tests use fake keys such as `test-key-123` and assert the key and private text never appear.

## 8. Decisions

| # | Decision | Status, reason and alternatives |
|---|---|---|
| 1 | Streamlit, started with `python -m streamlit run src/demo/app.py`. | Kept. No HTTP server was needed for the MVP. |
| 2 | Presentation only: `app.py` calls `services.py`, which calls the public pipelines and read-only repository functions. | Kept. No SQL or business rules in the UI; the only cross-layer change is the optional `title` override in decision 15. |
| 3 | The interface is in Vietnamese; all text lives in `messages.py`. | Kept. Tests check that no message contains paths, traces or secrets. |
| 4 | Three tabs (ingest, questions, harness) and a sidebar with the library and status. | Changed when the harness was added. Forms and session state make all three flows usable across reruns. |
| 5 | One PDF or up to `DEMO_MAX_IMAGES` images; never mixed. | Kept. Upload validation runs before the service call. |
| 6 | The question box uses Gemini parsing with four example buttons and is disabled without a key. | Kept. Ingestion still works when the key is absent. |
| 7 | Demo validation is a friendly early check; the layers remain the authority. | Kept. Every layer exception code is mapped to a message. |
| 8 | Safe temporary files and one ingestion at a time. | Kept. `safe_stem`, `TemporaryDirectory` and a non-blocking lock satisfy this; a second request gets `busy`. |
| 9 | Unexpected errors never show a traceback: one `ERROR` log record and a generic message. | Kept. The app has a final `try/except`; services log once and return error results. |
| 10 | Logs never contain file contents, uploaded file names, question text, answers or the key. | Kept and strengthened. A handler filter redacts upstream `file_name=...` values; tests check both `caplog` and the log file. |
| 11 | Results survive reruns; a truncated answer offers a continuation button. | Kept. `ingest_result` and `answer` live in `st.session_state`. |
| 12 | The database is initialized at startup. | Kept. `init_db()` is idempotent and runs inside cached `startup()`. |
| 13 | Tests are headless with `AppTest`, `FakeLlm` and `FakeOcrEngine`; real Tesseract and Gemini tests are optional and marked. | Kept. 135 headless demo tests pass; `ocr` and `llm` remain opt-in and pass in the current environment. |
| 14 | A PDF title is its metadata title or file name; images use the book-name field. | Changed on user request. The book name is now required for both PDF and images; PDFs (including scanned/OCR PDFs) pass it as `ingest_pdf(title=...)`, while images use the sanitized name of the generated PDF. |
| 15 | Upstream ingestion log records are redacted centrally. | Added. Reason: the ingestion layer logs `file_name=...`; the demo must not expose uploaded names in its log file. The alternative, changing the ingestion layer, was out of scope. |
| 16 | `ingest_pdf()` accepts an optional `title` override. | Added with decision 14. `None` preserves the original metadata/file-name fallback; this is the only change outside `src/demo/`. |
| 17 | A third tab runs the harness flows and shows stages, statuses, checks and candidates. | Added with the harness plan. The tab calls only `services.py`; read mode is disabled without a key because the planner and evaluator need Gemini. |
| 18 | Harness uploads are staged in the input folder and removed when the run does not pass. | Added with the harness plan. `harness_ingest` validates the upload, calls `stage_pdf`, reuses the one-ingestion lock and calls `unstage` on failure so no leftover file is left behind. |

## 9. Test summary

`tests/demo/` has 137 tests: 135 run by default, 1 marked `ocr` and 1 marked `llm`. `python -m pytest tests/demo -m "not ocr and not llm" -q` is green, and the full suite passes in the current environment.

Covered: pure validation and messages; every ingestion exception and generator error code; safe stems, temporary-directory cleanup and the lock; library summaries and read-only access; startup, layout, disabled key state and both submit buttons; ingestion success, OCR metrics, all upload failures, image default naming, blank-name rejection for PDF and images, explicit PDF/OCR titles, chunk settings, domain errors and recovery after an unexpected render error; all question examples, content and summary answers, downloads, warnings, truncation, candidates and rerun persistence; logging counts, codes and absence of private text in both `caplog` and the log file.

End-to-end AppTest flows use real ingestion and generator code with fake OCR and LLM: native PDF content under a title that differs from the file name, scanned PDF summary under an explicit title, images in name order, duplicate, low confidence and unchanged row counts after a failed upload. The optional demo `ocr` and `llm` tests pass in the current environment; both remain opt-in for environments without Tesseract or a key.

A headless `python -m streamlit run src/demo/app.py` smoke check confirms that the app boots. The Step 9 browser checklist was confirmed complete by the user: page layout, spinner during a slow upload, browser download, real OCR confidence, real Gemini answers through the UI, error messages, missing-key behavior and a final read of `logs/book_reader.log`.

## 10. Unresolved issues and limitations

- Tesseract and a configured Gemini key are available in the current environment, so the optional real OCR and LLM tests pass; they remain opt-in and no key value is logged or stored by the demo.
- There is no progress bar during OCR; only a spinner is shown.
- The demo asks for the title before ingestion; it cannot rename a book after ingestion. For images, the stored title is the sanitized book name.
- The demo is single-user and local. It does not add accounts, an HTTP server or MCP tools.
- Books cannot be edited or deleted from the UI; soft-deleted books are simply hidden.
- Summaries are not cached and long books can require several Gemini batches.
- Text answers are limited by `CONTENT_MAX_CHARS`; users continue with the `next_page` button.
- The file uploader enforces extensions before Python validation; tests patch this for the unsupported-extension case.

## 11. Next steps

- Re-run the Step 9 browser title check when Tesseract with language data is available; automated tests already cover explicit titles for native and fake-OCR PDFs.
- Run `python -m pytest tests/demo -m ocr` and `python -m pytest tests/demo -m llm` in an environment with those dependencies.
- Add a progress indicator during OCR only if a later plan puts it in scope.
- Add HTTP, MCP, accounts, editing, caching or retrieval features only in a separate approved plan.
