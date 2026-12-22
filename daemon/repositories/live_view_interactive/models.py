"""SQLModel tables for the interactive live-view feature (core layer).

Seven tables back the interactive live-view substrate:

* :class:`LiveViewInteractiveView` — one row per interactive view
  (records the creator's ``creator_agent_id`` + ``creator_instance_id``,
  the project scope, and the per-view WRITE TOKEN hash).
* :class:`LiveViewInteractiveQuestion` — ordered question definitions
  attached to a view.
* :class:`LiveViewInteractiveAnswer` — per-question INCREMENTAL answer
  saves (upsert on ``(view_id, question_id)``).
* :class:`LiveViewInteractiveCommit` — append-only commit log; the
  LATEST row for a view is its commit state.
* :class:`LiveViewInteractiveQuestionDetail` — the per-question DETAIL
  payload (the raw markdown + its visibility), a sidecar of the
  question row.
* :class:`LiveViewInteractiveViewNotifyState` — the per-view NOTIFY
  dedup state (the last notified hash + its timestamp), a sidecar of
  the view row.
* :class:`LiveViewInteractiveQuestionEmbed` — the MATERIALIZED embed
  bytes of a question detail (the mockup's own HTML + its digest),
  a sidecar of the question row.

House conventions (copied from
``daemon/repositories/view_passcodes/models.py``): TEXT primary keys,
``bool`` columns emitted as INTEGER 0/1 on SQLite and BOOLEAN on PG,
ISO-8601 TEXT timestamps, JSON-shaped columns via
``daemon.repositories.infra.types.JSONBType`` (JSONB on PG, JSON/TEXT
on SQLite), and a per-module :func:`_now_iso` helper. A NAMED
``UniqueConstraint`` whose name matches the migration's inline UNIQUE
is declared in ``__table_args__`` (no dual ``Field(unique=True)``
emission).
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Boolean, Column, Integer, Text, UniqueConstraint, text
from sqlmodel import Field, PrimaryKeyConstraint, SQLModel

from daemon.repositories.infra.types import JSONBType


def _new_id() -> str:
    return secrets.token_hex(16)


def _now_iso() -> str:
    """Return current UTC time as ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


# =============================================================================
# LiveViewInteractiveView
# =============================================================================


class LiveViewInteractiveView(SQLModel, table=True):
    """One interactive live-view row."""

    __tablename__ = "live_view_interactive_views"

    id: str = Field(
        default_factory=_new_id,
        sa_column=Column("id", Text, primary_key=True),
    )
    root_name: str = Field(
        sa_column=Column("root_name", Text, nullable=False),
    )
    rel_path: str = Field(
        sa_column=Column("rel_path", Text, nullable=False),
    )
    title: str = Field(
        sa_column=Column("title", Text, nullable=False),
    )
    creator_agent_id: str = Field(
        sa_column=Column("creator_agent_id", Text, nullable=False),
    )
    creator_instance_id: str = Field(
        sa_column=Column("creator_instance_id", Text, nullable=False),
    )
    project_id: Optional[str] = Field(
        default=None,
        sa_column=Column("project_id", Text, nullable=True),
    )
    write_token_hash: str = Field(
        sa_column=Column("write_token_hash", Text, nullable=False),
    )
    renderer: Optional[str] = Field(
        default=None,
        sa_column=Column("renderer", Text, nullable=True),
    )
    conversion_pending_since: Optional[str] = Field(
        default=None,
        sa_column=Column("conversion_pending_since", Text, nullable=True),
    )
    converted_at: Optional[str] = Field(
        default=None,
        sa_column=Column("converted_at", Text, nullable=True),
    )
    notified_at: Optional[str] = Field(
        default=None,
        sa_column=Column("notified_at", Text, nullable=True),
    )
    notify_count: int = Field(
        default=0,
        sa_column=Column("notify_count", Integer, nullable=False, server_default="0"),
    )
    created_at: str = Field(
        default_factory=_now_iso,
        sa_column=Column("created_at", Text, nullable=False),
    )


# =============================================================================
# LiveViewInteractiveQuestion
# =============================================================================


class LiveViewInteractiveQuestion(SQLModel, table=True):
    """One ordered question definition attached to a view."""

    __tablename__ = "live_view_interactive_questions"

    id: str = Field(
        default_factory=_new_id,
        sa_column=Column("id", Text, primary_key=True),
    )
    view_id: str = Field(
        sa_column=Column("view_id", Text, nullable=False),
    )
    ordinal: int = Field(
        sa_column=Column("ordinal", Integer, nullable=False),
    )
    question_text: str = Field(
        sa_column=Column("question_text", Text, nullable=False),
    )
    answer_type: str = Field(
        sa_column=Column("answer_type", Text, nullable=False),
    )
    required: bool = Field(
        default=False,
        sa_column=Column("required", Boolean, nullable=False, server_default="0"),
    )
    recommended_option: Optional[str] = Field(
        default=None,
        sa_column=Column("recommended_option", Text, nullable=True),
    )
    options_json: Optional[Any] = Field(
        default=None,
        sa_column=Column("options_json", JSONBType(), nullable=True),
    )
    created_at: str = Field(
        default_factory=_now_iso,
        sa_column=Column("created_at", Text, nullable=False),
    )


