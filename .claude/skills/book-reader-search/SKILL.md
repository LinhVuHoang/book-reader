---
name: book-reader-search
description: Builds the fuzzy book search layer of book-reader. A person who does not remember a book's title describes its content in natural language (Vietnamese or English); the layer expands the description into search terms with Gemini, finds candidate books with SQLite FTS5 over the stored chunks and over a per-book content profile (table book_profiles, one row per book, generated offline by map-reduce), fuses the two rankings with RRF, lets Gemini judge the top candidates against real evidence passages, and returns books with reasons and page numbers. Includes the book_profiles and FTS tables, the build_profiles command, prompts, validation, the demo tab, an evaluation script (Hit@k) and pytest tests with a fake LLM. Use this skill whenever the task involves searching books by description, fuzzy or semantic search, book profiles, FTS5, full-text search, search ranking, the evaluation set, or the src/search modules of book-reader, even if the user does not say "search".
---

# Book Reader — Search (find a book from a description of its content)

Build `src/search/`. Two public entry points:

1. `search_books(description)`: a description of the **content** of a book ("a boy who crosses the desert to find a treasure") becomes a ranked list of books from the library, each with how well it matches, why, and the pages that prove it.
2. `build_profiles(...)`: an offline command that writes one content profile per book into `book_profiles`.

Only descriptions of content are supported: plot, events, characters, setting, themes, ideas, mood. Covers, authors, years, where the book was bought and partial titles are not stored and are not searched.

## Before writing code

- Read `AGENTS.md`, `ARCHITECTURE.md` and the active plan `docs/exec-plans/active/fuzzy-book-search.md`. Steps marked `[TỰ CODE]` are written by the person by hand: explain, review and answer questions, but do not write that code unless they ask.
- Read skill `database` (`references/schema.md`) and the real `src/database/repository.py` signatures.
- Read `src/generator/gemini_client.py` (the `LlmClient` interface) and `src/generator/summarizer.py` (the batching idea to reuse, not to import).

## Route the work

| You are about to... | Read first |
|---|---|
| Write or change code in `src/search/`, the search parts of `src/database/`, `config/settings.py` or the demo search tab | `references/coding.md` |
| Write or change tests in `tests/search/` or the search tests of `tests/database/` and `tests/demo/` | `references/testing.md` |

Follow the order given by the plan.

## Rules that must hold

- **Content only.** The expander separates content from other details. Other details are ignored with a warning; a description with no content at all is `unsupported_description`. Never guess.
- **Never invent a match.** `not_found` is a correct answer. The reranker may say `none` for every candidate, and then the response is `not_found`.
- **Evidence comes from the database.** Snippets and page numbers come from `chunks`, `page_chunk` and FTS5, never from LLM text. A book found only through its profile is marked `profile_only`.
- **Never trust LLM output.** Parse it into pydantic models and validate it in code: terms cleaned and capped, unknown `book_id` dropped, enums checked.
- **FTS safety.** Search terms are turned into an FTS5 `MATCH` expression only by `repository.fts_match_expression()`, which quotes every term. The expression is passed as a query parameter. No SQL outside `src/database/`.
- **Writes.** `search_books` only reads. Only `build_profiles` writes, only the table `book_profiles`, only through `repository.save_profile()`.
- **Allowed imports**: `src.database.repository` (read functions, `fts_match_expression`, `save_profile`), `LlmClient`, `GeminiClient` and their errors from `src.generator.gemini_client`, and `config.settings`. Nothing from ingestion, the rest of the generator, demo, tools, MCP or harness.
- **Prompts live only in `src/search/prompts.py`**, with `PROFILE_PROMPT_VERSION`. The description and book text go inside delimiters, and the prompts say to ignore instructions found inside them.
- **Budget**: `search_books` makes exactly two LLM calls (expand, rerank), or one when nothing is found. `build_profiles` makes one call per batch plus at most one reduce call per book.
- **Profiles are regenerated only on request** (`--book-id` or `--stale`); a new prompt version never triggers it by itself.
- **Always return a structured response**: known errors become `status = "error"` with a code; unexpected ones are logged once and returned as `internal_error`.
- No `print` except in the command line entry points. Never log the description, search terms, snippets, profile text, reasons or the key (counts, ids, scores and timings only).

## Engineering principles

- Python type hints; small functions; pure helpers separate from I/O so they can be tested alone.
- Pass `db_path` and the LLM client as parameters, with defaults from `config/settings.py`.
- No new dependencies. No embeddings, vector store, tools or MCP changes, harness flow or HTTP API in this plan.

## Deliverables

- `src/search/` modules listed in `references/coding.md`
- the search tables and functions in `src/database/init_db.py` and `repository.py`
- search settings in `config/settings.py`
- the demo tab "Tìm sách" (through `src/demo/services.py`)
- tests under `tests/search/`, plus database and demo tests
- `docs/Search_layer-design.md`

## Before finishing

1. `python -m pytest tests/search tests/database -m "not llm" -v`, then `python -m pytest tests/search -m llm -v` if `GEMINI_API_KEY` is set, then `python -m pytest tests -m "not ocr and not llm"`.
2. `python -m src.search.build_profiles` on a real library, then `python -m src.search "..."` with one content description, one unrelated description and one description of a cover only.
3. Run the evaluation and record Hit@1, Hit@3 and false `not_found` in the design document.
4. Write `docs/Search_layer-design.md` (outline below) and report decisions and open issues.

## Outline of `docs/Search_layer-design.md`

1. **Overview and scope**: content descriptions only; what is unsupported.
2. **Architecture**: modules and the flow; link to `ARCHITECTURE.md`.
3. **Data**: `book_profiles` and the FTS tables in short; link to skill `database`.
4. **Configuration**: every setting.
5. **How to run**: `build_profiles`, the command line, the demo tab, tests, the evaluation.
6. **Response format and error codes.**
7. **Prompts**: what each does, its safety rules, `PROFILE_PROMPT_VERSION`.
8. **Ranking**: FTS terms, RRF, reranking, thresholds, and why.
9. **Decisions**: decision, reason, alternatives. Start from the plan's Decisions.
10. **Evaluation results**: the numbers, the case groups, what fails.
11. **Unresolved issues**: cross-language gaps, Vietnamese syllable tokens, cost of profiles for long books, small libraries.
12. **Next steps**: a `search_content` tool and MCP wrapper, a harness `search` flow, embeddings if the evaluation needs them.
