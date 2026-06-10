from __future__ import annotations

import logging
import os


def setup_logging() -> None:
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    root = logging.getLogger()
    if root.handlers:
        root.setLevel(level)
        return

    logging.basicConfig(
        level=level,
        format="%(levelname)s %(name)s: %(message)s",
    )

    for name in (
        "uvicorn.access",
        "uvicorn.error",
        "httpx",
        "httpcore",
        "chromadb",
        "llama_index",
    ):
        logging.getLogger(name).setLevel(logging.WARNING)

    logging.getLogger("llmops.threads").setLevel(logging.WARNING)
    logging.getLogger("llmops.users").setLevel(logging.WARNING)
    logging.getLogger("llmops.instrumentation").setLevel(logging.INFO)