# =============================================================================
# LiveViewInteractiveAnswer
# =============================================================================


class LiveViewInteractiveAnswer(SQLModel, table=True):
    """Per-question incremental answer save (upsert on (view_id, question_id))."""

    __tablename__ = "live_view_interactive_answers"
    __table_args__ = (
        UniqueConstraint(
            "view_id",
            "question_id",
            name="uq_live_view_interactive_answers_view_question",
        ),
    )

    id: str = Field(
        default_factory=_new_id,
        sa_column=Column("id", Text, primary_key=True),
    )
    view_id: str = Field(
        sa_column=Column("view_id", Text, nullable=False),
    )
    question_id: str = Field(
        sa_column=Column("question_id", Text, nullable=False),
    )
    answer_json: Optional[Any] = Field(
        default=None,
        sa_column=Column("answer_json", JSONBType(), nullable=True),
    )
    saved_at: str = Field(
        default_factory=_now_iso,
        sa_column=Column("saved_at", Text, nullable=False),
    )


# =============================================================================
# LiveViewInteractiveCommit
# =============================================================================


class LiveViewInteractiveCommit(SQLModel, table=True):
    """Append-only commit log; latest row per view is its commit state."""

    __tablename__ = "live_view_interactive_commits"

    id: str = Field(
        default_factory=_new_id,
        sa_column=Column("id", Text, primary_key=True),
    )
    view_id: str = Field(
        sa_column=Column("view_id", Text, nullable=False),
    )
    committed_at: str = Field(
        default_factory=_now_iso,
        sa_column=Column("committed_at", Text, nullable=False),
    )
    answer_set_hash: str = Field(
        sa_column=Column("answer_set_hash", Text, nullable=False),
    )
    answer_count: int = Field(
        sa_column=Column("answer_count", Integer, nullable=False),
    )


# =============================================================================
# LiveViewInteractiveQuestionDetail
# =============================================================================


class LiveViewInteractiveQuestionDetail(SQLModel, table=True):
    """Per-question detail payload (sidecar of LiveViewInteractiveQuestion)."""

    __tablename__ = "live_view_interactive_question_details"
    __table_args__ = (
        PrimaryKeyConstraint("view_id", "question_id", name="pk_live_view_interactive_question_details"),
    )

    view_id: str = Field(
        sa_column=Column("view_id", Text, nullable=False),
    )
    question_id: str = Field(
        sa_column=Column("question_id", Text, nullable=False),
    )
    detail: Optional[str] = Field(
        default=None,
        sa_column=Column("detail", Text, nullable=True),
    )
    detail_visibility: str = Field(
        default="collapsed",
        sa_column=Column("detail_visibility", Text, nullable=False, server_default="collapsed"),
    )
    detail_short: Optional[str] = Field(
        default=None,
        sa_column=Column("detail_short", Text, nullable=True),
    )


# =============================================================================
# LiveViewInteractiveViewNotifyState
# =============================================================================


class LiveViewInteractiveViewNotifyState(SQLModel, table=True):
    """Per-view notify dedup state (sidecar of LiveViewInteractiveView)."""

    __tablename__ = "live_view_interactive_view_notify_state"

    view_id: str = Field(
        sa_column=Column("view_id", Text, primary_key=True),
    )
    last_notified_hash: Optional[str] = Field(
        default=None,
        sa_column=Column("last_notified_hash", Text, nullable=True),
    )
    last_notified_at: Optional[str] = Field(
        default=None,
        sa_column=Column("last_notified_at", Text, nullable=True),
    )


# =============================================================================
# LiveViewInteractiveQuestionEmbed
# =============================================================================


class LiveViewInteractiveQuestionEmbed(SQLModel, table=True):
    """Materialized embed bytes for a question detail (sidecar)."""

    __tablename__ = "live_view_interactive_question_embeds"
    __table_args__ = (
        PrimaryKeyConstraint(
            "view_id", "question_id", "embed_index",
            name="pk_live_view_interactive_question_embeds",
        ),
    )

    view_id: str = Field(
        sa_column=Column("view_id", Text, nullable=False),
    )
    question_id: str = Field(
        sa_column=Column("question_id", Text, nullable=False),
    )
    embed_index: int = Field(
        sa_column=Column("embed_index", Integer, nullable=False),
    )
    html: str = Field(
        sa_column=Column("html", Text, nullable=False),
    )
    sha256: str = Field(
        sa_column=Column("sha256", Text, nullable=False),
    )
    byte_len: int = Field(
        sa_column=Column("byte_len", Integer, nullable=False),
    )
    created_at: str = Field(
        default_factory=_now_iso,
        sa_column=Column("created_at", Text, nullable=False),
    )
