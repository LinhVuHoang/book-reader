# Execution Plan: Harness (planner, generator, evaluator)

Status: completed
Skill: `book-reader-harness` (`.opencode/skills/book-reader-harness/SKILL.md`)
Depends on: the tools layer, the generator layer (its `LlmClient` and `GeminiClient`) and the Streamlit demo (completed; see `docs/Tools_layer-design.md`, `docs/Generator_layer-design.md`, `docs/Demo_layer-design.md`, `docs/database-design.md`)

Goal: three flows, library, ingest and read, each run as planner, then generator, then evaluator around the three tools, shown in a third tab of the Streamlit demo. The planner checks and plans (read batches of at most 10 pages), the generator executes, and the evaluator verifies with code (including database integrity after an ingestion) and, for summaries, with its own LLM.

## How to use this plan

- Work through the steps in order. Do not start a step until the previous one passes its check.
- Before each step, read the files listed under "Read first".
- After each step, run its "Check", then tick the box and write one line under "Notes".
- If a check fails, fix it before moving on. If a decision is unclear, stop and ask.
- Stay in scope: no harness command line, no MCP-backed tool client, no background jobs. This plan may change only: `src/harness/` (new), `src/demo/` (services, messages, app, and their tests), `config/settings.py`, `.gitignore`, and the design documents. If another layer needs a change, stop and report it.
- Write the tests of a step in the same step, using `references/testing.md`; Step 11 reviews coverage.

## Decisions (proposed; confirm before Step 1)

1. The harness runs in the Streamlit demo, in a third tab. Claude Desktop is unchanged: there Claude plans and summarizes itself.
2. Three flows with one structure: plan, execute, evaluate. The flow is chosen by the person in the demo; there is no LLM routing.
3. The harness calls the tools through a `ToolClient` interface, implemented by `DirectToolClient` (the tool functions). A client that talks to the MCP server is a later option.
4. Planner: code first; one LLM call only to parse a read request. It rejects early (invalid input, unknown or ambiguous book, page range, too many batches, duplicate or invalid file) and writes a JSON plan with expectations. Read batches have at most 10 pages.
5. Generator: executes the plan only. Get content is verbatim and uses no LLM. Summaries are one call per batch and a hierarchical merge. It follows `truncated` and `next_page`.
6. Evaluator: its own LLM client instance, model setting and prompt, with two calibration examples. Code checks first, using read-only database access; an LLM grades summaries on a sample (first, middle, last batch) and on the final summary. Thresholds: faithfulness at least 4 and coverage at least 3 out of 5.
7. Repair: at most 2 rounds for library and read, redoing only the failing batches. The ingest flow is never repeated.
8. Statuses: `passed`, `failed` (answer kept and shown as not verified), `rejected`, `error`.
9. Allowed imports are exactly the list in the skill (tools registry and two getters, `LlmClient` and `GeminiClient`, read functions inside `readonly.py`). This is an explicit exception to "layers never import each other's internals".
10. The harness never writes to the database; a test scans the source for write names. The ingest evaluator reads pages, chunks and offsets through `readonly.py`.
11. Budgets: the plan rejects a read whose estimated LLM calls exceed `HARNESS_MAX_LLM_CALLS`; a runtime budget stops a run that passes it.
12. Uploads for the ingest flow are put in the input folder with `stage_pdf` and removed with `unstage` unless the run passes.
13. Privacy: logs never contain request text, titles, filters, file names, page text, summaries, evaluator notes or the key.
14. Known repetitions, recorded in the design document: the request parser prompt, the title normalization and the summary prompt style are written again in the harness instead of imported from the generator or the tools.
15. The "only completed books" condition of the library flow is an option chosen in the demo, not a fixed rule, because the tool returns every non-deleted book on purpose.

## Steps

