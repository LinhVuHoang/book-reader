# Lịch sử chỉnh sửa

Mới nhất ở trên cùng. Mỗi lần sửa, thêm một dòng: ngày, file, sửa gì.

## Sửa lỗi sách có "chương", "tập", "phần" trong tên bị từ chối

| Ngày | File | Sửa gì |
|---|---|---|
| 2026-12-24 | `src/generator/prompts.py` | Quy tắc tên sách: chữ đứng sau tên sách ("chương", "tập", "phần", "cuối") thuộc về tên; thêm 2 ví dụ |
| 2026-12-24 | `src/harness/prompts.py` | Thêm cùng quy tắc và ví dụ như generator |
| 2026-12-24 | `src/generator/book_lookup.py` | So tên theo từ trọn vẹn ("tập 1" không khớp "tập 10") |
| 2026-12-24 | `src/harness/planner.py` | Tìm sách hai chiều, theo từ trọn vẹn |
| 2026-12-24 | `tests/generator/test_book_lookup.py` | Thêm test tìm sách có tập, chương |
| 2026-12-24 | `tests/generator/test_llm.py` | Thêm 3 câu hỏi mẫu chạy với Gemini thật |
| 2026-12-24 | `tests/harness/test_read_planner.py` | Thêm test tìm sách có tập, chương |
| 2026-12-24 | `tests/harness/test_llm_integration.py` | Thêm test tên sách có "chương cuối" với Gemini thật |
| 2026-12-24 | `.claude/skills/book-reader-generator/references/coding.md` | Cập nhật câu chữ quy tắc tên sách cho khớp code |
| 2026-12-24 | `.claude/skills/book-reader-generator/references/testing.md` | Thêm câu hỏi mẫu "Tóm tắt chương cuối của Sapiens" |
| 2026-12-24 | `ARCHITECTURE.md` | Bỏ ghi chú chưa có trong code |
| 2026-12-24 | `docs/Generator_layer-design.md` | Bỏ ghi chú chưa có trong code; cập nhật số lượng test |
| 2026-12-24 | `docs/Harness_layer-design.md` | Bỏ ghi chú chưa có trong code |
| 2026-12-24 | `docs/exec-plans/completed/book-title-lookup.md` | Hoàn thành plan, chuyển từ `active/` sang `completed/` |
| 2026-12-24 | `AGENTS.md` | Thêm plan mới vào dòng plan đã hoàn thành |

## Đổi tên thư mục skill và cập nhật quy tắc tên sách (chỉ tài liệu, chưa sửa code)

| Ngày | File | Sửa gì |
|---|---|---|
| 2026-12-24 | `.opencode/` → `.claude/` | Đổi tên thư mục, giữ nguyên 25 file bên trong |
| 2026-12-24 | `AGENTS.md` | Đổi 8 đường dẫn skill từ `.opencode/` sang `.claude/` |
| 2026-12-24 | `docs/database-design.md` | Đổi đường dẫn `.opencode/` sang `.claude/` |
| 2026-12-24 | `.claude/skills/book-reader-generator/SKILL.md` | "chương", "tập", "phần" ngay sau tên sách thuộc về tên sách, không phải yêu cầu theo chương |
| 2026-12-24 | `.claude/skills/book-reader-generator/references/coding.md` | Thêm quy tắc tên sách và ví dụ vào prompt phân tích; so tên theo từ trọn vẹn |
| 2026-12-24 | `.claude/skills/book-reader-generator/references/testing.md` | Thêm trường hợp test tìm sách và 2 câu hỏi mẫu |
| 2026-12-24 | `.claude/skills/book-reader-harness/references/coding.md` | Thêm quy tắc tên sách; tìm sách hai chiều, theo từ trọn vẹn |
| 2026-12-24 | `.claude/skills/book-reader-harness/references/testing.md` | Thêm trường hợp test tìm sách và câu hỏi mẫu |
| 2026-12-24 | `docs/Generator_layer-design.md` | Thêm quy tắc tên sách và quyết định 17, 18 (ghi rõ chưa có trong code) |
| 2026-12-24 | `docs/Harness_layer-design.md` | Thêm quy tắc tên sách và quyết định 16 (ghi rõ chưa có trong code) |
| 2026-12-24 | `ARCHITECTURE.md` | Làm rõ "chương" trong tên sách (ghi rõ chưa có trong code) |
| 2026-12-24 | `docs/exec-plans/active/book-title-lookup.md` | Tạo plan cho phần code còn lại |
| 2026-12-24 | `CHANGELOG.md` | Tạo file lịch sử này |

## Sửa bước chấm ngôn ngữ của harness

| Ngày | File | Sửa gì |
|---|---|---|
| 2026-12-24 | `src/harness/prompts.py` | `language_ok` so bản tóm tắt với ngôn ngữ câu hỏi thay vì ngôn ngữ sách |
| 2026-12-24 | `src/harness/evaluator.py` | Truyền `language_hint` của plan vào bước chấm |
| 2026-12-24 | `tests/harness/test_prompts.py` | Kiểm tra prompt chấm có ngôn ngữ câu hỏi |
| 2026-12-24 | `docs/Harness_layer-design.md` | Ghi quy tắc chấm ngôn ngữ mới |
| 2026-12-24 | `.claude/skills/book-reader-harness/references/coding.md` | Ghi quy tắc chấm ngôn ngữ mới (lúc sửa còn nằm trong `.opencode/`) |

## Cài đặt trên macOS

| Ngày | File | Sửa gì |
|---|---|---|
| 2026-12-24 | `SETUP_MACOS.md` | Tạo hướng dẫn cài đặt và chạy trên macOS |
