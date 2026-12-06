"""Shared fixtures.

The suite runs against a real PostgreSQL 16 instance: DATABASE_URL must be
exported and the schema must already be migrated with `alembic upgrade head`.
There is deliberately no SQLite fallback - the CHECK constraints, UUID columns,
timestamptz semantics and indexes this ticket relies on only exist there, and a
green run on SQLite would prove nothing about the delivered schema.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import EPISODE_PAGE_SIZE, database_url
from app.db import get_engine, get_session_factory
from app.main import create_app
from support import (
    EPISODES,
    ORG_A,
    ROLE_ADMIN,
    ROLE_EDITOR,
    ROLE_VIEWER,
    TRUNCATE_TABLES,
    auth_headers,
    create_episode_payload,
)


@pytest.fixture(scope="session", autouse=True)
def postgres_16() -> Iterator[dict[str, str | None]]:
    """Fail loudly unless a migrated PostgreSQL 16 database is reachable."""
    database_url()  # raises ConfigError when unset or when the backend is not PG
    engine = get_engine()
    with engine.connect() as conn:
        version = str(conn.execute(text("select version()")).scalar_one())
        vector = conn.execute(
            text("select extversion from pg_extension where extname = 'vector'")
        ).scalar_one_or_none()
        has_version_table = conn.execute(
            text("select to_regclass('public.alembic_version')")
        ).scalar_one()
        revision = None
        if has_version_table is not None:
            revision = conn.execute(
                text("select version_num from alembic_version")
            ).scalar_one_or_none()
    assert version.startswith("PostgreSQL 16"), "PostgreSQL 16 required, got: " + version
    assert has_version_table is not None, "schema missing: run `alembic upgrade head` first"
    assert revision, "alembic_version is empty: run `alembic upgrade head` first"
    server = version.split(" on ")[0]
    print("")
    print("[db] " + server)
    print("[db] pgvector extension: " + (str(vector) if vector else "absent"))
    print("[db] alembic revision: " + str(revision))
    print("[db] page size under test: " + str(EPISODE_PAGE_SIZE))
    yield {"version": server, "vector": str(vector) if vector else None, "revision": str(revision)}


@pytest.fixture(autouse=True)
def clean_state(postgres_16: dict[str, str | None]) -> Iterator[None]:
    """Every test starts from empty tables so counts and totals are exact."""
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text("truncate table " + ", ".join(TRUNCATE_TABLES) + " restart identity cascade")
        )
    yield


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture()
def db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def make_episode(client: TestClient) -> Callable[..., dict]:
    """Create an episode as an admin of the given org and return the JSON body."""

    def _make(*, org: uuid.UUID = ORG_A, role: str = ROLE_ADMIN, **overrides: object) -> dict:
        response = client.post(
            EPISODES, json=create_episode_payload(**overrides), headers=auth_headers(role, org=org)
        )
        assert response.status_code == 201, response.text
        return response.json()

    return _make


@pytest.fixture()
def publish(client: TestClient) -> Callable[..., dict]:
    """Drive draft -> staff_review -> published as an admin and return the body."""

    def _publish(episode_id: str, *, org: uuid.UUID = ORG_A) -> dict:
        headers = auth_headers(ROLE_ADMIN, org=org)
        first = client.patch(
            EPISODES + "/" + episode_id, json={"status": "staff_review"}, headers=headers
        )
        assert first.status_code == 200, first.text
        second = client.patch(
            EPISODES + "/" + episode_id, json={"status": "published"}, headers=headers
        )
        assert second.status_code == 200, second.text
        return second.json()

    return _publish


@pytest.fixture()
def formatted_roles() -> list[str]:
    return [ROLE_VIEWER, ROLE_EDITOR, ROLE_ADMIN]
