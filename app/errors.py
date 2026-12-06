"""Uniform error envelope.

Every 4xx/5xx response body is {"detail": {"code": "...", "message": "...", ...}}
so the workbench can branch on a stable machine code instead of parsing text.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException


def api_error(status_code: int, code: str, message: str, **extra: Any) -> HTTPException:
    detail: dict[str, Any] = {"code": code, "message": message}
    detail.update(extra)
    return HTTPException(status_code=status_code, detail=detail)
