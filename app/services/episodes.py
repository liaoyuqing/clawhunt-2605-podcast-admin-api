"""Episode service: filters, state machine, audit trail, aggregate detail."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import delete as sa_delete
from sqlalchemy import func, inspect, or_, select
from sqlalchemy.orm import Session

from ..audit import record as audit_record
from ..audit import utcnow
from ..config import EPISODE_PAGE_SIZE
from ..errors import api_error
from ..iam_stub import Identity
from ..models import (
    AUTH_STATUSES,
    EPISODE_STATUS_DRAFT,
    EPISODE_STATUS_OFFLINE,
    EPISODE_STATUS_PUBLISHED,
    EPISODE_STATUS_STAFF_REVIEW,
    Episode,
    EpisodeChapter,
    EpisodeGuest,
    EpisodeRelatedItem,
)
from ..permissions import ACTION_PUBLISH, ACTION_SUBMIT, require_permission
from ..schemas import ChapterReplace, EpisodeCreate, EpisodeUpdate, GuestReplace, RelatedItemReplace
from .chapter_validation import validate_chapters

BACKSLASH = chr(92)

#: states in which the editorial content (title, chapters, guests, ...) is editable
EDITABLE_STATES = frozenset({EPISODE_STATUS_DRAFT, EPISODE_STATUS_STAFF_REVIEW})

#: for a published episode only these content fields stay editable
PUBLISHED_CONTENT_FIELDS = frozenset({"summary"})

#: admin-only state machine
STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    EPISODE_STATUS_DRAFT: frozenset({EPISODE_STATUS_STAFF_REVIEW}),
    EPISODE_STATUS_STAFF_REVIEW: frozenset({EPISODE_STATUS_PUBLISHED, EPISODE_STATUS_DRAFT}),
    EPISODE_STATUS_PUBLISHED: frozenset({EPISODE_STATUS_OFFLINE}),
    EPISODE_STATUS_OFFLINE: frozenset({EPISODE_STATUS_PUBLISHED, EPISODE_STATUS_DRAFT}),
}

FIELD_TO_ATTR: dict[str, str] = {
    "column": "column_key",
    "title": "title",
    "summary": "summary",
    "description": "description",
    "production_stage": "production_stage",
    "owner_staff_id": "owner_staff_id",
    "duration_seconds": "duration_seconds",
    "publish_at": "publish_at",
}

NULLABLE_FIELDS = frozenset({"summary", "description", "owner_staff_id", "duration_seconds", "publish_at"})


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def like_pattern(term: str) -> str:
    """Escape %, _ and the escape character itself before building an ILIKE pattern."""
    cleaned = term.replace(BACKSLASH, BACKSLASH * 2)
    cleaned = cleaned.replace("%", BACKSLASH + "%").replace("_", BACKSLASH + "_")
    return "%" + cleaned + "%"


def list_episodes(
    session: Session,
    org_id: UUID,
    *,
    column: str | None = None,
    status: str | None = None,
    production_stage: str | None = None,
    owner_staff_id: UUID | None = None,
    site_id: UUID | None = None,
    q: str | None = None,
    publish_from: datetime | None = None,
    publish_to: datetime | None = None,
    page: int = 1,
) -> dict[str, Any]:
    conditions = [Episode.org_id == org_id, Episode.deleted_at.is_(None)]
    if column:
        conditions.append(Episode.column_key == column)
    if status:
        conditions.append(Episode.status == status)
    if production_stage:
        conditions.append(Episode.production_stage == production_stage)
    if owner_staff_id:
        conditions.append(Episode.owner_staff_id == owner_staff_id)
    if site_id:
        conditions.append(Episode.site_id == site_id)
    if q and q.strip():
        pattern = like_pattern(q.strip())
        conditions.append(
            or_(
                Episode.title.ilike(pattern, escape=BACKSLASH),
                Episode.summary.ilike(pattern, escape=BACKSLASH),
            )
        )
    start = _aware(publish_from)
    end = _aware(publish_to)
    if start is not None and end is not None and start > end:
        raise api_error(422, "publish_range_invalid", "发布时间起点的取值必须早于终点")
    if start is not None:
        conditions.append(Episode.publish_at >= start)
    if end is not None:
        conditions.append(Episode.publish_at <= end)

    total = int(session.execute(select(func.count(Episode.id)).where(*conditions)).scalar_one())
    pages = (total + EPISODE_PAGE_SIZE - 1) // EPISODE_PAGE_SIZE
    stmt = (
        select(Episode)
        .where(*conditions)
        .order_by(Episode.updated_at.desc(), Episode.id.asc())
        .offset((page - 1) * EPISODE_PAGE_SIZE)
        .limit(EPISODE_PAGE_SIZE)
    )
    rows = list(session.execute(stmt).scalars().all())
    return {
        "items": [episode_payload(row, detail=False) for row in rows],
        "total": total,
        "page": page,
        "page_size": EPISODE_PAGE_SIZE,
        "pages": pages,
    }


def get_episode(session: Session, org_id: UUID, episode_id: UUID) -> Episode:
    """Fetch one episode inside the caller org.

    A row that belongs to another org, does not exist, or was soft deleted all
    produce the same 404: the response never confirms that a foreign id exists.
    """
    episode = session.get(Episode, episode_id)
    if episode is None or episode.deleted_at is not None or episode.org_id != org_id:
        raise api_error(404, "episode_not_found", "节目不存在")
    return episode


def create_episode(
    session: Session,
    identity: Identity,
    payload: EpisodeCreate,
    request_id: str,
) -> Episode:
    if payload.org_id is not None and payload.org_id != identity.org_id:
        raise api_error(403, "org_mismatch", "不能在其它 org 下创建节目", org_id=str(payload.org_id))
    if payload.status == EPISODE_STATUS_STAFF_REVIEW:
        require_permission(identity, ACTION_SUBMIT)

    episode = Episode(
        org_id=identity.org_id,
        site_id=payload.site_id or identity.site_id,
        column_key=payload.column,
        title=payload.title,
        summary=payload.summary,
        description=payload.description,
        production_stage=payload.production_stage,
        status=payload.status,
        owner_staff_id=payload.owner_staff_id,
        duration_seconds=payload.duration_seconds,
        publish_at=_aware(payload.publish_at),
        created_by=identity.user_id,
        updated_by=identity.user_id,
    )
    if payload.status == EPISODE_STATUS_STAFF_REVIEW:
        episode.reviewed_by = identity.user_id
        episode.reviewed_at = utcnow()
    session.add(episode)
    session.flush()
    audit_record(
        session,
        org_id=episode.org_id,
        episode_id=episode.id,
        actor_id=identity.user_id,
        action="episode.create",
        field_name="status",
        old_value=None,
        new_value=episode.status,
        request_id=request_id,
    )
    return _finalise(session, episode)


def update_episode(
    session: Session,
    identity: Identity,
    episode: Episode,
    payload: EpisodeUpdate,
    request_id: str,
) -> Episode:
    provided = set(payload.model_fields_set)
    if not provided:
        raise api_error(422, "empty_update", "PATCH 至少要提供一个可改字段")

    content_fields = provided - {"status"}
    for field in sorted(content_fields):
        if field not in FIELD_TO_ATTR:
            raise api_error(422, "field_not_supported", "不支持的字段", field=field)
        if field not in NULLABLE_FIELDS and getattr(payload, field) is None:
            raise api_error(422, "field_not_nullable", "该字段不可置空", field=field)

    if episode.status == EPISODE_STATUS_PUBLISHED:
        locked = sorted(content_fields - PUBLISHED_CONTENT_FIELDS)
        if locked:
            raise api_error(
                409,
                "published_field_locked",
                "已发布节目只允许修改 summary 与相关推荐",
                fields=locked,
                status=episode.status,
            )
    elif episode.status == EPISODE_STATUS_OFFLINE:
        if content_fields:
            raise api_error(
                409,
                "offline_field_locked",
                "已下架节目须先重新发布或退回草稿后再编辑",
                fields=sorted(content_fields),
                status=episode.status,
            )

    if "status" in provided:
        _apply_status_change(session, identity, episode, payload.status, request_id)

    for field in sorted(content_fields):
        attr = FIELD_TO_ATTR[field]
        new_value = getattr(payload, field)
        if field == "publish_at":
            new_value = _aware(new_value)
        old_value = getattr(episode, attr)
        if _same_value(old_value, new_value):
            continue
        setattr(episode, attr, new_value)
        audit_record(
            session,
            org_id=episode.org_id,
            episode_id=episode.id,
            actor_id=identity.user_id,
            action="episode.update",
            field_name=field,
            old_value=old_value,
            new_value=new_value,
            request_id=request_id,
        )

    episode.updated_by = identity.user_id
    return _finalise(session, episode)


def _apply_status_change(
    session: Session,
    identity: Identity,
    episode: Episode,
    target: str | None,
    request_id: str,
) -> None:
    if target is None:
        raise api_error(422, "field_not_nullable", "status 不可置空", field="status")
    current = episode.status
    if target == current:
        return
    if target == EPISODE_STATUS_STAFF_REVIEW:
        require_permission(identity, ACTION_SUBMIT)
    else:
        require_permission(identity, ACTION_PUBLISH)

    allowed = STATUS_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise api_error(
            409,
            "status_transition_invalid",
            "状态流转不合法",
            current=current,
            target=target,
            allowed=sorted(allowed),
        )

    now = utcnow()
    if target == EPISODE_STATUS_PUBLISHED:
        episode.published_at = now
        episode.offline_at = None
        if episode.publish_at is None:
            episode.publish_at = now
    elif target == EPISODE_STATUS_OFFLINE:
        episode.offline_at = now
    if target in (EPISODE_STATUS_STAFF_REVIEW, EPISODE_STATUS_PUBLISHED):
        episode.reviewed_by = identity.user_id
        episode.reviewed_at = now
    episode.status = target
    audit_record(
        session,
        org_id=episode.org_id,
        episode_id=episode.id,
        actor_id=identity.user_id,
        action="episode.status",
        field_name="status",
        old_value=current,
        new_value=target,
        request_id=request_id,
    )


def delete_episode(
    session: Session, identity: Identity, episode: Episode, request_id: str
) -> None:
    if episode.status != EPISODE_STATUS_DRAFT:
        raise api_error(
            409,
            "episode_delete_conflict",
            "仅 draft 状态的节目可删除",
            status=episode.status,
        )
    episode.deleted_at = utcnow()
    episode.updated_by = identity.user_id
    audit_record(
        session,
        org_id=episode.org_id,
        episode_id=episode.id,
        actor_id=identity.user_id,
        action="episode.delete",
        field_name="deleted_at",
        old_value=None,
        new_value=episode.deleted_at,
        request_id=request_id,
    )
    _finalise(session, episode)


def replace_chapters(
    session: Session,
    identity: Identity,
    episode: Episode,
    payload: ChapterReplace,
    request_id: str,
) -> Episode:
    _require_content_writable(episode, "chapters")
    errors = validate_chapters(payload.chapters, duration_seconds=episode.duration_seconds)
    if errors:
        raise api_error(
            422,
            "chapter_validation_failed",
            "章节校验未通过",
            errors=[item.as_dict() for item in errors],
        )
    old_snapshot = [
        {
            "title": row.title,
            "start_seconds": row.start_seconds,
            "end_seconds": row.end_seconds,
        }
        for row in episode.chapters
    ]
    session.execute(sa_delete(EpisodeChapter).where(EpisodeChapter.episode_id == episode.id))
    session.flush()
    for position, item in enumerate(payload.chapters, start=1):
        session.add(
            EpisodeChapter(
                org_id=episode.org_id,
                episode_id=episode.id,
                position=position,
                title=item.title.strip(),
                start_seconds=item.start_seconds,
                end_seconds=item.end_seconds,
                summary=item.summary,
            )
        )
    new_snapshot = [
        {
            "title": item.title.strip(),
            "start_seconds": item.start_seconds,
            "end_seconds": item.end_seconds,
        }
        for item in payload.chapters
    ]
    audit_record(
        session,
        org_id=episode.org_id,
        episode_id=episode.id,
        actor_id=identity.user_id,
        action="episode.chapters.replace",
        field_name="chapters",
        old_value=_json_snapshot(old_snapshot),
        new_value=_json_snapshot(new_snapshot),
        request_id=request_id,
    )
    episode.updated_by = identity.user_id
    return _finalise(session, episode)


def replace_guests(
    session: Session,
    identity: Identity,
    episode: Episode,
    payload: GuestReplace,
    request_id: str,
) -> Episode:
    _require_content_writable(episode, "guests")
    old_snapshot = [{"name": row.name, "is_primary": row.is_primary} for row in episode.guests]
    session.execute(sa_delete(EpisodeGuest).where(EpisodeGuest.episode_id == episode.id))
    session.flush()
    for position, item in enumerate(payload.guests, start=1):
        session.add(
            EpisodeGuest(
                org_id=episode.org_id,
                episode_id=episode.id,
                position=position,
                name=item.name.strip(),
                title=item.title,
                organization=item.organization,
                bio=item.bio,
                is_primary=item.is_primary,
            )
        )
    new_snapshot = [{"name": item.name.strip(), "is_primary": item.is_primary} for item in payload.guests]
    audit_record(
        session,
        org_id=episode.org_id,
        episode_id=episode.id,
        actor_id=identity.user_id,
        action="episode.guests.replace",
        field_name="guests",
        old_value=_json_snapshot(old_snapshot),
        new_value=_json_snapshot(new_snapshot),
        request_id=request_id,
    )
    episode.updated_by = identity.user_id
    return _finalise(session, episode)


def replace_related_items(
    session: Session,
    identity: Identity,
    episode: Episode,
    payload: RelatedItemReplace,
    request_id: str,
) -> Episode:
    """Related recommendations stay editable for a published episode (审计留痕)."""
    old_snapshot = [
        {"target_type": row.target_type, "title": row.title, "target_id": str(row.target_id or ""), "url": row.url or ""}
        for row in episode.related_items
    ]
    session.execute(sa_delete(EpisodeRelatedItem).where(EpisodeRelatedItem.episode_id == episode.id))
    session.flush()
    for position, item in enumerate(payload.related_items, start=1):
        session.add(
            EpisodeRelatedItem(
                org_id=episode.org_id,
                episode_id=episode.id,
                position=position,
                target_type=item.target_type,
                target_id=item.target_id,
                url=(item.url or None),
                title=item.title.strip(),
            )
        )
    new_snapshot = [
        {
            "target_type": item.target_type,
            "title": item.title.strip(),
            "target_id": str(item.target_id or ""),
            "url": item.url or "",
        }
        for item in payload.related_items
    ]
    audit_record(
        session,
        org_id=episode.org_id,
        episode_id=episode.id,
        actor_id=identity.user_id,
        action="episode.related_items.replace",
        field_name="related_items",
        old_value=_json_snapshot(old_snapshot),
        new_value=_json_snapshot(new_snapshot),
        request_id=request_id,
    )
    episode.updated_by = identity.user_id
    return _finalise(session, episode)


def _require_content_writable(episode: Episode, label: str) -> None:
    if episode.status not in EDITABLE_STATES:
        raise api_error(
            409,
            "episode_state_locked",
            "当前状态不允许编辑节目内容",
            status=episode.status,
            field=label,
            editable_states=sorted(EDITABLE_STATES),
        )


def _json_snapshot(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _same_value(old: Any, new: Any) -> bool:
    if old is None and new is None:
        return True
    if isinstance(old, datetime) and isinstance(new, datetime):
        old_aware = old if old.tzinfo else old.replace(tzinfo=timezone.utc)
        new_aware = new if new.tzinfo else new.replace(tzinfo=timezone.utc)
        return old_aware == new_aware
    return old == new


def _finalise(session: Session, episode: Episode) -> Episode:
    """Commit the unit of work and return the reloaded row.

    Only an episode that is not in the session yet is added: calling add() on a
    persistent instance cascades save-update over its collections, and the rows a
    bulk replace has just deleted are still reachable from them - that cascade
    raises "Instance has been deleted". Committing expires every attribute, so the
    payload builder reads the committed state.
    """
    state = inspect(episode)
    if state.transient or state.pending:
        session.add(episode)
    session.commit()
    session.expire(episode)
    return episode


def authorization_summary(episode: Episode) -> dict[str, Any]:
    rows = list(episode.authorizations)
    counts = {name: 0 for name in AUTH_STATUSES}
    for row in rows:
        if row.status in counts:
            counts[row.status] += 1
    if not rows:
        overall = "missing"
    elif counts["pending"] or counts["expired"] or counts["rejected"]:
        overall = "incomplete"
    else:
        overall = "cleared"
    return {
        "total": len(rows),
        "granted": counts["granted"],
        "pending": counts["pending"],
        "expired": counts["expired"],
        "rejected": counts["rejected"],
        "overall": overall,
        "items": rows,
    }


def open_red_flag_count(episode: Episode) -> int:
    return sum(1 for flag in episode.flags if flag.severity == "red" and flag.status == "open")


def episode_payload(episode: Episode, *, detail: bool) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": episode.id,
        "org_id": episode.org_id,
        "site_id": episode.site_id,
        "column": episode.column_key,
        "status": episode.status,
        "production_stage": episode.production_stage,
        "title": episode.title,
        "summary": episode.summary,
        "owner_staff_id": episode.owner_staff_id,
        "publish_at": episode.publish_at,
        "published_at": episode.published_at,
        "updated_at": episode.updated_at,
        "open_red_flags": open_red_flag_count(episode),
    }
    if not detail:
        return payload
    payload.update(
        {
            "description": episode.description,
            "duration_seconds": episode.duration_seconds,
            "offline_at": episode.offline_at,
            "created_at": episode.created_at,
            "created_by": episode.created_by,
            "updated_by": episode.updated_by,
            "reviewed_by": episode.reviewed_by,
            "reviewed_at": episode.reviewed_at,
            "deleted_at": episode.deleted_at,
            "chapters": list(episode.chapters),
            "guests": list(episode.guests),
            "related_items": list(episode.related_items),
            "authorization": authorization_summary(episode),
            "flags": list(episode.flags),
        }
    )
    return payload
