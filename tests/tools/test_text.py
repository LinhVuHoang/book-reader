from src.tools.text import normalize_text


def test_normalize_text_removes_accents_and_lowercases() -> None:
    assert normalize_text("Đắc Nhân Tâm") == "dac nhan tam"


def test_normalize_text_collapses_whitespace() -> None:
    assert normalize_text("  Python   Cơ   Bản  ") == "python co ban"
