# Đề xuất: Tìm sách theo gợi ý mơ hồ

- **Trạng thái:** Đã chuyển thành `docs/exec-plans/active/fuzzy-book-search.md` (2026-12-25). Chỗ nào khác với plan thì theo plan (ví dụ: bỏ `coverage`, `pages_used`; `language` đổi thành `book_language`)
- **Ngày:** 2026-12-25
- **Mục đích:** Khi người dùng không nhớ tên sách, chỉ nhớ lờ mờ nội dung ("cuốn có cậu bé đi tìm kho báu ở sa mạc", "sách nói về việc loài người kể chuyện để hợp tác"), hệ thống tìm ra cuốn sách trong thư viện, kèm lý do và các trang làm bằng chứng.

---

## 0. Workflow (theo plan đã chốt)

Phần này vẽ lại toàn bộ chức năng theo các quyết định trong `docs/exec-plans/active/fuzzy-book-search.md`. Các sơ đồ viết bằng Mermaid (GitHub hiển thị sẵn; VS Code cần extension "Markdown Preview Mermaid Support").

### 0.1. Bức tranh tổng thể: 3 luồng dùng chung một database

```mermaid
flowchart LR
    subgraph L1["① NHẬP SÁCH · đã có"]
        direction TB
        PDF["📄 File PDF"] --> ING["ingest_pdf()"]
    end

    subgraph L2["② VIẾT HỒ SƠ · mới"]
        BP["build_profiles<br/>LLM đọc sách → viết hồ sơ<br/><i>chạy bằng tay, mỗi sách 1 lần</i>"]
    end

    subgraph DB["🗄️ DATABASE SQLite · dùng chung"]
        direction TB
        OLD["<b>A. Nội dung sách</b> · đã có<br/>books · pages · chunks · page_chunk"]
        PROF["<b>B. Hồ sơ sách</b> · mới<br/>book_profiles"]
        IDX["<b>C. Mục lục tra từ khóa</b> · mới<br/>chunks_fts · book_profiles_fts"]
    end

    subgraph L3["③ TÌM SÁCH · mới"]
        direction TB
        USER["🙋 Mô tả nội dung"] --> SB["search_books()"]
        SB --> RES["📋 Danh sách sách<br/>+ lý do + số trang"]
    end

    ING -- "ghi" --> OLD
    OLD -- "đọc" --> BP
    BP -- "ghi" --> PROF
    OLD -. "tự cập nhật" .-> IDX
    PROF -. "tự cập nhật" .-> IDX
    IDX -- "tra từ khóa" --> SB
    OLD -- "số trang, đoạn trích" --> SB

    classDef new fill:#e8f5e9,stroke:#2e7d32
    classDef old fill:#eef2ff,stroke:#4f46e5
    class PROF,IDX,BP,SB new
    class OLD,ING old
```

Màu tím là phần **đã có**, màu xanh lá là phần **làm mới**. Mũi tên liền là đọc hoặc ghi do code gọi; mũi tên chấm là database **tự làm**, không cần code.

#### Hình dung bằng một thư viện

Coi hệ thống như một **thư viện nhỏ của riêng bạn**:

| Trong thư viện | Trong hệ thống |
|---|---|
| Kệ sách: sách được cắt thành từng đoạn ngắn, ghi rõ đoạn nào nằm ở trang nào | **A. Nội dung sách**: `books`, `pages`, `chunks`, `page_chunk` |
| Mỗi cuốn có một **phiếu giới thiệu**: tóm tắt, nhân vật, chủ đề, từ khóa | **B. Hồ sơ sách**: `book_profiles` |
| **Bảng tra từ khóa** giống trang "chỉ mục" cuối sách: chữ "kho báu" nằm ở đoạn nào, phiếu nào | **C. Mục lục tra từ khóa**: `chunks_fts`, `book_profiles_fts` |

Có 3 việc diễn ra trong thư viện này, tương ứng 3 luồng.

#### ① Nhập sách (đã có, không sửa gì)

- Bạn đưa một file PDF vào, `ingest_pdf()` tách từng trang, cắt thành các đoạn (chunk) rồi cất lên kệ (A).
- **Điểm mới duy nhất:** mỗi khi có đoạn mới lên kệ, database **tự động** ghi các chữ trong đoạn đó vào bảng tra từ khóa (C). Việc này do *trigger* làm, giống một thủ thư tự cập nhật chỉ mục mỗi khi có sách mới. Nhờ vậy code nhập sách không phải sửa dòng nào.

#### ② Viết hồ sơ (mới, bạn tự chạy khi cần)

