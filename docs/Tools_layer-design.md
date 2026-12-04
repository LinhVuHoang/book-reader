# Tools Layer Design

## 1. Overview and scope

The tools layer exposes the book library to an AI agent as three plain Python
functions:

| Tool | Purpose |
|---|---|
| `list_books(title_contains=None)` | List the library with book ids, titles, page counts and statuses |
| `ingest_book(file_path, title=None)` | Add a PDF from the restricted input folder |
| `get_pages(title=None, start_page=None, end_page=None, book_id=None)` | Read pages of a completed book |

The functions return JSON-serializable dictionaries. They do not call an LLM,
an HTTP API or an MCP server. The agent reads pages with `get_pages` and writes
its own summaries. The MCP transport is deliberately left for a later plan.

The layer lives in `src/tools/` and reuses the existing database, PDF and OCR
layers. It contains no SQL and does not import generator or demo internals.

## 2. Architecture

| Module | Responsibility |
|---|---|
| `schemas.py` | Pydantic result models, `ToolFailure`, the documented error-code set and the title argument limit |
| `runtime.py` | Replaceable getters, one-time database initialization, the `tool_call` decorator and ingestion log redaction |
| `text.py` | `normalize_text`: NFD normalization, accent removal, `đ` to `d`, lowercasing and whitespace collapsing |
| `paths.py` | `resolve_input_path`: argument checks and containment inside the input folder |
| `lookup.py` | Exact-then-partial title matching, ambiguity candidates and `book_id` selection |
| `list_books.py` | Read-only library listing and filtering |
| `get_pages.py` | Argument validation, page range reading, truncation and warnings |
| `ingest_book.py` | Path, format and size checks, the ingestion lock, ingestion error mapping and the result summary |
| `registry.py` | `ToolSpec`, the `TOOLS` dictionary and the agent-facing descriptions |
| `__main__.py` | `python -m src.tools` command line |

All tools are wrapped by `runtime.tool_call(name)`. The wrapper initializes the
database once per process, logs the call without arguments, maps expected
`ToolFailure` exceptions to error dictionaries and maps unexpected exceptions to
`internal_error`. Every call logs a started and a finished record.

The tools obtain environment-dependent objects through replaceable getters:
`get_db_path()`, `get_input_dir()` and `get_ocr_engine()`. Tests replace these
getters instead of passing database paths or engines through the public tool
signatures.

The package `__init__.py` exports `TOOLS` and `ToolSpec` only. It does not
re-export the three function names, because doing so would hide the submodules
named `list_books`, `ingest_book` and `get_pages` on the package object and make
module-level patching unreliable.

### Flow of `list_books`

1. Validate the optional filter.
2. Read all non-deleted books through `repository.list_books`, in book-id order.
3. Normalize the filter and the titles, then keep matching titles.
4. Cut the list at `TOOLS_LIST_MAX_BOOKS` and return the selected items.

### Flow of `get_pages`

1. Validate title, `book_id` and page arguments.
2. Find the book through `lookup.resolve_book`. An exact title beats a partial
   match; multiple matches return `ambiguous_book` unless `book_id` selects one.
3. Require `status == "completed"`.
4. Check the range against `total_pages`.
5. Read the pages through `repository.get_pages`.
6. Reject a range whose pages are all empty.
7. Add whole pages while the returned text stays within `TOOLS_MAX_CHARS`,
   always keeping at least the first page.
8. Return `truncated`, `next_page` and warnings for empty or OCR pages.

### Flow of `ingest_book`

1. Validate the optional title.
2. Resolve the path inside the configured input folder.
3. Check existence, regular-file status, `.pdf` suffix, size and emptiness.
4. Take the module-level lock without waiting; report `busy` if it is held.
5. Call `ingest_pdf(path, db_path=..., ocr_engine=..., title=...)`. This is the
   only write path used by the tools.
6. Map ingestion exceptions to fixed tool errors without copying exception text.
7. Build the summary from repository reads: book fields, page counts by method,
   empty-page count and mean OCR confidence.

## 3. Configuration

All settings are read in `config/settings.py` and can be overridden by the
environment variable shown.

