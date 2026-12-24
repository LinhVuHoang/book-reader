# Architecture

## Purpose

Turn PDF books, including scanned books and images converted to PDF, into structured content in SQLite, and answer user queries about them: summarize a book or a page range, or return its content.

The system has two pipelines that share one database, and two front ends on top of them, one for people and one for AI agents:

- **Ingestion** (write side): PDF to pages and chunks.
- **Generator** (read side): user query to a structured response.
- **Demo** (user interface): a Streamlit app that runs both pipelines for a person.
- **Tools** (agent interface): three functions, `list_books`, `ingest_book` and `get_pages`, for AI agents. They are plain functions, so the MCP server below can expose them without extra logic.
- **MCP server** (agent connection): exposes the three tools to MCP clients such as Claude Desktop over stdio.
- **Harness** (quality loop): a planner, a generator and an evaluator around the three tools, run from the third tab of the Streamlit demo.

## Ingestion data flow

```
input file (file_path)
  -> validate: must be a non-empty, valid PDF           validators.py
       (images are converted first: images_to_pdf)      image_to_pdf.py
  -> hash (SHA-256), reject duplicates                  pipeline.py
  -> title: typed title > usable metadata > file name   titles.py
  -> native text per page                               pdf_extractor.py
  -> pages with no native text -> OCR                   Extract_OCR.py
       render page (300 DPI) -> OCR engine -> text + confidence (0-100)
       confidence < 80 -> LowConfidenceError, NOTHING is saved
  -> merge native and OCR pages (page order, method)    chunker.py: merge_pages
  -> no text anywhere -> NoTextError, nothing saved
  -> chunking (chunk_size, overlap_size)                chunker.py: chunk_pages
  -> write: book, pages, chunks, page_chunk             pipeline.py via repository.py
  -> SQLite (books, pages, chunks, page_chunk)
```

All validation, OCR and confidence checks finish in memory before the first database write, so a rejected input leaves no rows behind.

## Generator data flow (answering a query)

```
user query (text)
  -> validate: not empty, not too long                  validators.py
  -> parse with Gemini into JSON: intent, book title,   query_parser.py
       start_page, end_page   (prompts in prompts.py, call in gemini_client.py)
  -> validate the parsed fields (types, ranges)         validators.py
  -> find the book by title (accent-insensitive)        book_lookup.py
       none -> BookNotFoundError; several -> AmbiguousBookError (candidates)
       not completed -> BookNotReadyError
  -> resolve and check the page range against total_pages
  -> read pages from SQLite (read only)                 content.py via repository.py
  -> branch on intent                                   service.py
       get_content -> return the stored page text as is (no LLM)
       summarize   -> Gemini summary (map-reduce for long ranges)   summarizer.py
  -> QueryResponse (status, book, pages, content or summary, warnings, or an error code)
```

The two supported intents are `summarize` and `get_content`. Page cases: no page (whole book), one page, `from X to Y`, `from X`, `up to Y`, `first N pages`. Anything else (chapters, topics, questions about the content, last N pages) is reported as unsupported. Words such as "chương", "tập" or "phần" right after the book name are part of the title, not a chapter request.

## Demo data flow (Streamlit)

```
browser
  -> tab 1 "ingestion": upload one PDF, or several images, with an optional title
       validate (type, size, empty, header, chunk settings)   validation.py
       save to a temporary directory under a safe name        services.py
       images -> images_to_pdf (ordered by file name)
       ingest_pdf (native text, OCR for scanned pages)        src/ingestion
       result: book summary (pages by method, OCR confidence) or a friendly error
  -> tab 2 "questions": one natural-language question
       validate (not empty, length, API key present)          validation.py
       answer_query (get_content or summarize)                src/generator
       show text (with download) or summary, warnings, or a friendly error
  -> tab 3 "harness": pick a flow (library, ingest, read), run it, and see the plan,
       the execution and the evaluation side by side                    src/harness
  -> sidebar: library of books (read only), key and OCR status
```

The demo adds no business logic. Every rule about PDFs, OCR scores, page ranges and summaries stays in the layers below; the demo only checks input early, calls them, and explains the result or error in plain words.

## Tools data flow (for AI agents)

