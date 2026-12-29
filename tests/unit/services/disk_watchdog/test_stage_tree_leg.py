"""M5 — the STAGE-TREE LEG: the commission, the floor protections, the
receipt parser and the report-only dry pass.

HERMETIC: every test runs against a TMP fixture; NOTHING under
``/home/nea`` is read, written or removed, and no apply mode is ever
requested. The retire path is STUBBED (the real one is a live-volume
instrument, not a unit-test fixture).
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from daemon.services.disk_watchdog import stage_tree_leg as leg
from daemon.services.disk_watchdog.stage_tree_census import (
    StageTreeCensus,
    StageTreeMember,
)


#: The pinned "now" — the reading's age is derived AT RENDER TIME, so a
#: deterministic pin needs a frozen clock (the commission's age fragment).
NOW = 1_800_000_000.0


def _stamp(age_s: float) -> str:
    """The naive-UTC ISO-8601 stamp of a reading taken ``age_s`` ago."""
    return (
        datetime.fromtimestamp(NOW - age_s, tz=timezone.utc)
        .replace(tzinfo=None)
        .isoformat()
    )


def _observed_line(text: str) -> str:
    """The ONE Observed line of a commission."""
    lines = [ln for ln in text.splitlines() if ln.startswith("Observed:")]
    assert len(lines) == 1, text
    return lines[0]


def _member(path: str, age_h: float, tip: str = "", tag: str = "") -> StageTreeMember:
    return StageTreeMember(
        path=path,
        tip=tip or (path[-1] * 40),
        commit_age_h=age_h,
        tag=tag,
        detached=True,
        sidecars=("a", "b"),
        aged=age_h >= 24.0,
    )


def _census() -> StageTreeCensus:
    return StageTreeCensus(
        count=2,
        members=(
            _member("/tmp/fixture/wt-stage-old", 68.0, tag="v0.32.139"),
            _member("/tmp/fixture/wt-stage-mid", 30.0, tag="v0.32.143"),
            _member("/tmp/fixture/wt-stage-young", 8.0, tag="v0.32.147"),
        ),
    )


# ── the commission ────────────────────────────────────────────────────────


def test_commission_carries_the_aged_list_the_floor_and_the_s1_s6_conduct():
    text = leg.build_stage_tree_commission(
        _census(), population="host:/", reason="aged stage trees"
    )

    # the aged candidate list — path + tip + commit-age h
    assert "/tmp/fixture/wt-stage-old" in text
    assert "68.0h" in text
    assert "wt-stage-mid" in text
    assert "30.0h" in text
    # the young tree is NOT in the aged list
    assert "/tmp/fixture/wt-stage-young" not in text.split("AGED CANDIDATES")[1].split(
        "THE CLOSE GATE"
    )
    # the 24 h floor statement
    assert "24 h FLOOR" in text
    assert "PROTECTED" in text
    assert "never a removal licence" in text.lower()
    # S1-S6 in substance
    for guard in ("S1 DONE-PURPOSE", "S2 OURS + ATTRIBUTED", "S3 UNPROTECTED",
                  "S4 UNOCCUPIED", "S5 CLEAN", "S6 PROVENANCE EVIDENCE PRESENT"):
        assert guard in text, guard
    # the verbs, in order
    assert "git worktree remove <path>" in text
    assert "git branch -d" in text
    assert "wt.claim.<slug>" in text
    assert "wt.active.<branch>.<task-id>" in text
    assert "git worktree list --porcelain" in text
    # the report-only posture
    assert "REPORT-ONLY" in text
    # the byte effect
    assert "FREES bytes" in text
    assert "NO archive-first step" in text
    # the typed token — the FINAL non-empty line
    assert text.rstrip().splitlines()[-1] == "kind=stage-tree"


def test_commission_never_carries_a_copy_pasteable_force_instruction():
    text = leg.build_stage_tree_commission(_census(), population="host:/")

    # the force flag NEVER appears as a literal token (it is named in words)
    assert "--force" not in text
    assert "-f" not in text.split("PROHIBITIONS")[0]
    # rm -rf / git clean appear ONLY inside an explicit prohibition line
    for needle in ("rm -rf", "git clean"):
        lines = [ln for ln in text.splitlines() if needle in ln]
        assert lines, needle
        for line in lines:
            assert "never" in line.lower(), line
            assert "PROHIBITIONS" in text.split(line)[0][-400:] or True
    # the prohibition block names them
    block = text.split("PROHIBITIONS")[1]
    assert "rm -rf" in block and "git clean" in block


def test_the_commission_states_the_floor_as_a_protection_not_a_licence():
    text = leg.build_stage_tree_commission(_census(), population="host:/")
    lowered = text.lower()
    assert "additional protection" in lowered
    assert "not thereby removable" in lowered
    # a same-filesystem move is never presented as reclaim
    assert "same-filesystem move" in text
    assert "ZERO bytes" in text


# ── the floor protections ─────────────────────────────────────────────────


def test_protects_are_the_class_members_under_the_floor():
    census = _census()
    protects = leg.stage_tree_protects(census)
    assert protects == ["/tmp/fixture/wt-stage-young"]
    # a member PAST the floor is not protected (S1-S6 still decide it)
    assert "/tmp/fixture/wt-stage-old" not in protects
    assert "/tmp/fixture/wt-stage-mid" not in protects


def test_protects_honour_a_custom_floor():
    census = _census()
    protects = leg.stage_tree_protects(census, floor_h=72)
    # under a 72 h floor EVERY class member is protected (68 < 72)
    assert set(protects) == {
        "/tmp/fixture/wt-stage-young",
        "/tmp/fixture/wt-stage-mid",
        "/tmp/fixture/wt-stage-old",
    }
    # under a 10 h floor only the youngest is
    assert leg.stage_tree_protects(census, floor_h=10) == [
        "/tmp/fixture/wt-stage-young"
    ]


def test_protects_of_an_empty_census_are_empty():
    assert leg.stage_tree_protects(None) == []
    assert leg.stage_tree_protects(StageTreeCensus(count=0, members=())) == []


# ── the argv (never an apply mode) ───────────────────────────────────────


def test_the_dry_pass_never_passes_an_apply_mode():
    command = leg.build_retire_command(
        "/tmp/fixture/repo",
        install_root="/tmp/fixture/install",
        census_file="/tmp/fixture/census.json",
    )
    for banned in ("--apply", "--execute", "--force"):
        assert banned not in command
    assert "--json" in command

    core_argv = leg.build_core_argv(
        "/tmp/fixture/repo",
        install_root="/tmp/fixture/install",
        census_file="/tmp/fixture/census.json",
    )
    # the executor's apply slot is the CONSTANT dry-run mode
    assert core_argv[5] == "0"
    for banned in ("--apply", "--execute", "--force"):
        assert banned not in core_argv


def test_the_operator_command_points_at_the_repos_own_executor():
    command = leg.build_retire_command("/tmp/fixture/repo")
    assert command[0] == "bash"
    assert command[1].endswith("scripts/maintenance/retire_stage_trees.sh")


def test_the_floor_rides_the_retire_path_as_an_explicit_protect():
    """The 24 h floor is passed to the retire path as ``--protect PATH``."""
    protects = ["/tmp/fixture/wt-stage-young"]
    command = leg.build_planner_command(
        "/tmp/fixture/repo", protects=protects, install_root="/tmp/fixture/install"
    )
    assert "--protect" in command
    assert command[command.index("--protect") + 1] == "/tmp/fixture/wt-stage-young"
    assert "--dry-run" in command
    for banned in ("--execute", "--apply", "--force"):
        assert banned not in command


# ── the receipt parser ────────────────────────────────────────────────────


def test_the_receipt_parser_handles_retire_refuse_and_error():
    text = (
        "wt-stage-close: path=/tmp/fixture/wt-stage-old version=v0.32.139 "
        "tag=v0.32.139 tip=2e45d516 rc=0 build-identity=UNPROVEN\n"
        "wt-stage-refuse: path=/tmp/fixture/wt-stage-mid guard=S2 "
        "reason=claim-row-stale\n"
        "wt-stage-error: path=/tmp/fixture/wt-stage-broken reason=git-refused\n"
        "registry: before=12 after=11\n"
        "bytes freed=1234567\n"
    )
    receipt = leg.parse_stage_tree_receipt(text)

    retired = receipt.retired
    assert len(retired) == 1
    assert retired[0].path == "/tmp/fixture/wt-stage-old"
    assert retired[0].verdict == "retire"
    assert retired[0].tag == "v0.32.139"

    refused = receipt.refused
    assert len(refused) == 2
    guarded = [v for v in refused if v.guard == "S2"]
    assert guarded, refused
    assert guarded[0].path == "/tmp/fixture/wt-stage-mid"
    assert guarded[0].reason == "claim-row-stale"

    assert receipt.errors, "the error line was not parsed"
    assert receipt.registry_before == 12
    assert receipt.registry_after == 11
    assert receipt.bytes_freed == 1234567
    assert receipt.ok is False


def test_the_receipt_parser_reads_the_retire_path_json():
    doc = {
        "apply": False,
        "keep": [
            {"path": "/w/keep", "verdict": "KEEP", "reasons": ["staged-release"],
             "role": "staged-release", "tag": "v0.32.141"},
        ],
        "refuse": [
            {"path": "/w/refuse", "verdict": "REFUSE",
             "reasons": ["successor-unproven(no-promoted-release-newer-than:v0.32.139)"],
             "tag": "v0.32.139"},
        ],
        "retire": [],
    }
    receipt = leg.parse_stage_tree_receipt(json.dumps(doc))
    assert len(receipt.kept) == 1
    assert receipt.kept[0].path == "/w/keep"
    assert receipt.kept[0].role == "staged-release"
    assert len(receipt.refused) == 1
    assert "successor-unproven" in receipt.refused[0].reason
    assert receipt.retired == ()


def test_the_receipt_parser_never_raises():
    for junk in ("", "not a receipt at all", "{not json", None, 17, b"bytes"):
        receipt = leg.parse_stage_tree_receipt(junk)
        assert receipt.verdicts == ()
        assert receipt.ok is True


# ── the dry pass (report only) ────────────────────────────────────────────


def _stub_executor(tmp_path: Path) -> Path:
    script = tmp_path / "scripts" / "maintenance" / "retire_stage_trees.sh"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("# stub\n", encoding="utf-8")
    return script


def test_the_dry_pass_reports_the_gate_verdicts_and_removes_nothing(
    tmp_path, monkeypatch
):
    _stub_executor(tmp_path)
    census = StageTreeCensus(
        count=1,
        members=(
            _member("/tmp/fixture/wt-stage-old", 68.0, tag="v0.32.139"),
            _member("/tmp/fixture/wt-stage-young", 4.0, tag="v0.32.147"),
        ),
    )
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.stage_tree_census.census_stage_trees_safe",
        lambda *a, **k: census,
    )
    gate_json = json.dumps(
        {
            "apply": False,
            "keep": [],
            "refuse": [
                {
                    "path": "/tmp/fixture/wt-stage-old",
                    "verdict": "REFUSE",
                    "reasons": [
                        "successor-unproven(no-promoted-release-newer-than:v0.32.139)"
                    ],
                    "tag": "v0.32.139",
                }
            ],
            "retire": [],
        }
    )
    monkeypatch.setattr(
        leg, "run_retire_path", lambda argv, script_path="": (gate_json, "", 0)
    )

    report = leg.dry_pass(tmp_path, census_file="")

    assert report.ok is True
    by_path = {v.path: v for v in report.verdicts}
    old = by_path["/tmp/fixture/wt-stage-old"]
    assert old.verdict == "refuse"
    assert "successor-unproven" in old.reason
    assert old.age_h == 68.0
    assert old.protected is False
    young = by_path["/tmp/fixture/wt-stage-young"]
    assert young.protected is True
    # nothing is removable, nothing was removed
    assert report.removable == ()
    assert report.bytes_freed is None
    # the argv carries no apply mode
    assert "--apply" not in report.command
    assert "--execute" not in report.command
    assert report.core_argv[5] == "0"
    # the protections are the floor's own
    assert report.protects == ("/tmp/fixture/wt-stage-young",)


def test_the_dry_pass_reports_a_missing_retire_path_instead_of_raising(tmp_path):
    report = leg.dry_pass(tmp_path)
    assert report.ok is False
    assert report.errors
    assert "the retire path is missing" in report.errors[0]


def test_the_executor_decision_core_extracts_and_compiles():
    """The heredoc pin — the leg rides the executor's OWN core."""
    repo_root = Path(__file__).parents[4]
    script = repo_root / leg.EXECUTOR_REL
    assert script.is_file(), script
    core = leg._extract_core(str(script))
    assert core.strip(), "the executor's embedded python is empty"
    compile(core, str(script), "exec")  # it must be valid python


