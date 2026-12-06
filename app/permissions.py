"""Role -> action matrix for the podcast back office.

This module is the single source of truth: routers enforce it, the permission
matrix document quotes it, and the tests assert that document, code and runtime
agree for every role x endpoint combination.

Roles (owned by S2-IAM, stubbed here):
  podcast_viewer  read only
  podcast_editor  create, and edit episodes in draft / staff_review, and submit
                  a draft for review
  podcast_admin   everything an editor can do, plus review, publish and take down

Publishing is split into two actions on purpose: an editor may move an episode
draft -> staff_review (submit), but only an admin may publish, take down or push
an episode back to draft.
"""

from __future__ import annotations

from .errors import api_error

ROLE_VIEWER = "podcast_viewer"
ROLE_EDITOR = "podcast_editor"
ROLE_ADMIN = "podcast_admin"

KNOWN_ROLES: tuple[str, ...] = (ROLE_VIEWER, ROLE_EDITOR, ROLE_ADMIN)
ALL_ROLES = frozenset(KNOWN_ROLES)

ACTION_LIST = "episode:list"
ACTION_READ = "episode:read"
ACTION_CREATE = "episode:create"
ACTION_UPDATE = "episode:update"
ACTION_DELETE = "episode:delete"
ACTION_CHAPTERS_WRITE = "episode:chapters:write"
ACTION_GUESTS_WRITE = "episode:guests:write"
ACTION_RELATED_WRITE = "episode:related:write"
ACTION_SUBMIT = "episode:submit"
ACTION_PUBLISH = "episode:publish"

READ_ROLES = frozenset({ROLE_VIEWER, ROLE_EDITOR, ROLE_ADMIN})
EDIT_ROLES = frozenset({ROLE_EDITOR, ROLE_ADMIN})
ADMIN_ONLY = frozenset({ROLE_ADMIN})

ACTION_PERMISSIONS: dict[str, frozenset[str]] = {
    ACTION_LIST: READ_ROLES,
    ACTION_READ: READ_ROLES,
    ACTION_CREATE: EDIT_ROLES,
    ACTION_UPDATE: EDIT_ROLES,
    ACTION_DELETE: EDIT_ROLES,
    ACTION_CHAPTERS_WRITE: EDIT_ROLES,
    ACTION_GUESTS_WRITE: EDIT_ROLES,
    ACTION_RELATED_WRITE: EDIT_ROLES,
    ACTION_SUBMIT: EDIT_ROLES,
    ACTION_PUBLISH: ADMIN_ONLY,
}

#: (method, path template, action, status of an allowed call on a draft episode)
ENDPOINTS: tuple[tuple[str, str, str, int], ...] = (
    ("GET", "/api/admin/podcast/episodes", ACTION_LIST, 200),
    ("POST", "/api/admin/podcast/episodes", ACTION_CREATE, 201),
    ("GET", "/api/admin/podcast/episodes/{episode_id}", ACTION_READ, 200),
    ("PATCH", "/api/admin/podcast/episodes/{episode_id}", ACTION_UPDATE, 200),
    ("DELETE", "/api/admin/podcast/episodes/{episode_id}", ACTION_DELETE, 204),
    ("PUT", "/api/admin/podcast/episodes/{episode_id}/chapters", ACTION_CHAPTERS_WRITE, 200),
    ("PUT", "/api/admin/podcast/episodes/{episode_id}/guests", ACTION_GUESTS_WRITE, 200),
    ("PUT", "/api/admin/podcast/episodes/{episode_id}/related-items", ACTION_RELATED_WRITE, 200),
)


def normalise_roles(roles: object) -> frozenset[str]:
    if isinstance(roles, str):
        candidates = roles.split(",")
    else:
        candidates = list(roles or [])
    return frozenset(str(item).strip() for item in candidates if str(item).strip())


def has_permission(roles: object, action: str) -> bool:
    granted = ACTION_PERMISSIONS.get(action)
    if granted is None:
        raise KeyError("unknown action: " + action)
    effective = normalise_roles(roles) & ALL_ROLES
    return bool(effective & granted)


def require_permission(identity: object, action: str) -> None:
    roles = normalise_roles(getattr(identity, "roles", ()))
    if not has_permission(roles, action):
        raise api_error(
            403,
            "role_forbidden",
            "当前角色无权执行该操作",
            action=action,
            roles=sorted(roles),
            required_roles=sorted(ACTION_PERMISSIONS[action]),
        )


def endpoint_status(role: str, action: str) -> int:
    """Status a single-role caller should get on a healthy draft episode."""
    for _method, _path, endpoint_action, allowed_status in ENDPOINTS:
        if endpoint_action != action:
            continue
        return allowed_status if has_permission({role}, action) else 403
    raise KeyError("unknown action: " + action)
