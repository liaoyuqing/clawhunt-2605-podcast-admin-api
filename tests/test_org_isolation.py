"""AC-2 跨 org 读取返回 404（同一租户对照 200）。"""

from __future__ import annotations

import uuid

import pytest

from support import EPISODES, ORG_A, ORG_B, ROLE_ADMIN, auth_headers

ENDPOINTS_ON_ID = (
    ("GET", "", None),
    ("PATCH", "", {"title": "跨租户越权改标题"}),
    ("DELETE", "", None),
    ("PUT", "/chapters", {"chapters": [{"title": "越权章节", "start_seconds": 0, "end_seconds": 10}]}),
    ("PUT", "/guests", {"guests": [{"name": "越权嘉宾"}]}),
    (
        "PUT",
        "/related-items",
        {"related_items": [{"target_type": "external_link", "url": "https://example.com/x", "title": "越权推荐"}]},
    ),
)


def _call(client, method: str, path: str, headers: dict, body):
    if method == "GET":
        return client.get(path, headers=headers)
    if method == "DELETE":
        return client.delete(path, headers=headers)
    if method == "PATCH":
        return client.patch(path, json=body, headers=headers)
    return client.put(path, json=body, headers=headers)


@pytest.mark.parametrize("method,suffix,body", ENDPOINTS_ON_ID, ids=[m + (s or "-root") for m, s, _b in ENDPOINTS_ON_ID])
def test_cross_org_access_returns_404(client, make_episode, method, suffix, body) -> None:
    episode = make_episode(org=ORG_A, title="A 租户的节目")
    path = EPISODES + "/" + episode["id"] + suffix

    # control: the owning tenant succeeds
    own = _call(client, method, path, auth_headers(ROLE_ADMIN, org=ORG_A), body)
    assert own.status_code in (200, 204), own.text

    # same id, different org -> 404, never 403 (the id must not leak)
    foreign = _call(client, method, path, auth_headers(ROLE_ADMIN, org=ORG_B), body)
    assert foreign.status_code == 404, foreign.text
    assert foreign.json()["detail"]["code"] == "episode_not_found"
    print("PASS cross-org " + method + " " + (suffix or "/{id}") + " control=200 foreign=404")


def test_cross_org_list_is_empty(client, make_episode) -> None:
    make_episode(org=ORG_A, title="A 租户节目一")
    make_episode(org=ORG_A, title="A 租户节目二")

    own = client.get(EPISODES, headers=auth_headers(ROLE_ADMIN, org=ORG_A))
    foreign = client.get(EPISODES, headers=auth_headers(ROLE_ADMIN, org=ORG_B))
    assert own.json()["total"] == 2
    assert foreign.json()["total"] == 0
    assert foreign.json()["items"] == []


def test_unknown_episode_id_is_404_not_403(client) -> None:
    missing = str(uuid.uuid4())
    response = client.get(
        EPISODES + "/" + missing, headers=auth_headers(ROLE_ADMIN, org=ORG_A)
    )
    assert response.status_code == 404


def test_soft_deleted_episode_is_404_for_its_own_org(client, make_episode) -> None:
    episode = make_episode()
    deleted = client.delete(
        EPISODES + "/" + episode["id"], headers=auth_headers(ROLE_ADMIN, org=ORG_A)
    )
    assert deleted.status_code == 204
    again = client.get(EPISODES + "/" + episode["id"], headers=auth_headers(ROLE_ADMIN, org=ORG_A))
    assert again.status_code == 404
