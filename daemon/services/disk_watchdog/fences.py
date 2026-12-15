"""``disk_watchdog.fences`` — the dispatch fences (rules 6 and 3).

EMPEROR RULING K4(a) — BINDING: THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a reclaim dispatch. The CLI detector is suppress-only: it may refuse a run, it may never authorise one.

Rule 6 — ONE lane per 24 h per population (KIND-AGNOSTIC)
========================================================
AT MOST ONE reclaim lane per 24 h per population, anchored AT
DISPATCH time, structural + DB-backed via ``disk_watchdog_lane_anchor``.
The anchor row is written bound to the dispatch moment; a FAILED
dispatch never leaves a live anchor (``void_anchor`` deletes the row
this process just minted). A second lane on the SAME population
inside the window is barred outright; a DIFFERENT population is
admissible.

The 24 h window is KIND-AGNOSTIC (fix-round 1 ruling): rule 6 counts
ONE lane per population per window regardless of the lane's kind — a
live ``disk-cleanup`` anchor bars a ``worktree-reclaim`` dispatch on
the same population, and vice versa. The anchor row still CARRIES its
``kind`` (the record; the (kind, population, dispatched_at) index
stays). Only rule 3's census is KIND-FILTERED — by explicit design, a
live ``worktree-reclaim`` lane does not suppress a ``disk-cleanup``
CENSUS check.

``population`` = the lane's TARGET population — the fenced unit. For
this service the fenced unit is the FILESYSTEM, so the default is
``host:{mount}`` (e.g. ``host:/``). One mount = one population: a
lane dispatched for ``host:/`` does not bar a lane for ``host:/data``.
A future lane family that fences a narrower unit (a class, a subtree)
carries its own population string; the anchor row is the single
dedupe key.

Rule 3 — the cross-project in-flight census, by TYPED token
===========================================================
The census reads the dispatch ledger IN-PROCESS through the daemon's
own repositories + pool (``manager.engine`` — NO shell DSN, NO
``--allow-db``, NO subprocess census, K4(a) term 1). It reads every
LIVE/ACTIVE ``job_queue_items`` row ACROSS ALL PROJECTS and parses
each row's OWN commission FINAL NON-EMPTY LINE with the frozen
grammar ``^kind=[a-z][a-z-]*$`` FULL MATCH — NO lstrip, trailing
whitespace tolerated (mirror of
``scripts/maintenance/disk_inflight_detector.py::extract_kind_token``).

A census that cannot be read AT ALL is **UNKNOWN — never "none"**:
UNKNOWN ⇒ REFUSE to dispatch and SAY SO (alert). Silence is not
evidence of absence.

The census is KIND-FILTERED: a live ``worktree-reclaim`` lane does
NOT suppress a ``disk-cleanup`` dispatch and vice versa — only a live
lane of the SAME kind suppresses.

Rule 5 — exhausted class with a lane running ⇒ REPORT
=====================================================
When the trigger fires but rule 6 bars a new lane (a lane already
dispatched for this population inside 24 h), the fence does NOT go
silent: the caller alerts (rule 5 — report, never silence).
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from . import storage
from .config import WatchdogConfig

logger = logging.getLogger(__name__)

#: The rule-6 window (seconds) — ONE lane per population per window.
LANE_WINDOW_S = 24 * 3600

#: K2: the POST-VOID retry backoff. The anchor row was the ONLY retry
#: backoff; voiding it on failure (so the spurious 24 h bar clears) would
#: otherwise re-dispatch every tick (~60 s) with a CRITICAL each cycle.
#: 15 min: a failing lane usually needs an operator fix (agent/queue/team
#: wiring), the tick is ~60 s, and the sampler poll bounds the natural
#: retry granularity — 15 min caps the alert noise at ~4/hour per
#: population while auto-retrying soon after a fix. Restart-durable (the
#: ``disk_watchdog_backoff`` row is a table).
POST_VOID_BACKOFF_S = 15 * 60

#: L3: a reclaim lane wedged ``queued``/``active`` beyond this bound may
#: never terminalize on its own (a pre-existing silence). A reclaim lane
#: completes in minutes; 6 h is unambiguous wedging, not slowness.
LANE_STALL_S = 6 * 3600

#: The typed kind token grammar — FULL MATCH on the FINAL NON-EMPTY
#: line, NO lstrip. Byte-for-byte the CLI detector's anchor grammar
#: (scripts/maintenance/disk_inflight_detector.py:748-766); the anchor
#: lives ONCE per module, here, for the in-process side.
_KIND_TOKEN_RE = re.compile(r"kind=([a-z][a-z-]*)")

#: The never-reclaimable set + fence text — CARRIED VERBATIM in every
#: commission (the class-admissibility contract the agent must honor).
NEVER_RECLAIMABLE: tuple[str, ...] = (
    "Android system.img images",
    "AVD qcow2 images",
    "/home/nea/reclaim-archive",
)
RECENCY_FLOOR_H = 48
CLASS_RULINGS_DATE = "2026-12-05"

FENCE_TEXT = (
    "CLASS ADMISSIBILITY (binding fence — carry verbatim):\n"
    "- NEVER reclaimable (never delete, never compress, never move): "
    + "; ".join(NEVER_RECLAIMABLE)
    + ".\n"
    f"- Recency floor: files newer than {RECENCY_FLOOR_H}h are OUT of "
    "scope for any reclaim decision.\n"
    f"- Emperor per-class rulings {CLASS_RULINGS_DATE} stand: each class "
    "is reclaimed only per its own ruling; no blanket sweep.\n"
    "- Registration fence: any reclaimed artifact must be registered "
    "(board/ledger) BEFORE deletion; unregisterable artifacts are "
    "left in place.\n"
    "- Archive-first: anything not obviously garbage is archived to "
    "/home/nea/reclaim-archive (never deleted in the same pass).\n"
)


@dataclass(frozen=True)
class FenceDecision:
    """The fences' verdict for one dispatch request."""

    admissible: bool
    reasons: tuple[str, ...] = field(default_factory=tuple)
    census: dict = field(default_factory=dict)
    next_allowed_at: str | None = None

    @property
    def reason_text(self) -> str:
        return "; ".join(self.reasons) if self.reasons else ""