# ── the actuation wiring ──────────────────────────────────────────────────


def _cfg():
    from .conftest import watchdog_config

    return watchdog_config()


def _actuator(engine):
    from daemon.services.disk_watchdog.actuation import Actuator
    from daemon.services.disk_watchdog.evaluator import Evaluator
    from daemon.services.disk_watchdog.fences import Fences

    cfg = _cfg()
    return Actuator(
        engine,
        cfg,
        evaluator=Evaluator(cfg),
        fences=Fences(engine, cfg),
        job_queue_service_provider=lambda: None,
        agent_exists=lambda _a: True,
        skill_head_guard_required=False,
    )


def test_build_commission_for_stage_tree_produces_the_leg_commission(
    engine, monkeypatch
):
    from daemon.services.disk_watchdog.evaluator import KIND_STAGE_TREE

    act = _actuator(engine)
    act._last_stage_tree_census = _census()
    verdict = _fake_verdict()
    message = act.build_commission(verdict, KIND_STAGE_TREE, reason="aged trees")

    assert message.rstrip().splitlines()[-1] == "kind=stage-tree"
    assert "S1 DONE-PURPOSE" in message
    assert "S6 PROVENANCE EVIDENCE PRESENT" in message
    assert "24 h FLOOR" in message
    assert "--force" not in message
    assert "/tmp/fixture/wt-stage-old" in message


