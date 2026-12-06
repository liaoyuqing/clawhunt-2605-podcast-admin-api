"""Alembic environment.

The database URL comes from the environment through app.config.database_url();
there is no fallback, so a misconfigured deployment fails before touching the
schema instead of creating a stray local database file.
"""

from __future__ import annotations

import logging
import os
import sys
from logging.config import dictConfig

from alembic import context
from sqlalchemy import create_engine, pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import database_url  # noqa: E402
from app.db import Base  # noqa: E402
import app.models  # noqa: E402,F401  (populates Base.metadata)

config = context.config
target_metadata = Base.metadata

dictConfig(
    {
        "version": 1,
        "formatters": {
            "generic": {"format": "%(levelname)-5.5s [%(name)s] %(message)s"},
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "generic",
                "stream": "ext://sys.stderr",
            },
        },
        "loggers": {
            "alembic": {"handlers": ["console"], "level": "INFO", "propagate": False},
            "sqlalchemy": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        },
        "root": {"handlers": ["console"], "level": "WARNING"},
    }
)
logging.getLogger("alembic").setLevel(logging.INFO)


def run_migrations_offline() -> None:
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(database_url(), poolclass=pool.NullPool, future=True)
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
