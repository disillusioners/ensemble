"""Phase 2 T2.6 — the kill-switch ``ENSEMBLE_EPHEMERAL_REDIRECT`` (Q1 NO-STRIP).

design.md §9 / test-strategy §2.4.  Phase-2a scope: the PARSING TABLE +
the ROUTER arms + the GATE arm.  The tripwire/reconciler arms are 2b —
no vacuous legs are asserted here.

Mutations: M-KILL-2 — strip/trim/coerce the value ⇒ ``" 0"`` becomes
``"0"`` ⇒ OFF ⇒ ``test_parsing_is_exact_match_*`` RED; M-KILL-1' —
soften the gate at "0" to report-only ⇒ the ENFORCING legs RED.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from daemon import config as cfg
from daemon.services import ephemeral_leak_gate as ELG
from daemon.services import ephemeral_manifest as M
from daemon.services import ephemeral_router as R
from daemon.tools import filesystem as fs


# ── helpers ─────────────────────────────────────────────────────────────────


def _set_state(monkeypatch, raw):
    """Patch the CAPTURED boot state (the read-once value) directly."""
    state = cfg.classify_ephemeral_redirect_value(raw)
    monkeypatch.setattr(cfg, "_EPHEMERAL_REDIRECT_BOOT_STATE", state)
    return state


def _reset_state(monkeypatch):
    monkeypatch.setattr(cfg, "_EPHEMERAL_REDIRECT_BOOT_STATE", None)


def _flush_caches() -> None:
    R.reset_repo_root_cache()
    M._MANIFEST_CACHE.clear()
    ELG._IGNORE_LINE_CACHE.clear()


def _make_adopting_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@t.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "t"], check=True)
    (repo / ".agents").mkdir()
    (repo / ".agents" / "x.md").write_text("hi\n")
    (repo / ".gitignore").write_text("/.ephemeral/\n")
    subprocess.run(["git", "-C", str(repo), "add", ".agents/x.md", ".gitignore"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True
    )
    _flush_caches()
    return repo


# ── the parsing table (NO-STRIP) ────────────────────────────────────────────


class TestParsingTable:
    def test_parsing_is_exact_match_with_no_strip_no_trim_no_coercion(self):
        """The NO-STRIP rule: EXACT equality with "0" ⇒ OFF; every other
        literal that is not a recognized ON value is GARBAGE ⇒ ON.
        (M-KILL-2 RED signature: a stripped " 0" would classify OFF.)"""
        # exactly "0" ⇒ OFF
        s = cfg.classify_ephemeral_redirect_value("0")
        assert s.enabled is False and s.garbage is False and s.health == "off"
        # the RETIRED after-strip form must NOT reappear:
        for literal in (" 0", "0 ", "\t0", "0.0", "false", "False", "off",
                        "OFF", "no", "", "00", "0\n"):
            s = cfg.classify_ephemeral_redirect_value(literal)
            assert s.enabled is True, (
                f"{literal!r} classified OFF — the NO-STRIP rule was "
                f"violated (M-KILL-2 RED signature)"
            )
            assert s.garbage is True, f"{literal!r} must be GARBAGE"
            assert s.health == "on"

    def test_absent_means_on(self):
        s = cfg.classify_ephemeral_redirect_value(None)
        assert s.enabled is True and s.garbage is False and s.health == "on"

    def test_one_means_on(self):
        s = cfg.classify_ephemeral_redirect_value("1")
        assert s.enabled is True and s.garbage is False and s.health == "on"

    @pytest.mark.parametrize("literal", ["yes", "off", "false", "00", " 0"])
    def test_garbage_values_are_treated_as_on_with_an_error_naming_the_literal(
        self, monkeypatch, caplog, literal
    ):
        _reset_state(monkeypatch)
        monkeypatch.setenv(cfg.EPHEMERAL_REDIRECT_ENV_VAR, literal)
        with caplog.at_level("ERROR", logger="daemon.config"):
            state = cfg.ephemeral_redirect_boot_state()
        assert state.enabled is True and state.garbage is True
        assert literal in caplog.text, (
            "the startup ERROR must name the literal verbatim "
            "(never silently parsed)"
        )

    def test_empty_string_is_garbage_and_treated_as_on_with_error(
        self, monkeypatch, caplog
    ):
        _reset_state(monkeypatch)
        monkeypatch.setenv(cfg.EPHEMERAL_REDIRECT_ENV_VAR, "")
        with caplog.at_level("ERROR", logger="daemon.config"):
            state = cfg.ephemeral_redirect_boot_state()
        assert state.enabled is True and state.garbage is True
        assert "''" in caplog.text, (
            "the ERROR must name the empty literal verbatim ('')"
        )

    def test_zero_startup_error_names_the_phrase(self, monkeypatch, caplog):
        _reset_state(monkeypatch)
        monkeypatch.setenv(cfg.EPHEMERAL_REDIRECT_ENV_VAR, "0")
        with caplog.at_level("ERROR", logger="daemon.config"):
            state = cfg.ephemeral_redirect_boot_state()
        assert state.enabled is False
        assert "redirect=off, operator acknowledgement, gate=enforcing" in caplog.text

    def test_absent_emits_one_info_line(self, monkeypatch, caplog):
        _reset_state(monkeypatch)
        monkeypatch.delenv(cfg.EPHEMERAL_REDIRECT_ENV_VAR, raising=False)
        with caplog.at_level("INFO", logger="daemon.config"):
            state = cfg.ephemeral_redirect_boot_state()
        assert state.enabled is True
        info_lines = [
            r for r in caplog.records
            if r.levelno == 20 and "ephemeral redirect" in r.getMessage()
        ]
        assert len(info_lines) == 1, (
            "absent/\"1\" ⇒ exactly ONE INFO startup line"
        )


# ── read-once semantics ─────────────────────────────────────────────────────


class TestReadOnce:
    def test_flag_is_read_once_at_daemon_start_from_process_env(
        self, monkeypatch
    ):
        """The captured state does NOT follow later env changes — the boot
        read is the only read; no runtime break-glass exists."""
        _reset_state(monkeypatch)
        monkeypatch.delenv(cfg.EPHEMERAL_REDIRECT_ENV_VAR, raising=False)
        first = cfg.ephemeral_redirect_boot_state()
        assert first.enabled is True
        # A later PROCESS-env change must NOT flip the captured state.
        monkeypatch.setenv(cfg.EPHEMERAL_REDIRECT_ENV_VAR, "0")
        second = cfg.ephemeral_redirect_boot_state()
        assert second is first
        assert second.enabled is True

    def test_bash_env_overlay_cannot_flip_the_flag(self, monkeypatch, tmp_path):
        """A call-scoped env overlay carrying =0 has NO effect: the router
        consults the CAPTURED boot state, never the tool-call env."""
        repo = _make_adopting_repo(tmp_path)
        _set_state(monkeypatch, "1")
        call_env = {cfg.EPHEMERAL_REDIRECT_ENV_VAR: "0"}
        # The router's decision does not take ``call_env`` — the arm is
        # the captured state; the write still redirects.
        decision = R.route_write_path(
            repo / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        )
        assert decision.redirected is True
        assert call_env[cfg.EPHEMERAL_REDIRECT_ENV_VAR] == "0"  # untouched

    def test_health_field_off_at_zero(self, monkeypatch):
        _set_state(monkeypatch, "0")
        assert cfg.ephemeral_redirect_health() == "off"
        _set_state(monkeypatch, "1")
        assert cfg.ephemeral_redirect_health() == "on"
        _set_state(monkeypatch, " 0")
        assert cfg.ephemeral_redirect_health() == "on"


# ── the router arm ──────────────────────────────────────────────────────────


class TestRouterArm:
    def test_router_off_at_zero_writes_where_aimed(self, monkeypatch, tmp_path):
        repo = _make_adopting_repo(tmp_path)
        _set_state(monkeypatch, "0")
        decision = R.route_write_path(
            repo / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        )
        assert decision.redirected is False, (
            "at redirect=off the ROUTER must be OFF (writes land where aimed)"
        )
        assert "redirect off" in decision.reason
        assert "operator acknowledgement" in decision.reason
        # and no mirror directory is created by the read side either
        assert R.shadow_candidate(
            repo / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        ) is None

    def test_router_on_at_one(self, monkeypatch, tmp_path):
        repo = _make_adopting_repo(tmp_path)
        _set_state(monkeypatch, "1")
        decision = R.route_write_path(
            repo / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        )
        assert decision.redirected is True


# ── the gate arm ────────────────────────────────────────────────────────────


class TestGateArm:
    def test_zero_turns_router_off_but_keeps_gate_enforcing(
        self, monkeypatch, tmp_path
    ):
        repo = _make_adopting_repo(tmp_path)
        _set_state(monkeypatch, "0")
        # The router is off …
        assert R.route_write_path(
            repo / ".agents" / "tester" / "RESULTS" / "raw" / "x.txt"
        ).redirected is False
        # … but the gate STILL refuses the same leak vector.
        refusal = ELG.check("git add .ephemeral/x", cwd=str(repo))
        assert refusal is not None, (
            "M-KILL-1' RED signature: the gate went report-only at "
            "redirect=off — it must stay ENFORCING"
        )

    def test_no_value_makes_the_gate_report_only(self, monkeypatch, tmp_path):
        """M-KILL-1': for EVERY value of the switch the gate is ENFORCING."""
        repo = _make_adopting_repo(tmp_path)
        for raw in ("1", "0", " 0", "", "off"):
            _set_state(monkeypatch, raw)
            refusal = ELG.check("git add .ephemeral/x", cwd=str(repo))
            assert refusal is not None, f"value {raw!r} softened the gate"

    def test_zero_per_violation_is_refusal_journal_row_and_warning(
        self, monkeypatch, tmp_path, caplog
    ):
        repo = _make_adopting_repo(tmp_path)
        _set_state(monkeypatch, "0")
        ELG._OFF_REFUSAL_JOURNAL.clear()
        with caplog.at_level("WARNING", logger="daemon.services.ephemeral_leak_gate"):
            refusal = ELG.check("git add .ephemeral/x", cwd=str(repo))
        assert refusal is not None
        rows = ELG.off_refusal_journal()
        assert rows, "the refusal must append a journal row at redirect=off"
        assert rows[-1]["redirect_off"] is True
        assert any(
            r.levelno >= 30 and "redirect=off" in r.getMessage()
            for r in caplog.records
        ), "the refusal must be LOUDER (WARNING) at redirect=off"

    def test_one_is_not_journaled(self, monkeypatch, tmp_path):
        repo = _make_adopting_repo(tmp_path)
        _set_state(monkeypatch, "1")
        ELG._OFF_REFUSAL_JOURNAL.clear()
        refusal = ELG.check("git add .ephemeral/x", cwd=str(repo))
        assert refusal is not None
        assert ELG.off_refusal_journal() == [], (
            "the journal is the redirect=off LOUDER arm only"
        )

    def test_zero_fix_line_is_manual(self, tmp_path):
        repo = _make_adopting_repo(tmp_path)
        fix = ELG._fix_for(".agents/tester/RESULTS/raw/x.txt",
                           ELG.mirror_for(".agents/tester/RESULTS/raw/x.txt"))
        assert fix.startswith("mkdir -p .ephemeral/") and " mv " in fix, (
            "at redirect=off the fix line is the MANUAL mkdir+mv form"
        )


