"""THE WRITER — the ONLY writer of sweep outputs (plan §4.3).

The daemon-side writer owns every sweep output.  The futurer never writes:
the sweep's guarantees (dedupe, idempotency, the stable pointer, the write
allow-list) are only structural if a machine enforces them.

THE WRITE ALLOW-LIST — EXACTLY THREE KINDS
-------------------------------------------

1. ONE board NOTE per ``(subject, digest)`` — appended to the SUBJECT'S OWN
   board item, or to the sweep anchor item for a subject that has no item
   of its own.  A note WITHOUT a status change
   (``daemon/services/board_service.py:219-230`` — ``status=None``);
2. ONE POK POINTER row per ``(kind, subject)`` — a STABLE slug, superseded
   in place on a digest change (plan §5.1 R9);
3. the sweep ANCHOR ITEM — created ONCE, idempotent create-or-reuse.

NOTHING ELSE: no board status, no other board item, no project ledger, no
new table or migration, no ``releases/`` write, no ``.agents/`` write, no
credential store.

WRITE ORDER: BOARD FIRST, POK SECOND
------------------------------------

The two stores are not one transaction, so the order is the split-brain
rule: a failed POK write leaves a board note the next pass re-links; a
failed board write leaves no orphan pointer.  **THE BOARD WINS** — its note
timeline is the authoritative disposition; the POK row is the index.

THE POK FOLD (plan §4.3.1)
--------------------------

A stable slug means EVERY re-advice is a SUPERSEDE, and a supersede is
REFUSED without a non-empty ``carries`` list
(``daemon/services/pok_service.py:644-654`` → ``pok_fold_carries_required``).
The carried clauses are the PRIOR row's identity clauses — ``kind=<kind>``
and ``subject=<id>``, nothing else — computed FROM THE PRIOR BODY and
asserted byte-for-byte present in the NEW body before the write.  A refused
fold ⇒ typed status ``POK_FOLD_REFUSED``, NO blind retry, the prior POK row
untouched, and the board note remains the home.

**A REFUSED FOLD IS NOT AN OUTAGE.**  ``POK_FOLD_REFUSED`` means the FOLD
was refused (the store's ``pok_fold_*`` codes, or the writer's own lossy-fold
guard).  A write that failed for any other reason — a DB outage, a timeout —
records its OWN typed status ``POK_WRITE_FAILED``.  The two are different
truths: dressing an outage as a policy refusal hides the outage.  Neither is
retried blindly, and the board note (always written first) still holds the
advice.

THE GATE PATH (plan §6.5 — the developer must NAME and TEST it)
----------------------------------------------------------------

This writer uses ``POKService.upsert(..., gate_fn=None)`` — the TRUSTED
BYPASS: the gate slot is skipped entirely and the write proceeds unjudged.
**The posture assumed is the DEFAULT SHADOW posture**
(``daemon/tools/pok.py:278-305`` — both gate switches default OFF, and a
degraded read also reads as OFF).  In that posture the tool-level gate's
``pok_gate_bypass_no_family`` refusal does NOT fire, so the write is
admitted; the refusal fires only in the ENFORCE posture.  The cost of the
bypass is that the write writes **NO execution-ledger row**
(``pok_service.py:1030-1034`` — an unjudged write is not a gate event) —
which is the deliberate, named trade-off: this is a MACHINE-GENERATED
POINTER, not an agent's operational claim, and the board note — not the
POK row — is its home of record.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Protocol, Sequence

from daemon.services.futurer_sweep.subjects import KIND_CODES, Subject

__all__ = [
    "ADVICE_FENCE",
    "ADVICE_KEY_ORDER",
    "ADVICE_PICKS",
    "ANCHOR_AUTHOR",
    "ANCHOR_TAG",
    "ANCHOR_TITLE",
    "POK_FOLD_REFUSED",
    "POK_WRITE_FAILED",
    "SWEEP_ADVICE_REJECTED",
    "SweepWriter",
    "WriteReceipt",
    "build_advice_body",
    "build_pok_slug",
    "parse_advice",
    "serialize_advice",
]


#: The authoring identity of every sweep write — daemon-side, never an
#: agent's instance id.
ANCHOR_AUTHOR = "daemon:futurer-sweep"

#: The tag that marks the sweep's anchor item — the idempotency key for
#: the create-or-reuse (the item id is minted by the service, never by a
#: caller, so the TAG is the only stable handle).
ANCHOR_TAG = "futurer-sweep-anchor"

#: The anchor item's title.
ANCHOR_TITLE = "futurer-sweep · the overnight sweep's home of record"

#: The typed status a refused POK fold records.
POK_FOLD_REFUSED = "POK_FOLD_REFUSED"

#: The typed status a POK write that failed for a NON-fold reason
#: records — an INFRASTRUCTURE failure (a DB outage, a timeout, a
#: network error).  It is NOT a fold refusal: ``POK_FOLD_REFUSED`` means
#: the FOLD was refused (``pok_fold_*``), plan §4.3.1.  The two are
#: different truths and must not share one status.
POK_WRITE_FAILED = "POK_WRITE_FAILED"

#: The typed status a RESIDUAL WRITE records — the advice is DISCARDED and
#: this note is written instead (plan §6.6).  The audit bounds the DAMAGE,
#: not the residue: a residual POK row SURVIVES (the POK store has no
#: delete path) and stays index-visible.
SWEEP_ADVICE_REJECTED = "SWEEP_ADVICE_REJECTED"

#: The advice fence header — EXACTLY this line.
ADVICE_FENCE = "```futurer-advice-v1"

#: The fence terminator — a line containing EXACTLY this.
ADVICE_FENCE_END = "```"

#: The three picks — a closed vocabulary.
ADVICE_PICKS: tuple[str, ...] = ("act", "defer", "reject")

#: THE FIXED KEY ORDER of the machine-parseable advice serialization
#: (plan §4.6).
#:
#: ⚠️ THE PLAN SAYS "15 keys" TWICE, BUT ITS OWN ENUMERATION CARRIES 13 —
#: five header keys (``kind`` ``subject`` ``digest`` ``batch`` ``at``) plus
#: the EIGHT advice parts (``near_future`` ``far_future`` ``quick_win``
#: ``urgent`` ``can_delay`` ``advantages_and_tradeoffs`` ``pick``
#: ``confidence``).  **THE ENUMERATION WINS** — the same ruling the house
#: applied to the riding-block count (plan §2.6: "the enumeration wins").
#: The reader below requires EXACTLY these keys, each ONCE, in THIS order.
ADVICE_KEY_ORDER: tuple[str, ...] = (
    "kind",
    "subject",
    "digest",
    "batch",
    "at",
    "near_future",
    "far_future",
    "quick_win",
    "urgent",
    "can_delay",
    "advantages_and_tradeoffs",
    "pick",
    "confidence",
)

#: The POK body's fixed field order (plan §4.3.1) — a one-line pointer.
_POK_BODY_FIELDS: tuple[str, ...] = (
    "kind",
    "subject",
    "digest",
    "batch",
    "at",
    "pick",
    "advice",
)

#: The carried identity clauses — the PRIOR body's identity, nothing else.
_CARRIED_CLAUSES: tuple[str, ...] = ("kind", "subject")

#: The slug pattern the POK store enforces (``pok_service.py:173``).
_SLUG_SAFE_RE = re.compile(r"^[a-z0-9-]+$")

#: The slug length bound (``pok_service.py:127``).
_SLUG_MAX_CHARS = 44

#: The body budget, measured AFTER escaping (``pok_service.py:125``).
_POK_BODY_MAX_CHARS = 240

#: The POK body's domain — the pointer is an ARTIFACT of the sweep.
_POK_DOMAIN = "artifact"

#: The POK body's audience — the pointer is operational knowledge.
_POK_AUDIENCE = "operation"


# ── the advice + the receipt ───────────────────────────────────────────────


@dataclass(frozen=True)
class Advice:
    """The eight advice parts — the futurer's own contract."""

    near_future: str = ""
    far_future: str = ""
    quick_win: str = ""
    urgent: str = ""
    can_delay: str = ""
    advantages_and_tradeoffs: str = ""
    pick: str = "defer"
    confidence: str = "0.00"

    def as_mapping(self) -> dict[str, str]:
        """The advice as a plain mapping — every value a STRING."""
        return {
            "near_future": self.near_future,
            "far_future": self.far_future,
            "quick_win": self.quick_win,
            "urgent": self.urgent,
            "can_delay": self.can_delay,
            "advantages_and_tradeoffs": self.advantages_and_tradeoffs,
            "pick": self.pick,
            "confidence": self.confidence,
        }


