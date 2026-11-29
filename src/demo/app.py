from __future__ import annotations

import logging
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import streamlit as st

from config import settings
from config.logging_config import setup_logging
from src.database.init_db import init_db
from src.demo import messages, services, validation
from src.demo.services import UploadedItem
from src.generator.schemas import QueryResponse
from src.ingestion.validators import IMAGE_SUFFIXES

logger = logging.getLogger(__name__)

st.set_page_config(page_title=messages.APP_TITLE, layout="wide")


@st.cache_resource
def startup(db_path: Path, log_file: str, key_present: bool) -> None:
    setup_logging(log_file=log_file)
    init_db(db_path)
    if not key_present:
        logger.warning("api key missing at startup")


def _library_rows() -> list[dict[str, object]]:
    return [
        {
            messages.TABLE_BOOK_ID: book.book_id,
            messages.TABLE_TITLE: book.title,
            messages.TABLE_TOTAL_PAGES: book.total_pages,
        }
        for book in services.list_library()
    ]


def _render_sidebar() -> None:
    with st.sidebar:
        st.header(messages.SIDEBAR_HEADER)
        st.subheader(messages.LIBRARY_HEADER)
        rows = _library_rows()
        if rows:
            st.table(rows)
        else:
            st.info(messages.NO_BOOKS)
        if st.button(messages.REFRESH_BUTTON):
            st.rerun()
        status = (
            messages.KEY_STATUS_READY
            if services.generator_available()
            else messages.KEY_STATUS_MISSING
        )
        st.caption(status)
        st.caption(
            messages.OCR_STATUS.format(
                languages=settings.OCR_LANGUAGES,
                threshold=settings.OCR_MIN_CONFIDENCE,
            )
        )


def _sync_book_name_from_uploads() -> None:
    uploads = st.session_state.get("uploads") or []
    signature = tuple((item.name, item.size) for item in uploads)
    if st.session_state.get("upload_signature") == signature:
        return
    st.session_state["upload_signature"] = signature
    if not uploads or not all(
        Path(item.name).suffix.lower() in IMAGE_SUFFIXES for item in uploads
    ):
        return
    suggested = Path(uploads[0].name).stem
    current = st.session_state.get("book_name", "")
    previous_auto = st.session_state.get("auto_book_name")
    if current == "" or current == previous_auto:
        st.session_state["book_name"] = suggested
        st.session_state["auto_book_name"] = suggested


def _render_ingest_result() -> None:
    result = st.session_state.get("ingest_result")
    if result is None:
        return
    if result.status == "error":
        st.error(result.message or messages.VALIDATION_MESSAGES["generic_error"])
        return

    book = result.book
    if book is None:
        st.error(messages.VALIDATION_MESSAGES["generic_error"])
        return

    st.success(messages.INGEST_SUCCESS)
    st.caption(messages.STORED_TITLE.format(title=book.title))
    st.caption(messages.STORED_ID.format(book_id=book.book_id))
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric(messages.METRIC_TOTAL_PAGES, book.total_pages)
    col2.metric(messages.METRIC_TEXT_PAGES, book.text_pages)
    col3.metric(messages.METRIC_OCR_PAGES, book.ocr_pages)
    col4.metric(messages.METRIC_EMPTY_PAGES, book.empty_pages)
    confidence = (
        messages.METHOD_EMPTY
        if book.mean_ocr_confidence is None
        else f"{book.mean_ocr_confidence:.1f}%"
    )
    col5.metric(messages.METRIC_MEAN_CONFIDENCE, confidence)
    with st.expander(messages.DETAILS_EXPANDER):
        st.table(
            [
                {
                    messages.TABLE_PAGE: page.page_number,
                    messages.TABLE_METHOD: (
                        messages.METHOD_OCR
                        if page.method == "ocr"
                        else messages.METHOD_TEXT
                    ),
                    messages.TABLE_CONFIDENCE: (
                        messages.METHOD_EMPTY
                        if page.confidence is None
                        else f"{page.confidence:.1f}%"
                    ),
                }
                for page in book.pages
            ]
        )
    st.info(messages.TITLE_HINT)


def _render_ingestion_tab() -> None:
    st.header(messages.INGEST_HEADER)
    st.markdown(
        messages.INGEST_HELP.format(
            max_images=settings.DEMO_MAX_IMAGES,
            max_mb=settings.DEMO_MAX_UPLOAD_MB,
        )
    )
    _sync_book_name_from_uploads()
    with st.form("ingest_form"):
        uploads = st.file_uploader(
            messages.UPLOADER_LABEL,
            type=["pdf", *sorted(IMAGE_SUFFIXES)],
            accept_multiple_files=True,
            help=messages.UPLOADER_HELP,
            key="uploads",
        )
        st.text_input(messages.BOOK_NAME_LABEL, help=messages.BOOK_NAME_HELP, key="book_name")
        with st.expander(messages.CHUNK_EXPANDER):
            chunk_size = st.number_input(
                messages.CHUNK_SIZE_LABEL,
                min_value=0,
                value=settings.CHUNK_SIZE,
                step=1,
            )
            overlap_size = st.number_input(
                messages.OVERLAP_LABEL,
                min_value=-1000,
                value=settings.CHUNK_OVERLAP,
                step=1,
            )
        submitted = st.form_submit_button(messages.INGEST_SUBMIT, key="ingest_submit")

    if submitted:
        try:
            items = [
                UploadedItem(item.name, item.getvalue()) for item in (uploads or [])
            ]
            kind = validation.validate_uploads(
                [(item.name, item.data) for item in items],
                settings.DEMO_MAX_UPLOAD_MB,
                settings.DEMO_MAX_IMAGES,
            )
            book_name = validation.validate_book_name(st.session_state["book_name"])
            cleaned_chunk, cleaned_overlap = validation.validate_chunk_settings(
                chunk_size, overlap_size
            )
        except validation.DemoValidationError as exc:
            logger.warning("validation failed code=%s", exc.code)
            st.error(messages.validation_message(exc.code))
        else:
            with st.spinner(messages.INGEST_SPINNER):
                st.session_state["ingest_result"] = services.ingest_upload(
                    items,
                    kind,
                    book_name,
                    cleaned_chunk,
                    cleaned_overlap,
                )

    _render_ingest_result()


