from __future__ import annotations

from src.generator.schemas import QueryResponse
from src.ingestion.errors import (
    DuplicateBookError,
    EmptyInputError,
    IngestionError,
    InvalidFormatError,
    LowConfidenceError,
    NoTextError,
    OcrEngineError,
    PdfReadError,
)

APP_TITLE = "Book Reader"
APP_HEADER = "Đọc sách PDF và đặt câu hỏi về nội dung"
TAB_INGEST = "Nạp sách"
TAB_ASK = "Đặt câu hỏi"

SIDEBAR_HEADER = "Thư viện"
LIBRARY_HEADER = "Các sách đã nạp"
NO_BOOKS = "Chưa có sách nào. Hãy nạp một cuốn sách ở tab \"Nạp sách\"."
REFRESH_BUTTON = "Làm mới thư viện"
KEY_STATUS_READY = "Gemini: đã cấu hình khóa API"
KEY_STATUS_MISSING = "Gemini: chưa có khóa API"
OCR_STATUS = "OCR: ngôn ngữ {languages}, ngưỡng tối thiểu {threshold:g}/100"

INGEST_HEADER = "Nạp một cuốn sách"
INGEST_HELP = (
    "Chọn một file PDF, hoặc chọn từ một đến {max_images} ảnh để gộp thành một cuốn sách. "
    "Giới hạn mỗi file: {max_mb} MB."
)
UPLOADER_LABEL = "Chọn PDF hoặc ảnh"
UPLOADER_HELP = (
    "Các ảnh sẽ trở thành các trang theo thứ tự tên file. "
    "Tên sách bên dưới sẽ được dùng làm tiêu đề đã lưu."
)
BOOK_NAME_LABEL = "Tên sách (bắt buộc)"
BOOK_NAME_HELP = "Dùng cho cả PDF và ảnh; đây là tiêu đề được lưu trong thư viện."
CHUNK_EXPANDER = "Tùy chọn chia đoạn"
CHUNK_SIZE_LABEL = "Kích thước đoạn (ký tự)"
OVERLAP_LABEL = "Độ chồng đoạn (ký tự)"
INGEST_SUBMIT = "Nạp sách"
INGEST_SPINNER = "Đang xử lý sách; OCR có thể mất vài phút..."
INGEST_SUCCESS = "Nạp sách thành công."
METRIC_TOTAL_PAGES = "Tổng số trang"
METRIC_TEXT_PAGES = "Trang đọc được từ văn bản"
METRIC_OCR_PAGES = "Trang đọc bằng OCR"
METRIC_EMPTY_PAGES = "Trang trống"
METRIC_MEAN_CONFIDENCE = "Độ tin cậy OCR trung bình"
DETAILS_EXPANDER = "Chi tiết từng trang"
TABLE_PAGE = "Trang"
TABLE_METHOD = "Cách đọc"
TABLE_CONFIDENCE = "Độ tin cậy"
METHOD_TEXT = "văn bản"
METHOD_OCR = "OCR"
METHOD_EMPTY = "không có"
STORED_TITLE = "Tiêu đề đã lưu: {title}"
STORED_ID = "Mã sách: {book_id}"
TITLE_HINT = "Khi đặt câu hỏi, hãy dùng tiêu đề này."

