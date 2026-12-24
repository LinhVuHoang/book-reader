# Harness Layer Design

## 1. Overview and scope

The harness adds a quality loop around the three agent tools `list_books`, `ingest_book` and `get_pages`. It is used by the Streamlit demo, where a person picks a flow; it gives the three tools a planner that checks a request first, a generator that runs only the plan, and an evaluator that checks the result against the plan and the database. Claude Desktop does not use the harness: that client plans for itself through the MCP server.

Three flows exist:

- **library**: list the books, optionally filtered by title and by status `completed`.
- **ingest**: add one PDF from the input folder and check what was stored.
- **read**: get the text of, or summarize, a book by title and page range, in batches of at most 10 pages, with code checks, LLM grading and repair rounds for failing batches.

Out of scope: a harness command line, an MCP-backed tool client, background jobs, caching batch summaries and changing any other layer.

## 2. Architecture

Modules in `src/harness/`:

| Module | Role |
|---|---|
| `schemas.py` | Pydantic models shared by the stages and the demo (`HarnessResult`, plans, `GeneratorOutput`, `EvaluationReport`, `HarnessEvent`). |
| `errors.py` | `HarnessError(code, message, details)` and the coded subclasses that map to result codes. |
| `text.py` | `normalize_text` for accent-insensitive title matching. |
| `tool_client.py` | `ToolClient` protocol and `DirectToolClient`, which calls `registry.TOOLS[name].func(**arguments)` and counts calls. |
| `readonly.py` | `ReadOnlyRepo`, the only door to the repository, with read functions only. |
| `llm.py` | `CallBudget`, `BudgetedLlm`, `Llms` and `build_llms` (three separate Gemini clients). |
| `staging.py` | `stage_pdf` and `unstage` for demo uploads, writing only inside the input folder. |
| `prompts.py` | Parser, summary, merge, grade and final-grade prompts and their builders. |
| `planner.py` | `plan_library`, `plan_ingest`, `plan_read`. |
| `generator.py` | `generate_library`, `generate_ingest`, `generate_read`. |
| `evaluator.py` | `evaluate_library`, `evaluate_ingest`, `evaluate_read`. |
| `runner.py` | `run_library`, `run_ingest`, `run_read`, `HarnessDeps`, the event loop, rounds, statuses, budget and error mapping. |

Every flow is `plan -> execute -> evaluate`. The planner decides and rejects early, the generator executes the plan through the tools (and the LLM only for summaries), the evaluator judges with its own client. The evaluator never sees the generator prompts and uses its own model setting.

Allowed imports are limited to `src.tools.registry`, `get_db_path`/`get_input_dir` from `src.tools.runtime`, `LlmClient`/`GeminiClient` and their errors from `src.generator.gemini_client`, the repository read functions only inside `readonly.py`, and the standard library plus pydantic and PyMuPDF (the last only in `plan_ingest`). A test scans `src/harness/` for write function names and forbidden imports.

## 3. Configuration

All settings live in `config/settings.py` and are overridable by environment variables:

| Setting | Default | Meaning |
|---|---|---|
| `HARNESS_BATCH_PAGES` | 10 | Most pages in one read batch. |
| `HARNESS_MAX_ROUNDS` | 2 | Most plan/execute/evaluate rounds per run (rounds after the first are repairs). |
| `HARNESS_MAX_LLM_CALLS` | 40 | Call budget per run and the limit checked against the estimate. |
| `HARNESS_REDUCE_GROUP` | 8 | Most summaries merged in one call. |
| `HARNESS_EVAL_SAMPLE_BATCHES` | 3 | Most batches graded (first, middle, last). |
| `HARNESS_MIN_FAITHFULNESS` | 4 | Minimum faithfulness score (1 to 5). |
| `HARNESS_MIN_COVERAGE` | 3 | Minimum coverage score (1 to 5). |
| `HARNESS_EVALUATOR_MODEL` | `None` | Optional separate model for the evaluator; the default Gemini model when unset. |
| `HARNESS_CONTENT_MAX_CHARS` | 200000 | Size cap for `get_content`. |

The harness reuses `TOOLS_MAX_FILE_MB`, `TITLE_MAX_CHARS`, `OCR_MIN_CONFIDENCE`, `QUERY_MAX_CHARS` and `GEMINI_API_KEY`.