def _set_question(value: str) -> None:
    st.session_state["question"] = value


def _page_label(value: int | None) -> str:
    return "?" if value is None else str(value)


def _default_title() -> str:
    books = services.list_library()
    return books[0].title if books else messages.EXAMPLE_TITLE_FALLBACK


def _render_examples(title: str, disabled: bool) -> None:
    st.caption(messages.ASK_EXAMPLES_TITLE)
    examples = [
        (
            "summary_whole",
            messages.EXAMPLE_SUMMARY_WHOLE.format(title=title),
        ),
        (
            "summary_range",
            messages.EXAMPLE_SUMMARY_RANGE.format(title=title, start=3, end=5),
        ),
        (
            "content_range",
            messages.EXAMPLE_CONTENT_RANGE.format(title=title, start=3, end=5),
        ),
        (
            "content_whole",
            messages.EXAMPLE_CONTENT_WHOLE.format(title=title),
        ),
    ]
    columns = st.columns(2)
    for index, (key, question) in enumerate(examples):
        columns[index % 2].button(
            question,
            key=key,
            disabled=disabled,
            on_click=_set_question,
            args=(question,),
        )


def _render_error_answer(response: QueryResponse) -> None:
    st.error(messages.message_for_response(response))
    if response.error_code == "unsupported_request":
        st.info(messages.UNSUPPORTED_EXAMPLES)
    if response.error_code == "ambiguous_book" and response.candidates:
        st.subheader(messages.AMBIGUOUS_HEADER)
        st.table(
            [
                {
                    messages.TABLE_BOOK_ID: book.book_id,
                    messages.TABLE_TITLE: book.title,
                    messages.TABLE_TOTAL_PAGES: book.total_pages,
                }
                for book in response.candidates
            ]
        )


def _render_warnings(response: QueryResponse) -> None:
    if not response.warnings:
        return
    with st.expander(messages.WARNINGS_HEADER):
        for warning in response.warnings:
            st.warning(warning)


def _render_answer() -> None:
    response = st.session_state.get("answer")
    if response is None:
        return
    if response.status == "error":
        _render_error_answer(response)
        return

    title = response.book.title if response.book else messages.EXAMPLE_TITLE_FALLBACK
    start = _page_label(response.start_page)
    end = _page_label(response.end_page)
    if response.intent == "summarize":
        st.header(messages.ANSWER_HEADER_SUMMARY.format(title=title, start=start, end=end))
        st.markdown(response.summary or "")
    else:
        st.header(messages.ANSWER_HEADER_CONTENT.format(title=title, start=start, end=end))
        content = response.content or ""
        st.text_area(
            messages.ANSWER_TEXT_LABEL,
            value=content,
            height=400,
            disabled=True,
            key="answer_content",
        )
        st.download_button(
            messages.DOWNLOAD_LABEL,
            data=content.encode("utf-8"),
            file_name=messages.DOWNLOAD_FILE_NAME.format(
                title=services.safe_stem(title), start=start, end=end
            ),
            mime="text/plain",
        )
        if response.truncated and response.next_page is not None:
            next_page = response.next_page
            st.info(messages.TRUNCATED_INFO.format(next_page=next_page))
            st.button(
                messages.CONTINUE_BUTTON.format(next_page=next_page),
                key="continue_question",
                on_click=_set_question,
                args=(messages.continuation_question(title, next_page),),
            )
    _render_warnings(response)


def _render_questions_tab() -> None:
    st.header(messages.ASK_HEADER)
    available = services.generator_available()
    if not available:
        st.warning(messages.KEY_WARNING)
    _render_examples(_default_title(), disabled=not available)
    with st.form("ask_form"):
        question = st.text_area(
            messages.QUESTION_LABEL,
            help=messages.QUESTION_HELP,
            key="question",
            height=120,
        )
        submitted = st.form_submit_button(
            messages.ASK_SUBMIT, key="ask_submit", disabled=not available
        )

    if submitted and not available:
        st.warning(messages.KEY_WARNING)
    elif submitted:
        try:
            cleaned = validation.validate_question(question, settings.QUERY_MAX_CHARS)
        except validation.DemoValidationError as exc:
            logger.warning("validation failed code=%s", exc.code)
            st.error(messages.validation_message(exc.code))
        else:
            with st.spinner(messages.ASK_SPINNER):
                st.session_state["answer"] = services.ask(cleaned)

    _render_answer()


def main() -> None:
    startup(services.get_db_path(), settings.LOG_FILE, services.generator_available())
    try:
        st.title(messages.APP_TITLE)
        st.markdown(messages.APP_HEADER)
        _render_sidebar()
        ingest_tab, ask_tab = st.tabs([messages.TAB_INGEST, messages.TAB_ASK])
        with ingest_tab:
            _render_ingestion_tab()
        with ask_tab:
            _render_questions_tab()
    except Exception as exc:
        logger.exception("render failed error_type=%s", type(exc).__name__)
        st.error(messages.VALIDATION_MESSAGES["internal_error"])


main()
