"""ORM models for the podcast back office.

Conventions shared with the rest of the platform (工作台统一约定):
  * id is a UUID primary key;
  * org_id / site_id are carried on every business table for tenant isolation;
  * created_at / created_by / updated_at / updated_by / deleted_at are present
    everywhere and deletion is soft (deleted_at is set, the row is kept);
  * money would be integer 分 - this ticket carries no money field.

Status and stage are stored as short strings guarded by CHECK constraints rather
than native PostgreSQL ENUM types: adding a value stays a normal migration instead
of an ALTER TYPE that cannot run inside a transaction on older servers.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

EPISODE_STATUS_DRAFT = "draft"
EPISODE_STATUS_STAFF_REVIEW = "staff_review"
EPISODE_STATUS_PUBLISHED = "published"
EPISODE_STATUS_OFFLINE = "offline"

EPISODE_STATUSES: tuple[str, ...] = (
    EPISODE_STATUS_DRAFT,
    EPISODE_STATUS_STAFF_REVIEW,
    EPISODE_STATUS_PUBLISHED,
    EPISODE_STATUS_OFFLINE,
)

PRODUCTION_STAGES: tuple[str, ...] = ("planning", "recording", "editing", "review", "ready")

AUDIT_ACTIONS: tuple[str, ...] = (
    "episode.create",
    "episode.update",
    "episode.status",
    "episode.delete",
    "episode.chapters.replace",
    "episode.guests.replace",
    "episode.related_items.replace",
)

FLAG_SEVERITIES: tuple[str, ...] = ("red", "amber")
FLAG_STATUSES: tuple[str, ...] = ("open", "closed")
AUTH_SCOPES: tuple[str, ...] = ("audio", "video", "text", "likeness")
AUTH_STATUSES: tuple[str, ...] = ("granted", "pending", "expired", "rejected")
TARGET_TYPES: tuple[str, ...] = ("episode", "article", "external_link")


def _check_in(column: str, values: tuple[str, ...]) -> str:
    joined = ", ".join("'" + value + "'" for value in values)
    return column + " in (" + joined + ")"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
        nullable=False,
    )


class Episode(TimestampMixin, Base):
    __tablename__ = "podcast_episodes"
    __table_args__ = (
        sa.CheckConstraint(_check_in("status", EPISODE_STATUSES), name="ck_podcast_episodes_status"),
        sa.CheckConstraint(
            _check_in("production_stage", PRODUCTION_STAGES),
            name="ck_podcast_episodes_production_stage",
        ),
        sa.CheckConstraint("char_length(title) between 1 and 200", name="ck_podcast_episodes_title"),
        sa.CheckConstraint(
            "summary is null or char_length(summary) <= 600",
            name="ck_podcast_episodes_summary",
        ),
        sa.CheckConstraint(
            "duration_seconds is null or duration_seconds > 0",
            name="ck_podcast_episodes_duration",
        ),
        sa.Index("ix_podcast_episodes_org_status", "org_id", "status"),
        sa.Index("ix_podcast_episodes_org_column", "org_id", "column_key"),
        sa.Index("ix_podcast_episodes_org_owner", "org_id", "owner_staff_id"),
        sa.Index("ix_podcast_episodes_org_publish_at", "org_id", "publish_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid(as_uuid=True), nullable=True)
    column_key: Mapped[str] = mapped_column("column_key", sa.String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=EPISODE_STATUS_DRAFT, server_default=EPISODE_STATUS_DRAFT
    )
    production_stage: Mapped[str] = mapped_column(
        sa.String(24), nullable=False, default="planning", server_default="planning"
    )
    title: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    summary: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    description: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    owner_staff_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid(as_uuid=True), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    publish_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    offline_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid(as_uuid=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid(as_uuid=True), nullable=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid(as_uuid=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)

    chapters: Mapped[list["EpisodeChapter"]] = relationship(
        back_populates="episode",
        cascade="all, delete-orphan",
        order_by="EpisodeChapter.position",
        lazy="selectin",
    )
    guests: Mapped[list["EpisodeGuest"]] = relationship(
        back_populates="episode",
        cascade="all, delete-orphan",
        order_by="EpisodeGuest.position",
        lazy="selectin",
    )
    related_items: Mapped[list["EpisodeRelatedItem"]] = relationship(
        back_populates="episode",
        cascade="all, delete-orphan",
        order_by="EpisodeRelatedItem.position",
        lazy="selectin",
    )
    authorizations: Mapped[list["EpisodeAuthorization"]] = relationship(
        back_populates="episode",
        cascade="all, delete-orphan",
        order_by="EpisodeAuthorization.scope",
        lazy="selectin",
    )
    flags: Mapped[list["EpisodeFlag"]] = relationship(
        back_populates="episode",
        cascade="all, delete-orphan",
        order_by="EpisodeFlag.created_at",
        lazy="selectin",
    )


class EpisodeChapter(TimestampMixin, Base):
    __tablename__ = "podcast_episode_chapters"
    __table_args__ = (
        sa.CheckConstraint("position >= 1", name="ck_podcast_chapters_position"),
        sa.CheckConstraint("start_seconds >= 0", name="ck_podcast_chapters_start"),
        sa.CheckConstraint("end_seconds > start_seconds", name="ck_podcast_chapters_range"),
        sa.UniqueConstraint("episode_id", "position", name="uq_podcast_chapters_episode_position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), nullable=False, index=True)
    episode_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("podcast_episodes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    title: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    start_seconds: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    end_seconds: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    summary: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    episode: Mapped["Episode"] = relationship(back_populates="chapters")


class EpisodeGuest(TimestampMixin, Base):
    __tablename__ = "podcast_episode_guests"
    __table_args__ = (
        sa.CheckConstraint("position >= 1", name="ck_podcast_guests_position"),
        sa.UniqueConstraint("episode_id", "position", name="uq_podcast_guests_episode_position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), nullable=False, index=True)
    episode_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("podcast_episodes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    name: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    title: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    organization: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    bio: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    is_primary: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False, server_default=sa.false())

    episode: Mapped["Episode"] = relationship(back_populates="guests")


class EpisodeRelatedItem(TimestampMixin, Base):
    __tablename__ = "podcast_episode_related_items"
    __table_args__ = (
        sa.CheckConstraint("position >= 1", name="ck_podcast_related_position"),
        sa.CheckConstraint(_check_in("target_type", TARGET_TYPES), name="ck_podcast_related_target_type"),
        sa.UniqueConstraint("episode_id", "position", name="uq_podcast_related_episode_position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), nullable=False, index=True)
    episode_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("podcast_episodes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    target_type: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    target_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid(as_uuid=True), nullable=True)
    url: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    title: Mapped[str] = mapped_column(sa.String(200), nullable=False)

    episode: Mapped["Episode"] = relationship(back_populates="related_items")


class EpisodeAuthorization(TimestampMixin, Base):
    """Authorization status per usage scope, written by the authorization module.

    This ticket does not implement that module; the detail endpoint only aggregates
    the rows it leaves behind (see docs/README integration notes).
    """

    __tablename__ = "podcast_episode_authorizations"
    __table_args__ = (
        sa.CheckConstraint(_check_in("scope", AUTH_SCOPES), name="ck_podcast_auth_scope"),
        sa.CheckConstraint(_check_in("status", AUTH_STATUSES), name="ck_podcast_auth_status"),
        sa.UniqueConstraint("episode_id", "scope", name="uq_podcast_auth_episode_scope"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), nullable=False, index=True)
    episode_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("podcast_episodes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scope: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)

    episode: Mapped["Episode"] = relationship(back_populates="authorizations")


class EpisodeFlag(TimestampMixin, Base):
    """Red / amber production flag, written by the QA module.

    "open 标红数" on the detail endpoint is the count of rows with
    severity = red and status = open.
    """

    __tablename__ = "podcast_episode_flags"
    __table_args__ = (
        sa.CheckConstraint(_check_in("severity", FLAG_SEVERITIES), name="ck_podcast_flags_severity"),
        sa.CheckConstraint(_check_in("status", FLAG_STATUSES), name="ck_podcast_flags_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), nullable=False, index=True)
    episode_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("podcast_episodes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    severity: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(8), nullable=False, server_default="open")
    message: Mapped[str] = mapped_column(sa.String(300), nullable=False)

    episode: Mapped["Episode"] = relationship(back_populates="flags")


class AuditLog(Base):
    """Append-only audit trail.

    One row per changed field, so "字段 / 旧值 / 新值 / 操作人" is directly readable
    and a diff of a multi-field edit needs no JSON parsing.
    """

    __tablename__ = "podcast_audit_logs"
    __table_args__ = (
        sa.CheckConstraint(_check_in("action", AUDIT_ACTIONS), name="ck_podcast_audit_action"),
        sa.Index("ix_podcast_audit_logs_episode", "org_id", "episode_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), nullable=False)
    episode_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(sa.String(40), nullable=False)
    field_name: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    old_value: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    request_id: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )
