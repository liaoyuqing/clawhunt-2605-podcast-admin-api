"""ASGI application factory.

Importing this module never opens a database connection: the engine is created on
first use, so exporting the OpenAPI document needs nothing but Python.
"""

from __future__ import annotations

from fastapi import FastAPI

from .routers import episodes, health

DESCRIPTION = """
会员空间平台 · 工作台「创始人播客栏目」节目管理接口。

* 全部接口位于 `/api/admin/podcast/episodes`；
* 租户隔离：调用方 org 取自统一身份模块（本单为桩），跨 org 一律 404；
* 权限：podcast_viewer 只读，podcast_editor 可编辑 draft / staff_review，
  podcast_admin 可审核、发布、下架；
* 已发布节目只允许修改 summary 与相关推荐，且每次修改写审计日志；
* 每页固定 20 条。
"""


def create_app() -> FastAPI:
    application = FastAPI(
        title="会员空间平台 · 后台节目管理接口",
        version="1.0.0",
        description=DESCRIPTION,
    )
    application.include_router(health.router)
    application.include_router(episodes.router)
    return application


app = create_app()
