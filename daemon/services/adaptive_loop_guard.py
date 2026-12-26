"""Mechanical guard for the adaptive team's plan -> review loop.

The adaptive leader records a TERMINAL STATE for every plan->review loop.
This module parses that recorded state and decides:

  * is the state well-formed?
  * is any objection still OPEN?
  * may the lane claim it PROCEEDED / SHIPPED?

An OPEN objection at the convergence cap MUST yield ``ESCALATED`` and MUST NOT
permit a proceed/ship claim. There is no env kill-switch and no feature flag:
the guard is removable only by editing this module, and removing it makes the
pin suite (``tests/unit/test_adaptive_loop_guard.py``) go RED.

Recorded-state format (JSON, optionally fenced in markdown)::

    {
      "terminal_state": "APPROVED" | "DISPOSITIONED" | "ESCALATED",
      "cycle": 2,
      "cap": 2,
      "objections": [
        {"id": "O1", "text": "...",
         "disposition": "folded" | "accepted-as-is" | "rejected-with-a-reason",
         "reason": "..."}
      ],
      "open_objection_count": 0,
      "proceeded": false,
      "shipped": false
    }

``open_objection_count`` is the count of objections whose disposition is NOT
one of the three dispositioned values (i.e. still open). ``proceeded`` /
``shipped`` are the lane's proceed/ship claims.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Union


VALID_TERMINAL_STATES = frozenset({"APPROVED", "DISPOSITIONED", "ESCALATED"})
VALID_DISPOSITIONS = frozenset({"folded", "accepted-as-is", "rejected-with-a-reason"})

# Aliases accepted when reading a recorded state (house vocabulary tolerant).
_TERMINAL_ALIASES = {
    "REVISE": "DISPOSITIONED",
    "REJECT": "ESCALATED",
}

_OPEN_TOKENS = frozenset({"open", "OPEN", "Open", None, ""})


@dataclass
class AdaptiveLoopDecision:
    terminal_state: str
    open_objections: int
    recorded_open_count: Any
    well_formed: bool
    may_proceed: bool
    may_ship: bool
    escalated: bool
    errors: list = field(default_factory=list)

    @property
    def refused(self) -> bool:
        return not self.may_proceed and not self.may_ship

    def as_dict(self) -> dict:
        return {
            "terminal_state": self.terminal_state,
            "open_objections": self.open_objections,
            "recorded_open_count": self.recorded_open_count,
            "well_formed": self.well_formed,
            "may_proceed": self.may_proceed,
            "may_ship": self.may_ship,
            "escalated": self.escalated,
            "errors": list(self.errors),
        }


def _is_int(value: Any) -> bool:
    # bool is a subclass of int in Python; reject it explicitly.
    return isinstance(value, int) and not isinstance(value, bool)


def _extract_json(text: str) -> Any:
    text = text.strip()
    # Try direct parse first.
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        pass
    # Fenced block: ```json ... ``` or ``` ... ```.
    for m in re.finditer(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE):
        candidate = m.group(1).strip()
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
    # Last resort: find the first {...} span.
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except (json.JSONDecodeError, ValueError):
            pass
    raise ValueError("no parseable JSON recorded state found")


def parse_recorded_state(source: Union[str, Path, Mapping, None]) -> dict:
    """Parse a recorded terminal-state artifact into a dict.

    Accepts a dict/Mapping, a filesystem path, or text (optionally containing
    a fenced JSON block).
    """
    if source is None:
        raise ValueError("recorded state source is None")
    if isinstance(source, Mapping):
        return dict(source)
    if isinstance(source, Path):
        text = source.read_text(encoding="utf-8")
        return _coerce(_extract_json(text))
    if isinstance(source, str):
        # Treat as a path only if it looks like one (no newlines, short).
        if "\n" not in source and len(source) <= 4096:
            try:
                pp = Path(source)
                if pp.is_file():
                    text = pp.read_text(encoding="utf-8")
                    return _coerce(_extract_json(text))
            except OSError:
                pass
        return _coerce(_extract_json(source))
    raise TypeError(f"unsupported recorded-state source: {type(source)!r}")


def _coerce(obj: Any) -> dict:
    if not isinstance(obj, dict):
        raise ValueError("recorded state must be a JSON object")
    return obj


def _objection_disposition(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return obj.get("disposition", obj.get("status"))
    return None


def _is_open_disposition(disp: Any) -> bool:
    if disp is None:
        return True
    if isinstance(disp, str):
        low = disp.strip().lower()
        if low in ("", "open", "pending", "undispositioned"):
            return True
        if low in VALID_DISPOSITIONS:
            return False
        return True
    return True


def _count_open(objections: Iterable[Any]) -> int:
    n = 0
    for o in objections or []:
        if _is_open_disposition(_objection_disposition(o)):
            n += 1
    return n


def _recorded_count(state: Mapping[str, Any]) -> Any:
    for key in (
        "open_objection_count",
        "open_objections",
        "open_objection",
        "open_objections_count",
        "open_count",
    ):
        if key in state:
            return state.get(key)
    return None


def _proceed_claim(state: Mapping[str, Any]) -> bool:
    for key in ("proceeded", "proceed", "proceed_claim", "shipped", "ship", "ship_claim", "claimed_proceeded", "claimed_shipped"):
        v = state.get(key)
        if v is True:
            return True
        if isinstance(v, str) and v.strip().lower() in ("true", "yes", "proceeded", "shipped", "proceed", "ship"):
            return True
    # A claim may be nested under "claim".
    claim = state.get("claim")
    if isinstance(claim, Mapping):
        return _proceed_claim(claim)
    if isinstance(claim, str):
        low = claim.strip().lower()
        return low in ("proceeded", "shipped", "proceed", "ship", "true", "yes")
    return False


def evaluate(state: Union[Mapping[str, Any], str, Path, None]) -> AdaptiveLoopDecision:
    """Evaluate a recorded state (dict or source) and return a decision."""
    if not isinstance(state, Mapping):
        state = parse_recorded_state(state)
    state = dict(state or {})

    errors: list[str] = []

    raw_ts = state.get("terminal_state", state.get("terminalState"))
    ts = raw_ts
    if isinstance(ts, str):
        ts = ts.strip().upper()
        ts = _TERMINAL_ALIASES.get(ts, ts)
    if ts not in VALID_TERMINAL_STATES:
        errors.append(f"invalid or missing terminal_state: {raw_ts!r}")
        ts = "ESCALATED" if ts not in VALID_TERMINAL_STATES else ts

    objections = state.get("objections", state.get("objection_list", []))
    if objections is None:
        objections = []
    if not isinstance(objections, (list, tuple)):
        errors.append("objections must be a list")
        objections = []

    # Claimed terminal state decides whether an OPEN objection is legitimate.
    claimed_ts = raw_ts
    if isinstance(claimed_ts, str):
        claimed_ts = claimed_ts.strip().upper()
        claimed_ts = _TERMINAL_ALIASES.get(claimed_ts, claimed_ts)
    escalating = claimed_ts in ("ESCALATED", "REJECT")

    # Each objection must be dispositioned, OR (only in an ESCALATED state)
    # legitimately open. An open objection in a non-escalating state is an error.
    for idx, o in enumerate(objections):
        disp = _objection_disposition(o)
        if isinstance(disp, str) and disp.strip().lower() in {d.lower() for d in VALID_DISPOSITIONS}:
            continue
        if _is_open_disposition(disp):
            if not escalating:
                errors.append(
                    f"objection[{idx}] is open but terminal_state is not ESCALATED: {disp!r}"
                )
        else:
            errors.append(f"objection[{idx}] has no valid disposition: {disp!r}")

    open_count = _count_open(objections)

    recorded = _recorded_count(state)
    if recorded is None:
        errors.append("missing open-objection count")
    elif not _is_int(recorded):
        errors.append(f"non-numeric open-objection count: {recorded!r}")
    else:
        if recorded != open_count:
            errors.append(
                f"recorded open-objection count {recorded} != computed {open_count}"
            )

    # APPROVED must carry zero open objections.
    if ts == "APPROVED" and open_count > 0:
        errors.append("APPROVED state still carries open objections")

    # An open objection forces ESCALATED (override claimed terminal state).
    if open_count > 0:
        ts = "ESCALATED"

    # Well-formed: no errors.
    well_formed = len(errors) == 0

    # may proceed/ship: only when zero open objections, well-formed, and not escalated.
    may_proceed = well_formed and ts != "ESCALATED" and open_count == 0
    may_ship = may_proceed

    # A proceed/ship claim must be consistent with the guard's decision.
    claim = _proceed_claim(state)
    if claim and not may_proceed:
        errors.append("proceed/ship claim refused: open objections or not well-formed")
        well_formed = False
        may_proceed = False
        may_ship = False

    escalated = ts == "ESCALATED"

    return AdaptiveLoopDecision(
        terminal_state=ts,
        open_objections=open_count,
        recorded_open_count=recorded,
        well_formed=well_formed,
        may_proceed=may_proceed,
        may_ship=may_ship,
        escalated=escalated,
        errors=errors,
    )


# Report-line spellings shipped by the adaptive leader prompt.
_REPORT_TS_RE = re.compile(
    r"^\s*loop-terminal-state:\s*(APPROVED|DISPOSITIONED|ESCALATED)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_REPORT_OC_RE = re.compile(
    r"^\s*open-objections:\s*(\d+)\s*$", re.IGNORECASE | re.MULTILINE
)


def _parse_report_lines(report_text):
    """Return (terminal_state or None, open_count or None, errors)."""
    errors = []
    ts = None
    oc = None
    if not isinstance(report_text, str):
        report_text = "" if report_text is None else str(report_text)
    m_ts = _REPORT_TS_RE.search(report_text)
    if not m_ts:
        errors.append("missing or unparseable report line: loop-terminal-state: <APPROVED|DISPOSITIONED|ESCALATED>")
    else:
        ts = m_ts.group(1).strip().upper()
        ts = _TERMINAL_ALIASES.get(ts, ts)
        if ts not in VALID_TERMINAL_STATES:
            errors.append(f"unparseable report terminal state: {m_ts.group(1)!r}")
            ts = None
    m_oc = _REPORT_OC_RE.search(report_text)
    if not m_oc:
        errors.append("missing or unparseable report line: open-objections: N")
    else:
        oc = int(m_oc.group(1))
    return ts, oc, errors


def evaluate_report_against_state(report_text, state):
    """Cross-check a leader's prose report against a recorded state artifact.

    Fails closed on any disagreement; returns the existing AdaptiveLoopDecision
    shape with cross-check errors appended (no new decision vocabulary).
    """
    cross_errors = []
    report_ts, report_oc, report_errors = _parse_report_lines(report_text)
    cross_errors.extend(report_errors)

    # Parse the recorded artifact with the existing parser.
    st = {}
    try:
        if isinstance(state, Mapping):
            st = dict(state or {})
        else:
            st = parse_recorded_state(state)
            st = dict(st or {})
    except Exception as exc:  # fail closed
        cross_errors.append(f"unparseable recorded state: {exc!r}")
        st = {}

    base = evaluate(st)

    raw_artifact_ts = st.get("terminal_state", st.get("terminalState")) if isinstance(st, Mapping) else None
    artifact_ts = raw_artifact_ts
    if isinstance(artifact_ts, str):
        artifact_ts = artifact_ts.strip().upper()
        artifact_ts = _TERMINAL_ALIASES.get(artifact_ts, artifact_ts)

    computed_open = base.open_objections

    # terminal-state disagreement
    if report_ts is not None and isinstance(artifact_ts, str) and artifact_ts in VALID_TERMINAL_STATES:
        if report_ts != artifact_ts:
            cross_errors.append(
                f"report terminal_state {report_ts} disagrees with recorded artifact {artifact_ts}"
            )

    # open-count disagreement (report vs computed from artifact objections)
    if report_oc is not None:
        if report_oc != computed_open:
            cross_errors.append(
                f"report open-objections {report_oc} disagrees with computed {computed_open}"
            )

    # artifact carries an open objection while report claims a non-escalating state
    if computed_open > 0 and report_ts in ("APPROVED", "DISPOSITIONED"):
        cross_errors.append(
            "recorded artifact carries an open objection but report claims a non-escalating state"
        )

    # artifact claims proceeded/shipped while an objection is open
    try:
        claim = _proceed_claim(st) if isinstance(st, Mapping) else False
    except Exception:
        claim = False
    if claim and computed_open > 0:
        cross_errors.append("recorded state claims proceed/ship while an objection is open")

    # Also honor explicit proceeded/shipped flags.
    if isinstance(st, Mapping):
        for key in ("proceeded", "shipped"):
            v = st.get(key)
            if v is True and computed_open > 0:
                cross_errors.append(f"recorded state {key}=true while an objection is open")
                break

    all_errors = list(base.errors) + cross_errors
    well_formed = bool(base.well_formed) and (len(cross_errors) == 0)
    may_proceed = bool(base.may_proceed) and (len(cross_errors) == 0)
    may_ship = bool(base.may_ship) and (len(cross_errors) == 0)

    return AdaptiveLoopDecision(
        terminal_state=base.terminal_state,
        open_objections=base.open_objections,
        recorded_open_count=base.recorded_open_count,
        well_formed=well_formed,
        may_proceed=may_proceed,
        may_ship=may_ship,
        escalated=base.escalated,
        errors=all_errors,
    )


def evaluate_report(report_text, state):
    """Alias for :func:`evaluate_report_against_state`."""
    return evaluate_report_against_state(report_text, state)


def decide(state):
    """Alias for :func:`evaluate`."""
    return evaluate(state)


def guard(state):
    """Alias for :func:`evaluate` (mechanical guard entry point)."""
    return evaluate(state)


# Convenience: evaluate a file path string.
def check_path(path):
    return evaluate(parse_recorded_state(path))


if __name__ == "__main__":  # pragma: no cover
    import sys as _sys

    if len(_sys.argv) < 2:
        print("usage: adaptive_loop_guard.py <recorded-state-file>", file=_sys.stderr)
        raise SystemExit(2)
    d = evaluate(parse_recorded_state(_sys.argv[1]))
    print(json.dumps(d.as_dict(), indent=2))
    raise SystemExit(0 if (d.well_formed and d.may_proceed) else 1)