- Bạn chạy lệnh `build_profiles`. LLM đọc nội dung từng cuốn trên kệ (A) và viết **phiếu giới thiệu** cho cuốn đó, lưu vào (B).
- Phiếu mới cũng được **tự động** đưa vào bảng tra từ khóa (C).
- **Mỗi cuốn chỉ cần viết một lần.** Chỉ chạy lại khi nhập thêm sách mới, hoặc khi bạn muốn viết lại phiếu.
- Vì sao cần phiếu? Người dùng hay nhớ kiểu chung chung ("sách buồn về chiến tranh"). Những chữ đó có thể không nằm nguyên văn trong sách, nhưng sẽ có trong phiếu.

#### ③ Tìm sách (mới, mỗi lần người dùng tìm)

- Người dùng mô tả: "cậu bé chăn cừu đi qua sa mạc tìm kho báu".
- `search_books()` biến câu đó thành các từ khóa, rồi **tra bảng từ khóa (C)** để xem đoạn sách nào và phiếu nào chứa những chữ đó.
- Với các cuốn tìm được, nó quay lại **kệ sách (A)** lấy đoạn trích và số trang làm bằng chứng.
- Kết quả: danh sách sách kèm mức độ khớp, lý do, và trang cần mở ra xem.
- Luồng này **chỉ đọc**, không bao giờ sửa database.

#### Ai đọc, ai ghi phần nào?

| Luồng | A. Nội dung sách | B. Hồ sơ sách | C. Mục lục tra từ khóa |
|---|---|---|---|
| ① Nhập sách | **ghi** | — | tự cập nhật |
| ② Viết hồ sơ | đọc | **ghi** | tự cập nhật |
| ③ Tìm sách | đọc (số trang, đoạn trích) | đọc | đọc (tra từ khóa) |

#### Ba điều cần nhớ

1. **Ba luồng độc lập, chỉ gặp nhau ở database.** Nhập sách không cần biết tới tìm kiếm; tìm kiếm không gọi thẳng vào phần nhập sách.
2. **Sách chưa có hồ sơ vẫn tìm được**, nhờ bảng tra từ khóa của các đoạn sách. Chỉ là kém hơn với mô tả chung chung, và kết quả kèm cảnh báo nhắc bạn chạy `build_profiles`.
3. **Thứ tự dùng:** nhập sách (①), rồi viết hồ sơ (②), rồi mới tìm (③) cho hiệu quả nhất.

### 0.2. Luồng ③: tìm sách từ câu mô tả

```mermaid
flowchart TD
    S(["Người dùng nhập mô tả nội dung"]) --> V{"validate_description<br/>rỗng? quá dài?"}
    V -- "lỗi" --> E1["error: invalid_description"]
    V -- "hợp lệ" --> L1["LLM #1 - expander<br/>tách nội dung / ngoài nội dung<br/>sinh terms (vi + en), content_description"]
    L1 --> U{"Có phần nội dung không?"}
    U -- "không (vd: chỉ tả bìa)" --> E2["error: unsupported_description"]
    U -- "có" --> CL["clean_terms (code)<br/>bỏ trùng, cắt độ dài, tối đa 20"]
    CL --> FX["fts_match_expression (code)<br/>'chăn cừu' OR 'sa mạc' OR ..."]
    FX --> R1["search_chunks<br/>bm25 trên chunks_fts"]
    FX --> R2["search_profiles<br/>bm25 trên book_profiles_fts"]
    R1 --> RK1["Xếp hạng sách theo chunk tốt nhất"]
    R2 --> RK2["Xếp hạng sách theo hồ sơ"]
    RK1 --> RRF["Gộp RRF: w/(k+hạng) cộng lại<br/>lấy top 5"]
    RK2 --> RRF
    RRF --> N1{"Có ứng viên?"}
    N1 -- "không" --> NF1["not_found<br/>(đã tốn 1 lần gọi LLM)"]
    N1 -- "có" --> EV["Bằng chứng (code)<br/>snippet + số trang qua page_chunk<br/>không có chunk khớp → profile_only"]
    EV --> L2["LLM #2 - reranker<br/>chấm high / medium / low / none<br/>+ matched, not_matched"]
    L2 --> VAL["Validate (code)<br/>bỏ book_id lạ, bỏ none"]
    VAL --> N2{"Còn ứng viên?"}
    N2 -- "không" --> NF2["not_found"]
    N2 -- "có" --> OK(["ok: danh sách sách<br/>mức khớp, lý do, trang bằng chứng, cảnh báo"])
```

