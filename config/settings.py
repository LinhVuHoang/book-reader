from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_PATH = BASE_DIR / "data" / "book_reader.db"


def _load_env_file() -> None:
    configured = os.getenv("BOOK_READER_ENV_FILE")
    env_file = Path(configured).expanduser() if configured else BASE_DIR / ".env"
    if not env_file.is_absolute():
        env_file = BASE_DIR / env_file
    if not env_file.is_file():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if name and name not in os.environ:
            os.environ[name] = value


_load_env_file()


def _resolve_database_path() -> Path:
    configured = os.getenv("BOOK_READER_DB_PATH")
    if configured:
        path = Path(configured).expanduser()
        if not path.is_absolute():
            path = BASE_DIR / path
    else:
        path = DEFAULT_DATABASE_PATH
    return path.resolve()


DATABASE_PATH = _resolve_database_path()


def _resolve_tools_input_dir() -> Path:
    configured = os.getenv("TOOLS_INPUT_DIR", "data/inbox")
    path = Path(configured).expanduser()
    if not path.is_absolute():
        path = BASE_DIR / path
    return path.resolve()


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    return int(value) if value else default


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    return float(value) if value else default


CHUNK_SIZE = _env_int("BOOK_READER_CHUNK_SIZE", 1000)
CHUNK_OVERLAP = _env_int("BOOK_READER_CHUNK_OVERLAP", 200)
LOG_LEVEL = os.getenv("BOOK_READER_LOG_LEVEL", "INFO")
LOG_FILE = os.getenv("BOOK_READER_LOG_FILE", "logs/book_reader.log")

OCR_LANGUAGES = os.getenv("BOOK_READER_OCR_LANGUAGES", "vie+eng")
OCR_DPI = _env_int("BOOK_READER_OCR_DPI", 300)
OCR_MIN_CONFIDENCE = _env_float("BOOK_READER_OCR_MIN_CONFIDENCE", 80.0)
TESSERACT_CMD = os.getenv("TESSERACT_CMD") or None

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or None
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
LLM_TIMEOUT_SECONDS = _env_int("LLM_TIMEOUT_SECONDS", 60)
LLM_MAX_RETRIES = _env_int("LLM_MAX_RETRIES", 2)
QUERY_MAX_CHARS = _env_int("QUERY_MAX_CHARS", 2000)
CONTENT_MAX_CHARS = _env_int("CONTENT_MAX_CHARS", 200000)
SUMMARY_BATCH_CHARS = _env_int("SUMMARY_BATCH_CHARS", 100000)

DEMO_MAX_UPLOAD_MB = _env_int("DEMO_MAX_UPLOAD_MB", 50)
DEMO_MAX_IMAGES = _env_int("DEMO_MAX_IMAGES", 30)

TITLE_MAX_CHARS = _env_int("BOOK_READER_TITLE_MAX_CHARS", 100)

TOOLS_INPUT_DIR = _resolve_tools_input_dir()
TOOLS_MAX_FILE_MB = _env_int("TOOLS_MAX_FILE_MB", 100)
TOOLS_MAX_CHARS = _env_int("TOOLS_MAX_CHARS", 60000)
TOOLS_LIST_MAX_BOOKS = _env_int("TOOLS_LIST_MAX_BOOKS", 200)

HARNESS_BATCH_PAGES = _env_int("HARNESS_BATCH_PAGES", 10)
HARNESS_MAX_ROUNDS = _env_int("HARNESS_MAX_ROUNDS", 2)
HARNESS_MAX_LLM_CALLS = _env_int("HARNESS_MAX_LLM_CALLS", 40)
HARNESS_REDUCE_GROUP = _env_int("HARNESS_REDUCE_GROUP", 8)
HARNESS_EVAL_SAMPLE_BATCHES = _env_int("HARNESS_EVAL_SAMPLE_BATCHES", 3)
HARNESS_MIN_FAITHFULNESS = _env_int("HARNESS_MIN_FAITHFULNESS", 4)
HARNESS_MIN_COVERAGE = _env_int("HARNESS_MIN_COVERAGE", 3)
HARNESS_EVALUATOR_MODEL = os.getenv("HARNESS_EVALUATOR_MODEL") or None
HARNESS_CONTENT_MAX_CHARS = _env_int("HARNESS_CONTENT_MAX_CHARS", 200000)