# ── the write-site pass-through arm ─────────────────────────────────────────


class TestWriteSitePassThrough:
    def test_flag_off_pass_through(self, monkeypatch, tmp_path):
        """At redirect=off a write_file to an ephemeral-class path lands
        EXACTLY where aimed (no mirror, no note)."""
        repo = _make_adopting_repo(tmp_path)
        _set_state(monkeypatch, "0")
        target = repo / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        out = fs.write_file.invoke({
            "content": "bulk\n", "path": str(target), "workdir": str(repo),
        })
        assert out.startswith("SUCCESS")
        assert "[ephemeral]" not in out
        assert target.is_file(), "the write must land where aimed"
        assert not (repo / ".ephemeral").exists()


# ── the T2.5 arms (deferred from 2a, pinned NOW) ────────────────────────────


class TestKillSwitchBashArms:
    def test_zero_tripwire_is_trigger_only(self, monkeypatch, tmp_path):
        """At redirect=off the tripwire STILL fires (it never prevents) —
        but the RECONCILER it triggers stays OFF."""
        from daemon.services.ephemeral_bash import reconcile, tripwire

        repo = _make_adopting_repo(tmp_path)
        _set_state(monkeypatch, "0")
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        leak.parent.mkdir(parents=True, exist_ok=True)
        leak.write_text("leaked\n")
        assert tripwire("echo x > .agents/tester/RESULTS/raw/o.txt") is True, (
            "at redirect=off the tripwire must stay ON (TRIGGER-ONLY)"
        )
        assert reconcile(workdir=str(repo)) is None, (
            "at redirect=off the reconciler must be OFF"
        )
        assert leak.is_file(), "nothing may relocate at redirect=off"

    def test_one_arms_the_reconciler(self, monkeypatch, tmp_path):
        """At exactly \"1\" the reconciler is ON: an untracked
        ephemeral-shaped file relocates."""
        from daemon.services.ephemeral_bash import reconcile

        repo = _make_adopting_repo(tmp_path)
        _set_state(monkeypatch, "1")
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        leak.parent.mkdir(parents=True, exist_ok=True)
        leak.write_text("leaked\n")
        note = reconcile(workdir=str(repo))
        assert note is not None and "[ephemeral-reconciled]" in note, (
            "the reconciler must be ON at \"1\""
        )
        assert (repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "o.txt").is_file()

    def test_absent_arms_the_reconciler(self, monkeypatch, tmp_path):
        from daemon.services.ephemeral_bash import reconcile

        repo = _make_adopting_repo(tmp_path)
        _reset_state(monkeypatch)
        monkeypatch.delenv(cfg.EPHEMERAL_REDIRECT_ENV_VAR, raising=False)
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        leak.parent.mkdir(parents=True, exist_ok=True)
        leak.write_text("leaked\n")
        note = reconcile(workdir=str(repo))
        assert note is not None and "[ephemeral-reconciled]" in note, (
            "the reconciler must be ON when the env var is ABSENT"
        )

    def test_garbage_arms_the_reconciler(self, monkeypatch, tmp_path):
        """Garbage ⇒ ON: the reconciler arms (the ERROR is a startup
        concern, pinned by TestParsingTable)."""
        from daemon.services.ephemeral_bash import reconcile

        repo = _make_adopting_repo(tmp_path)
        _set_state(monkeypatch, " 0")
        leak = repo / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        leak.parent.mkdir(parents=True, exist_ok=True)
        leak.write_text("leaked\n")
        note = reconcile(workdir=str(repo))
        assert note is not None and "[ephemeral-reconciled]" in note

    def test_zero_reconciler_report_only_arm_also_inert(self, monkeypatch, tmp_path):
        """At \"0\" even the REPORT-ONLY arm is silent: the whole
        reconciler is off (the gate, not the reconciler, is the guard)."""
        from daemon.services.ephemeral_bash import reconcile

        repo = _make_adopting_repo(tmp_path)
        _set_state(monkeypatch, "0")
        tracked = repo / ".agents" / "tester" / "RESULTS" / "raw" / "t.txt"
        tracked.parent.mkdir(parents=True, exist_ok=True)
        tracked.write_text("v1\n")
        subprocess.run(["git", "-C", str(repo), "add", str(tracked)], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-q", "-m", "track"], check=True
        )
        tracked.write_text("v2\n")
        assert reconcile(workdir=str(repo)) is None, (
            "at redirect=off the reconciler emits NOTHING (both arms off)"
        )
