"""The metric-alert RULES pack (host-resource commission, module M2).

The pins are the config-contract pins:

* the TWO default rules exist with EXACT thresholds / severities /
  categories / for_s / cooldown (the commission's frozen values);
* the loader's REPLACE semantics — the file IS the whole rule set and
  ``{"rules": []}`` disables all alerting;
* LOUD validation — every violation raises the typed
  ``MetricAlertConfigError`` naming the rule_id and the field;
* the template contract — placeholders validated at load with
  ``string.Formatter.parse``, rendered with per-metric extras, and a
  missing extras key is a CALLER-caught fallback, never a crash.

Standalone: no live PG, no daemon, no registry writes (the vocabulary
resolution is the loader's own point-of-use call).
"""

from __future__ import annotations

import json
import logging

import pytest

from daemon.services.metrics_query.alerting import (
    ALERTS_FILE_ENV_VAR,
    ALLOWED_PLACEHOLDERS,
    DEFAULT_RULES,
    OPS,
    SEVERITIES,
    AlertRule,
    MetricAlertConfigError,
    load_rules,
    plain_message,
    render_message,
)
from daemon.services.anomaly_vocab import resolve_anomaly_categories

#: The metric name the default rules watch (the sampler's host gauge).
DISK_METRIC = "ensemble_disk_used_ratio"


def _rule_file(tmp_path, rules, name="alerts.json"):
    """Write ONE rule file (the JSON object form the loader expects)."""
    path = tmp_path / name
    path.write_text(json.dumps({"rules": rules}), encoding="utf-8")
    return str(path)


def _file_rule(**overrides):
    """A VALID file rule (overridable per-field) on the disk metric."""
    base = {
        "rule_id": "op-critical",
        "metric": DISK_METRIC,
        "op": "gt",
        "threshold": 0.95,
        "for_s": 300,
        "severity": "critical",
        "category": "resource-exhaustion",
        "message": "volume at {value:.2%} ({avail_gib:.1f} GiB free)",
        "cooldown_s": 3600,
    }
    base.update(overrides)
    return base


class TestDefaultRules:
    def test_exactly_two_defaults_exist(self) -> None:
        """The commission freezes TWO in-code rules, nothing more."""
        assert len(DEFAULT_RULES) == 2
        assert [r.rule_id for r in DEFAULT_RULES] == [
            "disk-used-critical",
            "disk-used-warning",
        ]

    def test_the_critical_default_is_exact(self) -> None:
        """(a) disk-used-critical — every field verbatim."""
        rule = DEFAULT_RULES[0]
        assert rule.metric == "ensemble_disk_used_ratio"
        assert rule.op == "gt"
        assert rule.threshold == 0.95
        assert rule.for_s == 300
        assert rule.severity == "critical"
        assert rule.category == "resource-exhaustion"
        assert rule.cooldown_s == 3600
        assert rule.message == (
            "volume at {value:.2%} used ({avail_gib:.1f} GiB free)"
        )
        assert rule.enabled is True

    def test_the_warning_default_is_exact(self) -> None:
        """(b) disk-used-warning — the SAME metric, the 0.90 tier."""
        rule = DEFAULT_RULES[1]
        assert rule.metric == "ensemble_disk_used_ratio"
        assert rule.op == "gt"
        assert rule.threshold == 0.90
        assert rule.for_s == 300
        assert rule.severity == "major"
        assert rule.category == "resource-exhaustion"
        assert rule.cooldown_s == 3600
        assert rule.message == (
            "volume at {value:.2%} used ({avail_gib:.1f} GiB free)"
        )
        assert rule.enabled is True

    def test_the_defaults_validate_against_their_own_metric(self) -> None:
        """The defaults load cleanly when the sampler publishes the
        disk gauge — the load contract M3 relies on."""
        rules = load_rules(valid_metric_names=[DISK_METRIC, "other.metric"])
        assert rules == DEFAULT_RULES

    def test_the_default_category_is_in_the_closed_vocabulary(self) -> None:
        """The defaults' category is a LIVE closed-vocabulary member
        (not just a string that looks like one)."""
        assert DEFAULT_RULES[0].category in resolve_anomaly_categories()