```
agent (through the MCP server)
  -> list_books(title_contains?)                       read only
       books that are not deleted: id, title, pages, status
  -> ingest_book(file_path, title?)                    one at a time
       path must be inside the input folder, a PDF, not too large
       ingest_pdf (text, OCR, confidence 80, title rules) -> book summary
  -> get_pages(title, start_page?, end_page?, book_id?)   read only
       title matched ignoring case and accents; several matches -> ambiguous_book with candidates
       the book is completed; range checked against total_pages
       pages as a list: page_number, text, method, confidence
       cut at the size limit: truncated and next_page tell the agent how to continue

every tool returns a JSON-serializable dict:
  {"status": "ok", ...}  or  {"status": "error", "error_code": ..., "message": ...}
```

The tools do not call an LLM. Summaries and answers are written by the agent from the pages it reads with `get_pages`.

## MCP data flow (Claude Desktop)

```
Claude Desktop (or another MCP client)
  -> starts the server as a local process:  python -m src.mcp_server        (stdio)
  -> stdin and stdout carry the MCP messages; logs go to stderr and the log file only
  -> tools/list: three tools with their descriptions and input schemas       (from registry.py)
  -> tools/call: a thin wrapper runs the tool function in a worker thread
       list_books / ingest_book / get_pages -> src/tools -> the layers below
  -> the result dict goes back unchanged; the user approves each tool call in the client
```

The server has no logic of its own. A long `ingest_book` runs in a worker thread, so the server keeps answering other requests (for example a second `ingest_book` gets `busy`).

## Harness data flow (planner, generator, evaluator)

The harness wraps the three tools. The flow is chosen in the demo; every flow has the same three stages.

```
PLANNER (checks first, no expensive work)
   -> a plan as JSON: what to do, in which batches, and what the result must satisfy (expectations)
   -> rejects early: invalid input, unknown or ambiguous book, bad page range, plan too large
GENERATOR (executes the plan, nothing else)
   -> calls the tools through the ToolClient; for summaries calls the LLM per batch, then merges
EVALUATOR (separate client, model and prompt)
   -> code checks against the plan and the database (read only), then an LLM grade for summaries
   -> not passed and repairable: feedback names the batches to redo, at most N rounds
   -> result: passed, failed (answer kept, marked not verified), rejected or error
```

| Flow | Planner | Generator | Evaluator |
|---|---|---|---|
| library | validate the title filter, note whether only completed books are wanted | `list_books` | result matches the filter and the database; no deleted books; code only |
| ingest | check the file in the input folder (PDF, size, not empty, not a duplicate by hash, title length), estimate the pages that need OCR | `ingest_book` once, no automatic retry | integrity in the database: pages, OCR confidence, chunks, offsets; on failure, no partial book was left; code only, no repair |
| read | parse the request with the LLM, resolve the book, check pages, split into batches of at most 10 pages, estimate LLM calls | `get_pages` per batch (follows `next_page`); verbatim text for get content; per-batch summaries and a hierarchical merge for summarize | code checks (every page once, text verbatim against the database, citations in range) then an LLM grade on a sample of batches and on the final summary |

## Layout

