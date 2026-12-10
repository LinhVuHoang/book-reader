---
name: book-reader-harness
description: Builds the harness of the book-reader project, a planner, a generator and an evaluator around the three tools list_books, ingest_book and get_pages, shown in a third tab of the Streamlit demo. Three flows - library (list books), ingest (add a PDF, then check database integrity) and read (get the text or a summary of a book by title and pages, in batches of at most 10 pages, with code checks and LLM grading and repair rounds for the failing batches). Covers plan JSON with expectations, a ToolClient interface, a read-only repository door, call budgets, an independent evaluator with calibration examples, upload staging, demo integration, privacy rules for logs, and pytest tests with fake tools data and fake LLMs. Use this skill whenever the task involves a planner, evaluator, harness, verifying ingestion or summaries, batching pages, repair rounds, or the src/harness modules, even if the user does not say "harness skill".
---

# Book Reader — Harness (planner, generator, evaluator)

Build `src/harness/`: a quality loop around the three tools, shown in the Streamlit demo. Every flow has three separate stages:

| Stage | Job |
|---|---|
| Planner | Check the request first, reject early, and write a plan as JSON with expectations |
| Generator | Execute the plan through the tools (and the LLM for summaries); nothing else |
| Evaluator | Judge the result against the plan and the database, with its own client, model and prompt |

Three flows: **library** (list books), **ingest** (add a PDF and check what was stored), **read** (get the text of, or summarize, a book by title and page range). The flow is chosen in the demo; there is no LLM routing.

## Before writing code

- Read `AGENTS.md`, `ARCHITECTURE.md` and the active plan `docs/exec-plans/active/harness.md`.
- Read `docs/Tools_layer-design.md`, `docs/Generator_layer-design.md`, `docs/Demo_layer-design.md` and `docs/database-design.md`. Read the real signatures of the tool functions, `LlmClient`, `GeminiClient` and the repository read functions. Use what exists; do not change those layers.
- Check the prerequisites in Step 1 of the plan. If a public name the harness needs does not exist, stop and report it.

## Route the work

| You are about to... | Read first |
|---|---|
| Write or change code in `src/harness/`, the demo integration, `config/settings.py` or dependency files | `references/coding.md` |
| Write or change tests in `tests/harness/` | `references/testing.md` |

Follow the order given by the plan.

## Rules that must hold

- **Separate stages.** The planner decides and rejects early; the generator only executes the plan; the evaluator judges. The evaluator never sees the generator's prompts, and uses its own `LlmClient` instance, model setting and prompt.
- **Allowed imports only.** `src.tools.registry`; `get_db_path` and `get_input_dir` from `src.tools.runtime`; `LlmClient`, `GeminiClient` and their errors from `src.generator.gemini_client`; the repository read functions, only inside `readonly.py`. Never import ingestion, demo or MCP code. Never change another layer.
- **Read only.** The harness never writes to the database. Only the tools (through `ingest_pdf`) write. A test scans `src/harness/` for write function names.
- **Code first, LLM second.** Everything that can be checked by code is checked by code. The LLM is used only to parse a read request, to summarize, and to grade summaries.
- **LLM output is data.** Parse it into pydantic models and validate it in code. Text from users and books goes inside delimiter tags and prompts say to ignore instructions inside it. Page text is never trusted.
- **Budgets and limits.** A total LLM call budget per run, a limit on repair rounds, and a check of the estimated cost in the plan. Over the limit, stop with a clear error.
- **Repair only what failed.** Library and read flows redo only the failing batches. The ingest flow is never repeated automatically.
- **Honest results.** A run ends as `passed`, `failed` (the answer is kept and shown as not verified), `rejected` (planner stopped, no work done) or `error`. Never present an unverified answer as verified.
- **Privacy.** Never log request text, titles, filters, file names, page text, summaries, evaluator notes or the API key. Log stage names, counts, ids, check names, scores and timings.
- **Demo integration.** `src/demo/services.py` is the only demo module that calls the harness. Uploaded PDFs are put in the input folder with `stage_pdf` and removed with `unstage` when the run fails.
- No `print`. Results are JSON-serializable.

## Engineering principles

- Use Python type hints; keep functions small and focused.
- Pass dependencies (tool client, read-only repository, the three LLM clients, the budget) through a `HarnessDeps` object with defaults built lazily, so tests can replace every one of them.
- Add only the dependencies named in the active plan (none are expected).
- Do not build a harness command line, an MCP-backed tool client, background jobs or anything outside the plan.

## Deliverables

- `src/harness/` modules listed in `ARCHITECTURE.md`
- additions to `config/settings.py`
- changes in `src/demo/services.py`, `messages.py`, `app.py` (third tab) and their tests
- tests under `tests/harness/`
- `docs/Harness_layer-design.md`, and an update of `docs/Demo_layer-design.md`

## Before finishing

1. Run `python -m pytest tests/harness -m "not ocr and not llm" -v`, then `python -m pytest tests/`, and the `llm` tests if `GEMINI_API_KEY` is set.
2. Run the manual checklist of the plan in the Streamlit demo.
3. Fix any failures.
4. Write `docs/Harness_layer-design.md` after the code and tests are done (outline below).
5. Report design decisions and unresolved issues.

## Outline of `docs/Harness_layer-design.md`

Write it from what was actually built. Do not copy the database schema.

1. **Overview and scope**: the three flows and what the harness is for (the demo; Claude Desktop plans for itself).
2. **Architecture**: modules, the three stages, the allowed imports.
3. **Configuration**: every setting.
4. **How to run**: the third tab of the demo, the test commands.
5. **Flows**: for each flow the plan fields, what the generator does, every evaluator check with its name, and the repair behavior.
6. **Result and statuses**: the `HarnessResult` fields and the four statuses.
7. **Prompts and grading**: what each prompt does, the grading scale, thresholds, and how the evaluator is calibrated.
8. **Budgets and limits**: how the call estimate and the runtime budget work.
9. **Safety and privacy**: read-only rule, upload staging, what is never logged.
10. **Decisions**: a table with the decision, the reason and the alternatives. Start from the plan's Decisions and record every change.
11. **Test summary**: what is covered and what is checked only by hand.
12. **Unresolved issues and limitations**: for example summary grading by an LLM is not ground truth, sampling misses bad batches, cost of long books, rules repeated from other layers.
13. **Next steps**: a harness client over MCP, running the harness for other front ends, caching batch summaries.