class TestLoadRulesDefaults:
    def test_no_file_and_no_env_returns_the_defaults(self, monkeypatch) -> None:
        """With neither the env var nor an explicit path, the loader
        returns the in-code defaults."""
        monkeypatch.delenv(ALERTS_FILE_ENV_VAR, raising=False)
        assert load_rules(valid_metric_names=[DISK_METRIC]) == DEFAULT_RULES

    def test_the_env_var_names_the_file(self, tmp_path, monkeypatch) -> None:
        """The env var points the loader at the operator file."""
        path = _rule_file(tmp_path, [_file_rule(rule_id="env-loaded")])
        monkeypatch.setenv(ALERTS_FILE_ENV_VAR, path)
        rules = load_rules(valid_metric_names=[DISK_METRIC])
        assert [r.rule_id for r in rules] == ["env-loaded"]

    def test_an_explicit_path_wins_over_the_env_var(
        self, tmp_path, monkeypatch
    ) -> None:
        """When both are set, the explicit ``path`` argument wins."""
        env_path = _rule_file(tmp_path, [_file_rule(rule_id="from-env")],
                              name="env.json")
        arg_path = _rule_file(tmp_path, [_file_rule(rule_id="from-arg")],
                              name="arg.json")
        monkeypatch.setenv(ALERTS_FILE_ENV_VAR, env_path)
        rules = load_rules(path=arg_path, valid_metric_names=[DISK_METRIC])
        assert [r.rule_id for r in rules] == ["from-arg"]


class TestLoadRulesReplaceSemantics:
    def test_the_file_replaces_the_defaults_wholesale(self, tmp_path) -> None:
        """REPLACE, not merge: the file IS the whole rule set."""
        path = _rule_file(
            tmp_path,
            [_file_rule(rule_id="only-one", threshold=0.99)],
        )
        rules = load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert len(rules) == 1
        assert rules[0].rule_id == "only-one"
        assert rules[0].threshold == 0.99
        assert DEFAULT_RULES not in (rules,)

    def test_an_empty_rules_array_disables_all(self, tmp_path) -> None:
        """``{"rules": []}`` is a legal, documented posture: no rules."""
        path = _rule_file(tmp_path, [])
        assert load_rules(path=path, valid_metric_names=[DISK_METRIC]) == ()

    def test_a_loaded_file_rule_is_an_alert_rule_with_enabled(
        self, tmp_path
    ) -> None:
        """``enabled`` is optional (default True) and honoured."""
        path = _rule_file(
            tmp_path,
            [_file_rule(rule_id="off", enabled=False)],
        )
        rules = load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert rules[0].enabled is False