def extract_kind_token(text: str | None) -> str | None:
    """Extract the typed kind token from a commission (or None).

    The token is recognised ONLY in the FINAL NON-EMPTY line of the
    commission. Trailing whitespace and trailing blank lines are
    stripped first; the final line must match ``^kind=[a-z][a-z-]*$``
    EXACTLY (full match — nothing before or after it on that line).
    A ``kind=`` mention anywhere else does NOT count. NO lstrip: a
    line with leading whitespace is NOT a token line. Lowercase
    letters and hyphens only.
    """
    if not text:
        return None
    lines = text.rstrip().splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return None
    final = lines[-1].rstrip()
    match = _KIND_TOKEN_RE.fullmatch(final)
    if match:
        return match.group(1)
    return None


class Fences:
    """Rule 6 (anchor window) + rule 3 (typed census) for one service."""

    def __init__(
        self,
        engine: Any,
        config: WatchdogConfig,
        *,
        population: str | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._engine = engine
        self._config = config
        self._population = population
        self._clock = clock

    # ── population ──────────────────────────────────────────────────────

    def population(self) -> str:
        """The rule-6 population: ``host:{mount}`` by default (the
        fenced unit is the FILESYSTEM — one lane per mount per 24 h;
        a different mount is a different population)."""
        if self._population:
            return self._population
        return f"host:{self._config.mount}"

    # ── rule 6 — the anchor window ──────────────────────────────────────

    def check_lane_window(
        self, kind: str, population: str | None = None
    ) -> tuple[bool, str | None, dict]:
        """Rule 6 read: is a lane for ``population`` admissible now?

        KIND-AGNOSTIC by ruling (fix-round 1): the 24 h window is
        population-only — a lane of ANY kind dispatched for this
        population inside the window bars the next lane (rule 6 is
        "AT MOST ONE reclaim lane per 24 h per population"). ``kind``
        stays in the signature for the refusal text and the anchor
        view; the row itself still carries its kind as the record.
        Rule 3's census remains KIND-FILTERED by explicit design.

        Returns ``(admissible, next_allowed_at_iso, anchor_view)``.
        ``admissible=False`` means a lane was dispatched for this
        population inside the 24 h window — barred outright (the
        caller still ALERTS, rule 5).
        """
        pop = population or self.population()
        anchor = None
        try:
            anchor = storage.latest_anchor(self._engine, pop)
        except Exception as exc:  # noqa: BLE001 — an unreadable anchor
            # table is a FAIL-CLOSED fence error, not an admissibility
            logger.warning(
                "[disk-watchdog] rule-6 anchor read failed (%s: %s) — "
                "treating as BARRED (fail-closed)",
                type(exc).__name__,
                exc,
            )
            return False, None, {
                "error": f"anchor read failed: {type(exc).__name__}: {exc}"
            }
        if anchor is None:
            return True, None, {}
        try:
            from datetime import datetime, timedelta

            dispatched = datetime.fromisoformat(str(anchor.dispatched_at))
            next_allowed = (dispatched + timedelta(seconds=LANE_WINDOW_S)).isoformat()
            now = datetime.fromisoformat(storage.now_iso())
            if (now - dispatched).total_seconds() < LANE_WINDOW_S:
                return False, next_allowed, {
                    "kind": anchor.kind,
                    "lane_ref": anchor.lane_ref,
                    "dispatched_at": anchor.dispatched_at,
                    "population": anchor.population,
                }
            return True, None, {
                "kind": anchor.kind,
                "lane_ref": anchor.lane_ref,
                "dispatched_at": anchor.dispatched_at,
                "expired": True,
            }
        except Exception as exc:  # noqa: BLE001 — an unparseable stamp
            # cannot be proven outside the window ⇒ fail-closed
            logger.warning(
                "[disk-watchdog] rule-6 anchor stamp unparseable (%s: %s) "
                "— treating as BARRED (fail-closed)",
                type(exc).__name__,
                exc,
            )
            return False, None, {
                "error": f"anchor stamp unparseable: {type(exc).__name__}",
                "lane_ref": getattr(anchor, "lane_ref", ""),
            }

    def record_anchor(
        self, kind: str, lane_ref: str, population: str | None = None
    ) -> int | None:
        """Insert the rule-6 anchor BOUND TO THE DISPATCH MOMENT.

        Fix-round 2 (C1): actuation calls this BEFORE the enqueue await
        with an EMPTY ``lane_ref`` — the row is the window RESERVATION,
        so no concurrent tick can see a clear window while the dispatch
        coroutine is suspended. After the awaited enqueue the same row
        is stamped with the real reference via ``update_anchor``; a
        failed enqueue voids it.

        Returns the anchor row id (or None).
        """
        from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor

        pop = population or self.population()
        row = DiskWatchdogLaneAnchor(
            kind=kind,
            population=pop,
            dispatched_at=storage.now_iso(),
            lane_ref=str(lane_ref),
        )
        return storage.insert_anchor(self._engine, row)

    def stamp_anchor(self, anchor_id: int, lane_ref: str) -> None:
        """ND-2: stamp the REAL lane reference onto a reservation whose
        dispatch LANDED while its caller was cancelled (the outcome
        settle). Same write as ``update_anchor``; named for the settle.
        """
        self.update_anchor(anchor_id, lane_ref)

    def update_anchor(self, anchor_id: int, lane_ref: str) -> None:
        """Stamp the REAL lane reference onto a reserved anchor (C1)."""
        storage.update_anchor_lane_ref(self._engine, anchor_id, lane_ref)

    def void_anchor(self, anchor_id: int) -> None:
        """Delete a just-minted anchor after a FAILED dispatch — no
        live anchor survives a failed dispatch (rule 6)."""
        try:
            storage.void_anchor(self._engine, anchor_id)
        except Exception:  # noqa: BLE001 — the void never masks the failure
            logger.warning(
                "[disk-watchdog] void_anchor(%s) failed — a stale anchor "
                "row may survive; inspect disk_watchdog_lane_anchor",
                anchor_id,
                exc_info=True,
            )

    # ── rule 3 — the typed in-flight census (K4(a) in-process) ─────────

    def census_live_by_kind(
        self, *, live_probe: Callable[[], list[Any]] | None = None
    ) -> tuple[dict[str, int], str | None]:
        """The cross-project in-flight census BY TYPED kind token.

        Reads the dispatch ledger IN-PROCESS (the daemon's own
        repositories + pool — K4(a) term 1; ``live_probe`` is the
        test seam that swaps the storage read). Parses each live/active
        row's OWN commission FINAL NON-EMPTY LINE with the frozen
        grammar (NO lstrip — see ``extract_kind_token``).

        Returns ``(counts_by_kind, error)`` — ``error`` non-None means
        the census is **UNKNOWN** (the read failed): UNKNOWN is NEVER
        "none" and the caller REFUSES to dispatch.
        """
        try:
            rows = live_probe() if live_probe is not None else (
                storage.census_live_kind_rows(self._engine)
            )
        except Exception as exc:  # noqa: BLE001 — UNKNOWN, never "none"
            logger.warning(
                "[disk-watchdog] K4(a) in-process census read failed "
                "(%s: %s) — census UNKNOWN: dispatch REFUSED (fail-closed)",
                type(exc).__name__,
                exc,
            )
            return {}, f"census read failed: {type(exc).__name__}: {exc}"

        try:
            counts: dict[str, int] = {}
            for row in rows or []:
                message = getattr(row, "message", None)
                kind = extract_kind_token(
                    message if isinstance(message, str) else None
                )
                if kind:
                    counts[kind] = counts.get(kind, 0) + 1
            return counts, None
        except Exception as exc:  # noqa: BLE001 — an unreadable census
            # (even mid-parse) is UNKNOWN — never "none" (fail-closed)
            logger.warning(
                "[disk-watchdog] census parse failed (%s: %s) — census "
                "UNKNOWN: dispatch REFUSED (fail-closed)",
                type(exc).__name__,
                exc,
            )
            return {}, f"census parse failed: {type(exc).__name__}: {exc}"

    def check_census(
        self,
        kind: str,
        *,
        live_probe: Callable[[], list[Any]] | None = None,
    ) -> tuple[bool, dict]:
        """Rule 3 read, KIND-FILTERED: is ``kind`` clear of in-flight lanes?

        * census UNKNOWN (read failed) ⇒ ``(False, {"census": "unknown",
          error})`` — REFUSE and SAY SO (silence is never "none").
        * a live SAME-kind lane (cross-project) ⇒ ``(False, {...})`` —
          suppressed. A DIFFERENT kind does NOT suppress (a live
          ``worktree-reclaim`` lane does not bar ``disk-cleanup``).
        """
        counts, error = self.census_live_by_kind(live_probe=live_probe)
        if error is not None:
            return False, {"census": "unknown", "error": error}
        same_kind = counts.get(kind, 0)
        view = {"census": counts, "same_kind_live": same_kind}
        if same_kind > 0:
            return False, view
        return True, view

    # ── the composite pre-dispatch check ────────────────────────────────

    def _rule6_reason(self, kind: str) -> tuple[bool, tuple[str, ...], dict]:
        """The rule-6 read → (ok, reasons, anchor_view).

        ``kind`` is the REQUESTED kind — the barring anchor may be of a
        DIFFERENT kind (the 24 h window is population-only, kind-
        agnostic); the refusal text names the anchor's ACTUAL kind.
        """
        window_ok, _next_allowed, anchor_view = self.check_lane_window(kind)
        if window_ok:
            return True, (), anchor_view
        if anchor_view.get("error"):
            return False, (
                "rule 6 (24h/population): anchor ledger unreadable — "
                "fail-closed refuse",
            ), anchor_view
        return False, (
            f"rule 6 (ONE lane per 24h per population): a "
            f"{anchor_view.get('kind', 'reclaim')} lane was already "
            f"dispatched for {self.population()} at "
            f"{anchor_view.get('dispatched_at', 'unknown')} "
            f"(lane_ref={anchor_view.get('lane_ref', 'unknown')}) — "
            "second lane barred outright (ANY kind — the 24h window "
            "is population-only)",
        ), anchor_view

    def _rule3_reason(
        self, kind: str, *, live_probe=None
    ) -> tuple[bool, tuple[str, ...], dict]:
        """The rule-3 read → (ok, reasons, census_view)."""
        census_ok, census_view = self.check_census(kind, live_probe=live_probe)
        if census_ok:
            return True, (), census_view
        if census_view.get("census") == "unknown":
            return False, (
                "rule 3 (in-flight census): census UNKNOWN (not "
                "'none') — refusing to dispatch: "
                + str(census_view.get("error", "unreadable")),
            ), census_view
        return False, (
            f"rule 3 (in-flight census): {census_view.get('same_kind_live', 0)} "
            f"live same-kind ({kind}) lane(s) cross-project — "
            "same-kind in-flight suppresses",
        ), census_view

    def _backoff_reason(self) -> str | None:
        """K2: refuse a retry while the post-void backoff is live.

        The row PERSISTS across restart by construction (a table). An
        unreadable backoff NEVER bars forever (fail-open on the read is
        fine here: rule 6 still governs success lanes; a lost backoff
        only re-admits the storm, never a wrong dispatch).
        """
        try:
            until = storage.backoff_until(self._engine, self.population())
        except Exception:  # noqa: BLE001 — a read failure never bars forever
            logger.warning(
                "[disk-watchdog] backoff read failed — proceeding",
                exc_info=True,
            )
            return None
        if not until:
            return None
        from datetime import datetime

        try:
            until_ts = datetime.fromisoformat(str(until)).timestamp()
        except (TypeError, ValueError):
            return None
        if float(self._clock()) < until_ts:
            return (
                "post-void backoff: a retry for this population is "
                f"refused until {until} (a failed lane must not "
                "re-dispatch every tick)"
            )
        return None

    def pre_dispatch(
        self,
        kind: str,
        *,
        live_probe: Callable[[], list[Any]] | None = None,
    ) -> FenceDecision:
        """The post-void backoff, then both fences (rule 6, rule 3).

        The FIRST refusal wins and its reason is the one the alert
        says. All checks are read-only here — the anchor is written
        by actuation at the dispatch moment only. ``live_probe`` is
        the census test seam (None = the real in-process ledger read).
        """
        backoff_reason = self._backoff_reason()
        r6_ok, r6_reasons, _anchor_view = self._rule6_reason(kind)
        r3_ok, r3_reasons, census_view = self._rule3_reason(
            kind, live_probe=live_probe
        )
        reasons = (
            ((backoff_reason,) if backoff_reason else ())
            + tuple(r6_reasons)
            + tuple(r3_reasons)
        )
        return FenceDecision(
            admissible=not reasons,
            reasons=reasons,
            census=census_view,
        )
