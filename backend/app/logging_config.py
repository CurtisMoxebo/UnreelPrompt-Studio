"""Centralized logging configuration restricted strictly to content generation, success, and failure logs."""

from __future__ import annotations

import logging

SILENCED_LOGGERS = (
    "uvicorn",
    "uvicorn.error",
    "uvicorn.access",
    "fastapi",
    "httpx",
    "httpcore",
    "botocore",
    "boto3",
    "urllib3",
    "google",
    "google_genai",
    "sqlalchemy",
    "passlib",
    "multipart",
)

GENERATION_LOGGER_NAMES = (
    "unreel",
    "unreel.queue",
    "unreel.runpod",
    "unreel.gemini",
    "unreel.ffmpeg",
)


def configure_logging() -> None:
    """Emit only content-generation progress/success/failure logs and real warnings/errors.

    Silences all HTTP access logs (including /health), httpx polling chatter, and Uvicorn startup noise.
    """
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        force=True,
    )

    for name in SILENCED_LOGGERS:
        lg = logging.getLogger(name)
        lg.setLevel(logging.WARNING)
        if name == "uvicorn.access":
            lg.disabled = True
            lg.propagate = False

    for name in GENERATION_LOGGER_NAMES:
        logging.getLogger(name).setLevel(logging.INFO)

    logging.getLogger("unreel.notifications").setLevel(logging.WARNING)
