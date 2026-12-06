"""身份、校验与错误信封。"""

from __future__ import annotations

from support import EPISODES, ORG_A, ROLE_VIEWER, auth_headers, create_episode_payload


def test_missing_identity_headers_are_401(client) -> None:
    response = client.get(EPISODES)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "identity_required"

    only_actor = client.get(EPISODES, headers={"X-Actor-Id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"})
    assert only_actor.status_code == 401
    assert only_actor.json()["detail"]["header"] == "X-Org-Id"


def test_malformed_identity_uuid_is_401(client) -> None:
    response = client.get(
        EPISODES,
        headers={"X-Actor-Id": "not-a-uuid", "X-Org-Id": str(ORG_A)},
    )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "identity_invalid"


def test_authenticated_caller_without_podcast_role_is_403(client) -> None:
    response = client.get(EPISODES, headers=auth_headers(role=None))
    assert response.status_code == 403
    detail = response.json()["detail"]
    assert detail["code"] == "role_forbidden"
    assert detail["action"] == "episode:list"


def test_error_envelope_is_uniform(client) -> None:
    response = client.get(EPISODES)
    detail = response.json()["detail"]
    assert set(detail) >= {"code", "message"}
    assert isinstance(detail["message"], str) and detail["message"]


def test_create_validation_bounds(client) -> None:
    headers = auth_headers()

    blank_title = client.post(EPISODES, json=create_episode_payload(title="   "), headers=headers)
    assert blank_title.status_code == 422

    long_title = client.post(
        EPISODES, json=create_episode_payload(title="节" * 201), headers=headers
    )
    assert long_title.status_code == 422

    long_summary = client.post(
        EPISODES, json=create_episode_payload(summary="摘" * 601), headers=headers
    )
    assert long_summary.status_code == 422

    no_column = create_episode_payload()
    no_column.pop("column")
    assert client.post(EPISODES, json=no_column, headers=headers).status_code == 422

    bad_stage = client.post(
        EPISODES, json=create_episode_payload(production_stage="unknown"), headers=headers
    )
    assert bad_stage.status_code == 422

    bad_duration = client.post(
        EPISODES, json=create_episode_payload(duration_seconds=0), headers=headers
    )
    assert bad_duration.status_code == 422

    unknown_field = client.post(
        EPISODES, json=create_episode_payload(mystery=1), headers=headers
    )
    assert unknown_field.status_code == 422


def test_patch_validation_bounds(client, make_episode) -> None:
    episode = make_episode()
    path = EPISODES + "/" + episode["id"]
    headers = auth_headers()

    assert client.patch(path, json={}, headers=headers).status_code == 422
    assert client.patch(path, json={"title": None}, headers=headers).status_code == 422
    assert client.patch(path, json={"summary": "摘" * 601}, headers=headers).status_code == 422
    assert client.patch(path, json={"status": "archived"}, headers=headers).status_code == 422
    assert client.patch(path, json={"nope": "x"}, headers=headers).status_code == 422


def test_list_query_validation(client) -> None:
    headers = auth_headers(ROLE_VIEWER)
    assert client.get(EPISODES, params={"status": "deleted"}, headers=headers).status_code == 422
    assert client.get(EPISODES, params={"page": 0}, headers=headers).status_code == 422
    assert client.get(EPISODES, params={"page": "abc"}, headers=headers).status_code == 422
    assert client.get(
        EPISODES, params={"owner_staff_id": "not-a-uuid"}, headers=headers
    ).status_code == 422


def test_health_endpoint_is_open(client) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