ASK_HEADER = "Đặt câu hỏi về sách"
KEY_WARNING = (
    "Chưa có GEMINI_API_KEY. Hãy đặt biến môi trường GEMINI_API_KEY hoặc ghi vào file .env "
    "trong thư mục dự án, rồi khởi động lại ứng dụng. Tab nạp sách vẫn dùng được."
)
ASK_EXAMPLES_TITLE = "Ví dụ"
EXAMPLE_SUMMARY_WHOLE = "Tóm tắt sách {title}"
EXAMPLE_SUMMARY_RANGE = "Tóm tắt sách {title} trang {start} đến {end}"
EXAMPLE_CONTENT_RANGE = "Cho nội dung sách {title} trang {start} đến {end}"
EXAMPLE_CONTENT_WHOLE = "Cho nội dung sách {title}"
EXAMPLE_TITLE_FALLBACK = "Tên sách"
QUESTION_LABEL = "Câu hỏi của bạn"
QUESTION_HELP = (
    "Chỉ hỗ trợ tóm tắt hoặc lấy nội dung của toàn sách, một trang hoặc một đoạn trang."
)
ASK_SUBMIT = "Gửi câu hỏi"
ASK_SPINNER = "Đang tìm câu trả lời..."
ANSWER_HEADER_CONTENT = "Nội dung: {title}, trang {start} đến {end}"
ANSWER_HEADER_SUMMARY = "Tóm tắt: {title}, trang {start} đến {end}"
ANSWER_TEXT_LABEL = "Nội dung đã trả về"
DOWNLOAD_LABEL = "Tải nội dung (.txt)"
DOWNLOAD_FILE_NAME = "{title}_pages_{start}_{end}.txt"
WARNINGS_HEADER = "Lưu ý"
TRUNCATED_INFO = (
    "Nội dung bị cắt tại giới hạn. Để đọc tiếp, bắt đầu từ trang {next_page}."
)
CONTINUE_BUTTON = "Đọc tiếp từ trang {next_page}"
AMBIGUOUS_HEADER = "Nhiều sách trùng tên:"
AMBIGUOUS_EXPLANATION = "Hãy ghi rõ tên sách hơn trong câu hỏi."
UNSUPPORTED_EXAMPLES = (
    "Câu hỏi được hỗ trợ: \"Tóm tắt sách X\" hoặc "
    "\"Cho nội dung sách X trang 3 đến 5\"."
)
TABLE_BOOK_ID = "Mã sách"
TABLE_TITLE = "Tiêu đề"
TABLE_TOTAL_PAGES = "Số trang"

VALIDATION_MESSAGES = {
    "no_file": "Chưa chọn file nào.",
    "empty_file": "Có một file trống. Hãy chọn file khác.",
    "unsupported_type": "Định dạng file không được hỗ trợ. Chọn PDF hoặc ảnh.",
    "mixed_types": "Không trộn PDF và ảnh trong cùng một lần nạp.",
    "too_many_pdfs": "Chỉ nạp được một file PDF mỗi lần.",
    "too_many_images": "Số ảnh vượt quá giới hạn cho phép.",
    "file_too_large": "Một file vượt quá giới hạn kích thước cho phép.",
    "not_a_pdf": "File có đuôi .pdf nhưng không phải là PDF hợp lệ.",
    "invalid_book_name": "Tên sách phải có từ 1 đến 100 ký tự.",
    "invalid_chunk_settings": (
        "Kích thước đoạn phải lớn hơn 0 và độ chồng đoạn phải không âm, nhỏ hơn kích thước đoạn."
    ),
    "empty_question": "Hãy nhập một câu hỏi.",
    "question_too_long": "Câu hỏi quá dài. Hãy rút gọn lại.",
    "busy": "Có một file đang được xử lý. Vui lòng thử lại sau ít phút.",
    "internal_error": "Đã xảy ra lỗi. Vui lòng thử lại sau.",
    "generic_error": "Dữ liệu chưa hợp lệ. Vui lòng kiểm tra lại.",
}

INGESTION_MESSAGES = {
    "invalid_format": "File không hợp lệ. Chỉ nhận PDF hoặc ảnh được chuyển thành PDF.",
    "empty_input": "File trống hoặc PDF không có trang nào.",
    "pdf_read": "Không đọc được file PDF; file có thể bị hỏng hoặc được bảo vệ.",
    "duplicate_book": "Sách này đã có trong thư viện.",
    "no_text": "Không tìm thấy văn bản của sách này.",
    "ocr_engine": (
        "OCR chưa sẵn sàng. Hãy kiểm tra Tesseract và dữ liệu ngôn ngữ vie, eng."
    ),
    "ingestion_error": "Không nạp được sách này. Vui lòng thử lại.",
}

