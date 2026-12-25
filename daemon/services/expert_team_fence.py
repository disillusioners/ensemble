"""The mechanical "expert team is manual-only" fence.

WHAT THIS IS
------------
The expert root (agent id ``leader``) may be DISPATCHED only from a
turn that carries a LIVE user-origin window. A dispatch that has no
such window is REFUSED, and the refusal carries the literal token
``expert-team-user-only``.

WHY IT LIVES HERE
-----------------
The fence is a MECHANICAL gate, so it must sit INSIDE the action's own
implementation path — never in a prompt, never in an outer wrapper that
a future caller could bypass by calling the action through another
entry point. This module is the SINGLE home of:

* the target canonicalization (registry ``resolve_pure_id``),
* the user-origin predicate (the house SSOT —
  ``daemon.tools.provenance.restart_provenance``),
* the override read (the managed key + its env tier), and
* the TYPED refusal shape + the audit lines.

The four call sites (``spawn_instance`` / ``send_message`` in
``daemon/tools/instance.py``, ``job_create`` / ``job_continue`` in
``daemon/tools/job_queue.py``) own the enforcement; this module owns
the DECISION. A second implementation of the predicate would be a
silent-divergence risk, so there is exactly one.

THE USER-ORIGIN PREDICATE (fail-closed, house SSOT)
-----------------------------------------------------
``daemon.tools.provenance.restart_provenance(manager, instance_id)``
returns ``ok=True`` only when the acting instance carries a LIVE
user-origin window:

* ``pclass == "direct"`` — the window was minted on THIS instance by a
  user-origin turn;
* ``pclass == "inherited"`` — the window was inherited through the
  house inherited-provenance lane (the ``internal_agent:<caller>`` lane
  and the F11 job-dispatch chain lane).

NO new inheritance mechanism is introduced here and NO second
definition of "user delegation" is created — the inherited window is
the house's own, and this module only reads it.

THE CALLER identity is the FACTORY-CLOSED ``current_instance_id`` of
the tool factory (never a caller-supplied argument), so a caller can
never name someone else's instance. A missing/empty caller instance
means NO window — which REFUSES.

THE JOB-DISPATCH CHAIN (the explicit choice: (b))
--------------------------------------------------
The chain the fence is asked to cover::

    user -> ari (live DIRECT window)
         -> job_create(agent_id="project-manager")   [the tool mints the chain]
         -> PM instance (the job-dispatched instance)
         -> PM spawn_instance(agent_id="leader")

The choice is (b) — THE FENCE CONSUMES THE HOUSE'S OWN INHERITED
PROVENANCE WINDOW (the F11 job-dispatch chain claim):

* The claim is minted by the house funnel
  (``InstanceManager._inherit_provenance_window``) — it re-reads the
  DELEGATING instance's LIVE window at claim time and writes the
  INHERITED window on the job-dispatched instance. The fence only
  READS that window through the house SSOT.
* There is NO exempt-by-name (no ``caller_agent_id == "project-manager"``
  carve-out) — a PM caller with no window is refused like any other
  non-user caller.
* There is NO new trust source and NO new inheritance mechanism: the
  chain is a POINTER, not authority, and a chain naming an instance
  with no live window mints nothing (fail-closed).

The legacy lane (a job row WITHOUT the daemon-minted chain) mints
nothing — the job-dispatched instance has NO window, so its expert
dispatch is REFUSED. That is the fail-closed posture for every other
non-user caller.

THE OVERRIDE (managed + auditable)
----------------------------------
One managed key — ``expert_team_fence_enabled`` (DB/ENV-ONLY,
``config_path=None``; env tier ``EXPERT_TEAM_FENCE_ENABLED``) — models
the wedge-notice switch. DEFAULT ``True`` = the fence is ARMED (the
absence of the key means the fence is armed). ``False`` DISARMS the
fence and re-opens non-user dispatch of the expert team (the
Emperor's re-open). It is read PER DISPATCH; a read failure fails
CLOSED to ARMED.

KNOWN BOUND (documented, not implied)
-------------------------------------
The REST ingress path (``daemon/routers/jobs_crud.py``) creates jobs
with ``agent_id="leader"`` OUTSIDE this tool layer, and the house
classifies the ``api`` source as USER ORIGIN
(``upgrade_journal.classify_user_origin`` — ``"api"`` is in the
exact-match set). REST is therefore NOT fenced by this module. This is
the known REST-ingress residual (critical note ``257488dc``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

# The expert root id. Canonicalized through the registry before the
# comparison (``canonical_expert_agent_id``) so an alias or a
# path-shaped spelling cannot slip past the fence.
EXPERT_TEAM_AGENT_ID = "leader"

# The literal refusal token. EVERY refusal carries it; EVERY audit
# line names it. The token is the machine-greppable half of the
# contract — the prose half is for the human reading the log.
EXPERT_TEAM_REFUSAL_TOKEN = "expert-team-user-only"

# The managed override key + its env tier (DB/ENV-ONLY — no backing
# Config field, so there is no yaml tier).
EXPERT_TEAM_FENCE_KEY = "expert_team_fence_enabled"
EXPERT_TEAM_FENCE_ENV_VAR = "EXPERT_TEAM_FENCE_ENABLED"

# The rendered provenance class when NO live window exists. The verdict
# itself carries ``pclass == ""``; the audit line renders the closed
# vocabulary {direct, inherited, none}.
_PROVENANCE_NONE = "none"


__all__ = [
    "EXPERT_TEAM_AGENT_ID",
    "EXPERT_TEAM_FENCE_ENV_VAR",
    "EXPERT_TEAM_FENCE_KEY",
    "EXPERT_TEAM_REFUSAL_TOKEN",
    "ExpertTeamFenceRefusal",
    "canonical_expert_agent_id",
    "evaluate_expert_team_dispatch",
    "expert_team_fence_enabled",
]


@dataclass
class ExpertTeamFenceRefusal:
    """The TYPED refusal — the fence's single refusal shape.

    The call sites render it into their own surface (the instance
    tools return an ``"ERROR: ..."`` string; the job tools return
    ``{"error": ..., "reason": <token>}``), but the DECISION and the
    token are minted here, once.
    """

    token: str
    action: str
    target_agent_id: str
    caller_agent_id: str
    caller_instance_id: str
    provenance_class: str
    detail: str = ""

    @property
    def message(self) -> str:
        """The human/machine refusal text — ALWAYS carries the token."""
        return (
            f"{self.token}: the expert team ({EXPERT_TEAM_AGENT_ID}) is "
            f"MANUAL-ONLY — dispatching it requires a live user-origin "
            f"window on the calling instance. "
            f"action={self.action} target={self.target_agent_id} "
            f"caller_agent={self.caller_agent_id or '-'} "
            f"caller_instance={self.caller_instance_id or '-'} "
            f"provenance={self.provenance_class}"
            + (f" ({self.detail})" if self.detail else "")
            + f". Override: managed key {EXPERT_TEAM_FENCE_KEY} "
            f"(env {EXPERT_TEAM_FENCE_ENV_VAR}, default ON = fence ARMED) "
            f"disarms the fence."
        )


def canonical_expert_agent_id(agent_id: Any) -> str | None:
    """Canonicalize ``agent_id`` and report whether it is the expert root.

    The canonicalization goes through the registry's ``resolve_pure_id``
    (the house resolver) so an alias spelling cannot slip past the
    fence. When the registry cannot resolve the name (the agent is not
    loaded, or the registry is unavailable), the RAW spelling is
    compared — so the literal root id is still fenced. Never raises.
    """
    if not isinstance(agent_id, str):
        return None
    candidate = agent_id.strip()
    if not candidate:
        return None
    canonical = candidate
    try:
        from daemon.registry import get_registry

        registry = get_registry()
        resolved = registry.resolve_pure_id(candidate)
    except Exception:  # noqa: BLE001 — defensive; the raw spelling still fences
        resolved = None
    if isinstance(resolved, str) and resolved:
        canonical = resolved
    return canonical if canonical == EXPERT_TEAM_AGENT_ID else None


def _coerce_bool(raw: Any) -> bool | None:
    """Parse a bool-ish override value. ``None`` means UNPARSEABLE.

    Accepts the house's bool spellings: a real bool, the strings
    ``true``/``false`` (case-insensitive), and the ints ``0``/``1``.
    """
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        text = raw.strip().lower()
        if text in ("true", "false"):
            return text == "true"
        return None
    if isinstance(raw, int) and raw in (0, 1):
        return bool(raw)
    return None


def expert_team_fence_enabled(manager: Any) -> bool:
    """Read the managed override PER DISPATCH. Fail-closed ⇒ ARMED.

    The ladder is the house one (DB row > env tier > registry default),
    resolved through the settings service's own resolver so the
    validation truth stays in ONE place. The registry default is
    ``True`` — the ABSENCE of the key means the fence is ARMED.

    A read failure (an exception anywhere in the chain) fails CLOSED to
    ARMED: a broken settings read must never silently re-open the
    expert team.
    """
    db_overrides: dict[str, Any] | None = None
    svc = getattr(manager, "_settings_service", None)
    if svc is not None:
        try:
            overrides = svc.get_overrides()
        except Exception as exc:  # noqa: BLE001 — fail-CLOSED (armed)
            logger.warning(
                "expert-team fence: settings read failed (%s) — fence stays "
                "ARMED (fail-closed)",
                type(exc).__name__,
            )
            return True
        if isinstance(overrides, dict):
            db_overrides = overrides
        elif overrides is not None and hasattr(overrides, "close"):
            # An async service double — never awaited here; close the
            # coroutine so it does not warn (mirrors the wedge read).
            try:
                overrides.close()
            except Exception:  # noqa: BLE001
                pass

    try:
        from daemon.services import settings_service as _settings_service

        resolved = _settings_service.resolve(
            EXPERT_TEAM_FENCE_KEY, None, db_overrides
        )
    except Exception as exc:  # noqa: BLE001 — fail-CLOSED (armed)
        logger.warning(
            "expert-team fence: override resolution failed (%s) — fence stays "
            "ARMED (fail-closed)",
            type(exc).__name__,
        )
        return True

    value = resolved.get("value") if isinstance(resolved, dict) else None
    parsed = _coerce_bool(value)
    if parsed is None:
        # The resolver never returns an unparseable value (invalid tiers
        # are skipped and the next-lower tier wins), so this arm is
        # defensive only — fail CLOSED.
        logger.warning(
            "expert-team fence: override value %r is not a bool — fence "
            "stays ARMED (fail-closed)",
            value,
        )
        return True
    return parsed


def _provenance_verdict(manager: Any, caller_instance_id: str) -> Any:
    """The house provenance verdict for the calling instance.

    Delegates to ``daemon.tools.provenance.restart_provenance`` — the
    SINGLE house SSOT for the user-origin predicate. Never raises: a
    failed read returns a NOT-OK verdict (fail-closed).
    """
    try:
        from daemon.tools.provenance import restart_provenance

        return restart_provenance(manager, caller_instance_id)
    except Exception as exc:  # noqa: BLE001 — fail-closed on any failure
        logger.warning(
            "expert-team fence: provenance read failed for %r (%s)",
            caller_instance_id,
            type(exc).__name__,
        )
        try:
            from daemon.tools.provenance import ProvenanceVerdict

            return ProvenanceVerdict(
                ok=False,
                pclass="",
                detail=f"provenance read failed: {type(exc).__name__}",
            )
        except Exception:  # noqa: BLE001 — pragma: no cover
            return None


def evaluate_expert_team_dispatch(
    manager: Any,
    *,
    target_agent_id: Any,
    caller_agent_id: Any = None,
    caller_instance_id: Any = None,
    action: str,
) -> ExpertTeamFenceRefusal | None:
    """THE fence predicate. Returns a TYPED refusal, or ``None`` when the
    dispatch may proceed.

    Args:
        manager: the daemon manager (the provenance + settings reader).
        target_agent_id: the DISPATCHED agent id (the tool argument for
            ``spawn_instance``/``job_create``; the target instance's
            agent id for ``send_message``/``job_continue``).
        caller_agent_id: observability only (the caller's agent id).
        caller_instance_id: the FACTORY-CLOSED calling instance id —
            the identity the user-origin window is read against. Never a
            caller-supplied argument.
        action: the seam name, for the audit line and the refusal text.

    Returns:
        ``None`` when the dispatch is allowed; otherwise a
        :class:`ExpertTeamFenceRefusal` carrying the literal token.
    """
    expert_id = canonical_expert_agent_id(target_agent_id)
    if expert_id is None:
        # Not the expert team — the fence does not apply. This is the
        # NEGATIVE lane (developer / sonic-coder / …): untouched.
        return None

    caller_iid = caller_instance_id if isinstance(caller_instance_id, str) else ""
    caller_aid = caller_agent_id if isinstance(caller_agent_id, str) else ""

    verdict = _provenance_verdict(manager, caller_iid)
    verdict_ok = bool(getattr(verdict, "ok", False))
    verdict_class = str(getattr(verdict, "pclass", "") or "") if verdict_ok else ""
    if not verdict_ok:
        verdict_class = _PROVENANCE_NONE
    verdict_detail = str(getattr(verdict, "detail", "") or "")

    if not expert_team_fence_enabled(manager):
        # OVERRIDE-DRIVEN ALLOW — the Emperor's re-open. Audited with
        # the SAME fields as a refusal (the token, the caller, the
        # target, the provenance verdict) so the re-open is never
        # silent.
        logger.warning(
            "expert-team fence ALLOWED BY OVERRIDE: token=%s action=%s "
            "target=%s caller_agent=%s caller_instance=%s provenance=%s",
            EXPERT_TEAM_REFUSAL_TOKEN,
            action,
            expert_id,
            caller_aid or "-",
            caller_iid or "-",
            verdict_class,
        )
        return None

    if verdict_ok:
        # A LIVE user-origin window (DIRECT or INHERITED) authorizes the
        # dispatch. No warning — this is the ordinary, expected lane.
        return None

    refusal = ExpertTeamFenceRefusal(
        token=EXPERT_TEAM_REFUSAL_TOKEN,
        action=action,
        target_agent_id=expert_id,
        caller_agent_id=caller_aid,
        caller_instance_id=caller_iid,
        provenance_class=verdict_class,
        detail=verdict_detail,
    )
    logger.warning(
        "expert-team fence REFUSED: token=%s action=%s target=%s "
        "caller_agent=%s caller_instance=%s provenance=%s detail=%s",
        EXPERT_TEAM_REFUSAL_TOKEN,
        action,
        expert_id,
        caller_aid or "-",
        caller_iid or "-",
        verdict_class,
        verdict_detail or "-",
    )
    return refusal
