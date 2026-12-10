from __future__ import annotations

from pathlib import Path

from src.database import repository
from src.database.repository import (
    BookRecord,
    ChunkRecord,
    ChunkWithOffset,
    PageRecord,
    PageWithOffset,
)
from src.tools import runtime


class ReadOnlyRepo:
    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path

    def _path(self) -> Path:
        return self._db_path if self._db_path is not None else runtime.get_db_path()

    def list_books(self, include_deleted: bool = False) -> list[BookRecord]:
        return repository.list_books(
            include_deleted=include_deleted, db_path=self._path()
        )

    def get_book(self, book_id: int) -> BookRecord | None:
        return repository.get_book(book_id, db_path=self._path())

    def find_book_by_hash(self, sha256: str) -> BookRecord | None:
        for book in self.list_books(include_deleted=True):
            if book.file_hash == sha256:
                return book
        return None

    def get_pages(
        self,
        book_id: int,
        start_page: int | None = None,
        end_page: int | None = None,
    ) -> list[PageRecord]:
        return repository.get_pages(
            book_id,
            start_page=start_page,
            end_page=end_page,
            db_path=self._path(),
        )

    def chunks_of_book(self, book_id: int) -> list[ChunkRecord]:
        return repository.get_chunks(book_id, db_path=self._path())

    def pages_of_book(self, book_id: int) -> list[PageRecord]:
        return self.get_pages(book_id)

    def chunks_of_page(self, page_id: int) -> list[ChunkWithOffset]:
        return repository.get_chunks_for_page(page_id, db_path=self._path())

    def pages_of_chunk(self, chunk_id: int) -> list[PageWithOffset]:
        return repository.get_pages_for_chunk(chunk_id, db_path=self._path())