## 4. How to run

- Demo: `python -m streamlit run src/demo/app.py` from the project root, third tab "3. Harness".
- Tests: `python -m pytest tests/harness -m "not ocr and not llm" -q`.
- Optional real Gemini tests: `python -m pytest tests/harness -m llm`.
- Demo tests: `python -m pytest tests/demo -m "not ocr and not llm" -q`.

## 5. Flows

### Library

Plan: `flow`, `title_contains` (blank means none; more than 200 characters or not a string is `invalid_request`), `only_completed`.

Generator: one `list_books` call with the filter; when `only_completed` is set it keeps only `completed` books in code; a tool error stops with `tool_error`.

Evaluator checks: `tool_ok`, `count_matches`, `filter_respected`, `no_deleted_books`, `matches_database`, `ordered_by_id`. It is repairable once; the generator is run again unchanged.

### Ingest

Plan: `file_name`, `title`, `size_bytes`, `total_pages`, `estimated_ocr_pages`, `expectations`. The planner rejects a name with a separator or `..` (`path_not_allowed`), a non-PDF name (`invalid_format`), a missing file (`file_not_found`), an empty file (`empty_input`), a file above `TOOLS_MAX_FILE_MB` (`file_too_large`), a file without `%PDF-` (`invalid_format`), an unreadable/encrypted PDF (`pdf_unreadable`), a title over `TITLE_MAX_CHARS` (`invalid_title`) and a duplicate hash, deleted books included (`duplicate_book`). It reads the page count and the pages whose text is empty (needed OCR) with PyMuPDF.

Generator: records the book ids right before the call, then calls `ingest_book` exactly once. A tool error is returned as `ok=False` with the tool's code; it is never retried.

Success checks: `tool_ok`, `book_exists_completed`, `book_in_database`, `title_as_requested`, `page_count_matches`, `page_methods_valid`, `ocr_confidence_valid`, `report_matches_database`, `chunks_contiguous`, `chunk_offsets_valid`, `chunks_reconstruct`, `pages_fully_covered`.

Failure checks: `books_unchanged` (ids equal `books_before`) and `failure_is_clean` (no non-completed book of the planned file). The ingest flow is never repairable.

### Read

**Planner.** `plan_read(request, llm, tools, repo, book_id=None)` validates the request (`invalid_request`), parses it with the planner LLM into `ParsedRequest` (`parse_error`), rejects `unsupported` (`unsupported_request`), resolves the book (exact normalized match, then partial matches in both directions, as whole words ("tập 1" does not match "tập 10"); `book_not_found`, `ambiguous_book` with candidates), requires `completed` (`book_not_ready`), validates pages (`invalid_page_range`, `page_out_of_range` without clamping), splits into consecutive batches of at most `HARNESS_BATCH_PAGES`, estimates the LLM calls and rejects `too_many_batches` over `HARNESS_MAX_LLM_CALLS`. It writes `expectations` and a `language_hint`.

**Generator.** Reads each batch with `get_pages`, following `next_page` until the batch end is covered, and keeps page texts in memory. `get_content` returns `[Page N]` blocks capped by whole batches, with `truncated` and `next_page`; the first batch is always returned. `summarize` sends each batch to the summary LLM (empty pages are skipped and warned), then merges summaries in groups of at most `HARNESS_REDUCE_GROUP`, at most 3 levels. A repair round with `redo.batches_to_redo` reuses the untouched batches from `previous`; batch id `0` means merge only.

**Code checks.** `no_tool_errors`, `pages_exactly_once`, `truncation_consistent`; for `get_content`: `content_present`, `within_max_chars`, `verbatim_matches_database`; for `summarize`: `all_batches_done`, `summary_not_empty`, `summary_shorter_than_source` (skipped under 200 source characters), `citations_in_range` (no citation is a pass with a note).

**LLM grading (summarize only).** Up to `HARNESS_EVAL_SAMPLE_BATCHES` batches are sampled (first, middle, last) and graded with the evaluator client; with more than one batch the final text is graded against the partial summaries. A batch passes when faithfulness and coverage reach their thresholds, `outside_knowledge` is false and `language_ok` is true. The final grade passes when `faithful_to_parts` reaches the threshold, `language_ok` and `structure_ok`. Invalid grader output is retried once, then `evaluator_error`. Feedback lists the failing batches with the grader notes; a failed final grade alone sets `batches_to_redo=[0]`.

