from __future__ import annotations

import unicodedata


def normalize_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    without_marks = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    latin_d = without_marks.replace("đ", "d").replace("Đ", "d")
    return " ".join(latin_d.lower().split())
