"""Bounded, pure condition evaluator for scheduler fire conditions (v1 metric-only).

v1's condition language has EXACTLY ONE type: ``metric``.  A condition is a
small mapping describing a registered metric, a comparison operator, a
numeric threshold, and an on-no-data policy.  This module evaluates such a
condition against a metric *reader* and returns a :class:`ConditionDecision`
plus a bounded, JSON-serialisable ``detail`` dict.  There is NO LLM, NO
shell, NO subprocess, NO network/HTTP and NO file writes anywhere on the
decision path: imports are stdlib plus ``daemon.checkpoint_metrics`` only.
A test pins that (no ``openai``/``requests``/``subprocess`` import in this
module; no subprocess spawned).

Adult refusal of command/argv/shell_command
-------------------------------------------
Historically a "condition" could be a shell command.  In v1 that is REFUSED
loudly: any forbidden key (``command``, ``argv``, ``shell_command``) present
ANYWHERE in the condition mapping raises
``ConditionValidationError(code="condition_command_forbidden")`` and is NEVER
executed and NEVER treated as a metric.  ``type: command`` is refused as
``condition_type_refused`` (type is not ``"metric"``).  Ambiguity in a
fire-path gate is worse than a loud refusal.

Freshness rule and how the reader derives age
--------------------------------------------
The reader returns ``(value, age_s, reason)``.  ``default_reader`` looks the
metric up in ``daemon.checkpoint_metrics.registered_metrics()`` by ``name``
or any of its ``alias_names``; an unknown name yields
``("metric_not_registered", ...)``-style ``(None, None, "metric_not_registered")``;
a never-published gauge (``last_publish_monotonic() == 0.0``) yields
``(None, None, "metric_never_published")``; otherwise it returns
``(metric.get(), time.monotonic() - last_publish_monotonic(), None)``.
Freshness is computed by :func:`evaluate`, NOT the reader: a reading is
"no data" when ``value is None`` or ``age is None`` or ``age > freshness_s``
(freshness boundary is strict on the greater-than side).

Timeout bound and why
---------------------
A reader call runs under a HARD TIMEOUT (``timeout_s`` clamped to
``[0.1, MAX_TIMEOUT_S]``) via a daemon ``threading.Thread`` + ``join``.
A stalled metric provider can therefore never stall the scheduler tick (or
other schedules): on timeout the decision is ``"error"`` with reason
``"evaluation_timeout"``.  The thread is daemonised so it cannot leak a
non-daemon thread.  ``evaluate`` holds no module-global mutable state, so a
hung provider cannot poison a later call.

sustained_for_s refusal
-----------------------
``sustained_for_s`` is REFUSED in v1 (its semantics -- sustained before
fire, or before skip? -- are undefined, and ambiguity in a fire-path gate
is worse than a loud refusal).  Never silently ignored:
``ConditionValidationError(code="condition_sustained_unsupported")``.

Detail schema and the <=900 char boundary
----------------------------------------
``detail`` is a bounded, JSON-serialisable dict with keys ``metric``, ``op``,
``threshold``, ``observed``, ``decision`` (``"fired"``/``"skipped"``/
``"error"``), ``reason`` (<=200 chars), ``age_s``, ``on_no_data``,
``resolution`` (``"fired"``/``"skipped"``), and optional ``error``
(<=300 chars).  It is stored in a TEXT column with NO migration, so
:func:`detail_json` always returns a string beginning with
``DETAIL_SENTINEL`` (``{"condition":``) and is truncated to <=900 chars and
NEVER raises.  :func:`parse_detail` returns ``None`` on empty / non-sentinel
/ garbage JSON.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from daemon import checkpoint_metrics

ALLOWED_TYPES = ("metric",)
ALLOWED_OPS = ("lt", "lte", "gt", "gte", "eq")
ON_NO_DATA_VALUES = ("open", "closed")
FORBIDDEN_KEYS = ("command", "argv", "shell_command")
DETAIL_SENTINEL = '{"condition":'
DEFAULT_TIMEOUT_S = 3.0
MAX_TIMEOUT_S = 30.0
DEFAULT_FRESHNESS_S = 60.0

_ALLOWED_KEYS = {"type", "metric", "op", "threshold", "on_no_data", "sustained_for_s"}


class ConditionValidationError(ValueError):
    """Raised by :func:`parse_condition` for any invalid condition.

    ``.code`` is one of the closed set documented in the module brief.
    ``str(exc)`` is a single bounded sentence that includes the code.
    """

    def __init__(self, code: str, message: str | None = None) -> None:
        self.code = str(code)
        if not message:
            message = f"invalid schedule condition: {self.code}"
        super().__init__(message)


@dataclass(frozen=True)
class ScheduleCondition:
    metric: str
    op: str
    threshold: float
    on_no_data: str = "closed"
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ConditionDecision:
    decision: str
    observed: float | None
    reason: str
    age_s: float | None
    detail: dict


def _has_forbidden(obj: Any) -> bool:
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            if str(key) in FORBIDDEN_KEYS:
                return True
            if _has_forbidden(value):
                return True
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            if _has_forbidden(item):
                return True
    return False


def parse_condition(raw: object) -> ScheduleCondition:
    if not isinstance(raw, Mapping):
        raise ConditionValidationError("condition_shape_invalid")

    if _has_forbidden(raw):
        raise ConditionValidationError("condition_command_forbidden")

    if "type" not in raw or raw.get("type") != "metric":
        raise ConditionValidationError("condition_type_refused")

    if "sustained_for_s" in raw:
        raise ConditionValidationError("condition_sustained_unsupported")

    extra = set(raw.keys()) - _ALLOWED_KEYS
    if extra:
        raise ConditionValidationError("condition_shape_invalid")

    metric = raw.get("metric")
    if not isinstance(metric, str) or not metric.strip():
        raise ConditionValidationError("condition_metric_missing")

    op = raw.get("op")
    if op not in ALLOWED_OPS:
        raise ConditionValidationError("condition_op_unknown")

    threshold = raw.get("threshold")
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, (int, float))
        or not math.isfinite(threshold)
    ):
        raise ConditionValidationError("condition_threshold_not_numeric")

    on_no_data = raw.get("on_no_data", "closed")
    if on_no_data not in ON_NO_DATA_VALUES:
        raise ConditionValidationError("condition_on_no_data_invalid")

    return ScheduleCondition(
        metric=metric,
        op=op,
        threshold=float(threshold),
        on_no_data=on_no_data,
        raw=dict(raw),
    )


def default_reader(metric_name: str) -> tuple[float | None, float | None, str | None]:
    target = None
    try:
        for metric in checkpoint_metrics.registered_metrics():
            if metric.name == metric_name or metric_name in (getattr(metric, "alias_names", []) or []):
                target = metric
                break
    except Exception:  # pragma: no cover - defensive
        target = None

    if target is None:
        return (None, None, "metric_not_registered")

    try:
        last = float(target.last_publish_monotonic())
    except Exception:  # pragma: no cover - defensive
        last = 0.0
    if last == 0.0:
        return (None, None, "metric_never_published")

    try:
        value = target.get()
    except Exception:  # pragma: no cover - defensive
        return (None, None, "metric_never_published")
    try:
        value = float(value)
    except (TypeError, ValueError):
        pass
    age = time.monotonic() - last
    return (value, age, None)


def _compare(op: str, value: float, threshold: float) -> bool:
    if op == "lt":
        return value < threshold
    if op == "lte":
        return value <= threshold
    if op == "gt":
        return value > threshold
    if op == "gte":
        return value >= threshold
    if op == "eq":
        return value == threshold
    return False


def evaluate(
    condition: ScheduleCondition,
    *,
    reader: Callable[[str], tuple[Any, Any, Any]] | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    freshness_s: float | None = None,
) -> ConditionDecision:
    if freshness_s is None:
        env_val = os.environ.get("ENSEMBLE_SCHEDULE_CONDITION_FRESHNESS_S")
        if env_val is not None:
            try:
                freshness_s = float(env_val)
            except (TypeError, ValueError):
                freshness_s = DEFAULT_FRESHNESS_S
        else:
            freshness_s = DEFAULT_FRESHNESS_S
    try:
        freshness_s = float(freshness_s)
    except (TypeError, ValueError):
        freshness_s = DEFAULT_FRESHNESS_S

    try:
        timeout_s = float(timeout_s)
    except (TypeError, ValueError):
        timeout_s = DEFAULT_TIMEOUT_S
    timeout_s = max(0.1, min(timeout_s, MAX_TIMEOUT_S))

    if reader is None:
        reader = default_reader

    metric_name = condition.metric
    on_no_data = condition.on_no_data

    holder: dict[str, Any] = {"result": None, "exc": None, "done": False}

    def _target() -> None:
        try:
            holder["result"] = reader(metric_name)
            holder["done"] = True
        except BaseException as exc:  # noqa: BLE001 - surface any reader failure
            holder["exc"] = exc
            holder["done"] = True

    thread = threading.Thread(target=_target, daemon=True, name="schedule-condition-reader")
    thread.start()
    thread.join(timeout=timeout_s)

    decision = "error"
    reason = "reader_error"
    observed: float | None = None
    age_s: float | None = None
    error_msg: str | None = None
    timed_out = False
    reader_raised = False

    if thread.is_alive():
        timed_out = True
    else:
        if holder["exc"] is not None:
            reader_raised = True
            error_msg = str(holder["exc"])[:300]

    if timed_out:
        decision = "error"
        reason = "evaluation_timeout"
        observed = None
        age_s = None
    elif reader_raised:
        decision = "error"
        reason = "reader_error"
        observed = None
        age_s = None
    else:
        unpack_ok = True
        value: Any = None
        age: Any = None
        rreason: Any = None
        try:
            value, age, rreason = holder["result"]  # type: ignore[misc]
        except Exception:
            unpack_ok = False

        if not unpack_ok:
            decision = "error"
            reason = "reader_error"
            observed = None
            age_s = None
            error_msg = "reader returned invalid result"[:300]
        elif rreason == "metric_not_registered":
            decision = "error"
            reason = "metric_not_registered"
            observed = value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
            if observed is not None:
                observed = float(observed)
            age_s = age if isinstance(age, (int, float)) and not isinstance(age, bool) else None
            if age_s is not None:
                age_s = float(age_s)
        else:
            try:
                v = None if value is None else float(value)
            except (TypeError, ValueError):
                v = None
            try:
                a = None if age is None else float(age)
            except (TypeError, ValueError):
                a = None
            observed = v
            age_s = a

            no_data = v is None or a is None or a > freshness_s
            if no_data:
                if on_no_data == "open":
                    decision = "fire"
                    reason = "no_data_open"
                else:
                    decision = "skip"
                    reason = "no_data_closed"
            else:
                try:
                    cmp_result = _compare(condition.op, v, condition.threshold)  # type: ignore[arg-type]
                except Exception:
                    cmp_result = False
                if cmp_result:
                    decision = "fire"
                    reason = "comparison_true"
                else:
                    decision = "skip"
                    reason = "comparison_false"

    reason_bounded = str(reason)[:200]
    detail_decision = {"fire": "fired", "skip": "skipped", "error": "error"}[decision]
    resolution = "fired" if decision == "fire" else "skipped"

    detail: dict[str, Any] = {
        "metric": condition.metric,
        "op": condition.op,
        "threshold": condition.threshold,
        "observed": observed,
        "decision": detail_decision,
        "reason": reason_bounded,
        "age_s": age_s,
        "on_no_data": on_no_data,
        "resolution": resolution,
    }
    if error_msg:
        detail["error"] = str(error_msg)[:300]

    # Best-effort whole-JSON bound: trim reason until it fits (never raise).
    try:
        while len(json.dumps({"condition": detail}, separators=(",", ":"))) > 900 and len(detail.get("reason", "")) > 0:
            detail["reason"] = detail["reason"][:-1]
    except Exception:  # pragma: no cover - defensive
        pass

    return ConditionDecision(
        decision=decision,
        observed=observed,
        reason=reason_bounded,
        age_s=age_s,
        detail=detail,
    )


def detail_json(detail: dict) -> str:
    try:
        if not isinstance(detail, dict):
            detail = {}
        s = json.dumps({"condition": detail}, separators=(",", ":"), default=str)
    except Exception:
        s = DETAIL_SENTINEL + "{}"
    if not s.startswith(DETAIL_SENTINEL):
        s = DETAIL_SENTINEL + s
    if len(s) > 900:
        s = s[:900]
    if not s.startswith(DETAIL_SENTINEL):
        s = DETAIL_SENTINEL
    return s


def parse_detail(text: str | None) -> dict | None:
    if not text or not isinstance(text, str):
        return None
    if not text.startswith(DETAIL_SENTINEL):
        return None
    try:
        data = json.loads(text)
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    val = data.get("condition")
    if not isinstance(val, dict):
        return None
    return val


def bypass_detail(condition: ScheduleCondition) -> dict:
    return {
        "metric": condition.metric,
        "op": condition.op,
        "threshold": condition.threshold,
        "observed": None,
        "decision": "fired",
        "reason": "manual_bypass",
        "age_s": None,
        "on_no_data": condition.on_no_data,
        "resolution": "fired",
        "bypassed": "manual",
    }