Ghi chú:
- **Chỉ có 2 chỗ gọi LLM** (khối LLM #1 và LLM #2). Mọi khối khác là code thuần hoặc SQL, chạy nhanh và test được bằng `FakeLlm`.
- **Câu mô tả gốc không bao giờ đi thẳng vào FTS.** FTS chỉ nhận `terms`; LLM #2 nhận `content_description`.
- **Bằng chứng luôn lấy từ DB**, không lấy từ chữ LLM viết ra.
- **`not_found` là câu trả lời hợp lệ**, không đoán bừa.

### 0.3. Luồng ②: sinh hồ sơ sách (phương án B)

```mermaid
flowchart TD
    S(["python -m src.search.build_profiles<br/>[--book-id N] [--stale]"]) --> SEL{"Chọn sách"}
    SEL -- "mặc định" --> M1["Sách completed chưa có hồ sơ"]
    SEL -- "--book-id N" --> M2["Đúng sách N (sinh lại)"]
    SEL -- "--stale" --> M3["Sách có prompt_version cũ"]
    M1 & M2 & M3 --> LOOP["Với mỗi sách"]
    LOOP --> PG["Đọc pages, bỏ trang rỗng<br/>không có chữ → profile_error"]
    PG --> GB["group_pages theo PROFILE_BATCH_CHARS<br/>(code)"]
    GB --> MAP["MAP: mỗi batch 1 lần gọi LLM<br/>→ PartialProfile (JSON)"]
    MAP --> ONE{"Chỉ 1 batch?"}
    ONE -- "có" --> FIN["Dùng luôn, không reduce"]
    ONE -- "không" --> RED["REDUCE"]
    RED --> RC["Code gộp: themes, characters, keywords<br/>(bỏ trùng bỏ dấu, giới hạn số lượng)<br/>majority_language → book_language"]
    RED --> RL["1 lần gọi LLM: summary, setting, genre, mood"]
    RC & RL --> FIN
    FIN --> SAVE["save_profile: xóa + ghi trong 1 transaction<br/>kèm model, prompt_version"]
    SAVE --> NEXT{"Còn sách?"}
    NEXT -- "còn" --> LOOP
    NEXT -- "hết" --> REP(["In báo cáo JSON:<br/>created / regenerated / skipped / failed"])
```

Ví dụ chi phí: sách 18 trang tốn 1 lần gọi LLM; sách 300 trang tốn 7 lần (6 batch + 1 reduce). Một sách lỗi không làm dừng các sách khác.

### 0.4. Các module gọi nhau thế nào trong một lần tìm

```mermaid
sequenceDiagram
    actor U as Người dùng
    participant D as demo (services.search)
    participant S as service.search_books
    participant X as expander
    participant R as retriever
    participant DB as repository (SQLite)
    participant K as reranker
    participant G as Gemini

    U->>D: mô tả nội dung
    D->>S: search_books(description)
    S->>X: expand_description
    X->>G: LLM #1
    G-->>X: SearchIntent (JSON)
    X-->>S: terms đã làm sạch, content_description
    S->>R: find_candidates(terms)
    R->>DB: fts_match_expression, search_chunks, search_profiles
    DB-->>R: ChunkHit, ProfileHit
    R->>DB: get_pages_for_chunk, get_profile, get_book
    R-->>S: top 5 ứng viên + bằng chứng
    S->>K: rerank(content_description, ứng viên)
    K->>G: LLM #2
    G-->>K: RerankResult (JSON)
    K-->>S: mức khớp đã validate
    S-->>D: SearchResponse
    D-->>U: thẻ kết quả + câu hỏi gợi ý cho tab 2
```

### 0.5. Ví dụ chạy qua một câu

| Bước | Dữ liệu |
|---|---|
| Người dùng nhập | "Hình như bìa vàng, kể về cậu bé chăn cừu đi qua sa mạc tìm kho báu" |
| LLM #1 | `intent=search`, `ignored_details=true` (bỏ "bìa vàng"), `terms=["chăn cừu", "chàng trai chăn chiên", "sa mạc", "kho báu", "kim tự tháp", "shepherd", "desert", "treasure", ...]`, `content_description="Cậu bé chăn cừu băng qua sa mạc để tìm kho báu"` |
| Biểu thức FTS | `"chăn cừu" OR "chàng trai chăn chiên" OR "sa mạc" OR ...` |
| FTS chunks | Sách A: chunk tốt nhất hạng 1; sách D (một sách khác về sa mạc): hạng 2 |
| FTS hồ sơ | Sách A hạng 1; sách D hạng 3 |
| RRF (k=60) | A = 1/61 + 1/61 ≈ 0,0328; D = 1/62 + 1/63 ≈ 0,0320 → A đứng trước |
| Bằng chứng | A: trang 12, 13 "...chàng trai [chăn chiên] mơ thấy [kho báu] ở chân [kim tự tháp]..." |
| LLM #2 | A: `high`, khớp "chăn cừu, sa mạc, kho báu"; D: `low`, chỉ khớp "sa mạc" |
| Kết quả | `ok`, A trước D, cảnh báo `non_content_ignored`, câu gợi ý "Tóm tắt sách A" |

### 0.6. Thứ tự xây dựng (theo plan)

```mermaid
flowchart LR
    S1["1. Tài liệu<br/>✅ xong"] --> S2["2. Settings<br/>conftest"] --> S3["3. Schemas<br/>hàm thuần"] --> S4["4. Database<br/>FTS5, trigger"] --> S5["5. Retriever<br/>RRF"] --> S6["6. Prompts"] --> S7["7. Hồ sơ<br/>build_profiles"] --> S8["8. Expander<br/>reranker, service"] --> S9["9. Đánh giá<br/>Hit@k"] --> S10["10. Tab demo"] --> S11["11. Review"] --> S12["12. Đóng plan"]
    S12 -.-> LATER["Plan sau: tool search_content,<br/>MCP, harness flow search"]
```

Các bước 2–5 không cần API key: chỉ là code, SQL và test. Gemini thật chỉ xuất hiện từ bước 6.

---

## 1. Hiện trạng project liên quan đến tính năng này

| Điểm | Hiện trạng | Ảnh hưởng |
|---|---|---|
| Thư viện | Chỉ gồm sách người dùng đã ingest (hiện có 1 sách, 18 trang, 37 chunk) | Đây là tìm trong **kho riêng**, không phải tìm sách trên thế giới. Chỉ tìm được sách đã có trong DB |
| Dữ liệu về sách | `books` chỉ có `title`, `total_pages`, `status`; không có tác giả, thể loại, ảnh bìa, tóm tắt | Không tìm theo bìa, tác giả hay năm được. Nguồn mạnh nhất là **chính nội dung sách** (`pages`, `chunks`) |
| `chunks` | Đã có, khoảng 1000 ký tự, có overlap, nối với trang qua `page_chunk`. ARCHITECTURE ghi: *"Chunks are kept for later semantic search"* | Đây là nền sẵn có cho tính năng. Một chunk khớp sẽ trỏ ngược về số trang để làm bằng chứng |
| Tìm sách hiện tại | `src/generator/book_lookup.py`, `src/tools/lookup.py`, `src/harness/planner.py` chỉ so **tên** (bỏ dấu, theo từ trọn vẹn) | Không dùng lại được cho tìm theo nội dung, nhưng giữ nguyên |
| SQLite | Bản SQLite trên máy có **FTS5** (đã kiểm tra `pragma compile_options`) | Có thể tìm full-text mà không cần thêm dependency |
| LLM | `GeminiClient` sau interface `LlmClient` (`generate_text`, `generate_json`); `google-genai` đã có trong `requirements.txt` | Dùng lại để hiểu câu mô tả và xếp hạng lại. SDK này cũng có API embedding nếu cần sau này |
| Quy tắc dự án | `AGENTS.md`: *không làm vector search, embeddings, RAG cho tới khi có plan trong `docs/exec-plans/active/`*; chỉ hỗ trợ **đúng 2 loại câu hỏi** (tóm tắt, lấy nội dung); tools **không gọi LLM** | Phải có exec plan được duyệt, và phải sửa các quy tắc này một cách có chủ đích (mục 7) |
| Migration | Chưa có cơ chế migration; `CREATE TABLE IF NOT EXISTS` không sửa bảng cũ | Chỉ **thêm bảng mới**, không sửa bảng cũ; cần lệnh backfill cho sách đã ingest |

**Kết luận:** Người dùng sẽ mô tả **nội dung** chứ không mô tả bìa. Cách làm hợp lý là tìm trên `chunks`, đi từ rẻ đến đắt: full-text (FTS5), rồi hồ sơ sách do LLM sinh ra, rồi embedding.

---

## 2. Quyết định kiến trúc chính (cần duyệt)

### 2.1. Đặt tính năng ở đâu?

| Phương án | Mô tả | Ưu | Nhược |
|---|---|---|---|
| **A. Layer mới `src/search/`** (khuyến nghị) | Entry point `search_books(description)` chỉ đọc DB qua `repository.py`, dùng `LlmClient` của generator | Không phá luật "2 loại câu hỏi" của `answer_query`; layer tách biệt, dễ test; harness, tools và demo đều gọi được | Thêm một layer, phải cập nhật luật import |
| B. Intent thứ 3 `find_book` trong `answer_query` | Parser nhận thêm intent mới | Tận dụng ô hỏi đáp sẵn có | Làm phình `ParsedQuery` và prompt parser vốn đã tinh chỉnh kỹ (xem plan `book-title-lookup`); dễ phá các câu đang chạy đúng |

Khuyến nghị **A**. Sau này có thể nối: tìm ra sách, người dùng bấm "Tóm tắt", hệ thống gọi `answer_query` với `book_id` hoặc tên chính xác.

### 2.2. Lớp tìm kiếm theo giai đoạn

| Giai đoạn | Kỹ thuật | Dependency mới | Bắt được kiểu mô tả |
|---|---|---|---|
| **P1** | LLM mở rộng câu mô tả thành từ khóa, FTS5 BM25 trên `chunks`, gộp theo sách, LLM xếp hạng lại kèm bằng chứng | Không | Có chi tiết cụ thể: tên riêng, đồ vật, sự kiện ("kho báu", "sa mạc", "kim tự tháp") |
| **P2** | Hồ sơ sách (tóm tắt, chủ đề, nhân vật, bối cảnh, không khí) do LLM sinh ra một lần cho mỗi sách, được index FTS | Không | Mô tả trừu tượng ("sách buồn về chiến tranh", "triết lý sống, dễ đọc") |
| **P3** | Embedding chunk và hồ sơ (Gemini embedding qua `google-genai`), lưu BLOB trong SQLite, cosine, gộp với FTS bằng RRF | Có thể cần `numpy` | Diễn đạt khác hẳn chữ trong sách (đồng nghĩa, mô tả bằng tiếng Anh cho sách tiếng Việt) |
| **P4** | Hỏi lại để làm rõ và ghi nhận phản hồi đúng/sai | Không | Khi nhiều ứng viên sát điểm nhau |

Với thư viện nhỏ (vài chục sách), **P1 và P2 đã đủ tốt**. P3 chỉ nên làm khi bộ đánh giá (mục 6) cho thấy P1+P2 bỏ sót nhiều.

---

## 3. Luồng xử lý (P1 + P2)

```
mô tả mơ hồ (text)
  -> validate: không rỗng, không quá dài (SEARCH_MAX_CHARS)           validators.py
  -> LLM #1: hiểu mô tả -> JSON SearchIntent                          query_expander.py
       keywords: từ khóa có dấu, kèm từ đồng nghĩa và biến thể
       phrases: cụm từ cần khớp liền
       themes: chủ đề hoặc không khí (dùng cho hồ sơ sách ở P2)
       language: ngôn ngữ của mô tả
     -> validate trong code (giới hạn số từ khóa, độ dài, loại ký tự)
  -> tìm ứng viên (không gọi LLM)                                      retriever.py
       FTS5 trên chunks_fts  -> top K chunk (BM25)
       FTS5 trên profiles_fts -> điểm theo sách (P2)
       gộp theo book_id: điểm sách = tổng có trọng số (hoặc RRF) của chunk tốt nhất và hồ sơ
       bỏ sách status != 'completed' hoặc 'deleted'
       lấy 2–3 chunk tốt nhất mỗi sách làm bằng chứng; page_chunk -> số trang
  -> không có ứng viên -> status "not_found" (không đoán)
  -> LLM #2: thẩm định top N sách (N nhỏ, ví dụ 5)                     reranker.py
       đầu vào: mô tả + mỗi sách (tên, hồ sơ, đoạn bằng chứng), tất cả trong delimiter
       đầu ra JSON: mỗi sách {book_id, match: high|medium|low, matched, not_matched}
     -> validate: book_id phải nằm trong danh sách ứng viên, bỏ id lạ
  -> SearchResponse                                                    service.py
       status: ok | not_found | error
       candidates: [{book, match, reasons, evidence: [{page_number, snippet}]}]
       clarifying_question: câu hỏi gợi ý khi top 2 sát điểm nhau (P4)
```

Ngân sách: **2 lần gọi LLM** cho một lần tìm. Tìm ứng viên là SQL thuần nên nhanh và không tốn phí.

### Vì sao cần LLM #1 (mở rộng câu mô tả)

FTS5 chỉ khớp chữ. Người dùng viết "cậu bé chăn cừu đi tìm kho báu" trong khi sách viết "chàng trai chăn chiên"; LLM sinh thêm "chàng trai", "chăn chiên", "người chăn cừu", "Ai Cập"... Đây là cách lấp khoảng cách ngữ nghĩa rẻ nhất trước khi phải dùng embedding.

### Vì sao cần LLM #2 (thẩm định)

BM25 hay đẩy lên sách có nhiều từ phổ biến. LLM đọc đoạn bằng chứng thật để trả lời "có đúng là cuốn này không", và viết lý do. Kết quả "không khớp" được phép trả về, khớp với luật của dự án là *không đoán*.

---

## 4. Thay đổi theo từng layer

### 4.1. Database (`src/database/`)

Chỉ thêm, không sửa bảng cũ. Toàn bộ DDL nằm trong `init_db.py`, SQL nằm trong `repository.py`.

- **`chunks_fts`** (P1): bảng ảo FTS5, `content='chunks'`, `content_rowid='id'`, tokenizer `unicode61 remove_diacritics 2` để khớp cả có dấu và không dấu ("kho bau" khớp "kho báu").
- **Trigger** `AFTER INSERT` / `AFTER DELETE` trên `chunks` để đồng bộ FTS. Nhờ vậy **ingestion không phải sửa code**, và xóa vật lý (cascade) cũng tự dọn FTS.
- **Backfill** cho sách đã có: `INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild')`, gọi từ `init_db` (idempotent) hoặc một lệnh riêng.
- **`book_profiles`** (P2): `book_id` (PK, FK, cascade), `summary`, `themes`, `characters`, `setting`, `mood`, `language`, `model`, `created_at`. Kèm `profiles_fts`.
- Hàm repository mới (chỉ đọc, trừ phần lưu hồ sơ): `search_chunks_fts(match_expr, limit)`, `search_profiles_fts(...)`, `get_profile(book_id)`, `upsert_profile(...)`. Luật "không dùng `ON CONFLICT`" chỉ áp dụng cho page/chunk; với hồ sơ cần ghi rõ quyết định: cho phép ghi đè, hoặc xóa rồi tạo lại.
- **Lưu ý an toàn:** biểu thức `MATCH` của FTS5 có cú pháp riêng (`AND`, `OR`, `NEAR`, dấu `"`). Từ khóa do LLM sinh ra phải được **escape trong code** (bọc mỗi từ trong `"..."`, bỏ ký tự đặc biệt) trước khi truyền làm tham số. Tuyệt đối không ghép chuỗi SQL.

### 4.2. Hồ sơ sách (P2): ai sinh, khi nào?

| Phương án | Mô tả | Nhận xét |
|---|---|---|
| **A. Lệnh riêng** `python -m src.search.build_profiles` (khuyến nghị cho bước đầu) | Duyệt các sách `completed` chưa có hồ sơ, gọi LLM, ghi qua repository | Ingestion giữ nguyên (hiện không dùng LLM). Chạy lại được, dễ backfill |
| B. Sinh ngay trong `ingest_pdf` | Thêm bước LLM vào cuối pipeline | Ingestion phụ thuộc API key; lỗi LLM làm hỏng ingest. Không khuyến nghị |
| C. Sinh lười khi tìm lần đầu | Tìm lần đầu chậm và tốn phí | Không khuyến nghị |

Sinh hồ sơ cho sách dài: dùng map-reduce giống `summarizer.py` (theo lô trang, rồi gộp), với prompt riêng yêu cầu output JSON có cấu trúc. Vì `src/search/` sẽ ghi bảng `book_profiles`, cần ghi rõ ngoại lệ này trong `AGENTS.md`. Một cách khác là chỉ cho phép lệnh `build_profiles` ghi, còn `search_books` chỉ đọc.

### 4.3. Layer mới `src/search/`

```
src/search/
    schemas.py          SearchIntent, BookProfile, RerankResult, SearchCandidate, SearchResponse
    errors.py           lỗi riêng, mỗi lỗi có error_code (invalid_query, llm_error, ...)
    prompts.py          prompt mở rộng câu mô tả, thẩm định, sinh hồ sơ (toàn bộ prompt nằm ở đây)
    validators.py       kiểm tra câu mô tả, kiểm tra output LLM, escape biểu thức FTS
    query_expander.py   mô tả -> SearchIntent (LLM #1)
    retriever.py        FTS chunks + FTS hồ sơ -> ứng viên theo sách + bằng chứng (không LLM)
    reranker.py         ứng viên -> xếp hạng có lý do (LLM #2)
    profiles.py         sinh hồ sơ một sách (map-reduce)
    service.py          search_books(description, db_path=None, llm=None) -> SearchResponse
    build_profiles.py   lệnh backfill hồ sơ
    __main__.py         python -m src.search "mô tả..."
```

Import được phép: `repository` (đọc, và ghi hồ sơ trong `build_profiles`), `LlmClient`/`GeminiClient` cùng các lỗi của chúng từ `src.generator.gemini_client`, và `config.settings`. Không import ingestion, demo, tools, harness hay MCP.

Settings mới trong `config/settings.py`: `SEARCH_MAX_CHARS`, `SEARCH_FTS_TOP_CHUNKS` (ví dụ 50), `SEARCH_RERANK_TOP_BOOKS` (5), `SEARCH_EVIDENCE_PER_BOOK` (3), `SEARCH_MIN_SCORE`, `PROFILE_BATCH_CHARS`.

### 4.4. Demo (`src/demo/`)

- Thêm tab **"Tìm sách"**: ô "Mô tả những gì bạn nhớ về cuốn sách…", nút Tìm.
- Mỗi ứng viên hiển thị: tên sách, mức khớp, lý do khớp và chưa khớp, các trang bằng chứng (đoạn trích ngắn).
- Nút **"Tóm tắt sách này"** và **"Xem trang X"** chuyển sang luồng `answer_query` có sẵn, bằng tên chính xác hoặc `book_id`.
- Chỉ gọi qua `services.py`; thông báo lỗi để trong `messages.py`; không hiện traceback.

### 4.5. Tools và MCP (`src/tools/`, `src/mcp_server/`)

Luật hiện tại là **tools không gọi LLM**, nên tool cho agent chỉ nên làm phần rẻ:

- Tool mới `search_content(keywords: list[str], limit?)`: chạy FTS5, trả về sách và trang bằng chứng, không gọi LLM.
- Claude Desktop tự lo phần "mở rộng câu mô tả" và "thẩm định", vì nó vốn là LLM. Cách này giống cách `get_pages` để Claude tự tóm tắt.
- Mô tả tool trong `registry.py` hướng dẫn agent: "sinh nhiều từ khóa đồng nghĩa, gọi lại nếu ít kết quả, rồi đọc `get_pages` để xác nhận".
- MCP chỉ thêm wrapper `@mcp.tool()`, không thêm logic.
- Log chỉ ghi số lượng từ khóa và số kết quả, **không** ghi từ khóa (luật không log tham số tool).

### 4.6. Harness (tùy chọn, sau P1)

Thêm flow `search` theo khuôn planner, generator, evaluator:
- **Planner:** validate mô tả, gọi LLM #1, ước tính số lần gọi LLM.
- **Generator:** retriever, rồi reranker.
- **Evaluator (code):** mỗi đoạn bằng chứng phải tồn tại **nguyên văn** trong `pages.content` ở đúng trang (đọc qua `readonly.py`); `book_id` có thật và `completed`; không có sách bị xóa mềm. **Evaluator (LLM):** lý do có khớp với đoạn bằng chứng không.

Phần này chặn được việc LLM bịa lý do, nhưng nên làm sau khi P1 đã ổn định.

---

## 5. An toàn, log, quy tắc chung (áp dụng như các layer khác)

- Câu mô tả và đoạn trích sách được đưa vào prompt trong delimiter, coi là **dữ liệu**, không phải lệnh.
- Mọi output LLM parse bằng pydantic và validate trong code: `book_id` lạ thì bỏ, số trang ngoài phạm vi thì bỏ, mức `match` ngoài enum thì báo lỗi.
- **Log:** chỉ ghi số ký tự mô tả, số từ khóa, số chunk hoặc sách tìm được, `book_id`, điểm và thời gian. **Không** ghi câu mô tả, từ khóa, đoạn trích hay lý do.
- Ngưỡng `SEARCH_MIN_SCORE` cùng kết quả `match=low` cho tất cả sách thì trả `not_found` với gợi ý "thêm chi tiết như tên nhân vật, địa danh, sự kiện".
- API key chỉ lấy qua `config/settings.py`.

---

## 6. Kiểm thử và đánh giá chất lượng

### Test tự động (không cần API key)

- `tests/database/`: FTS được tạo idempotent; trigger đồng bộ khi insert chunk; xóa vật lý thì FTS sạch; tìm không dấu ra kết quả có dấu; escape các ký tự `"`, `*`, `NEAR`, `OR` trong từ khóa.
- `tests/search/`: dùng `FakeLlm` và DB tạm (`tmp_path`) với 3–5 sách nhỏ có nội dung khác biệt rõ:
  - Mô tả khớp chi tiết thì đúng sách lên đầu, bằng chứng đúng trang.
  - Mô tả không liên quan thì `not_found`.
  - Sách `deleted` hoặc chưa `completed` không bao giờ xuất hiện.
  - LLM trả `book_id` lạ hoặc JSON hỏng thì xử lý an toàn.
  - Log không chứa câu mô tả (kiểm tra bằng `caplog`, giống các layer khác).

### Test với Gemini thật (`-m llm`)

Vài câu mô tả mẫu bằng tiếng Việt và tiếng Anh trên sách thật trong thư viện.

### Bộ đánh giá (quan trọng để quyết định có cần P3 không)

- Ingest khoảng 10–20 sách đa dạng thể loại.
- Viết 30–50 câu mô tả mơ hồ, mỗi câu có đáp án. Nhờ người khác viết càng tốt, vì họ không nhìn vào sách lúc viết.
- Chia nhóm: chi tiết cụ thể / chủ đề trừu tượng / diễn đạt khác chữ / sai một phần.
- Đo **Hit@1, Hit@3** và tỉ lệ `not_found` sai.
- Chạy sau mỗi lần đổi prompt hay trọng số. Nếu nhóm "diễn đạt khác chữ" thấp dù đã có LLM #1, đó là lúc làm P3.

---

## 7. Tài liệu và quy tắc phải sửa (theo quy trình của dự án)

| File | Sửa gì |
|---|---|
| `docs/exec-plans/active/fuzzy-book-search.md` | **Tạo đầu tiên**: Goal, Decisions (mục 2, 4.2, 4.5), Steps có checkbox, Check từng bước, theo khuôn của `harness.md` |
| `AGENTS.md` | Thêm layer `src/search/` vào luật layer và import; nới mục "không làm semantic search" cho plan này; ghi rõ tìm sách là **luồng riêng**, không phải loại câu hỏi thứ 3 của `answer_query`; thêm dòng vào bảng "Where to look"; thêm lệnh chạy |
| `ARCHITECTURE.md` | Thêm "Search data flow", layout `src/search/`, cập nhật "Current scope" |
| `.claude/skills/book-reader-search/` | Skill mới: `SKILL.md`, `references/coding.md`, `references/testing.md` (giống các layer khác) |
| `docs/Search_layer-design.md` | Ghi quyết định và cách chạy sau khi làm xong |
| `.claude/skills/database/references/schema.md`, `docs/database-design.md` | Bảng FTS, trigger, `book_profiles` |
| `docs/Tools_layer-design.md`, `docs/MCP_layer-design.md` | Nếu làm tool `search_content` |
| `CHANGELOG.md` | Thêm mục mới mỗi lần sửa |

---

## 8. Lộ trình làm việc đề xuất

| Bước | Việc | Kiểm tra xong |
|---|---|---|
| 0 | Duyệt các quyết định ở mục 9; tạo exec plan và skill; sửa `AGENTS.md`, `ARCHITECTURE.md` | Tài liệu nhất quán, chưa có code |
| 1 | DB: `chunks_fts`, trigger, rebuild, hàm `search_chunks_fts` cùng escape | `pytest tests/database` xanh; tìm không dấu chạy được |
| 2 | `src/search/`: schemas, validators, retriever (chưa LLM) | Test retriever với DB tạm |
| 3 | `query_expander` và `reranker` cùng prompt, `service.search_books`, `__main__` | Test với `FakeLlm`; thử `python -m src.search "..."` với Gemini thật |
| 4 | Demo: tab "Tìm sách" và nút chuyển sang tóm tắt hoặc xem trang | `pytest tests/demo -m "not ocr and not llm"`; thử trên trình duyệt |
| 5 | Bộ đánh giá phiên bản 1, đo Hit@k | Có số liệu nền |
| 6 | P2: `book_profiles`, `profiles_fts`, `build_profiles`, gộp điểm vào retriever | Hit@k nhóm "trừu tượng" tăng |
| 7 | (Tùy chọn) Tool `search_content` và MCP wrapper | `pytest tests/tools tests/mcp_server` |
| 8 | (Tùy chọn) Harness flow `search` có evaluator kiểm tra bằng chứng nguyên văn | `pytest tests/harness -m "not ocr and not llm"` |
| 9 | (Chỉ khi số liệu cần) P3 embedding và RRF | Hit@k nhóm "diễn đạt khác chữ" tăng |
| 10 | Cập nhật design doc, CHANGELOG; chuyển plan sang `completed/` | Đủ checklist |

---

## 9. Câu hỏi cần bạn quyết định trước khi viết plan

1. **Vị trí:** layer mới `src/search/` (khuyến nghị) hay thêm intent thứ 3 vào `answer_query`?
2. **Giai đoạn đầu** làm tới đâu: chỉ P1 (FTS + LLM, không dependency mới), hay làm luôn P2 (hồ sơ sách)?
3. **Hồ sơ sách** sinh bằng lệnh riêng (khuyến nghị) hay ngay trong ingestion?
4. **Ghi đè hồ sơ:** cho phép cập nhật hồ sơ khi chạy lại (`upsert`), hay chỉ tạo mới nếu chưa có?
5. **Tools/MCP:** có thêm tool `search_content` cho Claude Desktop trong plan này không?
6. **Harness:** có làm flow `search` trong plan này không, hay để plan sau?
7. **Embedding (P3):** đồng ý hoãn tới khi bộ đánh giá cho thấy cần không?