## 6. Result and statuses

`HarnessResult` fields: `flow`, `status`, `error_code`, `error_message`, `details`, `plan`, `generator`, `evaluation`, `rounds`, `answer`, `warnings`, `candidates`, `stats`, `events`. Everything is JSON-serializable; page texts are excluded from the serialized generator output.

Statuses:

- `passed`: the report passed.
- `failed`: the report still fails after the allowed rounds; the answer is kept with the warning "This answer is not verified."
- `rejected`: the planner stopped; the generator and evaluator did not run.
- `error`: a tool, LLM, budget, evaluator or unexpected error. An unforeseen ingest tool error (for example `low_confidence` or `no_text`) is `error` with the tool code in `details`; an unexpected exception is logged once with `logger.exception` and becomes `internal_error`.

## 7. Prompts and grading

- `PARSER_SYSTEM_PROMPT`: parse a request into `{intent, book_title, start_page, end_page, unsupported_reason}`; the request goes only inside `<user_request>`. Words such as "chương", "tập" or "phần" after the book name belong to `book_title`.
- `SUMMARY_SYSTEM_PROMPT`: summarize pages inside `<book_text>` with `[Page N]` markers and require citations `[pN]`; the language hint is passed separately.
- `MERGE_SYSTEM_PROMPT`: merge partial summaries inside `<partial_summaries>` into `<final_summary>`.
- `GRADE_SYSTEM_PROMPT`: grades `faithfulness`, `coverage`, `outside_knowledge`, `language_ok`, `notes` on a 1-to-5 scale, with two calibration examples. `language_ok` compares the summary with the plan's `language_hint` (the language of the request), not with the language of the book, because the generator writes in the language of the request.
- `FINAL_GRADE_SYSTEM_PROMPT`: grades `faithful_to_parts`, `language_ok`, `structure_ok`, `notes`.

User and book text is sanitized so a closing tag inside the data cannot end the block early; instructions inside the data are ignored by contract. The evaluator is calibrated in the prompt, not by trusting the LLM: every model output is validated as a pydantic model and the scores are checked in code.

## 8. Budgets and limits

`CallBudget` is shared by the three roles; `BudgetedLlm` spends one call per `generate_text`/`generate_json` and the call that would pass the limit raises `BudgetExceededError`. The planner estimates the cost of a summary up front and rejects `too_many_batches` when it is over the limit. The runner also caps repair rounds with `HARNESS_MAX_ROUNDS` and never repeats ingestion.

## 9. Safety and privacy

The harness never writes to the database; only `ingest_book` (through `ingest_pdf`) writes. Uploads are staged inside the input folder with `stage_pdf` and removed with `unstage` when a run does not pass. Logs never contain requests, titles, filters, file names, page text, summaries, evaluator notes or the API key; they contain stage names, counts, ids, check names, scores and timings. The demo never shows a traceback.

## 10. Decisions

Every decision of the plan is recorded here as kept or changed.

