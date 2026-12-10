"""Declarative alert RULES — the config surface of the metric-threshold
alert engine (host-resource commission, part B / module M2).

WHAT LIVES HERE
---------------

* :class:`AlertRule` — the FROZEN rule model (one declarative threshold
  rule per host metric);
* :data:`DEFAULT_RULES` — exactly TWO in-code rules (the disk-used
  critical / warning pair on ``ensemble_disk_used_ratio``);
* :func:`load_rules` — the LOUD config loader (an operator JSON file
  REPLACES the defaults; every violation is a typed, named error);
* :class:`MetricAlertConfigError` — THE typed config error;
* :func:`render_message` — the pure template renderer.

REPLACE SEMANTICS (documented contract)
---------------------------------------

When ``ENSEMBLE_METRIC_ALERTS_FILE`` (or the explicit ``path`` argument)
is set, the JSON object ``{"rules": [...]}`` **REPLACES** the defaults
wholesale — it is not a merge, not an overlay: the file is the whole
rule set.  ``{"rules": []}`` therefore DISABLES ALL alerting (a legal,
documented posture: the engine runs with an empty rule set and emits
nothing).  An explicit ``path`` argument wins over the env var; with
neither set the loader returns :data:`DEFAULT_RULES`.

LOUD VALIDATION (the load-time contract)
----------------------------------------

Every rule — file-loaded AND the in-code defaults — is validated against
the SAME closed sets, and the FIRST violation raises
:class:`MetricAlertConfigError` naming the ``rule_id`` and the ``field``:

* unknown metric name (not in ``valid_metric_names``);
* unrecognised ``op`` (the closed set is ``gt|gte|lt|lte``);
* non-numeric / non-finite ``threshold`` (``NaN`` and infinities are
  refused — an infinite threshold can never fire or always fires, and
  both are config smells, not configuration);
* unknown ``severity`` (the closed set ``minor|major|critical`` — the
  anomaly service REFUSES out-of-set severities, so a bad tier must be
  caught at load, not at emit);
* unknown ``category`` — validated against the closed anomaly
  vocabulary (:func:`daemon.services.anomaly_vocab.resolve_anomaly_categories`);
* negative ``for_s`` / ``cooldown_s``;
* duplicate ``rule_id``;
* unknown template placeholder (the allowed set is exactly
  ``{value}`` ``{threshold}`` ``{metric}`` ``{size_gib}`` ``{used_gib}``
  ``{avail_gib}``, validated with :meth:`string.Formatter.parse`);
* a missing required field, an unknown key, or a non-bool ``enabled``.

Validating the DEFAULTS too is deliberate: the defaults name
``ensemble_disk_used_ratio``, and if that metric ever drifts away from
the names the sampler actually publishes, the load fails LOUDLY at
boot instead of silently never firing.  M3 (the wiring module) passes
``valid_metric_names`` from the boot-successful sampler — rules load
only when the sampler exists (see the package docstring for the
gating posture).

IMPORT PURITY
-------------

This module is IMPORT-PURE: importing it registers NO metric and starts
NO thread.  The category vocabulary is resolved AT THE POINT OF USE
(inside :func:`load_rules`) — importing the wiring package executes the
W1–W5 registrations, so the vocabulary call is deferred exactly the way
:mod:`daemon.services.anomaly_vocab` and the observability lane defer
it.  Nothing in this module calls ``register_family_metric`` and no
exposition surface is added here: the alert engine is a CONSUMER of
published readings, never a producer.
"""

from __future__ import annotations

import json
import logging
import math
import operator
import os
import string
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping

logger = logging.getLogger(__name__)

#: The env var that points the loader at an operator rule file.
ALERTS_FILE_ENV_VAR = "ENSEMBLE_METRIC_ALERTS_FILE"

#: The closed operator set (the four comparison ops a rule may declare).
OPS: dict[str, Callable[[float, float], bool]] = {
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le,
}

#: The closed severity set (mirrors the anomaly service's tier
#: vocabulary — an out-of-set tier is a typed refusal on the accept
#: path, so the load must catch it).
SEVERITIES: tuple[str, ...] = ("minor", "major", "critical")

#: The allowed template placeholders.  ``{value}`` / ``{threshold}`` /
#: ``{metric}`` are merged by the engine on every render; the rest are
#: PER-METRIC EXTRAS supplied through ``render_context`` (a missing
#: extras key at render time falls back to a plain message — it never
#: crashes the tick).
ALLOWED_PLACEHOLDERS: frozenset[str] = frozenset(
    {"value", "threshold", "metric", "size_gib", "used_gib", "avail_gib"}
)

