"""列表筛选、固定分页、软删除与创建校验。"""

from __future__ import annotations

import uuid

from support import (
    EPISODES,
    ORG_A,
    ORG_B,
    OWNER_STAFF,
    ROLE_ADMIN,
    ROLE_EDITOR,
    ROLE_VIEWER,
    auth_headers,
    create_episode_payload,
)


def test_page_size_is_fixed_at_20(client, make_episode) -> None:
    for index in range(1, 26):
        make_episode(title="分页节目 " + str(index).zfill(2))

    first = client.get(
        EPISODES, params={"page": 1}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert first["page_size"] == 20
    assert first["total"] == 25
    assert first["pages"] == 2
    assert len(first["items"]) == 20

    second = client.get(
        EPISODES, params={"page": 2}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert len(second["items"]) == 5
    assert second["total"] == 25

    beyond = client.get(
        EPISODES, params={"page": 3}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert beyond["items"] == []
    assert beyond["total"] == 25
    print("PASS pagination: page1=20 page2=5 page3=0 total=25 pages=2")


def test_page_size_query_parameter_is_ignored(client, make_episode) -> None:
    for index in range(1, 23):
        make_episode(title="固定页长 " + str(index).zfill(2))
    body = client.get(
        EPISODES, params={"page": 1, "page_size": 5}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert body["page_size"] == 20
    assert len(body["items"]) == 20


def test_page_zero_is_rejected(client) -> None:
    response = client.get(EPISODES, params={"page": 0}, headers=auth_headers(ROLE_VIEWER))
    assert response.status_code == 422


def test_filters_by_column_stage_owner_status(client, make_episode, publish) -> None:
    founder = make_episode(
        column="founder_story", production_stage="planning", owner_staff_id=str(OWNER_STAFF)
    )
    insight = make_episode(column="industry_insight", production_stage="editing")
    published = make_episode(column="founder_story", production_stage="ready")
    publish(published["id"])

    by_column = client.get(
        EPISODES, params={"column": "founder_story"}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert by_column["total"] == 2

    by_stage = client.get(
        EPISODES, params={"production_stage": "editing"}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert [item["id"] for item in by_stage["items"]] == [insight["id"]]

    by_owner = client.get(
        EPISODES, params={"owner_staff_id": str(OWNER_STAFF)}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert [item["id"] for item in by_owner["items"]] == [founder["id"]]

    by_status = client.get(
        EPISODES, params={"status": "published"}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert [item["id"] for item in by_status["items"]] == [published["id"]]

    combined = client.get(
        EPISODES,
        params={"column": "founder_story", "status": "draft"},
        headers=auth_headers(ROLE_VIEWER),
    ).json()
    assert [item["id"] for item in combined["items"]] == [founder["id"]]


def test_keyword_matches_title_and_summary_and_escapes_wildcards(client, make_episode) -> None:
    percent = make_episode(title="会员增长复盘 100% 实战", summary="百分比符号必须按字面匹配")
    plain = make_episode(title="会员增长复盘 80 分", summary="季度战略拆解")

    by_title = client.get(
        EPISODES, params={"q": "会员增长"}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert by_title["total"] == 2

    by_summary = client.get(
        EPISODES, params={"q": "战略拆解"}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert [item["id"] for item in by_summary["items"]] == [plain["id"]]

    # "%" is a literal here: an unescaped ILIKE would match both rows
    literal = client.get(
        EPISODES, params={"q": "100%"}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert [item["id"] for item in literal["items"]] == [percent["id"]]
    print("PASS keyword filter: title/summary hit + escaped % wildcard")


def test_publish_range_filter(client, make_episode) -> None:
    make_episode(title="三月节目", publish_at="2026-03-01T00:00:00+00:00")
    april = make_episode(title="四月节目", publish_at="2026-04-15T00:00:00+00:00")
    make_episode(title="五月节目", publish_at="2026-05-20T00:00:00+00:00")

    from_april = client.get(
        EPISODES, params={"publish_from": "2026-04-01T00:00:00+00:00"}, headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert from_april["total"] == 2

    only_april = client.get(
        EPISODES,
        params={
            "publish_from": "2026-04-01T00:00:00+00:00",
            "publish_to": "2026-04-30T23:59:59+00:00",
        },
        headers=auth_headers(ROLE_VIEWER),
    ).json()
    assert [item["id"] for item in only_april["items"]] == [april["id"]]

    invalid = client.get(
        EPISODES,
        params={
            "publish_from": "2026-05-01T00:00:00+00:00",
            "publish_to": "2026-04-01T00:00:00+00:00",
        },
        headers=auth_headers(ROLE_VIEWER),
    )
    assert invalid.status_code == 422
    assert invalid.json()["detail"]["code"] == "publish_range_invalid"


def test_list_is_ordered_by_most_recently_updated(client, make_episode) -> None:
    first = make_episode(title="较早的节目")
    second = make_episode(title="较晚的节目")
    patched = client.patch(
        EPISODES + "/" + first["id"],
        json={"summary": "更新后应排在最前"},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert patched.status_code == 200
    body = client.get(EPISODES, headers=auth_headers(ROLE_VIEWER)).json()
    assert body["items"][0]["id"] == first["id"]


def test_create_rejects_foreign_org_and_published_status(client) -> None:
    foreign = client.post(
        EPISODES,
        json=create_episode_payload(org_id=str(ORG_B)),
        headers=auth_headers(ROLE_ADMIN, org=ORG_A),
    )
    assert foreign.status_code == 403
    assert foreign.json()["detail"]["code"] == "org_mismatch"

    published = client.post(
        EPISODES,
        json=create_episode_payload(status="published"),
        headers=auth_headers(ROLE_ADMIN),
    )
    assert published.status_code == 422

    same_org = client.post(
        EPISODES,
        json=create_episode_payload(org_id=str(ORG_A)),
        headers=auth_headers(ROLE_ADMIN, org=ORG_A),
    )
    assert same_org.status_code == 201


def test_editor_can_create_a_episode_already_in_staff_review(client) -> None:
    response = client.post(
        EPISODES,
        json=create_episode_payload(status="staff_review"),
        headers=auth_headers(ROLE_EDITOR),
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "staff_review"
    assert response.json()["reviewed_by"] is not None


def test_create_returns_location_header(client) -> None:
    response = client.post(
        EPISODES, json=create_episode_payload(), headers=auth_headers(ROLE_ADMIN)
    )
    assert response.status_code == 201
    assert response.headers["location"] == EPISODES + "/" + response.json()["id"]


def test_soft_delete_draft_then_404_and_list_exclusion(client, make_episode) -> None:
    keep = make_episode(title="保留的草稿")
    doomed = make_episode(title="待删除的草稿")

    deleted = client.delete(EPISODES + "/" + doomed["id"], headers=auth_headers(ROLE_EDITOR))
    assert deleted.status_code == 204
    assert deleted.content == b""

    assert client.get(
        EPISODES + "/" + doomed["id"], headers=auth_headers(ROLE_VIEWER)
    ).status_code == 404
    listing = client.get(EPISODES, headers=auth_headers(ROLE_VIEWER)).json()
    assert [item["id"] for item in listing["items"]] == [keep["id"]]
    assert client.delete(
        EPISODES + "/" + doomed["id"], headers=auth_headers(ROLE_EDITOR)
    ).status_code == 404


def test_get_detail_returns_the_created_values(client, make_episode) -> None:
    created = make_episode(
        title="创始人访谈第一季",
        summary="第一季简介",
        description="更长的描述",
        column="founder_story",
        production_stage="recording",
        duration_seconds=1820,
        owner_staff_id=str(OWNER_STAFF),
    )
    body = client.get(
        EPISODES + "/" + created["id"], headers=auth_headers(ROLE_VIEWER)
    ).json()
    assert body["title"] == "创始人访谈第一季"
    assert body["column"] == "founder_story"
    assert body["status"] == "draft"
    assert body["production_stage"] == "recording"
    assert body["duration_seconds"] == 1820
    assert body["owner_staff_id"] == str(OWNER_STAFF)
    assert body["org_id"] == str(ORG_A)
    assert body["deleted_at"] is None
    assert body["chapters"] == []
    assert body["guests"] == []
    assert body["related_items"] == []
    assert body["open_red_flags"] == 0


def test_unknown_id_is_404_and_bad_uuid_is_422(client) -> None:
    assert client.get(
        EPISODES + "/" + str(uuid.uuid4()), headers=auth_headers(ROLE_VIEWER)
    ).status_code == 404
    assert client.get(
        EPISODES + "/not-a-uuid", headers=auth_headers(ROLE_VIEWER)
    ).status_code == 422
