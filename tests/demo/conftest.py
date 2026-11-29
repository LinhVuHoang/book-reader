from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from config.logging_config import HANDLER_TAG
from src.database.init_db import init_db


@pytest.fixture(autouse=True)
def clean_demo_logging() -> Iterator[None]:
    root = logging.getLogger()
    previous_level = root.level
    yield
    for handler in list(root.handlers):
        if getattr(handler, HANDLER_TAG, False):
            root.removeHandler(handler)
            handler.close()
    root.setLevel(previous_level)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "demo.db"
    init_db(path)
    return path