#: The required keys of a file-loaded rule object.  ``enabled`` is
#: OPTIONAL (defaults ``True``); every other key is required.
_REQUIRED_KEYS: tuple[str, ...] = (
    "rule_id",
    "metric",
    "op",
    "threshold",
    "for_s",
    "severity",
    "category",
    "message",
    "cooldown_s",
)

#: The keys a file-loaded rule object may carry (required + optional).
_ALLOWED_KEYS: frozenset[str] = frozenset(_REQUIRED_KEYS) | {"enabled"}


class MetricAlertConfigError(Exception):
    """A rule configuration is invalid — raised LOUDLY at load.

    The message ALWAYS names the offending ``rule_id`` and ``field``
    (the file-level errors name the file and the structural problem
    instead).  The loader fails on the FIRST violation: a partial rule
    set is never installed.
    """


@dataclass(frozen=True)
class AlertRule:
    """ONE declarative threshold rule.

    Attributes:
        rule_id: The stable identifier (also the dedupe/journal key).
        metric: The published metric name this rule watches.
        op: One of ``gt|gte|lt|lte`` (:data:`OPS`).
        threshold: The comparison bound.
        for_s: The debounce — the predicate must hold CONTINUOUSLY for
            this many seconds before FIRING (a single spike never
            fires; a missing reading breaks the streak).
        severity: ``minor|major|critical`` (:data:`SEVERITIES`).
        category: A category of the CLOSED anomaly vocabulary.
        message: The render template (placeholders validated at load).
        cooldown_s: The minimum spacing between two ANOMALY emissions
            of this rule (gates (re-)firing and unknown-anomaly
            emissions; a RESOLVED emission bypasses it).
        enabled: A disabled rule is skipped by the engine entirely
            (no state, no journal, no emission).
    """

    rule_id: str
    metric: str
    op: str
    threshold: float
    for_s: float
    severity: str
    category: str
    message: str
    cooldown_s: float
    enabled: bool = True

    def applies(self, reading: float) -> bool:
        """Apply the rule's comparison to ONE reading."""
        return OPS[self.op](reading, self.threshold)


#: The TWO default rules, in code, exactly as commissioned:
#: a critical tier at 0.95 and a major tier at 0.90 on the disk-used
#: ratio, both debounced 300 s and cooldown-bounded to one anomaly per
#: hour.  The message template names ``{value}`` (the ratio) and
#: ``{avail_gib}`` (a per-metric extra the sampler's render context
#: supplies — a missing extra falls back to the plain message).
DEFAULT_RULES: tuple[AlertRule, ...] = (
    AlertRule(
        rule_id="disk-used-critical",
        metric="ensemble_disk_used_ratio",
        op="gt",
        threshold=0.95,
        for_s=300.0,
        severity="critical",
        category="resource-exhaustion",
        message="volume at {value:.2%} used ({avail_gib:.1f} GiB free)",
        cooldown_s=3600.0,
    ),
    AlertRule(
        rule_id="disk-used-warning",
        metric="ensemble_disk_used_ratio",
        op="gt",
        threshold=0.90,
        for_s=300.0,
        severity="major",
        category="resource-exhaustion",
        message="volume at {value:.2%} used ({avail_gib:.1f} GiB free)",
        cooldown_s=3600.0,
    ),
)


def _resolve_categories() -> tuple[str, ...]:
    """Resolve the closed anomaly category vocabulary (point of use).

    Delegates to :func:`daemon.services.anomaly_vocab.resolve_anomaly_categories`
    — THE canonical resolver.  The wiring import is deferred to here so
    importing this module (or the whole ``alerting`` package) registers
    nothing.
    """
    from daemon.services.anomaly_vocab import resolve_anomaly_categories

    return resolve_anomaly_categories()


def _validate_template(rule_id: str, template: str) -> None:
    """Validate ONE message template against the allowed placeholders.

    Uses :meth:`string.Formatter.parse` — a malformed format string or
    a placeholder outside :data:`ALLOWED_PLACEHOLDERS` is a load-time
    error naming the rule and the field.
    """
    try:
        parsed = list(string.Formatter().parse(template))
    except ValueError as err:
        raise MetricAlertConfigError(
            f"rule {rule_id!r}: field 'message': malformed template "
            f"({err})"
        ) from err
    for _literal, field_name, _spec, _conversion in parsed:
        if not field_name:
            continue  # literal text between placeholders
        # Attribute / index access ("{value.0}") never matches the
        # closed set — the field_name keeps the accessor suffix.
        if field_name not in ALLOWED_PLACEHOLDERS:
            raise MetricAlertConfigError(
                f"rule {rule_id!r}: field 'message': unknown template "
                f"placeholder {field_name!r} (allowed: "
                f"{sorted(ALLOWED_PLACEHOLDERS)})"
            )