RESPONSE_MESSAGES = {
    "invalid_query": "Câu hỏi không hợp lệ. Hãy nhập lại.",
    "parse_error": "Không hiểu được câu hỏi. Hãy viết lại rõ hơn.",
    "unsupported_request": UNSUPPORTED_EXAMPLES,
    "invalid_page_range": "Phạm vi trang không hợp lệ.",
    "book_not_found": "Không tìm thấy sách với tiêu đề này trong thư viện.",
    "ambiguous_book": AMBIGUOUS_EXPLANATION,
    "book_not_ready": "Sách này chưa sẵn sàng để trả lời. Hãy nạp lại hoặc thử sau.",
    "page_out_of_range": "Số trang nằm ngoài phạm vi của sách.",
    "empty_content": "Phạm vi trang này không có nội dung để trả lời.",
    "llm_error": "Dịch vụ tóm tắt đang gặp sự cố. Vui lòng thử lại sau.",
    "config_error": "Chưa cấu hình GEMINI_API_KEY. Hãy đặt khóa API rồi khởi động lại.",
    "internal_error": "Đã xảy ra lỗi. Vui lòng thử lại sau.",
}


def validation_message(code: str) -> str:
    return VALIDATION_MESSAGES.get(code, VALIDATION_MESSAGES["generic_error"])


def message_for_code(code: str | None) -> str:
    if code is None:
        return VALIDATION_MESSAGES["generic_error"]
    for messages in (VALIDATION_MESSAGES, INGESTION_MESSAGES, RESPONSE_MESSAGES):
        if code in messages:
            return messages[code]
    return VALIDATION_MESSAGES["generic_error"]


def _format_score(value: float) -> str:
    return f"{value:g}"


def message_for_exception(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, LowConfidenceError):
        message = (
            f"Trang {exc.page_number} chỉ đạt {_format_score(exc.confidence)}/100; "
            f"mức tối thiểu là {_format_score(exc.threshold)}/100. "
            "Không có dữ liệu nào được lưu. Hãy dùng bản scan rõ hơn."
        )
        return "low_confidence", message
    if isinstance(exc, InvalidFormatError):
        return "invalid_format", INGESTION_MESSAGES["invalid_format"]
    if isinstance(exc, EmptyInputError):
        return "empty_input", INGESTION_MESSAGES["empty_input"]
    if isinstance(exc, PdfReadError):
        return "pdf_read", INGESTION_MESSAGES["pdf_read"]
    if isinstance(exc, DuplicateBookError):
        return "duplicate_book", INGESTION_MESSAGES["duplicate_book"]
    if isinstance(exc, NoTextError):
        return "no_text", INGESTION_MESSAGES["no_text"]
    if isinstance(exc, OcrEngineError):
        return "ocr_engine", INGESTION_MESSAGES["ocr_engine"]
    if isinstance(exc, IngestionError):
        return "ingestion_error", INGESTION_MESSAGES["ingestion_error"]
    return "internal_error", VALIDATION_MESSAGES["internal_error"]


def message_for_response(response: QueryResponse) -> str:
    return RESPONSE_MESSAGES.get(
        response.error_code or "", VALIDATION_MESSAGES["generic_error"]
    )


def page_range_text(start: int | None, end: int | None) -> str:
    return f"{start if start is not None else '?'} đến {end if end is not None else '?'}"


def continuation_question(title: str, next_page: int) -> str:
    return EXAMPLE_CONTENT_RANGE.format(
        title=title, start=next_page, end=next_page
    )


