# Coding Guide: Harness

## Contents
- Roles and flows
- Settings
- Modules and allowed imports
- Foundations
- Prompts
- Library flow
- Ingest flow
- Read flow
- Runner
- Demo integration
- Logging

## Roles and flows

Every flow is `plan -> execute -> evaluate`. The plan, the generator output and the report are pydantic models that serialize to JSON.

- **Planner**: pure checks plus, for read requests only, one LLM call to parse the request. It never calls a tool that changes anything and never summarizes. It ends in a plan or a rejection with an error code.
- **Generator**: takes only the plan (and, for a repair round, the feedback and the previous output). It calls tools through the `ToolClient` and, for summaries, the LLM.
- **Evaluator**: takes the plan and the generator output. It checks by code first (with read-only access to the database), then for summaries asks the evaluator LLM. It returns a report: `passed`, a list of named checks, scores, and feedback (which batches to redo).

Statuses of a run: `passed`, `failed`, `rejected`, `error`.

## Settings

Add to `config/settings.py` (each overridable by an environment variable of the same name):

| Setting | Default | Meaning |
|---|---|---|
| `HARNESS_BATCH_PAGES` | `10` | Most pages in one read batch |
| `HARNESS_MAX_ROUNDS` | `2` | Most repair rounds after the first attempt |
| `HARNESS_MAX_LLM_CALLS` | `40` | Total LLM calls one run may make (all three roles) |
| `HARNESS_REDUCE_GROUP` | `8` | Most partial summaries merged in one call |
| `HARNESS_EVAL_SAMPLE_BATCHES` | `3` | Batches whose summaries the evaluator grades (first, middle, last) |
| `HARNESS_MIN_FAITHFULNESS` | `4` | Lowest accepted faithfulness score (1 to 5) |
| `HARNESS_MIN_COVERAGE` | `3` | Lowest accepted coverage score (1 to 5) |
| `HARNESS_EVALUATOR_MODEL` | `None` | Model for the evaluator; `None` means the same as `GEMINI_MODEL` |
| `HARNESS_CONTENT_MAX_CHARS` | `200000` | Most characters a get-content read returns |

The request length limit is the existing `QUERY_MAX_CHARS`; the title length limit is `TITLE_MAX_CHARS`; the OCR threshold is `OCR_MIN_CONFIDENCE`.

## Modules and allowed imports

```
src/harness/
    schemas.py  errors.py  text.py  tool_client.py  readonly.py  llm.py  staging.py
    prompts.py  planner.py  generator.py  evaluator.py  runner.py  __init__.py
```

Allowed imports from other layers, and nothing else:
- `src.tools.registry` (the tool functions and their specs) and `get_db_path`, `get_input_dir` from `src.tools.runtime`.
- `LlmClient`, `GeminiClient`, `LlmError`, `ConfigError` from `src.generator.gemini_client`. If these are not exposed with these names, stop and report.
- Repository read functions, only inside `readonly.py`.
- Third-party: `pydantic`, `fitz` (PyMuPDF, only in `plan_ingest`, to count pages), the standard library.

`__init__.py` exports the public API: `run_library`, `run_ingest`, `run_read`, `HarnessDeps`, `HarnessResult`, `stage_pdf`, `unstage`.

## Foundations

