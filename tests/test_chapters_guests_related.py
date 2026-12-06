"""章节 / 嘉宾 / 相关推荐的整体替换与章节校验。"""

from __future__ import annotations

from support import EPISODES, ROLE_ADMIN, ROLE_EDITOR, auth_headers


def chapters(count: int, *, step: int = 60) -> list[dict]:
    return [
        {
            "title": "第 " + str(index + 1) + " 节",
            "start_seconds": index * step,
            "end_seconds": (index + 1) * step - 1,
        }
        for index in range(count)
    ]


def test_replace_chapters_assigns_positions_and_order(client, make_episode) -> None:
    episode = make_episode(duration_seconds=600)
    response = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": chapters(3)},
        headers=auth_headers(ROLE_EDITOR),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["position"] for item in body["chapters"]] == [1, 2, 3]
    assert [item["title"] for item in body["chapters"]] == ["第 1 节", "第 2 节", "第 3 节"]
    assert body["chapters"][1]["start_seconds"] == 60
    print("PASS chapters replace: 3 chapters, positions 1..3")


def test_replace_chapters_removes_the_previous_list(client, make_episode) -> None:
    episode = make_episode(duration_seconds=600)
    first = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": chapters(4)},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert len(first.json()["chapters"]) == 4

    second = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": [{"title": "唯一章节", "start_seconds": 0, "end_seconds": 120}]},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert second.status_code == 200
    assert len(second.json()["chapters"]) == 1
    assert second.json()["chapters"][0]["position"] == 1

    cleared = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": []},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert cleared.status_code == 200
    assert cleared.json()["chapters"] == []


def test_overlapping_chapters_are_rejected_and_nothing_changes(client, make_episode) -> None:
    episode = make_episode(duration_seconds=600)
    ok = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": chapters(2)},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert ok.status_code == 200

    bad = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={
            "chapters": [
                {"title": "第一节", "start_seconds": 0, "end_seconds": 100},
                {"title": "重叠章节", "start_seconds": 50, "end_seconds": 200},
            ]
        },
        headers=auth_headers(ROLE_ADMIN),
    )
    assert bad.status_code == 422
    detail = bad.json()["detail"]
    assert detail["code"] == "chapter_validation_failed"
    assert detail["errors"][0]["code"] == "chapter_overlap"
    assert detail["errors"][0]["index"] == 1

    still = client.get(EPISODES + "/" + episode["id"], headers=auth_headers(ROLE_ADMIN)).json()
    assert [item["title"] for item in still["chapters"]] == ["第 1 节", "第 2 节"]


def test_chapter_range_and_duration_boundaries(client, make_episode) -> None:
    episode = make_episode(duration_seconds=600)

    reversed_range = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": [{"title": "倒序", "start_seconds": 100, "end_seconds": 100}]},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert reversed_range.status_code == 422
    assert reversed_range.json()["detail"]["errors"][0]["code"] == "chapter_range_invalid"

    beyond_duration = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": [{"title": "超出时长", "start_seconds": 500, "end_seconds": 900}]},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert beyond_duration.status_code == 422
    assert beyond_duration.json()["detail"]["errors"][0]["code"] == "chapter_out_of_range"

    negative = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": [{"title": "负数", "start_seconds": -1, "end_seconds": 60}]},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert negative.status_code == 422


def test_too_many_chapters_are_rejected(client, make_episode) -> None:
    episode = make_episode(duration_seconds=100000)
    response = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": chapters(61)},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert response.status_code == 422


def test_blank_chapter_title_is_rejected(client, make_episode) -> None:
    episode = make_episode()
    response = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": [{"title": "   ", "start_seconds": 0, "end_seconds": 60}]},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert response.status_code == 422