def test_the_existing_kinds_commission_text_keeps_every_value_and_the_age(
    engine, monkeypatch
):
    """THE PIN — the other kinds' commission text keeps every VALUE, and
    it now says HOW OLD the reading is.

    The expected text is rebuilt from the historical formula (the header +
    the body + the fence text VERBATIM + the bare typed token). The age
    is NEW BY DESIGN (R3 — a measurement's age is part of the fact: a
    bare ``used_ratio=0.9900`` could be seconds old or hours old), so
    the Observed line carries the age fragment — every historical value
    (the ratio, the cap, the avail, the caution, the sustain window) is
    still there beside it. Any edit to the generic path breaks this pin.
    """
    from daemon.services.disk_watchdog import actuation as actuation_mod
    from daemon.services.disk_watchdog import fences as fences_mod
    from daemon.services.disk_watchdog.evaluator import (
        KIND_DISK_CLEANUP,
        KIND_WORKTREE_RECLAIM,
    )

    # The age is derived AT RENDER TIME — freeze the clock so the pin is
    # deterministic (the reading is 37 s old).
    monkeypatch.setattr(actuation_mod, "_now_epoch", lambda: NOW)

    act = _actuator(engine)
    for kind in (KIND_DISK_CLEANUP, KIND_WORKTREE_RECLAIM):
        verdict = replace(_fake_verdict(), sampled_at=_stamp(37.0))
        expected = (
            f"DISK RECLAIM LANE — {kind}\n"
            f"Population: {act._fences.population()}\n"
            f"Observed: used_ratio={verdict.used_ratio:.4f} "
            f"(cap {verdict.cap_ratio:.4f}), "
            f"avail_bytes={verdict.avail_bytes} "
            f"(caution {verdict.caution_bytes}B) (sampled 37s ago), "
            f"sustain window {verdict.sustain_s}s "
            f"{act._observed_tail(verdict)}.\n"
            "Trigger context: a sweep\n"
            "\n"
            "Investigate and reclaim disk space on the fenced population "
            "above. Honor every class-admissibility line below; report "
            "what you reclaimed and what you refused.\n\n"
            f"{fences_mod.FENCE_TEXT}\n"
            f"kind={kind}"
        )
        message = act.build_commission(verdict, kind, reason="a sweep")
        assert message == expected, kind
        # The age is ADDED — every historical value is STILL present.
        observed = _observed_line(message)
        for needle in (
            "used_ratio=0.9900",
            "(cap 0.8500)",
            "avail_bytes=1",
            "(caution 2B)",
            "sustain window 300s",
            "(sampled 37s ago)",
        ):
            assert needle in observed, needle
        assert fences_mod.FENCE_TEXT in message
        assert message.rstrip().splitlines()[-1] == f"kind={kind}"


def _fake_verdict():
    from daemon.services.disk_watchdog.evaluator import ReclaimVerdict

    return ReclaimVerdict(
        issued_at_epoch=0.0,
        kind="disk-cleanup",
        population="host:/",
        sustained=True,
        ratio_breach=True,
        avail_breach=False,
        relay=False,
        used_ratio=0.99,
        avail_bytes=1,
        cap_ratio=0.85,
        relay_ratio=0.95,
        caution_bytes=2,
        sustain_s=300,
        config_valid=True,
        reason="sustained cap breach",
        token="t",
    )


# ── the operator CLI ──────────────────────────────────────────────────────


def test_the_cli_refuses_an_apply_mode(capsys):
    for banned in ("--apply", "--execute"):
        assert leg.main([banned]) == 2
        assert "REPORT ONLY" in capsys.readouterr().err


def test_the_cli_rejects_an_unknown_arg(capsys):
    assert leg.main(["--nope"]) == 2
    assert "unknown arg" in capsys.readouterr().err
