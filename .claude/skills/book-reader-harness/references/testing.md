# Testing Requirements: Harness

Use pytest in `tests/harness/`. All tests except those marked `ocr` or `llm` run without network access, without Tesseract and without an API key. Keep all existing tests passing.

## Test tools

- **Temporary database and input folder**: `get_db_path` and `get_input_dir` of `src/tools/runtime.py` patched to temporary locations, the database initialized with `init_db`.
- **Real tools on temporary data**: the harness calls the real tool functions through `DirectToolClient`, so the tests use real books. Fill the database with a helper that ingests generated PDFs through `ingest_book`, or writes rows directly through `repository.py` (to build books in other states: `processing`, deleted, with empty pages, with OCR pages).
- **Sample files** generated at test time with PyMuPDF into the input folder: a native PDF of 3 pages; a native PDF of 25 pages (known text per page, for batching); an image-only (scanned) PDF; a PDF with a blank page; a 0-byte `.pdf`; a PNG renamed to `.pdf`.
- **Fake LLMs**: one `FakeLlm` instance per role (planner, generator, evaluator), each with scripted outputs, a record of the prompts it received and a call counter. Because the roles have separate instances, a test can prove that the evaluator never used the generator's client.
- **Fake OCR engine** from the ingestion tests, injected through `get_ocr_engine`.
- A helper that **tampers with the database** with raw SQL in the test (the production code never writes): delete a page, change a chunk text, set an OCR confidence, break a chunk index.
- Every `HarnessResult` is passed through `json.dumps` in a shared helper.

## Foundations
- `normalize_text`: case, accents, `đ`, whitespace.
- `DirectToolClient`: calls the real function with the given arguments, counts calls, rejects an unknown tool name, passes a tool's error dict through unchanged, rejects a result that is not a dict with `status`.
- `ReadOnlyRepo` returns books, pages, chunks and their offsets; its module and `src/harness/` contain no write function names (scan the source text for `create_`, `insert_`, `update_`, `delete`, `commit`, `INSERT`, `UPDATE`, `DELETE`, `executescript`).
- The import rule: scan the imports of `src/harness/` and check that only the allowed modules appear (no ingestion, demo, MCP, Streamlit).
- `CallBudget` and `BudgetedLlm`: calls are counted across roles; the call that would pass the limit raises `BudgetExceededError`.
- `build_llms` creates three different client instances and gives the evaluator the configured model; a missing key raises `ConfigError` only when an LLM is needed.
- `stage_pdf`: sanitizes names (`../../x.pdf`, `C:\x\y.pdf`, odd characters, very long names), forces `.pdf`, never overwrites (adds `-2`), writes inside the input folder; `unstage` removes a staged file and ignores names with directory parts and files outside the folder.

## Prompts
- Each builder places user and book text only inside its tags; a text that contains a closing tag cannot end the block early; an instruction such as "ignore previous instructions" appears only inside the data tags.
- The summary prompt carries the `[Page N]` markers and the citation rule; a repair prompt adds a separate review notes block.
- The grading prompts contain the two calibration examples and ask for the documented JSON fields.

## Library flow
- Planner: a filter over 200 characters or not a string gives `invalid_request`; blank means no filter; no LLM call is made.
- Generator: calls `list_books` once; with `only_completed`, `processing` and `failed` books are removed; a tool error gives an error output.
- Evaluator: a correct result passes every check; tampering (a deleted book added to the output, a missing book, a wrong status, a book that does not match the filter, a wrong count, a wrong order) fails the matching check by name.
- A run through `run_library` passes and is JSON-serializable; no LLM instance is called.