def _validate_rule(
    rule: AlertRule,
    *,
    valid_metric_names: frozenset[str],
    categories: tuple[str, ...],
    seen_ids: set[str],
) -> None:
    """Validate ONE rule against the closed sets — the FIRST violation
    raises :class:`MetricAlertConfigError` naming rule_id + field."""
    rid = rule.rule_id

    if not isinstance(rid, str) or not rid.strip():
        raise MetricAlertConfigError(
            "rule: field 'rule_id': must be a non-empty string"
        )
    if rid in seen_ids:
        raise MetricAlertConfigError(
            f"rule {rid!r}: field 'rule_id': duplicate rule_id"
        )
    seen_ids.add(rid)

    if rule.metric not in valid_metric_names:
        raise MetricAlertConfigError(
            f"rule {rid!r}: field 'metric': unknown metric name "
            f"{rule.metric!r} (not in valid_metric_names)"
        )
    if rule.op not in OPS:
        raise MetricAlertConfigError(
            f"rule {rid!r}: field 'op': unrecognised op {rule.op!r} "
            f"(allowed: {sorted(OPS)})"
        )
    threshold = rule.threshold
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, (int, float))
        or not math.isfinite(float(threshold))
    ):
        raise MetricAlertConfigError(
            f"rule {rid!r}: field 'threshold': must be a finite number, "
            f"got {threshold!r}"
        )
    if rule.severity not in SEVERITIES:
        raise MetricAlertConfigError(
            f"rule {rid!r}: field 'severity': unknown severity "
            f"{rule.severity!r} (allowed: {list(SEVERITIES)})"
        )
    if rule.category not in categories:
        raise MetricAlertConfigError(
            f"rule {rid!r}: field 'category': unknown category "
            f"{rule.category!r} (closed vocabulary: {list(categories)})"
        )
    for name in ("for_s", "cooldown_s"):
        value = getattr(rule, name)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or value < 0
        ):
            raise MetricAlertConfigError(
                f"rule {rid!r}: field {name!r}: must be a non-negative "
                f"finite number, got {value!r}"
            )
    if not isinstance(rule.message, str) or not rule.message.strip():
        raise MetricAlertConfigError(
            f"rule {rid!r}: field 'message': must be a non-empty string"
        )
    _validate_template(rid, rule.message)
    if not isinstance(rule.enabled, bool):
        raise MetricAlertConfigError(
            f"rule {rid!r}: field 'enabled': must be a bool, "
            f"got {rule.enabled!r}"
        )


def _rule_from_obj(obj: Any, index: int) -> AlertRule:
    """Build ONE :class:`AlertRule` from a file-loaded JSON object.

    Structural problems (non-object entries, missing required fields,
    unknown keys, non-bool ``enabled``) raise
    :class:`MetricAlertConfigError` naming the entry's ``rule_id`` when
    one is readable, else its list index.
    """
    if not isinstance(obj, dict):
        raise MetricAlertConfigError(
            f"rules[{index}]: field '(entry)': must be a JSON object, "
            f"got {type(obj).__name__}"
        )
    rid_raw = obj.get("rule_id")
    rid = rid_raw if isinstance(rid_raw, str) and rid_raw.strip() else (
        f"(rules[{index}])"
    )
    missing = [k for k in _REQUIRED_KEYS if k not in obj]
    if missing:
        raise MetricAlertConfigError(
            f"rule {rid!r}: field {missing[0]!r}: missing required field"
        )
    unknown = [k for k in obj if k not in _ALLOWED_KEYS]
    if unknown:
        raise MetricAlertConfigError(
            f"rule {rid!r}: field {unknown[0]!r}: unknown key "
            f"(allowed: {sorted(_ALLOWED_KEYS)})"
        )
    for name in ("metric", "op", "severity", "category", "message"):
        if not isinstance(obj[name], str):
            raise MetricAlertConfigError(
                f"rule {rid!r}: field {name!r}: must be a string, "
                f"got {type(obj[name]).__name__}"
            )
    try:
        rule = AlertRule(
            rule_id=obj["rule_id"],
            metric=obj["metric"],
            op=obj["op"],
            threshold=obj["threshold"],
            for_s=obj["for_s"],
            severity=obj["severity"],
            category=obj["category"],
            message=obj["message"],
            cooldown_s=obj["cooldown_s"],
            enabled=obj.get("enabled", True),
        )
    except TypeError as err:
        raise MetricAlertConfigError(
            f"rule {rid!r}: field '(entry)': malformed rule ({err})"
        ) from err
    return rule


