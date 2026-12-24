# Execution Plan: Book titles with "chương", "tập", "phần"

Status: completed (2026-12-24)
Created: 2026-12-24
Skills: `book-reader-generator` (`.claude/skills/book-reader-generator/SKILL.md`), `book-reader-harness` (`.claude/skills/book-reader-harness/SKILL.md`)

Goal: a book whose title contains words such as "chương", "tập" or "phần" can be read and summarized in both the question tab and the harness tab.

## Problem

The library holds "Đấu la đại lục chương cuối". "Tóm tắt sách Đấu la đại lục chương cuối" is parsed as the book "Đấu la đại lục" plus a chapter request, so it is rejected with `unsupported_request` before the book lookup runs. Both parser prompts behave this way (reproduced with the real Gemini API).

## Decisions

1. Parsing: "chương", "tập", "phần" right after the book name belong to the title. A chapter named before the book ("chương 3 của Sapiens") stays unsupported.
2. Lookup:

| Match | Result |
|---|---|
| A title identical to the request | Use that book |
| No identical title, several similar books | Return the list and ask which one |
| No identical title, one similar book | Use that book |
| No similar book | `book_not_found` |

3. "Similar" means one title contains the other, ignoring case and accents, compared as whole words: "tập 1" does not match "tập 10", and "tập 1" and "tập 2" are not similar.
4. `src/tools/` does not change in this plan. `get_pages` in `src/tools/lookup.py` keeps matching in one direction only.

Known consequence: "Tóm tắt Sapiens chương 3" is read as a title, and when "Sapiens" is the only similar book the whole book is summarized.

## Steps

- [x] 1. Update the skills and design documents.
- [x] 2. `src/generator/prompts.py`: add the title rules and the example from the generator skill (`references/coding.md`).
- [x] 3. `src/generator/book_lookup.py`: compare whole words (both directions already work).
- [x] 4. `src/harness/prompts.py`: add the same title rules.
- [x] 5. `src/harness/planner.py`: match in both directions, as whole words.
- [x] 6. Tests in `tests/generator` and `tests/harness`, following each skill's `references/testing.md`.
- [x] 7. Check: `python -m pytest tests -m "not llm"`, then the `llm` tests of both layers, then the failing question in both tabs.
- [x] 8. Remove the "not in the code yet" notes from `ARCHITECTURE.md` and the two design documents, update `CHANGELOG.md`, and move this plan to `docs/exec-plans/completed/`.

## Notes

- Step 2 and 4: the first wording of the title rules still rejected "Tóm tắt sách Đấu la đại lục chương cuối" with the real model. The final wording decides by word order (text after the book name is title, a chapter before it is a chapter request) and has a "chương cuối" example. It is also in the generator skill.
- Step 7: the failing question works in both tabs with the real book.
