from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

from config import settings
from src.database import repository
from src.database.repository import ChunkData, PageChunkData
from src.generator.gemini_client import ConfigError as GeneratorConfigError
from src.harness.errors import BudgetExceededError
from src.harness.llm import BudgetedLlm, CallBudget, build_llms
from src.harness.readonly import ReadOnlyRepo
from src.harness.staging import stage_pdf, unstage
from src.harness.text import normalize_text
from src.harness.tool_client import DirectToolClient
from src.tools.registry import TOOLS, ToolSpec

HARNESS_DIR = Path(__file__).resolve().parents[2] / "src" / "harness"
WRITE_PATTERNS = (
    r"\bcreate_\w+",
    r"\binsert_\w+",
    r"\bupdate_\w+",
    r"\bdelete_\w+",
    r"\bsoft_delete\w*",
    r"\.commit\(",
    r"\bexecutescript\b",
    r"\bINSERT\b",
    r"\bUPDATE\b",
    r"\bDELETE\b",
)


def test_normalize_text_handles_case_accents_and_d() -> None:
    assert normalize_text("  Đắc   Nhân Tâm ") == "dac nhan tam"
    assert normalize_text("PyThOn Cơ Bản") == "python co ban"
    assert normalize_text("SÁCH") == "sach"


def test_direct_tool_client_calls_real_tool() -> None:
    client = DirectToolClient()
    result = client.call("list_books", {"title_contains": None})
    assert result["status"] == "ok"
    assert client.calls == 1


def test_direct_tool_client_passes_error_dict_through() -> None:
    client = DirectToolClient()
    result = client.call("get_pages", {"title": "khong co sach nay"})
    assert result["status"] == "error"
    assert result["error_code"] == "book_not_found"


def test_direct_tool_client_rejects_unknown_tool() -> None:
    client = DirectToolClient()
    with pytest.raises(ValueError):
        client.call("does_not_exist", {})


def test_direct_tool_client_rejects_bad_result(monkeypatch) -> None:
    monkeypatch.setitem(
        TOOLS,
        "broken",
        ToolSpec(name="broken", description="", func=lambda: "nope", params=()),
    )
    client = DirectToolClient()
    with pytest.raises(ValueError):
        client.call("broken", {})


def test_readonly_repo_reads_books_pages_and_chunks(
    db_path: Path, library
) -> None:
    repo = ReadOnlyRepo(db_path)
    books = repo.list_books()
    assert {book.id for book in books} >= {library.main.id}
    assert repo.get_book(library.main.id).title == "Đắc Nhân Tâm"
    assert repo.find_book_by_hash("hash-dac").id == library.main.id
    assert repo.find_book_by_hash("missing") is None

    pages = repo.get_pages(library.main.id, 1, 3)
    assert [page.page_number for page in pages] == [1, 2, 3]

    chunks = repository.insert_chunks(
        library.main.id,
        [ChunkData(0, "hello world"), ChunkData(1, "world again")],
        db_path,
    )
    repository.insert_page_chunks(
        [
            PageChunkData(pages[0].id, chunks[0].id, 0, 5),
            PageChunkData(pages[0].id, chunks[1].id, 5, 11),
        ],
        db_path,
    )

    chunks_of_page = repo.chunks_of_page(pages[0].id)
    assert [item.chunk.id for item in chunks_of_page] == [chunks[0].id, chunks[1].id]
    pages_of_chunk = repo.pages_of_chunk(chunks[0].id)
    assert pages_of_chunk[0].page.id == pages[0].id
    assert pages_of_chunk[0].start_offset == 0
    assert [chunk.id for chunk in repo.chunks_of_book(library.main.id)] == [
        chunks[0].id,
        chunks[1].id,
    ]


def test_harness_sources_have_no_write_calls() -> None:
    for path in HARNESS_DIR.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for pattern in WRITE_PATTERNS:
            assert re.search(pattern, text) is None, (
                f"{path.name} contains forbidden write pattern {pattern!r}"
            )


def test_harness_imports_are_restricted() -> None:
    allowed_src_prefixes = (
        "src.tools",
        "src.generator.gemini_client",
        "src.harness",
    )
    allowed_top = {"config", "pydantic", "pymupdf", "fitz"}
    forbidden_prefixes = ("src.ingestion", "src.demo", "src.mcp_server", "streamlit")

    for path in HARNESS_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            module = None
            if isinstance(node, ast.Import):
                for alias in node.names:
                    module = alias.name
                    _check_module(path, module, allowed_src_prefixes, allowed_top, forbidden_prefixes)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue
                module = node.module or ""
                _check_module(path, module, allowed_src_prefixes, allowed_top, forbidden_prefixes)


def _check_module(path, module, allowed_src_prefixes, allowed_top, forbidden_prefixes) -> None:
    root = module.split(".")[0]
    assert not any(module.startswith(prefix) for prefix in forbidden_prefixes), (
        f"{path.name} imports forbidden module {module!r}"
    )
    if root in sys.stdlib_module_names or root == "__future__":
        return
    if module in allowed_top or root in allowed_top:
        return
    if module == "src.database" or module.startswith("src.database.repository"):
        assert path.name == "readonly.py", (
            "repository may only be imported inside readonly.py"
        )
        return
    assert any(module.startswith(prefix) for prefix in allowed_src_prefixes), (
        f"{path.name} imports disallowed module {module!r}"
    )


def test_call_budget_shared_across_roles() -> None:
    from harness_helpers import FakeLlm

    budget = CallBudget(2)
    first = BudgetedLlm(FakeLlm(text_outputs=["a"]), budget)
    second = BudgetedLlm(FakeLlm(text_outputs=["b"]), budget)

    assert first.generate_text("s", "u") == "a"
    assert second.generate_text("s", "u") == "b"
    with pytest.raises(BudgetExceededError):
        first.generate_text("s", "u")
    assert budget.calls == 2


def test_build_llms_creates_distinct_clients_and_evaluator_model(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(settings, "HARNESS_EVALUATOR_MODEL", "eval-model-x")

    llms = build_llms(CallBudget(10))

    assert llms.planner_llm is not llms.generator_llm
    assert llms.generator_llm is not llms.evaluator_llm
    assert llms.evaluator_llm.model == "eval-model-x"


def test_build_llms_without_key_raises_config_error(monkeypatch) -> None:
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)
    with pytest.raises(GeneratorConfigError):
        build_llms(CallBudget(10))


def test_stage_pdf_sanitizes_and_never_overwrites(input_dir: Path) -> None:
    first = stage_pdf("../../My Book.pdf", b"%PDF-1.4 a")
    assert first == "My Book.pdf"
    assert (input_dir / first).read_bytes() == b"%PDF-1.4 a"

    second = stage_pdf("My Book.pdf", b"%PDF-1.4 b")
    assert second == "My Book-2.pdf"
    assert (input_dir / second).exists()

    weird = stage_pdf("C:\\x\\y<>:?.txt", b"%PDF-1.4 c")
    assert weird.endswith(".pdf")
    assert not re.search(r"[<>:?]", weird)


def test_stage_pdf_truncates_long_names(input_dir: Path) -> None:
    name = stage_pdf("a" * 300 + ".pdf", b"%PDF-1.4")
    assert len(name) <= 104
    assert name.endswith(".pdf")


def test_unstage_removes_only_plain_names(input_dir: Path, tmp_path: Path) -> None:
    staged = stage_pdf("book.pdf", b"%PDF-1.4")
    unstage(staged)
    assert not (input_dir / staged).exists()

    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"x")
    unstage("../outside.pdf")
    unstage(str(outside))
    assert outside.exists()
