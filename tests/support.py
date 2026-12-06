"""Constants and helpers shared by the test modules."""

from __future__ import annotations

import uuid

EPISODES = "/api/admin/podcast/episodes"

ORG_A = uuid.UUID("11111111-1111-4111-8111-111111111111")
ORG_B = uuid.UUID("22222222-2222-4222-8222-222222222222")
SITE_A = uuid.UUID("33333333-3333-4333-8333-333333333333")

ACTOR_VIEWER = uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
ACTOR_EDITOR = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
ACTOR_ADMIN = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
ACTOR_OUTSIDER = uuid.UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")
OWNER_STAFF = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee")

ROLE_VIEWER = "podcast_viewer"
ROLE_EDITOR = "podcast_editor"
ROLE_ADMIN = "podcast_admin"

TRUNCATE_TABLES = (
    "podcast_audit_logs",
    "podcast_episode_flags",
    "podcast_episode_authorizations",
    "podcast_episode_chapters",
    "podcast_episode_guests",
    "podcast_episode_related_items",
    "podcast_episodes",
)


def auth_headers(
    role: str | None = ROLE_ADMIN,
    *,
    org: uuid.UUID = ORG_A,
    actor: uuid.UUID | None = None,
    request_id: str | None = None,
) -> dict[str, str]:
    """Headers the S2-IAM gateway is expected to inject.

    role=None means "authenticated user without any podcast role".
    """
    if actor is None:
        actor = {
            ROLE_VIEWER: ACTOR_VIEWER,
            ROLE_EDITOR: ACTOR_EDITOR,
            ROLE_ADMIN: ACTOR_ADMIN,
        }.get(role or "", ACTOR_OUTSIDER)
    headers = {"X-Actor-Id": str(actor), "X-Org-Id": str(org)}
    if role:
        headers["X-Roles"] = role
    if request_id:
        headers["X-Request-Id"] = request_id
    return headers


def create_episode_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "column": "founder_story",
        "title": "测试节目：产业资源连接",
        "summary": "虚构测试数据，用于接口验收。",
        "production_stage": "planning",
    }
    payload.update(overrides)
    return payload