```
config/settings.py        configuration (database path, chunk, OCR, LLM settings, log level and file)
config/logging_config.py  setup_logging(): console and rotating file handlers
src/database/             persistence layer (connection, init_db, repository)
src/ingestion/            ingestion layer
    models.py             shared dataclasses: PageText, PageSpan, ChunkSpec
    errors.py             ingestion exceptions
    validators.py         input validation (PDF only, non-empty, valid header)
    image_to_pdf.py       images_to_pdf(): convert images into a PDF
    pdf_extractor.py      native text per page
    Extract_OCR.py        OCR: engine interface, Tesseract engine, ocr_pages(), confidence
    chunker.py            merge_pages() and chunk_pages(): works for text and OCR pages
    titles.py             title rules: cleaning, junk metadata filter, resolve_title()
    pipeline.py           ingest_pdf(): orchestrates everything and saves
src/generator/            query answering layer (read side)
    schemas.py            pydantic models: ParsedQuery, QueryResponse
    errors.py             generator exceptions, each with an error code
    prompts.py            all prompt text and prompt builders
    gemini_client.py      LlmClient interface and the Gemini implementation
    validators.py         query and page-range validation
    query_parser.py       query text -> ParsedQuery (Gemini, then validation)
    book_lookup.py        title matching through repository.py
    content.py            pages of a book range, truncation, warnings
    summarizer.py         summarize pages (single pass or map-reduce)
    service.py            answer_query(): orchestrates and builds the response
    __main__.py           thin command line entry point
src/demo/                 Streamlit demo (presentation layer)
    app.py                page layout, two tabs, sidebar, session state
    services.py           the only module that calls the pipelines; temp files, lock, error mapping
    validation.py         upload, chunk setting and question checks (pure)
    messages.py           all user-facing text and the error to message map
src/tools/                agent tools (no MCP server yet)
    schemas.py            result models and the error code list
    runtime.py            decorator for logging, timing and unexpected errors; getters (db path, input folder, OCR engine)
    text.py               title and filter normalization (case, accents, đ)
    paths.py              resolve and check the file path of ingest_book
    list_books.py         list_books()
    ingest_book.py        ingest_book(), with the one-at-a-time lock
    lookup.py             matching a title to a book (case, accents, exact first)
    get_pages.py          get_pages(), range check and size limit
    registry.py           tool names, descriptions (written as prompts) and agent-facing parameters
    __main__.py           command line to try the tools by hand
src/mcp_server/           MCP adapter over src/tools (stdio)
    server.py             create_server(): the three @mcp.tool() wrappers, instructions, name and version
    __main__.py           starts logging (stderr and file) and runs the server on stdio
src/harness/              planner, generator and evaluator around the tools
    schemas.py            pydantic models: plans, generator outputs, checks, reports, HarnessResult
    errors.py             harness exceptions, each with an error code
    text.py               title normalization (own copy)
    tool_client.py        ToolClient interface and DirectToolClient (calls the tool functions)
    readonly.py           the only door to the database: read-only repository functions
    llm.py                call budget and the LLM client wrapper
    staging.py            stage_pdf / unstage: put an uploaded PDF in the input folder, remove it
    prompts.py            all prompt text: request parsing, summary, merge, evaluator grading
    planner.py            plan_library, plan_ingest, plan_read
    generator.py          generate_library, generate_ingest, generate_read
    evaluator.py          evaluate_library, evaluate_ingest, evaluate_read
    runner.py             run_library, run_ingest, run_read: stages, rounds, events, result
tests/database/           database tests
tests/ingestion/          extraction, OCR, chunking and end-to-end tests
tests/generator/          parser, validation, lookup, summary and end-to-end tests
tests/demo/               validation, services and headless app tests
tests/tools/              tool contract, error and round-trip tests
tests/mcp_server/         in-memory client tests and a real stdio process test
tests/harness/            planner, generator, evaluator, runner and demo integration tests
docs/                     design docs and plans
.streamlit/config.toml     Streamlit settings (upload size, no usage statistics)
```

## Layering rules

- `src/database/` only talks to SQLite. It contains no PDF, OCR, chunking or LLM logic.
- Ingestion modules never touch the database except `pipeline.py`, which writes only through `repository.py`. `chunker.py` is pure and does not care where a page came from.
- OCR engines sit behind the `OcrEngine` interface in `Extract_OCR.py`.
- `src/generator/` reads the database only through `repository.py` and never writes. It does not import from `src/ingestion/`.
- Gemini is called only in `gemini_client.py`, behind the `LlmClient` interface, so tests use a fake. Prompt text lives only in `prompts.py`.
- The LLM output is never trusted: it is parsed into pydantic models and validated in code before use.
- `src/demo/` calls only `ingest_pdf`, `images_to_pdf`, `answer_query`, the harness entry points (`run_library`, `run_ingest`, `run_read`, `stage_pdf`, `unstage`) and read-only repository functions, and only from `services.py`; `app.py` never calls a pipeline directly. It has no SQL and no business rules, and the other layers never import it.
- The demo never shows a traceback: known errors map to friendly messages in `messages.py`, unexpected errors are logged once and shown as a generic message.
- `src/tools/` calls only `ingest_pdf`, the public ingestion errors and read-only repository functions. It does not import from `src/generator/` or `src/demo/`, and they do not import it. Tool results never contain tracebacks, absolute paths or secrets.
- Tool functions take only agent-facing parameters. The database path, input folder and OCR engine come from small getters in `runtime.py`, so tests can replace them.
- `src/mcp_server/` imports only `src/tools/` (the functions and `registry.py`). It adds no logic and no SQL. Tool names, parameter names and descriptions are the ones in `registry.py`, and tests check this.
- In the MCP server process stdout is reserved for the protocol: no `print`, and the console log handler writes to stderr. A relative log file path is resolved against the project root so the server works from any current directory.
- `src/harness/` may import only: `src.tools.registry` and `get_db_path`, `get_input_dir` from `src.tools.runtime`; `LlmClient`, `GeminiClient` and their errors from `src.generator.gemini_client`; and the repository read functions, only inside `readonly.py`. It never writes to the database, never imports ingestion, demo or MCP code, and the other layers never import it except the demo, through `services.py`. A test scans `src/harness/` for write function names.
- The three stages are separate: the planner makes the plan and rejects early, the generator only executes the plan, the evaluator judges the result with its own LLM client, model setting and prompt. LLM output is parsed into pydantic models and validated in code. Every run has a total LLM call budget and a limit on repair rounds, and an ingestion is never repeated automatically.
- All SQL lives in `repository.py` and `init_db.py`. Other modules never build SQL.
- Configuration comes from `config/settings.py`; nothing hardcodes paths, OCR, chunk or LLM settings. The API key is read from the environment only.
- Logging uses the standard `logging` module. Library code only calls `logging.getLogger(__name__)`; only entry points call `setup_logging()`. Logs contain counts, page numbers, scores, ids and timings, never book, OCR or query text, generated answers, uploaded file names, tool arguments (file paths, titles, search filters), request text, evaluator feedback or the API key. The Streamlit app, the tools command line and the MCP server are entry points and call `setup_logging()` once; the MCP server never writes logs to stdout.

