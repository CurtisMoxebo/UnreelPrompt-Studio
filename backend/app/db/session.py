"""SQLAlchemy engine and session management (MariaDB in production, SQLite in tests)."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def build_engine(database_url: str | None = None):
    url = database_url or get_settings().database_url
    connect_args: dict[str, Any] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


_engine = None
_SessionLocal = None


def init_db(database_url: str | None = None) -> None:
    global _engine, _SessionLocal
    _engine = build_engine(database_url)
    _SessionLocal = sessionmaker(bind=_engine, autocommit=False, autoflush=False, expire_on_commit=False)
    from app.db import models  # noqa: F401

    Base.metadata.create_all(bind=_engine)
    _ensure_user_columns(_engine)
    _ensure_video_record_columns(_engine)


def _ensure_user_columns(engine) -> None:
    """Safely add new columns to existing users tables without dropping data."""
    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("users")}
    additions = [
        ("expo_push_token", "VARCHAR(255) NULL"),
    ]
    with engine.begin() as conn:
        for col_name, col_def in additions:
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}"))


def _ensure_video_record_columns(engine) -> None:
    """Safely add new columns to existing video_records tables without dropping data."""
    inspector = inspect(engine)
    if "video_records" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("video_records")}
    additions = [
        ("gpu_execution_seconds", "FLOAT NOT NULL DEFAULT 0.0"),
        ("estimated_cost_usd", "FLOAT NOT NULL DEFAULT 0.0"),
    ]
    with engine.begin() as conn:
        for col_name, col_def in additions:
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE video_records ADD COLUMN {col_name} {col_def}"))


def get_session_factory() -> sessionmaker[Session]:
    if _SessionLocal is None:
        init_db()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
