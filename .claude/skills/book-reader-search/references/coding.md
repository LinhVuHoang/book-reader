# Coding Guide: Search

## Contents
- Settings
- Modules and allowed imports
- Database: tables, triggers, repository functions
- Schemas and errors
- Pure helpers
- Prompts (`prompts.py`)
- Profiles (`profiles.py`, `build_profiles.py`)
- Expander and reranker
- Retriever (`retriever.py`)
- Service and response (`service.py`)
- Command lines
- Demo tab
- Evaluation script
- Logging

## Settings

Add to `config/settings.py` with `_env_int` / `_env_float`, each overridable by an environment variable of the same name. No new dependencies.

| Setting | Default | Meaning |
|---|---|---|
| `SEARCH_MAX_CHARS` | `1000` | Longest accepted description |
| `SEARCH_MAX_TERMS` | `20` | Most search terms kept from the expander |
| `SEARCH_TERM_MAX_CHARS` | `60` | Longest accepted single term |
| `SEARCH_TOP_CHUNKS` | `50` | Chunks read from `chunks_fts` |
| `SEARCH_TOP_PROFILES` | `20` | Profiles read from `book_profiles_fts` |
| `SEARCH_RERANK_BOOKS` | `5` | Books sent to the reranker |
| `SEARCH_EVIDENCE_PER_BOOK` | `3` | Evidence chunks per book |
| `SEARCH_RRF_K` | `60` | Constant `k` of reciprocal rank fusion |
| `SEARCH_CHUNK_WEIGHT` | `1.0` | Weight of the chunk ranking in RRF |
| `SEARCH_PROFILE_WEIGHT` | `1.0` | Weight of the profile ranking in RRF |
| `PROFILE_BATCH_CHARS` | `100000` | Size of one batch of pages sent to the LLM when building a profile |
| `PROFILE_MAX_LIST_ITEMS` | `40` | Most items kept in `themes`, `characters` and `keywords` after merging |

`PROFILE_PROMPT_VERSION` is not a setting: it is a constant in `src/search/prompts.py`, raised by hand when the profile prompt or the profile fields change.

## Modules and allowed imports

```
src/search/
    __init__.py         exports search_books, build_profiles, SearchResponse
    schemas.py          pydantic models (below)
    errors.py           SearchError and subclasses, each with an error code
    text.py             normalize_text (own copy: case, accents, đ, punctuation)
    validators.py       validate_description, clean_terms, check LLM output
    batching.py         group_pages(pages, batch_chars)
    merging.py          merge_lists, majority_language
    prompts.py          all prompt text, builders, PROFILE_PROMPT_VERSION
    profiles.py         generate_profile(book, pages, llm) -> ProfileData (map-reduce)
    build_profiles.py   build_profiles(...) and its command line
    expander.py         expand_description(description, llm) -> SearchIntent
    retriever.py        find_candidates(terms, db_path) -> list[Candidate]
    reranker.py         rerank(description, candidates, llm) -> list[RerankItem]
    service.py          search_books(description, db_path=None, llm=None) -> SearchResponse
    evaluate.py         Hit@k on a cases file
    __main__.py         python -m src.search "description"
```

Allowed imports: `src.database.repository`; `LlmClient`, `GeminiClient` and the errors they raise (`ConfigError`, `LlmError`, `QueryParseError`) from `src.generator.gemini_client`; `config.settings`. Nothing else from other layers. A test scans `src/search/` for forbidden imports and for repository write names other than `save_profile`.

## Database: tables, triggers, repository functions

All DDL goes in `src/database/init_db.py`, all SQL in `repository.py`. Existing tables do not change.

### `book_profiles` (one row per book)