@dataclass
class WriteReceipt:
    """What one write did.

    ``board_note_ref`` is a DICT — ``{"ts", "author_instance", "text"}`` —
    NOT an id: ``BoardService._append_note`` returns no id
    (``daemon/services/board_service.py:594-627``), so an id is
    unobtainable without a service extension this lane does not make.
    """

    board_item_id: str
    board_note_ref: dict[str, Any] = field(default_factory=dict)
    pok_slug: str = ""
    pok_outcome: str = "noop"
    superseded: bool = False
    status: str | None = None
    wrote_note: bool = False
    wrote_pok: bool = False


class SweepWriter(Protocol):
    """The writer's interface — daemon-side, never the futurer."""

    def write_advisory(
        self,
        subject: Subject,
        advice: Advice,
        *,
        digest: str,
        batch_id: str,
        timestamp: str,
        closed: bool = False,
    ) -> WriteReceipt:  # pragma: no cover — protocol
        ...


# ── the serialization (plan §4.6) ──────────────────────────────────────────


def _escape_value(value: Any) -> str:
    """Escape a value so it occupies exactly ONE line.

    ``\\`` → ``\\\\``, CR → ``\\r``, LF → ``\\n``.  A raw newline can never
    reach the note, so the fence can never be closed early by a value: every
    line inside the fence begins with a key, and the terminator is a line
    containing EXACTLY ```````.
    """
    text = "" if value is None else str(value)
    return (
        text.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")
    )


