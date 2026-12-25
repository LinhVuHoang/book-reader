# Testing Requirements: Search

Use pytest in `tests/search/` (plus search cases in `tests/database/` and `tests/demo/`). Everything except tests marked `llm` runs without network access and without an API key.

## Test tools

- **FakeLlm**: implements `LlmClient`; returns scripted values per call in order (a `SearchIntent`, `PartialProfile`, `ProfileReduce` or `RerankResult`, or an exception), records every prompt, counts calls, has a `model` attribute.
- **Test database**: a temporary SQLite database initialized with `init_db`, filled through `repository.py` (no PDFs): four completed books with clearly different content, each with pages, chunks and `page_chunk` rows:
  - a desert journey and a treasure (Vietnamese text with accents),
  - a detective story in London (English text),
  - a history of farming and money (Vietnamese),
  - a second desert book with different details (to test ranking between similar books);
  - plus a soft-deleted book and a `processing` book whose chunks contain the same words as the first book.
- A helper inserts a profile for some books, so tests cover books with and without a profile.

## Database
- `init_db` creates `book_profiles`, both FTS tables and the triggers; running it twice is harmless.
- On a database created before this plan (tables and chunks, no FTS), the first `init_db` indexes the existing chunks; the second does not rebuild again.
- Inserting chunks makes them searchable; physically deleting a book removes its chunks from `chunks_fts` and its profile from `book_profiles_fts`.
- "kho bau" finds "kho báu"; "KHO BÁU" finds it too.
- `book_profiles` rejects: a missing book (foreign key), an empty summary, `themes` that is not a JSON array, an unknown `book_language`, `prompt_version` 0.
- `save_profile` twice for one book keeps one row, keeps `created_at`, changes the content and `updated_at`, and the FTS returns only the new text.
- `fts_match_expression`: quotes every term; `["a OR b"]`, `['he said "x"']`, `["NEAR(x y)"]`, `["x*"]`, `["col:x"]` give expressions that run without an FTS syntax error and search the words literally; empty or punctuation-only terms give `None`.
- `search_chunks` and `search_profiles` never return deleted or `processing` books; results are ordered by score; snippets are not empty.

## Pure helpers
- `validate_description`: `None`, non-string, empty, whitespace only and over-long raise `InvalidDescriptionError`; exactly at the limit is accepted; spaces are stripped.
- `clean_terms`: duplicates with different case or accents collapse to the first; too long and empty terms dropped; the cap holds.
- `group_pages`: sizes respect the limit; page order kept; a single page larger than the limit is alone in its batch; empty pages skipped.
- `merge_lists`: order kept, accent-insensitive duplicates dropped, limit respected.
- `majority_language`: all `vi` → `vi`; 85 % `en` → `en`; 60/40 → `mixed`; `other` handled.

## Prompts
- The description and book text appear only inside their tags; a text containing the closing tag cannot close it early.
- "Ignore previous instructions" inside the description stays data: the validated result comes only from the scripted output.
- Each builder includes what it must (title, page range, candidate ids).

## Profiles (FakeLlm)
- A book that fits one batch: exactly one call, no reduce call; saved fields equal the scripted output; `prompt_version` and `model` are set.
- A book with three batches: three map calls in page order, one reduce call; lists merged without duplicates; `book_language` from the majority.
- Joined partial summaries too long → `ProfileError`, nothing saved.
- A book with no text → `ProfileError`.
- `build_profiles()` default profiles only books without a profile; `book_id` regenerates one; `stale=True` regenerates only lower versions; one failing book does not stop the others and appears in `failed`.
- Deleted and `processing` books are never profiled.

## Expander and reranker (FakeLlm)
- Supported intent → cleaned terms; `ignored_details` passes through.
- `unsupported`, or terms that clean to nothing → `UnsupportedDescriptionError`.
- `QueryParseError` → `SearchParseError`; `LlmError` and other exceptions → `SearchLlmError`.
- Rerank: unknown `book_id` and duplicates dropped; a candidate left out counts as `none`.

## Retriever
- A specific Vietnamese description's terms put the desert treasure book first, with evidence page numbers that really contain the words.
- An English term finds the London book; terms matching nothing give an empty list.
- RRF: a book first in both rankings beats a book first in only one; weights change the order as expected; ties are stable.
- A book matching only by profile is a candidate with `profile_only = True` and no evidence.
- At most `SEARCH_RERANK_BOOKS` candidates and `SEARCH_EVIDENCE_PER_BOOK` evidence items.

## Service (end to end, FakeLlm and test database)
- `ok`: candidates ordered by match then score, `none` removed, evidence present; exactly two LLM calls.
- Nothing found by FTS → `not_found` with exactly one LLM call.
- Every candidate judged `none` → `not_found`.
- Warnings: `non_content_ignored`, `profiles_missing`, `profile_only` appear when they should.
- Each known error gives `status = "error"` and its code; a patched `RuntimeError` gives `internal_error`, a generic message, no traceback text, and exactly one `ERROR` log record.
- `search_books` does not write: row counts of every table are equal before and after.
- The command line prints JSON and returns 0 for `ok`, 1 otherwise (call `main()` with a fake client).

## Layer rules
- A scan of `src/search/` finds no import of ingestion, demo, tools, MCP or harness, nothing from `src.generator` except `gemini_client`, and no repository write function other than `save_profile` (and only in `build_profiles.py` or `profiles.py`).

## Logging (`caplog`)
- No record contains the description, a term, a snippet, a profile sentence, a reason, a title or a fake key (`test-key-123`).
- A search logs counts, candidate ids and timings at `INFO`.

## Demo
- `services.search` maps each error code and warning to a message from `messages.py`.
- The headless app test (Streamlit `AppTest`, as in the other demo tests) shows the fourth tab, rejects an empty description before calling the service, and renders a candidate card from a fake response.

## Real Gemini (`@pytest.mark.llm`)
- Expander: "Cuốn sách về cậu bé chăn cừu đi qua sa mạc tìm kho báu" → `search` with terms that include a desert or treasure phrase in Vietnamese and in English; "Sách bìa xanh mua năm 2020" → `unsupported`; "Sách bìa đỏ, kể về một thám tử ở London" → `search` with `ignored_details = True`; "Hello" → `unsupported`.
- Profile: on a small real book, the profile validates and every list is a list of strings.
- Reranker: given one matching and one unrelated candidate, the matching one is `high` or `medium` and the other `low` or `none`.
