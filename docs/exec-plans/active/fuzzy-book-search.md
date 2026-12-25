# Execution Plan: Fuzzy book search (find a book from a description of its content)

Status: active
Created: 2026-12-25
Skill: `book-reader-search` (`.claude/skills/book-reader-search/SKILL.md`)
Depends on: the database, ingestion and generator layers and the Streamlit demo (completed; see `docs/database-design.md`, `docs/Generator_layer-design.md`, `docs/Demo_layer-design.md`)
Background: `FUZZY_BOOK_SEARCH.md` (the first proposal; where it differs from this plan, this plan wins)

Goal: a person who does not remember a book's title describes its content; the system returns the matching books from the library with a match level, reasons and evidence pages. New layer `src/search/`, a new table `book_profiles` (one row per book), full-text search with SQLite FTS5 over chunks and profiles (P1 + P2), and a fourth tab in the demo. Tools, MCP and harness come in a later plan, once this is stable.

## How to use this plan

- Work through the steps in order. Do not start a step until the previous one passes its check.
- Before each step, read the files listed under "Read first".
- After each step, run its "Check", tick the box and write one line under "Notes".
- **Who writes the code** (each step and sub-item is marked):
  - `[TỰ CODE]`: the person writes it by hand. The agent explains, answers questions and reviews when asked, but does not write this code unless asked.
  - `[AI HỖ TRỢ]`: the agent may write it; the person reviews.
  - `[TỰ LÀM]`: work only the person can do (writing evaluation cases, judging results).
- Write the tests of a step in the same step, using `references/testing.md`.
- Stay in scope: this plan may change only `src/search/` (new), `tests/search/` (new), the search parts of `src/database/init_db.py`, `src/database/repository.py` and `tests/database/`, `config/settings.py`, `src/demo/` (services, messages, app and their tests), and the documents. If another layer needs a change, stop and report it.

## Decisions (agreed in discussion on 2026-12-25)