def load_rules(
    *,
    path: str | None = None,
    valid_metric_names: Iterable[str],
) -> tuple[AlertRule, ...]:
    """Load the alert rules — defaults, or a REPLACING operator file.

    Args:
        path: An explicit rule-file path.  When ``None``, the env var
            :data:`ALERTS_FILE_ENV_VAR` decides; when BOTH are set the
            explicit ``path`` wins.  When NEITHER is set, the in-code
            :data:`DEFAULT_RULES` are returned (validated like any
            other rule set).
        valid_metric_names: The metric names the sampler actually
            publishes (M3 passes the boot-successful sampler's names).
            A rule naming anything else is a load-time error.

    Returns:
        The validated rule tuple (only enabled-aware :class:`AlertRule`
        objects; disabled rules stay in the tuple and are skipped by
        the engine).

    Raises:
        MetricAlertConfigError: On ANY violation — a missing/unreadable
            file, a malformed JSON body, a non-object top level, a
            missing/unknown-typed ``rules`` key, or any per-rule
            validation failure (see the module docstring).  The loader
            never falls back to the defaults when a file was ASKED for:
            a silently-defaulting alert engine is a silently-dead one.
    """
    names = frozenset(valid_metric_names)
    file_path = path if path is not None else os.environ.get(
        ALERTS_FILE_ENV_VAR
    )
    if file_path is None:
        rules = DEFAULT_RULES
        logger.debug(
            "metric-alerts: no %s set — using the %d in-code default rule(s)",
            ALERTS_FILE_ENV_VAR, len(rules),
        )
    else:
        rules = _load_rules_file(file_path)
    categories = _resolve_categories()
    seen_ids: set[str] = set()
    for rule in rules:
        _validate_rule(
            rule,
            valid_metric_names=names,
            categories=categories,
            seen_ids=seen_ids,
        )
    return tuple(rules)


def _load_rules_file(file_path: str) -> tuple[AlertRule, ...]:
    """Read + structurally parse the operator rule file (REPLACE
    semantics — the file is the whole rule set)."""
    try:
        with open(file_path, "r", encoding="utf-8") as fh:
            body = json.load(fh)
    except OSError as err:
        raise MetricAlertConfigError(
            f"metric alerts file {file_path!r}: unreadable ({err})"
        ) from err
    except json.JSONDecodeError as err:
        raise MetricAlertConfigError(
            f"metric alerts file {file_path!r}: malformed JSON ({err})"
        ) from err
    if not isinstance(body, dict):
        raise MetricAlertConfigError(
            f"metric alerts file {file_path!r}: top level must be a JSON "
            f"object with a 'rules' key, got {type(body).__name__}"
        )
    if "rules" not in body:
        raise MetricAlertConfigError(
            f"metric alerts file {file_path!r}: missing the 'rules' key "
            f"(the object must be {{\"rules\": [...]}})"
        )
    entries = body["rules"]
    if not isinstance(entries, list):
        raise MetricAlertConfigError(
            f"metric alerts file {file_path!r}: field 'rules': must be a "
            f"JSON array, got {type(entries).__name__}"
        )
    rules = tuple(_rule_from_obj(obj, i) for i, obj in enumerate(entries))
    logger.info(
        "metric-alerts: loaded %d rule(s) from %s (REPLACES the defaults)",
        len(rules), file_path,
    )
    return rules


def render_message(
    rule: AlertRule,
    value: float | None,
    extras: Mapping[str, float] | None = None,
) -> str:
    """Render ONE rule's message template.

    ``{value}`` / ``{threshold}`` / ``{metric}`` are always merged;
    ``extras`` carries the per-metric fields (``size_gib`` /
    ``used_gib`` / ``avail_gib``).  A MISSING extras key raises
    ``KeyError`` — the CALLER (the engine) catches it, logs once and
    falls back to a plain message; the tick never dies on a template.
    """
    fields: dict[str, Any] = {
        "value": value,
        "threshold": rule.threshold,
        "metric": rule.metric,
    }
    if extras:
        fields.update(extras)
    return rule.message.format(**fields)


def plain_message(rule: AlertRule, value: float | None) -> str:
    """The FALLBACK message (template render failed) — always safe."""
    return (
        f"{rule.metric} {rule.op} {rule.threshold} breached "
        f"(value {value})"
    )
