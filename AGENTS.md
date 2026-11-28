# book-reader

`book-reader` is a PDF book reading system that provides structured book content (pages and chunks) to AI agents. The MVP stores data in SQLite.

## Where to look

Read only the documents relevant to the current task.

| Task | Read |
|---|---|
| Overall design, module boundaries, data flow | `ARCHITECTURE.md` |
| Database schema, repository, tests | skill `database` (`.opencode/skills/database/SKILL.md`) |
| How the database layer was built, how to run it | `docs/database-design.md` |
| PDF ingestion without OCR: extract pages, chunk, save, logging | skill `book-reader-pdf` (`.opencode/skills/book-reader-pdf/SKILL.md`) |
| How the PDF ingestion layer was built, how to run it | `docs/PDF_layer-design.md` |
| OCR ingestion: scanned PDFs and images (converted to PDF), confidence check | skill `book-reader-ocr` (`.opencode/skills/book-reader-ocr/SKILL.md`) |
| How the OCR layer was built, how to run it | `docs/OCR_layer-design.md` |
| Answering user queries: parse the query with Gemini, find the book and pages, return the content or a summary | skill `book-reader-generator` (`.opencode/skills/book-reader-generator/SKILL.md`) |
| How the generator layer was built, how to run it (exists after the generator plan is done) | `docs/Generator_layer-design.md` |
| Other design decisions and rationale | `docs/design-docs/` |
| Current task and progress | `docs/exec-plans/active/` (none currently) |
| Finished plans (history only) | `docs/exec-plans/completed/` (database, PDF ingestion, OCR ingestion, query answering: `generator-layer.md`) |

## Rules

- Only read documents related to the current task; do not load everything.
- If documents conflict, the more specific one wins (a skill or design doc over this file).
- Keep layers separate: `src/database/` (SQLite only), `src/ingestion/` (PDF and OCR, writes through `repository.py`) and `src/generator/` (answers queries, only reads through `repository.py`, never writes). Layers never import each other's internals.
- Do not add dependencies beyond those required by a skill or the active plan.
- Stay within the current scope. Do not implement vector search, embeddings, RAG, MCP or an HTTP server until a plan in `docs/exec-plans/active/` says so.
- Ingestion accepts PDF files only. Images must first be converted to PDF (`images_to_pdf`); other formats are rejected.
- OCR pages need a confidence of at least 80 (scale 0 to 100). A lower score raises an error and nothing is saved to the database.
- Supported user queries are exactly two: summarize a book or page range, and return the content of a book or page range. Anything else is reported as unsupported, never guessed.
- Secrets: `GEMINI_API_KEY` comes only from the environment through `config/settings.py`. Never hardcode it, commit it, print it or log it.
- Do not hardcode paths, OCR, chunk or LLM settings; read them from `config/settings.py`.
- Use the `logging` module, never `print`. Never log book text, OCR text, user query text, generated answers or the API key (log counts, page numbers, scores, ids and timings only).
- `docs/exec-plans/active/` holds the plans in progress. Read the plan that matches the current task. If more than one matches or none does, ask which one to use.
- When working from an exec plan, follow its steps in order, tick completed steps, and add notes.
- When a plan is finished, move it to `docs/exec-plans/completed/` and update the exec-plan row in the table above.
- Record important design decisions in `docs/design-docs/`; database decisions go in `docs/database-design.md`, PDF ingestion decisions in `docs/PDF_layer-design.md`, OCR decisions in `docs/OCR_layer-design.md` and generator decisions in `docs/Generator_layer-design.md`.

## Commands

```
pytest tests/                                  # run all tests
pytest tests -m "not ocr and not llm"          # tests that need neither Tesseract nor a Gemini key
pytest tests/ingestion -m ocr                  # tests that run the real Tesseract engine
pytest tests/generator -m llm                  # tests that call the real Gemini API (needs GEMINI_API_KEY)
tesseract --list-langs                         # must list eng and vie
python -m src.database.init_db                 # initialize the database
python -m src.generator "Tóm tắt sách X trang 5 đến 10"   # ask one question from the command line
```