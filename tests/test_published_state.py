"""AC-3 已发布节目的写保护与审计日志。"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models import AuditLog
from support import (
    ACTOR_ADMIN,
    ACTOR_EDITOR,
    EPISODES,
    ORG_A,
    ROLE_ADMIN,
    ROLE_EDITOR,
    auth_headers,
)


def audit_rows(db, episode_id: str):
    return list(
        db.execute(
            select(AuditLog)
            .where(AuditLog.episode_id == uuid.UUID(episode_id))
            .order_by(AuditLog.created_at, AuditLog.field_name)
        )
        .scalars()
        .all()
    )


def test_publish_sets_published_at_and_reviewer(client, make_episode, publish) -> None:
    episode = make_episode(summary="上线时的摘要")
    body = publish(episode["id"])
    assert body["status"] == "published"
    assert body["published_at"] is not None
    assert body["reviewed_by"] == str(ACTOR_ADMIN)
    assert body["publish_at"] is not None


def test_published_title_patch_returns_409(client, make_episode, publish) -> None:
    episode = make_episode()
    publish(episode["id"])

    response = client.patch(
        EPISODES + "/" + episode["id"],
        json={"title": "发布后改标题"},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "published_field_locked"
    assert "title" in detail["fields"]

    unchanged = client.get(EPISODES + "/" + episode["id"], headers=auth_headers(ROLE_ADMIN))
    assert unchanged.json()["title"] == episode["title"]


def test_published_editor_title_patch_returns_409_too(client, make_episode, publish) -> None:
    episode = make_episode()
    publish(episode["id"])
    response = client.patch(
        EPISODES + "/" + episode["id"],
        json={"title": "编辑改发布态标题"},
        headers=auth_headers(ROLE_EDITOR),
    )
    assert response.status_code == 409, response.text


def test_published_summary_patch_succeeds_and_writes_one_audit_row(client, db, make_episode, publish) -> None:
    episode = make_episode(summary="上线时的摘要")
    publish(episode["id"])
    before = len(audit_rows(db, episode["id"]))

    response = client.patch(
        EPISODES + "/" + episode["id"],
        json={"summary": "发布后修订的摘要"},
        headers=auth_headers(ROLE_ADMIN, request_id="ac3-summary-001"),
    )
    assert response.status_code == 200, response.text
    assert response.json()["summary"] == "发布后修订的摘要"

    rows = audit_rows(db, episode["id"])
    assert len(rows) == before + 1
    entry = rows[-1]
    assert entry.action == "episode.update"
    assert entry.field_name == "summary"
    assert entry.old_value == "上线时的摘要"
    assert entry.new_value == "发布后修订的摘要"
    assert entry.actor_id == ACTOR_ADMIN
    assert entry.request_id == "ac3-summary-001"
    assert entry.org_id == ORG_A
    print(
        "PASS published summary audit: field=" + entry.field_name
        + " old=" + str(entry.old_value)
        + " new=" + str(entry.new_value)
        + " actor=" + str(entry.actor_id)
    )


def test_published_editor_summary_patch_also_audited_with_editor_identity(client, db, make_episode, publish) -> None:
    episode = make_episode(summary="摘要 v1")
    publish(episode["id"])
    before = len(audit_rows(db, episode["id"]))
    response = client.patch(
        EPISODES + "/" + episode["id"],
        json={"summary": "摘要 v2"},
        headers=auth_headers(ROLE_EDITOR),
    )
    assert response.status_code == 200, response.text
    rows = audit_rows(db, episode["id"])
    assert len(rows) == before + 1
    assert rows[-1].actor_id == ACTOR_EDITOR


def test_published_multi_field_patch_is_rejected_atomically(client, db, make_episode, publish) -> None:
    episode = make_episode(summary="原始摘要")
    publish(episode["id"])
    before = len(audit_rows(db, episode["id"]))

    response = client.patch(
        EPISODES + "/" + episode["id"],
        json={"summary": "会被回滚的摘要", "title": "会被回滚的标题"},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert response.status_code == 409
    assert len(audit_rows(db, episode["id"])) == before
    body = client.get(EPISODES + "/" + episode["id"], headers=auth_headers(ROLE_ADMIN)).json()
    assert body["summary"] == "原始摘要"


def test_published_noop_summary_writes_no_audit_row(client, db, make_episode, publish) -> None:
    episode = make_episode(summary="同一段摘要")
    publish(episode["id"])
    before = len(audit_rows(db, episode["id"]))
    response = client.patch(
        EPISODES + "/" + episode["id"],
        json={"summary": "同一段摘要"},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert response.status_code == 200
    assert len(audit_rows(db, episode["id"])) == before


def test_published_related_items_are_editable_and_audited(client, db, make_episode, publish) -> None:
    episode = make_episode()
    publish(episode["id"])
    before = len(audit_rows(db, episode["id"]))

    response = client.put(
        EPISODES + "/" + episode["id"] + "/related-items",
        json={
            "related_items": [
                {"target_type": "external_link", "url": "https://example.com/reading", "title": "延伸阅读"}
            ]
        },
        headers=auth_headers(ROLE_EDITOR),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["title"] for item in body["related_items"]] == ["延伸阅读"]

    rows = audit_rows(db, episode["id"])
    assert len(rows) == before + 1
    assert rows[-1].action == "episode.related_items.replace"
    assert rows[-1].field_name == "related_items"
    assert rows[-1].new_value and "延伸阅读" in rows[-1].new_value


def test_published_delete_returns_409(client, make_episode, publish) -> None:
    episode = make_episode()
    publish(episode["id"])
    response = client.delete(EPISODES + "/" + episode["id"], headers=auth_headers(ROLE_ADMIN))
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "episode_delete_conflict"


def test_staff_review_delete_returns_409(client, make_episode) -> None:
    episode = make_episode()
    submit = client.patch(
        EPISODES + "/" + episode["id"],
        json={"status": "staff_review"},
        headers=auth_headers(ROLE_EDITOR),
    )
    assert submit.status_code == 200
    response = client.delete(EPISODES + "/" + episode["id"], headers=auth_headers(ROLE_EDITOR))
    assert response.status_code == 409


def test_editor_may_submit_but_not_publish(client, make_episode) -> None:
    episode = make_episode()
    submit = client.patch(
        EPISODES + "/" + episode["id"],
        json={"status": "staff_review"},
        headers=auth_headers(ROLE_EDITOR),
    )
    assert submit.status_code == 200, submit.text
    assert submit.json()["status"] == "staff_review"

    publish_attempt = client.patch(
        EPISODES + "/" + episode["id"],
        json={"status": "published"},
        headers=auth_headers(ROLE_EDITOR),
    )
    assert publish_attempt.status_code == 403
    assert publish_attempt.json()["detail"]["code"] == "role_forbidden"


def test_invalid_transition_returns_409(client, make_episode) -> None:
    episode = make_episode()
    response = client.patch(
        EPISODES + "/" + episode["id"],
        json={"status": "published"},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "status_transition_invalid"


def test_take_down_then_edit_is_locked_until_republished(client, make_episode, publish) -> None:
    episode = make_episode()
    publish(episode["id"])
    offline = client.patch(
        EPISODES + "/" + episode["id"],
        json={"status": "offline"},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert offline.status_code == 200
    assert offline.json()["status"] == "offline"
    assert offline.json()["offline_at"] is not None

    locked = client.patch(
        EPISODES + "/" + episode["id"],
        json={"title": "下架后改标题"},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert locked.status_code == 409
    assert locked.json()["detail"]["code"] == "offline_field_locked"

    republished = client.patch(
        EPISODES + "/" + episode["id"],
        json={"status": "published"},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert republished.status_code == 200
    assert republished.json()["status"] == "published"
    assert republished.json()["offline_at"] is None
