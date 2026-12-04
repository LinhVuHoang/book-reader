from __future__ import annotations

import argparse
import json
import sys

from config.logging_config import setup_logging

from .get_pages import get_pages
from .ingest_book import ingest_book
from .list_books import list_books


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m src.tools")
    subparsers = parser.add_subparsers(dest="tool", required=True)

    list_parser = subparsers.add_parser("list_books")
    list_parser.add_argument("--filter", dest="title_contains", default=None)

    ingest_parser = subparsers.add_parser("ingest_book")
    ingest_parser.add_argument("file_path")
    ingest_parser.add_argument("--title", default=None)

    pages_parser = subparsers.add_parser("get_pages")
    pages_parser.add_argument("title", nargs="?", default=None)
    pages_parser.add_argument("--start", dest="start_page", type=int, default=None)
    pages_parser.add_argument("--end", dest="end_page", type=int, default=None)
    pages_parser.add_argument("--book-id", dest="book_id", type=int, default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    setup_logging()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = _build_parser().parse_args(sys.argv[1:] if argv is None else argv)

    if args.tool == "list_books":
        result = list_books(title_contains=args.title_contains)
    elif args.tool == "ingest_book":
        result = ingest_book(file_path=args.file_path, title=args.title)
    else:
        result = get_pages(
            title=args.title,
            start_page=args.start_page,
            end_page=args.end_page,
            book_id=args.book_id,
        )

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
