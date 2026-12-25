# book-reader

`book-reader` is a PDF book reading system that provides structured book content (pages and chunks) to AI agents. The MVP stores data in SQLite.

## Where to look

Read only the documents relevant to the current task.

| Task | Read |
|---|---|
| Overall design, module boundaries, data flow | `ARCHITECTURE.md` |
| Database schema, repository, tests | skill `database` (`.claude/skills/database/SKILL.md`) |
| How the database layer was built, how to run it | `docs/database-design.md` |
| PDF ingestion without OCR: extract pages, chunk, save, logging | skill `book-reader-pdf` (`.claude/skills/book-reader-pdf/SKILL.md`) |
| How the PDF ingestion layer was built, how to run it | `docs/PDF_layer-design.md` |
| OCR ingestion: scanned PDFs and images (converted to PDF), confidence check | skill `book-reader-ocr` (`.claude/skills/book-reader-ocr/SKILL.md`) |
| How the OCR layer was built, how to run it | `docs/OCR_layer-design.md` |
| Answering user queries: parse the query with Gemini, find the book and pages, return the content or a summary | skill `book-reader-generator` (`.claude/skills/book-reader-generator/SKILL.md`) |
| How the generator layer was built, how to run it | `docs/Generator_layer-design.md` |
| Streamlit demo: upload and ingest a PDF or images, ask questions (get text or summary), validation, errors, logging | skill `book-reader-demo` (`.claude/skills/book-reader-demo/SKILL.md`) |
| How the demo was built, how to run it | `docs/Demo_layer-design.md` |
| Agent tools `list_books`, `ingest_book`, `get_pages` (plain Python functions that a later MCP server will expose): contracts, errors, path safety, tests | skill `book-reader-tools` (`.claude/skills/book-reader-tools/SKILL.md`) |
| How the tools layer was built, how to run it | `docs/Tools_layer-design.md` |
| MCP server (`@mcp.tool()`, stdio, Claude Desktop): wrappers, logging rules for stdio, tests, config example | skill `book-reader-mcp` (`.claude/skills/book-reader-mcp/SKILL.md`) |
| How the MCP server was built, how to connect it | `docs/MCP_layer-design.md` |
| Harness (planner, generator, evaluator) around the three tools, shown in the Streamlit demo: flows, checks, budgets, tests | skill `book-reader-harness` (`.claude/skills/book-reader-harness/SKILL.md`) |
| How the harness was built, how to run it | `docs/Harness_layer-design.md` |
| Fuzzy book search: find a book from a description of its content (FTS5 over chunks and `book_profiles`, RRF, LLM reranking), `build_profiles`, the demo search tab, evaluation (planned, not in the code yet) | skill `book-reader-search` (`.claude/skills/book-reader-search/SKILL.md`) |
| How the search layer was built, how to run it | `docs/Search_layer-design.md` (written at the end of the plan) |
| Other design decisions and rationale | `docs/design-docs/` |
| Current task and progress | `docs/exec-plans/active/` (`fuzzy-book-search.md`) |
| Finished plans (history only) | `docs/exec-plans/completed/` (`mcp-server.md`, `harness.md`, `book-title-lookup.md`) |

## Rules