def test_replace_guests(client, make_episode) -> None:
    episode = make_episode()
    response = client.put(
        EPISODES + "/" + episode["id"] + "/guests",
        json={
            "guests": [
                {"name": "嘉宾甲", "title": "创始人", "organization": "虚构科技", "is_primary": True},
                {"name": "嘉宾乙", "title": "投资人", "is_primary": False},
            ]
        },
        headers=auth_headers(ROLE_EDITOR),
    )
    assert response.status_code == 200, response.text
    guests = response.json()["guests"]
    assert [item["position"] for item in guests] == [1, 2]
    assert guests[0]["is_primary"] is True
    assert guests[1]["organization"] is None

    replaced = client.put(
        EPISODES + "/" + episode["id"] + "/guests",
        json={"guests": [{"name": "嘉宾丙"}]},
        headers=auth_headers(ROLE_EDITOR),
    )
    assert len(replaced.json()["guests"]) == 1
    assert replaced.json()["guests"][0]["name"] == "嘉宾丙"


def test_replace_related_items(client, make_episode) -> None:
    episode = make_episode()
    other = make_episode(title="被推荐的另一期")
    response = client.put(
        EPISODES + "/" + episode["id"] + "/related-items",
        json={
            "related_items": [
                {"target_type": "episode", "target_id": other["id"], "title": "关联节目"},
                {
                    "target_type": "external_link",
                    "url": "https://example.com/report",
                    "title": "外部报告",
                },
            ]
        },
        headers=auth_headers(ROLE_ADMIN),
    )
    assert response.status_code == 200, response.text
    items = response.json()["related_items"]
    assert [item["target_type"] for item in items] == ["episode", "external_link"]
    assert items[1]["url"] == "https://example.com/report"


def test_related_item_shape_validation(client, make_episode) -> None:
    episode = make_episode()
    missing_url = client.put(
        EPISODES + "/" + episode["id"] + "/related-items",
        json={"related_items": [{"target_type": "external_link", "title": "没有链接"}]},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert missing_url.status_code == 422

    missing_target = client.put(
        EPISODES + "/" + episode["id"] + "/related-items",
        json={"related_items": [{"target_type": "episode", "title": "没有目标"}]},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert missing_target.status_code == 422


def test_published_episode_locks_chapters_and_guests_but_not_related_items(
    client, make_episode, publish
) -> None:
    episode = make_episode()
    publish(episode["id"])

    chapters_response = client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": chapters(1)},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert chapters_response.status_code == 409
    assert chapters_response.json()["detail"]["code"] == "episode_state_locked"

    guests_response = client.put(
        EPISODES + "/" + episode["id"] + "/guests",
        json={"guests": [{"name": "发布后加嘉宾"}]},
        headers=auth_headers(ROLE_ADMIN),
    )
    assert guests_response.status_code == 409

    related_response = client.put(
        EPISODES + "/" + episode["id"] + "/related-items",
        json={
            "related_items": [
                {"target_type": "external_link", "url": "https://example.com/new", "title": "发布后加推荐"}
            ]
        },
        headers=auth_headers(ROLE_ADMIN),
    )
    assert related_response.status_code == 200


def test_detail_exposes_chapters_guests_and_related_items(client, make_episode) -> None:
    episode = make_episode()
    client.put(
        EPISODES + "/" + episode["id"] + "/chapters",
        json={"chapters": chapters(2)},
        headers=auth_headers(ROLE_ADMIN),
    )
    client.put(
        EPISODES + "/" + episode["id"] + "/guests",
        json={"guests": [{"name": "嘉宾甲"}]},
        headers=auth_headers(ROLE_ADMIN),
    )
    client.put(
        EPISODES + "/" + episode["id"] + "/related-items",
        json={
            "related_items": [
                {"target_type": "external_link", "url": "https://example.com/a", "title": "推荐 A"}
            ]
        },
        headers=auth_headers(ROLE_ADMIN),
    )
    body = client.get(EPISODES + "/" + episode["id"], headers=auth_headers(ROLE_ADMIN)).json()
    assert len(body["chapters"]) == 2
    assert len(body["guests"]) == 1
    assert len(body["related_items"]) == 1
