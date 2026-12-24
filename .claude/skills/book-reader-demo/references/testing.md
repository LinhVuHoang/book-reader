# Testing Requirements: Demo

Use pytest in `tests/demo/`. All tests except those marked `ocr` or `llm` run headless, without network access, without Tesseract and without an API key. Keep all existing database, ingestion and generator tests passing.

## Test tools

- **Headless app**: `streamlit.testing.v1.AppTest.from_file("src/demo/app.py")`. It runs the script in the same process, so `monkeypatch` on `src.demo.services` works as long as `app.py` calls `services.<function>` at call time. AppTest supports `file_uploader` (use `upload(name, content, mime)` or `set_value`), forms, tabs, buttons, `text_area`, `download_button` and `status`.
- **Fakes**: `FakeLlm` and `FakeOcrEngine` from the generator and ingestion tests, injected by patching `services.get_llm` and `services.get_ocr_engine`. Patch `services.get_db_path` to a temporary database initialized with `init_db`.
- **Sample files** generated at test time with PyMuPDF and Pillow into `tmp_path`: a native PDF with known text, an image-only (scanned) PDF, a PNG image with some text, a 0-byte file, a PNG renamed to `.pdf`, and bytes larger than a patched size limit.
- Use `caplog` for logging checks. Patch settings values (limits, key) with `monkeypatch`.

## Validation (pure)
- No file, an empty file, an unsupported extension, a PDF mixed with images, two PDFs, too many images, a file over the limit, and a PNG renamed to `.pdf` each give the right code.
- Upper-case extensions are accepted; one PDF gives kind `pdf`; several images give kind `images`.
- Book name: empty, spaces only, and over 100 characters are rejected; a normal name passes.
- Chunk settings: zero or negative size, negative overlap, overlap equal to or above size, and non-integers are rejected; defaults pass.
- Question: empty, spaces only and over the limit are rejected; a question exactly at the limit passes.
- Every validation code and every error code has a non-empty message in `messages.py`.

## Messages
- `message_for_exception` handles every ingestion exception class and gives a generic text for unknown ones.
- A `LowConfidenceError` message contains the page, the score and the minimum.
- `message_for_response` handles every generator `error_code`, and unknown codes fall back to a generic text.
- No message contains a traceback marker, a file path or a secret.

## Services
- `safe_stem`: path parts (`../../evil.pdf`, `C:\x\y.pdf`), odd characters, very long names, empty and dots-only names all give a safe non-empty stem.
- Uploaded names never become part of a path outside the temporary directory.
- The temporary directory no longer exists after a successful run, after a domain error and after an unexpected error.
- A PDF is passed to `ingest_pdf` with the chosen chunk settings, the OCR engine from `get_ocr_engine` and the entered book name as `title`.
- Several images are converted with `images_to_pdf` in natural file name order (`img2` before `img10`); the safe book-name stem becomes the stored title and `title=None` is passed to `ingest_pdf`.
- Each ingestion exception class gives an error result with the mapped code; a `RuntimeError` gives `internal_error` and one `ERROR` log record.
- While the lock is held, a second `ingest_upload` returns `busy` without calling the pipeline; afterwards the lock is free again, also after an error.
- `list_library` hides soft-deleted books; the book summary counts text pages, OCR pages and empty pages correctly and averages only OCR confidences.
- `ask` returns the response of `answer_query`; an unexpected exception gives `internal_error`.
- `generator_available` follows the key setting.

## App: startup and layout
- The app starts without exceptions (`at.exception` is empty) and shows both tabs and the sidebar library.
- An empty library shows a friendly "no books yet" text.
- Without a key: a warning is shown on the questions tab and its submit button is disabled; the ingestion form still works.
- With a key: the button is enabled.

## App: ingestion tab (patched services)
- Uploading a valid PDF with an entered book name and submitting shows a success message, that title and the book id, the page metrics, and the page table; the library in the sidebar shows the book after a refresh.
- A text-only PDF shows 0 OCR pages; a scanned PDF (fake OCR engine, score 92) shows OCR pages and a mean confidence of 92 percent.
- Invalid inputs show the right friendly error and the service is not called: empty file, unsupported type, a PNG renamed to `.pdf`, a file over the limit, a PDF mixed with an image, two PDFs.
- Images are given a default name from the first image; a blank name is rejected for both PDFs and images.
- Invalid chunk settings show an error and do not call the service.
- Each domain error (duplicate, no text, low confidence with page and score, OCR engine missing, damaged PDF, busy) shows its message and no exception element.
- An unexpected `RuntimeError` shows the generic message, no traceback text, and the app still accepts a new upload.
- The result stays visible after an unrelated rerun (the sidebar refresh button).

## App: questions tab (patched services)
- An empty question and an over-long question show a warning and do not call `ask`.
- The four example buttons fill the question box with the expected text.
- A `get_content` response shows the text, the resolved pages, a download button and warnings; the downloaded data equals the shown text.
- A `summarize` response shows the summary and the warnings.
- A truncated response shows the `next_page` note; its button fills the question box with a request starting at that page.
- Error responses show the mapped message: `ambiguous_book` also lists the candidates, `unsupported_request` shows the examples, and every other code in the generator list has a test.
- The answer stays visible after an unrelated rerun.

## End to end (real pipelines, fake LLM and fake OCR)
- Upload a native PDF with a book name that differs from the file name, then ask for the content of page 1 by that stored title (FakeLlm scripted to parse it): the text shown equals the text written in the PDF.
- Upload a scanned PDF with the fake OCR engine and an explicit book name, then ask for a summary (FakeLlm): the summary from the fake is shown and the book is listed under that title.
- Upload several images with a book name, then ask for the content of the whole book: pages appear in file name order.
- Upload the same PDF twice: the second attempt shows the duplicate message and the database has one book.
- A scanned PDF with a low score (79) shows the low confidence message and the database has no new rows.
- The demo does not change rows other than through `ingest_pdf` (row counts after a failed upload are unchanged).

## Logging (`caplog`)
- Upload, ingestion and question events appear at `INFO` with counts, ids and timings.
- A validation failure logs a `WARNING` with its code.
- An unexpected exception logs exactly one `ERROR` record with exception info.
- No log record contains the uploaded file name, the file text, the question text, an answer, or the API key (set a fake key such as `test-key-123` and assert it never appears).

## Optional real tests
- `@pytest.mark.ocr`: ingest a scanned page through `services.ingest_upload` with the real Tesseract engine.
- `@pytest.mark.llm`: ask one real question through `services.ask` against a small ingested book.

## Manual check (not automated)
The checklist in Step 9 of the plan, done once in a real browser: layout, spinner during a slow upload, the download button, and that nothing prints a traceback.