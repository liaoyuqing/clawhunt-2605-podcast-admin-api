"""HTTP layer for /api/admin/podcast/episodes.

Check order is fixed and tested: identity (401) -> role (403) -> existence and
tenant (404) -> state machine (409) -> payload validation (422). Keeping the order
stable is what makes the permission matrix assertion meaningful.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from fastapi import status as http_status
from sqlalchemy.orm import Session

from ..deps import get_current_identity, get_db_session, get_request_id
from ..iam_stub import Identity
from ..permissions import (
    ACTION_CHAPTERS_WRITE,
    ACTION_CREATE,
    ACTION_DELETE,
    ACTION_GUESTS_WRITE,
    ACTION_LIST,
    ACTION_READ,
    ACTION_RELATED_WRITE,
    ACTION_UPDATE,
    require_permission,
)
from ..schemas import (
    ChapterReplace,
    EpisodeCreate,
    EpisodeDetail,
    EpisodeListResponse,
    EpisodeStatus,
    EpisodeUpdate,
    GuestReplace,
    ProductionStage,
    RelatedItemReplace,
)
from ..services import episodes as service

router = APIRouter(prefix="/api/admin/podcast/episodes", tags=["podcast-episodes"])

IdentityDep = Annotated[Identity, Depends(get_current_identity)]
SessionDep = Annotated[Session, Depends(get_db_session)]
RequestIdDep = Annotated[str, Depends(get_request_id)]


@router.get(
    "",
    response_model=EpisodeListResponse,
    summary="节目列表（筛选 + 固定每页 20 条）",
)
def list_episodes(
    identity: IdentityDep,
    session: SessionDep,
    column: Annotated[str | None, Query(max_length=64, description="栏目")] = None,
    status: Annotated[EpisodeStatus | None, Query(description="节目状态")] = None,
    production_stage: Annotated[ProductionStage | None, Query(description="制作阶段")] = None,
    owner_staff_id: Annotated[UUID | None, Query(description="负责编导")] = None,
    site_id: Annotated[UUID | None, Query(description="站点")] = None,
    q: Annotated[str | None, Query(max_length=100, description="关键词，匹配标题与摘要")] = None,
    publish_from: Annotated[datetime | None, Query(description="发布时间区间起点（含）")] = None,
    publish_to: Annotated[datetime | None, Query(description="发布时间区间终点（含）")] = None,
    page: Annotated[int, Query(ge=1, description="页码，从 1 开始")] = 1,
) -> EpisodeListResponse:
    require_permission(identity, ACTION_LIST)
    return service.list_episodes(
        session,
        identity.org_id,
        column=column,
        status=status,
        production_stage=production_stage,
        owner_staff_id=owner_staff_id,
        site_id=site_id,
        q=q,
        publish_from=publish_from,
        publish_to=publish_to,
        page=page,
    )


@router.post(
    "",
    response_model=EpisodeDetail,
    status_code=http_status.HTTP_201_CREATED,
    summary="创建节目（默认 draft）",
)
def create_episode(
    payload: EpisodeCreate,
    identity: IdentityDep,
    session: SessionDep,
    request_id: RequestIdDep,
    response: Response,
) -> EpisodeDetail:
    require_permission(identity, ACTION_CREATE)
    episode = service.create_episode(session, identity, payload, request_id)
    response.headers["Location"] = "/api/admin/podcast/episodes/" + str(episode.id)
    return service.episode_payload(episode, detail=True)


@router.get(
    "/{episode_id}",
    response_model=EpisodeDetail,
    summary="节目详情（章节 / 嘉宾 / 相关推荐 / 授权汇总 / 标红数）",
)
def get_episode(
    episode_id: UUID,
    identity: IdentityDep,
    session: SessionDep,
) -> EpisodeDetail:
    require_permission(identity, ACTION_READ)
    episode = service.get_episode(session, identity.org_id, episode_id)
    return service.episode_payload(episode, detail=True)


@router.patch(
    "/{episode_id}",
    response_model=EpisodeDetail,
    summary="更新节目（已发布仅允许 summary 与相关推荐）",
)
def update_episode(
    episode_id: UUID,
    payload: EpisodeUpdate,
    identity: IdentityDep,
    session: SessionDep,
    request_id: RequestIdDep,
) -> EpisodeDetail:
    require_permission(identity, ACTION_UPDATE)
    episode = service.get_episode(session, identity.org_id, episode_id)
    updated = service.update_episode(session, identity, episode, payload, request_id)
    return service.episode_payload(updated, detail=True)


@router.delete(
    "/{episode_id}",
    status_code=http_status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="软删除节目（仅 draft）",
)
def delete_episode(
    episode_id: UUID,
    identity: IdentityDep,
    session: SessionDep,
    request_id: RequestIdDep,
) -> Response:
    require_permission(identity, ACTION_DELETE)
    episode = service.get_episode(session, identity.org_id, episode_id)
    service.delete_episode(session, identity, episode, request_id)
    return Response(status_code=http_status.HTTP_204_NO_CONTENT)


@router.put(
    "/{episode_id}/chapters",
    response_model=EpisodeDetail,
    summary="整体替换章节（先校验，失败不改动）",
)
def replace_chapters(
    episode_id: UUID,
    payload: ChapterReplace,
    identity: IdentityDep,
    session: SessionDep,
    request_id: RequestIdDep,
) -> EpisodeDetail:
    require_permission(identity, ACTION_CHAPTERS_WRITE)
    episode = service.get_episode(session, identity.org_id, episode_id)
    updated = service.replace_chapters(session, identity, episode, payload, request_id)
    return service.episode_payload(updated, detail=True)


@router.put(
    "/{episode_id}/guests",
    response_model=EpisodeDetail,
    summary="整体替换嘉宾列表",
)
def replace_guests(
    episode_id: UUID,
    payload: GuestReplace,
    identity: IdentityDep,
    session: SessionDep,
    request_id: RequestIdDep,
) -> EpisodeDetail:
    require_permission(identity, ACTION_GUESTS_WRITE)
    episode = service.get_episode(session, identity.org_id, episode_id)
    updated = service.replace_guests(session, identity, episode, payload, request_id)
    return service.episode_payload(updated, detail=True)


@router.put(
    "/{episode_id}/related-items",
    response_model=EpisodeDetail,
    summary="整体替换相关推荐（已发布也可改，写审计）",
)
def replace_related_items(
    episode_id: UUID,
    payload: RelatedItemReplace,
    identity: IdentityDep,
    session: SessionDep,
    request_id: RequestIdDep,
) -> EpisodeDetail:
    require_permission(identity, ACTION_RELATED_WRITE)
    episode = service.get_episode(session, identity.org_id, episode_id)
    updated = service.replace_related_items(session, identity, episode, payload, request_id)
    return service.episode_payload(updated, detail=True)
