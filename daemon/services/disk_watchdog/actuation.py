"""``disk_watchdog.actuation`` — the daemon-side lane dispatcher.

EMPEROR RULING K4(a) — BINDING: THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a reclaim dispatch. The CLI detector is suppress-only: it may refuse a run, it may never authorise one.

The dispatch entry is ``dispatch_reclaim_lane(verdict, ..., mode=...)`` and it
REQUIRES an evaluator-minted verdict:

* verdict ABSENT (None) ⇒ refused;
* verdict NOT AUTHORISED (no sustained cap breach, no critical leg and no
  operator override — the verdict's ``authorised`` property is the gate)
  ⇒ refused (no breach, no lane);
* verdict FORGED (its token is not in the evaluator's live mint set —
  a hand-built ``ReclaimVerdict`` cannot carry a valid token) ⇒ refused;
* verdict STALE (token older than the TTL) ⇒ refused and the token
  burned.

The token is verified AND burned at dispatch (one-shot): a replayed
verdict cannot dispatch twice.

THE DISPATCH MODE (disk-cleanup-v2 §2): ``mode`` selects which fences
apply — ``"auto"`` (the cap-level tick), ``"auto-critical"`` (the metric
event at >= 95%), ``"timer"`` (the hourly row's request) and
``"manual"`` (the operator request). ``manual`` bypasses rule 6 and the
spacing/backoff gates; ``auto-critical`` bypasses rule 6 only; the
one-lane census (rule 3) binds in EVERY mode.

THE INTERNAL DISPATCH API (the substance — reported verbatim):
``daemon/services/job_queue_service.py::JobQueueService.enqueue`` —
reached as ``manager._job_queue_service.enqueue(agent_id=..., message=...,
source="disk_watchdog", ...)``. It creates a ``JobItem`` (``job_type=
"task"``, ``admission_state=QUEUED``) which the ``JobProcessor``
dispatches — the daemon's own task-dispatch machinery, in-process.
The rule-6 anchor row is written AT the dispatch moment with
``lane_ref = job.job_id``; a dispatch failure voids the anchor.

Target agent by kind (the typed-lane routing):
* ``kind=disk-cleanup``    → ``maintenancer`` (fallback ``ari`` when
  maintenancer is absent from the registry)
* ``kind=worktree-reclaim`` → ``giter``
* ``kind=stage-tree``      → ``giter`` (the stage-tree close leg)

The commission TEXT carries the class-admissibility fence text
VERBATIM (``fences.FENCE_TEXT``) and ENDS with EXACTLY the bare typed
token as the final non-empty line — ``kind=disk-cleanup`` or
``kind=worktree-reclaim`` — nothing after it, no leading whitespace
(the typed-lane token grammar).

THE PER-KIND CONDUCT (URGENT#6, M5) — ``KIND_CONDUCT`` maps a kind to
its conduct:

* ``generic-reclaim`` (disk-cleanup, worktree-reclaim) — the commission
  text is UNCHANGED, byte for byte: the class-admissibility fence text
  VERBATIM plus the bare typed token.
* ``stage-tree-close-gate`` (stage-tree) — the commission is built by
  ``stage_tree_leg.build_stage_tree_commission`` and carries the
  STAGE-TREE class contract instead of the generic reclaim fence text:
  the content-defined class, the 24 h floor (an ADDITIONAL PROTECTION,
  never a removal licence), the S1-S6 close-gate conduct, the verbs, the
  prohibitions, the byte effect and the report-only posture. The generic
  fence text is deliberately NOT spliced in: its 48 h FILE recency floor
  and its general reclaim class are a different contract, and mixing them
  into the stage-tree class would contradict the runbook's own 24 h
  SOURCE-age rule. The typed token contract is identical — the message
  still ENDS with ``kind=stage-tree`` as the final non-empty line.
"""

from __future__ import annotations

import asyncio

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from . import fences as fences_mod
from . import storage
from .alerts import derive_measurement_age
from .config import WatchdogConfig
from .evaluator import (
    KIND_DISK_CLEANUP,
    KIND_STAGE_TREE,
    KIND_WORKTREE_RECLAIM,
    ReclaimVerdict,
)
from .fences import POST_VOID_BACKOFF_S

logger = logging.getLogger(__name__)

#: kind → primary agent (the fallback is resolved live via the registry).
KIND_TARGET_AGENT: dict[str, str] = {
    KIND_DISK_CLEANUP: "maintenancer",
    KIND_WORKTREE_RECLAIM: "giter",
    # URGENT#6, M3b — the STAGE-TREE leg: giter is the worktree-surgery
    # agent (it runs the Stage-Tree Close Gate S1-S6 in the lane).
    KIND_STAGE_TREE: "giter",
}

#: The ANCHOR VOCABULARY the settle credits: exactly the kinds the
#: actuator itself can dispatch (the keys above). An anchor row or a
#: dispatch-ledger lane carrying any other kind is outside this
#: vocabulary and is never credited.
ANCHOR_KINDS: tuple[str, ...] = tuple(KIND_TARGET_AGENT)


def anchor_external_lane(
    engine: Any,
    *,
    kind: str,
    lane_ref: str,
    population: str,
) -> int | None:
    """The AUTHORISED-LANE anchor: write the rule-6 anchor for a lane the
    watchdog did NOT dispatch itself.

    The settle is anchor-gated (``service._check_lane_outcome`` reads
    ``storage.latest_anchor`` and takes the anchor's ``lane_ref``), and
    the watchdog's internal dispatch is the only writer of that row
    (``Fences.record_anchor`` at the actuation reservation). A lane
    dispatched ANY other way — front door, another Ari, a system wake —
    freed real gigabytes that the ledger booked as nothing. This is the
    documented, minimal cure for the writer side: an authorised
    dispatcher calls this ONCE per lane at dispatch time with the REAL
    ``lane_ref`` (the job id) and the anchor row lands with the same
    shape, stamps and table the internal dispatch writes.

    Contract (all fail-closed — a refusal returns None and writes
    NOTHING, never a partial row):

    * ``kind`` MUST be in the actuation vocabulary (``ANCHOR_KINDS`` —
      the kinds the actuator itself can dispatch). An unknown kind is
      outside the credited vocabulary.
    * ``lane_ref`` MUST be the lane's real job id (non-empty).
    * ``population`` MUST be the rule-6 population the watchdog reads,
      ``host:<mount>`` (``Fences.population()``; the fenced unit is the
      FILESYSTEM). A row on a different population is invisible to the
      settle — that would be an anchor that claims nothing.

    Semantics carried over from the internal path, unchanged:

    * the row CLAIMS the 24 h rule-6 window (a later watchdog dispatch
      for the same population is barred — ``Fences.check_lane_window``);
    * if the dispatch then FAILS to land, void it —
      ``storage.void_anchor(engine, anchor_id)`` — so no live anchor
      survives a failed dispatch;
    * the reservation-then-stamp alternative (empty ``lane_ref`` before
      an awaited enqueue, the real one after) is the internal pattern:
      ``Fences.record_anchor`` + ``Fences.update_anchor`` /
      ``storage.update_anchor_lane_ref``. For a dispatch with no await
      in between, this single insert is the whole contract.

    The second discoverability path needs NO row at all: a lane whose
    commission's final line is ``kind=<token>`` (the frozen grammar) is
    found by the settle's dispatch-ledger fallback
    (``storage.latest_dispatch_ledger_anchor``) when no anchor row
    exists. Runbook: ``docs/runbooks/disk-watchdog-lane-settle.md``.

    Returns the anchor row id, or None on a refused write.
    """
    if kind not in ANCHOR_KINDS:
        logger.warning(
            "[disk-watchdog] external lane anchor REFUSED (kind=%s is "
            "outside the actuation vocabulary %s) — nothing written",
            kind,
            list(ANCHOR_KINDS),
        )
        return None
    ref = str(lane_ref or "").strip()
    if not ref:
        logger.warning(
            "[disk-watchdog] external lane anchor REFUSED (empty "
            "lane_ref) — nothing written",
        )
        return None
    pop = str(population or "").strip()
    if not pop:
        logger.warning(
            "[disk-watchdog] external lane anchor REFUSED (empty "
            "population; the watchdog reads host:<mount>) — nothing "
            "written",
        )
        return None
    from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor

    row = DiskWatchdogLaneAnchor(
        kind=kind,
        population=pop,
        dispatched_at=storage.now_iso(),
        lane_ref=ref,
    )
    return storage.insert_anchor(engine, row)


def _no_authorisation(*_args: Any, **_kwargs: Any) -> bool:
    """Fail-closed stand-in when the evaluator lacks the token API.

    A verifier/consumer that cannot BIND (kind, population) can never
    authorise — K4(a) fail-closed (fix-round 1 binding semantics).
    """
    return False