- Only read documents related to the current task; do not load everything.
- If documents conflict, the more specific one wins (a skill or design doc over this file).
- Keep layers separate: `src/database/` (SQLite only), `src/ingestion/` (PDF and OCR, writes through `repository.py`), `src/generator/` (answers queries, only reads through `repository.py`, never writes), `src/demo/` (Streamlit user interface), `src/tools/` (functions for AI agents), `src/mcp_server/` (MCP adapter), `src/harness/` (planner, generator and evaluator around the tools) and `src/search/` (find a book from a description of its content). Layers never import each other's internals.
- `src/demo/` is presentation only. It calls the public entry points `ingest_pdf`, `images_to_pdf`, `answer_query`, the harness entry points (`run_library`, `run_ingest`, `run_read`, `stage_pdf`, `unstage`) and `search_books`, plus read-only repository functions. It contains no business logic and no SQL, and it never changes the other layers.
- `src/tools/` holds the three agent tools (`list_books`, `ingest_book`, `get_pages`) as plain Python functions that return JSON-serializable dicts: `status` is `ok`, or `error` with an `error_code` and a `message`. Expected errors are returned, never raised. The tools read only through `repository.py`, write only by calling `ingest_pdf`, and import no internals of the generator or the demo. `ingest_book` reads files only inside the configured input folder. The MCP server only exposes them.
- `src/mcp_server/` is a thin adapter over `src/tools/`: it registers the three tools with `@mcp.tool()` and forwards each call, running the blocking tool function in a worker thread. It adds no logic, no SQL and no settings of its own. It runs over stdio for Claude Desktop only.
- In the MCP server process stdout belongs to the protocol: never use `print`, and never send logs to stdout. Logs go to stderr and to the log file, and a relative log path is resolved against the project root, not the current directory.
- `src/harness/` runs three flows (library, ingest, read) as planner, then generator, then evaluator, and is shown in the third tab of the demo. It may import only: `src.tools.registry` (the tool functions) and `get_db_path` and `get_input_dir` from `src.tools.runtime`; `LlmClient`, `GeminiClient` and their errors from `src.generator.gemini_client`; and read-only repository functions, only through `src/harness/readonly.py`. It never imports ingestion, demo or MCP code and never changes another layer.
- Harness roles stay separate: the planner decides and checks input before any expensive work, the generator only executes the plan, and the evaluator checks the result with its own LLM client, model setting and prompt. LLM output is data and is validated in code. Every run has a call budget and a limit on repair rounds. Ingestion is never repeated automatically.
- `src/search/` finds books from a description of their **content** only (plot, events, characters, setting, themes, ideas, mood); covers, authors, years and partial titles are not searched. It may import only `src.database.repository`, `LlmClient`, `GeminiClient` and their errors from `src.generator.gemini_client`, and `config.settings`. `search_books` only reads; only `build_profiles` writes, only the table `book_profiles`, through `repository.save_profile()`. Evidence (snippets, page numbers) comes from the database, never from LLM text, and `not_found` is a valid answer. FTS5 `MATCH` expressions are built only by `repository.fts_match_expression()` and passed as parameters. Tools, MCP and harness do not use it until a later plan says so.
- Do not add dependencies beyond those required by a skill or the active plan.
- Stay within the current scope. Full-text search (SQLite FTS5) and `book_profiles` are allowed for the search layer by `fuzzy-book-search.md`. Do not implement vector search, embeddings, RAG, an HTTP API or a remote (HTTP) MCP server until a plan in `docs/exec-plans/active/` says so.
- Ingestion accepts PDF files only. Images must first be converted to PDF (`images_to_pdf`); other formats are rejected.
- OCR pages need a confidence of at least 80 (scale 0 to 100). A lower score raises an error and nothing is saved to the database.
- Supported user queries in `answer_query` are exactly two: summarize a book or page range, and return the content of a book or page range. Anything else is reported as unsupported, never guessed. Finding a book from a description is a separate entry point (`search_books` in `src/search/`), not a third intent.
- Secrets: `GEMINI_API_KEY` comes only from the environment through `config/settings.py`. Never hardcode it, commit it, print it or log it.
- Demo safety: validate every upload and question before calling a pipeline; save uploads only in a temporary directory under a sanitized file name and delete it afterwards; never show a traceback in the user interface (show a friendly message and log the error once); run one ingestion at a time.
- Do not hardcode paths, OCR, chunk, LLM, demo, tools or harness settings; read them from `config/settings.py`.
- Use the `logging` module, never `print`. Never log book text, OCR text, user query text, generated answers, uploaded file names, tool arguments (file paths, titles, search filters), request text, evaluator feedback, search descriptions, search terms, snippets, profile text or the API key (log counts, page numbers, scores, ids and timings only).
- `docs/exec-plans/active/` holds the plans in progress. Read the plan that matches the current task. If more than one matches or none does, ask which one to use.
- When working from an exec plan, follow its steps in order, tick completed steps, and add notes.
- When a plan is finished, move it to `docs/exec-plans/completed/` and update the exec-plan row in the table above.
- Record important design decisions in `docs/design-docs/`; database decisions go in `docs/database-design.md`, PDF ingestion decisions in `docs/PDF_layer-design.md`, OCR decisions in `docs/OCR_layer-design.md`, generator decisions in `docs/Generator_layer-design.md`, demo decisions in `docs/Demo_layer-design.md`, tools decisions in `docs/Tools_layer-design.md`, MCP decisions in `docs/MCP_layer-design.md`, harness decisions in `docs/Harness_layer-design.md` and search decisions in `docs/Search_layer-design.md`.

## Commands

```
python -m pytest tests/                                  # run all tests
python -m pytest tests -m "not ocr and not llm"          # tests that need neither Tesseract nor a Gemini key
python -m pytest tests/demo -m "not ocr and not llm"     # demo tests (headless, with fakes)
python -m pytest tests/ingestion -m ocr                  # tests that run the real Tesseract engine
python -m pytest tests/generator -m llm                  # tests that call the real Gemini API (needs GEMINI_API_KEY)
python -m streamlit run src/demo/app.py                  # start the Streamlit demo (run from the project root)
python -m pytest tests/tools -m "not ocr"                 # tools tests (no Tesseract needed)
python -m src.tools list_books                           # try a tool from the command line (prints JSON)
python -m pytest tests/mcp_server                        # MCP server tests (in-memory client and a real stdio process)
python -m src.mcp_server                                 # start the MCP server on stdio (Claude Desktop starts it; it waits for a client)
mcp dev src/mcp_server/server.py:mcp                     # open the MCP Inspector on localhost to try the tools (needs mcp[cli], Node.js, uv; see the MCP skill)
python -m pytest tests/harness -m "not ocr and not llm"   # harness tests (fake tools data, fake LLMs, temporary database)
python -m pytest tests/harness -m llm                    # harness tests with the real Gemini API (needs GEMINI_API_KEY)
python -m src.generator "Tóm tắt sách X trang 5 đến 10"  # ask one question from the command line
python -m src.database.init_db                           # initialize the database
# search commands below: planned in fuzzy-book-search.md, not in the code yet
python -m pytest tests/search -m "not llm"                # search tests (fake LLM, temporary database)
python -m pytest tests/search -m llm                     # search tests with the real Gemini API (needs GEMINI_API_KEY)
python -m src.search.build_profiles                      # build missing book profiles (--book-id N to redo one, --stale for old prompt versions)
python -m src.search "cậu bé đi tìm kho báu ở sa mạc"    # find a book from a description of its content
python -m src.search.evaluate data/search_eval.json      # Hit@1 / Hit@3 on your own evaluation cases
tesseract --list-langs                                   # must list eng and vie
```