1. New layer `src/search/` with two entry points: `search_books(description)` and `build_profiles(...)`. It is not a third intent of `answer_query`, so the generator does not change.
2. Content only: plot, events, characters, setting, themes, ideas, mood. Non-content details (cover, author, year, partial title) are dropped with the warning `non_content_ignored`; a description with no content is `unsupported_description`.
3. Search = P1 + P2: FTS5 over `chunks` and over `book_profiles`, fused by RRF, then one LLM call to judge the top 5 against evidence passages. Two LLM calls per search (one when nothing is found). No embeddings.
4. `book_profiles` is one row per book (`book_id` primary key, cascade on delete). Columns: `summary`, `themes`, `characters`, `setting`, `keywords`, `genre`, `mood`, `book_language`, `model`, `prompt_version`, `created_at`, `updated_at`. No `coverage` or `pages_used`.
5. `book_language` is the language of the book (`vi`, `en`, `other`, `mixed`). Bilingual keywords are a prompt rule: for a book that is not Vietnamese, keywords are given in the original language and in Vietnamese. The profile summary is in Vietnamese.
6. Profiles are built by a separate command, `python -m src.search.build_profiles`, not during ingestion. Method B: map-reduce over the whole book written in `src/search/` (the generator's summarizer is not imported); lists are merged in code, only the prose fields use one LLM reduce call.
7. `prompt_version` is kept as information. Profiles are regenerated only on request (`--book-id`, `--stale`), never automatically.
8. Overwriting a profile = delete then insert in one transaction (no `ON CONFLICT`); `created_at` is kept.
9. FTS tables are external-content tables kept in sync by triggers, so ingestion does not change. Existing chunks are indexed once, the first time `init_db` creates the FTS table.
10. `fts_match_expression()` (quoting every term) and the search queries live in `repository.py`, so a later tool can reuse them without importing `src/search/`.
11. Evidence (snippets and page numbers) always comes from the database. A book found only through its profile is marked `profile_only`.
12. Allowed imports of `src/search/`: `src.database.repository`, `LlmClient`/`GeminiClient` and their errors from `src.generator.gemini_client`, `config.settings`. Only `build_profiles` writes, and only `book_profiles`.
13. Stable = the full test suite green and, on at least 30 cases over at least 10 books, Hit@3 ≥ 80 %. Only then the later plan (tools, MCP, harness) starts. The thresholds may be changed by the person after the first evaluation.

Defaults to confirm before Step 4 (change here if needed): keep `genre` and `mood` (nullable); profile summary 150–300 words; `PROFILE_BATCH_CHARS = 100000`; RRF weights 1.0 / 1.0.

## Steps

### Step 1: Documents and rules `[AI HỖ TRỢ]`
- [x] Create the skill `book-reader-search` (`SKILL.md`, `references/coding.md`, `references/testing.md`); update `AGENTS.md`, `ARCHITECTURE.md`, skill `database` (`references/schema.md`) and `CHANGELOG.md`.
- Read first: `AGENTS.md`, `ARCHITECTURE.md`, `FUZZY_BOOK_SEARCH.md`
- Check: the documents agree with the Decisions above; no code changed.
- Notes: done on 2026-12-25.

### Step 2: Settings and package `[TỰ CODE]`
- [ ] Add the search settings to `config/settings.py`; create `src/search/__init__.py` and `tests/search/` with `conftest.py` (FakeLlm, test database).
- Read first: `references/coding.md` (Settings, Modules and allowed imports), `references/testing.md` (Test tools), `tests/generator/conftest.py`
- Check: `python -c "from config import settings; print(settings.SEARCH_MAX_CHARS, settings.PROFILE_BATCH_CHARS)"` prints `1000 100000`; `python -m pytest tests -m "not ocr and not llm"` still green.
- Notes:

### Step 3: Schemas, errors and pure helpers `[TỰ CODE]`
- [ ] `schemas.py`, `errors.py`, `text.py`, `validators.py` (`validate_description`, `clean_terms`), `batching.py`, `merging.py`, with their tests. Write the tests first.
- Read first: `references/coding.md` (Schemas and errors, Pure helpers), `src/generator/summarizer.py` (`_group_pages`), `src/generator/book_lookup.py` (`normalize_title`), `references/testing.md` (Pure helpers)
- Check: `python -m pytest tests/search -k "helpers or schemas or validators" -v` green.
- Notes:

### Step 4: Database `[TỰ CODE]`
- [ ] `init_db.py`: `book_profiles`, `chunks_fts`, `book_profiles_fts`, triggers, one-time rebuild. `repository.py`: dataclasses, `fts_match_expression`, `search_chunks`, `search_profiles`, `get_profile`, `list_profile_versions`, `save_profile`. Tests in `tests/database/test_search_tables.py`.
- Try FTS5 by hand first in `sqlite3` on a copy of the database (create the table, `rebuild`, `MATCH`, `bm25()`, `snippet()`).
- `[AI HỖ TRỢ]`: update `docs/database-design.md` (new tables, decisions 8 and 9 of this plan).
- Read first: skill `database` (`references/schema.md`), `references/coding.md` (Database), `references/testing.md` (Database), the SQLite FTS5 documentation (external content tables, triggers, `bm25`, `snippet`)
- Check: `python -m pytest tests/database -v` green; `python -m src.database.init_db` twice on a copy of `data/book_reader.db` works and the existing chunks are searchable.
- Notes:

### Step 5: Retriever `[TỰ CODE]`
- [ ] `retriever.py`: rankings per book, RRF, top N, evidence, `profile_only`; tests.
- Read first: `references/coding.md` (Retriever), `references/testing.md` (Retriever)
- Check: `python -m pytest tests/search -k retriever -v` green.
- Notes:

### Step 6: Prompts `[AI HỖ TRỢ]` with tests `[TỰ CODE]`
- [ ] `prompts.py`: expander, profile map, profile reduce, reranker, `PROFILE_PROMPT_VERSION = 1`. `[AI HỖ TRỢ]` writes the first version; the person reads every prompt and writes `tests/search/test_prompts.py` `[TỰ CODE]`.
- Read first: `references/coding.md` (Prompts), `src/generator/prompts.py` (style and tag escaping), `references/testing.md` (Prompts)
- Check: `python -m pytest tests/search/test_prompts.py -v` green.
- Notes:

### Step 7: Profiles `[TỰ CODE]`
- [ ] `profiles.py` (`generate_profile`, map-reduce), `build_profiles.py` (selection rules, report, command line); tests with FakeLlm.
- Read first: `references/coding.md` (Profiles), `references/testing.md` (Profiles)
- Check: `python -m pytest tests/search -k profile -m "not llm" -v` green; on a copy of the real database, `python -m src.search.build_profiles` profiles every completed book, a second run skips them all, `--book-id` regenerates one.
- Notes:

### Step 8: Expander, reranker, service, command line `[TỰ CODE]`
- [ ] `expander.py`, `reranker.py`, `service.py`, `__main__.py`; tests with FakeLlm, the layer-rule scan and the logging tests.
- `[AI HỖ TRỢ]`: tune the prompts with the real model when the `llm` tests or manual tries fail; record each change in Notes.
- Read first: `references/coding.md` (Expander and reranker, Service and response, Command lines, Logging), `src/generator/query_parser.py`, `src/generator/service.py`, `references/testing.md` (Expander and reranker, Service, Layer rules, Logging)
- Check: `python -m pytest tests/search -m "not llm" -v` green; `python -m pytest tests/search -m llm -v` green with a key; `python -m src.search "..."` gives sensible JSON for a content description, `unsupported_description` for "Sách bìa xanh mua năm 2020", `not_found` for an unrelated description.
- Notes:

### Step 9: Evaluation `[TỰ CODE]` and cases `[TỰ LÀM]`
- [ ] `evaluate.py` `[TỰ CODE]`. Ingest at least 10 varied books (some pairs on similar topics) and run `build_profiles`. Write at least 30 cases in `data/search_eval.json` across the five groups, ideally some written by another person `[TỰ LÀM]`.
- Read first: `references/coding.md` (Evaluation script)
- Check: `python -m src.search.evaluate data/search_eval.json` prints Hit@1, Hit@3, false `not_found` and false match per group. Record the first numbers in Notes. Below the threshold of decision 13: tune terms, weights or prompts, one change at a time, and record each result.
- Notes:

### Step 10: Demo tab `[TỰ CODE]`
- [ ] `services.search`, messages, the fourth tab "Tìm sách" with candidate cards and the suggested question; demo tests.
- Read first: skill `book-reader-demo`, `references/coding.md` (Demo tab), `src/demo/app.py` (`_render_questions_tab`), `references/testing.md` (Demo)
- Check: `python -m pytest tests/demo -m "not ocr and not llm"` green; in `python -m streamlit run src/demo/app.py` a real description finds the right book and shows its pages.
- Notes:

### Step 11: Review `[AI HỖ TRỢ]`
- [ ] Compare the tests with `references/testing.md` and list gaps; the person closes them `[TỰ CODE]`.
- Check: `python -m pytest tests -m "not ocr and not llm"` green; `python -m pytest tests/search -m llm` green.
- Notes:

### Step 12: Finish `[AI HỖ TRỢ]`
- [ ] Write `docs/Search_layer-design.md` (outline in the skill) with the evaluation numbers; update `ARCHITECTURE.md` and `AGENTS.md` if anything changed; `CHANGELOG.md`; move this plan to `docs/exec-plans/completed/` and update the plan rows in `AGENTS.md`.
- Check: every document matches the code; Decision 13 is met or the gap is recorded.
- Notes:

## Later plan (not in this one)

A `search_content` tool (FTS only, no LLM, reusing the repository functions) and its MCP wrapper; a harness `search` flow whose evaluator checks that every snippet exists verbatim on its pages; embeddings only if the evaluation shows the `paraphrase` group failing.