def _unescape_value(value: str) -> str:
    """The inverse of :func:`_escape_value`."""
    out: list[str] = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 1 < len(value):
            nxt = value[index + 1]
            if nxt == "n":
                out.append("\n")
                index += 2
                continue
            if nxt == "r":
                out.append("\r")
                index += 2
                continue
            if nxt == "\\":
                out.append("\\")
                index += 2
                continue
        out.append(char)
        index += 1
    return "".join(out)


def serialize_advice(
    *,
    kind: str,
    subject_id: str,
    digest: str,
    batch_id: str,
    timestamp: str,
    advice: Advice,
) -> str:
    """Render the human header + the fenced machine-parseable block.

    The block is EXACTLY the fixed key order, one ``key=value`` per line,
    the key being everything before the FIRST ``=``.
    """
    pick = advice.pick if advice.pick in ADVICE_PICKS else "defer"
    fields: list[tuple[str, str]] = [
        ("kind", kind),
        ("subject", subject_id),
        ("digest", digest),
        ("batch", batch_id),
        ("at", timestamp),
    ]
    for key, value in advice.as_mapping().items():
        fields.append((key, pick if key == "pick" else value))

    lines = [
        "futurer-sweep · recommendation: %s (RECOMMENDED — not executed) · "
        "digest: %s · batch: %s" % (pick, digest, batch_id),
        ADVICE_FENCE,
    ]
    for key, value in fields:
        lines.append("%s=%s" % (key, _escape_value(value)))
    lines.append(ADVICE_FENCE_END)
    return "\n".join(lines)


def parse_advice(text: str) -> dict[str, str] | None:
    """Parse the advice block back — or return ``None`` when UNPARSEABLE.

    The reader's algorithm (plan §4.6): find the line whose content is
    exactly `````futurer-advice-v1``; take the lines after it until the
    first line that is exactly ```````; split each on the FIRST ``=``;
    require EXACTLY the fixed key list, each appearing ONCE, in the fixed
    order.

    ANY deviation — a missing key, a duplicate key, an out-of-order key, an
    unterminated fence, a SECOND fence — makes the advice UNPARSEABLE.
    The reader never guesses a part.
    """
    if not isinstance(text, str) or not text:
        return None
    lines = text.split("\n")
    try:
        start = lines.index(ADVICE_FENCE)
    except ValueError:
        return None
    block: list[str] = []
    terminated = False
    for line in lines[start + 1 :]:
        if line == ADVICE_FENCE_END:
            terminated = True
            break
        block.append(line)
    if not terminated:
        return None
    # A SECOND fence ⇒ the advice is unparseable, never partially read.
    if any(line == ADVICE_FENCE for line in block):
        return None

    parsed: dict[str, str] = {}
    for line in block:
        if "=" not in line:
            return None
        key, _, value = line.partition("=")
        if key in parsed:
            return None
        parsed[key] = value
    if tuple(parsed.keys()) != ADVICE_KEY_ORDER:
        return None
    return {key: _unescape_value(value) for key, value in parsed.items()}


# ── the POK pointer ────────────────────────────────────────────────────────


def build_pok_slug(kind: str, subject_id: str) -> str:
    """The STABLE POK slug for ``(kind, subject)`` — no digest in it.

    ``futurer-bi-wi-edee77a7`` — the plan's form.  A subject id that is
    not already slug-safe (``[a-z0-9-]+``) or that does not fit the 44-char
    bound falls back to a STABLE digest of the id — stable across digest
    changes (the slug depends on the id only), so the "one row per
    (kind, subject), ever" property survives.
    """
    code = KIND_CODES.get(kind)
    if code is None:
        raise ValueError("unknown subject kind %r" % kind)
    if _SLUG_SAFE_RE.match(subject_id):
        candidate = "futurer-%s-%s" % (code, subject_id)
        if len(candidate) <= _SLUG_MAX_CHARS:
            return candidate
    suffix = hashlib.sha256(subject_id.encode("utf-8")).hexdigest()[:16]
    return "futurer-%s-%s" % (code, suffix)


def _extract_clause(body: str, key: str) -> str | None:
    """The ``key=value`` clause of a POK body, or ``None``."""
    match = re.search(r"(?:^|\s)%s=([^\s]*)" % re.escape(key), body or "")
    if match is None:
        return None
    return "%s=%s" % (key, match.group(1))


def _is_fold_refusal(exc: BaseException) -> bool:
    """Is this exception a REFUSED FOLD (and not an infrastructure failure)?

    The store's typed fold codes are the ``pok_fold_*`` family —
    ``pok_fold_carries_required``, ``pok_fold_no_target``,
    ``pok_fold_carry_not_in_target``, ``pok_fold_fact_loss``,
    ``pok_fold_target_changed`` (``daemon/services/pok_service.py:644-654``
    and the deterministic carries guard).  A ``POKError`` carries its code
    on ``.code``; a wrapped error carries it in its message.

    Anything else — a DB outage, a timeout, a connection reset — is an
    INFRASTRUCTURE failure and must never be dressed as a fold refusal.
    """
    code = str(getattr(exc, "code", "") or "")
    if not code:
        code = str(exc)
    return "pok_fold" in code


def build_advice_body(
    *,
    kind: str,
    subject_id: str,
    digest: str,
    batch_id: str,
    timestamp: str,
    pick: str,
    condensation: str,
    closed: bool = False,
) -> str:
    """The POK pointer body — one line, ``key=value`` pairs, ≤240 escaped.

    The body carries the FULL 64-hex digest (the slug never does) and the
    identity clauses ``kind=`` / ``subject=`` — the clauses a fold must
    carry forward.
    """
    safe_pick = pick if pick in ADVICE_PICKS else "defer"
    flat = re.sub(r"\s+", "-", str(condensation or "")).strip("-")
    values = {
        "kind": kind,
        "subject": subject_id,
        "digest": digest,
        "batch": str(batch_id or "")[:64],
        "at": str(timestamp or "")[:40],
        "pick": "reject" if closed else safe_pick,
        "advice": "closed" if closed else flat[:80],
    }
    # The body must fit the 240-char budget.  The room for the advice
    # clause is computed EXACTLY (no shrink loop) — the body is short
    # enough that the advice clause is what gives.
    fixed = " ".join(
        "%s=%s" % (key, values[key]) for key in _POK_BODY_FIELDS if key != "advice"
    )
    room = _POK_BODY_MAX_CHARS - len(fixed) - len("advice=")
    if room < 0:
        raise ValueError(
            "the POK pointer body exceeds %d chars" % _POK_BODY_MAX_CHARS
        )
    values["advice"] = values["advice"][:room]
    body = " ".join("%s=%s" % (key, values[key]) for key in _POK_BODY_FIELDS)
    if len(body) > _POK_BODY_MAX_CHARS:  # pragma: no cover — defensive
        raise ValueError(
            "the POK pointer body exceeds %d chars" % _POK_BODY_MAX_CHARS
        )
    return body