#: kind → fallback agent when the primary is not registered.
KIND_FALLBACK_AGENT: dict[str, str] = {
    KIND_DISK_CLEANUP: "ari",
    KIND_WORKTREE_RECLAIM: "ari",
    # URGENT#6, M3b — the stage-tree fallback is ari (the existing
    # shape): the substitution is ANNOUNCED, never silent.
    KIND_STAGE_TREE: "ari",
}

#: Job priority for reclaim lanes (2 = near-front; a breach is urgent
#: but must not starve interactive work at priority 1).
LANE_PRIORITY = 2

#: URGENT#6, M5 — THE PER-KIND CONDUCT. The kind → its commission conduct.
#:
#: * ``generic-reclaim`` — the historical text: the class-admissibility
#:   fence text VERBATIM + the bare typed token. UNCHANGED, byte for byte.
#: * ``stage-tree-close-gate`` — the stage-tree leg's own commission (the
#:   content-defined class + the 24 h floor + the S1-S6 conduct + the verbs
#:   + the prohibitions + the byte effect + the report-only posture).
#:
#: A kind with NO entry falls back to ``generic-reclaim`` (fail-safe: an
#: unknown kind never loses the binding fence text).
KIND_CONDUCT: dict[str, str] = {
    KIND_DISK_CLEANUP: "generic-reclaim",
    KIND_WORKTREE_RECLAIM: "generic-reclaim",
    KIND_STAGE_TREE: "stage-tree-close-gate",
}

#: The conduct name of the stage-tree leg.
CONDUCT_STAGE_TREE = "stage-tree-close-gate"
CONDUCT_GENERIC = "generic-reclaim"

#: G4 — the OPERATOR dry-run seam (env + restart only, NEVER an
#: agent-callable off-switch): suppresses the enqueue but still alerts.
DRY_RUN_ENV = "ENSEMBLE_DISK_WATCHDOG_DRY_RUN"

#: I3 — the fallback announce must never strand a reservation: bounded.
ANNOUNCE_TIMEOUT_S = 10.0

_TRUTHY = {"1", "true", "yes", "on"}


def _truthy_env(name: str) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return False
    return raw.strip().lower() in _TRUTHY


def _now_epoch() -> float:
    """The wall-clock now (module level so a test can freeze it)."""
    return time.time()


def _reading_age_fragment(verdict: Any, *, cfg: Any = None) -> str:
    """The reading's AGE fragment — the age travels WITH the reading.

    A measurement's AGE IS PART OF THE FACT (the house rule): a bare
    ``used_ratio=0.9300`` could be seconds old or hours old, so the
    reader must be told HOW OLD the reading is.  The age is derived AT
    RENDER TIME from the verdict's ABSOLUTE stamp (``sampled_at``) —
    never from a pre-computed age (an age is stale by definition: it
    describes the moment the reading was taken).

    The fragment is the SHARED vocabulary (``.alerts`` — the module that
    owns the measurement language), so every surface says the SAME
    thing about the SAME reading:

    * ``(sampled 37s ago)`` — inside the staleness bound;
    * ``(STALE — sampled 4210s ago)`` — past the bound;
    * ``(STALE — sampled age unknown)`` — the age cannot be derived
      (no stamp / an unparseable stamp / a stamp from the future) or
      the bound itself is unknown — fail-closed: an unknown age NEVER
      reads as current.

    A verdict object that carries NO stamp FIELD at all (a fieldless
    stub) is simply a verdict with an UNKNOWN age: the fragment is the
    loud unknown-age wording — never a bare number, never "current".
    There is NO path that prints a reading without an age beside it.
    """
    fragment, _stale = derive_measurement_age(
        getattr(verdict, "sampled_at", None),
        now_epoch=_now_epoch(),
        cfg=cfg,
    )
    return fragment


def _verdict_measurement(verdict: Any) -> tuple[float | None, int | None]:
    """The verdict's MEASURED fields — carried through, NEVER laundered.

    ``used_ratio`` / ``avail_bytes`` are MEASUREMENTS. A verdict that
    carries none (the evaluator could not read the filesystem) must
    carry that ABSENCE all the way to the operator surface: a 0.0/0
    pair is the SHAPE of a clean reading, never a failed one — so
    ``None`` stays ``None`` and is rendered as an explicit
    no-measurement wording.

    A value that is present but unparseable counts as ABSENT (the
    honest reading of a garbage number is "not measured").
    """
    used_ratio = getattr(verdict, "used_ratio", None)
    if used_ratio is not None:
        try:
            used_ratio = float(used_ratio)
        except (TypeError, ValueError):
            used_ratio = None
    avail_bytes = getattr(verdict, "avail_bytes", None)
    if avail_bytes is not None:
        try:
            avail_bytes = int(avail_bytes)
        except (TypeError, ValueError):
            avail_bytes = None
    return used_ratio, avail_bytes


def _refusal_age_suffix(verdict: Any, *, cfg: Any = None) -> str:
    """The RENDER-TIME age fragment for a REFUSAL that quotes a reading.

    A refusal that embeds ``verdict.reason`` may embed a READING with
    it — the no-breach reason carries the true ratio and the avail
    bytes.  A bare ``true ratio 0.6609`` reads as CURRENT, and it is
    not: a reader of the refusal must see HOW OLD the reading is.  So
    the refusal carries the age, derived AT RENDER TIME from the
    verdict's ABSOLUTE stamp (``sampled_at``) through the PUBLIC
    vocabulary helper (``alerts.derive_measurement_age`` — the same
    wording every other surface uses), NEVER from a pre-computed age
    (an age is stale by definition).

    A verdict with NO MEASUREMENT keeps the loud not-measured wording:
    there is no reading to age, so no age fragment rides the refusal (a
    "sampled Ns ago" beside a blind verdict would be a lie, and a bare
    number would be worse).
    """
    used_ratio, avail_bytes = _verdict_measurement(verdict)
    if used_ratio is None and avail_bytes is None:
        return ""
    fragment = _reading_age_fragment(verdict, cfg=cfg)
    return f" {fragment}" if fragment else ""


@dataclass(frozen=True)
class DispatchResult:
    """The dispatch receipt (never raises past this shape)."""

    dispatched: bool
    lane_ref: str = ""
    agent_id: str = ""
    refused_reason: str = ""
    anchor_id: int | None = None
    detail: dict = field(default_factory=dict)


