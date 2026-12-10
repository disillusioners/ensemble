#!/usr/bin/env python3
"""PACK: host_metrics_alert_behaviors — behaviors A-G for the host-resource
metric-threshold alert lane (sonic tester, commission host-resource-metrics-alerts).

Usage: python test/packs/host_metrics_alert_behaviors.py [repo-root] [behavior ...]
Runs against the given checkout (tip, base, or mutant). Prints one
BEHAVOR line per check and exits non-zero on any failure.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback

# Pack form: default to the repo root this pack lives in
# (test/packs/<pack>.py -> parents[2]); an explicit argv[1] overrides it
# (used by the mutation legs, which point the pack at a throwaway tree).
_ROOT_DEFAULT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = sys.argv[1] if len(sys.argv) > 1 else _ROOT_DEFAULT
sys.path.insert(0, ROOT)

from daemon.services.metrics_query.alerting.engine import (  # noqa: E402
    KIND_FIRING,
    KIND_RESOLVED,
    KIND_UNKNOWN,
    KIND_UNKNOWN_RECOVERED,
    STATE_FIRING,
    STATE_OK,
    STATE_UNKNOWN,
    MetricAlertEngine,
)
from daemon.services.metrics_query.alerting.rules import (  # noqa: E402
    DEFAULT_RULES,
    MetricAlertConfigError,
    load_rules,
)

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"BEHAVOR {name}: {'PASS' if cond else 'FAIL'} {detail}")
    return bool(cond)


def rule(for_s=0.0, cooldown=0.0, threshold=0.9, metric="m", rid="r"):
    from daemon.services.metrics_query.alerting.rules import AlertRule
    return AlertRule(
        rule_id=rid,
        metric=metric,
        op="gt",
        threshold=threshold,
        for_s=for_s,
        severity="major",
        category="resource-exhaustion",
        message="value {value:.2f} over {threshold}",
        cooldown_s=cooldown,
    )


def clocked():
    now = [0.0]
    return now, (lambda: now[0])


# ── A: for_s debounce ─────────────────────────────────────────────────────
def behavior_a():
    # A1: condition true < for_s does NOT fire; reaching for_s fires
    now, clk = clocked()
    e = MetricAlertEngine(rules=(rule(for_s=300.0),), clock=clk)
    now[0] = 0.0
    t0 = e.evaluate({"m": 0.99})
    now[0] = 299.0
    t299 = e.evaluate({"m": 0.99})
    now[0] = 300.0
    t300 = e.evaluate({"m": 0.99})
    check("A.short-streak-no-fire", t0 == [] and t299 == [], f"t0={t0} t299={t299}")
    check("A.reaching-for_s-fires", len(t300) == 1 and t300[0].kind == KIND_FIRING,
          f"emission={t300[0].kind if t300 else None} state={e.state_for('r')}")

    # A2: a missing reading breaks the streak (fresh full for_s needed)
    now, clk = clocked()
    e = MetricAlertEngine(rules=(rule(for_s=300.0),), clock=clk)
    now[0] = 0.0
    e.evaluate({"m": 0.99})
    now[0] = 100.0
    e.evaluate({"m": 0.99})
    now[0] = 150.0
    tm = e.evaluate({})            # missing -> UNKNOWN, streak broken
    now[0] = 151.0
    tr = e.evaluate({"m": 0.99})   # recovered -> fresh streak anchored at 151
    now[0] = 450.0                 # held = 299 < 300 -> must NOT fire
    t450 = e.evaluate({"m": 0.99})
    now[0] = 451.0                 # held = 300 -> fires
    t451 = e.evaluate({"m": 0.99})
    kinds = [t.kind for t in e.journal_snapshot()]
    check("A.missing-breaks-streak",
          tm == [] and tr == [] and t450 == [] and len(t451) == 1
          and t451[0].kind == KIND_FIRING and e.state_for("r") == STATE_FIRING,
          f"journal_kinds={kinds} t450={len(t450)} t451={len(t451)} state={e.state_for('r')}")


# ── B: cooldown ───────────────────────────────────────────────────────────
def behavior_b():
    now, clk = clocked()
    e = MetricAlertEngine(rules=(rule(for_s=0.0, cooldown=100.0),), clock=clk)
    now[0] = 0.0
    f1 = e.evaluate({"m": 0.99})            # fires, arms cooldown
    now[0] = 1.0
    res = e.evaluate({"m": 0.5})            # RESOLVED bypasses cooldown
    now[0] = 2.0
    j_before = len(e.journal_snapshot())
    f2 = e.evaluate({"m": 0.99})            # inside cooldown -> suppressed
    j_after = len(e.journal_snapshot())
    now[0] = 101.0
    f3 = e.evaluate({"m": 0.99})            # cooldown expired -> fires
    check("B.initial-fire", len(f1) == 1 and f1[0].kind == KIND_FIRING, f"f1={len(f1)}")
    check("B.refire-inside-cooldown-suppressed",
          f2 == [] and j_after == j_before,
          f"f2={f2} journal_delta={j_after - j_before}")
    check("B.refire-after-cooldown-fires",
          len(f3) == 1 and f3[0].kind == KIND_FIRING and e.state_for("r") == STATE_FIRING,
          f"f3={f3[0].kind if f3 else None} state={e.state_for('r')}")
    _ = res


# ── C: missing metric => UNKNOWN, never OK ────────────────────────────────
def behavior_c():
    # C1: missing from OK
    now, clk = clocked()
    e = MetricAlertEngine(rules=(rule(for_s=300.0),), clock=clk)
    now[0] = 0.0
    e0 = e.evaluate({})                      # absent key
    now[0] = 1.0
    e1 = e.evaluate({"m": None})             # None value
    now[0] = 300.0
    e300 = e.evaluate({})                    # hold reached for_s -> ONE unreadable anomaly
    j = e.journal_snapshot()
    check("C.missing-state-unknown",
          e.state_for("r") == STATE_UNKNOWN and len(j) == 1 and j[0].kind == KIND_UNKNOWN,
          f"state={e.state_for('r')} journal={[t.kind for t in j]}")
    check("C.missing-never-ok",
          all(t.kind not in (KIND_RESOLVED,) for t in j) and e0 == [] and e1 == [],
          f"e0={e0} e1={e1}")
    check("C.unreadable-anomaly-at-for_s",
          len(e300) == 1 and e300[0].kind == KIND_UNKNOWN
          and "metric unreadable" in e300[0].description,
          f"e300={[(t.kind, t.description) for t in e300]}")
    # exactly ONE per entry: another missing tick emits nothing new
    now[0] = 301.0
    e301 = e.evaluate({})
    check("C.unreadable-once-per-entry", e301 == [], f"e301={e301}")

    # C2: non-numeric reading is missing too (never silently fine)
    now, clk = clocked()
    e = MetricAlertEngine(rules=(rule(for_s=0.0),), clock=clk)
    now[0] = 0.0
    e.evaluate({"m": "0.99"})                # string is not a reading
    e.evaluate({"m": True})                  # bool is not a reading
    j = e.journal_snapshot()
    check("C.non-numeric-is-unknown",
          e.state_for("r") == STATE_UNKNOWN and len(j) == 1
          and j[0].kind == KIND_UNKNOWN and all(t.kind != KIND_FIRING for t in j),
          f"state={e.state_for('r')} journal={[t.kind for t in j]}")

    # C3: missing while FIRING => UNKNOWN, NEVER a false RESOLVED
    now, clk = clocked()
    e = MetricAlertEngine(rules=(rule(for_s=0.0),), clock=clk)
    now[0] = 0.0
    e.evaluate({"m": 0.99})
    now[0] = 1.0
    out = e.evaluate({})
    j = e.journal_snapshot()
    check("C.missing-while-firing-no-false-resolved",
          e.state_for("r") == STATE_UNKNOWN
          and [t.kind for t in j] == [KIND_FIRING, KIND_UNKNOWN]
          and all(t.kind != KIND_RESOLVED for t in j)
          and all(t.kind == KIND_UNKNOWN for t in out),
          f"state={e.state_for('r')} journal={[t.kind for t in j]} emissions={[t.kind for t in out]}")


# ── D: RESOLVED duration_s + value at each transition ─────────────────────
def behavior_d():
    now, clk = clocked()
    e = MetricAlertEngine(rules=(rule(for_s=0.0),), clock=clk)
    now[0] = 0.0
    f = e.evaluate({"m": 0.99})
    now[0] = 10.0
    r = e.evaluate({"m": 0.5})
    j = e.journal_snapshot()
    ok = (
        len(f) == 1 and len(r) == 1
        and f[0].kind == KIND_FIRING and f[0].value == 0.99 and f[0].at == 0.0
        and r[0].kind == KIND_RESOLVED and r[0].value == 0.5
        and r[0].duration_s == 10.0 and r[0].at == 10.0
        and [t.kind for t in j] == [KIND_FIRING, KIND_RESOLVED]
        and j[0].value == 0.99 and j[1].value == 0.5
    )
    check("D.resolved-duration-and-values", ok,
          f"firing(value={f[0].value if f else None},at={f[0].at if f else None}) "
          f"resolved(value={r[0].value if r else None},at={r[0].at if r else None},"
          f"duration_s={r[0].duration_s if r else None}) journal_values={[t.value for t in j]}")


# ── E: typo'd metric name surfaces LOUDLY at load ─────────────────────────
def behavior_e():
    from daemon.services.metrics_query.wiring.w6 import HOST_METRIC_NAMES
    typo = {
        "rules": [
            {
                "rule_id": "disk-typo",
                "metric": "ensemble_disk_used_ration",  # typo
                "op": "gt",
                "threshold": 0.95,
                "for_s": 300,
                "severity": "critical",
                "category": "resource-exhaustion",
                "message": "volume at {value:.2%} used",
                "cooldown_s": 3600,
            }
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "rules.json")
        with open(p, "w") as fh:
            json.dump(typo, fh)
        try:
            load_rules(path=p, valid_metric_names=HOST_METRIC_NAMES)
            check("E.typo-metric-loud-load", False, "no exception raised")
        except MetricAlertConfigError as exc:
            msg = str(exc)
            ok = (
                "disk-typo" in msg
                and "metric" in msg
                and "ensemble_disk_used_ration" in msg
                and type(exc) is MetricAlertConfigError
            )
            check("E.typo-metric-loud-load", ok, f"{type(exc).__name__}: {msg}")
        except Exception as exc:  # wrong error type
            check("E.typo-metric-loud-load", False, f"WRONG TYPE {type(exc).__name__}: {exc}")
        # env-var route, same loud failure
        os.environ["ENSEMBLE_METRIC_ALERTS_FILE"] = p
        try:
            load_rules(valid_metric_names=HOST_METRIC_NAMES)
            check("E.typo-via-env-var", False, "no exception raised")
        except MetricAlertConfigError as exc:
            check("E.typo-via-env-var",
                  "ensemble_disk_used_ration" in str(exc) and "metric" in str(exc),
                  f"{type(exc).__name__}: {exc}")
        finally:
            os.environ.pop("ENSEMBLE_METRIC_ALERTS_FILE", None)


# ── F: used_ratio == used/size, != df Use%/100 (fake statvfs) ─────────────
def behavior_f():
    import daemon.services.metrics_query.wiring.w6 as w6

    class FakeStat:
        # reserved blocks: f_bavail (100) < f_bfree (200)
        f_blocks = 1000
        f_bfree = 200
        f_bavail = 100
        f_frsize = 4096

    size = 1000 * 4096
    used = (1000 - 200) * 4096
    avail = 100 * 4096
    expected_ratio = used / size                      # 0.8 exactly
    df_use_pct = used / (used + avail)                # 0.888... = df Use%/100

    real_statvfs = os.statvfs
    os.statvfs = lambda p: FakeStat()
    try:
        r_reader = w6.read_disk_used_ratio("/fake")
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        readings = w6.last_readings()
    finally:
        os.statvfs = real_statvfs

    r_adapter = readings.get("ensemble_disk_used_ratio")
    r_used = readings.get("ensemble_disk_used_bytes")
    r_size = readings.get("ensemble_disk_size_bytes")
    r_avail = readings.get("ensemble_disk_avail_bytes")
    check("F.ratio-equals-used-over-size",
          r_reader == expected_ratio and r_adapter == expected_ratio
          and r_used == used and r_size == size and r_avail == avail
          and abs(r_adapter - r_used / r_size) < 1e-12,
          f"reader={r_reader} adapter={r_adapter} used={r_used} size={r_size} avail={r_avail} expected={expected_ratio}")
    check("F.ratio-differs-from-df-use-pct",
          abs(r_adapter - df_use_pct) > 0.01,
          f"used_ratio={r_adapter} vs df_use%={df_use_pct:.6f} (diff={abs(r_adapter - df_use_pct):.6f})")


# ── G: default rules ──────────────────────────────────────────────────────
def behavior_g():
    from daemon.services.metrics_query.wiring.w6 import HOST_METRIC_NAMES

    ok = len(DEFAULT_RULES) == 2
    by_id = {r.rule_id: r for r in DEFAULT_RULES}
    crit = by_id.get("disk-used-critical")
    warn = by_id.get("disk-used-warning")
    ok = ok and crit is not None and warn is not None
    if ok:
        ok = (
            crit.metric == "ensemble_disk_used_ratio" and crit.op == "gt"
            and crit.threshold == 0.95 and crit.severity == "critical"
            and crit.category == "resource-exhaustion" and crit.for_s == 300
            and crit.cooldown_s == 3600
            and warn.metric == "ensemble_disk_used_ratio" and warn.op == "gt"
            and warn.threshold == 0.90 and warn.severity == "major"
            and warn.category == "resource-exhaustion" and warn.for_s == 300
            and warn.cooldown_s == 3600
        )
    check("G.default-rules-present", ok,
          f"count={len(DEFAULT_RULES)} crit={crit} warn={warn}")
    # defaults load through the real loader against the real metric names
    loaded = load_rules(valid_metric_names=HOST_METRIC_NAMES)
    check("G.defaults-load-validated",
          tuple(r.rule_id for r in loaded) == ("disk-used-critical", "disk-used-warning"),
          f"loaded={tuple(r.rule_id for r in loaded)}")
    # replace semantics: empty file disables all
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "empty.json")
        with open(p, "w") as fh:
            json.dump({"rules": []}, fh)
        loaded = load_rules(path=p, valid_metric_names=HOST_METRIC_NAMES)
        check("G.empty-file-replaces-defaults", loaded == (), f"loaded={loaded}")


def main():
    selected = sys.argv[2:] or list("abcdefg")
    table = {"a": behavior_a, "b": behavior_b, "c": behavior_c,
             "d": behavior_d, "e": behavior_e, "f": behavior_f, "g": behavior_g}
    for letter in selected:
        print(f"--- behavior {letter.upper()} ---")
        try:
            table[letter]()
        except Exception:
            check(f"{letter.upper()}.harness-exception", False, traceback.format_exc())
    failed = [r for r in RESULTS if not r[1]]
    print(f"SUMMARY: {len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    if failed:
        print("FAILED CHECKS:", [r[0] for r in failed])
        return 1
    print("ALL-BEHAVIORS: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