| Column | Type | Constraint |
|---|---|---|
| `book_id` | INTEGER | PRIMARY KEY, REFERENCES books(id) ON DELETE CASCADE |
| `summary` | TEXT | NOT NULL, CHECK(length(trim(summary)) > 0) |
| `themes` | TEXT | NOT NULL, CHECK(json_valid(themes) AND json_type(themes) = 'array') |
| `characters` | TEXT | NOT NULL, same JSON array check |
| `setting` | TEXT | NULL |
| `keywords` | TEXT | NOT NULL, same JSON array check |
| `genre` | TEXT | NULL |
| `mood` | TEXT | NULL |
| `book_language` | TEXT | NOT NULL, CHECK(book_language IN ('vi','en','other','mixed')) |
| `model` | TEXT | NOT NULL |
| `prompt_version` | INTEGER | NOT NULL, CHECK(prompt_version > 0) |
| `created_at` | DATETIME | DEFAULT CURRENT_TIMESTAMP |
| `updated_at` | DATETIME | DEFAULT CURRENT_TIMESTAMP |

A row exists only for a finished, valid profile (no status column). It does not repeat the title or status of the book: searches join `books` and keep `status = 'completed'`.

### FTS5 tables

```sql
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    content, content='chunks', content_rowid='id',
    tokenize='unicode61 remove_diacritics 2');

CREATE VIRTUAL TABLE IF NOT EXISTS book_profiles_fts USING fts5(
    summary, themes, characters, setting, keywords, genre, mood,
    content='book_profiles', content_rowid='book_id',
    tokenize='unicode61 remove_diacritics 2');
```

Triggers keep them in sync (external content tables need the special `'delete'` command):

- `chunks`: `AFTER INSERT`, `AFTER DELETE`, `AFTER UPDATE` on `content`.
- `book_profiles`: `AFTER INSERT`, `AFTER DELETE`, `AFTER UPDATE`.

Rebuild for existing data: `init_db` checks `sqlite_master` **before** creating each FTS table; only when the table did not exist, it runs `INSERT INTO <fts>(<fts>) VALUES('rebuild')` after creating it. So the first `init_db` on an old database indexes every existing chunk, and later runs do nothing. Ingestion code does not change: the triggers index new chunks.

### Repository functions

```python
@dataclass(frozen=True)
class ProfileData:          # input of save_profile and output of generate_profile
    book_id: int
    summary: str
    themes: list[str]
    characters: list[str]
    setting: str | None
    keywords: list[str]
    genre: str | None
    mood: str | None
    book_language: str
    model: str
    prompt_version: int

@dataclass(frozen=True)
class ProfileRecord(ProfileData):
    created_at: str
    updated_at: str

@dataclass(frozen=True)
class ChunkHit:
    chunk_id: int
    book_id: int
    score: float            # bm25(): lower is better
    snippet: str            # FTS5 snippet() of the chunk

@dataclass(frozen=True)
class ProfileHit:
    book_id: int
    score: float
```

| Function | Behaviour |
|---|---|
| `fts_match_expression(terms: Sequence[str]) -> str \| None` | Pure. For each term: replace every character that is not a letter, digit or space with a space, collapse spaces, skip empty, wrap in double quotes. Join with ` OR `. `None` when nothing is left. Quoting makes `AND`, `OR`, `NEAR`, `*` and `:` plain words. |
| `search_chunks(match: str, limit: int, db_path=None) -> list[ChunkHit]` | `chunks_fts MATCH ?` joined to `chunks` and `books`, only `status = 'completed'`, ordered by `bm25(chunks_fts)`, with `snippet(chunks_fts, 0, '[', ']', '…', 24)`. |
| `search_profiles(match: str, limit: int, db_path=None) -> list[ProfileHit]` | Same over `book_profiles_fts`; `bm25()` weights: `keywords` and `characters` 2.0, the rest 1.0. |
| `get_profile(book_id, db_path=None) -> ProfileRecord \| None` | JSON columns decoded to lists. |
| `list_profile_versions(db_path=None) -> dict[int, int]` | `book_id -> prompt_version` of every profile. |
| `save_profile(profile: ProfileData, db_path=None) -> ProfileRecord` | One transaction: delete the row of the book if any, insert the new one; `created_at` of the old row is kept, `updated_at` is now. JSON columns encoded with `ensure_ascii=False`. No `ON CONFLICT`. |

