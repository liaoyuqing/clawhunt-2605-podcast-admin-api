"""Audit trail writer.

One row per changed field. `action` describes the call, `field_name` the column,
`old_value` / `new_value` the serialised before and after values, `actor_id` the
operator taken from the identity stub.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from .models import AuditLog


def utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


def serialise_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc).isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return str(value)


def record(
    session: Session,
    *,
    org_id: UUID,
    episode_id: UUID,
    actor_id: UUID,
    action: str,
    field_name: str,
    old_value: Any,
    new_value: Any,
    request_id: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        org_id=org_id,
        episode_id=episode_id,
        actor_id=actor_id,
        action=action,
        field_name=field_name,
        old_value=serialise_value(old_value),
        new_value=serialise_value(new_value),
        request_id=(request_id or None),
    )
    session.add(entry)
    return entry


def count_for_episode(session: Session, episode_id: UUID) -> int:
    from sqlalchemy import func, select

    return int(
        session.execute(
            select(func.count()).select_from(AuditLog).where(AuditLog.episode_id == episode_id)
        ).scalar_one()
    )
