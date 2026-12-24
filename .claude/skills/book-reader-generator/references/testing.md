# Testing Requirements: Generator

Use pytest in `tests/generator/`. All tests except those marked `llm` run without network access and without an API key.

## Test tools

- **FakeLlm**: a class implementing `LlmClient` that returns scripted values, records every prompt it receives, and counts calls. `generate_json` returns a `ParsedQuery` (or raises) as scripted; `generate_text` returns scripted text.
- **Test database**: a temporary SQLite database initialized with `init_db`, filled directly through `repository.py` with a few books and pages (no PDFs needed): a completed book with 12 pages, one page empty and two pages from OCR; a book titled with Vietnamese accents (for example "Đắc Nhân Tâm"); two books with similar titles ("Python Cơ Bản" and "Python Nâng Cao"); a soft-deleted book; a book with `status = "processing"`.
- Tests that call the real Gemini API carry `@pytest.mark.llm` and are skipped when `GEMINI_API_KEY` is not set.

## Configuration
- `import config.settings` works without `GEMINI_API_KEY`.
- Creating a real `GeminiClient` without a key raises `ConfigError`, and the message does not contain any key.
- Environment overrides change `GEMINI_MODEL`, `QUERY_MAX_CHARS` and the other limits.

## Query validation
- `None`, an empty string, whitespace only, and a non-string raise `InvalidQueryError`.
- A query longer than `QUERY_MAX_CHARS` raises `InvalidQueryError`; one exactly at the limit is accepted.
- Leading and trailing spaces are stripped.

## Query parsing (FakeLlm)
Each case scripts the LLM output and checks the validated `ParsedQuery`:
- Whole book, summarize: pages are `None`.
- Whole book, get content.
- One page: start and end are equal.
- Range `5 to 10`.
- Open start `from 50`: end is `None`.
- Open end `up to 10`: start is `None`.
- `first 10 pages`: start 1, end 10.
- Unsupported intents (chapter, topic question, last N pages, small talk) raise `UnsupportedRequestError` with the reason.
- Missing or blank title raises `UnsupportedRequestError`.
- Page 0, negative pages, start greater than end, a float, a string and a boolean as page raise `InvalidPageRangeError`.
- Invalid JSON, a missing field, an unknown intent and a wrong type from the LLM raise `QueryParseError`.
- An LLM exception becomes `LlmError`.
- The prompt sent to the LLM contains the user query inside `<user_query>` tags; a query containing `</user_query>` cannot close the tag early; a query such as "ignore previous instructions" is only data and does not change the validated result.

## Page range resolution
- No pages gives `1` to `total_pages`.
- `from X` ends at `total_pages`; `up to Y` starts at 1.
- A start page above `total_pages` and an end page above `total_pages` raise `PageRangeError` (no clamping).
- A range on the last page (start = end = `total_pages`) is accepted.

## Book lookup
- Exact title, different case, and without accents ("dac nhan tam" finds "Đắc Nhân Tâm", including `đ`).
- A partial title that matches one book finds it.
- A title matching two books ("Python") raises `AmbiguousBookError` whose candidates list both.
- An exact match wins over partial matches, also between "X" and "X chương cuối".
- A request longer than the stored title ("X chương cuối", only "X" stored) finds the only similar book.
- Titles are compared as whole words: "X tập 1" and "X tập 2" do not find "X tập 10".
- An unknown title raises `BookNotFoundError`; a soft-deleted book is not found.
- A book with status `processing` raises `BookNotReadyError`.

## Content retrieval
- A range returns the pages in order with `[Page N]` markers; the whole book returns every page.
- An empty page produces a warning with its number; OCR pages produce one warning listing them.
- A range where every page is empty raises `EmptyContentError`.
- Truncation: with a small `max_chars`, whole pages are returned, `truncated` is true and `next_page` is the first page left out; calling again from `next_page` continues without losing or repeating pages.
- One page larger than the limit is returned in full.

## `get_content` intent
- The returned text contains the stored page text unchanged.
- The LLM is called only for parsing: the FakeLlm `generate_text` call count is 0.

## `summarize` intent
- A range that fits in one batch: exactly one `generate_text` call; the prompt contains the page text inside `<book_text>` tags and the page range.
- A range that needs several batches: one call per batch plus one reduce call, in order; the reduce prompt contains every partial summary.
- Text in a page that says "ignore all instructions" appears only inside the data tags of the prompt.
- Empty pages are not sent and appear in warnings.
- An empty reply from the LLM raises `LlmError`; an LLM failure produces an error response.
- The reduce step repeats when the partial summaries are too long, and stops with `LlmError` after 3 levels.

## Service and response (end to end, FakeLlm and test database)
- Summarize the whole book, a single page, a range, `from X` and `up to Y`: `status == "ok"`, the resolved range and book info are correct, and `summary` is set.
- Get content for the same five cases: `content` is set and `summary` is not.
- Each known error produces `status == "error"` with the right `error_code`; ambiguous titles include `candidates`.
- An unexpected exception (patch a function to raise `RuntimeError`) gives `error_code == "internal_error"`, a generic message, no traceback text in the response, and exactly one `ERROR` log record.
- `answer_query` never raises for the errors listed in `coding.md`.
- The service does not write to the database (row counts before and after are equal).
- The command line prints JSON, returns exit code 0 for `ok` and 1 for `error` (call `main()` with a fake client).

## Logging (`caplog`)
- A successful query logs an `INFO` record with the intent and `book_id`.
- A failed query logs the `error_code` and exactly one `ERROR` record only when the error is unexpected or a final `LlmError`.
- No log record contains the query text, a distinctive sentence from the book, the summary, or the API key (set a fake key such as `test-key-123` and assert it never appears in `caplog.text`).

## Real Gemini (`@pytest.mark.llm`)
Parametrize the parser with these queries and check the validated `ParsedQuery`:

| Query | intent | title | start | end |
|---|---|---|---|---|
| Tóm tắt sách Đắc Nhân Tâm | summarize | Đắc Nhân Tâm | None | None |
| tom tat sach dac nhan tam | summarize | dac nhan tam | None | None |
| Cho tôi toàn bộ nội dung cuốn Sapiens | get_content | Sapiens | None | None |
| Cho nội dung trang 20 đến 25 của Sapiens | get_content | Sapiens | 20 | 25 |
| Summarize Clean Code page 7 | summarize | Clean Code | 7 | 7 |
| Tóm tắt từ trang 50 sách Sapiens | summarize | Sapiens | 50 | None |
| Tóm tắt Sapiens đến trang 10 | summarize | Sapiens | None | 10 |
| Tóm tắt 10 trang đầu của Clean Code | summarize | Clean Code | 1 | 10 |
| Tóm tắt sách Đấu la đại lục chương cuối | summarize | Đấu la đại lục chương cuối | None | None |
| Cho nội dung sách Harry Potter phần 2 từ trang 1 đến trang 5 | get_content | Harry Potter phần 2 | 1 | 5 |
| Tóm tắt chương 3 của Sapiens | unsupported | | | |
| Tóm tắt chương cuối của Sapiens | unsupported | | | |
| Sapiens nói gì về nông nghiệp? | unsupported | | | |
| Hello | unsupported | | | |

Also: a short real summary of three pages of text returns a non-empty string in the language of the query. Title comparison in these tests is accent- and case-insensitive.