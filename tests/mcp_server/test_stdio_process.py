from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from src.mcp_server.server import SERVER_NAME

pytestmark = pytest.mark.anyio

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _write_pdf(path: Path, texts: list[str]) -> Path:
    document = fitz.open()
    for text in texts:
        page = document.new_page()
        page.insert_text((72, 72), text)
    document.save(path)
    document.close()
    return path


def _base_env(tmp_path: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT)
    env["BOOK_READER_ENV_FILE"] = str(tmp_path / "missing.env")
    env["BOOK_READER_LOG_LEVEL"] = "INFO"
    env.pop("GEMINI_API_KEY", None)
    return env


@pytest.fixture
def stdio_env(tmp_path: Path) -> SimpleNamespace:
    db_path = tmp_path / "stdio_db" / "mcp.db"
    inbox = tmp_path / "stdio_inbox"
    inbox.mkdir()
    log_path = tmp_path / "stdio_logs" / "mcp.log"
    run_dir = tmp_path / "stdio_run"
    run_dir.mkdir()

    env = _base_env(tmp_path)
    env["BOOK_READER_DB_PATH"] = str(db_path)
    env["TOOLS_INPUT_DIR"] = str(inbox)
    env["BOOK_READER_LOG_FILE"] = str(log_path)

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.mcp_server"],
        env=env,
        cwd=str(run_dir),
    )
    return SimpleNamespace(
        db=db_path,
        inbox=inbox,
        logs=log_path,
        run=run_dir,
        env=env,
        params=params,
    )


async def _payload(session: ClientSession, name: str, args: dict, unwrap) -> dict:
    result = await session.call_tool(name, args)
    assert result.isError is False
    return unwrap(result)


async def test_stdio_end_to_end_and_cwd_independence(
    stdio_env, result_payload
) -> None:
    _write_pdf(
        stdio_env.inbox / "stdio.pdf",
        ["alpha page one", "beta page two", "gamma page three"],
    )

    async with stdio_client(stdio_env.params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.serverInfo.name == SERVER_NAME

            tools = await session.list_tools()
            assert [tool.name for tool in tools.tools] == [
                "list_books",
                "ingest_book",
                "get_pages",
            ]

            listed = await _payload(session, "list_books", {}, result_payload)
            assert listed["books"] == []

            ingested = await _payload(
                session,
                "ingest_book",
                {"file_path": "stdio.pdf", "title": "Stdio Book"},
                result_payload,
            )
            assert ingested["status"] == "ok"
            assert ingested["book"]["total_pages"] == 3

            pages = await _payload(
                session,
                "get_pages",
                {"title": "Stdio Book", "start_page": 1, "end_page": 3},
                result_payload,
            )
            text = "\n".join(page["text"] for page in pages["pages"])
            assert "alpha page one" in text
            assert "gamma page three" in text

    assert not (stdio_env.run / "logs").exists()
    assert not (stdio_env.run / "data").exists()
    assert stdio_env.db.exists()
    assert stdio_env.logs.exists()


async def test_starts_without_tesseract(stdio_env, result_payload) -> None:
    env = dict(stdio_env.env)
    env["TESSERACT_CMD"] = str(stdio_env.run / "no-tesseract.exe")
    params = stdio_env.params.model_copy(update={"env": env})

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await _payload(session, "list_books", {}, result_payload)
            assert listed["status"] == "ok"


def test_import_is_fast_and_creates_no_database(stdio_env) -> None:
    assert not stdio_env.db.exists()
    started = time.perf_counter()
    completed = subprocess.run(
        [sys.executable, "-c", "import src.mcp_server.server"],
        env=stdio_env.env,
        cwd=str(stdio_env.run),
        capture_output=True,
        text=True,
        timeout=60,
    )
    elapsed = time.perf_counter() - started
    assert completed.returncode == 0, completed.stderr
    assert elapsed < 15
    assert not stdio_env.db.exists()
    assert not (stdio_env.run / "logs").exists()


class _RawClient:
    def __init__(self, process: subprocess.Popen) -> None:
        self.process = process
        self.stdout_lines: list[str] = []
        self.stderr_lines: list[str] = []
        self._responses: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stdout(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.stdout_lines.append(line)
            self._responses.put(line)

    def _read_stderr(self) -> None:
        assert self.process.stderr is not None
        for line in self.process.stderr:
            self.stderr_lines.append(line)

    def _send(self, message: dict) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def request(
        self, request_id: int, method: str, params: dict, timeout: float = 30
    ) -> dict:
        message = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        self._send(message)
        deadline = time.time() + timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise TimeoutError(f"no response for request {request_id}")
            line = self._responses.get(timeout=remaining)
            if not line.strip():
                continue
            data = json.loads(line)
            if data.get("id") == request_id:
                return data

    def notify(self, method: str, params: dict | None = None) -> None:
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        self._send(message)

    def close(self, timeout: float = 30) -> None:
        try:
            assert self.process.stdin is not None
            self.process.stdin.close()
        except OSError:
            pass
        try:
            self.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=timeout)


def test_stdout_is_pure_jsonrpc(stdio_env) -> None:
    _write_pdf(stdio_env.inbox / "raw.pdf", ["raw page one", "raw page two"])
    process = subprocess.Popen(
        [sys.executable, "-m", "src.mcp_server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=stdio_env.env,
        cwd=str(stdio_env.run),
        text=True,
        encoding="utf-8",
        bufsize=1,
    )
    client = _RawClient(process)
    try:
        init = client.request(
            1,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "raw", "version": "1"},
            },
        )
        assert init["result"]["serverInfo"]["name"] == SERVER_NAME
        client.notify("notifications/initialized")

        tools = client.request(2, "tools/list", {})
        assert [tool["name"] for tool in tools["result"]["tools"]] == [
            "list_books",
            "ingest_book",
            "get_pages",
        ]

        client.request(3, "tools/call", {"name": "list_books", "arguments": {}})
        client.request(
            4,
            "tools/call",
            {
                "name": "ingest_book",
                "arguments": {"file_path": "raw.pdf", "title": "Raw Book"},
            },
        )
        pages = client.request(
            5,
            "tools/call",
            {
                "name": "get_pages",
                "arguments": {"title": "Raw Book", "start_page": 1, "end_page": 2},
            },
        )
        payload = json.loads(pages["result"]["content"][0]["text"])
        assert payload["status"] == "ok"
        text = "\n".join(page["text"] for page in payload["pages"])
        assert "raw page one" in text
    finally:
        client.close()

    assert process.returncode == 0

    for line in client.stdout_lines:
        if not line.strip():
            continue
        message = json.loads(line)
        assert isinstance(message, dict)
        assert message.get("jsonrpc") == "2.0"

    assert not (stdio_env.run / "logs").exists()
    assert not (stdio_env.run / "data").exists()
