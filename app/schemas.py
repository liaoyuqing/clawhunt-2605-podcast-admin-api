"""Request / response models (Pydantic v2).

The API field is `column` (栏目), while the ORM attribute is `column_key` because
`column` is a reserved word in SQL. Aliases keep the wire contract stable.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

EpisodeStatus = Literal["draft", "staff_review", "published", "offline"]
CreationStatus = Literal["draft", "staff_review"]
ProductionStage = Literal["planning", "recording", "editing", "review", "ready"]
TargetType = Literal["episode", "article", "external_link"]
AuthorizationScope = Literal["audio", "video", "text", "likeness"]
AuthorizationStatus = Literal["granted", "pending", "expired", "rejected"]
FlagSeverity = Literal["red", "amber"]
FlagStatus = Literal["open", "closed"]

COLUMN_ALIAS = AliasChoices("column", "column_key")

TITLE_MAX = 200
SUMMARY_MAX = 600


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


def _strip_required(value: str) -> str:
    stripped = (value or "").strip()
    if not stripped:
        raise ValueError("must not be blank")
    return stripped


class EpisodeCreate(ORMModel):
    """Create payload. Unknown fields are rejected, not silently dropped."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True, extra="forbid")

    column: str = Field(
        min_length=1,
        max_length=64,
        validation_alias=COLUMN_ALIAS,
        serialization_alias="column",
        description="栏目标识",
    )
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    summary: str | None = Field(default=None, max_length=SUMMARY_MAX)
    description: str | None = Field(default=None, max_length=5000)
    production_stage: ProductionStage = "planning"
    status: CreationStatus = "draft"
    owner_staff_id: UUID | None = None
    site_id: UUID | None = None
    duration_seconds: int | None = Field(default=None, gt=0)
    publish_at: datetime | None = None
    org_id: UUID | None = Field(
        default=None,
        description="可选；与身份 org 不一致时返回 403，防止跨租户建单",
    )

    @field_validator("title", "column")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        return _strip_required(value)


class EpisodeUpdate(ORMModel):
    """Every field is optional; `model_fields_set` tells which were sent.

    Sending an unknown field is rejected by `extra="forbid"`, which is what makes
    "已发布只允许改 summary" testable: an attempt to send `title` must fail, not be
    silently dropped.
    """

    model_config = ConfigDict(from_attributes=True, populate_by_name=True, extra="forbid")

    column: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        validation_alias=COLUMN_ALIAS,
        serialization_alias="column",
    )
    title: str | None = Field(default=None, min_length=1, max_length=TITLE_MAX)
    summary: str | None = Field(default=None, max_length=SUMMARY_MAX)
    description: str | None = Field(default=None, max_length=5000)
    production_stage: ProductionStage | None = None
    status: EpisodeStatus | None = None
    owner_staff_id: UUID | None = None
    duration_seconds: int | None = Field(default=None, gt=0)
    publish_at: datetime | None = None

    @field_validator("title", "column")
    @classmethod
    def _not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value)


class ChapterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    start_seconds: int = Field(ge=0)
    end_seconds: int = Field(gt=0)
    summary: str | None = Field(default=None, max_length=500)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str) -> str:
        return _strip_required(value)


class ChapterReplace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chapters: list[ChapterIn] = Field(default_factory=list, max_length=60)


class GuestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    title: str | None = Field(default=None, max_length=120)
    organization: str | None = Field(default=None, max_length=200)
    bio: str | None = Field(default=None, max_length=1000)
    is_primary: bool = False

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        return _strip_required(value)


class GuestReplace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    guests: list[GuestIn] = Field(default_factory=list, max_length=50)


class RelatedItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: TargetType
    target_id: UUID | None = None
    url: str | None = Field(default=None, max_length=500)
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str) -> str:
        return _strip_required(value)

    @model_validator(mode="after")
    def _target_shape(self) -> "RelatedItemIn":
        if self.target_type == "external_link":
            if not (self.url or "").strip():
                raise ValueError("external_link requires url")
        elif self.target_id is None:
            raise ValueError(self.target_type + " requires target_id")
        return self


class RelatedItemReplace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    related_items: list[RelatedItemIn] = Field(default_factory=list, max_length=30)


class ChapterRead(ORMModel):
    id: UUID
    position: int
    title: str
    start_seconds: int
    end_seconds: int
    summary: str | None = None


class GuestRead(ORMModel):
    id: UUID
    position: int
    name: str
    title: str | None = None
    organization: str | None = None
    bio: str | None = None
    is_primary: bool


class RelatedItemRead(ORMModel):
    id: UUID
    position: int
    target_type: TargetType
    target_id: UUID | None = None
    url: str | None = None
    title: str


class AuthorizationRead(ORMModel):
    scope: AuthorizationScope
    status: AuthorizationStatus
    expires_at: datetime | None = None


class AuthorizationSummary(BaseModel):
    total: int
    granted: int
    pending: int
    expired: int
    rejected: int
    overall: Literal["cleared", "incomplete", "missing"]
    items: list[AuthorizationRead]


class FlagRead(ORMModel):
    id: UUID
    code: str
    severity: FlagSeverity
    status: FlagStatus
    message: str
    created_at: datetime


class EpisodeListItem(ORMModel):
    id: UUID
    org_id: UUID
    site_id: UUID | None = None
    column: str = Field(validation_alias=COLUMN_ALIAS, serialization_alias="column")
    status: EpisodeStatus
    production_stage: ProductionStage
    title: str
    summary: str | None = None
    owner_staff_id: UUID | None = None
    publish_at: datetime | None = None
    published_at: datetime | None = None
    updated_at: datetime
    open_red_flags: int = 0


class EpisodeDetail(EpisodeListItem):
    description: str | None = None
    duration_seconds: int | None = None
    offline_at: datetime | None = None
    created_at: datetime
    created_by: UUID | None = None
    updated_by: UUID | None = None
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    deleted_at: datetime | None = None
    chapters: list[ChapterRead] = Field(default_factory=list)
    guests: list[GuestRead] = Field(default_factory=list)
    related_items: list[RelatedItemRead] = Field(default_factory=list)
    authorization: AuthorizationSummary
    flags: list[FlagRead] = Field(default_factory=list)


class EpisodeListResponse(BaseModel):
    items: list[EpisodeListItem]
    total: int
    page: int
    page_size: int
    pages: int


class AuditLogRead(ORMModel):
    id: UUID
    org_id: UUID
    episode_id: UUID
    actor_id: UUID
    action: str
    field_name: str
    old_value: str | None = None
    new_value: str | None = None
    request_id: str | None = None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    items: list[AuditLogRead]
    total: int
