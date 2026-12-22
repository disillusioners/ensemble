"""``LiveViewInteractiveService`` — core (schema + domain) layer.

Owns every semantic rule of the interactive live-view feature:
view creation (recording the creator's ``agent_id`` + ``instance_id``),
ordered question definitions, per-question INCREMENTAL answer saves,
the authoritative server-side commit gate, and the per-view WRITE
TOKEN (mint / verify / rotate).

The SQL store lives here (``_Sql...`` style inline sessions); the
repository package under ``daemon/repositories/live_view_interactive/``
holds the SQLModel tables only.

SIZE RATIONALE
--------------
This module is large because it owns the lane's WHOLE domain layer —
views, questions, answers, commits, the notify sidecar, the embed
materialization rule and the write token. The embed helpers are
DELIBERATELY not extracted (the materialize-or-link rule is ONE
decision that must stay readable in one file), and the shared
answer-map / missing-id helpers are recorded follow-up debt, not part
of a behaviour-preserving pass.
"""

from __future__ import annotations

import hashlib
import hmac
import html as _html
import json
import logging
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, Sequence
from urllib.parse import urljoin, urlsplit

from sqlmodel import Session, SQLModel, delete, select

from daemon.config import LiveViewNotifyCapConfig
from daemon.repositories.live_view_interactive.models import (
    LiveViewInteractiveAnswer,
    LiveViewInteractiveCommit,
    LiveViewInteractiveQuestion,
    LiveViewInteractiveQuestionDetail,
    LiveViewInteractiveQuestionEmbed,
    LiveViewInteractiveView,
    LiveViewInteractiveViewNotifyState,
)


VALID_ANSWER_TYPES = {"single", "multi", "text"}

#: The per-question DETAIL cap (chars). ONE constant for the rule: the
#: service gate below and the tool-lane validator
#: (``daemon/tools/live_view_qa.py``) import THIS one, so the two gates
#: cannot drift apart.
QA_DETAIL_MAX_CHARS = 20_000

#: The per-question SHORT detail cap (chars) — the publisher-supplied
#: plain-text collapsed summary. Single-sourced here; the tool lane
#: imports it lazily (mirror of QA_DETAIL_MAX_CHARS).
QA_DETAIL_SHORT_MAX_CHARS = 280

#: The per-answer TEXT cap (chars) — the bound for a free-form custom
#: answer text and for a plain ``text`` answer alike.
QA_MAX_ANSWER_TEXT_CHARS = 4_000

#: The refusal text for a bad ``detail_visibility`` — ONE string for
#: the service gate and the tool gate (the tool prefixes it with the
#: question index; the suffix itself is identical).
QA_DETAIL_VISIBILITY_REFUSAL = (
    "detail_visibility must be 'collapsed' or 'expanded'"
)


def _view_log_prefix(view_id: str) -> str:
    """The log-safe view-id prefix (Q1.3).

    The FULL view id never appears in a diagnostic line: at most the
    first 8 hex characters — enough to correlate a log trail, not
    enough to reconstruct the 128-bit address. The same rule (and the
    same helper shape) lives in the router and the tool lane; it is
    copied, not imported, because this module must not depend on
    either of them.
    """
    return (view_id or "")[:8]

logger = logging.getLogger(__name__)


class LiveViewInteractiveError(Exception):
    """Typed service error carrying a ``code`` + ``details`` (C5)."""

    def __init__(self, code: str, details: Optional[dict] = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details if details is not None else {}


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _parse_timestamp(value: object) -> datetime:
    """Parse an ISO-8601 stamp into an AWARE UTC datetime (D5).

    A naive stamp is ASSUMED UTC (never local time) — the daemon's
    stamps are UTC by contract, and an injected clock may hand back a
    naive datetime. The comparison then happens in aware UTC.
    """
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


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


# ─────────────────────────────────────────────────────────────────
# Embed materialization (P5)
#
# architecture-recommendation.md §A1.2 (the v2 ordered rule) and
# §A1.3 (the exact markup); security-design.md §4.1 (materialize-or-
# link), §4.2 (markup) and §4.8 (the allow-list).
#
# The rule is MATERIALIZE-OR-LINK, decided ONCE at publish time:
#
#   * MATERIALIZE only when EVERY gate passes — same origin, the
#     named root, the SAME project, not passcode-gated, resolvable
#     ``text/html``, within the byte + count caps, and structurally
#     self-contained;
#   * otherwise a LINK CARD (the reader opens it in a new tab);
#   * a dangerous scheme in the source URL yields NO ELEMENT at all.
#
# Every gate fails CLOSED: an unresolvable project, an unreadable
# file, a service that raises — all of them produce a link card, never
# a materialized frame.
# ─────────────────────────────────────────────────────────────────


#: The ONLY root an embed may be materialized FROM (v2 named set).
QA_EMBED_ROOT = "designer-artifact"

#: The source-locator path shape: ``/views/(public/)?designer-artifact/<rel>``.
#: Both the public and the direct form are accepted as SOURCE
#: LOCATORS; the rendered frame never points at either (it points at
#: the owned embed route).
_QA_EMBED_SRC_PATH_RE = re.compile(r"^/views/(?:public/)?designer-artifact/(.+)$")

#: Per-embed cap: 256 KiB of UTF-8 HTML (§4.1 rule 5).
QA_EMBED_MAX_BYTES = 262_144

#: Per-detail cap: 8 materialized embeds (§4.1 rule 5).
QA_EMBED_MAX_PER_DETAIL = 8

#: The iframe shapes in a detail — the PAIRED form first, then the
#: lone open tag (the same two shapes the excerpt flattener knows).
#: ONE alternation so a replacement is never re-scanned.
_QA_IFRAME_RE = re.compile(
    r"<iframe\b[^>]*>.*?</iframe\s*>|<iframe\b[^>]*>", re.S | re.I
)

#: An attribute (``name="value"`` / ``name='value'`` / ``name=value``).
_QA_ATTR_RE = re.compile(
    r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>`]+))"""
)

#: A ``src``/``srcset``/``href`` attribute occurrence in the document
#: text. The leading look-behind excludes ``data-src`` / ``xlink:href``
#: (a hyphen or a colon before the name ⇒ not one of ours).
_QA_SRC_RE = re.compile(
    r"""(?<![-:\w])src\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>`]+))""", re.I
)
_QA_SRCSET_RE = re.compile(
    r"""(?<![-:\w])srcset\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>`]+))""", re.I
)
_QA_URL_FN_RE = re.compile(
    r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^\s)]*))\s*\)""", re.I
)
_QA_HREF_RE = re.compile(
    r"""(?P<head>(?<![-:\w])href\s*=\s*)"""
    r"""(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<uq>[^\s"'>`]+))""",
    re.I,
)

#: A ``<script …>`` open tag (the O9 backstop: a ``data:`` script src
#: is a link-card violation even though the CSP would block it).
_QA_SCRIPT_TAG_RE = re.compile(r"<script\b[^>]*>", re.I)

#: A ``<base …>`` tag (a structural violation — §4.1 rule 6).
_QA_BASE_RE = re.compile(r"<base(?=[\s/>])", re.I)

#: A ``<meta http-equiv="refresh" …>`` tag (a structural violation).
_QA_META_REFRESH_RE = re.compile(
    r"""<meta[^>]*http-equiv\s*=\s*["']?refresh""", re.I
)

