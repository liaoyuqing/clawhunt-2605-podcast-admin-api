"""详情接口的授权汇总与 open 标红数（只做读取聚合）。"""

from __future__ import annotations

import uuid

from app.models import EpisodeAuthorization, EpisodeFlag
from support import EPISODES, ORG_A, ROLE_VIEWER, auth_headers


def add_auth(db, episode_id: str, scope: str, status: str, *, expires_at=None) -> None:
    db.add(
        EpisodeAuthorization(
            org_id=ORG_A,
            episode_id=uuid.UUID(episode_id),
            scope=scope,
            status=status,
            expires_at=expires_at,
        )
    )


def add_flag(db, episode_id: str, severity: str, status: str, code: str) -> None:
    db.add(
        EpisodeFlag(
            org_id=ORG_A,
            episode_id=uuid.UUID(episode_id),
            code=code,
            severity=severity,
            status=status,
            message="夹具产生的 " + code,
        )
    )


def detail(client, episode_id: str) -> dict:
    response = client.get(EPISODES + "/" + episode_id, headers=auth_headers(ROLE_VIEWER))
    assert response.status_code == 200, response.text
    return response.json()


def test_no_authorization_rows_reports_missing(client, make_episode) -> None:
    episode = make_episode()
    body = detail(client, episode["id"])
    summary = body["authorization"]
    assert summary["overall"] == "missing"
    assert summary["total"] == 0
    assert summary["items"] == []
    assert body["flags"] == []
    assert body["open_red_flags"] == 0


def test_all_granted_is_cleared(client, db, make_episode) -> None:
    episode = make_episode()
    add_auth(db, episode["id"], "audio", "granted")
    add_auth(db, episode["id"], "text", "granted")
    db.commit()

    summary = detail(client, episode["id"])["authorization"]
    assert summary["overall"] == "cleared"
    assert summary["total"] == 2
    assert summary["granted"] == 2
    assert summary["pending"] == 0
    assert [item["scope"] for item in summary["items"]] == ["audio", "text"]


def test_pending_or_expired_makes_it_incomplete(client, db, make_episode) -> None:
    episode = make_episode()
    add_auth(db, episode["id"], "audio", "granted")
    add_auth(db, episode["id"], "video", "pending")
    add_auth(db, episode["id"], "likeness", "expired")
    db.commit()

    summary = detail(client, episode["id"])["authorization"]
    assert summary["overall"] == "incomplete"
    assert summary["granted"] == 1
    assert summary["pending"] == 1
    assert summary["expired"] == 1
    assert summary["rejected"] == 0
    print("PASS authorization summary: granted=1 pending=1 expired=1 -> incomplete")


def test_rejected_counts_as_incomplete(client, db, make_episode) -> None:
    episode = make_episode()
    add_auth(db, episode["id"], "audio", "rejected")
    db.commit()
    summary = detail(client, episode["id"])["authorization"]
    assert summary["overall"] == "incomplete"
    assert summary["rejected"] == 1


def test_open_red_flag_count_ignores_closed_and_amber(client, db, make_episode) -> None:
    episode = make_episode()
    add_flag(db, episode["id"], "red", "open", "missing_consent")
    add_flag(db, episode["id"], "red", "open", "audio_clipping")
    add_flag(db, episode["id"], "red", "closed", "fixed_noise")
    add_flag(db, episode["id"], "amber", "open", "long_silence")
    db.commit()

    body = detail(client, episode["id"])
    assert body["open_red_flags"] == 2
    assert len(body["flags"]) == 4
    print("PASS open red flags: 2 of 4 flags counted (closed red + amber open excluded)")


def test_aggregates_are_per_episode(client, db, make_episode) -> None:
    first = make_episode(title="聚合用例一")
    second = make_episode(title="聚合用例二")
    add_flag(db, second["id"], "red", "open", "only_on_second")
    add_auth(db, second["id"], "audio", "pending")
    db.commit()

    first_body = detail(client, first["id"])
    assert first_body["open_red_flags"] == 0
    assert first_body["authorization"]["overall"] == "missing"

    second_body = detail(client, second["id"])
    assert second_body["open_red_flags"] == 1
    assert second_body["authorization"]["overall"] == "incomplete"


def test_list_items_carry_the_open_red_flag_count(client, db, make_episode) -> None:
    episode = make_episode()
    add_flag(db, episode["id"], "red", "open", "list_level")
    db.commit()
    listing = client.get(EPISODES, headers=auth_headers(ROLE_VIEWER)).json()
    assert listing["items"][0]["open_red_flags"] == 1


def test_detail_requires_auth_but_aggregates_are_read_only(client, db, make_episode) -> None:
    episode = make_episode()
    add_flag(db, episode["id"], "red", "open", "read_only")
    db.commit()
    # a viewer may read the aggregates but cannot change the episode
    assert detail(client, episode["id"])["open_red_flags"] == 1
    forbidden = client.patch(
        EPISODES + "/" + episode["id"],
        json={"summary": "viewer 不能改"},
        headers=auth_headers(ROLE_VIEWER),
    )
    assert forbidden.status_code == 403