class Actuator:
    """The verdict-gated dispatcher (rule 5's authoriser-bound entry)."""

    def __init__(
        self,
        engine: Any,
        config: WatchdogConfig,
        *,
        evaluator: Any,
        fences: Any,
        job_queue_service_provider: Callable[[], Any] | None = None,
        agent_exists: Callable[[str], bool] | None = None,
        alert_emitter: Callable[..., Any] | None = None,
        task_tracker: Callable[[Any], None] | None = None,
        queue_paused_probe: Callable[[], bool] | None = None,
        skill_repo_provider: Callable[[], Any] | None = None,
        skill_bank_repo_provider: Callable[[], Any] | None = None,
        project_repo_provider: Callable[[], Any] | None = None,
        skill_head_checker: Any = None,
        stage_tree_census_provider: Callable[[], Any] | None = None,
        skill_head_guard_required: bool = True,
    ) -> None:
        self._engine = engine
        self._config = config
        self._evaluator = evaluator
        self._fences = fences
        self._job_queue_service_provider = job_queue_service_provider
        self._agent_exists = agent_exists
        # ND-2: the DISPATCHED receipt emitter for a lane that landed while
        # its dispatch was cancelled (rule 5 — never unannounced).
        self._alert_emitter = alert_emitter
        # D4: registers settlement-spawned tasks with the service's drain
        # tracker (a further cancel cannot strand a stamped lane's receipt).
        self._task_tracker = task_tracker
        # G4: a PAUSED job queue must not consume a rule-6 window — the
        # probe is consulted BEFORE any burn/reservation (a raising probe
        # is treated as PAUSED — fail-closed).
        self._queue_paused_probe = queue_paused_probe
        self._skill_repo_provider = skill_repo_provider
        self._skill_bank_repo_provider = skill_bank_repo_provider
        self._project_repo_provider = project_repo_provider
        self.skill_head_checker = skill_head_checker
        self._skill_head_checker = skill_head_checker
        self._stage_tree_census_provider = stage_tree_census_provider
        # House brake: env default ON; absent/empty/invalid => ON (fail-closed).
        try:
            env_raw = os.environ.get("ENSEMBLE_SKILL_HEAD_GUARD_REQUIRED")
            if env_raw is None:
                env_on = True
            else:
                raw = env_raw.strip().lower()
                if not raw:
                    env_on = True
                else:
                    env_on = raw not in {"0", "false", "no", "off"}
        except Exception:  # noqa: BLE001 — fail-closed: treat an unparseable env value as ON
            env_on = True
        self._skill_head_guard_required = bool(skill_head_guard_required) and env_on
        # C1 (fix-round 2): the IN-PROCESS reservation lock. The rule-6
        # read (``pre_dispatch``) and the anchor RESERVATION must be one
        # atomic step, otherwise two concurrent ticks can both read
        # "window clear" and both dispatch. K4(a) makes this daemon the
        # ONLY authoriser, so the process is the uniqueness domain — the
        # reservation row (written with an empty lane_ref BEFORE the
        # enqueue await) then carries the window for every later reader.
        # Non-blocking: a second concurrent dispatch refuses outright.
        self._dispatch_lock = threading.Lock()

    # ── the commission text ─────────────────────────────────────────────

    def build_commission(
        self, verdict: ReclaimVerdict, kind: str, *, reason: str = ""
    ) -> str:
        """Build the reclaim commission.

        The class-admissibility fence text rides VERBATIM and the
        message ENDS with EXACTLY the bare typed token as the final
        non-empty line (the grammar ``^kind=[a-z][a-z-]*$`` full
        match, no leading whitespace, nothing after it).

        THE PER-KIND CONDUCT (URGENT#6, M5): the ``stage-tree`` kind is
        built by the stage-tree leg (``stage_tree_leg``) and carries
        that lane's own class contract; every OTHER kind keeps the
        historical text BYTE FOR BYTE.
        """
        conduct = KIND_CONDUCT.get(kind, CONDUCT_GENERIC)
        if conduct == CONDUCT_STAGE_TREE:
            return self._build_stage_tree_commission(verdict, reason=reason)
        used_ratio, avail_bytes = _verdict_measurement(verdict)
        raw_avail = getattr(verdict, "avail_bytes", None)
        if used_ratio is None or avail_bytes is None:
            # NO MEASUREMENT: the verdict carries no reading (the
            # evaluator could not read the filesystem). It says so
            # EXPLICITLY — it NEVER prints "used_ratio=0.0000" nor
            # "avail_bytes=0" (a 0.0/0 pair is the SHAPE of a clean
            # reading, never a failed one).
            ratio_text = (
                "not-measured" if used_ratio is None else f"{used_ratio:.4f}"
            )
            avail_text = (
                "not-measured" if avail_bytes is None else f"{raw_avail}"
            )
        else:
            # The MEASURED rendering is the historical one, byte for byte.
            ratio_text = f"{used_ratio:.4f}"
            avail_text = f"{raw_avail}"
        # THE AGE RIDES THE READING: a measured line says HOW OLD the
        # reading is (derived at render time from the verdict's ABSOLUTE
        # stamp) — a bare ratio could be seconds old or hours old.  A
        # verdict with NO stamp renders the loud unknown-age wording
        # (never a bare number, never "current").  A verdict with NO
        # MEASUREMENT prints no number at all, so there is no reading to
        # age (the alerter's no-measurement line precedent) — its
        # "not-measured" wording already says so loudly.
        age_suffix = ""
        if used_ratio is not None or avail_bytes is not None:
            age_fragment = _reading_age_fragment(verdict, cfg=self._config)
            if age_fragment:
                age_suffix = f" {age_fragment}"
        header = (
            f"DISK RECLAIM LANE — {kind}\n"
            f"Population: {self._fences.population()}\n"
            f"Observed: used_ratio={ratio_text} "
            f"(cap {verdict.cap_ratio:.4f}), "
            f"avail_bytes={avail_text} "
            f"(caution {verdict.caution_bytes}B){age_suffix}, "
            f"sustain window {verdict.sustain_s}s "
            f"{self._observed_tail(verdict)}.\n"
        )
        if reason:
            header += f"Trigger context: {reason}\n"
        body = (
            "Investigate and reclaim disk space on the fenced population "
            "above. Honor every class-admissibility line below; report "
            "what you reclaimed and what you refused.\n\n"
        )
        # The fence text VERBATIM, then the bare token as the FINAL
        # non-empty line — nothing after it.
        return f"{header}\n{body}{fences_mod.FENCE_TEXT}\nkind={kind}"

    def _build_stage_tree_commission(
        self, verdict: ReclaimVerdict, *, reason: str = ""
    ) -> str:
        """The STAGE-TREE commission — the leg's own briefing.

        The census is read here (never raises): an unreadable census
        yields an EMPTY class list, which the commission states as such
        (an empty list is a fact, never a silent one).
        """
        from .stage_tree_leg import build_stage_tree_commission

        census = self._cached_stage_tree_census()
        return build_stage_tree_commission(
            census,
            population=self._fences.population(),
            reason=reason,
            observed=self._observed_tail(verdict),
        )

    def _observed_tail(self, verdict: ReclaimVerdict) -> str:
        """The commission's OBSERVED parenthetical — HONEST per leg.

        The breach legs really did satisfy the two-sample rule. The
        WORK-DUE leg (M3b) did NOT: it was authorised by a MEASURED
        work-due fact (aged stage trees), not by a disk breach — so it
        says exactly that instead of claiming a satisfied two-sample
        rule.
        """
        authorised_by = str(getattr(verdict, "authorised_by", "") or "")
        if authorised_by == "work-due" or getattr(verdict, "work_due", False):
            return "(work due — aged stage tree(s); no disk breach)"
        used_ratio, avail_bytes = _verdict_measurement(verdict)
        if used_ratio is None or avail_bytes is None:
            # NO MEASUREMENT: the two-sample rule could NOT have been
            # evaluated (the evaluator could not read the filesystem).
            # Claiming it was satisfied would be a lie on the very
            # surface that reports the failed reading.
            return "(no measurement — the two-sample rule was not evaluated)"
        return "(two-sample rule satisfied)"

    def resolve_agent(self, kind: str) -> str | None:
        """Target agent by kind (kept for callers that need only the id)."""
        agent_id, _fallback_used = self.resolve_agent_with_fallback(kind)
        return agent_id

    def resolve_agent_with_fallback(
        self, kind: str
    ) -> tuple[str | None, bool]:
        """G3: target by kind — REGISTRY-VERIFIED and fallback-safe.

        Returns ``(agent_id, fallback_used)``. A target that is not a
        REGISTERED agent (``registry.get`` — the meta.json-discovered set
        the job processor itself resolves through) is NEVER dispatched
        to: the primary falls back to the configured fallback agent and
        the caller ALERTS the substitution (never silent). When NEITHER
        resolves, ``(None, ..)`` — the dispatch refuses loudly BEFORE the
        token burn / anchor reservation (rule 6 stays untouched).

        HONEST HISTORY (I3): the PRE-G3 resolver returned a target it
        never verified (the both-missing path returned the primary
        unchecked). And the incident's start failure is NOT a
        ``NotFoundError`` — no such class exists in the tree; the agent
        resolution failure is ``ValueError("Agent not found: …")`` at
        ``daemon/services/instance_lifecycle.py:1966`` (a start failure
        may also be MCP/tool/team wiring). This probe makes "resolution
        passes ⇒ the agent is a discovered row" hold by construction.
        """
        primary = KIND_TARGET_AGENT.get(kind)
        fallback = KIND_FALLBACK_AGENT.get(kind, "ari")
        registered = self._registered_probe()
        if primary and (registered is None or registered(primary)):
            return primary, False
        if registered is None:
            # No registry at all: nothing to verify against. Prefer the
            # primary (the enqueue path fails loudly); when only the
            # FALLBACK is returned, that IS a substitution — SAY it.
            if primary:
                return primary, False
            return fallback, True
        if registered(fallback):
            return fallback, True
        return None, False

    def _run_skill_head_guard(self, kind: str) -> Any:
        """Run the READ-ONLY skill-head guard for ``kind``.

        Returns a verdict object on EVERY path. A None/error/exception maps
        to a REFUSING verdict (``SKILL_HEAD_UNKNOWN``) — never a silent
        proceed. ``None`` is returned ONLY as an absolute last resort when
        the skill-head guard module itself cannot be imported (in which
        case the dispatch layer treats ``None`` as refusing too).
        """
        # Helper: build a refusing verdict when the skill_head_guard module
        # is importable; otherwise None (dispatch treats None as refusing).
        def _refusing(reason: str) -> Any:
            try:
                from .skill_head_guard import (
                    KIND_LANE_SKILL,
                    SKILL_HEAD_UNKNOWN,
                    SkillHeadVerdict,
                )

                return SkillHeadVerdict(
                    verdict=SKILL_HEAD_UNKNOWN,
                    skill_name=KIND_LANE_SKILL.get(kind, ""),
                    reason=reason,
                )
            except Exception:  # noqa: BLE001
                return None

        # Explicit checker (tests / operators) wins.
        checker = getattr(self, "skill_head_checker", None)
        if checker is None:
            checker = getattr(self, "_skill_head_checker", None)
        if callable(checker):
            try:
                result = checker(kind)
            except Exception:  # noqa: BLE001 — fail-closed
                return _refusing("skill-head checker raised")
            if result is None:
                return _refusing("skill-head checker returned None")
            return result

        # Only mapped kinds are checked; an unmapped kind has nothing to
        # check, so it is OK (never a silent None that could be misread).
        try:
            from .skill_head_guard import KIND_LANE_SKILL, OK, SkillHeadVerdict
        except Exception:  # noqa: BLE001
            return _refusing("skill-head guard module unavailable")
        if kind not in KIND_LANE_SKILL:
            return SkillHeadVerdict(
                verdict=OK,
                skill_name="",
                reason="no skill to check for this kind",
            )

        # Resolve a checker function from the module.
        try:
            import daemon.services.disk_watchdog.skill_head_guard as _shg
        except Exception:  # noqa: BLE001
            return _refusing("skill-head guard module import failed")
        fn = None
        for _name in (
            "check_skill_head",
            "guard_skill_head",
            "evaluate_skill_head",
            "evaluate",
            "guard",
            "check",
            "run",
            "run_guard",
            "skill_head_guard",
        ):
            cand = getattr(_shg, _name, None)
            if callable(cand):
                fn = cand
                break
        if fn is None:
            return _refusing("no skill-head checker function available")

        # Build repos (fail-closed on any failure).
        skill_repo = None
        bank_repo = None
        project_repo = None
        try:
            if self._skill_repo_provider is not None:
                skill_repo = self._skill_repo_provider()
            else:
                from daemon.repositories.skill.repository import (
                    SkillRepository,
                )

                skill_repo = SkillRepository(self._engine)
            if self._skill_bank_repo_provider is not None:
                bank_repo = self._skill_bank_repo_provider()
            else:
                from daemon.repositories.skill.skill_bank_repository import (
                    SkillBankRepository,
                )

                bank_repo = SkillBankRepository(self._engine)
            if self._project_repo_provider is not None:
                project_repo = self._project_repo_provider()
            else:
                from daemon.repositories.project.repository import (
                    SQLModelProjectRepository,
                )

                project_repo = SQLModelProjectRepository(self._engine)
        except Exception:  # noqa: BLE001
            logger.exception("skill-head repo build failed")
            if getattr(self, "_skill_head_guard_required", True):
                return _refusing("skill-head repo build failed")
            # Environment without the skill system (or opt-out): skip.
            try:
                from .skill_head_guard import OK, SkillHeadVerdict

                return SkillHeadVerdict(
                    verdict=OK,
                    skill_name="",
                    reason="skill system unavailable",
                )
            except Exception:  # noqa: BLE001
                return None

        # Resolve the default project scope.
        project_id = None
        try:
            from daemon import constants as _constants

            pid = getattr(_constants, "SYSTEM_DEFAULT_PROJECT_ID", None)
            getter = getattr(project_repo, "get", None)
            if pid and callable(getter):
                proj = getter(pid)
                if proj is not None:
                    project_id = getattr(proj, "project_id", None) or pid
            if project_id is None:
                by_name = getattr(project_repo, "get_by_name", None)
                default_name = getattr(
                    _constants, "SYSTEM_DEFAULT_PROJECT_NAME", "__system_default__"
                )
                if callable(by_name):
                    proj = by_name(default_name)
                    if proj is not None:
                        project_id = getattr(proj, "project_id", None)
        except Exception:  # noqa: BLE001
            project_id = None

        if project_id is None:
            if getattr(self, "_skill_head_guard_required", True):
                return _refusing("no resolvable project scope")
            # Default (no explicit provider) or opt-out: environment without
            # a resolvable project scope skips (never a refusal).
            try:
                from .skill_head_guard import OK, SkillHeadVerdict

                return SkillHeadVerdict(
                    verdict=OK,
                    skill_name="",
                    reason="no resolvable project scope",
                )
            except Exception:  # noqa: BLE001
                return None

        try:
            return fn(
                kind,
                project_id=project_id,
                skill_repo=skill_repo,
                skill_bank_repo=bank_repo,
                agent_id="maintenancer",
            )
        except TypeError:
            try:
                return fn(
                    kind,
                    project_id=project_id,
                    skill_repo=skill_repo,
                    skill_bank_repo=bank_repo,
                )
            except Exception:  # noqa: BLE001
                return _refusing("skill-head guard read failed")
        except Exception:  # noqa: BLE001
            return _refusing("skill-head guard read failed")



    def _cached_stage_tree_census(self) -> Any:
        """Reuse the service's cached stage-tree census (ZERO census calls
        on the dispatch path). Never runs the census itself.
        """
        # Provider supplied by the service (preferred).
        provider = getattr(self, "_stage_tree_census_provider", None)
        if callable(provider):
            try:
                return provider()
            except Exception:  # noqa: BLE001
                return None
        # Direct cache attributes (tests / operators).
        for attr in (
            "_last_stage_tree_census",
            "last_stage_tree_census",
            "_cached_stage_tree_census_value",
        ):
            if hasattr(self, attr):
                val = getattr(self, attr)
                if not callable(val):
                    return val
        # Service handle fallback.
        try:
            from .service import get_disk_watchdog

            svc = get_disk_watchdog()
        except Exception:  # noqa: BLE001
            svc = None
        if svc is not None:
            return getattr(svc, "_last_stage_tree_census", None)
        return None

    def _registered_probe(self):
        """The STRICT registration probe (meta.json-discovered rows)."""
        if self._agent_exists is not None:
            return self._agent_exists
        try:
            from daemon.registry import get_registry

            registry = get_registry()

            def _is_registered(agent_id: str) -> bool:
                # STRICT: a discovered agent row (meta.json), not merely
                # an alias — ``get`` returns AgentMetadata | None.
                return registry.get(agent_id) is not None

            return _is_registered
        except Exception:  # noqa: BLE001 — no registry ⇒ caller's default
            return None

    async def _announce_fallback(
        self,
        agent_id: str,
        kind: str,
        reason: str,
        verdict: Any,
        *,
        primary: str | None = None,
    ) -> None:
        """G3 / rule 5: SAY the fallback substitution, NAMING the primary."""
        logger.warning(
            "[disk-watchdog] dispatch target FELL BACK to %r for kind=%s "
            "(the primary target %r is not a registered agent)",
            agent_id,
            kind,
            primary,
        )
        emitter = self._alert_emitter
        if emitter is None:
            return
        # NO LAUNDERING: a verdict with no measurement carries None
        # through to the alerter (which renders the neutral
        # no-measurement line) — a 0.0/0 pair would read as a CLEAN
        # reading on the operator surface.
        used_ratio, avail_bytes = _verdict_measurement(verdict)
        try:
            await emitter(
                severity="caution",
                text=(
                    "disk watchdog dispatch target FELL BACK to "
                    f"{agent_id} for kind={kind} — the primary "
                    f"{primary!r} is not a registered agent on this "
                    "deployment."
                ),
                payload={
                    "alert_key": ["dispatch_fallback", agent_id],
                    "fallback_agent": agent_id,
                    "primary": primary,
                    "kind": kind,
                    "reason": reason,
                },
                used_ratio=used_ratio,
                avail_bytes=avail_bytes,
                # THE READING'S ABSOLUTE STAMP: the ALERTER derives the
                # age from it at render time (the age travels with the
                # reading — never a bare number that could be hours
                # old).
                sampled_at=getattr(verdict, "sampled_at", None),
            )
        except Exception:  # noqa: BLE001 — the dispatch itself proceeds
            logger.exception(
                "[disk-watchdog] fallback ANNOUNCE failed (agent=%s)", agent_id
            )

    # ── THE AUTHORISED DISPATCH ENTRY (rule 5) ──────────────────────────

    async def dispatch_reclaim_lane(
        self,
        verdict: ReclaimVerdict | None,
        *,
        reason: str = "",
        requester: str = "",
        mode: str = "auto",
    ) -> DispatchResult:
        """Dispatch ONE reclaim lane for an EVALUATOR-MINTED verdict.

        ASYNC (fix-round 2, C1): the job queue's entry point
        ``JobQueueService.enqueue`` is ``async def`` — a synchronous
        caller would enqueue NOTHING (the coroutine is dropped), which
        is the phantom-dispatch defect this signature closes. Callers
        MUST await this coroutine:

        * the tick path awaits it inside ``follow_through`` (the daemon
          loop, or a fresh loop on the sampler thread);
        * the manual path (``run_now``) awaits it inside the same
          ``follow_through``.

        ``mode`` (disk-cleanup-v2 §2) selects the fence set: ``"auto"``
        / ``"auto-critical"`` / ``"timer"`` / ``"manual"``. It is passed
        straight into ``Fences.pre_dispatch(kind, mode=mode)`` — the
        fence layer owns the mode semantics (manual bypasses rule 6 +
        spacing + backoff; auto-critical bypasses rule 6; the one-lane
        census binds in EVERY mode).

        THE ONLY authorisation path. Refuses (never dispatches) when:

        * ``verdict`` is ABSENT;
        * the verdict is NOT AUTHORISED (no sustained cap breach, no
          critical leg, no operator override);
        * the verdict is FORGED (token not in the evaluator's live
          mint set);
        * the verdict is STALE (token past TTL);
        * the fences refuse (rule 6 window / rule 3 census);
        * the host facts are UNRESOLVED (protected set unknown — fail-closed);
        * the host-facts guard is unavailable (import failed — fail-closed);
        * the config is degraded (NEUTRAL — fail-closed);
        * the job service is unavailable.

        A REFUSAL THAT QUOTES A READING QUOTES ITS AGE TOO: the "verdict
        not authorised" and the "config degraded" refusals embed the
        verdict's reason — which may carry a reading — and they append
        that reading's RENDER-TIME age (derived from the verdict's
        ABSOLUTE stamp through the PUBLIC vocabulary helper), so a bare
        number never reaches a human-readable refusal.  A verdict with
        NO measurement keeps the loud not-measured wording (never a bare
        number, never a "current" reading).

        THE ANCHOR PROTOCOL (fix-round 2): the rule-6 anchor is
        RESERVED (empty ``lane_ref``) inside the same critical step as
        the fence read, BEFORE the enqueue await, so a concurrent tick
        can never see a clear window while this dispatch is suspended.
        After the awaited enqueue the reservation is stamped with the
        REAL ``lane_ref = job.job_id``; a PROVABLY failed enqueue VOIDS
        the reservation; an enqueue CANCELLED AFTER ENTRY is UNKNOWN and
        the reservation is LEFT STANDING (D3 — never void a lane that may
        have committed).
        """
        kind = verdict.kind if verdict is not None else ""

        # Host-facts unresolved => fail closed: skip dispatch.
        try:
            # the import is LOCAL and ABSOLUTE on purpose — it re-resolves through sys.modules, so an absent/broken fences module fails closed (a module-level alias would not).
            import daemon.services.disk_watchdog.fences as _fences_mod
            _unresolved, _ = _fences_mod.resolve_host_facts()
            if _unresolved:
                return DispatchResult(
                    dispatched=False,
                    refused_reason=(
                        "refused: host facts unresolved - protected set "
                        "unknown (fail-closed; no destructive reclaim)"
                    ),
                )
        except Exception:  # noqa: BLE001 — fail-closed
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: host-facts guard unavailable (fail-closed)"
                ),
            )

        # G4: the PAUSE gate + the operator DRY-RUN gate — BOTH before any
        # burn/reservation, so neither consumes the rule-6 window.
        if self._queue_paused_probe is not None:
            try:
                paused = bool(self._queue_paused_probe())
            except Exception:  # noqa: BLE001 — a broken probe never lies
                logger.warning(
                    "[disk-watchdog] queue-pause probe FAILED — treating "
                    "the queue as PAUSED (fail-closed)",
                    exc_info=True,
                )
                paused = True
            if paused:
                logger.warning(
                    "[disk-watchdog] dispatch SKIPPED — the job queue is "
                    "PAUSED (no lane enqueued; rule 6 untouched)"
                )
                return DispatchResult(
                    dispatched=False,
                    refused_reason=(
                        "refused: the job queue is PAUSED — watchdog "
                        "dispatch skipped (no lane enqueued; rule 6 "
                        "untouched)"
                    ),
                )
        if _truthy_env(DRY_RUN_ENV):
            logger.warning(
                "[disk-watchdog] DRY-RUN — dispatch suppressed by the "
                "operator env %s (no lane enqueued; rule 6 untouched)",
                DRY_RUN_ENV,
            )
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: DRY-RUN — dispatch suppressed by the operator "
                    "env (no lane enqueued; rule 6 untouched)"
                ),
            )

        # ── 1. the verdict gate (absent / not-sustained / forged / stale) ──
        if verdict is None:
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: no evaluator verdict — THE DAEMON EVALUATOR "
                    "IS THE ONLY AUTHORISER of a reclaim dispatch (K4(a) "
                    "rule 5); the CLI detector is suppress-only"
                ),
            )
        if not verdict.authorised:
            # disk-cleanup-v2: the AUTHORISATION gate is the verdict's own
            # ``authorised`` property — a sustained cap breach, the
            # critical leg, or the manual path's operator override (the
            # evaluator remains the only minter either way). A verdict
            # with none of those (and no live token) never dispatches.
            # The refusal quotes the verdict's reason — which may quote a
            # READING — so it also carries that reading's RENDER-TIME age
            # (never a bare number that could be hours old).
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    f"refused: verdict not authorised ({verdict.reason})"
                    f"{_refusal_age_suffix(verdict, cfg=self._config)} — "
                    "no lane without a sustained/critical breach (or an "
                    "operator override)"
                ),
            )
        if not verdict.config_valid:
            # Same rule for the degraded config: the reason rides along,
            # and so does the age of the reading it quotes.
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: config degraded (NEUTRAL, fail-closed) — "
                    + verdict.reason
                    + _refusal_age_suffix(verdict, cfg=self._config)
                ),
            )
        # BINDING CHECK (fix-round 1): the token authorises ONLY its own
        # (kind, population) — a dataclass replace(kind=...) cannot
        # re-target a minted capability at a different lane family.
        if not getattr(self._evaluator, "verify_token", _no_authorisation)(
            verdict.token,
            kind=verdict.kind,
            population=verdict.population,
        ):
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: verdict token is not a live evaluator mint "
                    "(forged/stale/consumed) — THE DAEMON EVALUATOR IS "
                    "THE ONLY AUTHORISER of a reclaim dispatch"
                ),
            )

        # ── 1.5. skill-head guard (READ-ONLY) — refuses stale / unresolvable
        # bodies BEFORE any token burn / anchor reservation. A refusal here
        # spends NOTHING (no burned token, no anchor row, no spent window).
        _guard_verdict = self._run_skill_head_guard(kind)
        if _guard_verdict is None:
            # Fail-closed: a missing guard verdict refuses (never proceeds).
            try:
                from .skill_head_guard import KIND_LANE_SKILL as _KLS
            except Exception:  # noqa: BLE001
                _KLS = {}
            _sn = _KLS.get(kind, "")
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: SKILL_HEAD_UNKNOWN — skill-head guard "
                    "unavailable (fail-closed)"
                ),
                detail={
                    "skill_head_guard": {
                        "verdict": "SKILL_HEAD_UNKNOWN",
                        "skill_name": _sn,
                    }
                },
            )
        _gv = getattr(_guard_verdict, "verdict", None)
        if _gv is None:
            # Fail-closed: a guard verdict object with NO usable verdict
            # (the `.verdict` attribute MISSING, or explicitly None) is
            # NEVER an OK — an unreadable verdict must REFUSE, never
            # proceed. Same DispatchResult shape as the None-verdict
            # refusal above.
            try:
                from .skill_head_guard import KIND_LANE_SKILL as _KLS
            except Exception:  # noqa: BLE001
                _KLS = {}
            _sn = getattr(_guard_verdict, "skill_name", "") or _KLS.get(
                kind, ""
            )
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: SKILL_HEAD_UNKNOWN — skill-head guard "
                    "returned an object with no usable verdict "
                    f"(type {type(_guard_verdict).__name__})"
                ),
                detail={
                    "skill_head_guard": {
                        "verdict": "SKILL_HEAD_UNKNOWN",
                        "skill_name": _sn,
                    }
                },
            )
        if _gv is not None and _gv != "OK":
            try:
                from .skill_head_guard import KIND_LANE_SKILL as _KLS
            except Exception:  # noqa: BLE001
                _KLS = {}
            _sn = getattr(_guard_verdict, "skill_name", "") or _KLS.get(
                kind, ""
            )
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: " + str(_gv) + " — "
                    + str(getattr(_guard_verdict, "reason", "") or "")
                ),
                detail={
                    "skill_head_guard": {
                        "verdict": _gv,
                        "skill_name": _sn,
                        "loadable_version": getattr(
                            _guard_verdict, "loadable_version", None
                        ),
                        "loadable_source": getattr(
                            _guard_verdict, "loadable_source", ""
                        ),
                        "loadable_skill_id": getattr(
                            _guard_verdict, "loadable_skill_id", None
                        ),
                        "head_version": getattr(
                            _guard_verdict, "head_version", None
                        ),
                        "head_skill_id": getattr(
                            _guard_verdict, "head_skill_id", None
                        ),
                    }
                },
            )

        # ── 2. the ATOMIC critical section (fix-round 2, C1) ──────────────
        # fence read → token burn → anchor RESERVATION, under the
        # in-process dispatch lock. The lock is RELEASED the moment the
        # reservation row exists: from that point the row ITSELF bars a
        # concurrent tick (rule 6 reads it), so the enqueue await never
        # holds the lock.
        if not self._dispatch_lock.acquire(blocking=False):
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: another dispatch is already in flight "
                    "(in-process dispatch lock) — a racing tick cannot "
                    "open a second lane"
                ),
            )
        reserved_anchor_id: int | None = None
        agent_id = ""
        try:
            # ── 2a. the fences (rule 6 then rule 3) ───────────────────────
            # disk-cleanup-v2 §2: the MODE selects the fence set — the
            # fence layer owns the semantics (manual bypasses rule 6 +
            # spacing + backoff; auto-critical bypasses rule 6; the
            # one-lane census binds in EVERY mode).
            decision = self._fences.pre_dispatch(kind, mode=mode)
            if not decision.admissible:
                return DispatchResult(
                    dispatched=False,
                    refused_reason=(
                        "refused by fences: " + decision.reason_text
                    ),
                    detail={"census": decision.census},
                )

            # ── 2b. the target agent ──────────────────────────────────────
            agent_id, fallback_used = self.resolve_agent_with_fallback(kind)
            if not agent_id:
                return DispatchResult(
                    dispatched=False,
                    refused_reason=(
                        f"refused: no target agent resolvable for kind={kind} "
                        "(neither the primary nor the fallback is a "
                        "registered agent) — fail-closed; nothing burned, "
                        "no anchor reserved"
                    ),
                )

            # ── 2c. burn the capability token (ONE-SHOT, after the fences) ──
            # The consume re-verifies atomically: a raced/forged/stale token
            # fails HERE, before any enqueue. After this point the verdict
            # cannot dispatch again (replay-proof).
            if not getattr(self._evaluator, "consume_token", _no_authorisation)(
                verdict.token,
                kind=verdict.kind,
                population=verdict.population,
            ):
                return DispatchResult(
                    dispatched=False,
                    refused_reason=(
                        "refused: capability token could not be burned "
                        "(not a live evaluator mint) — THE DAEMON EVALUATOR "
                        "IS THE ONLY AUTHORISER of a reclaim dispatch"
                    ),
                )

            # ── 2d. RESERVE the rule-6 anchor (BEFORE the await) ──────────
            # The reservation carries an EMPTY lane_ref on purpose: the
            # window is claimed at the same instant the decision is made,
            # so the coroutine suspension below can never expose a clear
            # window to a racing tick. The real lane_ref is stamped after
            # the awaited enqueue. A reservation that cannot be written is
            # FAIL-CLOSED (an unanchored dispatch would let the NEXT tick
            # open a second lane on the same population).
            try:
                reserved_anchor_id = self._fences.record_anchor(kind, "")
            except Exception as exc:  # noqa: BLE001 — fail-closed
                logger.warning(
                    "[disk-watchdog] rule-6 anchor RESERVATION failed "
                    "(%s: %s) — refusing the dispatch (fail-closed: an "
                    "unanchored lane would let a second lane through)",
                    type(exc).__name__,
                    exc,
                )
                return DispatchResult(
                    dispatched=False,
                    refused_reason=(
                        "refused: the rule-6 anchor could not be reserved "
                        f"({type(exc).__name__}: {exc}) — fail-closed, no "
                        "lane without a durable window claim"
                    ),
                )
        finally:
            self._dispatch_lock.release()

        # M13: the docstring promises fail-closed on an unwritable
        # reservation — ``insert_anchor`` can return None, which must NOT
        # let the dispatch proceed with no rule-6 window claim.
        if reserved_anchor_id is None:
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: rule-6 anchor reservation returned no row id "
                    "— fail-closed (no dispatch without a durable window "
                    "claim)"
                ),
            )

        # D1: SETTLEMENT IS DELEGATED to the inner future's done-callback
        # (registered below). The outer handlers compensate ONLY when no
        # enqueue future was ever created — otherwise the callback owns the
        # outcome and a double compensation is forbidden (D2).
        settlement_delegated = False
        try:
            # ── 3. the commission ──────────────────────────────────────────────
            message = self.build_commission(verdict, kind, reason=reason)

            # ── 4. the INTERNAL DISPATCH API ───────────────────────────────────
            job_queue_service = (
                self._job_queue_service_provider()
                if self._job_queue_service_provider is not None
                else self._resolve_job_service()
            )
            if job_queue_service is None:
                if reserved_anchor_id is not None:
                    self._fences.void_anchor(reserved_anchor_id)
                return DispatchResult(
                    dispatched=False,
                    refused_reason=(
                        "refused: job queue service unavailable — dispatch "
                        "not possible (fail-closed; the reservation was voided)"
                    ),
                )
            if fallback_used:
                # G3/I3: the substitution is SAID before the lane exists,
                # BOUNDED — a hung alert must never strand a fresh
                # reservation + burned token (they live behind this await).
                try:
                    await asyncio.wait_for(
                        self._announce_fallback(
                            agent_id,
                            kind,
                            reason,
                            verdict,
                            primary=KIND_TARGET_AGENT.get(kind),
                        ),
                        timeout=ANNOUNCE_TIMEOUT_S,
                    )
                except asyncio.TimeoutError:
                    logger.warning(
                        "[disk-watchdog] fallback ANNOUNCE timed out — "
                        "proceeding (the dispatch is not held hostage by "
                        "an alert)"
                    )

            # D1 — THE TERMINAL SETTLE. ``enqueue`` commits its JobItem in
            # a worker thread (asyncio.to_thread) — cancelling the await does
            # NOT stop that thread, and at shutdown ONE ``_cancel_all_tasks``
            # pass can cancel BOTH the dispatch task and the inner enqueue
            # task while the row has already committed. Settlement therefore
            # runs in a SYNCHRONOUS done-callback on the INNER future —
            # driven by its OWN completion, so the cancellation count stops
            # mattering:
            #   * real job                → stamp the bar + announce (D4);
            #   * real exception          → compensate (void + release) + alert;
            #   * cancelled AFTER entry   → UNKNOWN → FAIL-CLOSED (reservation
            #     LEFT STANDING, token stays burned, CRITICAL alert — D3);
            #   * cancelled WITHOUT entry → provably no job → compensate.
            started = False

            async def _run_enqueue():
                nonlocal started
                started = True
                return await job_queue_service.enqueue(
                    agent_id=agent_id,
                    message=message,
                    source="disk_watchdog",
                    priority=LANE_PRIORITY,
                    metadata={
                        "disk_watchdog": {
                            "kind": kind,
                            "population": self._fences.population(),
                            "used_ratio": verdict.used_ratio,
                            "avail_bytes": verdict.avail_bytes,
                            # THE READING'S ABSOLUTE STAMP: the lane's
                            # reader can say HOW OLD the reading is (an
                            # age is stale by definition — the STAMP is
                            # the fact, the age is derived from it).
                            "sampled_at": getattr(
                                verdict, "sampled_at", None
                            ),
                            "relay": verdict.relay,
                            "requester": requester or "scheduled-fire",
                        }
                    },
                    job_type="task",
                    idempotency_key=(
                        f"disk-watchdog:{reserved_anchor_id}"
                        if reserved_anchor_id is not None
                        else None
                    ),
                )

            dispatch_task = asyncio.current_task()
            enqueue_future = asyncio.ensure_future(_run_enqueue())
            settlement = {"settled": False, "compensated": False}

            def _on_enqueue_done(fut: Any) -> None:
                self._settle_dispatch_by_outcome(
                    fut,
                    anchor_id=reserved_anchor_id,
                    verdict=verdict,
                    entered=started,
                    settlement=settlement,
                    agent_id=agent_id,
                    kind=kind,
                    reason=reason,
                    requester=requester,
                    # NEW-1: announce here ONLY when the dispatch coroutine
                    # was cancelled (nobody else will); a live coroutine's
                    # follow_through owns the receipt.
                    announce=(
                        dispatch_task is None or dispatch_task.cancelled()
                    ),
                )

            enqueue_future.add_done_callback(_on_enqueue_done)
            settlement_delegated = True

            try:
                job = await asyncio.shield(enqueue_future)
            except asyncio.CancelledError:
                # D1: settlement belongs to the done-callback — NEVER
                # compensate here (a further cancel cannot strand the
                # outcome; the callback fires on the future's completion).
                raise
            except Exception as exc:  # noqa: BLE001 — fail-closed, said via alert
                # The done-callback settles (void + release). Apply it
                # idempotently BEFORE returning the refusal (whichever of
                # callback/handler runs first, exactly ONE compensation).
                self._settle_dispatch_by_outcome(
                    enqueue_future,
                    anchor_id=reserved_anchor_id,
                    verdict=verdict,
                    entered=started,
                    settlement=settlement,
                    agent_id=agent_id,
                    kind=kind,
                    reason=reason,
                    requester=requester,
                    announce=False,
                )
                logger.warning(
                    "[disk-watchdog] dispatch failed (%s: %s) — reservation "
                    "voided (fail-closed)",
                    type(exc).__name__,
                    exc,
                )
                return DispatchResult(
                    dispatched=False,
                    refused_reason=(
                        f"refused: dispatch failed ({type(exc).__name__}: {exc}) "
                        "— the reservation was voided, no live anchor was left"
                    ),
                )

            # Settlement is idempotent: apply it before building the receipt
            # (the done-callback may already have run, or runs right after).
            self._settle_dispatch_by_outcome(
                enqueue_future,
                anchor_id=reserved_anchor_id,
                verdict=verdict,
                entered=started,
                settlement=settlement,
                agent_id=agent_id,
                kind=kind,
                reason=reason,
                requester=requester,
                announce=False,
            )
            lane_ref = str(getattr(job, "job_id", "") or "")
            if not lane_ref:
                # Phantom: the settle compensated (void + release).
                return DispatchResult(
                    dispatched=False,
                    refused_reason=(
                        "refused: the enqueued job carried no id — a lane with "
                        "an empty reference is a phantom (fail-closed; the "
                        "reservation was voided)"
                    ),
                )
            return DispatchResult(
                dispatched=True,
                lane_ref=lane_ref,
                agent_id=agent_id,
                anchor_id=reserved_anchor_id,
                detail={"census": decision.census},
            )

        except asyncio.CancelledError:
            # D1: when the enqueue future exists its done-callback OWNS
            # settlement — never compensate here (that IS the defect: one
            # cancel-all pass voided a landed lane's anchor). The
            # cancellation is never swallowed.
            if not settlement_delegated:
                self._compensate_cancelled_dispatch(reserved_anchor_id, verdict)
            raise
        except BaseException:
            # Any other BaseException: the same delegation rule; the
            # original is never swallowed.
            if not settlement_delegated:
                self._compensate_cancelled_dispatch(reserved_anchor_id, verdict)
            raise

    def _compensate_cancelled_dispatch(self, reserved_anchor_id, verdict) -> None:
        """B1/R1: undo a reservation + a burned token when the dispatch
        is CANCELLED (or otherwise aborted) after the atomic section but
        BEFORE a lane exists.

        ``asyncio.CancelledError`` is a ``BaseException`` — the enqueue's
        ``except Exception`` never saw it, so pre-fix the anchor survived
        with ``lane_ref=''`` (rule 6 barred the population for 24 h) and
        the one-shot token stayed burned. Both are compensated here; the
        caller RE-RAISES (a cancellation is never swallowed).
        """
        if reserved_anchor_id is not None:
            try:
                self._fences.void_anchor(reserved_anchor_id)
            except Exception:  # noqa: BLE001 — best-effort, logged LOUD
                logger.exception(
                    "[disk-watchdog] cancellation compensation: anchor "
                    "VOID failed — a reservation may survive (inspect "
                    "disk_watchdog_lane_anchor id=%s)",
                    reserved_anchor_id,
                )
        release = getattr(self._evaluator, "release_token", None)
        if callable(release) and getattr(verdict, "token", ""):
            try:
                release(
                    verdict.token,
                    kind=verdict.kind,
                    population=verdict.population,
                )
            except Exception:  # noqa: BLE001 — never mask the cancellation
                logger.exception(
                    "[disk-watchdog] cancellation compensation: token "
                    "RELEASE failed"
                )

    def _apply_post_void_backoff(self) -> None:
        """C3 review: the post-void backoff on the DISPATCH-FAILURE path.

        The dispatch-FAILURE settle (``fut.exception()`` / phantom lane)
        voided the anchor and re-armed the token with NO backoff — so a
        degraded queue re-dispatched EVERY tick (~60 s, 10 s floor), each
        attempt reserving a FRESH anchor whose id defeat the settle-alert
        dedupe. This writes the SAME K2 backoff row the service's
        lane-outcome path writes (``service._check_lane_outcome`` →
        ``storage.set_backoff``, ``POST_VOID_BACKOFF_S``) — one store,
        one semantics: ``Fences.pre_dispatch`` (``_backoff_reason``)
        refuses retries for the window. Best-effort: a failed write is
        logged LOUD and the alert still fires (the K2 posture — a lost
        backoff only re-admits the storm, never a wrong dispatch).

        NOT written on the cancel-BEFORE-entry compensation (a provably
        jobless dispatch is a CLEAN retry — the documented intent) nor on
        the reserved-UNKNOWN outcome (the standing reservation already
        bars rule 6).
        """
        try:
            population = self._fences.population()
        except Exception:  # noqa: BLE001 — best-effort, logged LOUD
            logger.exception(
                "[disk-watchdog] post-void backoff: population read "
                "FAILED — no backoff row written"
            )
            return
        try:
            storage.set_backoff(
                self._engine,
                population,
                (
                    datetime.now(timezone.utc)
                    + timedelta(seconds=POST_VOID_BACKOFF_S)
                ).isoformat(),
            )
        except Exception:  # noqa: BLE001 — the alert still fires
            logger.exception(
                "[disk-watchdog] post-void backoff write FAILED — a "
                "failing dispatch may re-dispatch each tick"
            )

    def _settle_dispatch_by_outcome(
        self,
        fut: Any,
        *,
        anchor_id: int | None,
        verdict: Any,
        entered: bool,
        settlement: dict,
        agent_id: str,
        kind: str,
        reason: str,
        requester: str | None,
        announce: bool = True,
    ) -> None:
        """D1/D2/D3/D4 — THE settlement: a SYNCHRONOUS done-callback on
        the INNER enqueue future, driven by its OWN completion.

        Idempotent per reservation (the ``settlement`` ledger): at most ONE
        void + ONE release, NEVER a double compensation (D2 — a second
        ``void_anchor(old_id)`` could delete a DIFFERENT, newly-reserved
        anchor on SQLite rowid reuse).
        """
        if settlement.get("settled"):
            return
        settlement["settled"] = True
        try:
            if fut.cancelled():
                if entered:
                    # D1/D3: the enqueue coroutine ENTERED — the to_thread
                    # worker may have committed the row. UNKNOWN is never
                    # "no job": FAIL-CLOSED — leave the reservation standing
                    # (rule 6 stays barred) and the token burned.
                    logger.error(
                        "[disk-watchdog] dispatch outcome UNKNOWN — the inner "
                        "enqueue was cancelled AFTER entry (anchor id=%s may "
                        "correspond to a COMMITTED job); the reservation is "
                        "LEFT STANDING (rule 6 barred) and the token stays "
                        "burned; MANUAL VERIFICATION REQUIRED",
                        anchor_id,
                    )
                    self._emit_settle_alert(
                        severity="critical",
                        text=(
                            "disk watchdog dispatch outcome UNKNOWN — the "
                            "enqueue was cancelled after entry; anchor "
                            f"{anchor_id} may correspond to a COMMITTED job. "
                            "The anchor is left RESERVED (the 24 h bar "
                            "stands) and the token stays burned; MANUAL "
                            "VERIFICATION REQUIRED."
                        ),
                        payload={
                            "anchor_id": anchor_id,
                            "started": True,
                            "action": "reserved-unknown",
                        },
                    )
                    return
                self._compensate_and_alert(
                    anchor_id,
                    verdict,
                    settlement,
                    text=(
                        "disk watchdog dispatch cancelled BEFORE the enqueue "
                        f"entered — no job exists; anchor {anchor_id} voided "
                        "and the token re-armed for a clean retry."
                    ),
                    payload={
                        "anchor_id": anchor_id,
                        "started": False,
                        "action": "compensated",
                    },
                )
                return
            exc = fut.exception()
            if exc is not None:
                logger.warning(
                    "[disk-watchdog] dispatch failed (%s: %s) — reservation "
                    "voided",
                    type(exc).__name__,
                    exc,
                )
                self._compensate_and_alert(
                    anchor_id,
                    verdict,
                    settlement,
                    text=(
                        "disk watchdog dispatch FAILED "
                        f"({type(exc).__name__}: {exc}) — anchor {anchor_id} "
                        "voided, the token re-armed and a retry is refused "
                        f"for {POST_VOID_BACKOFF_S}s (post-void backoff)."
                    ),
                    payload={
                        "anchor_id": anchor_id,
                        "error": f"{type(exc).__name__}: {exc}",
                        "error_class": type(exc).__name__,
                        "action": "compensated",
                    },
                )
                # C3 review: the failure void alone let the NEXT tick
                # re-dispatch immediately (a degraded queue re-dispatched
                # every tick). Write the SAME K2 backoff the lane-outcome
                # path writes so pre_dispatch refuses retries for the
                # window.
                self._apply_post_void_backoff()
                return
            job = fut.result()
            lane_ref = str(getattr(job, "job_id", "") or "")
            if not lane_ref:
                logger.warning(
                    "[disk-watchdog] enqueue returned a job with NO id — a "
                    "PHANTOM lane; compensating"
                )
                self._compensate_and_alert(
                    anchor_id,
                    verdict,
                    settlement,
                    text=(
                        "disk watchdog dispatch returned an id-less job "
                        f"(phantom) — anchor {anchor_id} voided, the token "
                        f"re-armed and a retry is refused for "
                        f"{POST_VOID_BACKOFF_S}s (post-void backoff)."
                    ),
                    payload={
                        "anchor_id": anchor_id,
                        "error_class": "id-less-job",
                        "action": "compensated",
                    },
                )
                self._apply_post_void_backoff()
                return
            # A REAL lane: claim the bar, then ANNOUNCE (D4 — tracked task).
            if anchor_id is not None:
                try:
                    self._fences.stamp_anchor(anchor_id, lane_ref)
                except Exception:  # noqa: BLE001 — the lane IS real
                    logger.exception(
                        "[disk-watchdog] settle STAMP failed — the lane "
                        "landed but its anchor is unstamped; inspect "
                        "disk_watchdog_lane_anchor id=%s",
                        anchor_id,
                    )
            if announce:
                # NEW-1: ONLY the cancellation path announces here — on a
                # normal dispatch ``follow_through`` emits the (same-keyed)
                # receipt, so a lane is announced EXACTLY ONCE.
                self._spawn_announce(
                    job,
                    verdict,
                    kind=kind,
                    reason=reason,
                    agent_id=agent_id,
                    requester=requester,
                )
        except Exception:  # noqa: BLE001 — a callback must never raise
            logger.exception(
                "[disk-watchdog] dispatch SETTLEMENT failed (anchor id=%s)",
                anchor_id,
            )

    def _compensate_and_alert(
        self,
        anchor_id: int | None,
        verdict: Any,
        settlement: dict,
        *,
        text: str,
        payload: dict,
    ) -> None:
        """D2: at most ONE void + ONE release per reservation, then SAY it."""
        if settlement.get("compensated"):
            return
        settlement["compensated"] = True
        self._compensate_cancelled_dispatch(anchor_id, verdict)
        self._emit_settle_alert(severity="caution", text=text, payload=payload)

    def _emit_settle_alert(
        self, *, severity: str, text: str, payload: dict
    ) -> None:
        """D3: SAY every settle outcome (a callback cannot await — the
        emitter runs on a TRACKED task)."""
        emitter = self._alert_emitter
        if emitter is None:
            logger.warning(
                "[disk-watchdog] %s (no alert emitter wired)", text
            )
            return
        # I3: settle alerts must NOT share one ("dispatched_lane", "")
        # slot under the 30-min dedupe — key by (action, error_class,
        # population). C3 review: the key was (action, ANCHOR) — but a
        # persistently failing dispatch reserves a FRESH anchor every
        # attempt, so the key never repeated and ``_alert_once`` could
        # not dedupe the storm (~1-2 CRITICAL alerts per tick). The
        # failure CLASS is the stable per-outcome discriminator (one slot
        # per action × class × population — different outcomes still
        # never share); the anchor id stays in the payload/text for
        # forensics.
        try:
            population = str(self._fences.population())
        except Exception:  # noqa: BLE001 — the key must build
            population = "unknown-population"
        emit_payload = dict(payload)
        emit_payload.setdefault(
            "alert_key",
            [
                "settle",
                str(payload.get("action", "unknown")),
                str(payload.get("error_class", "na")),
                population,
            ],
        )
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # loop gone — the log stands
            logger.error("[disk-watchdog] %s", text)
            return
        try:
            task = loop.create_task(
                emitter(severity=severity, text=text, payload=emit_payload)
            )
        except Exception:  # noqa: BLE001 — scheduling is best-effort
            logger.exception("[disk-watchdog] settle-alert scheduling failed")
            return
        self._track_spawned_task(task)

    def _spawn_announce(
        self,
        job: Any,
        verdict: Any,
        *,
        kind: str,
        reason: str,
        agent_id: str,
        requester: str | None,
    ) -> None:
        """D4: the DISPATCHED announce runs on a TRACKED task — a further
        cancellation cannot leave a stamped lane unannounced (disarm
        drains it)."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            logger.error(
                "[disk-watchdog] dispatched lane NOT announced (no running "
                "loop): lane_ref=%s",
                getattr(job, "job_id", "?"),
            )
            return
        try:
            task = loop.create_task(
                self._announce_dispatched(
                    job,
                    verdict,
                    kind=kind,
                    reason=reason,
                    agent_id=agent_id,
                    requester=requester,
                )
            )
        except Exception:  # noqa: BLE001
            logger.exception(
                "[disk-watchdog] dispatched-lane announce scheduling failed"
            )
            return
        self._track_spawned_task(task)

    def _track_spawned_task(self, task: Any) -> None:
        """D4: register a spawned task with the service's drain tracker."""
        if self._task_tracker is not None:
            try:
                self._task_tracker(task)
                return
            except Exception:  # noqa: BLE001
                logger.exception(
                    "[disk-watchdog] task tracking failed — the task runs "
                    "untracked"
                )
        task.add_done_callback(
            lambda t: t.exception() if not t.cancelled() else None
        )

    async def _announce_dispatched(
        self,
        job: Any,
        verdict: ReclaimVerdict,
        *,
        kind: str,
        reason: str,
        agent_id: str,
        requester: str | None,
    ) -> None:
        """ND-2 / rule 5: the DISPATCHED receipt for a lane that LANDED
        while its dispatch was being cancelled.

        ``follow_through``'s own receipt never runs in that case (the
        cancellation propagates), so THIS is the only announcement — a
        real lane is never unannounced.
        """
        lane_ref = str(getattr(job, "job_id", "") or "")
        severity = (
            "critical" if getattr(verdict, "relay", False) else "caution"
        )
        text = (
            "disk watchdog sustained breach — reclaim lane DISPATCHED "
            f"(settled by outcome after cancellation): kind={kind} "
            f"agent={agent_id} lane_ref={lane_ref}"
        )
        emitter = self._alert_emitter
        if emitter is None:
            logger.warning(
                "[disk-watchdog] %s (no alert emitter wired)", text
            )
            return
        # NO LAUNDERING: a verdict with no measurement carries None
        # through to the alerter (which renders the neutral
        # no-measurement line) — a 0.0/0 pair would read as a CLEAN
        # reading on the operator surface.
        used_ratio, avail_bytes = _verdict_measurement(verdict)
        try:
            await emitter(
                severity=severity,
                text=text,
                payload={
                    "lane_ref": lane_ref,
                    "agent": agent_id,
                    "kind": kind,
                    "reason": reason,
                    "requester": requester or "scheduled-fire",
                    "settled": "cancelled-dispatch",
                    # disk-cleanup-v2: the receipt says WHICH authorisation
                    # opened the lane (an operator override is not a
                    # sustained breach — never call it one).
                    "authorised_by": str(
                        getattr(verdict, "authorised_by", "evaluator")
                        or "evaluator"
                    ),
                    "level": str(getattr(verdict, "level", "none") or "none"),
                },
                # NEW-1: the REAL telemetry (never 0.0 / 0 B — a verdict
                # with NO measurement carries None through).
                used_ratio=used_ratio,
                avail_bytes=avail_bytes,
                # THE READING'S ABSOLUTE STAMP: the ALERTER derives the
                # age from it at render time (the age travels with the
                # reading — never a bare number that could be hours
                # old).
                sampled_at=getattr(verdict, "sampled_at", None),
            )
        except Exception:  # noqa: BLE001 — the lane is real; best-effort
            logger.exception(
                "[disk-watchdog] dispatched-lane ANNOUNCE failed "
                "(lane_ref=%s)",
                lane_ref,
            )

    # ── helpers ─────────────────────────────────────────────────────────

    def _resolve_job_service(self) -> Any | None:
        """The daemon's OWN JobQueueService — reached through the
        manager (the same object the JobProcessor consumes). NO DSN,
        no subprocess, K4(a) throughout."""
        try:
            from daemon.services.disk_watchdog.service import (
                get_disk_watchdog,
            )
        except Exception:  # noqa: BLE001
            return None
        service = get_disk_watchdog()
        manager = getattr(service, "manager", None) if service else None
        return getattr(manager, "_job_queue_service", None)
