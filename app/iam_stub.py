"""S2-IAM stub.

The real ticket S2-IAM (身份、角色与数据范围) owns authentication, role assignment
and the data scope. That module is not delivered yet, so this file is the one and
only integration point for identity: it trusts headers that the IAM gateway is
expected to inject *after* it has verified the session.

Replacing the stub: implement `load_identity` with a call into the S2-IAM SDK
(token verification + role lookup) and keep the `Identity` shape. No router,
service or test reads headers directly, so nothing else has to change.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fastapi import Request

from .errors import api_error
from .permissions import ALL_ROLES, normalise_roles

#: Headers the IAM gateway must set. Declared here so the contract is greppable.
ACTOR_HEADER = "X-Actor-Id"
ORG_HEADER = "X-Org-Id"
SITE_HEADER = "X-Site-Id"
ROLES_HEADER = "X-Roles"


@dataclass(frozen=True)
class Identity:
    """Authenticated caller resolved from the unified identity module."""

    user_id: UUID
    org_id: UUID
    site_id: UUID | None
    roles: frozenset[str]

    @property
    def podcast_roles(self) -> tuple[str, ...]:
        return tuple(sorted(self.roles & ALL_ROLES))


def _uuid_header(request: Request, header: str, *, required: bool) -> UUID | None:
    raw = (request.headers.get(header) or "").strip()
    if not raw:
        if required:
            raise api_error(
                401,
                "identity_required",
                "缺少统一身份模块注入的身份头（X-Actor-Id / X-Org-Id）",
                header=header,
            )
        return None
    try:
        return UUID(raw)
    except ValueError:
        raise api_error(401, "identity_invalid", "身份头不是合法 UUID", header=header) from None


def load_identity(request: Request) -> Identity:
    """Resolve the caller. 401 when the stub headers are absent or malformed."""
    user_id = _uuid_header(request, ACTOR_HEADER, required=True)
    org_id = _uuid_header(request, ORG_HEADER, required=True)
    site_id = _uuid_header(request, SITE_HEADER, required=False)
    roles = normalise_roles(request.headers.get(ROLES_HEADER) or "")
    return Identity(user_id=user_id, org_id=org_id, site_id=site_id, roles=roles)
