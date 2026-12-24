# Cài đặt và chạy Book Reader trên macOS

Chạy mọi lệnh từ thư mục gốc của project.

## 1. Cài đặt (chỉ làm một lần)

Yêu cầu: đã có [Homebrew](https://brew.sh).

```bash
# Python 3.13 (project cần Python >= 3.11 vì pymupdf 2.x) và Tesseract OCR
# tesseract-lang chứa gói tiếng Việt, nặng khoảng 700 MB
brew install python@3.13 tesseract tesseract-lang

# Kiểm tra: phải in ra eng và vie
tesseract --list-langs | grep -E '^(eng|vie)$'

# Tạo môi trường ảo và cài package
"$(brew --prefix)/bin/python3.13" -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt

# Tạo database và thư mục chứa PDF cho CLI/MCP
python -m src.database.init_db
mkdir -p data/inbox
```

## 2. Cấu hình Gemini API key

Cần key để hỏi đáp và tóm tắt. Nạp sách, OCR, liệt kê sách và đọc trang bằng `src.tools` không cần key.

Lấy key tại <https://aistudio.google.com/apikey>, rồi tạo file `.env` ở thư mục gốc (đã được git bỏ qua):

```
GEMINI_API_KEY=key_cua_ban
```

Khởi động lại chương trình sau khi sửa `.env`.

## 3. Chạy chương trình

Mỗi lần mở terminal mới, kích hoạt môi trường ảo trước:

```bash
source .venv/bin/activate
```

### Giao diện web (Streamlit)

```bash
python -m streamlit run src/demo/app.py
```

Mở <http://localhost:8501>. Nhấn `Ctrl+C` để dừng.

### Dòng lệnh

```bash
# Nạp sách: chép PDF vào data/inbox trước
cp /duong/dan/sach.pdf data/inbox/
python -m src.tools ingest_book sach.pdf --title "Tên sách"

# Liệt kê sách và đọc trang
python -m src.tools list_books
python -m src.tools get_pages "Tên sách" --start 1 --end 5

# Hỏi đáp (cần GEMINI_API_KEY)
python -m src.generator "Tóm tắt sách Tên sách trang 1 đến 5"
```

### MCP server cho Claude Desktop (tùy chọn)

Thêm vào `~/Library/Application Support/Claude/claude_desktop_config.json`, thay `/DUONG/DAN/book-reader` bằng kết quả của lệnh `pwd`, rồi khởi động lại Claude Desktop:

```json
{
  "mcpServers": {
    "book-reader": {
      "command": "/DUONG/DAN/book-reader/.venv/bin/python",
      "args": ["-m", "src.mcp_server"],
      "env": {
        "PYTHONPATH": "/DUONG/DAN/book-reader",
        "TESSERACT_CMD": "/opt/homebrew/bin/tesseract"
      }
    }
  }
}
```

Máy Mac chip Intel dùng `/usr/local/bin/tesseract`. Claude Desktop tự khởi động server, không cần chạy tay.

## 4. Chạy test

```bash
python -m pytest tests                  # toàn bộ
python -m pytest tests -m "not llm"     # bỏ các test gọi Gemini thật
```

Khi chưa có `GEMINI_API_KEY`, 4 test trong `tests/harness` sẽ báo lỗi (2 test nếu dùng `-m "not llm"`). Đây là do thiếu key, không phải do cài đặt.

## 5. Lỗi thường gặp

| Lỗi | Cách xử lý |
|---|---|
| `No matching distribution found for pymupdf` | Venv đang dùng Python cũ hơn 3.11. Tạo lại: `"$(brew --prefix)/bin/python3.13" -m venv --clear .venv`, rồi cài lại package |
| `Tesseract is not available` | `brew install tesseract`, hoặc thêm `TESSERACT_CMD=/opt/homebrew/bin/tesseract` vào `.env` |
| `Missing Tesseract language data: vie` | `brew install tesseract-lang` |
| `GEMINI_API_KEY is not set` | Làm bước 2 |
| `Port 8501 is not available` | Thêm `--server.port 8502` vào lệnh Streamlit |