class TestLoadRulesLoud:
    """Every violation is a TYPED, NAMED error — the loader never
    falls back to the defaults when a file was asked for."""

    def test_a_typo_metric_name_surfaces_loudly(self, tmp_path) -> None:
        """The acceptance pin: an unknown metric name names the rule
        and the field."""
        path = _rule_file(
            tmp_path, [_file_rule(metric="ensemble_disk_used_rato")]
        )
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        message = str(err.value)
        assert "op-critical" in message
        assert "metric" in message
        assert "ensemble_disk_used_rato" in message

    def test_an_unrecognised_op_is_refused(self, tmp_path) -> None:
        path = _rule_file(tmp_path, [_file_rule(op="between")])
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "op-critical" in str(err.value)
        assert "op" in str(err.value)

    def test_a_non_numeric_threshold_is_refused(self, tmp_path) -> None:
        path = _rule_file(tmp_path, [_file_rule(threshold="high")])
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "threshold" in str(err.value)

    def test_a_nan_threshold_is_refused(self, tmp_path) -> None:
        """A real JSON ``NaN`` float (Python's json round-trips it) is
        non-finite — refused."""
        path = _rule_file(tmp_path, [_file_rule(threshold=float("nan"))])
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "threshold" in str(err.value)

    def test_an_infinite_threshold_is_refused(self, tmp_path) -> None:
        """An infinite threshold can never fire or always fires —
        both are config smells; refused (superset of the NaN pin)."""
        path = _rule_file(tmp_path, [_file_rule(threshold=float("inf"))])
        with pytest.raises(MetricAlertConfigError):
            load_rules(path=path, valid_metric_names=[DISK_METRIC])

    def test_a_bool_threshold_is_refused(self, tmp_path) -> None:
        """A bool is not a number (it is an int subtype — pinned)."""
        path = _rule_file(tmp_path, [_file_rule(threshold=True)])
        with pytest.raises(MetricAlertConfigError):
            load_rules(path=path, valid_metric_names=[DISK_METRIC])

    def test_an_unknown_severity_is_refused(self, tmp_path) -> None:
        """The anomaly accept path REFUSES out-of-set severities — the
        load must catch the tier, not the emit."""
        assert "fatal" not in SEVERITIES
        path = _rule_file(tmp_path, [_file_rule(severity="fatal")])
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "severity" in str(err.value)

    def test_an_unknown_category_is_refused(self, tmp_path) -> None:
        """The category is validated against the closed vocabulary."""
        path = _rule_file(
            tmp_path, [_file_rule(category="resource-exhaustions")]
        )
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "category" in str(err.value)
        assert "resource-exhaustions" in str(err.value)

    def test_a_negative_for_s_is_refused(self, tmp_path) -> None:
        path = _rule_file(tmp_path, [_file_rule(for_s=-1)])
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "for_s" in str(err.value)

    def test_a_negative_cooldown_is_refused(self, tmp_path) -> None:
        path = _rule_file(tmp_path, [_file_rule(cooldown_s=-30)])
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "cooldown_s" in str(err.value)

    def test_a_duplicate_rule_id_is_refused(self, tmp_path) -> None:
        path = _rule_file(
            tmp_path,
            [_file_rule(), _file_rule(threshold=0.99)],
        )
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "duplicate" in str(err.value)
        assert "op-critical" in str(err.value)

    def test_an_unknown_template_placeholder_is_refused(
        self, tmp_path
    ) -> None:
        path = _rule_file(
            tmp_path, [_file_rule(message="cpu {vcpu:.0f} hot")]
        )
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "vcpu" in str(err.value)
        assert "message" in str(err.value)

    def test_a_malformed_template_is_refused(self, tmp_path) -> None:
        path = _rule_file(tmp_path, [_file_rule(message="oops {value")])
        with pytest.raises(MetricAlertConfigError):
            load_rules(path=path, valid_metric_names=[DISK_METRIC])

    def test_an_attribute_placeholder_is_refused(self, tmp_path) -> None:
        """``{value.x}`` is not the closed placeholder ``value``."""
        path = _rule_file(tmp_path, [_file_rule(message="{value.x}")])
        with pytest.raises(MetricAlertConfigError):
            load_rules(path=path, valid_metric_names=[DISK_METRIC])

    def test_a_missing_required_field_is_refused(self, tmp_path) -> None:
        bad = _file_rule()
        del bad["severity"]
        path = _rule_file(tmp_path, [bad])
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "severity" in str(err.value)
        assert "missing" in str(err.value)

    def test_an_unknown_key_is_refused(self, tmp_path) -> None:
        """Strict parsing: an unknown key is a loud error (the whole
        design is loud), not a silently ignored field."""
        path = _rule_file(tmp_path, [_file_rule(extra_field=1)])
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "extra_field" in str(err.value)

    def test_a_non_bool_enabled_is_refused(self, tmp_path) -> None:
        path = _rule_file(tmp_path, [_file_rule(enabled="yes")])
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=path, valid_metric_names=[DISK_METRIC])
        assert "enabled" in str(err.value)

    def test_a_non_object_entry_is_refused(self, tmp_path) -> None:
        path = _rule_file(tmp_path, ["disk-used-critical"])
        with pytest.raises(MetricAlertConfigError):
            load_rules(path=path, valid_metric_names=[DISK_METRIC])

    def test_an_unreadable_file_is_refused(self, tmp_path) -> None:
        with pytest.raises(MetricAlertConfigError):
            load_rules(
                path=str(tmp_path / "does-not-exist.json"),
                valid_metric_names=[DISK_METRIC],
            )

    def test_malformed_json_is_refused(self, tmp_path) -> None:
        path = tmp_path / "broken.json"
        path.write_text('{"rules": [', encoding="utf-8")
        with pytest.raises(MetricAlertConfigError):
            load_rules(path=str(path), valid_metric_names=[DISK_METRIC])

    def test_a_non_object_top_level_is_refused(self, tmp_path) -> None:
        path = tmp_path / "list.json"
        path.write_text("[]", encoding="utf-8")
        with pytest.raises(MetricAlertConfigError):
            load_rules(path=str(path), valid_metric_names=[DISK_METRIC])

    def test_a_missing_rules_key_is_refused(self, tmp_path) -> None:
        path = tmp_path / "nolabel.json"
        path.write_text('{"alerts": []}', encoding="utf-8")
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(path=str(path), valid_metric_names=[DISK_METRIC])
        assert "rules" in str(err.value)

    def test_a_non_array_rules_value_is_refused(self, tmp_path) -> None:
        path = tmp_path / "obj.json"
        path.write_text('{"rules": {}}', encoding="utf-8")
        with pytest.raises(MetricAlertConfigError):
            load_rules(path=str(path), valid_metric_names=[DISK_METRIC])

    def test_the_defaults_fail_loudly_without_their_metric(self) -> None:
        """Validating the DEFAULTS too is deliberate: a metric rename
        that drifts away from the rules fails at LOAD, not silently."""
        with pytest.raises(MetricAlertConfigError) as err:
            load_rules(valid_metric_names=["some.other.metric"])
        assert "ensemble_disk_used_ratio" in str(err.value)