#: Schemes that yield NO ELEMENT AT ALL (§4.2 / A1.3).
_QA_DANGEROUS_SCHEMES = ("javascript:", "vbscript:", "data:")

#: The embeddable markup — the ONLY form an iframe may take (§4.2).
QA_EMBED_IFRAME_HTML = (
    '<iframe class="qa-embed" '
    'src="/views/public/interactive/{view_id}/embed/{ordinal}/{embed_index}" '
    'sandbox="allow-scripts" referrerpolicy="no-referrer" '
    'loading="lazy" title="Embedded content"></iframe>'
)

#: The link card — every refused source (§4.2). ``rel`` is mandatory
#: (Q1.1): ``noopener noreferrer nofollow``.
QA_EMBED_LINK_HTML = (
    '<a class="qa-embed-link" href="{href}" target="_blank" '
    'rel="noopener noreferrer nofollow">'
    "Embedded content — open in a new tab</a>"
)


def _qa_attr_value(tag: str, name: str) -> Optional[str]:
    """Return the value of ``name`` inside a tag's attribute list.

    ``None`` when the attribute is absent; ``""`` when it is present
    but empty. The attribute name is matched case-insensitively.
    """
    wanted = name.lower()
    for match in _QA_ATTR_RE.finditer(tag or ""):
        if (match.group(1) or "").lower() == wanted:
            if match.group(2) is not None:
                return match.group(2)
            if match.group(3) is not None:
                return match.group(3)
            return match.group(4) or ""
    return None


def _qa_attr_values(text: str, pattern: re.Pattern[str]) -> list[str]:
    """Every value captured by a document-wide attribute pattern."""
    out: list[str] = []
    for match in pattern.finditer(text or ""):
        value = match.group(1)
        if value is None:
            value = match.group(2)
        if value is None:
            value = match.group(3)
        out.append(value or "")
    return out


def _qa_is_fragment_or_data(value: str) -> bool:
    """Is this subresource URL self-contained (``data:`` or fragment)?

    An EMPTY value loads nothing and is allowed; a fragment-only URL
    (``#id``) resolves inside the document; a ``data:`` URL carries its
    own bytes. Everything else (a relative path, an absolute URL) is
    NOT self-contained — the mockup would fetch it from somewhere else
    and the embed would not be reproducible, so the whole embed is
    refused (§4.1 rule 6).
    """
    candidate = (value or "").strip()
    if not candidate:
        return True
    if candidate.startswith("#"):
        return True
    return candidate.lower().startswith("data:")


def _qa_srcset_is_self_contained(value: str) -> bool:
    """Every candidate of a ``srcset`` must be ``data:``/fragment-only."""
    for candidate in (value or "").split(","):
        url = candidate.strip().split(" ")[0].strip() if candidate.strip() else ""
        if not url:
            continue
        if not _qa_is_fragment_or_data(url):
            return False
    return True


def _qa_structural_violation(html_text: str) -> Optional[str]:
    """Return the reason the embed is NOT structurally self-contained.

    This is a TRANSFORM gate, not a content sanitizer (§4.1 rule 6):
    the embed bytes are served verbatim, so the document must be
    reproducible from its own bytes.

    Violations, in order:

    * a ``<base>`` tag (it would re-root every relative URL);
    * a ``<meta http-equiv="refresh">`` (it would navigate away);
    * a ``javascript:`` / ``vbscript:`` URL ANYWHERE in the document;
    * a subresource URL (``src`` / ``srcset`` / CSS ``url()``) that is
      not ``data:``/fragment-only;
    * a ``data:`` script ``src`` (the O9 backstop — the embed CSP
      blocks it anyway, so it is a link-card violation).
    """
    text = html_text or ""
    if _QA_BASE_RE.search(text):
        return "base_tag"
    if _QA_META_REFRESH_RE.search(text):
        return "meta_refresh"
    lowered = text.lower()
    if "javascript:" in lowered or "vbscript:" in lowered:
        return "dangerous_scheme"
    for value in _qa_attr_values(text, _QA_SRC_RE):
        if not _qa_is_fragment_or_data(value):
            return "external_subresource"
    for value in _qa_attr_values(text, _QA_SRCSET_RE):
        if not _qa_srcset_is_self_contained(value):
            return "external_subresource"
    for value in _qa_attr_values(text, _QA_URL_FN_RE):
        if not _qa_is_fragment_or_data(value):
            return "external_subresource"
    for match in _QA_SCRIPT_TAG_RE.finditer(text):
        src = _qa_attr_value(match.group(0), "src")
        if src is not None and (src or "").strip().lower().startswith("data:"):
            return "data_script_src"
    return None