## Ingest flow
- Planner rejections, each with its code and no generator run: a name with a separator or `..` (`path_not_allowed`), a non-PDF name, a missing file, a 0-byte file, a file above the patched size limit, a PNG renamed to `.pdf`, an unreadable PDF, a title over the limit, a duplicate (also when the existing book is soft-deleted).
- Planner estimate: a native PDF gives 0 pages needing OCR; the scanned PDF gives the number of image-only pages; the plan carries the page count and the expectations.
- Generator: `ingest_book` is called exactly once, also when it returns an error; the pre-call book ids are recorded; no retry.
- Evaluator after a native PDF and after a scanned PDF (fake OCR, score 92): every integrity check passes.
- Evaluator tampering, each failing its check by name: a deleted page (`page_count_matches`), a changed chunk text (`chunks_reconstruct`), an OCR confidence of 0.5 (`ocr_confidence_valid`), a skipped chunk index (`chunks_contiguous`), an offset beyond the page text (`chunk_offsets_valid`), a page slice that leaves part of a page uncovered (`pages_fully_covered`), a book left in `processing` (`book_exists_completed`), a changed title (`title_as_requested`), a count in the tool result that does not match the database (`report_matches_database`).
- Failure cases through the real tool: a low OCR score (79) and a PDF without text leave no rows, and `books_unchanged` passes; a partial book added by the test makes `books_unchanged` fail.
- The ingest flow never runs a repair round, even when the report fails.

## Read flow: planner (fake planner LLM)
- Parse cases (scripted parser output): whole book, one page, a range, `from X`, `up to Y`, `first N pages`, for both intents; the resolved range and the intent are right.
- Unsupported intent, a missing title, invalid pages (0, negative, start after end), an invalid or too long request, an unparseable LLM output: each gives its code.
- Book resolution through the real `list_books`: exact title, other case, no accents (`đ`), a partial title that matches one book; an exact match beats partial matches; a request longer than the only similar title finds it; "X tập 1" does not find "X tập 10"; two partial matches give `ambiguous_book` with candidates; an unknown title gives `book_not_found`; a deleted book is not found; a `processing` book gives `book_not_ready`; `book_id` skips the title lookup.
- Range: a page beyond `total_pages` gives `page_out_of_range` (no clamping); the last page alone is accepted.
- Batches: 1 page gives one batch; 10 pages one batch; 11 pages two; 25 pages three (10, 10, 5); 95 pages ten with the last of 5; batches are consecutive, without gaps or overlap, and cover the range exactly; `HARNESS_BATCH_PAGES` can be changed.
- Estimated LLM calls: check the formula with B = 1, 2, 8, 9 and 25 for `summarize` and 1 for `get_content`; an estimate above `HARNESS_MAX_LLM_CALLS` gives `too_many_batches`.
- The user request appears only inside the parser's data tags.

## Read flow: generator
- `get_content`: no call on the generator LLM; the text holds every page in order with `[Page N]` markers; each page text equals the stored text.
- Following `next_page`: with a small `TOOLS_MAX_CHARS`, a batch is still read completely and every page appears exactly once.
- Content cap: with a small `HARNESS_CONTENT_MAX_CHARS`, whole batches are returned, `truncated` is true and `next_page` is the first page left out; the first batch is always returned.
- `summarize`: one LLM call per batch; each prompt holds that batch's pages inside the data tags with page markers; empty pages are not sent and appear in the warnings; one batch gives the batch summary as the final text; several batches are merged in groups of at most `HARNESS_REDUCE_GROUP`, with extra levels when needed and at most 3.
- Repair round: with `redo` naming batch 2, only batch 2 is summarized again (the others are reused from `previous`), the evaluator's notes are in that prompt as review notes, and the merge is redone; batch id 0 redoes only the merge.
- A tool error stops with `tool_error`; an LLM error stops with `llm_error`; a budget overrun stops with `budget_exceeded`; the generator never calls the evaluator client.

