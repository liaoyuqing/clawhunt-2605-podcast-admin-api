"""AC-1：权限矩阵每一格都有测试，且文档 / 代码 / 运行时三者一致。"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import permissions
from support import (
    EPISODES,
    ROLE_ADMIN,
    ROLE_EDITOR,
    ROLE_VIEWER,
    auth_headers,
    create_episode_payload,
)

DOC = Path(__file__).resolve().parents[1] / "docs" / "PERMISSION_MATRIX.md"

CALLERS: dict[str, str | None] = {
    "podcast_viewer": ROLE_VIEWER,
    "podcast_editor": ROLE_EDITOR,
    "podcast_admin": ROLE_ADMIN,
    "none": None,
}

ROW_RE = re.compile(
    r"^\|\s*(?P<caller>[a-z_]+)\s*\|\s*(?P<method>[A-Z]+)\s*\|\s*(?P<path>\S+)\s*\|\s*(?P<status>\d{3})\s*\|"
)
ACTION_RE = re.compile(r"^\|\s*`(?P<action>[a-z:]+)`\s*\|\s*(?P<cells>.+?)\s*\|\s*$")


def _rows_between(text: str, start: str, end: str) -> list[str]:
    body = text.split(start, 1)[1].split(end, 1)[0]
    return [line.strip() for line in body.splitlines() if line.strip().startswith("|")]


def matrix_rows() -> list[tuple[str, str, str, int]]:
    text = DOC.read_text(encoding="utf-8")
    rows: list[tuple[str, str, str, int]] = []
    for line in _rows_between(text, "<!-- matrix-rows:start -->", "<!-- matrix-rows:end -->"):
        match = ROW_RE.match(line)
        if not match:
            continue
        rows.append(
            (
                match.group("caller"),
                match.group("method"),
                match.group("path"),
                int(match.group("status")),
            )
        )
    return rows


ROWS = matrix_rows()


def _row_id(row: tuple[str, str, str, int]) -> str:
    caller, method, path, _status = row
    tail = path.replace(EPISODES, "").strip("/").replace("{episode_id}", "{id}")
    return caller + ":" + method + ":" + (tail or "collection")


def test_matrix_document_is_complete() -> None:
    pairs = {(spec[0], spec[1]) for spec in permissions.ENDPOINTS}
    assert len(pairs) == 8, "方法 + 路径组合应为 8 个"
    assert len(ROWS) == len(pairs) * len(CALLERS) == 32
    assert {(method, path) for _c, method, path, _s in ROWS} == pairs
    for caller in CALLERS:
        seen = [(method, path) for c, method, path, _s in ROWS if c == caller]
        assert len(seen) == len(set(seen)) == len(pairs), caller
    print(
        "PASS matrix doc: " + str(len(ROWS)) + " rows = 8 endpoints x 4 callers, no gaps, no duplicates"
    )


def test_action_table_matches_code() -> None:
    text = DOC.read_text(encoding="utf-8")
    parsed: dict[str, dict[str, bool]] = {}
    for line in text.splitlines():
        match = ACTION_RE.match(line.strip())
        if not match:
            continue
        cells = [cell.strip() for cell in match.group("cells").split("|")]
        cells = [cell for cell in cells if cell]
        if len(cells) != 3:
            continue
        parsed[match.group("action")] = {
            "podcast_viewer": cells[0] == "✓",
            "podcast_editor": cells[1] == "✓",
            "podcast_admin": cells[2] == "✓",
        }
    assert set(parsed) == set(permissions.ACTION_PERMISSIONS)
    for action, allowed in permissions.ACTION_PERMISSIONS.items():
        for role in ("podcast_viewer", "podcast_editor", "podcast_admin"):
            assert parsed[action][role] == (role in allowed), action + " / " + role
    print(
        "PASS action table: " + str(len(parsed)) + " actions agree with app/permissions.py"
    )


BODIES: dict[tuple[str, str], dict] = {
    ("POST", EPISODES): create_episode_payload(),
    ("PATCH", EPISODES + "/{episode_id}"): {"summary": "矩阵测试更新摘要"},
    ("PUT", EPISODES + "/{episode_id}/chapters"): {
        "chapters": [{"title": "矩阵章节", "start_seconds": 0, "end_seconds": 60}]
    },
    ("PUT", EPISODES + "/{episode_id}/guests"): {"guests": [{"name": "矩阵嘉宾"}]},
    ("PUT", EPISODES + "/{episode_id}/related-items"): {
        "related_items": [
            {"target_type": "external_link", "url": "https://example.com/matrix", "title": "矩阵推荐"}
        ]
    },
}


def _call(client: TestClient, method: str, path: str, body, headers: dict[str, str]):
    if method == "GET":
        return client.get(path, headers=headers)
    if method == "DELETE":
        return client.delete(path, headers=headers)
    if method == "POST":
        return client.post(path, json=body, headers=headers)
    if method == "PATCH":
        return client.patch(path, json=body, headers=headers)
    return client.put(path, json=body, headers=headers)


@pytest.mark.parametrize("caller,method,path,expected", ROWS, ids=[_row_id(row) for row in ROWS])
def test_matrix_cell(client, make_episode, caller, method, path, expected) -> None:
    headers = auth_headers(CALLERS[caller])
    episode = make_episode()
    resolved = path.replace("{episode_id}", episode["id"])
    response = _call(client, method, resolved, BODIES.get((method, path)), headers)
    assert response.status_code == expected, (
        caller + " " + method + " " + resolved + " 期望 " + str(expected)
        + " 实际 " + str(response.status_code) + " body=" + response.text
    )
    print(
        "PASS [" + caller + "] " + method + " " + resolved
        + " -> " + str(response.status_code) + " (expected " + str(expected) + ")"
    )