def _qa_absolute_href(value: str, base_url: str, *, view_id: str) -> str:
    """Rewrite a relative ``href`` to an absolute one.

    A relative hyperlink in the mockup resolves against the MOCKUP's
    own URL — which the embed does not have (it is served from the
    owned embed route). Rewriting it against
    ``build_public_url(root, rel)`` keeps the link meaningful (it may
    gate on click — a link, never a frame).

    ``view_id`` is carried ONLY for the diagnostic line (the PREFIX +
    exception TYPE — never the full id, never the exception text): a
    malformed URL must not fail SILENTLY.
    """
    candidate = (value or "").strip()
    if not candidate:
        return value
    if candidate.startswith("#"):
        return value
    parts = urlsplit(candidate)
    if parts.scheme or parts.netloc:
        return value
    try:
        return urljoin(base_url, candidate)
    except Exception as exc:  # noqa: BLE001 — a malformed URL keeps its source
        logger.warning(
            "[LiveViews] interactive embed href rewrite failed for view "
            "%s: %s",
            _view_log_prefix(view_id),
            type(exc).__name__,
        )
        return value


def _qa_rewrite_hrefs(html_text: str, base_url: str, *, view_id: str) -> str:
    """Rewrite every relative ``href`` in the document (see above)."""

    def _sub(match: re.Match) -> str:
        if match.group("dq") is not None:
            value = match.group("dq")
            quote = '"'
        elif match.group("sq") is not None:
            value = match.group("sq")
            quote = "'"
        else:
            value = match.group("uq") or ""
            quote = ""
        new_value = _qa_absolute_href(value, base_url, view_id=view_id)
        if new_value == value:
            return match.group(0)
        head = match.group("head")
        if quote:
            return f"{head}{quote}{new_value}{quote}"
        return f"{head}{new_value}"

    return _QA_HREF_RE.sub(_sub, html_text or "")


def _qa_same_origin(src: str, public_base: str) -> bool:
    """Is ``src`` on the daemon's own origin?

    A RELATIVE source is same-origin by construction. An absolute
    (or protocol-relative) source is same-origin only when its
    scheme+authority equal the daemon's resolved public base; when no
    trustworthy base is known the answer is NO (fail closed).
    """
    parts = urlsplit(src)
    if not parts.scheme and not parts.netloc:
        return True
    base = urlsplit(public_base or "")
    if not base.scheme or not base.netloc:
        return False
    return (
        parts.scheme.lower() == base.scheme.lower()
        and parts.netloc.lower() == base.netloc.lower()
    )


def _materialize_embeds_in_detail(
    detail: str,
    *,
    view_id: str,
    ordinal: int,
    project_shortnames: Optional[Sequence[str]],
    passcode_gated: Callable[[str, str], bool],
    resolve_html: Callable[[str, str], Optional[tuple[str, bytes]]],
    public_url_for: Callable[[str, str], Optional[str]],
    public_base: str = "",
) -> tuple[str, list[dict], dict]:
    """Apply the materialize-or-link rule to ONE question's detail.

    Args:
        detail: the stored detail (raw markdown).
        view_id: the owning view (the embed route carries it).
        ordinal: the question's 1-based ordinal (the embed route
            carries it).
        project_shortnames: the publisher's project shortnames — the
            source path's project segment MUST be one of them (the
            Emperor's Q3 condition). ``None``/empty ⇒ NOTHING is
            materialized (fail closed).
        passcode_gated: ``(root, rel) -> bool`` — is the target
            passcode-gated (⇒ link card)?
        resolve_html: ``(root, rel) -> (content_type, payload) | None``
            — the resolved HTML (⇒ link card on a miss).
        public_url_for: ``(root, rel) -> str | None`` — the public URL
            of the target (``None`` ⇒ link card).
        public_base: the daemon's resolved public base (the
            same-origin authority).

    Returns:
        ``(rewritten_detail, embed_rows, counts)`` — the detail with
        every iframe replaced by its embeddable markup / link card /
        nothing, the embed rows to persist (``embed_index`` /
        ``html`` / ``sha256`` / ``byte_len``), and the counters.
    """
    counts = {"materialized": 0, "link_cards": 0, "dropped": 0}
    embeds: list[dict] = []
    if not detail or "<iframe" not in detail.lower():
        return detail, embeds, counts

    def _link_card(src: str) -> str:
        counts["link_cards"] += 1
        return QA_EMBED_LINK_HTML.format(href=_html.escape(src, quote=True))

    def _decide(src: str) -> tuple[str, Optional[bytes]]:
        """``("embed", payload)`` / ``("link", None)`` / ``("drop", None)``."""
        candidate = (src or "").strip()
        if not candidate:
            # No source at all: nothing to frame and nothing to link.
            return ("drop", None)
        if candidate.lower().startswith(_QA_DANGEROUS_SCHEMES):
            # A dangerous scheme yields NO ELEMENT AT ALL.
            return ("drop", None)
        if not _qa_same_origin(candidate, public_base):
            return ("link", None)
        parts = urlsplit(candidate)
        match = _QA_EMBED_SRC_PATH_RE.match(parts.path or "")
        if match is None:
            return ("link", None)
        rel = match.group(1)
        if not rel or ".." in rel.split("/"):
            return ("link", None)
        # PROJECT SCOPING (Emperor Q3): the source path's project
        # segment MUST be the publisher's project.
        project_segment = rel.split("/", 1)[0]
        if not project_shortnames or project_segment not in project_shortnames:
            return ("link", None)
        # Not passcode-gated.
        try:
            gated = passcode_gated(QA_EMBED_ROOT, rel)
        except Exception as exc:  # noqa: BLE001 — fail closed
            logger.warning(
                "[LiveViews] interactive embed passcode lookup failed for "
                "view %s: %s",
                _view_log_prefix(view_id),
                type(exc).__name__,
            )
            return ("link", None)
        if gated:
            return ("link", None)
        # Resolvable ``text/html`` within the byte cap.
        try:
            resolved = resolve_html(QA_EMBED_ROOT, rel)
        except Exception as exc:  # noqa: BLE001 — fail closed
            logger.warning(
                "[LiveViews] interactive embed resolve failed for view %s: %s",
                _view_log_prefix(view_id),
                type(exc).__name__,
            )
            return ("link", None)
        if not resolved:
            return ("link", None)
        content_type, payload = resolved
        if not isinstance(payload, (bytes, bytearray)):
            return ("link", None)
        payload = bytes(payload)
        if len(payload) > QA_EMBED_MAX_BYTES:
            return ("link", None)
        if not str(content_type or "").split(";")[0].strip().lower() == "text/html":
            return ("link", None)
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            return ("link", None)
        # Structurally self-contained?
        if _qa_structural_violation(text) is not None:
            return ("link", None)
        # The public URL of the target — the relative hrefs are
        # rewritten against it (``None`` ⇒ link card).
        try:
            public_url = public_url_for(QA_EMBED_ROOT, rel)
        except Exception as exc:  # noqa: BLE001 — fail closed
            logger.warning(
                "[LiveViews] interactive embed public-url lookup failed for "
                "view %s: %s",
                _view_log_prefix(view_id),
                type(exc).__name__,
            )
            return ("link", None)
        if not public_url:
            return ("link", None)
        return (
            "embed",
            _qa_rewrite_hrefs(text, public_url, view_id=view_id).encode(
                "utf-8"
            ),
        )

    def _replace(match: re.Match) -> str:
        tag = match.group(0)
        src = _qa_attr_value(tag, "src")
        kind, payload = _decide(src if src is not None else "")
        if kind == "drop":
            counts["dropped"] += 1
            return ""
        if kind == "link":
            return _link_card(src if src is not None else "")
        # materialize
        if counts["materialized"] >= QA_EMBED_MAX_PER_DETAIL:
            # Over the per-detail cap ⇒ link card (never a 9th frame).
            return _link_card(src if src is not None else "")
        index = counts["materialized"]
        counts["materialized"] += 1
        assert payload is not None
        embeds.append(
            {
                "embed_index": index,
                "html": payload.decode("utf-8"),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "byte_len": len(payload),
            }
        )
        return QA_EMBED_IFRAME_HTML.format(
            view_id=view_id, ordinal=ordinal, embed_index=index
        )

    rewritten = _QA_IFRAME_RE.sub(_replace, detail)
    return rewritten, embeds, counts