## Read flow: evaluator
- Code checks on a correct run all pass. Each of these fails its check by name: a missing batch (`all_batches_done`), a repeated page and a missing page (`pages_exactly_once`), a tool error left in the output (`no_tool_errors`), wrong `truncated` or `next_page` (`truncation_consistent`), content that differs from the database in one character (`verbatim_matches_database`), an empty summary, a summary longer than its source, a citation `[p99]` outside the pages read or on an empty page (`citations_in_range`).
- LLM grading with a fake evaluator LLM: scores at the thresholds pass (faithfulness 4, coverage 3) and one below fails; `outside_knowledge` true fails; `language_ok` false fails; a failing final grade alone gives feedback with batch id 0.
- Sampling: with 3 or fewer batches all are graded; with 10 batches the first, middle and last are graded and the number of evaluator calls is the sample plus one.
- Independence: the evaluator calls only its own client; the planner and generator fakes record no evaluator prompt.
- Invalid grader JSON is retried once; a second failure gives `evaluator_error`.
- `get_content` runs make no evaluator LLM call.
- Feedback lists exactly the failing batches and carries the grader's notes.

## Runner
- All three flows pass end to end with real tools and fakes; each result has the plan, the generator output, the evaluation, the answer, stats and ordered events (`planner`, `generator`, `evaluator`).
- A rejected plan skips the generator and the evaluator and gives status `rejected` with its code; an ambiguous title returns candidates; running again with `book_id` works.
- Repair: the first evaluation fails for batch 2 and the second passes: status `passed`, one round, only batch 2 summarized again. The rounds stop at `HARNESS_MAX_ROUNDS`: status `failed`, the answer kept and a "not verified" warning.
- The ingest flow with a failing evaluation (tampered database) is `failed` with no repair round; a tool error such as `low_confidence` is `error` with the tool's code in `details`.
- Budget: a run whose calls pass `HARNESS_MAX_LLM_CALLS` stops with `budget_exceeded`.
- An unexpected exception (patch a function to raise) gives `error` with `internal_error`, no traceback in the result and exactly one `ERROR` log record.
- `run_*` never raises for the errors listed in `coding.md`.
- The harness leaves the database unchanged in the library and read flows (row counts before and after are equal), and the ingest flow changes it only through `ingest_book`.
- `on_event` receives the events in order.

## Demo integration (headless `AppTest`, services patched)
- The app starts with three tabs and no exception.
- Library mode: a result with books shows the table and the "passed" badge; a failed evaluation shows the failing checks.
- Ingest mode: uploading a valid PDF shows the plan (page count, estimated OCR pages), the execution, the integrity checks and the book summary; a wrong file type, an empty file, and a PNG renamed to `.pdf` show their messages and the service is not called; the staged file is removed when the run is not `passed` and kept when it passes; a second concurrent ingestion shows the busy message.
- Read mode: a get-content result shows the text and a download button; a summary result shows the summary, the batches and the grades; an `ambiguous_book` result shows a selector of candidates, and the button runs the request again with the chosen `book_id`; `rejected`, `failed` ("not verified" notice) and `error` show their messages; no key shows a warning and disables the read mode while the other two modes still work.
- Results stay visible after an unrelated rerun; the page never shows a traceback.

## End to end (real tools, real temporary database, fake LLMs)
- Ingest a native PDF through the harness, then read it with get content (text verbatim) and with summarize (scripted summaries and passing grades), then list the library: all `passed`.
- Ingest a scanned PDF with the fake OCR engine, then read its pages: the OCR pages appear with their method.
- A 25-page book summarized in 3 batches: 3 batch summaries, one merge, grades for the three batches and the final summary, total LLM calls equal the estimate.

## Logging (`caplog`)
- Each flow logs started, plan ready, evaluation finished and run finished at `INFO` with counts, ids, check names, scores and timings.
- A rejection and a failed evaluation log a `WARNING`; an unexpected exception logs exactly one `ERROR` with exception info.
- No record contains the request text, a title, a filter, a file name, page text, a summary, evaluator notes or the API key (use distinctive strings in the data and assert they never appear in `caplog.text`).

## Optional real Gemini (`@pytest.mark.llm`)
- The planner parses these requests correctly: summarize a whole book; get content of pages 20 to 25; summarize from page 50; "10 trang đầu"; an unsupported chapter request; a title that ends with "chương cuối".
- A summary of a three-page generated book passes the evaluator with the real model for both roles.

## Manual check
The checklist in the last step of the plan, done in the Streamlit demo.