# ── the writer ─────────────────────────────────────────────────────────────


class DaemonSweepWriter:
    """The daemon-side writer — the ONLY writer of sweep outputs."""

    def __init__(
        self,
        *,
        board_service: Any,
        pok_service: Any,
        project_id: str,
        author_instance: str = ANCHOR_AUTHOR,
    ) -> None:
        self._board = board_service
        self._pok = pok_service
        self._project_id = project_id
        self._author = author_instance

    # ── the anchor ────────────────────────────────────────────────────────

    def anchor_item_id(self) -> str:
        """The sweep anchor item's id — created ONCE, then reused.

        The item id is minted by the board service, so the TAG is the
        idempotency key: the anchor is looked up by its tag and created
        only when no item carries it.
        """
        payload = self._board.list_items(tag=ANCHOR_TAG, limit=1)
        items = list(payload.get("items") or [])
        if items:
            return str(items[0].get("id") or "")
        created = self._board.create_item(
            title=ANCHOR_TITLE,
            body_md=(
                "The overnight sweep's home of record. The sweep's advice "
                "lands as notes here for the subjects that have no board "
                "item of their own; a subject that HAS an item carries its "
                "advice there. Every note carries a machine-parseable "
                "`futurer-advice-v1` block. The sweep RECOMMENDS — it never "
                "acts; the decision is recorded by a reader on the same "
                "item."
            ),
            project_id=self._project_id,
            tags=[ANCHOR_TAG, "futurer-sweep"],
            created_by_instance=self._author,
        )
        return str(created.get("id") or "")

    # ── the write ─────────────────────────────────────────────────────────

    def write_advisory(
        self,
        subject: Subject,
        advice: Advice,
        *,
        digest: str,
        batch_id: str,
        timestamp: str,
        closed: bool = False,
    ) -> WriteReceipt:
        """Write ONE advisory — board note first, POK pointer second.

        The idempotency rule: a note carrying the SAME digest already on the
        target item ⇒ NOTHING is written (no second note, no POK write).

        ⚠️ **CLOSURE IS NOT THE SUPPRESS CASE** (plan §5.1): a CLOSED
        subject ALWAYS takes the closure path — the closure note AND the
        SAME stable slug superseded to a ``closed`` body — even when the
        digest is unchanged.  The suppress case is scoped to an OPEN
        subject with an unchanged digest; suppressing a closure would
        leave the pointer dangling on a subject that is over.
        """
        board_item_id = (
            subject.id if subject.kind == "board-item" else self.anchor_item_id()
        )
        receipt = WriteReceipt(board_item_id=board_item_id, pok_slug="")
        slug = build_pok_slug(subject.kind, subject.id)
        receipt.pok_slug = slug

        # ── the idempotency read: is this (subject, digest) already written?
        # A CLOSED subject is NEVER suppressed — it must be superseded.
        if not closed and self._advice_already_written(board_item_id, digest):
            receipt.pok_outcome = "noop"
            receipt.superseded = False
            receipt.status = "SUPPRESSED"
            return receipt

        # ── WRITE KIND 1: the board note (BOARD FIRST).
        note_text = serialize_advice(
            kind=subject.kind,
            subject_id=subject.id,
            digest=digest,
            batch_id=batch_id,
            timestamp=timestamp,
            advice=advice,
        )
        if closed:
            note_text += "\nfuturer-sweep · status: closed · subject=%s · digest=%s" % (
                subject.id,
                digest,
            )
        updated = self._board.update_item(
            item_id=board_item_id,
            status=None,  # a note WITHOUT a status change — the sweep does not act
            note=note_text,
            author_instance=self._author,
        )
        receipt.wrote_note = True
        receipt.board_note_ref = {
            "ts": (updated or {}).get("updated_at", ""),
            "author_instance": self._author,
            "text": note_text,
        }

        # ── WRITE KIND 2: the POK pointer (POK SECOND).
        if self._pok is None:
            receipt.pok_outcome = "no-pok-service"
            receipt.wrote_pok = False
            return receipt
        body = build_advice_body(
            kind=subject.kind,
            subject_id=subject.id,
            digest=digest,
            batch_id=batch_id,
            timestamp=timestamp,
            pick=advice.pick,
            condensation=advice.quick_win or advice.near_future,
            closed=closed,
        )
        prior = self._read_prior_row(slug)
        carries: list[str] = []
        if prior is not None:
            try:
                carries = self._carries_from(prior.body, body)
            except ValueError as exc:
                # The writer's OWN guard fired: the fold would be lossy.
                # That is a FOLD refusal, not an infrastructure failure.
                return self._refused(
                    receipt,
                    board_item_id,
                    subject=subject,
                    digest=digest,
                    status=POK_FOLD_REFUSED,
                    detail="%s: %s" % (type(exc).__name__, exc),
                )
        try:
            if prior is None:
                outcome = self._pok.upsert(
                    project_id=self._project_id,
                    slug=slug,
                    body=body,
                    reason=(
                        "the futurer sweep's pointer for %s %s (batch %s)"
                        % (subject.kind, subject.id, batch_id)
                    ),
                    gate_fn=None,  # the TRUSTED BYPASS — see the module docstring
                    domain=_POK_DOMAIN,
                    audience=_POK_AUDIENCE,
                    provenance="observed",
                    agent_id=self._author,
                )
            else:
                outcome = self._pok.upsert(
                    project_id=self._project_id,
                    slug=slug,
                    body=body,
                    reason=(
                        "the futurer sweep's pointer for %s %s (batch %s)"
                        % (subject.kind, subject.id, batch_id)
                    ),
                    gate_fn=None,  # the TRUSTED BYPASS — see the module docstring
                    domain=_POK_DOMAIN,
                    audience=_POK_AUDIENCE,
                    provenance="observed",
                    agent_id=self._author,
                    intentional_supersede=True,
                    carries=carries,
                )
            receipt.pok_outcome = str(getattr(outcome, "action", "created"))
            receipt.superseded = receipt.pok_outcome == "superseded"
            receipt.wrote_pok = True
        except Exception as exc:  # noqa: BLE001 — a refused write is DATA
            # ⚠️ A REFUSED FOLD and an INFRASTRUCTURE FAILURE are two
            # different truths (plan §4.3.1): only the fold refusal (the
            # store's ``pok_fold_*`` codes) is ``POK_FOLD_REFUSED``.  A DB
            # outage is ``POK_WRITE_FAILED`` — mislabelling it as a fold
            # refusal would hide an outage behind a policy-shaped status.
            # No blind retry either way.
            status = POK_FOLD_REFUSED if _is_fold_refusal(exc) else POK_WRITE_FAILED
            return self._refused(
                receipt,
                board_item_id,
                subject=subject,
                digest=digest,
                status=status,
                detail="%s: %s" % (type(exc).__name__, exc),
            )
        return receipt

    def write_rejection(
        self,
        subject: Subject,
        *,
        digest: str,
        batch_id: str,
        timestamp: str,
        detail: str = "",
    ) -> WriteReceipt:
        """DISCARD the advice and record the rejection — no advice, no pointer.

        The audit's response to a residual write (plan §6.6): the advice is
        NOT persisted and NO POK pointer is written (a pointer would put
        the rejected advice back into the index).  Only the typed status
        note is written.
        """
        board_item_id = (
            subject.id if subject.kind == "board-item" else self.anchor_item_id()
        )
        receipt = WriteReceipt(board_item_id=board_item_id, pok_slug="")
        line = "futurer-sweep · status: %s · subject=%s · digest=%s" % (
            SWEEP_ADVICE_REJECTED,
            subject.id,
            digest,
        )
        if detail:
            line += " · detail=%s" % re.sub(r"\s+", "-", detail)[:200]
        updated = self._board.update_item(
            item_id=board_item_id,
            status=None,
            note=line,
            author_instance=self._author,
        )
        receipt.wrote_note = True
        receipt.status = SWEEP_ADVICE_REJECTED
        receipt.pok_outcome = "rejected"
        receipt.board_note_ref = {
            "ts": (updated or {}).get("updated_at", ""),
            "author_instance": self._author,
            "text": line,
        }
        return receipt

    # ── internals ─────────────────────────────────────────────────────────

    def _refused(
        self,
        receipt: WriteReceipt,
        board_item_id: str,
        *,
        subject: Subject,
        digest: str,
        status: str,
        detail: str,
    ) -> WriteReceipt:
        """Record a typed refusal on the receipt AND on the board.

        The board note stays the home of record: the advice is already
        written, so a refused POK write never loses it.  The refusal is
        RECORDED on the board — a STATUS append, never a blind retry.
        """
        receipt.pok_outcome = "refused" if status == POK_FOLD_REFUSED else "failed"
        receipt.superseded = False
        receipt.status = status
        receipt.wrote_pok = False
        self._record_status(
            board_item_id,
            subject=subject,
            digest=digest,
            status=status,
            detail=detail,
        )
        return receipt

    def _advice_already_written(self, board_item_id: str, digest: str) -> bool:
        """Has this ``(subject, digest)`` already been written?"""
        try:
            item = self._board.get_item(item_id=board_item_id)
        except Exception:  # noqa: BLE001 — an unreadable item is not a match
            return False
        for note in item.get("notes") or []:
            parsed = parse_advice(str(note.get("text") or ""))
            if parsed is None:
                continue
            if parsed.get("digest") == digest:
                return True
        return False

    def _record_status(
        self,
        board_item_id: str,
        *,
        subject: Subject,
        digest: str,
        status: str,
        detail: str = "",
    ) -> None:
        """Record a typed status on the board — a STATUS append.

        It carries NO ``futurer-advice-v1`` block, so the one-ADVICE-note
        per ``(subject, digest)`` rule (and its idempotency) is untouched.
        """
        line = "futurer-sweep · status: %s · subject=%s · digest=%s" % (
            status,
            subject.id,
            digest,
        )
        if detail:
            line += " · detail=%s" % re.sub(r"\s+", "-", detail)[:200]
        try:
            self._board.update_item(
                item_id=board_item_id,
                status=None,
                note=line,
                author_instance=self._author,
            )
        except Exception:  # noqa: BLE001 — the advice note already landed
            pass

    def _read_prior_row(self, slug: str) -> Any | None:
        """The ACTIVE prior row for ``slug``, or ``None``.

        ``POKService`` exposes no public slug resolver, and this lane owns
        no core file — so the repository the service owns is read through
        (with a fallback to the inspection helper).  The read is
        READ-ONLY and only ever decides between CREATE and SUPERSEDE.
        """
        repo = getattr(self._pok, "_repo", None)
        if repo is None:
            return None
        try:
            resolver = getattr(repo, "resolve_slug_row", None)
            if resolver is not None:
                return resolver(self._project_id, slug, scope="active")
            getter = getattr(repo, "get_by_slug", None)
            if getter is not None:
                return getter(self._project_id, slug, status="active")
        except Exception:  # noqa: BLE001 — an unreadable prior is no prior
            return None
        return None

    @staticmethod
    def _carries_from(prior_body: str, new_body: str) -> list[str]:
        """The carried clauses — computed FROM THE PRIOR BODY.

        Each clause is asserted BYTE-FOR-BYTE present in the new body
        before the write.  A clause the prior body does not carry is a
        refusal, not a guess.
        """
        carries: list[str] = []
        for key in _CARRIED_CLAUSES:
            clause = _extract_clause(prior_body, key)
            if clause is None:
                raise ValueError(
                    "the prior POK body carries no %r clause — the fold would "
                    "be lossy" % key
                )
            if clause not in new_body:
                raise ValueError(
                    "the new POK body would lose the %r clause" % key
                )
            carries.append(clause)
        return carries


def advice_lines_for_note(
    subject: Subject, advice: Advice, *, digest: str, batch_id: str, timestamp: str
) -> Sequence[str]:
    """The note's lines — a convenience for callers that render their own."""
    return serialize_advice(
        kind=subject.kind,
        subject_id=subject.id,
        digest=digest,
        batch_id=batch_id,
        timestamp=timestamp,
        advice=advice,
    ).split("\n")