class LiveViewInteractiveService:
    def __init__(
        self,
        engine,
        *,
        clock: Optional[Callable] = None,
        notify_cap: "LiveViewNotifyCapConfig | None" = None,
    ) -> None:
        self._engine = engine
        self._clock = clock
        # The per-view notify cap's knob section (the config object). The
        # DEFAULT is the house default (enabled, 5 per rolling hour) —
        # a caller that passes None gets exactly the shipped posture.
        self._notify_cap = (
            notify_cap
            if notify_cap is not None
            else LiveViewNotifyCapConfig()
        )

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
        renderer: str = "shell",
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
            renderer=renderer,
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

    def mark_lazy_converted(self, view_id: str) -> bool:
        """Single-row, WHERE-guarded UPDATE: renderer='shell' (D4.3).

        Idempotent: a second call matches 0 rows and returns False.
        The UPDATE is keyed on ``id ==`` — exactly ONE row.
        """
        from sqlalchemy import update as sa_update

        now = self._now()
        with Session(self._engine) as session:
            stmt = (
                sa_update(LiveViewInteractiveView)
                .where(
                    LiveViewInteractiveView.id == view_id,
                    (
                        (LiveViewInteractiveView.renderer.is_(None))
                        | (LiveViewInteractiveView.renderer == "template-converting")
                    ),
                )
                .values(renderer="shell", converted_at=now)
            )
            result = session.execute(stmt)
            rowcount = result.rowcount
            session.commit()
            return (rowcount or 0) == 1

    def mark_lazy_pending(self, view_id: str) -> bool:
        """Single-row, WHERE-guarded UPDATE: renderer='template-converting'."""
        from sqlalchemy import update as sa_update

        now = self._now()
        with Session(self._engine) as session:
            stmt = (
                sa_update(LiveViewInteractiveView)
                .where(
                    LiveViewInteractiveView.id == view_id,
                    LiveViewInteractiveView.renderer.is_(None),
                )
                .values(renderer="template-converting", conversion_pending_since=now)
            )
            result = session.execute(stmt)
            rowcount = result.rowcount
            session.commit()
            return (rowcount or 0) == 1

    def is_view_idle(self, view, *, clock=None) -> bool:
        import logging
        _log = logging.getLogger("live_view_interactive_service")
        try:
            if clock is not None:
                now_raw = clock()
            elif self._clock is not None:
                now_raw = self._clock()
            else:
                now_raw = None
            if now_raw is None:
                now_raw = datetime.now(timezone.utc)
            now_dt = _parse_timestamp(now_raw)
            candidates = [view.created_at]
            with Session(self._engine) as session:
                from sqlmodel import select as _sel
                ans_stmt = _sel(LiveViewInteractiveAnswer.saved_at).where(
                    LiveViewInteractiveAnswer.view_id == view.id
                )
                for r in session.exec(ans_stmt).all():
                    if r is not None:
                        candidates.append(r if isinstance(r, str) else str(r))
                com_stmt = _sel(LiveViewInteractiveCommit.committed_at).where(
                    LiveViewInteractiveCommit.view_id == view.id
                )
                for r in session.exec(com_stmt).all():
                    if r is not None:
                        candidates.append(r if isinstance(r, str) else str(r))
            if getattr(view, "notified_at", None):
                candidates.append(view.notified_at)
            with Session(self._engine) as session:
                from sqlmodel import select as _sel
                ns_stmt = _sel(LiveViewInteractiveViewNotifyState).where(
                    LiveViewInteractiveViewNotifyState.view_id == view.id
                )
                ns = session.exec(ns_stmt).first()
                if ns is not None and getattr(ns, "last_notified_at", None):
                    candidates.append(ns.last_notified_at)
            parsed = []
            for c in candidates:
                if c is None:
                    continue
                parsed.append(_parse_timestamp(c))
            if not parsed:
                return False
            latest = max(parsed)
            delta = now_dt - latest
            return delta.total_seconds() >= 24 * 3600
        except Exception as exc:  # noqa: BLE001
            _log.warning(
                "idle predicate failed view=%s exc=%s",
                (getattr(view, "id", "") or "")[:8],
                type(exc).__name__,
            )
            return False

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
        except Exception as exc:  # noqa: BLE001 — a lookup failure IS a miss
            logger.warning(
                "[LiveViews] interactive view lookup failed for "
                "(%s, %s): %s; treating the path as a non-interactive view",
                root_name,
                rel_path,
                type(exc).__name__,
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
                LiveViewInteractiveQuestionDetail,
                LiveViewInteractiveViewNotifyState,
                LiveViewInteractiveQuestionEmbed,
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
                # detail handling
                detail = q.get("detail", None)
                has_detail_key = "detail" in q
                if has_detail_key and detail is not None:
                    if not isinstance(detail, str):
                        raise LiveViewInteractiveError(
                            "invalid_question",
                            {"reason": "detail must be str"},
                        )
                    if len(detail) > QA_DETAIL_MAX_CHARS:
                        raise LiveViewInteractiveError(
                            "invalid_question",
                            {
                                "reason": (
                                    f"detail too long (max {QA_DETAIL_MAX_CHARS})"
                                )
                            },
                        )
                # detail_short handling (optional plain-text summary, <=280)
                detail_short = q.get("detail_short", None)
                has_detail_short_key = "detail_short" in q
                if has_detail_short_key and detail_short is not None:
                    if not isinstance(detail_short, str):
                        raise LiveViewInteractiveError(
                            "invalid_question",
                            {"reason": "detail_short must be str"},
                        )
                    if len(detail_short) > QA_DETAIL_SHORT_MAX_CHARS:
                        raise LiveViewInteractiveError(
                            "invalid_question",
                            {
                                "reason": (
                                    f"detail_short too long "
                                    f"(max {QA_DETAIL_SHORT_MAX_CHARS})"
                                )
                            },
                        )
                    # detail_short is inert without a non-blank detail
                    if not (isinstance(detail, str) and detail.strip() != ""):
                        raise LiveViewInteractiveError(
                            "invalid_question",
                            {
                                "reason": (
                                    "detail_short requires a non-blank detail"
                                )
                            },
                        )
                # visibility
                if "detail_visibility" in q:
                    detail_visibility = q.get("detail_visibility")
                else:
                    detail_visibility = "collapsed"
                if detail_visibility is None:
                    detail_visibility = "collapsed"
                if detail_visibility not in ("collapsed", "expanded"):
                    raise LiveViewInteractiveError(
                        "invalid_question",
                        {"reason": QA_DETAIL_VISIBILITY_REFUSAL},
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
                # persist detail into sidecar only if detail present (non-None)
                if has_detail_key and detail is not None and isinstance(detail, str):
                    sd = LiveViewInteractiveQuestionDetail(
                        view_id=view_id,
                        question_id=qid,
                        detail=detail,
                        detail_short=(
                            detail_short
                            if (has_detail_short_key and isinstance(detail_short, str))
                            else None
                        ),
                        detail_visibility=detail_visibility,
                    )
                    session.add(sd)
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

    def get_question_detail(
        self, view_id: str, ordinal: int | str
    ) -> Optional[LiveViewInteractiveQuestionDetail]:
        """Return the DETAIL sidecar row for ``(view_id, ordinal)``.

        P4 read helper for the detail-document route (Variant T).
        READ-ONLY by contract: no write path here — the sidecar is
        written only by ``define_questions``. Resolution order:
        the question must exist at that ordinal on that view, and the
        detail sidecar row must exist for it. Any miss (unknown view,
        unknown/out-of-bounds ordinal, question without a detail)
        returns ``None`` — the caller maps every miss to the uniform
        404 so the route never discloses which part missed.
        """
        try:
            ordinal_int = int(ordinal)
        except (TypeError, ValueError):
            return None
        if ordinal_int < 1:
            return None
        with Session(self._engine) as session:
            question = session.exec(
                select(LiveViewInteractiveQuestion).where(
                    LiveViewInteractiveQuestion.view_id == view_id,
                    LiveViewInteractiveQuestion.ordinal == ordinal_int,
                )
            ).first()
            if question is None:
                return None
            row = session.exec(
                select(LiveViewInteractiveQuestionDetail).where(
                    LiveViewInteractiveQuestionDetail.view_id == view_id,
                    LiveViewInteractiveQuestionDetail.question_id == question.id,
                )
            ).first()
            if row is None:
                return None
            session.expunge(row)
            return row

    # ── embeds (P5) ────────────────────────────────────────────────

    def materialize_question_embeds(
        self,
        view_id: str,
        *,
        live_views_service: Any,
        passcode_service: Any,
        project_shortnames: Optional[Sequence[str]] = None,
    ) -> dict:
        """Apply the materialize-or-link rule to EVERY detail of a view.

        The publish-time transform (§4.1 / A1.2): every ``<iframe
        src=…>`` in a question's detail becomes EITHER the owned
        embeddable markup (pointing at this daemon's embed route) OR
        a link card OR nothing at all (a dangerous scheme). The
        decision is deterministic and taken ONCE, here.

        The method is deliberately THIN about the world: the three
        lookups it needs (passcode row, resolved HTML, public URL)
        arrive as CALLABLES over the already-resolved services, so
        this module never imports the live-views service and the
        rule stays unit-testable without a filesystem.

        Args:
            view_id: the view whose details are transformed.
            live_views_service: the live-views service (resolve +
                public URL + public base).
            passcode_service: the passcode service (the gated check).
            project_shortnames: the publisher's project shortnames —
                the source path's project segment MUST be one of them
                (the Emperor's Q3 condition). ``None``/empty ⇒
                NOTHING is materialized (fail closed).

        Returns:
            The counters — ``{"questions", "materialized",
            "link_cards", "dropped"}``.

        REPLACE semantics: the view's embed rows are REPLACED (the
        old ones are deleted first), so a second call never leaves a
        stale embed behind. The details land in the SAME transaction as
        the embed rows — the stored detail and the embed set can never
        disagree.
        """
        view = self.get_view(view_id)
        if view is None:
            raise LiveViewInteractiveError("view_not_found", {})

        def _passcode_gated(root: str, rel: str) -> bool:
            row = passcode_service.get_row(root, rel)
            return row is not None

        def _resolve_html(root: str, rel: str):
            target = live_views_service.resolve_for_instance(root, rel)
            content_type = getattr(target, "content_type", "") or ""
            size = getattr(target, "size_bytes", None)
            if isinstance(size, int) and size > QA_EMBED_MAX_BYTES:
                return None
            path = getattr(target, "on_disk_path", None)
            if path is None:
                return None
            try:
                payload = Path(path).read_bytes()
            except OSError:
                return None
            return content_type, payload

        def _public_url(root: str, rel: str):
            return live_views_service.build_public_url(root, rel)

        public_base = ""
        base_getter = getattr(live_views_service, "public_base", None)
        if callable(base_getter):
            try:
                public_base = base_getter() or ""
            except Exception as exc:  # noqa: BLE001 — a base failure is not fatal
                logger.warning(
                    "[LiveViews] interactive public-base lookup failed for "
                    "view %s: %s",
                    _view_log_prefix(view_id),
                    type(exc).__name__,
                )
                public_base = ""

        totals = {
            "questions": 0,
            "materialized": 0,
            "link_cards": 0,
            "dropped": 0,
        }
        updates: list[tuple[str, str]] = []
        rows: list[tuple[str, dict]] = []
        for question in self.list_questions(view_id):
            ordinal = getattr(question, "ordinal", None)
            question_id = getattr(question, "id", None)
            if not isinstance(ordinal, int) or not question_id:
                continue
            detail_row = self.get_question_detail(view_id, ordinal)
            detail = getattr(detail_row, "detail", None)
            if not isinstance(detail, str) or not detail.strip():
                continue
            totals["questions"] += 1
            rewritten, embeds, counts = _materialize_embeds_in_detail(
                detail,
                view_id=view_id,
                ordinal=ordinal,
                project_shortnames=project_shortnames,
                passcode_gated=_passcode_gated,
                resolve_html=_resolve_html,
                public_url_for=_public_url,
                public_base=public_base,
            )
            for key in ("materialized", "link_cards", "dropped"):
                totals[key] += counts.get(key, 0)
            if embeds or rewritten != detail:
                updates.append((question_id, rewritten))
            for embed in embeds:
                rows.append((question_id, embed))

        with Session(self._engine) as session:
            session.exec(
                delete(LiveViewInteractiveQuestionEmbed).where(
                    LiveViewInteractiveQuestionEmbed.view_id == view_id
                )
            )
            for question_id, rewritten in updates:
                row = session.exec(
                    select(LiveViewInteractiveQuestionDetail).where(
                        LiveViewInteractiveQuestionDetail.view_id == view_id,
                        LiveViewInteractiveQuestionDetail.question_id == question_id,
                    )
                ).first()
                if row is None:
                    continue
                row.detail = rewritten
                session.add(row)
            for question_id, embed in rows:
                session.add(
                    LiveViewInteractiveQuestionEmbed(
                        view_id=view_id,
                        question_id=question_id,
                        embed_index=embed["embed_index"],
                        html=embed["html"],
                        sha256=embed["sha256"],
                        byte_len=embed["byte_len"],
                        created_at=self._now(),
                    )
                )
            session.commit()
        return totals

    def drop_embeds_for_path(self, root_name: str, rel_path: str) -> int:
        """Delete every embed row of every view published at ``(root, rel)``.

        The OVERWRITE path (the publish lane): the previous incarnation
        of a published path must not leave STALE embeds behind — the
        bytes would stay servable under the old view id while the path
        itself now serves a new view. Only the EMBED rows go (the old
        view row, its questions and its answers stay: their lifetime is
        the P1 decision, not the embed surface's).

        Returns the number of embed rows deleted.
        """
        with Session(self._engine) as session:
            views = session.exec(
                select(LiveViewInteractiveView).where(
                    LiveViewInteractiveView.root_name == root_name,
                    LiveViewInteractiveView.rel_path == rel_path,
                )
            ).all()
            if not views:
                return 0
            stale = session.exec(
                select(LiveViewInteractiveQuestionEmbed).where(
                    LiveViewInteractiveQuestionEmbed.view_id.in_(
                        [view.id for view in views]
                    )
                )
            ).all()
            count = len(stale)
            for row in stale:
                session.delete(row)
            session.commit()
        return count

    def get_question_embed(
        self, view_id: str, ordinal: int | str, embed_index: int | str
    ) -> Optional[LiveViewInteractiveQuestionEmbed]:
        """Return the embed row for ``(view_id, ordinal, embed_index)``.

        The embed route's READ helper. Resolution order: the view's
        question must exist at that ordinal, and the embed row must
        exist for that question at that index. ANY miss (unknown view,
        unknown/out-of-bounds/malformed ordinal or index, no such
        embed) returns ``None`` — the caller maps every miss to the
        uniform 404 so the route never discloses which part missed.

        READ-ONLY by contract: the handler performs no state change.
        """
        try:
            ordinal_int = int(ordinal)
            index_int = int(embed_index)
        except (TypeError, ValueError):
            return None
        if ordinal_int < 1 or index_int < 0:
            return None
        with Session(self._engine) as session:
            question = session.exec(
                select(LiveViewInteractiveQuestion).where(
                    LiveViewInteractiveQuestion.view_id == view_id,
                    LiveViewInteractiveQuestion.ordinal == ordinal_int,
                )
            ).first()
            if question is None:
                return None
            row = session.exec(
                select(LiveViewInteractiveQuestionEmbed).where(
                    LiveViewInteractiveQuestionEmbed.view_id == view_id,
                    LiveViewInteractiveQuestionEmbed.question_id == question.id,
                    LiveViewInteractiveQuestionEmbed.embed_index == index_int,
                )
            ).first()
            if row is None:
                return None
            session.expunge(row)
            return row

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
        # custom answer encoding: dict {"mode":"custom","text":str}
        if isinstance(value, dict):
            if value.get("mode") != "custom":
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "invalid_custom_shape"}
                )
            if set(value.keys()) != {"mode", "text"}:
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "invalid_custom_shape"}
                )
            text_val = value.get("text")
            if not isinstance(text_val, str):
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "invalid_custom_shape"}
                )
            if text_val.strip() == "":
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "custom_text_empty"}
                )
            if len(text_val) > QA_MAX_ANSWER_TEXT_CHARS:
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "custom_text_too_long"}
                )
            # custom allowed on single/multi (and text? text answers are bare str; custom on text not needed)
            if atype not in ("single", "multi"):
                # text questions: value must be str; a dict is invalid
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "invalid_custom_shape"}
                )
            return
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
            # ELEMENT TYPE FIRST: ``set(value)`` below raises TypeError
            # on an UNHASHABLE element (a dict / a list), and a
            # TypeError is NOT a service error — it escaped the typed
            # error contract and surfaced as the uniform 404 instead of
            # the lane's 400. The type check therefore runs BEFORE the
            # duplicate check.
            if not all(isinstance(v, str) for v in value):
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "expected strings"}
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
        elif atype == "text":
            if not isinstance(value, str):
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "expected string"}
                )
            if value.strip() == "":
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "empty text"}
                )
            if len(value) > QA_MAX_ANSWER_TEXT_CHARS:
                raise LiveViewInteractiveError(
                    "invalid_answer", {"reason": "too long"}
                )
        else:
            raise LiveViewInteractiveError(
                "invalid_answer", {"reason": "unknown answer type"}
            )

    def _is_valid_answer(self, question, value) -> bool:
        try:
            self._validate_answer(question, value)
        except LiveViewInteractiveError:
            return False
        # for custom, text must be non-blank (already validated); for text mode ensure non-blank
        if isinstance(value, dict) and value.get("mode") == "custom":
            t = value.get("text")
            return (
                isinstance(t, str)
                and t.strip() != ""
                and len(t) <= QA_MAX_ANSWER_TEXT_CHARS
            )
        if isinstance(value, str):
            # text answer type requires non-blank; selection single is a valid option string (already validated)
            if question.answer_type == "text":
                return value.strip() != ""
            return True
        if isinstance(value, list):
            return len(value) > 0
        return value is not None

    def _required_counts(self, view_id):
        questions = self.list_questions(view_id)
        required_total = sum(1 for q in questions if q.required)
        answers_map = {}
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveAnswer).where(
                LiveViewInteractiveAnswer.view_id == view_id
            )
            for row in session.exec(stmt).all():
                answers_map[row.question_id] = row.answer_json
                session.expunge(row)
        required_answered = 0
        for q in questions:
            if not q.required:
                continue
            val = answers_map.get(q.id, None)
            if q.id in answers_map and self._is_valid_answer(q, val):
                required_answered += 1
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
        result.sort(key=lambda x: (x[0], x[1]))
        return result, qmap

    def _normalize_answer_for_hash(self, question, raw):
        if raw is None:
            return None
        if question is not None and getattr(question, "answer_type", None) == "text" and isinstance(raw, str):
            return ("text", raw)
        if isinstance(raw, str):
            return ("selection", raw)
        if isinstance(raw, list):
            return ("selection", sorted(raw))
        if isinstance(raw, dict) and raw.get("mode") == "custom":
            return ("custom", raw.get("text"))
        return ("unknown", repr(raw))

    def compute_answer_set_hash(self, view_id: str) -> str:
        """The canonical hash of the view's answer set (§8.7 dedup key).

        The hash is computed over the answers in ORDINAL order with a
        canonical JSON form, so the same answer set always yields the
        same hash — whatever the order the answers arrived in.
        """
        pairs, qmap = self._answers_by_ordinal(view_id)
        items = []
        for ordinal, qid, raw in pairs:
            question = qmap.get(qid)
            normalized = self._normalize_answer_for_hash(question, raw)
            if normalized is None:
                continue
            mode, value = normalized
            items.append({"question_id": qid, "mode": mode, "value": value})
        canonical = json.dumps(
            items, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def assert_required_answered(self, view_id: str) -> None:
        """Raise ``required_unanswered`` when a required question is unanswered.

        The SERVER-SIDE required gate, extracted as a SERVICE HELPER so
        that BOTH the commit path and the notify action can call it
        (the notify action must gate BEFORE its dedup comparison — a
        viewer whose required question is still blank must see the 409
        with the missing ordinals, never a 200 "no changes since last
        notify").

        The client never gets to vouch that everything is answered: the
        service decides, and an answer only counts when it is PRESENT
        and VALID (``_is_valid_answer`` — a blank text, an empty multi
        list and a blank custom text do NOT count).

        Raises ``LiveViewInteractiveError("required_unanswered",
        {"missing_question_ids": [...], "missing_question_ordinals":
        [...]})``; returns ``None`` when every required question is
        answered.
        """
        questions = self.list_questions(view_id)
        # missing required (considering validity)
        answers_map = {}
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveAnswer).where(
                LiveViewInteractiveAnswer.view_id == view_id
            )
            for row in session.exec(stmt).all():
                answers_map[row.question_id] = row.answer_json
        missing_ids = []
        for q in questions:
            if not q.required:
                continue
            val = answers_map.get(q.id, None)
            if not (q.id in answers_map and self._is_valid_answer(q, val)):
                missing_ids.append(q.id)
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

    def commit(self, view_id, *, write_token) -> dict:
        if not self.verify_token(view_id, write_token):
            if self.get_view(view_id) is None:
                raise LiveViewInteractiveError("view_not_found", {})
            raise LiveViewInteractiveError("write_token_invalid", {})
        view = self.get_view(view_id)
        if view is None:
            raise LiveViewInteractiveError("view_not_found", {})
        questions = self.list_questions(view_id)
        # required gate (server-side; shared with the notify action)
        self.assert_required_answered(view_id)
        # compute answer_set_hash
        answer_set_hash = self.compute_answer_set_hash(view_id)
        committed_at = self._now()
        pairs, qmap = self._answers_by_ordinal(view_id)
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
        # detail sidecar rows — ONE query for the whole view (P4/P6).
        detail_map: dict[str, Any] = {}
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveQuestionDetail).where(
                LiveViewInteractiveQuestionDetail.view_id == view_id
            )
            for row in session.exec(stmt).all():
                detail_map[row.question_id] = row
                session.expunge(row)
        q_list = []
        for q in questions:
            val, saved = answers_map.get(q.id, (None, None))
            sd = detail_map.get(q.id)
            detail_text = sd.detail if sd is not None else None
            # Mirror the template rule: absent OR blank detail => no detail.
            has_detail = bool(
                sd is not None
                and isinstance(detail_text, str)
                and detail_text.strip() != ""
            )
            if has_detail:
                # Effective collapsed text: the publisher's value
                # (trimmed) when non-empty, else the server-derived
                # excerpt. The frozen renderer owns the excerpt
                # algorithm; import it LAZILY here (never at module top
                # — this module must not depend on the renderer).
                stored_short = sd.detail_short
                if isinstance(stored_short, str) and stored_short.strip():
                    effective_short: Optional[str] = stored_short.strip()
                else:
                    from daemon.services.live_view_qa_render import (
                        _flatten_detail_excerpt,
                    )

                    effective_short = _flatten_detail_excerpt(detail_text)
                detail_visibility = sd.detail_visibility
            else:
                effective_short = None
                detail_visibility = None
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
                    "has_detail": has_detail,
                    "detail_short": effective_short,
                    "detail_visibility": detail_visibility,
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
        # notify state sidecar
        last_notified_hash = None
        last_notified_at = None
        with Session(self._engine) as session:
            ns = session.exec(
                select(LiveViewInteractiveViewNotifyState).where(
                    LiveViewInteractiveViewNotifyState.view_id == view_id
                )
            ).first()
            if ns is not None:
                last_notified_hash = ns.last_notified_hash
                last_notified_at = ns.last_notified_at
                session.expunge(ns)
        required_total, required_answered = self._required_counts(view_id)
        can_commit = _can_commit(required_total, required_answered)
        top_answer_set_hash = self.compute_answer_set_hash(view_id)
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
            "answer_set_hash": top_answer_set_hash,
            "last_notified_hash": last_notified_hash,
            "last_notified_at": last_notified_at,
        }

    def check_notify_cap(
        self, view_id: str, *, now: Optional[datetime] = None
    ) -> Any:
        """The per-view notify cap's verdict (the derived rolling count).

        The count is taken from the durable notify-lane rows themselves —
        the ``job_queue_items`` rows whose ``idempotency_key`` carries
        the view-scoped notify prefix (``qa-notify:{view_id}:``) and
        whose ``created_at`` falls inside the rolling window. No new
        table, no schema change, no migration: the lane's own rows ARE
        the ledger.

        THE ORDERING CONTRACT (the router's): this check runs AFTER the
        dedup short-circuit and BEFORE any write, so a repeat with the
        same ``answer_set_hash`` costs nothing and a capped notify writes
        NOTHING.
        """
        from daemon.services.live_view_notify_cap import evaluate_notify_cap

        return evaluate_notify_cap(
            self._engine,
            view_id,
            enabled=bool(self._notify_cap.enabled),
            max_per_hour=int(self._notify_cap.max_per_hour),
            window_seconds=int(self._notify_cap.window_seconds),
            now=now,
        )

    def mark_notified(
        self, view_id: str, last_notified_hash: Optional[str] = None
    ) -> None:
        """Record the notified hash (and the notify count) for a view.

        ``last_notified_hash`` defaults to the CURRENT answer-set hash
        when the caller passes none — the dedup sidecar's whole job is
        to remember WHICH answer set was already signalled.
        """
        view = self.get_view(view_id)
        if view is None:
            raise LiveViewInteractiveError("view_not_found", {})
        if last_notified_hash is None:
            try:
                last_notified_hash = self.compute_answer_set_hash(view_id)
            except Exception as exc:
                # The hash is a BEST-EFFORT default (the caller usually
                # passes the committed hash). Log the PREFIX +
                # exception TYPE only — never the full view id, never
                # the exception text.
                logger.warning(
                    "[LiveViews] interactive notified-hash compute failed "
                    "for view %s: %s",
                    _view_log_prefix(view_id),
                    type(exc).__name__,
                )
                last_notified_hash = None
        now = self._now()
        with Session(self._engine) as session:
            stmt = select(LiveViewInteractiveView).where(
                LiveViewInteractiveView.id == view_id
            )
            row = session.exec(stmt).first()
            if row is None:
                raise LiveViewInteractiveError("view_not_found", {})
            row.notified_at = now
            row.notify_count = (row.notify_count or 0) + 1
            session.add(row)
            # sidecar upsert
            ns = session.exec(
                select(LiveViewInteractiveViewNotifyState).where(
                    LiveViewInteractiveViewNotifyState.view_id == view_id
                )
            ).first()
            if ns is None:
                ns = LiveViewInteractiveViewNotifyState(
                    view_id=view_id,
                    last_notified_hash=last_notified_hash,
                    last_notified_at=now,
                )
            else:
                ns.last_notified_hash = last_notified_hash
                ns.last_notified_at = now
            session.add(ns)
            session.commit()
