# Architecture

## Purpose

Turn PDF books, including scanned books and images converted to PDF, into structured content in SQLite, and answer user queries about them: summarize a book or a page range, or return its content.

The system has two pipelines that share one database, and a demo on top of them:

- **Ingestion** (write side): PDF to pages and chunks.
- **Generator** (read side): user query to a structured response.
- **Demo** (user interface): a Streamlit app that runs both pipelines for a person.

## Ingestion data flow

```
input file (file_path)
  -> validate: must be a non-empty, valid PDF           validators.py
       (images are converted first: images_to_pdf)      image_to_pdf.py
  -> hash (SHA-256), reject duplicates                  pipeline.py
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

The two supported intents are `summarize` and `get_content`. Page cases: no page (whole book), one page, `from X to Y`, `from X`, `up to Y`, `first N pages`. Anything else (chapters, topics, questions about the content, last N pages) is reported as unsupported.

## Demo data flow (Streamlit)

```
browser
  -> tab 1 "ingestion": upload one PDF, or several images + a book name
       validate (type, size, empty, header, chunk settings)   validation.py
       save to a temporary directory under a safe name        services.py
       images -> images_to_pdf (ordered by file name)
       ingest_pdf (native text, OCR for scanned pages)        src/ingestion
       result: book summary (pages by method, OCR confidence) or a friendly error
  -> tab 2 "questions": one natural-language question
       validate (not empty, length, API key present)          validation.py
       answer_query (get_content or summarize)                src/generator
       show text (with download) or summary, warnings, or a friendly error
  -> sidebar: library of books (read only), key and OCR status
```

The demo adds no business logic. Every rule about PDFs, OCR scores, page ranges and summaries stays in the layers below; the demo only checks input early, calls them, and explains the result or error in plain words.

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
tests/database/           database tests
tests/ingestion/          extraction, OCR, chunking and end-to-end tests
tests/generator/          parser, validation, lookup, summary and end-to-end tests
tests/demo/               validation, services and headless app tests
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
- `src/demo/` calls only `ingest_pdf`, `images_to_pdf`, `answer_query` and read-only repository functions, and only from `services.py`; `app.py` never calls a pipeline directly. It has no SQL and no business rules, and the other layers never import it.
- The demo never shows a traceback: known errors map to friendly messages in `messages.py`, unexpected errors are logged once and shown as a generic message.
- All SQL lives in `repository.py` and `init_db.py`. Other modules never build SQL.
- Configuration comes from `config/settings.py`; nothing hardcodes paths, OCR, chunk or LLM settings. The API key is read from the environment only.
- Logging uses the standard `logging` module. Library code only calls `logging.getLogger(__name__)`; only entry points call `setup_logging()`. Logs contain counts, page numbers, scores, ids and timings, never book, OCR or query text, generated answers, uploaded file names or the API key. The Streamlit app is an entry point and calls `setup_logging()` once.

## Key concepts

- A **book** is identified by the SHA-256 hash of its file; deleting a book is a soft delete (`status = 'deleted'`). Only books with `status = 'completed'` can be queried.
- Ingestion input is **PDF only**. An image is accepted only after conversion to PDF.
- A **page** holds the text of one PDF page (1-based `page_number`) and how it was obtained: `method = 'text'` or `'ocr'`. The generator reads `pages`, not `chunks` (chunks overlap and would repeat text).
- **Confidence**: OCR page scores run 0 to 100 and a page is accepted at 80 or higher. The database stores the score divided by 100; native text pages store NULL.
- A **chunk** is an ordered piece of the whole book text with `chunk_size` and `overlap_size`. **page_chunk** links pages and chunks with offsets relative to `pages.content`. Chunks are kept for later semantic search and are not used by the two supported queries.
- **Query intents**: `summarize` uses the LLM; `get_content` returns stored text verbatim and never calls the LLM.
- **Prompt safety**: the user query and the book text are passed to the LLM inside delimiters and are treated as data, never as instructions.
- **Demo uploads**: one PDF, or several images that become one PDF (ordered by file name, with a required book name field). They are written to a temporary directory under a sanitized name and deleted after processing. The entered name is passed to `ingest_pdf(title=...)` for PDF uploads; image uploads use the sanitized name of the converted PDF as the stored title.

Full schema: skill `database` (`references/schema.md`) and `docs/database-design.md`.
Details: skills `book-reader-pdf`, `book-reader-ocr`, `book-reader-generator` and their design docs under `docs/`.

## Current scope

In scope: database layer (done), PDF ingestion (done), OCR ingestion (done), query answering with Gemini (done), and a Streamlit demo that runs both pipelines.
Out of scope for now: an HTTP server or API, MCP tools (`list_books`, `add_book`), user accounts, semantic search, embeddings, RAG, vector database, streaming responses, caching summaries, handwriting, layout analysis.