"""Regression tests verifying backend logging only emits content-generation and failure logs."""

from __future__ import annotations

import logging

from app.logging_config import configure_logging


def test_logging_allows_generation_and_silences_noise() -> None:
    configure_logging()

    # Root & noisy third-party loggers suppress INFO (only WARNING/ERROR failures pass through)
    assert logging.getLogger().getEffectiveLevel() == logging.WARNING
    assert logging.getLogger("httpx").getEffectiveLevel() == logging.WARNING
    assert logging.getLogger("httpcore").getEffectiveLevel() == logging.WARNING
    assert logging.getLogger("uvicorn.error").getEffectiveLevel() == logging.WARNING

    # HTTP access logs (including /health) are completely disabled
    access_logger = logging.getLogger("uvicorn.access")
    assert access_logger.disabled is True
    assert access_logger.propagate is False

    # Content-generation loggers stay active at INFO
    for name in ("unreel.queue", "unreel.runpod", "unreel.gemini", "unreel.ffmpeg"):
        assert logging.getLogger(name).getEffectiveLevel() == logging.INFO