| # | Decision (plan) | Status | Reason | Alternatives |
|---|---|---|---|---|
| 1 | Harness runs in a third demo tab; Claude Desktop is unchanged | Kept | The demo is where a person picks a flow; Claude Desktop plans for itself. | Harness for Claude Desktop (rejected). |
| 2 | Three flows, one plan/execute/evaluate structure, no LLM routing | Kept | Same shape everywhere; the person chooses the flow. | LLM routing between flows (rejected). |
| 3 | Tools reached through a `ToolClient` interface; `DirectToolClient` calls the functions | Kept | A future MCP client can reuse the interface without touching the flows. | Call the registry directly in the generator (rejected). |
| 4 | Planner code first, one LLM call to parse a read request, reject early, batches of at most 10 pages | Kept | Cheap checks happen before any expensive work; `HARNESS_BATCH_PAGES` stays configurable. | One LLM for everything (rejected). |
| 5 | Generator executes only; verbatim content uses no LLM; summaries are per batch plus a hierarchical merge, following `truncated`/`next_page` | Kept | Keeps calls small and bounded; content stays exact. | Single giant call (rejected). |
| 6 | Evaluator with its own client, model setting and prompt, two calibration examples, code first, LLM grades a sample of batches and the final text | Kept | Independence from the generator and bounded cost. | Grade every batch (rejected). |
| 7 | At most 2 repair rounds for library and read, only failing batches; ingest never repeated | Kept | Saves calls and keeps good summaries; ingestion is non-idempotent. | Redo the whole read; auto-retry ingest (rejected). |
| 8 | Statuses `passed`, `failed` (answer kept, not verified), `rejected`, `error` | Kept | Honest results; an unverified answer is never shown as verified. | Only pass/fail (rejected). |
| 9 | Allowed imports are exactly the skill's list, an explicit cross-layer exception | Kept | The harness must read the tools, the LLM client and the repository reads. | Duplicate those layers (rejected). |
| 10 | Never writes to the database; a test scans the source; ingest evaluator reads through `readonly.py` | Kept | One read-only door enforces the rule. | Direct repository imports (rejected). |
| 11 | The plan rejects a read whose estimated calls exceed `HARNESS_MAX_LLM_CALLS`; a runtime budget stops a run that passes it | Kept | Cost is stopped before and during work. | Runtime budget only (rejected). |
| 12 | Ingest uploads are staged with `stage_pdf` and removed with `unstage` unless the run passes | Kept | Keeps the input folder clean and prevents overwrites. | Write directly to the input folder (rejected). |
| 13 | Logs never contain request text, titles, filters, file names, page text, summaries, evaluator notes or the key | Kept | Privacy carries over from the other layers. | Log summaries for debugging (rejected). |
| 14 | Known repetitions are written again (request parser prompt, title normalization, summary prompt style) and recorded here | Kept | Avoid importing another layer's internals; the repetition is documented below. | Import from generator/tools (rejected). |
| 15 | The "only completed" library filter is an option in the demo, not a fixed rule | Kept | `list_books` returns every non-deleted book on purpose. | Always filter to completed (rejected). |
| 16 | Volume words after the book name are part of the title; partial titles match in both directions as whole words | Added 2026-12-24 | Titles such as "... chương cuối" were rejected as chapter requests; same rules as the generator. | Send all library titles to the LLM (rejected, the prompt grows with the library). |
| — | `HarnessDeps` with lazy defaults | Added | Every dependency is replaceable in tests without a key or Tesseract. | Module globals (rejected). |
| — | `HARNESS_MAX_ROUNDS` counts total rounds in the loop | Changed (wording) | Matches the implemented loop limit; the reference can be read as repairs only. | Count repairs only (noted difference). |
| — | Ingest failure status follows the tool code | Noted | The planner cannot foresee `low_confidence`/`no_text`, so they are `error`. | Treat every tool error as `failed` (rejected). |

## 11. Test summary

`tests/harness/` covers foundations (text, tool client, read-only repo, budget, staging, import/no-write scan), prompts, planner rejections and book resolution, batches and call estimates, generator behavior (content cap, `next_page`, empty pages, merge levels, repairs, tool/LLM errors), evaluator code checks with raw-SQL database tampering, grading thresholds, sampling, retry, independence, runner statuses and events, logging privacy, end-to-end native/scanned/25-page flows and optional `llm` tests. Demo tests cover the third tab, the three modes, disabled read mode without a key, ambiguous candidates and staging cleanup.

## 12. Unresolved issues and limitations

- Summary grading by an LLM is not ground truth; the evaluator samples batches, so a bad unsampled batch can pass.
- The reduce merge stops after three levels, so an extremely long book keeps an intermediate summary as the final text.
- `HARNESS_MAX_ROUNDS` is interpreted as total rounds, while the wording in the reference can be read as repairs after the first.
- Duplicate detection uses the file hash, scanned with `ReadOnlyRepo`, because the repository has no hash lookup function.
- The harness repeats the tools' `normalize_text` and file validation rules; these are copied on purpose and noted here.
- Real ingestion is not retried automatically; a failed run must be started again by the person.
- The estimate for `summarize` is an upper bound of the planned calls and does not include a repair round.

## 13. Next steps

- Add a harness client over MCP for other front ends.
- Cache batch summaries for repeated reads.
- Add a progress view per batch in the demo using the existing events.
- Add richer calibration examples after collecting real grader runs.