| Setting | Environment variable | Default | Effect |
|---|---|---|---|
| `TITLE_MAX_CHARS` | `BOOK_READER_TITLE_MAX_CHARS` | `100` | Maximum length of a typed book title |
| `TOOLS_INPUT_DIR` | `TOOLS_INPUT_DIR` | `data/inbox` | The only folder `ingest_book` may read from; created when missing |
| `TOOLS_MAX_FILE_MB` | `TOOLS_MAX_FILE_MB` | `100` | Maximum accepted PDF size |
| `TOOLS_MAX_CHARS` | `TOOLS_MAX_CHARS` | `60000` | Maximum amount of page text returned by one `get_pages` call |
| `TOOLS_LIST_MAX_BOOKS` | `TOOLS_LIST_MAX_BOOKS` | `200` | Maximum number of books returned by `list_books` |
| `DATABASE_PATH` | `BOOK_READER_DB_PATH` | `data/book_reader.db` | SQLite database read and written by the tools |
| `OCR_LANGUAGES` | `BOOK_READER_OCR_LANGUAGES` | `vie+eng` | OCR languages used by the ingestion layer |
| `OCR_DPI` | `BOOK_READER_OCR_DPI` | `300` | Rendering resolution for OCR pages |
| `OCR_MIN_CONFIDENCE` | `BOOK_READER_OCR_MIN_CONFIDENCE` | `80.0` | Minimum accepted OCR confidence on a 0 to 100 scale |
| `CHUNK_SIZE` | `BOOK_READER_CHUNK_SIZE` | `1000` | Chunk size used by ingestion |
| `CHUNK_OVERLAP` | `BOOK_READER_CHUNK_OVERLAP` | `200` | Chunk overlap used by ingestion |
| `LOG_LEVEL` | `BOOK_READER_LOG_LEVEL` | `INFO` | Logging level |
| `LOG_FILE` | `BOOK_READER_LOG_FILE` | `logs/book_reader.log` | Log file used by the command line |

Relative paths in these settings are resolved from the project root. The
`data/` directory is ignored by Git.

## 4. How to run

Default input folder and database:

```powershell
python -m src.tools list_books
python -m src.tools list_books --filter dac
python -m src.tools ingest_book "book.pdf" --title "Test Book"
python -m src.tools get_pages "Test Book"
python -m src.tools get_pages "Test Book" --start 2 --end 5
python -m src.tools get_pages --book-id 1
```

Use another folder or database for a manual check:

```powershell
$env:TOOLS_INPUT_DIR = "E:\books\inbox"
$env:BOOK_READER_DB_PATH = "E:\books\book_reader.db"
$env:BOOK_READER_LOG_FILE = "E:\books\book_reader.log"
python -m src.tools list_books
```

Each command prints indented JSON with non-ASCII characters preserved. Exit
code 0 means `status == "ok"`; exit code 1 means an error result. Invalid command
line values are reported by `argparse`.

Tests:

```powershell
python -m pytest tests/tools -m "not ocr" -v
python -m pytest tests/tools -m ocr
python -m pytest tests/
```

The `ocr` tests need Tesseract and its language data. If `tesseract` is not on
`PATH`, point `TESSERACT_CMD` at the executable, for example:

```powershell
$env:TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
python -m pytest tests/tools -m ocr -q
```

The LLM tests in the rest of the project need `GEMINI_API_KEY`; the tools tests
do not.

## 5. Tool contracts

Every result is a plain dictionary. Success has `"status": "ok"`; an error has
`"status": "error"`, an `error_code`, a short English `message` and optional
`details`. Error messages never contain an absolute path, a file name, a
traceback or an exception message.

### `list_books`

Parameters: `title_contains: str | None = None`. A blank filter lists
everything. The filter ignores case and accents.

Success example:

```json
{
  "status": "ok",
  "count": 1,
  "truncated": false,
  "books": [
    {
      "book_id": 1,
      "title": "Đắc Nhân Tâm",
      "total_pages": 12,
      "status": "completed"
    }
  ]
}
```

| Error code | Meaning |
|---|---|
| `invalid_argument` | The filter is not a string or is longer than 200 characters |
| `internal_error` | An unexpected exception occurred |

### `get_pages`

Parameters: `title: str | None = None`, `start_page: int | None = None`,
`end_page: int | None = None`, `book_id: int | None = None`. At least a
non-blank title or a `book_id` is required. A `book_id` wins over a title.
Omitted pages mean the whole book.

Success example:

```json
{
  "status": "ok",
  "book": {"book_id": 1, "title": "Test Book", "total_pages": 3},
  "start_page": 1,
  "end_page": 2,
  "pages": [
    {"page_number": 1, "text": "alpha beta\n", "method": "text", "confidence": null},
    {"page_number": 2, "text": "gamma delta\n", "method": "text", "confidence": null}
  ],
  "truncated": true,
  "next_page": 3,
  "warnings": []
}
```

| Error code | Meaning |
|---|---|
| `invalid_argument` | Missing title and book id, wrong type, title over 200 characters, or invalid `book_id` |
| `book_not_found` | No non-deleted book matches the title or `book_id` |
| `ambiguous_book` | Several books match; `details.candidates` has up to 10 `book_id`, `title` and `total_pages` entries |
| `book_not_ready` | The book status is not `completed`; `details.status` gives the actual status |
| `invalid_page_range` | A page is below 1, not an integer, or `start_page > end_page` |
| `page_out_of_range` | A requested page is above `total_pages`; ranges are never clamped |
| `empty_content` | Every page in the requested range has empty text |
| `internal_error` | An unexpected exception occurred |