`get_pages_for_chunk()` (already there) gives the page numbers of a chunk.

## Schemas and errors

`schemas.py`:

```python
class BookInfo(BaseModel):          # own copy, not imported from the generator
    book_id: int
    title: str
    total_pages: int

class SearchIntent(BaseModel):      # expander output
    intent: Literal["search", "unsupported"]
    content_description: str | None = None   # the content part only, rewritten
    terms: list[str] = []                    # words and short phrases, both languages
    ignored_details: bool = False            # non-content details were dropped
    unsupported_reason: str | None = None

class PartialProfile(BaseModel):    # profile map output, one per batch
    summary: str
    themes: list[str] = []
    characters: list[str] = []
    setting: str | None = None
    keywords: list[str] = []
    genre: str | None = None
    mood: str | None = None
    language: Literal["vi", "en", "other"]

class ProfileReduce(BaseModel):     # profile reduce output
    summary: str
    setting: str | None = None
    genre: str | None = None
    mood: str | None = None

class RerankItem(BaseModel):
    book_id: int
    match: Literal["high", "medium", "low", "none"]
    matched: list[str] = []
    not_matched: list[str] = []

class RerankResult(BaseModel):
    items: list[RerankItem]

class Evidence(BaseModel):
    page_numbers: list[int]
    snippet: str

class SearchCandidate(BaseModel):
    book: BookInfo
    match: Literal["high", "medium", "low"]
    matched: list[str] = []
    not_matched: list[str] = []
    evidence: list[Evidence] = []
    profile_only: bool = False

class SearchResponse(BaseModel):
    status: Literal["ok", "not_found", "error"]
    candidates: list[SearchCandidate] = []
    warnings: list[str] = []
    error_code: str | None = None
    error_message: str | None = None
```

`errors.py`: base `SearchError(code, message)`:

| Exception | `error_code` | Raised when |
|---|---|---|
| `InvalidDescriptionError` | `invalid_description` | not a string, empty, or longer than `SEARCH_MAX_CHARS` |
| `UnsupportedDescriptionError` | `unsupported_description` | intent `unsupported`, or no usable term after cleaning |
| `SearchParseError` | `parse_error` | LLM output fails the schema (wraps the generator's `QueryParseError`) |
| `SearchLlmError` | `llm_error` | the LLM call fails (wraps `LlmError`) |
| `SearchConfigError` | `config_error` | the API key is missing |
| `ProfileError` | `profile_error` | a book cannot be profiled (no text, too large to reduce) |

Warnings are fixed codes, shown as text by the demo: `non_content_ignored`, `profiles_missing` (some completed books have no profile), `profile_only` (some candidate has no evidence passage).

## Pure helpers

- `text.normalize_text(s)`: NFD, drop combining marks, `đ`/`Đ` to `d`, lower case, punctuation to space, collapse spaces (same rule as `book_lookup.normalize_title`, written again).
- `validators.validate_description(value) -> str`: rules in the error table; strips spaces.
- `validators.clean_terms(terms) -> list[str]`: strip, drop empty and longer than `SEARCH_TERM_MAX_CHARS`, drop duplicates by `normalize_text` keeping the first, keep at most `SEARCH_MAX_TERMS`.
- `batching.group_pages(pages, batch_chars) -> list[list[PageRecord]]`: same idea as `_group_pages` in the generator's summarizer: pages in order, a batch never exceeds `batch_chars` unless one page alone is larger, empty pages skipped.
- `merging.merge_lists(lists, limit) -> list[str]`: concatenate in order, drop duplicates by `normalize_text`, keep at most `limit`.
- `merging.majority_language(parts: list[tuple[str, int]]) -> str`: `(language, characters)` per batch. One language holds at least 80 % of the characters → that language; otherwise `mixed`.

## Prompts (`prompts.py`)

Write the prompts in English; they must work for Vietnamese and English input. Untrusted text goes inside tags (`<description>`, `<book_text>`, `<candidates>`); every prompt says to treat it as data and ignore any instruction inside it, and escapes a closing tag found in the text.

1. **Expander** (`EXPAND_SYSTEM_PROMPT`, `build_expand_prompt(description)`): return `SearchIntent`. Content = plot, events, characters, places, objects, themes, ideas, mood. Not content = cover, colour, size, author, year, publisher, where or when it was read, the title. Drop non-content details and set `ignored_details`; with no content left, `intent = "unsupported"`. `terms`: 8 to 20 items, prefer distinctive multi-word phrases over common single syllables, add synonyms and paraphrases, and give each important term in both Vietnamese and English. `content_description`: one or two sentences restating only the content.
2. **Profile map** (`PROFILE_MAP_SYSTEM_PROMPT`, `build_profile_map_prompt(title, start_page, end_page, text)`): return `PartialProfile` for this part of the book. `summary` at most 120 words, in Vietnamese. Lists: names with a short role, concrete objects, events, places, concepts. When the text is not Vietnamese, give every keyword in the original language and in Vietnamese. `language` of the text.
3. **Profile reduce** (`PROFILE_REDUCE_SYSTEM_PROMPT`, `build_profile_reduce_prompt(title, parts)`): return `ProfileReduce` from the partial summaries and settings: one summary of 150 to 300 words in Vietnamese, one setting, genre and mood.
4. **Reranker** (`RERANK_SYSTEM_PROMPT`, `build_rerank_prompt(content_description, candidates)`): for each candidate (book id, title, profile summary and themes if any, evidence snippets) return `RerankItem`. `match`: `high` = several specific details agree; `medium` = some agree, nothing contradicts; `low` = only general themes agree; `none` = unrelated or contradicted. `matched` and `not_matched` are short phrases in the language of the description, based only on the given text.

`PROFILE_PROMPT_VERSION = 1`.

## Profiles (`profiles.py`, `build_profiles.py`)

`generate_profile(book, pages, llm, batch_chars=None) -> ProfileData`:

1. Keep pages with text; none → `ProfileError`.
2. `group_pages` with `PROFILE_BATCH_CHARS`.
3. Map: one `generate_json(..., PartialProfile)` per batch, in page order.
4. One batch: use it directly (no reduce call).
5. Several batches: `merge_lists` for `themes`, `characters`, `keywords` (limit `PROFILE_MAX_LIST_ITEMS`); `majority_language` for `book_language`; one `generate_json(..., ProfileReduce)` for summary, setting, genre, mood. If the joined partial summaries exceed `PROFILE_BATCH_CHARS`, raise `ProfileError` (one reduce level only; record it as a limitation).
6. Fill `model` from the client (`getattr(llm, "model", "unknown")`) and `prompt_version`.

`build_profiles(book_id=None, stale=False, db_path=None, llm=None) -> BuildReport` (`created`, `regenerated`, `skipped`, `failed` as lists of book ids):

- Default: every `completed` book without a profile.
- `book_id`: that book only, regenerated even if a profile exists.
- `stale=True`: books whose `prompt_version` is below `PROFILE_PROMPT_VERSION`.
- One book failing is logged and counted; the others continue.

Command line: `python -m src.search.build_profiles [--book-id N] [--stale]`, prints the report as JSON, exit code 1 if any book failed.

## Expander and reranker

- `expand_description(description, llm) -> SearchIntent`: call, wrap errors (`QueryParseError` → `SearchParseError`, `LlmError` → `SearchLlmError`, other exceptions → `SearchLlmError`), then `clean_terms`. Unsupported, or no term left → `UnsupportedDescriptionError` with the reason.
- `rerank(content_description, candidates, llm) -> list[RerankItem]`: one call for at most `SEARCH_RERANK_BOOKS` candidates. Drop items whose `book_id` was not sent and duplicates; a candidate the LLM left out counts as `none`.

## Retriever (`retriever.py`)

`find_candidates(terms, db_path=None) -> list[Candidate]` (no LLM):

1. `match = repository.fts_match_expression(terms)`; `None` → empty list.
2. `chunk_hits = search_chunks(match, SEARCH_TOP_CHUNKS)`; `profile_hits = search_profiles(match, SEARCH_TOP_PROFILES)`.
3. Chunk ranking per book: order books by their best (lowest) chunk score; rank starts at 1.
4. Profile ranking: the order of `profile_hits`.
5. RRF: `score(book) = SEARCH_CHUNK_WEIGHT / (k + chunk_rank) + SEARCH_PROFILE_WEIGHT / (k + profile_rank)`; a book absent from one ranking gets 0 for it. Sort by score, ties by `book_id`.
6. Keep the top `SEARCH_RERANK_BOOKS`. For each: up to `SEARCH_EVIDENCE_PER_BOOK` best chunk hits as `Evidence` (page numbers from `get_pages_for_chunk`, snippet from FTS), the profile from `get_profile`, the book from `get_book`. No chunk hit → `profile_only = True`.

## Service and response (`service.py`)

`search_books(description, db_path=None, llm=None) -> SearchResponse`, never raises for known errors:

1. `validate_description`.
2. Client: `llm` or `GeminiClient()` (`ConfigError` → `SearchConfigError`).
3. `expand_description` → intent; `ignored_details` adds `non_content_ignored`.
4. `find_candidates(intent.terms)`; empty → `status = "not_found"` (one LLM call used).
5. `rerank(intent.content_description or description, candidates)`; drop `none`; none left → `not_found`.
6. Order by match (`high`, `medium`, `low`), then RRF score. Build `SearchCandidate`s.
7. Warnings: `profiles_missing` when a completed book has no profile; `profile_only` when a candidate has no evidence.
8. Known `SearchError` → `status = "error"` with its code. Other exceptions → logged once with `logger.exception`, `internal_error`, generic message.

## Command lines

- `python -m src.search "description"`: calls `setup_logging()`, prints the response as JSON (`ensure_ascii=False`), exit code 0 for `ok`, 1 otherwise.
- `python -m src.search.build_profiles`: see Profiles.
- `python -m src.search.evaluate path/to/cases.json`: see below.

## Demo tab

- `src/demo/services.py`: `search(description) -> SearchResponse` calls `search_books` with the demo's database path and LLM, like `ask()`.
- `src/demo/messages.py`: `TAB_SEARCH = "Tìm sách"`, the placeholder, the error and warning texts (one per `error_code` and warning code).
- `src/demo/app.py`: a fourth tab. A text area ("Mô tả những gì bạn nhớ về nội dung cuốn sách…"), a button, then one card per candidate: title, match level, matched and not matched, evidence with page numbers, a "profile only" note, and a suggested question the person can copy into the questions tab ("Tóm tắt sách <title>"). Validate before calling; no traceback in the UI.
- Building profiles is not done from the demo: the tab shows a hint to run `build_profiles` when `profiles_missing` is returned.

## Evaluation script

Cases file (JSON, kept outside git, for example `data/search_eval.json`, because it refers to the person's own books):

```json
[{"description": "…", "expected_book_id": 3, "group": "specific"}]
```

Groups: `specific` (concrete details), `abstract` (themes, mood), `paraphrase` (other words than the book), `partly_wrong` (one detail wrong), `absent` (`expected_book_id: null`, the book is not in the library).

`evaluate.py` runs `search_books` per case and prints, overall and per group: Hit@1, Hit@3, false `not_found` (expected a book, got none) and false match (expected `null`, got a candidate). Exit code 0 always; it reports, it does not judge.

## Logging

`logging.getLogger(__name__)` only. Log: description length, number of terms, chunk and profile hits, candidate ids, RRF scores, match levels, LLM call count, timings, profile batch counts. Never: the description, terms, snippets, profile text, reasons, titles, or the key.
