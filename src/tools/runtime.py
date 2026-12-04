from __future__ import annotations

import logging
import re
import threading
import time
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from typing import Any, Callable, Iterator, TypeVar

from config import settings
from src.database.init_db import init_db

from .schemas import ErrorResult, ToolFailure

logger = logging.getLogger(__name__)

_F = TypeVar("_F", bound=Callable[..., dict[str, Any]])
_FILE_NAME_FIELD = re.compile(
    r"file_name=.*?(?=\s+[A-Za-z_][A-Za-z0-9_]*=|\s*$)"
)
_initialized_paths: set[Path] = set()
_initialization_lock = threading.Lock()


def get_db_path() -> Path:
    return settings.DATABASE_PATH


def get_input_dir() -> Path:
    path = Path(settings.TOOLS_INPUT_DIR).expanduser()
    if not path.is_absolute():
        path = settings.BASE_DIR / path
    resolved = path.resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def get_ocr_engine() -> Any | None:
    return None


def ensure_ready() -> None:
    path = get_db_path().resolve()
    with _initialization_lock:
        if path in _initialized_paths:
            return
        init_db(path)
        _initialized_paths.add(path)


class _IngestionPrivacyFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.name != "src.ingestion" and not record.name.startswith(
            "src.ingestion."
        ):
            return True

        message = record.getMessage()
        redacted = _FILE_NAME_FIELD.sub("file_name=<redacted>", message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        if record.exc_info is not None:
            record.exc_info = None
            record.exc_text = None
        return True


@contextmanager
def _redact_ingestion_logging() -> Iterator[None]:
    private_filter = _IngestionPrivacyFilter()
    handlers = list(logging.getLogger().handlers)
    for handler in handlers:
        handler.addFilter(private_filter)
    try:
        yield
    finally:
        for handler in handlers:
            handler.removeFilter(private_filter)


def _error_result(exc: ToolFailure) -> dict[str, Any]:
    return ErrorResult(
        error_code=exc.error_code,
        message=exc.message,
        details=exc.details,
    ).model_dump(exclude_none=True)


def tool_call(name: str) -> Callable[[_F], _F]:
    def decorator(func: _F) -> _F:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> dict[str, Any]:
            logger.info("tool started name=%s", name)
            started = time.perf_counter()
            status = "error"
            error_code: str | None = None
            try:
                ensure_ready()
                result = func(*args, **kwargs)
                status = str(result.get("status", "error"))
                error_code = result.get("error_code")
                if status == "error":
                    logger.warning(
                        "tool returned error name=%s error_code=%s",
                        name,
                        error_code,
                    )
                return result
            except ToolFailure as exc:
                status = "error"
                error_code = exc.error_code
                logger.warning(
                    "tool returned error name=%s error_code=%s",
                    name,
                    error_code,
                )
                return _error_result(exc)
            except Exception:
                status = "error"
                error_code = "internal_error"
                logger.exception("tool failed name=%s", name)
                return ErrorResult(
                    error_code="internal_error",
                    message="Something went wrong while running the tool.",
                ).model_dump(exclude_none=True)
            finally:
                logger.info(
                    "tool finished name=%s status=%s error_code=%s seconds=%.3f",
                    name,
                    status,
                    error_code,
                    time.perf_counter() - started,
                )

        return wrapper  # type: ignore[return-value]

    return decorator