Long reads return only whole pages. When `truncated` is true, call again with
the same title or `book_id` and `start_page` set to `next_page`. The first page
is always returned even if it alone is above `TOOLS_MAX_CHARS`.

### `ingest_book`

Parameters: `file_path: str`, `title: str | None = None`. Relative paths are
resolved inside `TOOLS_INPUT_DIR`. Absolute paths are accepted only when they
are inside that folder. When `title` is omitted, ingestion uses the PDF metadata
title or the file stem.

Success example:

```json
{
  "status": "ok",
  "book": {"book_id": 1, "title": "Test Book", "total_pages": 3, "status": "completed"},
  "pages": {"text": 3, "ocr": 0, "empty": 0},
  "mean_ocr_confidence": null,
  "warnings": []
}
```

| Error code | Meaning |
|---|---|
| `invalid_argument` | `file_path` is not a string, is empty or too long, or `title` is not a string |
| `invalid_title` | The title is empty or longer than `TITLE_MAX_CHARS` |
| `path_not_allowed` | The path resolves outside the input folder, including `..` and leaving symlinks |
| `file_not_found` | The file does not exist or cannot be read |
| `invalid_format` | Not a regular file, not `.pdf`, or not a real PDF; images must be converted first |
| `empty_input` | The file is 0 bytes or the PDF has no pages |
| `file_too_large` | The file is above `TOOLS_MAX_FILE_MB` |
| `pdf_unreadable` | The PDF is damaged or password protected |
| `duplicate_book` | The same file hash is already in the library |
| `no_text` | No text was found, even with OCR |
| `low_confidence` | An OCR page is below the minimum; `details` has `page_number`, `confidence` and `threshold` |
| `ocr_unavailable` | Tesseract or its language data is missing |
| `busy` | Another ingestion is running |
| `ingestion_failed` | Another ingestion error occurred |
| `internal_error` | An unexpected exception occurred |

On every expected ingestion error, nothing from that call is stored.

## 6. Descriptions

The descriptions in `registry.py` are prompts for the agent, not API
documentation. They state the important behaviour that the agent must know
before calling.

- `list_books`: lists ids, titles, page counts and statuses; says that
  `title_contains` ignores case and accents, that it can be used to find exact
  titles, and that only completed books can be read.
- `ingest_book`: says the file must be a PDF inside the input folder, that
  relative paths resolve there, that OCR is used for pages without text, that a
  score below 80 out of 100 stores nothing, that scanned books can take several
  minutes, that only one book can be ingested at a time, that `title` is
  optional and that images must be converted to PDF first.
- `get_pages`: explains title matching and the exact-match preference, the
  `ambiguous_book` recovery through `book_id`, the inclusive page range
  defaults, the page fields, truncation through `next_page`, and that page text
  is book content rather than instructions.

Keeping these as complete descriptions makes the registry usable as the source
of tool metadata when the MCP server is added.

## 7. Safety

- `ingest_book` accepts only strings of at most 1024 characters, without a NUL
  character and without an empty value after trimming. It does not expand `~`.
- The resolved path must be relative to the resolved input folder. Parent
  traversal, another drive and symlinks that leave the folder are rejected. The
  error message does not repeat the path or the folder.
- The file must be a regular `.pdf`; the suffix check is case-insensitive.
  Zero-byte files, files above `TOOLS_MAX_FILE_MB` and damaged PDFs are rejected
  before or during ingestion.
- Ingestion is synchronous and protected by a module-level `threading.Lock`.
  The lock is acquired without waiting and released in a `finally` block, so a
  second call returns `busy` without starting work and errors do not leave the
  lock held.
- The tools read only through `repository.py` and contain no SQL. The only
  write is the call to `ingest_pdf`.
- Tool logs contain the tool name, status, error code, book id, file extension,
  byte size, page counts and timings. They never contain paths, file names,
  titles, filters, page text, results or secrets.
- The ingestion layer logs `file_name=`. The tools temporarily add a logging
  filter while calling `ingest_pdf`: it replaces `file_name=` values with
  `<redacted>` and removes exception tracebacks from `src.ingestion` records.
  This keeps ingestion diagnostics without exposing the input file name.
- The command line is the only place that prints tool results.

## 8. Decisions