TAB_HARNESS = "3. Harness"
HARNESS_HEADER = "Harness: planner, generator, evaluator"
HARNESS_HELP = (
    "Mỗi lần chạy có ba bước: lập kế hoạch, thực thi qua công cụ, rồi kiểm chứng "
    "kết quả. Kết quả chỉ được coi là đã kiểm chứng khi bước kiểm chứng đạt."
)
HARNESS_MODE_LABEL = "Chọn luồng"
HARNESS_MODE_LIBRARY = "Thư viện"
HARNESS_MODE_INGEST = "Nạp sách"
HARNESS_MODE_READ = "Đọc sách"
HARNESS_TITLE_FILTER_LABEL = "Lọc theo tiêu đề (không bắt buộc)"
HARNESS_ONLY_COMPLETED_LABEL = "Chỉ sách đã xử lý xong"
HARNESS_RUN_LIBRARY = "Chạy luồng thư viện"
HARNESS_PDF_LABEL = "Chọn một file PDF"
HARNESS_TITLE_LABEL = "Tiêu đề (không bắt buộc)"
HARNESS_RUN_INGEST = "Chạy luồng nạp sách"
HARNESS_REQUEST_LABEL = "Yêu cầu đọc sách"
HARNESS_REQUEST_HELP = (
    "Ví dụ: \"Tóm tắt sách X trang 1 đến 10\" hoặc \"Cho nội dung sách X\"."
)
HARNESS_RUN_READ = "Chạy luồng đọc sách"
HARNESS_READ_KEY_WARNING = (
    "Luồng đọc cần GEMINI_API_KEY. Hai luồng còn lại vẫn dùng được."
)
HARNESS_EXAMPLES_TITLE = "Ví dụ yêu cầu"
HARNESS_PROGRESS = "Đang chạy harness..."
HARNESS_STATUS_LABEL = "Trạng thái"
HARNESS_PLANNER_EXPANDER = "Planner: kế hoạch"
HARNESS_GENERATOR_EXPANDER = "Generator: kết quả thực thi"
HARNESS_EVALUATOR_EXPANDER = "Evaluator: kiểm chứng"
HARNESS_BOOKS_HEADER = "Sách trong thư viện"
HARNESS_CHECKS_HEADER = "Các bước kiểm tra"
HARNESS_SCORES_HEADER = "Điểm"
HARNESS_CHECK_NAME = "Bước kiểm tra"
HARNESS_CHECK_PASSED = "Đạt"
HARNESS_CHECK_DETAIL = "Chi tiết"
HARNESS_TOOL_CALLS = "Số lần gọi công cụ"
HARNESS_LLM_CALLS = "Số lần gọi LLM"
HARNESS_ROUNDS = "Số vòng"
HARNESS_SECONDS = "Thời gian (giây)"
HARNESS_PAGES_READ = "Số trang đã đọc"
HARNESS_NOT_VERIFIED = (
    "Kết quả này chưa đạt kiểm chứng. Nội dung bên dưới chỉ để tham khảo."
)
HARNESS_AMBIGUOUS_HEADER = "Nhiều sách trùng tên. Hãy chọn một sách:"
HARNESS_AMBIGUOUS_CHOOSE = "Chạy lại với sách đã chọn"
HARNESS_INGEST_DETAILS = "Chi tiết lần nạp sách"

HARNESS_STAGE_NAMES = {
    "planner": "Lập kế hoạch",
    "generator": "Thực thi",
    "evaluator": "Kiểm chứng",
}

HARNESS_STATUS_NAMES = {
    "passed": "Đã kiểm chứng",
    "failed": "Chưa đạt kiểm chứng",
    "rejected": "Bị từ chối",
    "error": "Lỗi",
}