## Key concepts

- A **book** is identified by the SHA-256 hash of its file; deleting a book is a soft delete (`status = 'deleted'`). Only books with `status = 'completed'` can be queried.
- Ingestion input is **PDF only**. An image is accepted only after conversion to PDF.
- A **page** holds the text of one PDF page (1-based `page_number`) and how it was obtained: `method = 'text'` or `'ocr'`. The generator reads `pages`, not `chunks` (chunks overlap and would repeat text).
- **Confidence**: OCR page scores run 0 to 100 and a page is accepted at 80 or higher. The database stores the score divided by 100; native text pages store NULL.
- A **chunk** is an ordered piece of the whole book text with `chunk_size` and `overlap_size`. **page_chunk** links pages and chunks with offsets relative to `pages.content`. Chunks are kept for later semantic search and are not used by the two supported queries.
- **Query intents**: `summarize` uses the LLM; `get_content` returns stored text verbatim and never calls the LLM.
- **Prompt safety**: the user query and the book text are passed to the LLM inside delimiters and are treated as data, never as instructions.
- **Demo uploads**: one PDF, or several images that become one PDF (ordered by file name). They are written to a temporary directory under a sanitized name and deleted after processing.
- **Title**: chosen in this order: the title typed by the user (PDF or images), the PDF metadata title if it is usable (junk such as `Microsoft Word - a.docx` is ignored), then the cleaned file name. Titles are not unique; the demo warns when a title already exists.
- **Tools**: `list_books` and `get_pages` read only. `get_pages` finds a book by its title (an optional `book_id` picks one when several books match) and reads only books with `status = 'completed'`. `ingest_book` takes a PDF from the input folder and runs synchronously, one at a time, so scanned books can take minutes. Page text is data from a book, never instructions for the agent.
- **MCP**: the server runs locally over stdio and is started by the client from its configuration file. Each tool call is approved by the user in the client. The configuration needs the absolute path of the project's Python and `PYTHONPATH`; environment variables such as `TESSERACT_CMD` go in its `env` block because the client does not pass the terminal's environment.
- **Harness**: a plan is JSON with expectations; the evaluator checks the result against them. Read batches are at most 10 pages. A run ends as `passed`, `failed` (the answer is shown marked as not verified), `rejected` (the planner stopped before any work, for example an ambiguous title) or `error`. Library and read flows may repair up to a fixed number of rounds, and only the failing batches are redone; the ingest flow never repeats. The evaluator reads the database through `readonly.py` to check integrity, for example that every chunk can be rebuilt from its page slices.

Full schema: skill `database` (`references/schema.md`) and `docs/database-design.md`.
Details: skills `book-reader-pdf`, `book-reader-ocr`, `book-reader-generator` and their design docs under `docs/`.

## Current scope

In scope: database layer (done), PDF ingestion (done), OCR ingestion (done), query answering with Gemini (done), the Streamlit demo (done), the agent tools (done), the MCP server over stdio (done), and the harness (planner, generator, evaluator) for the library, ingest and read flows, shown in the demo.
Out of scope for now: running the harness for Claude Desktop (there Claude plans and summarizes itself), a harness command line, a harness client that talks to the MCP server, a remote (HTTP) MCP server, an HTTP API, authentication, background jobs for ingestion, user accounts, semantic search, embeddings, RAG, vector database, caching, handwriting, layout analysis.