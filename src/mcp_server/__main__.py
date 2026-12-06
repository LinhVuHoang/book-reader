from __future__ import annotations

import logging
from importlib.metadata import version

from config.logging_config import setup_logging
from src.mcp_server.server import SERVER_NAME, SERVER_VERSION, mcp

logger = logging.getLogger(__name__)


def main() -> int:
    setup_logging()
    logger.info(
        "server starting name=%s version=%s sdk=%s",
        SERVER_NAME,
        SERVER_VERSION,
        version("mcp"),
    )
    try:
        mcp.run()
    except Exception:
        logger.exception("server failed name=%s", SERVER_NAME)
        return 1
    logger.info("server stopped name=%s", SERVER_NAME)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
