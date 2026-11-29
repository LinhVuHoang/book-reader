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
