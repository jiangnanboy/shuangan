"""Database wiring — SQLAlchemy engine/session on the configured URL.

Local development defaults to a SQLite file; production uses PostgreSQL via
``SHUANG_CONSOLE_DB_URL``.  Tables are created at app startup
(``SHUANG_CONSOLE_AUTO_CREATE_TABLES=true``).  A formal migration story
(Alembic) is introduced in milestone P6 together with the Docker image.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all console models."""


@lru_cache
def _make_engine():
    settings = get_settings()
    connect_args = {}
    if settings.database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    return create_engine(settings.database_url, connect_args=connect_args, future=True)


@lru_cache
def _make_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=_make_engine(), autoflush=False, expire_on_commit=False, future=True)


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a scoped session."""
    session = _make_session_factory()()
    try:
        yield session
    finally:
        session.close()


def init_db() -> None:
    """Create tables if they do not exist (dev-friendly bootstrap)."""
    settings = get_settings()
    if not settings.auto_create_tables:
        return
    from app import models  # noqa: F401  (register models on Base)

    Base.metadata.create_all(bind=_make_engine())