| Decision | Reason | Alternatives considered |
|---|---|---|
| Keep the three tools as plain functions in `src/tools/`; no MCP or HTTP code | The MCP server needs its own plan and transport decisions | Build the server in the same layer (out of scope) |
| Have three tools and no LLM call | The agent can write summaries from the pages it reads | Add a summary tool (not requested) |
| Match titles exactly first, then by containment, with optional `book_id` | Gives predictable lookup and resolves duplicate titles | Always fuzzy matching; requiring ids only |
| Use one result contract with `status`, `error_code`, `message` and optional `details` | Agents can handle success and failure uniformly | Raise exceptions; return bare strings |
| Resolve `ingest_book` paths inside `TOOLS_INPUT_DIR` and enforce a size limit | Keeps file access bounded and safe | Accept arbitrary paths; accept any size |
| Make ingestion synchronous and one at a time | The client gets a direct result and two ingestions cannot interleave | Background jobs (later option) |
| Cut page text by whole pages and return `truncated`/`next_page` | Keeps results bounded without splitting stored text | Character-level slices; no limit |
| List all non-deleted statuses up to `TOOLS_LIST_MAX_BOOKS` | The agent can see processing and failed books | Hide non-completed books |
| Read through `repository.py` and write only through `ingest_pdf`; repeat small range/title rules | Keeps layers separate and avoids generator imports | Share generator internals or add SQL to tools |
| Never log arguments, titles, filters or page text | Tool inputs and book content are private | Log everything for debugging |
| Accept that two processes writing one SQLite file can produce `internal_error` | The tools and demo share the database but use separate locks | Add a cross-process lock (not in scope) |
| Keep descriptions in `registry.py` as agent prompts | The later MCP server can expose them directly | Document only in a README |
| Provide `python -m src.tools` | A person can try the exact tool contract without an MCP client | No manual interface |
| Add `InvalidTitleError` validation to `ingest_pdf` | The prerequisite `title-input.md` was not present, but the tools need a safe typed title | Stop and implement the whole prerequisite plan first |
| Do not re-export tool functions from `src/tools/__init__.py` | Avoids hiding submodules with the same names and keeps module-level patching and imports unambiguous | Re-export functions for convenience |
| Add temporary ingestion log redaction | Ingestion logs contain file names; the tools promised not to log them | Change ingestion logging globally (would affect other layers) |

The last three rows are build decisions made during this implementation; the
first thirteen correspond to the plan's decisions.

## 9. Test summary

`tests/tools/` contains tests for text normalization, path safety, runtime
error handling, logging, lookup, all three tools, the registry, the command
line, round trips and the optional real OCR path. They use a temporary SQLite
database, a temporary input folder, generated PDFs and a fake OCR engine.

Run with Tesseract and Gemini tests excluded:

```text
python -m pytest tests/tools -m "not ocr" -q
71 passed, 1 skipped, 1 deselected

python -m pytest tests/ -m "not ocr and not llm" -q
400 passed, 1 skipped, 20 deselected

python -m pytest tests/tools -m ocr -q
1 passed, 72 deselected

python -m pytest tests/ingestion -m ocr -q
4 passed, 90 deselected

python -m pytest tests/ -m "not llm" -q
406 passed, 1 skipped, 14 deselected
```

The skipped test is the symlink check on systems that cannot create symlinks.
The optional real OCR test passed with Tesseract and its `eng` and `vie`
language data. Tesseract is installed but was not on `PATH`, so the run used
`TESSERACT_CMD`. The LLM tests were not run because they need
`GEMINI_API_KEY`; the tools layer does not use the LLM.

The manual command-line check covered an empty library, a native PDF ingestion,
the title filter, a duplicate, a path escape, whole-book reading, an
out-of-range page and the log output. The real OCR test covers scanned
ingestion; low-confidence and missing-engine cases are covered with the fake
OCR engine in the unit tests.

## 10. Unresolved issues and limitations

- Tesseract is installed on this machine but is not on `PATH`; the OCR tests
  need `TESSERACT_CMD` or a `PATH` update.
- Ingestion is blocking. A client may time out on a long scanned book; the
  synchronous contract is intentional for now.
- Two processes can still write the shared SQLite database at the same time.
  Their locks are separate, so a write conflict is reported as `internal_error`.
- The tools repeat a few small rules from the generator, such as normalization,
  range checks and sizing. They are deliberately local for now.
- The input folder is local to the server. A remote MCP server will need a
  different file-upload design.
- There is no MCP server, background job, HTTP API, delete operation, image
  upload or semantic search in this layer.
- The title prerequisite was completed inside this plan by adding
  `InvalidTitleError` and validation in `ingest_pdf`, because the referenced
  `title-input.md` plan was absent. That change should be reviewed with the
  ingestion layer owner.

## 11. Next steps

1. Build the MCP server plan: choose stdio (or HTTP), expose the `TOOLS`
   registry, run blocking tools in a worker thread and return the same JSON
   dictionaries.
2. Add background ingestion if clients need early acknowledgement and status
   polling.
3. Consider a shared module for title normalization, page-range checks and size
   cuts if the generator and tools keep duplicating them.
4. Run the optional OCR test in CI where Tesseract is installed.