**`errors.py`**: `HarnessError(code, message, details=None)` and subclasses. Codes: `invalid_request`, `unsupported_request`, `parse_error`, `book_not_found`, `ambiguous_book` (details: candidates), `book_not_ready`, `invalid_page_range`, `page_out_of_range`, `too_many_batches`, the ingest pre-flight codes `file_not_found`, `path_not_allowed`, `invalid_format`, `empty_input`, `file_too_large`, `pdf_unreadable`, `duplicate_book`, `invalid_title`, then `tool_error` (details: the tool's `error_code`), `llm_error`, `config_error`, `budget_exceeded`, `evaluator_error`, `internal_error`. Messages are short English sentences without paths, text or secrets.

**`text.py`**: `normalize_text(text)`: Unicode NFD, drop combining marks, `đ` and `Đ` to `d`, lowercase, collapse whitespace, strip. This is an own copy of the tools' rule; note the repetition in the design document.

**`tool_client.py`**:
```python
class ToolClient(Protocol):
    calls: int
    def call(self, name: str, arguments: dict) -> dict: ...
```
`DirectToolClient` calls `registry.TOOLS[name].func(**arguments)`, counts calls, raises `ValueError` for an unknown name, and checks that the result is a dict with a `status`. It does not turn a tool's `status: "error"` into an exception: the generator reads it.

**`readonly.py`**: class `ReadOnlyRepo` with methods that wrap repository read functions only: `list_books(include_deleted)`, `get_book(book_id)`, `find_book_by_hash(sha256)`, `get_pages(book_id, start, end)`, `chunks_of_page(page_id)` (with offsets), `pages_of_chunk(chunk_id)` (with offsets). The database path comes from `get_db_path()` at call time. Check the real repository function names and return types first. If a needed read function does not exist, stop and report; do not write SQL.

**`llm.py`**:
- `CallBudget(limit)`: a counter shared by the three roles; `spend()` raises `BudgetExceededError` (`budget_exceeded`) when the limit would be passed.
- `BudgetedLlm(inner: LlmClient, budget)`: forwards `generate_text` and `generate_json`, spending one call each.
- `build_llms(budget)` creates the planner and generator clients with `GeminiClient()` and the evaluator client with `GeminiClient(model=settings.HARNESS_EVALUATOR_MODEL)` when set. Three separate instances. Creating a client without a key raises `ConfigError`; clients are built lazily, only when a flow needs an LLM.

**`staging.py`**:
- `stage_pdf(name: str, data: bytes) -> str`: take the base name only (no directory parts), sanitize it like the demo's `safe_stem` (letters, digits, space, `-`, `_`, `.`, `(`, `)`; other characters become `_`; trimmed; at most 100 characters; fallback `book`), force the `.pdf` suffix, never overwrite an existing file (add `-2`, `-3`, ...), write the bytes into `get_input_dir()`, and return the file name.
- `unstage(file_name)`: delete that file if it exists inside the input folder; ignore anything else (a name with a directory part does nothing).

**`schemas.py`** (pydantic; all JSON-serializable):
- `BookRef(book_id, title, total_pages, status)`, `Batch(batch_id, start_page, end_page)`.
- `LibraryPlan(flow="library", title_contains, only_completed)`.
- `IngestPlan(flow="ingest", file_name, title, size_bytes, total_pages, estimated_ocr_pages, expectations)`.
- `ReadPlan(flow="read", intent, book: BookRef, start_page, end_page, batches, expectations, estimated_llm_calls, language_hint)`; `expectations` holds fields such as `pages_total`, `each_page_once`, `verbatim`, `max_chars`.
- `GeneratorOutput(flow, ok, error_code, tool_calls, llm_calls, ...)` with flow-specific fields: library `books`; ingest `tool_result`, `books_before` (ids, taken right before the call); read `pages_read`, `batches` (id, pages, summary), `final_text`, `content`, `truncated`, `next_page`, `warnings`, and an in-memory `page_texts` that is excluded from serialization.
- `Check(name, passed, detail)`, `Grade` types, `Feedback(batches_to_redo, notes)`, `EvaluationReport(passed, checks, scores, feedback, repairable)`.
- `HarnessEvent(stage, round, message)` and `HarnessResult(flow, status, error_code, error_message, details, plan, generator, evaluation, rounds, answer, warnings, candidates, stats, events)`.

## Prompts (`prompts.py`)

All prompt text lives here, written in English, with builders that wrap untrusted text in delimiter tags and remove any delimiter tag found inside it first.

1. **Request parser** (`PARSER_SYSTEM_PROMPT`, builder `build_parser_prompt(request)`): output `ParsedRequest(intent, book_title, start_page, end_page, unsupported_reason)` with intents `summarize`, `get_content`, `unsupported`. Copy the rules and examples of the query parser prompt in skill `book-reader-generator` (`references/coding.md`, "Prompts"): the six page cases, `unsupported` for chapters, topics, questions about the content and last N pages, the title rules (words such as "chương", "tập", "phần" after the book name belong to the title), and the injection rule for `<user_request>` tags.
2. **Batch summary** (`SUMMARY_SYSTEM_PROMPT`, `build_summary_prompt(book_title, pages, language_hint, feedback=None)`): the text is inside `<book_text>` tags with `[Page N]` markers and is data. Summarize only what the text says, add no outside knowledge, write in the language of the request, and cite the pages that support each point as `[p12]`. If some pages are empty or came from OCR, say so briefly. If the text cannot be summarized, say that instead of inventing. When `feedback` is given (repair round), add it as a separate `<review_notes>` block that lists what to fix.
3. **Merge** (`MERGE_SYSTEM_PROMPT`, `build_merge_prompt(book_title, parts)`): the partial summaries with their page ranges are inside `<partial_summaries>` tags (data). Merge them into one summary of the whole range, keep the order and the `[pN]` citations, add nothing new.
4. **Evaluator batch grade** (`GRADE_SYSTEM_PROMPT`, `build_grade_prompt(source_pages, summary, language_hint)`): the source text and the summary are inside tags (data). Return `BatchGrade(faithfulness 1 to 5, coverage 1 to 5, outside_knowledge bool, language_ok bool, notes)`. Rules: be skeptical; give 5 for faithfulness only when every claim is supported by the source; set `outside_knowledge` when a claim is not in the source; `language_ok` is true when the summary is in the language of `language_hint` (the request), even when the source is in another language; `notes` are short and must not quote the source for more than a few words. Include two short fixed calibration examples (one summary that deserves 5 and 5, one with an invented claim that deserves faithfulness 2 and `outside_knowledge` true), written by you from these rules.
5. **Evaluator final grade** (`FINAL_GRADE_SYSTEM_PROMPT`, `build_final_grade_prompt(parts, final_summary)`): `FinalGrade(faithful_to_parts 1 to 5, language_ok bool, structure_ok bool, notes)`: the final summary must say nothing that is not in the partial summaries.

Each builder has a short, tested contract: the untrusted text appears only inside its tags.

## Library flow

`plan_library(title_contains, only_completed) -> LibraryPlan` (no LLM): `title_contains` must be `None` or a string of at most 200 characters (blank means none); else `invalid_request`.

`generate_library(plan, tools) -> GeneratorOutput`: call `list_books` with the filter; a tool error stops with `tool_error`. When `only_completed` is true, keep only books with status `completed` (in code).

`evaluate_library(plan, output, repo) -> EvaluationReport` (code only), checks: `tool_ok`; `count_matches` (the reported count equals the number of books); `filter_respected` (every title contains the filter after `normalize_text`; with `only_completed`, every status is `completed`); `no_deleted_books` (no returned id is a deleted book in the database); `matches_database` (the returned ids and statuses equal the database books that satisfy the same filter); `ordered_by_id`. A failed report is repairable once (the generator is run again).

## Ingest flow

`plan_ingest(file_name, title, tools_getters, repo) -> IngestPlan` (no LLM). Reject with the code in brackets:
1. `file_name` must be a plain name (equal to its own base name, no separators) ending in `.pdf` (`invalid_format`; a name with a separator or `..` is `path_not_allowed`).
2. The file must exist in `get_input_dir()` (`file_not_found`), be a regular file, not be empty (`empty_input`), not be larger than `TOOLS_MAX_FILE_MB` (`file_too_large`), and start with `%PDF-` (`invalid_format`).
3. `title` must be `None` or a string whose cleaned length is at most `TITLE_MAX_CHARS` (`invalid_title`).
4. Compute the SHA-256 of the file (read in blocks) and ask `repo.find_book_by_hash` (deleted books included): a match is `duplicate_book`.
5. Open the PDF with PyMuPDF: unreadable or encrypted is `pdf_unreadable`; count the pages and the pages whose text is empty after `strip()` (`estimated_ocr_pages`).
6. `expectations`: the total page count, the typed title if any, and the OCR threshold (`OCR_MIN_CONFIDENCE`).

`generate_ingest(plan, tools, repo)`: first take `books_before` (all book ids including deleted), then call `ingest_book(file_path=plan.file_name, title=plan.title)` exactly once. A tool error is not an exception: record it in the output (`ok` false, the tool's `error_code`). Never retry.

`evaluate_ingest(plan, output, repo) -> EvaluationReport` (code only, never repairable). After a successful ingestion, checks:
- `tool_ok`; `book_exists_completed` (the reported book exists with status `completed`);
- `title_as_requested` (when a title was typed, the stored title equals it after trimming and collapsing whitespace);
- `page_count_matches` (the stored pages are exactly numbers 1 to `total_pages`, and `total_pages` equals the page count in the plan);
- `page_methods_valid` (every method is `text` or `ocr`; text pages have no confidence);
- `ocr_confidence_valid` (every OCR page with text has a confidence between `OCR_MIN_CONFIDENCE / 100` and 1; an empty OCR page has none);
- `report_matches_database` (the tool's counts of text, OCR and empty pages, and its mean OCR confidence within 0.001, equal what the database holds);
- `chunks_contiguous` (chunk indexes are 0 to K-1 without gaps or repeats);
- `chunk_offsets_valid` (every offset is at least 0, end is not before start, end is not beyond the page text);
- `chunks_reconstruct` (for every chunk, joining its page slices in page order equals the chunk text);
- `pages_fully_covered` (the union of the slices of every non-empty page covers the whole page text).
After a failed ingestion, checks: `books_unchanged` (the set of book ids equals `books_before`, so no partial book was left) and `failure_is_clean` (no book of the planned file exists with a status other than `completed`).

## Read flow

### Planner: `plan_read(request, llm, tools, repo, book_id=None) -> ReadPlan`

1. Validate the request: a string, not blank, at most `QUERY_MAX_CHARS` (`invalid_request`).
2. Parse with the LLM into `ParsedRequest`. A bad output is `parse_error`; intent `unsupported` is `unsupported_request` with the reason. A missing title (when `book_id` is not given) is `unsupported_request` asking which book.
3. Validate the pages: `None` or integers of at least 1, start not after end (`invalid_page_range`).
4. Resolve the book: with `book_id`, use `get_book` from the repository. Otherwise call the tool `list_books` with the parsed title as filter, then: an exact match after `normalize_text` wins; else the books whose title contains the text or is contained in it (the second case read through `readonly.py`), compared as whole words ("tập 1" does not match "tập 10"). None is `book_not_found`; several is `ambiguous_book` with up to 10 candidates (so the demo can ask the person to choose and run again with `book_id`); one continues.
5. The book must be `completed` (`book_not_ready`).
6. Resolve the range: `start = start_page or 1`, `end = end_page or total_pages`; beyond `total_pages` is `page_out_of_range`; never clamp.
7. Split the range into consecutive batches of at most `HARNESS_BATCH_PAGES` pages, without overlap or gaps (95 pages give ten batches, the last with 5).
8. Estimate the LLM calls: for `get_content` it is 1 (the parse). For `summarize` it is 1 (parse) + B (one per batch) + the merge calls + the grading calls, where the merge calls are 0 for B = 1 and otherwise the sum of `ceil(n / HARNESS_REDUCE_GROUP)` for n = B, then the number of groups, and so on until one is left (at most 3 levels), and the grading calls are `min(B, HARNESS_EVAL_SAMPLE_BATCHES)` + (1 when B > 1). If the estimate is above `HARNESS_MAX_LLM_CALLS`, reject with `too_many_batches` and a message that asks for fewer pages.
9. `expectations`: `pages_total`, `each_page_once` true, `verbatim` true for `get_content`, `max_chars` (`HARNESS_CONTENT_MAX_CHARS`) for `get_content`.
10. `language_hint`: the language of the request, taken from the parsed output or by a simple rule (Vietnamese when it has Vietnamese letters, else English).

### Generator: `generate_read(plan, tools, llm, previous=None, redo=None) -> GeneratorOutput`

- For each batch (or only the batches in `redo.batches_to_redo`, reusing the rest of `previous`): call `get_pages(book_id=..., start_page=..., end_page=...)`; while the result has `truncated`, call again from `next_page` until the batch end is covered. A tool error stops the run with `tool_error`. Record the pages read and keep their texts in memory.
- `get_content`: no LLM call. Join the pages in order, each preceded by `[Page N]`. Stop adding batches when the text would pass `HARNESS_CONTENT_MAX_CHARS` (always keep at least the first batch); then set `truncated` and `next_page`.
- `summarize`: skip empty pages (add a warning with their numbers), then one LLM call per batch with `SUMMARY_SYSTEM_PROMPT`. In a repair round, pass the evaluator's notes for that batch as `feedback`. Then merge: with one batch the batch summary is the final text; with several, merge groups of at most `HARNESS_REDUCE_GROUP` partial summaries with `MERGE_SYSTEM_PROMPT`, repeat until one is left (at most 3 levels), and always redo the merge when any batch changed.
- Count `tool_calls` and `llm_calls`. An LLM failure or an exhausted budget stops with `llm_error` or `budget_exceeded`.

### Evaluator: `evaluate_read(plan, output, repo, llm) -> EvaluationReport`

Code checks (always):
- `all_batches_done`: every planned batch has a result (or, when truncated, the batches before `next_page`);
- `pages_exactly_once`: the pages read equal the expected pages exactly once, in order (a prefix when truncated);
- `no_tool_errors`;
- `truncation_consistent`: `truncated` is true exactly when pages of the plan were left out, and `next_page` is the first one left out;
- for `get_content`: `verbatim_matches_database`: the returned text for every page equals the stored page text read through `repo`;
- for `summarize`: `summary_not_empty`; `summary_shorter_than_source` (skipped when the source is under 200 characters); `citations_in_range`: every `[pN]` in the batch and final summaries is a page that was read and has text (no citation at all is a pass with a note).

LLM grading (`summarize` only), with the evaluator's own client:
- Pick up to `HARNESS_EVAL_SAMPLE_BATCHES` batches: the first, the middle and the last (all of them when there are fewer). For each, one call with `GRADE_SYSTEM_PROMPT` and the source pages of that batch.
- With more than one batch, one call with `FINAL_GRADE_SYSTEM_PROMPT` on the partial summaries and the final text.
- A batch passes when `faithfulness >= HARNESS_MIN_FAITHFULNESS`, `coverage >= HARNESS_MIN_COVERAGE`, `outside_knowledge` is false and `language_ok` is true. The final grade passes when `faithful_to_parts >= HARNESS_MIN_FAITHFULNESS`, `language_ok` and `structure_ok`.
- Invalid grader output: retry the call once, then fail with `evaluator_error`.

The report passes when every code check and every grade passes. Feedback: `batches_to_redo` lists the failing batches (a failed final grade alone makes the generator redo only the merge: use batch id `0` for "merge") and `notes` the grader's notes per batch. A report is repairable unless the failure is a tool error, a budget error or an evaluator error.

## Runner

```python
def run_library(title_contains=None, only_completed=False, *, deps=None, on_event=None) -> HarnessResult
def run_ingest(file_name, title=None, *, deps=None, on_event=None) -> HarnessResult
def run_read(request, *, book_id=None, deps=None, on_event=None) -> HarnessResult
```

`HarnessDeps(tools, repo, planner_llm, generator_llm, evaluator_llm, budget)`: every field optional; the defaults are built lazily (`DirectToolClient`, `ReadOnlyRepo`, `build_llms`).

Each run:
1. Emit an event for each stage (`planner`, `generator`, `evaluator`) and each round; call `on_event(event)` when given (the demo uses it to update its progress display). Events carry a stage and a short fixed message, never text from the user or a book.
2. Planner: a `HarnessError` becomes a `rejected` result (code, message, candidates when ambiguous); the generator and evaluator do not run.
3. Generator, then evaluator. While the report is not passed, is repairable, the flow allows repair (library and read, not ingest), and fewer than `HARNESS_MAX_ROUNDS` rounds were used, run the generator again with the feedback (only the failing batches) and evaluate again.
4. Status: `passed` when the report passes; `failed` when it still does not after the rounds (keep the answer, add a warning that it is not verified); `error` when the generator or the evaluator ends with a tool, LLM, budget or evaluator error; `rejected` as above. A failed or erroring ingestion is `failed` or `error` according to the tool's error: a tool error that the planner could not foresee (for example `low_confidence` or `no_text`) is `error` with its code in `details`.
5. `answer`: library `{books}`; ingest `{book, pages, mean_ocr_confidence}`; read `{intent, book, start_page, end_page, content or summary, truncated, next_page}`.
6. `stats`: `tool_calls`, `llm_calls`, `rounds`, `seconds`.
7. Any other exception is logged once with `logger.exception` and becomes an `error` result with `internal_error` and a generic message. `run_*` never raises for the errors above.

## Demo integration

- `src/demo/services.py` gets `harness_library`, `harness_ingest(item, title)` and `harness_read(request, book_id)`, each calling the matching `run_*` with `deps=get_harness_deps()` (a getter that returns `None` by default and that tests replace) and `on_event` from the caller. `harness_ingest` validates the upload as in tab 1, calls `stage_pdf`, runs the flow with the staged name, and calls `unstage` when the result is not `passed`. It uses the demo's ingestion lock; a second concurrent ingestion returns the `busy` message.
- `messages.py` gets the Vietnamese texts: the harness labels, the names of the stages, the check names, the four statuses ("Đã kiểm chứng", "Chưa đạt kiểm chứng", "Bị từ chối", "Lỗi"), and `message_for_harness(error_code, details)` for every code of `errors.py` (unknown codes get a generic text).
- `app.py` gets a third tab, "3. Harness":
  - A mode selector with three choices (library, ingest, read). Library: a title filter and a checkbox "only completed books". Ingest: a PDF uploader and an optional title. Read: a text area for the request (with example requests for get content and summarize) and, after an `ambiguous_book` result, a selector of the candidates and a button that runs the request again with the chosen `book_id`. The read mode is disabled with a warning when `GEMINI_API_KEY` is missing; the other two modes still work.
  - A run shows its progress with `st.status`, updated from `on_event`.
  - The result is kept in `st.session_state` and shows: a status badge; an expander "Planner" with the plan JSON (and the batches); an expander "Generator" with counts (tool calls, LLM calls, pages read, rounds) and warnings; an expander "Evaluator" with a table of the checks (name, passed, detail) and the scores; then the answer (a table of books, an ingestion summary, the text with a download button, or the summary). A `failed` run shows its answer under a clear "not verified" notice.
  - `rejected` and `error` show the mapped message; an ambiguous title shows the candidates.
- The demo still never shows a traceback.

## Logging

Use `logging.getLogger(__name__)`; the harness never calls `setup_logging()`.
- `INFO`: flow started (`flow`, `intent`), plan ready (`batches`, `estimated_llm_calls`), round started (`round`), evaluation finished (`passed`, names of the failed checks, scores), run finished (`status`, `error_code`, `tool_calls`, `llm_calls`, `rounds`, `seconds`).
- `DEBUG`: per batch progress (batch id, pages, characters), LLM call timings.
- `WARNING`: a rejection (`error_code`), a failed evaluation, a budget stop.
- `ERROR`: `logger.exception` once for an unexpected exception.
- Never log the request, titles, filters, file names, page text, summaries, evaluator notes or the API key.