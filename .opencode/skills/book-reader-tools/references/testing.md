# Testing Requirements: Agent Tools

Use pytest in `tests/tools/`. All tests except those marked `ocr` run without Tesseract, without network access and without an API key. Keep all existing tests passing.

## Test tools

- **Test database**: a temporary SQLite database initialized with `init_db`, with `get_db_path` patched to it.
- **Input folder**: a temporary folder with `get_input_dir` patched to it.
- **Sample files** generated at test time with PyMuPDF and Pillow into the input folder: a native PDF with known text on three pages, a scanned PDF (image-only pages), a PDF with a blank page, a 0-byte `.pdf`, a PNG renamed to `.pdf`, a `.txt` file.
- **FakeOcrEngine** from the ingestion tests, injected by patching `get_ocr_engine`.
- A helper that fills the database directly through `repository.py` with books in different states (completed, processing, deleted, with empty and OCR pages) for the read-only tools.
- Every result is passed through `json.dumps` in a shared helper, so no test forgets to check it.

## Contract
- `TOOLS` holds exactly `list_books`, `ingest_book`, `get_pages`; names are unique.
- Each description is not empty; `get_pages` mentions that the book is found by title, the `ambiguous_book` error and `book_id`, `truncated` and `next_page`, and says that omitted pages mean the whole book; `ingest_book` mentions OCR, the minute-long duration, one at a time and the 80 threshold; `list_books` mentions exact titles and that only completed books can be read.
- `params` equals the real parameter names of each function (no `db_path`, no engine).
- Every call returns a dict whose `status` is `ok` or `error`; errors have `error_code` and `message`; every `error_code` is in the documented list.
- Results are JSON-serializable, including after a failure.
- An unexpected exception (patch a repository function to raise `RuntimeError`) returns `internal_error` with the generic message, without a traceback or path, and logs exactly one `ERROR` record.

## `list_books`
- An empty library gives `count` 0 and an empty list, not an error.
- Books come in `book_id` order with `book_id`, `title`, `total_pages`, `status`; deleted books are absent; `processing` and `failed` books are present.
- The filter ignores case and accents, including `đ` (`dac nhan` finds `Đắc Nhân Tâm`); a filter with no match gives `count` 0.
- A blank filter lists everything; a non-string or a filter over 200 characters gives `invalid_argument`.
- With `TOOLS_LIST_MAX_BOOKS` patched to 2 and 3 books present, 2 are returned and `truncated` is true.
- The tool does not change the database (row counts before and after are equal).

## Finding the book (`lookup.py` and `get_pages`)
- An exact title, a different case, and a title without accents (including `đ`) find the book.
- A partial title that matches one book finds it. An exact match wins over books whose titles only contain the text (`Python` against `Python Cơ Bản`).
- A partial title that matches two books gives `ambiguous_book` with up to 10 candidates carrying `book_id`, `title` and `total_pages`; calling again with one `book_id` returns that book.
- Two books with exactly the same title give `ambiguous_book`, and `book_id` selects either of them.
- `book_id` wins over `title` when both are given, even if the title is wrong.
- A long text that merely contains a book's title does not match it.
- Neither `title` nor `book_id`, a blank title, a title over 200 characters, a title that is not a string, and a `book_id` of `0`, a negative number, `True`, `1.5` or `"1"` give `invalid_argument`.
- An unknown title, an unknown `book_id` and a deleted book give `book_not_found`; a `processing` book gives `book_not_ready` with the status in `details`.

## `get_pages`
- Whole book, one page, a range, only `start_page` (to the end) and only `end_page` (from page 1) return the right pages in order.
- Each item has `page_number`, `text`, `method` and `confidence`; text pages have `confidence` null; OCR pages keep their stored value between 0 and 1.
- The text is exactly what is stored.
- Page 0, a negative page, a float and a string give `invalid_page_range`; start after end gives `invalid_page_range`.
- A start or end above `total_pages` gives `page_out_of_range` (no clamping); the last page alone is accepted.
- Empty pages are returned with empty text and listed in the warnings; a range where all pages are empty gives `empty_content`.
- OCR pages are listed in a warning, and a long list is shortened ("and N more").
- Truncation: with `TOOLS_MAX_CHARS` patched small, whole pages are returned, `truncated` is true and `next_page` is the first page left out; calling again with the same title from `next_page` until `truncated` is false returns every page exactly once, and the joined text equals the whole book.
- A first page larger than the limit is still returned.
- The tool does not change the database.

## `ingest_book`
- A native PDF: `ok`, the right title, `total_pages`, `pages` counts (`text`, `ocr` 0), `mean_ocr_confidence` null, status `completed`, and the book appears in `list_books`.
- A scanned PDF with the fake engine at score 92: pages are counted as `ocr`, `mean_ocr_confidence` is 0.92, and `get_pages` shows `method` `ocr`.
- A typed title is stored exactly; with no title the automatic title is used.
- A relative path is resolved inside the input folder; an absolute path inside it works.
- `../x.pdf`, an absolute path outside the folder, and a symlink that points outside (skip when the system cannot create symlinks) give `path_not_allowed`; the message contains no path.
- A missing file gives `file_not_found`; a folder, a `.txt` and a PNG renamed to `.pdf` give `invalid_format`; a 0-byte file gives `empty_input`; a file above the patched `TOOLS_MAX_FILE_MB` gives `file_too_large`.
- A damaged PDF gives `pdf_unreadable`.
- The same file twice gives `duplicate_book` and the database has one book.
- A PDF with no text gives `no_text`; a scanned page with a fake score of 79 gives `low_confidence` with `page_number`, `confidence` and `threshold` in `details`; in both cases the four tables are unchanged.
- A missing OCR engine gives `ocr_unavailable`; a title above the maximum gives `invalid_title` before any OCR; an unknown ingestion error gives `ingestion_failed`.
- Wrong argument types (`file_path` not a string, an empty path, `title` not a string) give `invalid_argument`.
- While the lock is held (use a fake engine that waits on an event, started in a thread), a second call returns `busy` and does not call `ingest_pdf`; after the first call ends, a new call works; the lock is also released after an error.
- Error messages never contain the input folder path or the file name.

## Round trip
- `ingest_book` then `list_books` then `get_pages`: the title filter finds the new book, `get_pages` with its typed title returns the pages, and they contain the text written in the PDF.
- A scanned book then a native book: both are listed; `get_pages` shows the right methods for each.
- `get_pages` on a book that failed to ingest (low confidence) is `book_not_found`, because nothing was saved.

## Command line
- `list_books`, `ingest_book FILE --title T` and `get_pages ID --start 1 --end 2` print valid JSON and return exit code 0.
- An error result returns exit code 1; invalid arguments are reported without a traceback.

## Logging (`caplog`)
- Each tool call logs a started and a finished record with name, status and seconds.
- A returned error logs a `WARNING` with the code only.
- An unexpected exception logs exactly one `ERROR` record with exception info.
- No record contains the file path or name, the title, the filter text, the page text or a result value (use distinctive strings in the test data and assert they never appear in `caplog.text`).

## Optional real test (`@pytest.mark.ocr`)
- `ingest_book` of a scanned PDF with the real Tesseract engine, then `get_pages` shows OCR pages with confidence of at least 0.8.

## Manual check
The checklist in the last step of the plan, done with `python -m src.tools`.