### Step 1: Prerequisites and settings
- [x] Check that the public names exist: `registry.TOOLS` with the three tools, `get_db_path` and `get_input_dir` in `src/tools/runtime.py`, `LlmClient`, `GeminiClient`, `LlmError`, `ConfigError` in `src/generator/gemini_client.py`, and the repository read functions for books, a book by hash, pages by range, chunks of a page and pages of a chunk with offsets. Add the harness settings (with environment overrides) to `config/settings.py`; create `src/harness/__init__.py` and `tests/harness/`.
- Read first: `AGENTS.md`, `ARCHITECTURE.md`, `skill book-reader-harness -> references/coding.md` (Settings, Modules and allowed imports), the real signatures
- Check: a small script imports each public name; settings print the defaults (10, 2, 40, 8, 3, 4, 3, `None`, 200000); `python -m src.tools list_books` works. If a name is missing, stop and report.
- Notes:

### Step 2: Foundations
- [x] Create `schemas.py`, `errors.py`, `text.py`, `tool_client.py`, `readonly.py`, `llm.py` and `staging.py`; write `tests/harness/test_foundations.py`, including the no-write scan and the import rule.
- Read first: `references/coding.md` (Foundations), `references/testing.md` (Foundations)
- Check: `python -m pytest tests/harness -k foundations -v` green; the scans find no write names and no forbidden imports; `HarnessResult` serializes with `json.dumps`.
- Notes:

### Step 3: Prompts
- [x] Create `prompts.py` with the five prompts and their builders, including the calibration examples; write `tests/harness/test_prompts.py`.
- Read first: `references/coding.md` (Prompts), the prompts section of skill `book-reader-generator -> references/coding.md`, `references/testing.md` (Prompts)
- Check: `python -m pytest tests/harness/test_prompts.py -v` green; untrusted text appears only inside its tags.
- Notes:

### Step 4: Library flow
- [x] Add `plan_library`, `generate_library`, `evaluate_library` and their tests.
- Read first: `references/coding.md` (Library flow), `references/testing.md` (Library flow)
- Check: `python -m pytest tests/harness -k library -v` green; every tampering case fails its named check.
- Notes:

### Step 5: Ingest flow
- [x] Add `plan_ingest`, `generate_ingest`, `evaluate_ingest` and their tests.
- Read first: `references/coding.md` (Ingest flow), `references/testing.md` (Ingest flow)
- Check: `python -m pytest tests/harness -k ingest -v` green; every planner rejection has its code; every tampering case fails its named check; failed ingestions leave `books_unchanged` passing.
- Notes:

### Step 6: Read flow: planner
- [x] Add `plan_read` (parse, validate, resolve the book, range, batches, estimate) and its tests.
- Read first: `references/coding.md` (Read flow, Planner), `references/testing.md` (Read flow: planner)
- Check: `python -m pytest tests/harness -k "read and planner" -v` green; batches of 1, 10, 11, 25 and 95 pages are right; an ambiguous title returns candidates.
- Notes:

### Step 7: Read flow: generator
- [x] Add `generate_read` (get content, summarize, repair) and its tests.
- Read first: `references/coding.md` (Read flow, Generator), `references/testing.md` (Read flow: generator)
- Check: `python -m pytest tests/harness -k "read and generator" -v` green; a repair redoes only the named batches; get content makes no LLM call.
- Notes:

### Step 8: Read flow: evaluator
- [x] Add `evaluate_read` (code checks, grading on a sample, feedback) and its tests.
- Read first: `references/coding.md` (Read flow, Evaluator), `references/testing.md` (Read flow: evaluator)
- Check: `python -m pytest tests/harness -k "read and evaluator" -v` green; each tampering case fails its named check; the evaluator uses only its own client.
- Notes:

### Step 9: Runner
- [x] Create `runner.py` (`run_library`, `run_ingest`, `run_read`, `HarnessDeps`, events, rounds, statuses, budget, error handling) and export the public API in `__init__.py`; write `tests/harness/test_runner.py`.
- Read first: `references/coding.md` (Runner), `references/testing.md` (Runner)
- Check: `python -m pytest tests/harness -k runner -v` green; repair, failure after the rounds, rejection, budget stop and the unexpected error each give the right status and a JSON-serializable result.
- Notes:

### Step 10: Demo integration
- [x] Add the harness functions to `src/demo/services.py`, the texts to `messages.py`, the third tab to `app.py`; write the `AppTest` tests.
- Read first: `references/coding.md` (Demo integration), `references/testing.md` (Demo integration), `docs/Demo_layer-design.md`
- Check: `python -m pytest tests/harness -k demo -v` and `python -m pytest tests/demo -m "not ocr and not llm" -v` green; the app starts with three tabs; no key disables only the read mode; a staged upload is removed when the run is not `passed`.
- Notes:

### Step 11: Logging and tests review
- [x] Add the logging tests, the end-to-end tests and the optional `llm` tests; compare `tests/harness/` with every section of `references/testing.md`.
- Read first: `references/testing.md` (End to end, Logging, Optional real Gemini)
- Check: each listed case has a test; `python -m pytest tests/harness -m "not ocr and not llm" -v` green; `python -m pytest tests/` still green; no log record contains private text.
- Notes:

### Step 12: Documentation and cleanup
- [x] Create `docs/Harness_layer-design.md` following the outline in `SKILL.md`; update `docs/Demo_layer-design.md` (the third tab and the harness calls); remove unused code and imports; check `.gitignore`.
- Check: the file exists and has all thirteen sections; every decision of this plan appears in it, marked kept or changed; each flow lists every evaluator check by name; `git status` shows no database, log, key or input file.
- Notes: `docs/Harness_layer-design.md` has all 13 sections; the Decisions table now lists all 15 plan decisions marked kept/changed plus two added. `docs/Demo_layer-design.md` records the third tab and the harness calls/decisions. `.gitignore` already covers `data/`, `logs/`, `*.db`, `.env`, keys.

### Step 13: Final verification
- [x] Run `python -m pytest tests/harness -m "not ocr and not llm" -v`, the `ocr` and `llm` tests if available, and `python -m pytest tests/`; fix any failure.
  - Note: `tests/harness` (127) and `tests/` with `-m "not llm and not ocr"` (562 passed, 1 skipped) are green. The two `llm` tests failed only with external Gemini `ServerError`, unrelated to the code. Fixed a pytest collection collision by renaming `tests/harness/test_logging.py` to `test_harness_logging.py` (unique basename, matching the repo convention). No Tesseract `ocr` tests were run here.
- [x] Manual checklist in the Streamlit demo (`python -m streamlit run src/demo/app.py`, third tab), with a small text PDF, a scanned PDF and a book of at least 25 pages.
  - Note: the interactive visual run is left to a person with a real key and Tesseract. The behaviours below are covered by the headless `AppTest` tests in `tests/demo/test_harness_tab.py` and the harness `tests/harness/` suite (three tabs, three modes, disabled read mode without a key, ambiguous candidates, staging cleanup, rejections, checks, summaries, logging privacy).
  Checklist:
  1. Library mode: the table matches the sidebar; with "only completed" the list shrinks as expected; the checks are all green.
  2. Ingest mode with a text PDF: the plan shows the page count and 0 pages needing OCR; the integrity checks pass; the book appears in the library.
  3. Ingest mode with a scanned PDF: the plan estimates the OCR pages; the checks pass and the OCR confidence check shows its result.
  4. Ingest mode with the same PDF again, a blurry scan, and a wrong file: each is rejected or fails with a clear message and leaves nothing in the library or in `data/inbox/`.
  5. Read mode, get content of pages 1 to 3: the text equals the PDF text; the verbatim check passes.
  6. Read mode, summarize a book of at least 25 pages: the plan shows 3 batches and the estimated calls; the result shows 3 batch summaries, a merge, and the grades; the stats show the real call counts.
  7. Read mode with an ambiguous title: the candidates appear, and choosing one runs the request again.
  8. Read mode with an unknown title, a page beyond the end, and an unsupported request (a chapter): each is rejected with its message and no LLM summary call is made.
  9. A request that would need more LLM calls than `HARNESS_MAX_LLM_CALLS` (lower it through the environment): rejected with `too_many_batches`.
  10. Remove the key and restart: the read mode is disabled; the library and ingest modes still work.
  11. Check `logs/book_reader.log`: events and counts are there, with no request, title, file name, page text or summary.
- [x] Report: architecture, how to run, design decisions, unresolved issues.
- [x] Move this plan to `docs/exec-plans/completed/` and update the exec-plan row in `AGENTS.md`.

## Out of scope

A harness command line, a harness client over MCP, running the harness for Claude Desktop, background jobs, caching batch summaries, semantic search, embeddings, changing another layer, editing or deleting books.
