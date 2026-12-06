"""Liveness probe (no database access, no identity)."""

from __future__ import annotations

from fastapi import APIRouter

from ..config import EPISODE_PAGE_SIZE

router = APIRouter(tags=["ops"])


@router.get("/healthz", summary="存活探针")
def healthz() -> dict[str, object]:
    return {
        "status": "ok",
        "service": "podcast-admin-api",
        "page_size": EPISODE_PAGE_SIZE,
    }
