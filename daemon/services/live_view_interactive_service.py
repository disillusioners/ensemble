"""``LiveViewInteractiveService`` — core (schema + domain) layer.

Owns every semantic rule of the interactive live-view feature:
view creation (recording the creator's ``agent_id`` + ``instance_id``),
ordered question definitions, per-question INCREMENTAL answer saves,
the authoritative server-side commit gate, and the per-view WRITE
TOKEN (mint / verify / rotate).

The SQL store lives here (``_Sql...`` style inline sessions); the
repository package under ``daemon/repositories/live_view_interactive/``
holds the SQLModel tables only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from sqlmodel import Session, SQLModel, delete, select

from daemon.repositories.live_view_interactive.models import (
    LiveViewInteractiveAnswer,
    LiveViewInteractiveCommit,
    LiveViewInteractiveQuestion,
    LiveViewInteractiveView,
)


VALID_ANSWER_TYPES = {"single", "multi", "text"}

logger = logging.getLogger(__name__)


class LiveViewInteractiveError(Exception):
    """Typed service error carrying a ``code`` + ``details`` (C5)."""

    def __init__(self, code: str, details: Optional[dict] = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details if details is not None else {}


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _can_commit(required_total: int, required_answered: int) -> bool:
    """The commit gate: EVERY required question carries an answer.

    Vacuously TRUE when the pack declares no required question.
    ``commit()`` refuses only on a non-empty ``missing_ids`` list, so
    an empty missing set must read as committable here too. (F11,
    iqlv-fix60: the earlier ``required_total > 0 and ...`` made a
    no-required pack permanently uncommittable through the UI while
    the service itself accepted its commit.)
    """
    return required_answered == required_total


class LiveViewInteractiveService:
    def __init__(self, engine, *, clock: Optional[Callable] = None) -> None:
        self._engine = engine
        self._clock = clock

    def _now(self) -> str:
        if self._clock is not None:
            result = self._clock()
            if isinstance(result, datetime):
                return result.isoformat()
            return str(result)
        return datetime.now(timezone.utc).isoformat()

    # ── views ──────────────────────────────────────────────────────

    def create_view(
        self,
        *,
        root_name: str,
        rel_path: str,
        title: str,
        creator_agent_id: str,
        creator_instance_id: str,
        project_id=None,
    ) -> tuple[str, str]:
        view_id = secrets.token_hex(16)
        write_token = secrets.token_urlsafe(32)
        write_token_hash = _sha256_hex(write_token)
        view = LiveViewInteractiveView(
            id=view_id,
            root_name=root_name,
            rel_path=rel_path,
            title=title,
            creator_agent_id=creator_agent_id,
            creator_instance_id=creator_instance_id,
            project_id=project_id,
            write_token_hash=write_token_hash,
            notified_at=None,
            notify_count=0,
            created_at=self._now(),
        )
        with Session(self._engine) as session:
            session.add(view)
            session.commit()
        return view_id, write_token

    def get_view(self, view_id: str) -> Optional[LiveViewInteractiveView]:
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveView).where(
                LiveViewInteractiveView.id == view_id
            )
            row = session.exec(stmt).first()
            if row is None:
                return None
            # detach by re-reading attributes into a fresh instance? Return row (session closed) - attributes loaded.
            session.expunge(row)
            return row

    def find_view_by_path(
        self, root_name: str, rel_path: str
    ) -> Optional[LiveViewInteractiveView]:
        """Find the interactive view published at ``(root_name, rel_path)``.

        READ-ONLY lookup — the serving lane asks "is THIS page an
        interactive (Q&A) view?" so the page can be served under its
        OWN per-page CSP. The interactive page must keep its normal
        origin (the root-level ``sandbox allow-scripts`` CSP makes
        the document opaque-origin, so the page's own state fetch
        turns cross-origin and dies on the CORS preflight).

        EXACT match on BOTH columns — a prefix / substring match
        would let one interactive view's CSP posture leak onto a
        sibling page. ``None`` on a miss. NEVER raises out: a
        database failure degrades to "not an interactive view", so
        the caller serves the page with the ordinary root CSP
        (fail-closed — never a 500, never a stack trace).
        """
        try:
            with Session(self._engine) as session:
                stmt = select(LiveViewInteractiveView).where(
                    LiveViewInteractiveView.root_name == root_name,
                    LiveViewInteractiveView.rel_path == rel_path,
                )
                row = session.exec(stmt).first()
                if row is None:
                    return None
                session.expunge(row)
                return row
        except Exception:  # noqa: BLE001 — a lookup failure IS a miss
            logger.warning(
                "[LiveViews] interactive view lookup failed for "
                "(%s, %s); treating the path as a non-interactive view",
                root_name,
                rel_path,
                exc_info=True,
            )
            return None

    def find_view_by_path_strict(
        self, root_name: str, rel_path: str
    ) -> Optional[LiveViewInteractiveView]:
        """STRICT twin of :meth:`find_view_by_path` — a failure PROPAGATES.

        ``find_view_by_path`` is the SERVE-path lookup: a database
        failure there degrades to "not an interactive view" so the page
        is served under the ordinary root CSP (never a 500, never a
        stack trace). That leniency is CORRECT for serving and WRONG
        for the WRITE-time fence (``daemon/tools/view_write.py``): there,
        "I could not look" must NEVER become "there is nothing there" —
        a page that could not be ruled out must not be overwritten.

        This variant performs the SAME exact-match query and RAISES on a
        database failure, so the fence can REFUSE the write instead of
        skipping itself. ``find_view_by_path`` is left byte-intact: the
        serve path depends on its miss semantics, and the two lookups
        are deliberately different contracts.

        Returns the row (detached from the session) or ``None`` on a
        clean miss. NEVER swallows an exception.
        """
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveView).where(
                LiveViewInteractiveView.root_name == root_name,
                LiveViewInteractiveView.rel_path == rel_path,
            )
            row = session.exec(stmt).first()
            if row is None:
                return None
            session.expunge(row)
            return row

    def discard_view(self, view_id: str) -> bool:
        """Delete a view AND every row hanging off it.

        The publish lane's COMPENSATION primitive (F9, iqlv-fix60):
        ``view_qa_publish`` creates the view + question rows BEFORE the
        page file is durable, so a later failure (render, size cap,
        page write, passcode mint) must take those rows back — a failed
        publish would otherwise leave a view row behind for a page that
        was never published.

        Deletes the view's answers, commits and questions, then the
        view row, in ONE transaction. Returns ``True`` iff the view
        existed; ``False`` means there was nothing to undo (unknown or
        already-discarded id) — compensation is idempotent, never an
        error.
        """
        with Session(self._engine) as session:
            row = session.exec(
                select(LiveViewInteractiveView).where(
                    LiveViewInteractiveView.id == view_id
                )
            ).first()
            if row is None:
                return False
            for model in (
                LiveViewInteractiveAnswer,
                LiveViewInteractiveCommit,
                LiveViewInteractiveQuestion,
            ):
                session.exec(delete(model).where(model.view_id == view_id))
            session.delete(row)
            session.commit()
        return True

    # ── questions ──────────────────────────────────────────────────

    def define_questions(self, view_id, questions: list[dict]) -> list[str]:
        view = self.get_view(view_id)
        if view is None:
            raise LiveViewInteractiveError("view_not_found", {})
        ids: list[str] = []
        with Session(self._engine) as session:
            # remove existing? No — append. But tests may call once. Keep append.
            for idx, q in enumerate(questions):
                qtype = q.get("type")
                if qtype not in VALID_ANSWER_TYPES:
                    raise LiveViewInteractiveError(
                        "invalid_answer", {"reason": "invalid_answer_type"}
                    )
                options = q.get("options")
                recommended = q.get("recommended")
                if recommended is not None and not (
                    isinstance(options, list) and recommended in options
                ):
                    raise LiveViewInteractiveError(
                        "invalid_answer", {"reason": "recommended_not_in_options"}
                    )
                qid = secrets.token_hex(16)
                question = LiveViewInteractiveQuestion(
                    id=qid,
                    view_id=view_id,
                    ordinal=idx + 1,
                    question_text=q.get("text", ""),
                    answer_type=qtype,
                    required=bool(q.get("required", False)),
                    recommended_option=recommended,
                    options_json=options,
                    created_at=self._now(),
                )
                session.add(question)
                ids.append(qid)
            session.commit()
        return ids

    def list_questions(self, view_id) -> list[LiveViewInteractiveQuestion]:
        with Session(self._engine) as session:
            stmt = (
                select(LiveViewInteractiveQuestion)
                .where(LiveViewInteractiveQuestion.view_id == view_id)
                .order_by(LiveViewInteractiveQuestion.ordinal)
            )
            rows = session.exec(stmt).all()
            for r in rows:
                session.expunge(r)
            return list(rows)

    # ── token ──────────────────────────────────────────────────────

    def verify_token(self, view_id, write_token) -> bool:
        view = self.get_view(view_id)
        if view is None:
            return False
        if not isinstance(write_token, str):
            return False
        expected = view.write_token_hash
        actual = _sha256_hex(write_token)
        try:
            return hmac.compare_digest(expected, actual)
        except Exception:
            return False

    def rotate_token(self, view_id) -> str:
        view = self.get_view(view_id)
        if view is None:
            raise LiveViewInteractiveError("view_not_found", {})
        new_token = secrets.token_urlsafe(32)
        new_hash = _sha256_hex(new_token)
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveView).where(
                LiveViewInteractiveView.id == view_id
            )
            row = session.exec(stmt).first()
            if row is None:
                raise LiveViewInteractiveError("view_not_found", {})
            row.write_token_hash = new_hash
            session.add(row)
            session.commit()
        return new_token

    # ── answers ────────────────────────────────────────────────────

    def _get_question(self, view_id, question_id):
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveQuestion).where(
                LiveViewInteractiveQuestion.id == question_id,
                LiveViewInteractiveQuestion.view_id == view_id,
            )
            row = session.exec(stmt).first()
            if row is None:
                return None
            session.expunge(row)
            return row

    def save_answer(self, view_id, question_id, value, *, write_token) -> dict:
        if not self.verify_token(view_id, write_token):
            # distinguish unknown view
            if self.get_view(view_id) is None:
                raise LiveViewInteractiveError("view_not_found", {})
            raise LiveViewInteractiveError("write_token_invalid", {})
        view = self.get_view(view_id)
        if view is None:
            raise LiveViewInteractiveError("view_not_found", {})
        question = self._get_question(view_id, question_id)
        if question is None:
            raise LiveViewInteractiveError("question_not_found", {})
        # validate value
        self._validate_answer(question, value)
        saved_at = self._now()
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveAnswer).where(
                LiveViewInteractiveAnswer.view_id == view_id,
                LiveViewInteractiveAnswer.question_id == question_id,
            )
            row = session.exec(stmt).first()
            if row is None:
                row = LiveViewInteractiveAnswer(
                    id=secrets.token_hex(16),
                    view_id=view_id,
                    question_id=question_id,
                    answer_json=value,
                    saved_at=saved_at,
                )
            else:
                row.answer_json = value
                row.saved_at = saved_at
            session.add(row)
            session.commit()
        # compute counters
        required_total, required_answered = self._required_counts(view_id)
        answer_count = self._answer_count(view_id)
        can_commit = _can_commit(required_total, required_answered)
        return {
            "ok": True,
            "view_id": view_id,
            "question_id": question_id,
            "saved_at": saved_at,
            "answer_count": answer_count,
            "required_total": required_total,
            "required_answered": required_answered,
            "can_commit": can_commit,
        }

    def _validate_answer(self, question, value):
        atype = question.answer_type
        options = question.options_json
        if atype == "single":
            if not isinstance(value, str):
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "expected string"}
                )
            if not (isinstance(options, list) and value in options):
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "not an option"}
                )
        elif atype == "multi":
            if not isinstance(value, list):
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "expected list"}
                )
            if len(set(value)) != len(value):
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "duplicate options"}
                )
            if len(value) == 0:
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "empty list"}
                )
            if not (isinstance(options, list) and all(v in options for v in value)):
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "not an option"}
                )
            if not all(isinstance(v, str) for v in value):
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "expected strings"}
                )
        elif atype == "text":
            if not isinstance(value, str):
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "expected string"}
                )
            if value.strip() == "":
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "empty text"}
                )
            if len(value) > 4000:
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "too long"}
                )
        else:
            raise LiveViewInteractiveError(
                "invalid_answer", {"reason": "unknown answer type"}
            )

    def _required_counts(self, view_id):
        questions = self.list_questions(view_id)
        required_total = sum(1 for q in questions if q.required)
        # count required with answer
        answered_ids = set()
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveAnswer.question_id).where(
                LiveViewInteractiveAnswer.view_id == view_id
            )
            for row in session.exec(stmt).all():
                answered_ids.add(row)
        required_answered = sum(
            1 for q in questions if q.required and q.id in answered_ids
        )
        return required_total, required_answered

    def _answer_count(self, view_id):
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveAnswer).where(
                LiveViewInteractiveAnswer.view_id == view_id
            )
            return len(session.exec(stmt).all())

    def _answers_by_ordinal(self, view_id):
        questions = self.list_questions(view_id)
        # map question_id -> question
        qmap = {q.id: q for q in questions}
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveAnswer).where(
                LiveViewInteractiveAnswer.view_id == view_id
            )
            rows = session.exec(stmt).all()
            for r in rows:
                session.expunge(r)
        # build list of (ordinal, question_id, value)
        result = []
        for r in rows:
            q = qmap.get(r.question_id)
            ordinal = q.ordinal if q is not None else 0
            result.append((ordinal, r.question_id, r.answer_json))
        result.sort(key=lambda x: x[0])
        return result, qmap

    def commit(self, view_id, *, write_token) -> dict:
        if not self.verify_token(view_id, write_token):
            if self.get_view(view_id) is None:
                raise LiveViewInteractiveError("view_not_found", {})
            raise LiveViewInteractiveError("write_token_invalid", {})
        view = self.get_view(view_id)
        if view is None:
            raise LiveViewInteractiveError("view_not_found", {})
        questions = self.list_questions(view_id)
        # missing required
        answered_ids = set()
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveAnswer.question_id).where(
                LiveViewInteractiveAnswer.view_id == view_id
            )
            for row in session.exec(stmt).all():
                answered_ids.add(row)
        missing_ids = [
            q.id for q in questions if q.required and q.id not in answered_ids
        ]
        if missing_ids:
            missing_ordinals = [
                q.ordinal for q in questions if q.id in missing_ids
            ]
            raise LiveViewInteractiveError(
                "required_unanswered",
                {
                    "missing_question_ids": missing_ids,
                    "missing_question_ordinals": missing_ordinals,
                },
            )
        # compute answer_set_hash
        pairs, qmap = self._answers_by_ordinal(view_id)
        answer_list = [{"question_id": qid, "value": val} for (_o, qid, val) in pairs]
        canonical = json.dumps(answer_list, sort_keys=True)
        answer_set_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        committed_at = self._now()
        answer_count = len(pairs)
        # build answers list for response (question dicts with answer)
        answers_for_response = []
        for q in questions:
            # find answer
            ans_val = None
            ans_saved = None
            with Session(self._engine) as session:
                stmt = select(LiveViewInteractiveAnswer).where(
                    LiveViewInteractiveAnswer.view_id == view_id,
                    LiveViewInteractiveAnswer.question_id == q.id,
                )
                row = session.exec(stmt).first()
                if row is not None:
                    ans_val = row.answer_json
                    ans_saved = row.saved_at
                    session.expunge(row)
            answers_for_response.append(
                {
                    "id": q.id,
                    "ordinal": q.ordinal,
                    "text": q.question_text,
                    "answer_type": q.answer_type,
                    "required": q.required,
                    "recommended_option": q.recommended_option,
                    "options": q.options_json,
                    "answer": ans_val,
                    "saved_at": ans_saved,
                }
            )
        # insert commit row
        commit = LiveViewInteractiveCommit(
            id=secrets.token_hex(16),
            view_id=view_id,
            committed_at=committed_at,
            answer_set_hash=answer_set_hash,
            answer_count=answer_count,
        )
        with Session(self._engine) as session:
            session.add(commit)
            session.commit()
        return {
            "ok": True,
            "view_id": view_id,
            "committed_at": committed_at,
            "answer_set_hash": answer_set_hash,
            "answers": answers_for_response,
        }

    def read_state(self, view_id) -> dict:
        view = self.get_view(view_id)
        if view is None:
            raise LiveViewInteractiveError("view_not_found", {})
        questions = self.list_questions(view_id)
        # answers map
        answers_map = {}  # question_id -> (value, saved_at)
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveAnswer).where(
                LiveViewInteractiveAnswer.view_id == view_id
            )
            for row in session.exec(stmt).all():
                answers_map[row.question_id] = (row.answer_json, row.saved_at)
                session.expunge(row)
        q_list = []
        for q in questions:
            val, saved = answers_map.get(q.id, (None, None))
            q_list.append(
                {
                    "id": q.id,
                    "ordinal": q.ordinal,
                    "text": q.question_text,
                    "answer_type": q.answer_type,
                    "required": q.required,
                    "recommended_option": q.recommended_option,
                    "options": q.options_json,
                    "answer": val,
                    "saved_at": saved,
                }
            )
        # commit state: latest commit row
        commit_state = "none"
        committed_at = None
        answer_set_hash = None
        with Session(self._engine) as session:
            stmt = (
                select(LiveViewInteractiveCommit)
                .where(LiveViewInteractiveCommit.view_id == view_id)
                .order_by(LiveViewInteractiveCommit.committed_at.desc())
            )
            row = session.exec(stmt).first()
            if row is not None:
                commit_state = "committed"
                committed_at = row.committed_at
                answer_set_hash = row.answer_set_hash
                session.expunge(row)
        required_total, required_answered = self._required_counts(view_id)
        can_commit = _can_commit(required_total, required_answered)
        return {
            "view_id": view_id,
            "title": view.title,
            "creator_agent_id": view.creator_agent_id,
            "questions": q_list,
            "commit": {
                "state": commit_state,
                "committed_at": committed_at,
                "answer_set_hash": answer_set_hash,
            },
            "required_total": required_total,
            "required_answered": required_answered,
            "can_commit": can_commit,
        }

    def mark_notified(self, view_id) -> None:
        view = self.get_view(view_id)
        if view is None:
            raise LiveViewInteractiveError("view_not_found", {})
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveView).where(
                LiveViewInteractiveView.id == view_id
            )
            row = session.exec(stmt).first()
            if row is None:
                raise LiveViewInteractiveError("view_not_found", {})
            row.notified_at = self._now()
            row.notify_count = (row.notify_count or 0) + 1
            session.add(row)
            session.commit()
