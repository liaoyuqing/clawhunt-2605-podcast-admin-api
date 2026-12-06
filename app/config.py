"""Runtime configuration.

Every value is read from an environment variable. There is no configuration file and
no in-code default for the database connection: a deployment that forgets to export
DATABASE_URL fails fast instead of silently writing to a local file.
"""

from __future__ import annotations

import os


class ConfigError(RuntimeError):
    """Raised when the deployment environment is missing or unsupported."""


#: Page size required by the workbench specification ("每页 20 条").
EPISODE_PAGE_SIZE = 20

#: Only these DSN prefixes are accepted. SQLite / MySQL are refused on purpose.
PG_DSN_PREFIXES = ("postgresql+psycopg://", "postgresql://")

REQUEST_ID_HEADER = "X-Request-Id"


def database_url() -> str:
    """Return the PostgreSQL DSN, or raise ConfigError.

    The URL is never logged, echoed in a response or written to a file: the only
    place a credential may live is the process environment.
    """
    raw = (os.environ.get("DATABASE_URL") or "").strip()
    if not raw:
        raise ConfigError(
            "DATABASE_URL is not set. This service requires PostgreSQL 16; there is no fallback backend."
        )
    if not raw.startswith(PG_DSN_PREFIXES):
        backend = raw.split(":", 1)[0]
        raise ConfigError(
            "DATABASE_URL must be a PostgreSQL DSN (postgresql+psycopg://...); refused backend: " + backend
        )
    if raw.startswith("postgresql://"):
        raw = "postgresql+psycopg://" + raw[len("postgresql://"):]
    return raw


def env_flag(name: str, default: bool = False) -> bool:
    value = (os.environ.get(name) or "").strip().lower()
    if not value:
        return default
    return value in {"1", "true", "yes", "on"}