HARNESS_CHECK_NAMES = {
    "tool_ok": "Công cụ chạy thành công",
    "count_matches": "Số sách khớp",
    "filter_respected": "Đúng bộ lọc",
    "no_deleted_books": "Không có sách đã xóa",
    "matches_database": "Khớp cơ sở dữ liệu",
    "ordered_by_id": "Đúng thứ tự mã sách",
    "book_exists_completed": "Sách tồn tại và đã xử lý xong",
    "book_in_database": "Sách có trong cơ sở dữ liệu",
    "title_as_requested": "Đúng tiêu đề",
    "page_count_matches": "Đủ số trang",
    "page_methods_valid": "Cách đọc từng trang hợp lệ",
    "ocr_confidence_valid": "Độ tin cậy OCR hợp lệ",
    "report_matches_database": "Báo cáo khớp cơ sở dữ liệu",
    "chunks_contiguous": "Các đoạn liên tục",
    "chunk_offsets_valid": "Vị trí đoạn hợp lệ",
    "chunks_reconstruct": "Ghép lại đúng văn bản đoạn",
    "pages_fully_covered": "Phủ đủ toàn bộ trang",
    "books_unchanged": "Không thay đổi thư viện",
    "failure_is_clean": "Không để lại dữ liệu dở",
    "all_batches_done": "Đủ các lô",
    "pages_exactly_once": "Mỗi trang đọc một lần",
    "no_tool_errors": "Không có lỗi công cụ",
    "truncation_consistent": "Cắt nội dung nhất quán",
    "content_present": "Có nội dung",
    "within_max_chars": "Trong giới hạn ký tự",
    "verbatim_matches_database": "Khớp nguyên văn cơ sở dữ liệu",
    "summary_not_empty": "Tóm tắt không trống",
    "summary_shorter_than_source": "Tóm tắt ngắn hơn nguồn",
    "citations_in_range": "Trích dẫn đúng phạm vi",
}

HARNESS_MESSAGES = {
    "file_not_found": "Không tìm thấy file trong thư mục đầu vào.",
    "path_not_allowed": "Đường dẫn file không được phép.",
    "invalid_format": "Chỉ nhận file PDF hợp lệ.",
    "empty_input": "File trống.",
    "file_too_large": "File vượt quá giới hạn kích thước.",
    "pdf_unreadable": "Không đọc được file PDF.",
    "duplicate_book": "Sách này đã có trong thư viện.",
    "invalid_title": "Tiêu đề không hợp lệ.",
    "invalid_request": "Yêu cầu không hợp lệ.",
    "unsupported_request": "Yêu cầu này chưa được hỗ trợ.",
    "parse_error": "Không hiểu được yêu cầu.",
    "book_not_found": "Không tìm thấy sách trong thư viện.",
    "ambiguous_book": "Có nhiều sách trùng tên. Hãy chọn một sách.",
    "book_not_ready": "Sách chưa sẵn sàng.",
    "invalid_page_range": "Phạm vi trang không hợp lệ.",
    "page_out_of_range": "Số trang nằm ngoài phạm vi của sách.",
    "too_many_batches": "Yêu cầu quá nhiều trang. Hãy chọn ít trang hơn.",
    "tool_error": "Công cụ báo lỗi khi thực thi.",
    "llm_error": "Dịch vụ Gemini gặp sự cố.",
    "config_error": "Chưa cấu hình GEMINI_API_KEY.",
    "budget_exceeded": "Đã dùng hết hạn mức gọi LLM cho lần chạy này.",
    "evaluator_error": "Bước kiểm chứng gặp lỗi.",
    "internal_error": "Đã xảy ra lỗi. Vui lòng thử lại sau.",
}


def message_for_harness(code: str | None, details=None) -> str:
    if code == "tool_error" and isinstance(details, dict):
        inner = details.get("error_code")
        if inner in INGESTION_MESSAGES:
            return INGESTION_MESSAGES[inner]
    if code == "busy":
        return VALIDATION_MESSAGES["busy"]
    if code is None:
        return VALIDATION_MESSAGES["generic_error"]
    return HARNESS_MESSAGES.get(code, VALIDATION_MESSAGES["generic_error"])
