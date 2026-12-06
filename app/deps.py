"""Request-scoped dependencies."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from .config import REQUEST_ID_HEADER
from .db import get_session_factory
from .iam_stub import Identity, load_identity


def get_db_session() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def get_current_identity(request: Request) -> Identity:
    return load_identity(request)


def get_request_id(request: Request) -> str:
    value = (request.headers.get(REQUEST_ID_HEADER) or "").strip()
    return value[:64] if value else "-"