class TestTemplateContract:
    def test_the_allowed_placeholder_set_is_frozen(self) -> None:
        """Exactly the six commissioned placeholders."""
        assert ALLOWED_PLACEHOLDERS == frozenset(
            {"value", "threshold", "metric", "size_gib", "used_gib",
             "avail_gib"}
        )

    def test_the_op_set_is_frozen(self) -> None:
        assert set(OPS) == {"gt", "gte", "lt", "lte"}

    def test_the_severity_set_is_frozen(self) -> None:
        assert SEVERITIES == ("minor", "major", "critical")

    def test_render_merges_value_threshold_metric_with_extras(self) -> None:
        rule = DEFAULT_RULES[0]
        text = render_message(rule, 0.97, {"avail_gib": 12.5})
        assert text == "volume at 97.00% used (12.5 GiB free)"

    def test_render_without_extras_raises_key_error(self) -> None:
        """The engine (not the renderer) owns the fallback: a missing
        extras key raises ``KeyError`` to the caller."""
        rule = DEFAULT_RULES[0]
        with pytest.raises(KeyError):
            render_message(rule, 0.97, None)

    def test_the_plain_fallback_message_is_always_safe(self) -> None:
        rule = DEFAULT_RULES[0]
        text = plain_message(rule, 0.97)
        assert "ensemble_disk_used_ratio" in text
        assert "gt" in text
        assert "0.95" in text
        assert "0.97" in text
        assert "{" not in text  # never a half-rendered template
