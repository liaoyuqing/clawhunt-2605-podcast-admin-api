"""审计日志：字段 / 旧值 / 新值 / 操作人，一次改动一行。"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models import AuditLog
from support import EPISODES, ORG_A, ROLE_ADMIN, ROLE_EDITOR, auth_headers


def rows(db, episode_id: str):
    return list(
        db.execute(
            select(AuditLog)
            .where(AuditLog.episode_id == uuid.UUID(episode_id))
            .order_by(AuditLog.created_at, AuditLog.field_name)
        )
        .scalars()
        .all()
    )


def test_create_writes_one_row(client, db) -> None:
    created = client.post(
        EPISODES,
        json={"column": "founder_story", "title": "审计用例：创建"},
        headers=auth_headers(ROLE_EDITOR, request_id="audit-create-1"),
    ).json()
    entries = rows(db, created["id"])
    assert len(entries) == 1
    entry = entries[0]
    assert entry.action == "episode.create"
    assert entry.field_name == "status"
    assert entry.old_value is None
    assert entry.new_value == "draft"
    assert entry.request_id == "audit-create-1"
    assert entry.org_id == ORG_A


def test_each_changed_field_gets_its_own_row(client, db, make_episode) -> None:
    episode = make_episode()
    before = len(rows(db, episode["id"]))
    response = client.patch(
        EPISODES + "/" + episode["id"],
        json={"title": "改名后的标题", "summary": "新增的摘要"},
        headers=auth_headers(ROLE_EDITOR, request_id="audit-update-2"),
    )
    assert response.status_code == 200

    entries = rows(db, episode["id"])
    assert len(entries) == before + 2
    by_field = {entry.field_name: entry for entry in entries}
    assert by_field["title"].old_value == episode["title"]
    assert by_field["title"].new_value == "改名后的标题"
    assert by_field["summary"].old_value == episode["summary"]
    assert by_field["summary"].new_value == "新增的摘要"
    assert {entry.action for entry in entries} == {"episode.create", "episode.update"}


def test_noop_update_writes_nothing(client, db, make_episode) -> None:
    episode = make_episode()
    before = len(rows(db, episode["id"]))
    response = client.patch(
        EPISODES + "/" + episode["id"],
        json={"title": episode["title"]},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert response.status_code == 200
    assert len(rows(db, episode["id"])) == before


def test_status_change_is_audited_with_old_and_new(client, db, make_episode) -> None:
    episode = make_episode()
    response = client.patch(
        EPISODES + "/" + episode["id"],
        json={"status": "staff_review"},
        headers=auth_headers(ROLE_EDITOR),
    )
    assert response.status_code == 200
    entries = [entry for entry in rows(db, episode["id"]) if entry.action == "episode.status"]
    assert len(entries) == 1
    assert entries[0].field_name == "status"
    assert entries[0].old_value == "draft"
    assert entries[0].new_value == "staff_review"


def test_delete_is_audited(client, db, make_episode) -> None:
    episode = make_episode()
    assert client.delete(
        EPISODES + "/" + episode["id"], headers=auth_headers(ROLE_EDITOR)
    ).status_code == 204
    entries = [entry for entry in rows(db, episode["id"]) if entry.action == "episode.delete"]
    assert len(entries) == 1
    assert entries[0].field_name == "deleted_at"
    assert entries[0].old_value is None
    assert entries[0].new_value is not None


def test_chapter_and_guest_replacement_is_audited(client, db, make_episode) -> None:
    episode = make_episode()
    client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": [{"title": "第一节", "start_seconds": 0, "end_seconds": 60}]},
        headers=auth_headers(ROLE_ADMIN),
    )
    client.put(
        EPISODES + "/" + episode["id"] + "/guests",
        json={"guests": [{"name": "嘉宾甲"}]},
        headers=auth_headers(ROLE_ADMIN),
    )
    actions = [entry.action for entry in rows(db, episode["id"])]
    assert "episode.chapters.replace" in actions
    assert "episode.guests.replace" in actions


def test_audit_rows_are_scoped_per_org(client, db, make_episode) -> None:
    episode = make_episode()
    client.patch(
        EPISODES + "/" + episode["id"],
        json={"summary": "只属于 A 租户的审计"},
        headers=auth_headers(ROLE_ADMIN),
    )
    all_rows = list(db.execute(select(AuditLog)).scalars().all())
    assert all_rows
    assert {entry.org_id for entry in all_rows} == {ORG_A}
