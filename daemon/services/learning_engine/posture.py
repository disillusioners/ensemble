"""The POSTURE LINE — three labelled facts + the corrected door text (P2 T2.7).

PURE DATA MODULE — dormant, import-time-side-effect-free.

D5.11: the posture line carries EXACTLY THREE labelled facts —
``own_posture`` (dormant / shadow / live), ``door_state`` and
``source_per_signal`` (which substrate each mandated signal came from).
**The report is VALID in all three postures** and states its own
posture; it never claims a health it did not measure.

D5.12: ``door_state`` is stated in the CORRECTED form, VERBATIM. The
door is LIVE; the 503 path is REACHABLE and is the designed fail-closed
contract for the auth-OFF posture — it is NOT a dead branch, and the
report never says it is.

AMD-2's THREE FACTS, LANDED: WHERE the liveness read happens, WHAT the
liveness rule is, and what is NEVER SUBSTITUTED for it.
"""

from __future__ import annotations

from typing import Any, Mapping

#: The three postures the report is valid in (D5.11).
OWN_POSTURES: tuple[str, ...] = ("dormant", "shadow", "live")

#: The posture line's three labelled facts — EXACTLY three (D5.11).
POSTURE_LINE_FIELDS: tuple[str, ...] = ("own_posture", "door_state", "source_per_signal")

#: D5.12's VERBATIM corrected wording. Quoted from the decision row; the
#: report renders this text, not a paraphrase of it.
DOOR_STATE_TEXT = (
    "On live the D6 act is ONE switch because `ENSEMBLE_AUTH_ENABLED=true` is "
    "set in the env tier, so `auth_config` is populated and the door never "
    "503s. The 503 path itself is REACHABLE and is the designed fail-closed "
    "contract for the auth-OFF posture; it is not a dead branch."
)

#: D5.12's verbatim wording ON THE SWITCH.
DOOR_SWITCH_TEXT = (
    "the door is never **refusing**-gated; the switch can only DARKEN a "
    'family (`{"state":"dark","reason":"census_gated"}`), never refuse a '
    "request."
)

#: The door is LIVE — the measured fact the door_state text depends on.
DOOR_STATE_MEASUREMENT = {
    "value": "21 of 37 families served state=\"live\" over HTTP on 2026-12-02",
    "method": "the consolidation map's §1 / phase2-plan.md D5.12 (probe finding, relayed)",
    "coverage": "the metrics door's HTTP surface (37 families)",
    "timestamp": "2026-12-02",
}

#: The default substrate per mandated signal. P5 overrides it with the
#: live substrate it actually read; the default names the DECLARED
#: substrate so a reader can tell which read produced a number.
DEFAULT_SOURCE_PER_SIGNAL: dict[str, str] = {
    "staleness": (
        "the POK write-gate ledger + the no-op echo path — "
        "daemon/services/pok_service.py:577-584, :844-847 and "
        "daemon/repositories/pok/repository.py:936-951"
    ),
    "capture_admission": (
        "the POK write-gate ledger — daemon/repositories/pok/models.py:443 "
        "(the ledger's phase + verdict columns)"
    ),
}

#: AMD-2's THREE LANDED FACTS.
LIVENESS_FACTS: dict[str, str] = {
    "where": (
        "the engine's OWN substrate: the engine's liveness is read through the "
        "already-shipped GET /api/engine/jobs/{job_id} "
        "(daemon/routers/engine.py:270-329, mounted daemon/api.py:7334-7336) — "
        "engine_runs freshness + outcome. NO dedicated liveness route is added "
        "(a second auth surface + a second endpoint for an endpoint that "
        "already serves the runs tail), and limits.metrics_enabled STAYS OFF "
        "(its flip starts a recurring PG census against ensemble_prod + the "
        "exposition body + F24 — global, forward-only, for zero liveness gain)."
    ),
    "what": (
        "liveness reads INSTANCE/MISSION STATE — the instances row's status and "
        "the mission's own state — never a job row, never an idle stamp. "
        "last_activity_at age is NOT liveness, and an engine run row's recency "
        "is NOT an instance's liveness. turn-end≠dead is the alias (→ S2, "
        "stale-snapshot-survives-restart) and the rule it names."
    ),
    "never_substituted": (
        "a queue-state read MAY serve as a SKIP GUARD (dedup); it is NEVER a "
        "liveness source. The two reads are different predicates and are never "
        "substituted for one another."
    ),
}


class PostureError(ValueError):
    """The posture line violates its contract."""


def render_posture_line(
    *,
    posture: str = "dormant",
    source_per_signal: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Render the posture line — EXACTLY the three labelled facts.

    The line is valid in all three postures and states its own posture.
    It never says the door is dark: the door is LIVE, and the 503 path is
    the designed fail-closed contract for the auth-OFF posture.
    """
    if posture not in OWN_POSTURES:
        raise PostureError(
            "own_posture must be one of %s, got %r" % (list(OWN_POSTURES), posture)
        )
    sources = dict(DEFAULT_SOURCE_PER_SIGNAL if source_per_signal is None else source_per_signal)
    line = {
        "own_posture": posture,
        "door_state": DOOR_STATE_TEXT,
        "source_per_signal": sources,
    }
    extra = [k for k in line if k not in POSTURE_LINE_FIELDS]
    if extra:
        raise PostureError("the posture line carries extra fields: %s" % extra)
    missing = [k for k in POSTURE_LINE_FIELDS if k not in line]
    if missing:
        raise PostureError("the posture line is missing facts: %s" % missing)
    return line


def render_liveness_facts() -> dict[str, Any]:
    """Render AMD-2's three landed facts.

    The posture line carries EXACTLY three labelled facts (D5.11), so the
    liveness rule is a SEPARATE block — the report states it, but it is
    not a fourth posture fact.
    """
    return {
        "liveness": dict(LIVENESS_FACTS),
        "door_switch_text": DOOR_SWITCH_TEXT,
        "door_state_measurement": dict(DOOR_STATE_MEASUREMENT),
    }

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
