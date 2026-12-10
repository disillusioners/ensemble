"""Pack H (phase 5) — the DAEMON-SIDE surface of the promote-preflight-hang fix.

Every assertion names the plan row it pins (``phase5-plan.md`` §2 Pack H,
AC9/AC15; tasks T5.9/T5.15):

  D2-8  ``unit_properties`` plumbing exists on the spawn seam and is threaded
        into ``build_service_argv``; ``Restart=no`` remains load-bearing
        (an override is still rejected).
  D2-9  ``RuntimeMaxSec`` is DERIVED at arm time:
        ``max(1200, PROMOTE_TOTAL_DEADLINE_S + SOAK_S + 120)`` — 1320 at the
        house defaults, 1620 at ``SOAK_S=600``, 1920 at the 900 s clamp, 1200
        floor. The stale literal ``1200`` is gone (mutation M19).
        DEVIATION D-9: the plan's worked example says "1800 at SOAK_S=600";
        the FORMULA (fold B2) is the single source of truth and its arithmetic
        gives 1620 — see implementation-decisions.md D-9.
  kind  SCOPING: a promote arm carries the property, a RESTART arm carries
        none (a shared bound would kill a legitimate restart ceremony).
  D3-12/D3-15  the per-run TWO-FILE sink: the unit's append: capture owns the
        PAYLOAD file; the NARRATIVE path is threaded in the executor env; the
        aggregate ``data/upgrade.log`` gets one pointer line naming both.
  D3-6/R7  the CLIENT's stderr is a FILE, never a ``PIPE`` (a 64 KiB pipe is
        only drained on the fast-fail path — the stall class this lane exists
        to kill), and the systemd-unavailable triage still fires from the
        file's tail.
  T4.4/D3-9  the ``executor_still_running`` row is ENRICHED (narrative path +
        last phase marker + elapsed since last journal activity) while the
        660 s threshold is UNCHANGED (mutation M21).
  T2.17/A6  a live-lane arm with ``SOAK_S > 300`` REFUSES (exit 78) while the
        same soak is accepted on a sandbox target — executed against the real
        ``promote.sh`` inside an asserted sandbox fence.

Hermetic: no real systemd-run/systemctl, no daemon, no PG, no network. The
two shell legs run ``promote.sh`` only inside a fixture whose HOME/INSTALL_DIR
are ``tmp_path``-derived and are ASSERTED non-live before the invocation
(the 2026-10-12 live-install-deletion class); the fence fails closed.

Run (worktree has no .venv — use the certified main-venv interpreter):
  cd /home/nea/ensemble-src-wt-preflight-hang && \
    /home/nea/ensemble-src/.venv/bin/python -m pytest \
      tests/unit/tools/test_upgrade_preflight_daemon_side.py -q
"""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from daemon.tools import upgrade_journal as uj

# ── shared fixtures / stubs ─────────────────────────────────────────────────


@pytest.fixture
# tidier low #14: named `install_min` — this package has a SECOND,
# richer `install` fixture (tests/unit/tools/test_upgrade_tools.py) with
# a different shape (two releases + manifest + symlink); two same-named
# fixtures in one package invite a silent shadow.
def install_min(tmp_path: Path) -> Path:
    """A fresh staged-install fixture: journal initialized, extensions on."""
    inst = tmp_path / "install"
    (inst / "releases").mkdir(parents=True)
    uj.journal_init(inst)
    uj.ensure_extensions(inst)
    return inst


class FakeProc:
    """Stand-in for subprocess.Popen results."""

    def __init__(self, pid: int = 424242, *, rc: int | None = None, hang: bool = False):
        self.pid = pid
        self._rc = rc
        self._hang = hang

    def wait(self, timeout: float | None = None) -> int:
        if self._hang:
            raise subprocess.TimeoutExpired(cmd="systemd-run", timeout=timeout)
        return int(self._rc if self._rc is not None else 0)


class Recorder:
    """Records subprocess.Popen / subprocess.run invocations in order."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.next_proc: FakeProc = FakeProc(hang=True)

    def popen(self, argv: Sequence[str], **kwargs: Any) -> FakeProc:
        self.calls.append({"kind": "Popen", "argv": list(argv), **kwargs})
        return self.next_proc

    def run(
        self, argv: Sequence[str], **kwargs: Any
    ) -> subprocess.CompletedProcess:
        self.calls.append({"kind": "run", "argv": list(argv), **kwargs})
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    @property
    def popen_calls(self) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["kind"] == "Popen"]


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    rec = Recorder()
    monkeypatch.setattr(uj.subprocess, "Popen", rec.popen)
    monkeypatch.setattr(uj.subprocess, "run", rec.run)
    return rec


def _stub_detect(
    monkeypatch: pytest.MonkeyPatch, branch: str, bus: str = "", reason: str = ""
) -> None:
    monkeypatch.setattr(
        uj, "_service_detect_fn", lambda env=None: (branch, bus, reason)
    )


def _clear_derivation_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PROMOTE_TOTAL_DEADLINE_S", raising=False)
    monkeypatch.delenv("ENSEMBLE_PROMOTE_SOAK_S", raising=False)


# ── D2-9: the derived L3 bound ──────────────────────────────────────────────


class TestD2_9DerivedRuntimeMaxSec:
    """AC9/AC15 — ``RuntimeMaxSec`` is DERIVED, never a pinned literal."""

    def test_default_derivation_is_1320(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _clear_derivation_env(monkeypatch)
        assert uj.derived_runtime_max_sec() == 1320

    def test_soak_600_derives_1620(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """DEVIATION D-9: the plan's "1800 at SOAK_S=600" example is
        unreachable under the binding formula (1800 needs SOAK_S=780).
        900 + 600 + 120 = 1620."""
        _clear_derivation_env(monkeypatch)
        assert uj.derived_runtime_max_sec(600) == 1620

    def test_soak_900_clamp_derives_1920(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _clear_derivation_env(monkeypatch)
        assert uj.derived_runtime_max_sec(900) == 1920

    def test_soak_above_the_shell_ceiling_is_clamped(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """promote.sh clamps ``SOAK_S > 900`` to 900; the derivation mirrors
        the clamp so the two can never disagree."""
        _clear_derivation_env(monkeypatch)
        assert uj.derived_runtime_max_sec(5000) == 1920

    def test_floor_is_1200(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _clear_derivation_env(monkeypatch)
        assert uj.derived_runtime_max_sec(0, 0) == 1200

    def test_env_knobs_are_honoured(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PROMOTE_TOTAL_DEADLINE_S", "1800")
        monkeypatch.setenv("ENSEMBLE_PROMOTE_SOAK_S", "300")
        assert uj.derived_runtime_max_sec() == 2220

    def test_garbage_env_degrades_to_the_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PROMOTE_TOTAL_DEADLINE_S", "not-a-number")
        monkeypatch.setenv("ENSEMBLE_PROMOTE_SOAK_S", "  ")
        assert uj.derived_runtime_max_sec() == 1320

    def test_derived_bound_is_strictly_above_the_shell_deadline(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The backstop must fire only after the shell's own 900 s machinery
        has failed to."""
        _clear_derivation_env(monkeypatch)
        assert uj.derived_runtime_max_sec() > 900
        assert uj.RUNTIME_MAX_SEC_FLOOR == 1200
        assert uj.RUNTIME_MAX_SEC_TAIL_S == 120


# ── D2-8: unit_properties plumbing + the Restart=no guard ────────────────────


class TestD2_8UnitPropertiesPlumbing:
    def test_runtime_maxsec_rides_unit_properties(self) -> None:
        argv = uj.build_service_argv(
            ["bash", "promote.sh", "demo"], "r-prop-1", "user", {},
            Path("/i/data/upgrade.log"),
            unit_properties=["RuntimeMaxSec=1320"],
        )
        assert "--property=RuntimeMaxSec=1320" in argv, argv

    def test_no_property_without_unit_properties(self) -> None:
        argv = uj.build_service_argv(
            ["bash", "promote.sh", "demo"], "r-prop-2", "user", {},
            Path("/i/data/upgrade.log"),
        )
        assert not any("RuntimeMaxSec" in t for t in argv), argv

    def test_restart_override_still_rejected_with_runtime_maxsec(self) -> None:
        """A5: the property extension point must not open a hole in R1."""
        with pytest.raises(ValueError, match="Restart=no is load-bearing"):
            uj.build_service_argv(
                ["bash", "x"], "r-prop-3", "user", {},
                Path("/i/data/upgrade.log"),
                unit_properties=["RuntimeMaxSec=1320", "Restart=always"],
            )

    def test_restart_no_is_always_present(self) -> None:
        argv = uj.build_service_argv(
            ["bash", "x"], "r-prop-4", "user", {},
            Path("/i/data/upgrade.log"),
            unit_properties=["RuntimeMaxSec=1320"],
        )
        assert "--property=Restart=no" in argv


# ── kind scoping at the REAL drain seam ─────────────────────────────────────


class _DrainHarness:
    """Drives ``InstanceManager.drain_pending_system_execution`` with the
    spawn seam stubbed (house precedent: test_upgrade_tools.py
    ``TestManagerDrainPendingExecution``)."""

    EXECUTOR_PID = 424242

    def __init__(self, tmp_path: Path) -> None:
        from daemon.manager import InstanceManager

        self.mgr = object.__new__(InstanceManager)  # skip heavy __init__
        self.mgr._pending_system_executions = {}
        self.install = tmp_path / "drain-install"
        (self.install / "releases").mkdir(parents=True)
        uj.journal_init(self.install)
        uj.ensure_extensions(self.install)
        self.scripts = tmp_path / "drain-scripts"
        self.scripts.mkdir(parents=True, exist_ok=True)
        for name in ("promote.sh", "restart.sh"):
            (self.scripts / name).write_text(
                "#!/usr/bin/env bash\n# fixture stub — never executed\n",
                encoding="utf-8",
            )
        self.calls: list[dict[str, Any]] = []
        # Review-fix M2 pin surface: the stub's CONTRACTED branch report
        # (mode note) and identity-stamper firing are parametrizable so
        # the reaper-identity legs can exercise the REAL spawn shapes —
        # the defaults preserve the pre-M2 stub behavior byte-for-byte
        # EXCEPT the note, which now reports the SERVICE branch the
        # default stamper-firing implies (in the real seam the stamper
        # fires ONLY on the service branch — a legacy note + a fired
        # stamper is a shape the seam cannot produce).
        self.spawn_mode_note = "service=(stubbed-unit) (bus=system)"
        self.fire_stamper = True

    # Annotations copied VERBATIM from the real seam
    # (upgrade_journal.spawn_executor) so a signature change breaks visibly
    # here instead of leaving a stale hand-copy that silently stops seeing
    # the new kwarg (tidier low #8).
    def spawn_stub(
        self,
        argv: list[str],
        install_dir: Path,
        extra_env: dict[str, str] | None = None,
        *,
        run_id: str | None = None,
        unit_prefix: str = "ensemble-upgrade-",
        unit_properties: list[str] | None = None,
        identity_stamper=None,
    ) -> tuple[int, str]:
        self.calls.append(
            {
                "argv": list(argv),
                "install_dir": Path(str(install_dir)),
                "extra_env": dict(extra_env or {}),
                "unit_prefix": unit_prefix,
                "unit_properties": (
                    list(unit_properties) if unit_properties is not None else None
                ),
                "run_id": run_id,
            }
        )
        # D3-E3: fire the identity stamper EXACTLY as the real seam does
        # (immediately after the spawn, before returning) so the drain-path
        # identity pins exercise the real handoff shape.
        if identity_stamper is not None and self.fire_stamper:
            identity_stamper(f"{unit_prefix}{run_id}", "system")
        return self.EXECUTOR_PID, self.spawn_mode_note

    def arm_and_drain(
        self,
        kind: str,
        run_id: str,
        target: str = "v0.0.1-test",
        env: str = "demo",
        install_dir: Path | None = None,
    ) -> bool:
        install = Path(install_dir) if install_dir is not None else self.install
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id=run_id, kind=kind, env=env, target=target,
                armed_by_instance="inst-drain-h",
            ),
        )
        iid = "inst-drain-h"
        self.mgr._pending_system_executions[iid] = {
            "instance_id": iid,
            "kind": kind,
            "install_dir": str(install),
            "scripts_dir": str(self.scripts),
            "run_id": run_id,
            "env": env,
            "target": target,
        }
        return asyncio.run(self.mgr.drain_pending_system_execution(iid))


@pytest.fixture
def drain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _DrainHarness:
    h = _DrainHarness(tmp_path)
    monkeypatch.setattr(uj, "spawn_executor", h.spawn_stub)
    return h


class TestKindScopedRuntimeMaxSec:
    def test_promote_arm_carries_the_derived_bound(
        self, drain: _DrainHarness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _clear_derivation_env(monkeypatch)
        # D3-D: pin the optional CollectMode property OFF so the exact-list
        # assertion below stays host-independent (the append case has its
        # own leg).
        monkeypatch.setattr(uj, "collect_mode_property_or_none", lambda: None)
        assert drain.arm_and_drain("promote", "r-kind-promote-1") is True
        assert drain.calls, "the spawn seam was never reached"
        assert drain.calls[0]["unit_properties"] == ["RuntimeMaxSec=1320"]

    def test_restart_arm_carries_none(
        self, drain: _DrainHarness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _clear_derivation_env(monkeypatch)
        monkeypatch.setattr(uj, "collect_mode_property_or_none", lambda: None)
        assert drain.arm_and_drain("restart", "r-kind-restart-1") is True
        assert drain.calls, "the spawn seam was never reached"
        assert drain.calls[0]["unit_properties"] is None

    def test_promote_arm_derives_from_the_env_soak(
        self, drain: _DrainHarness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENSEMBLE_PROMOTE_SOAK_S", "600")
        monkeypatch.delenv("PROMOTE_TOTAL_DEADLINE_S", raising=False)
        monkeypatch.setattr(uj, "collect_mode_property_or_none", lambda: None)
        assert drain.arm_and_drain("promote", "r-kind-promote-2") is True
        assert drain.calls[0]["unit_properties"] == ["RuntimeMaxSec=1620"]

    def test_promote_arm_appends_collect_mode_when_supported(
        self, drain: _DrainHarness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """D3-D (Wave 5 §2.4 ``--collect`` caveat): on a systemd ≥252 host
        the promote unit carries the OPTIONAL terminal-status-retention
        property AFTER RuntimeMaxSec; the restart arm NEVER does (the
        property is promote-scoped like the bound itself).

        Review-fix M1 (2026-11-20): SEMANTIC, not tautological — the
        collector is REAL; only the host-version gate
        (``systemd_version_cached``) is stubbed, so the property VALUE
        itself is pinned. A regression back to the FLUSHING mode
        (``CollectMode=inactive-or-failed`` — per systemd.unit(5) exactly
        ``--collect``'s implied value, which unloads the failed unit and
        flushes ExecMainStatus, leaving the unit_terminal classifier branch
        unreachable — verified on-host, systemd 255) FAILS this leg, as
        does a broken ≥252 gate on either side."""
        _clear_derivation_env(monkeypatch)
        monkeypatch.setattr(uj, "systemd_version_cached", lambda: 252)
        assert drain.arm_and_drain("promote", "r-kind-promote-3") is True
        assert drain.calls[0]["unit_properties"] == [
            "RuntimeMaxSec=1320", "CollectMode=inactive",
        ]
        assert drain.arm_and_drain("restart", "r-kind-restart-3") is True
        assert drain.calls[-1]["unit_properties"] is None


class TestM1CollectModeRetentionValue:
    """Review-fix M1 (2026-11-20) — the CollectMode VALUE is the
    terminal-status-RETAINING mode, pinned SEMANTICALLY (the collector is
    REAL; only the host-version gate is stubbed — the old pin mocked the
    collector to echo the asserted string, catching nothing).

    What these legs would CATCH: (a) any regression back to
    ``CollectMode=inactive-or-failed`` (the flushing mode — the M1 defect
    itself, at the collector, at the drain composition, or on the built
    argv); (b) a broken version gate (below-252 emission / ≥252 omission /
    unreadable-version emission — the degrade-safety contract)."""

    def test_supported_host_emits_the_retaining_mode(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(uj, "systemd_version_cached", lambda: 255)
        assert uj.collect_mode_property_or_none() == "CollectMode=inactive"

    def test_boundary_252_emits_251_omits(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(uj, "systemd_version_cached", lambda: 252)
        assert uj.collect_mode_property_or_none() == "CollectMode=inactive"
        monkeypatch.setattr(uj, "systemd_version_cached", lambda: 251)
        assert uj.collect_mode_property_or_none() is None

    def test_unreadable_version_omits_the_property(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(uj, "systemd_version_cached", lambda: None)
        assert uj.collect_mode_property_or_none() is None

    def test_the_property_lands_on_the_built_service_argv(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The retention value must survive to the EXECUTED argv — the
        classifier's unit_terminal branch reads what systemd actually
        got, not what the composition list claims."""
        _clear_derivation_env(monkeypatch)
        monkeypatch.setattr(uj, "systemd_version_cached", lambda: 255)
        props: list[str] = [f"RuntimeMaxSec={uj.derived_runtime_max_sec()}"]
        collect_mode = uj.collect_mode_property_or_none()
        assert collect_mode is not None
        props.append(collect_mode)
        argv = uj.build_service_argv(
            ["bash", "promote.sh", "demo"], "r-m1-argv-1", "user", {},
            Path("/i/data/upgrade.log"), unit_properties=props,
        )
        assert "--property=CollectMode=inactive" in argv, argv
        assert not any(
            t.endswith("CollectMode=inactive-or-failed") for t in argv
        ), argv


# ── M2 (review-fix, 2026-11-20): reaper unit identity from the ACTUAL
# spawn mode — the no-unit host class must reach a TERMINAL classification.


class _RecordingSweep:
    """Captures enqueue_reaper params at the drain seam (no real queue)."""

    def __init__(self) -> None:
        self.jobs: list[dict[str, Any]] = []

    def enqueue_reaper(
        self, pid, argv_summary, install_dir, run_id,
        unit_name="", unit_bus="",
    ) -> None:
        self.jobs.append({
            "pid": pid, "argv_summary": list(argv_summary),
            "install_dir": Path(str(install_dir)), "run_id": run_id,
            "unit_name": unit_name, "unit_bus": unit_bus,
        })


class TestM2ReaperUnitIdentityFromActualSpawnMode:
    """Review-fix M2 (2026-11-20): pre-fix, the drain seam derived the
    reaper's unit_name from ``kind`` — on a non-systemd/launchd host the
    detector lands the LEGACY setsid branch (NO unit exists), yet the
    reaper was handed ``ensemble-upgrade-<run_id>``: the classifier probed
    a nonexistent unit until the poll cap and degraded to
    ``executor_liveness_unverifiable`` — ``executor_exit`` never written,
    the restart arm never closed (the 2026-10-31 livelock class, returned
    on that host class).

    What these legs would CATCH: (a) a regression to kind-derived unit
    names on a legacy spawn (the first leg fails the moment unit_name is
    non-empty); (b) the legacy job failing to reach a TERMINAL
    executor_exit through the real worker (the second leg); (c) the unit
    path degrading (stamper identity / prefix fallback / bus threading —
    the remaining legs)."""

    def test_legacy_spawn_enqueues_empty_unit_name(
        self, drain: _DrainHarness
    ) -> None:
        from daemon.manager import InstanceManager

        sweep = _RecordingSweep()
        drain.mgr._upgrade_journal_sweep = sweep  # type: ignore[assignment]
        drain.spawn_mode_note = "(daemonized, start_new_session)"
        drain.fire_stamper = False  # the legacy branch never stamps a unit
        assert drain.arm_and_drain("promote", "r-m2-legacy-1") is True
        assert sweep.jobs, "the reaper was never enqueued"
        job = sweep.jobs[-1]
        assert job["unit_name"] == "", (
            f"legacy spawn must enqueue unit_name='' — got {job['unit_name']!r}"
        )
        assert job["unit_bus"] == ""
        # the kind-derived name is GONE on this host class (the M2 defect)
        assert job["unit_name"] != "ensemble-upgrade-r-m2-legacy-1"

    def test_legacy_job_reaches_terminal_executor_exit_through_the_worker(
        self, drain: _DrainHarness, tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The pin the M2 fix exists for: the no-unit host class reaches a
        TERMINAL executor classification. Drives the REAL sweep worker with
        the EXACT job the fixed seam enqueued (params recorded, not
        hand-built) — pre-fix the same enqueue would have carried a unit
        name and never emitted executor_exit."""
        from daemon.services.upgrade_journal_sweep import (
            ReaperJob, UpgradeJournalSweepService,
        )

        sweep = _RecordingSweep()
        drain.mgr._upgrade_journal_sweep = sweep  # type: ignore[assignment]
        drain.spawn_mode_note = "(daemonized, start_new_session)"
        drain.fire_stamper = False
        assert drain.arm_and_drain("restart", "r-m2-legacy-2") is True
        rec = sweep.jobs[-1]
        assert rec["unit_name"] == ""

        monkeypatch.setenv("ENSEMBLE_EXECUTOR_UNIT_POLL_S", "1")
        monkeypatch.setenv("ENSEMBLE_EXECUTOR_UNIT_REARM_MAX_POLLS", "0")
        # a failing probe: if the job WRONGLY carried a unit name, the
        # classifier would burn its re-arm budget and land on
        # executor_liveness_unverifiable (halt-for-human) — no terminal row.
        monkeypatch.setattr(
            uj, "executor_unit_state_probe",
            lambda unit, bus, **kw: (None, "probe must not be consulted "
                                     "on the legacy path"),
        )
        worker = UpgradeJournalSweepService(
            rec["install_dir"], reconcile_interval_seconds=86400,
            reaper_timeout_seconds=60, manager=None,
        )
        job = ReaperJob(
            pid=rec["pid"], argv_summary=tuple(rec["argv_summary"]),
            install_dir=rec["install_dir"], run_id=rec["run_id"],
            unit_name=rec["unit_name"], unit_bus=rec["unit_bus"],
        )
        asyncio.run(worker._classify_and_journal_exit(
            job, client_exit_code=0, signal_name=None, signal_num=None,
        ))
        rows = [
            e for e in (uj.journal_read(rec["install_dir"]).get("history")
                        or [])
            if e.get("event") == "executor_exit"
        ]
        assert rows, (
            "the no-unit host class never reached a TERMINAL "
            "executor_exit — the restart-arm livelock class (M2)"
        )
        assert "exit_code=0" in rows[-1]["detail"], rows[-1]["detail"]
        assert uj.EXECUTOR_LIVENESS_UNVERIFIABLE_EVENT not in [
            e.get("event")
            for e in (uj.journal_read(rec["install_dir"]).get("history")
                      or [])
        ]

    def test_service_spawn_keeps_the_stamped_unit_identity(
        self, drain: _DrainHarness
    ) -> None:
        sweep = _RecordingSweep()
        drain.mgr._upgrade_journal_sweep = sweep  # type: ignore[assignment]
        drain.spawn_mode_note = (
            "service=ensemble-upgrade-r-m2-svc-1 (bus=system) "
            "(unit in flight; reaper observes unit exit via --wait client)"
        )
        drain.fire_stamper = True
        assert drain.arm_and_drain("promote", "r-m2-svc-1") is True
        job = sweep.jobs[-1]
        assert job["unit_name"] == "ensemble-upgrade-r-m2-svc-1"
        assert job["unit_bus"] == "system"

    def test_service_spawn_with_failed_stamper_falls_back_to_prefix(
        self, drain: _DrainHarness
    ) -> None:
        """The best-effort stamper raised: the sweep's run_id+prefix
        derivation still applies (behavior preserved from pre-M2)."""
        sweep = _RecordingSweep()
        drain.mgr._upgrade_journal_sweep = sweep  # type: ignore[assignment]
        drain.spawn_mode_note = (
            "service=ensemble-restart-r-m2-svc-2 (bus=user) "
            "(client exited rc=0 fast — outcome is journal-truth)"
        )
        drain.fire_stamper = False
        assert drain.arm_and_drain("restart", "r-m2-svc-2") is True
        job = sweep.jobs[-1]
        assert job["unit_name"] == "ensemble-restart-r-m2-svc-2"


# ── D3-E3 (self-service-promote Wave 5, §2.4 / AC-D3-5): the arm-lane
# executor UNIT identity — persisted to pending_op by the identity stamper
# BEFORE the spawn seam returns, and threaded into the reaper job so the
# worker classifies via the UNIT (never the client pid alone).


class TestExecutorUnitIdentity:
    def test_promote_arm_stamps_unit_identity_before_return(
        self, drain: _DrainHarness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _clear_derivation_env(monkeypatch)
        monkeypatch.setattr(uj, "collect_mode_property_or_none", lambda: None)
        assert drain.arm_and_drain("promote", "r-d3e3-promote-1") is True
        op = uj.read_pending_op(drain.install)
        assert op is not None and op.run_id == "r-d3e3-promote-1"
        assert op.executor_unit == "ensemble-upgrade-r-d3e3-promote-1", (
            f"executor_unit not stamped: {op.executor_unit!r}"
        )
        assert op.executor_unit_bus == "system"
        assert op.executor_started_at, "executor_started_at not stamped"
        # owner_pid disambiguation: the watched pid is the CLIENT
        assert op.owner_pid_kind == "client"
        assert op.owner_pid == _DrainHarness.EXECUTOR_PID
        assert op.owner_kind == "executor"  # unchanged (sweep reads it)

    def test_restart_arm_stamps_kind_scoped_unit(
        self, drain: _DrainHarness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _clear_derivation_env(monkeypatch)
        assert drain.arm_and_drain("restart", "r-d3e3-restart-1") is True
        op = uj.read_pending_op(drain.install)
        assert op is not None
        assert op.executor_unit == "ensemble-restart-r-d3e3-restart-1", (
            f"kind-scoped prefix not applied: {op.executor_unit!r}"
        )
        assert op.owner_pid_kind == "client"

    def test_reaper_job_carries_the_unit_name(
        self, drain: _DrainHarness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """AC-D3-5, second half: ``ReaperJob.unit_name`` matches the op's
        ``executor_unit`` — the in-memory observation and the durable
        record name the SAME unit."""
        _clear_derivation_env(monkeypatch)
        monkeypatch.setattr(uj, "collect_mode_property_or_none", lambda: None)
        jobs: list[dict] = []

        class _StubSweep:
            def enqueue_reaper(self, pid, argv_summary, install_dir, run_id,
                               unit_name="", unit_bus="") -> None:
                jobs.append({
                    "pid": pid, "run_id": run_id,
                    "unit_name": unit_name, "unit_bus": unit_bus,
                })

        drain.mgr._upgrade_journal_sweep = _StubSweep()
        assert drain.arm_and_drain("promote", "r-d3e3-promote-2") is True
        assert jobs, "enqueue_reaper was never called"
        job = jobs[0]
        op = uj.read_pending_op(drain.install)
        assert job["unit_name"] == op.executor_unit
        assert job["unit_name"] == "ensemble-upgrade-r-d3e3-promote-2"
        assert job["unit_bus"] == op.executor_unit_bus == "system"

    def test_legacy_branch_stamps_payload_kind_not_client(
        self, drain: _DrainHarness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On the LEGACY branch (no transient unit) the stamper never fires;
        owner_pid IS the payload shell — the post-spawn owner update must
        stamp ``payload``, never leave the field empty."""
        _clear_derivation_env(monkeypatch)

        def _legacy_spawn(argv, install_dir, extra_env=None, *, run_id=None,
                          unit_prefix="ensemble-upgrade-",
                          unit_properties=None, identity_stamper=None):
            # legacy branch contract: the stamper is NEVER invoked
            assert identity_stamper is not None  # threaded, but unused here
            return _DrainHarness.EXECUTOR_PID, "(daemonized, start_new_session)"

        monkeypatch.setattr(uj, "spawn_executor", _legacy_spawn)
        assert drain.arm_and_drain("promote", "r-d3e3-legacy-1") is True
        op = uj.read_pending_op(drain.install)
        assert op is not None
        assert op.owner_pid_kind == "payload"
        assert op.executor_unit == ""  # no unit identity on the legacy path


# ── D3-12/D3-15: the per-run two-file sink ──────────────────────────────────

class TestPerRunLogTargets:
    def test_payload_append_targets_the_per_run_payload_file(
        self, install_min: Path, monkeypatch: pytest.MonkeyPatch, recorder: Recorder
    ) -> None:
        _stub_detect(monkeypatch, uj.SERVICE_BRANCH_SERVICE, "user")
        uj.spawn_executor(
            ["bash", "promote.sh", "live", "--version", "v1"],
            install_min, {}, run_id="r-perrun-1",
        )
        argv = recorder.popen_calls[0]["argv"]
        payload = install_min / "data" / "upgrade" / "live" / "r-perrun-1.payload.log"
        assert f"--property=StandardOutput=append:{payload}" in argv, argv
        assert f"--property=StandardError=append:{payload}" in argv, argv

    def test_narrative_path_is_threaded_in_the_executor_env(
        self, install_min: Path, monkeypatch: pytest.MonkeyPatch, recorder: Recorder
    ) -> None:
        _stub_detect(monkeypatch, uj.SERVICE_BRANCH_SERVICE, "user")
        uj.spawn_executor(
            ["bash", "promote.sh", "live", "--version", "v1"],
            install_min, {}, run_id="r-perrun-2",
        )
        argv = recorder.popen_calls[0]["argv"]
        narrative = install_min / "data" / "upgrade" / "live" / "r-perrun-2.log"
        assert f"--setenv=ENSEMBLE_UPGRADE_LOG_FILE={narrative}" in argv, argv
        # two files, never one: the payload target is a DIFFERENT path
        payload = install_min / "data" / "upgrade" / "live" / "r-perrun-2.payload.log"
        assert narrative != payload
        assert f"--property=StandardOutput=append:{payload}" in argv, argv

    def test_pointer_line_names_both_files(
        self, install_min: Path, monkeypatch: pytest.MonkeyPatch, recorder: Recorder
    ) -> None:
        _stub_detect(monkeypatch, uj.SERVICE_BRANCH_SERVICE, "user")
        uj.spawn_executor(
            ["bash", "promote.sh", "sandbox", "--version", "v1"],
            install_min, {}, run_id="r-perrun-3",
        )
        aggregate = install_min / "data" / "upgrade.log"
        text = aggregate.read_text(encoding="utf-8")
        assert "run_id=r-perrun-3" in text
        assert "narrative=" in text and "r-perrun-3.log" in text
        assert "payload=" in text and "r-perrun-3.payload.log" in text

    @pytest.mark.parametrize(
        "argv,expected",
        [
            (["bash", "promote.sh", "live"], "live"),
            (["bash", "promote.sh", "sandbox"], "sandbox"),
            (["bash", "promote.sh", "demo"], "demo"),
            (["bash", "promote.sh"], "demo"),  # unresolvable ⇒ shell default
        ],
    )
    def test_env_scope_comes_from_the_argv_token(
        self, install_min: Path, monkeypatch: pytest.MonkeyPatch, recorder: Recorder,
        argv: list[str], expected: str,
    ) -> None:
        _stub_detect(monkeypatch, uj.SERVICE_BRANCH_SERVICE, "user")
        uj.spawn_executor(argv, install_min, {}, run_id="r-scope-1")
        path = recorder.popen_calls[0]["argv"]
        assert any(
            t == f"--setenv=ENSEMBLE_UPGRADE_LOG_FILE="
                 f"{install_min / 'data' / 'upgrade' / expected / 'r-scope-1.log'}"
            for t in path
        ), path

    def test_unresolvable_scope_never_degrades_to_live(self) -> None:
        assert uj._ceremony_env_scope(["bash", "x"]) == "demo"
        assert uj._ceremony_env_scope(None) == "demo"
        assert uj._ceremony_env_scope(["bash", "x", "LIVE"]) == "demo"


# ── D3-6/R7: the client stderr is a FILE, never a PIPE ──────────────────────


class TestNoClientPipe:
    def test_client_stderr_is_a_file(
        self, install_min: Path, monkeypatch: pytest.MonkeyPatch, recorder: Recorder
    ) -> None:
        _stub_detect(monkeypatch, uj.SERVICE_BRANCH_SERVICE, "user")
        uj.spawn_executor(
            ["bash", "promote.sh", "demo", "--version", "v1"],
            install_min, {}, run_id="r-pipe-1",
        )
        kw = recorder.popen_calls[0]
        assert kw["stderr"] is not subprocess.PIPE, kw["stderr"]
        assert kw["stdout"] is subprocess.DEVNULL
        # the client's stderr file lives beside the payload and is the THIRD
        # name of the per-run family — `<run_id>.client.log` (A2, code council
        # 2026-10-30: the old `payload.with_suffix(".client.log")` produced
        # `<run_id>.payload.client.log`, a fourth name the retention fence did
        # not cover as the current run's file)
        expected = install_min / "data" / "upgrade" / "demo" / "r-pipe-1.client.log"
        assert expected.is_file(), sorted(p.name for p in expected.parent.iterdir())
        assert Path(kw["stderr"].name) == expected
        assert not (install_min / "data" / "upgrade" / "demo"
                    / "r-pipe-1.payload.client.log").exists()

    def test_systemd_unavailable_triage_reads_the_client_file(
        self, install_min: Path, monkeypatch: pytest.MonkeyPatch, recorder: Recorder
    ) -> None:
        """R7: redirecting the client's stderr to a file must NOT silence the
        fail-closed systemd-unavailable refusal."""
        _stub_detect(monkeypatch, uj.SERVICE_BRANCH_SERVICE, "user")
        recorder.next_proc = FakeProc(rc=1)

        original = recorder.popen

        def popen_writing_signature(argv, **kwargs):
            proc = original(argv, **kwargs)
            target = kwargs.get("stderr")
            if hasattr(target, "write"):
                target.write(b"Failed to connect to bus: No such file or directory")
                target.flush()
            return proc

        monkeypatch.setattr(uj.subprocess, "Popen", popen_writing_signature)
        with pytest.raises(uj.ExecutorSystemdUnavailable):
            uj.spawn_executor(
                ["bash", "promote.sh", "live"], install_min, {}, run_id="r-pipe-2",
            )


    def test_unreadable_client_log_refuses_instead_of_guessing(
        self, install_min: Path, monkeypatch: pytest.MonkeyPatch, recorder: Recorder
    ) -> None:
        """A7 (code council 2026-10-30): the fail-closed systemd-unavailable
        triage had a silent hole — if the client log could not be OPENED for
        append AND the tail read then failed, the empty tail read as "no
        systemd signature" and the code fell through to "payload failed fast —
        journal is truth": a conclusion the triage could not observe (and if
        systemd-run really had failed, NO shell ever runs, so the journal stays
        silent and the operator sees nothing). Both halves must fail, which is
        why the double-failure case is pinned explicitly."""
        _stub_detect(monkeypatch, uj.SERVICE_BRANCH_SERVICE, "user")
        recorder.next_proc = FakeProc(rc=1)

        real_open = Path.open

        def open_without_append(self: Path, mode: str = "r", *a, **k):
            if self.name.endswith(".client.log") and mode == "ab":
                raise OSError("read-only file system (A7 fixture)")
            return real_open(self, mode, *a, **k)

        monkeypatch.setattr(Path, "open", open_without_append)
        with pytest.raises(uj.ExecutorSystemdUnavailable) as exc:
            uj.spawn_executor(
                ["bash", "promote.sh", "live"], install_min, {}, run_id="r-a7-1",
            )
        assert "client-log-unavailable" in str(exc.value)


# ── T4.4/D3-9: the enriched still-running row + the unchanged 660 s ─────────


class TestStillRunningRowEnriched:
    def _service(self):
        from daemon.services.upgrade_journal_sweep import UpgradeJournalSweepService

        return object.__new__(UpgradeJournalSweepService)

    def test_row_carries_narrative_phase_and_elapsed(
        self, install_min: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        run_id = "r-still-1"
        narr = install_min / "data" / "upgrade" / "live" / f"{run_id}.log"
        narr.parent.mkdir(parents=True, exist_ok=True)
        narr.write_text(
            "2026-01-01T00:00:00Z phase-marker: promote:preflight\n"
            "2026-01-01T00:00:05Z phase-marker: promote:soak\n",
            encoding="utf-8",
        )
        state = install_min / "releases" / "state.json"
        state.write_text(
            '{"current":null,"previous":null,"in_flight":null,'
            '"history":[{"ts":"2026-01-01T00:00:05Z","event":"x","detail":"y"}]}',
            encoding="utf-8",
        )
        job = SimpleNamespace(install_dir=install_min, run_id=run_id, pid=4321)
        asyncio.run(
            self._service()._journal_executor_still_running(job, 660)
        )
        hist = uj.journal_read(install_min)["history"]
        row = hist[-1]
        assert row["event"] == "executor_still_running", row
        detail = row["detail"]
        assert f"narrative={narr}" in detail, detail
        assert "last=2026-01-01T00:00:05Z phase-marker: promote:soak" in detail, detail
        assert re.search(r"last_journal_activity=\d+s ago", detail), detail
        assert "still running after 660s" in detail, detail

    def test_row_degrades_gracefully_without_a_narrative(
        self, install_min: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        job = SimpleNamespace(install_dir=install_min, run_id="r-still-2", pid=4322)
        asyncio.run(self._service()._journal_executor_still_running(job, 660))
        detail = uj.journal_read(install_min)["history"][-1]["detail"]
        assert "narrative=(no per-run narrative)" in detail, detail
        assert "last=unknown" in detail, detail

    def test_reaper_timeout_default_is_still_660(self) -> None:
        """M21: the enrichment must not move the threshold."""
        from daemon import config as cfg
        from daemon.services.upgrade_journal_sweep import (
            DEFAULT_REAPER_TIMEOUT_SECONDS,
        )

        assert DEFAULT_REAPER_TIMEOUT_SECONDS == 660
        settings_field = cfg.ServicesConfig.model_fields[
            "upgrade_journal_reaper_timeout_seconds"
        ]
        assert settings_field.default == 660
        ge = [getattr(m, "ge", None) for m in (settings_field.metadata or [])]
        assert 60 in ge, f"the sub-minute floor must stay 60s: {settings_field.metadata}"


# ── T2.17/A6: the live-lane soak refusal — executed, fenced ─────────────────

_LIVE_PATH_PATTERNS = ("/home/nea/agents-ensemble", "/home/nea/ensemble-src")
_REPO = Path(__file__).resolve().parents[3]


def _assert_not_live(path: Path) -> None:
    s = str(path)
    for pat in _LIVE_PATH_PATTERNS:
        assert not (s == pat or s.startswith(pat + "/")), f"FENCE: live path {s}"


@pytest.fixture
def shell_fence(tmp_path: Path):
    """A fenced sandbox for the two promote.sh legs.

    FENCE (phase5 §3, canonical): ``HOME`` and the live-lane install root are
    ``tmp_path``-derived and ASSERTED non-live BEFORE any pipeline script runs;
    ``POSTGRES_*`` / ``ENSEMBLE_*`` are scrubbed PER VARIABLE (the
    ``env -u POSTGRES_*`` idiom is a silent NO-OP in bash and is banned);
    the port is explicit and never 9797/7979.
    """
    home = tmp_path / "home"
    live_root = home / "agents-ensemble"  # what `resolve_env live` derives
    (live_root / "releases").mkdir(parents=True)
    (live_root / ".env").write_text("PORT=8079\n", encoding="utf-8")
    uj.journal_init(live_root)  # a real journal, so the halt row is assertable
    assert not (live_root / ".env").read_text().count("9797")

    env: dict[str, str] = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
        "TMPDIR": str(tmp_path / "tmp"),
        "PORT": "8079",
        "LOG_TAG": "pf-pack-h",
        "ENSEMBLE_PROMOTE_SOAK_S": "600",
    }
    (tmp_path / "tmp").mkdir(parents=True, exist_ok=True)

    # FENCE ASSERTION — resolve the live env root the way the script will and
    # refuse to proceed if it is not inside tmp_path (fails closed).
    probe = subprocess.run(
        ["bash", "-c",
         '. "$1/scripts/upgrade/lib.sh"; resolve_env live; '
         'printf "%s" "$INSTALL_DIR"', "_", str(_REPO)],
        cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=120,
    )
    resolved = Path(probe.stdout.strip() or "/nonexistent")
    if probe.returncode != 0 or not str(resolved).startswith(str(tmp_path)):
        pytest.fail(
            "FENCE: refusing to invoke promote.sh — the live install root "
            f"resolved OUTSIDE the sandbox (rc={probe.returncode}, "
            f"resolved={resolved!r}, stderr={probe.stderr[-400:]!r})"
        )
    _assert_not_live(resolved)
    return SimpleNamespace(home=home, install=resolved, env=env, tmp=tmp_path)


def _run_promote(fence, target: str, extra_env: dict[str, str]) -> subprocess.CompletedProcess:
    env = dict(fence.env)
    env.update(extra_env)
    _assert_not_live(fence.install)
    return subprocess.run(
        ["timeout", "-k", "5", "120",
         "bash", str(_REPO / "scripts" / "upgrade" / "promote.sh"),
         target, "--version", "v0.0.1-test", "--f2-verified-closed"],
        cwd=str(fence.tmp), env=env, capture_output=True, text=True, timeout=180,
    )


class TestLiveSoakPolicyRefusal:
    def test_live_arm_with_soak_over_300_refuses(self, shell_fence) -> None:
        """T2.17/A6: the long-soak knob is a SANDBOX drill; the live lane
        refuses it (exit 78) before any staged-ness or journal work."""
        proc = _run_promote(
            shell_fence, "live", {"ENSEMBLE_UPGRADE_LIVE": "1"},
        )
        assert proc.returncode == 78, (proc.returncode, proc.stderr[-800:])
        assert "refused on the live lane" in proc.stderr, proc.stderr[-1500:]
        # the refusal is the FIRST policy event, not a downstream accident
        assert "not staged" not in proc.stderr.lower(), proc.stderr[-800:]
        # and it is a JOURNALED halt naming the knob, not a bare exit
        row = uj.journal_read(shell_fence.install)["history"][-1]
        assert row["event"] == "halt", row
        assert "exceeds 300 on the live lane" in row["detail"], row

    def test_same_soak_is_accepted_on_a_sandbox_target(self, shell_fence) -> None:
        """The acceptance side of the same predicate: the sandbox lane does
        NOT emit the live-lane refusal (it proceeds until its own staged-ness
        check, which is the expected next refusal in an empty sandbox)."""
        proc = _run_promote(
            shell_fence, "sandbox",
            {"INSTALL_DIR": str(shell_fence.install), "PORT": "8079"},
        )
        assert "exceeds 300 on the live lane" not in proc.stderr, proc.stderr[-1500:]

    def test_live_refusal_is_pinned_ahead_of_the_deadline_arming(self) -> None:
        """Structural ordering pin: the live soak guard must sit BEFORE the
        preflight deadline machinery (a refusal after the deadline armed would
        leave the ceremony half-armed)."""
        text = (_REPO / "scripts" / "upgrade" / "promote.sh").read_text(
            encoding="utf-8"
        )
        guard = text.find('if [ "$UP_TARGET" = "live" ] && [ "$SOAK_S" -gt 300 ]')
        assert guard > 0, "the live-lane SOAK_S guard is missing from promote.sh"
        deadline = text.find("_enforce_deadline")
        assert deadline > 0
        assert guard < deadline, "the live soak guard must precede the deadline arming"


# ── BLOCKER-1 (2026-11-10): the DEMO-lane confirm forwarding ────────────────
#
# scripts/upgrade/lib.sh now demands ENSEMBLE_INSTALL_DEMO=1 for a DEMO
# upgrade (require_demo_guard — the DEMO counterpart of the LIVE lane's
# ENSEMBLE_UPGRADE_LIVE). The executor strips confirm vars from the ambient
# environment, so WITHOUT a forwarding seam a daemon-armed DEMO promote
# would ALWAYS exit 78 and the daemon's own demo lane would be dead.
#
# The forwarding is EXPLICIT-EXTRA ONLY (never the allowlist / prefix path)
# and SCOPED: minted only when the arm's target is demo AND the arm's
# install dir provably IS the demo install (the candidates lib.sh resolves).
# These pins drive the REAL drain seam with the spawn stubbed.


class TestDemoArmConfirmForwarding:
    """The daemon's demo lane must survive the demo confirm gate."""

    @staticmethod
    def _prepare_install(path: Path) -> Path:
        path.mkdir(parents=True, exist_ok=True)
        (path / "releases").mkdir(parents=True, exist_ok=True)
        uj.journal_init(path)
        uj.ensure_extensions(path)
        return path

    def test_demo_target_forwards_the_confirm_var(
        self, drain: _DrainHarness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(a) A demo-target arm whose install dir IS the demo install
        ($HOME/agents-ensemble-demo) ⇒ ENSEMBLE_INSTALL_DEMO=1 rides the
        explicit-extra merge, and the constructed executor env carries it."""
        home = tmp_path / "fake-home"
        home.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
        monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
        demo_install = self._prepare_install(home / "agents-ensemble-demo")
        assert drain.arm_and_drain(
            "promote", "r-demo-fwd-1", install_dir=demo_install,
        ) is True
        assert drain.calls, "the spawn seam was never reached"
        extra = drain.calls[0]["extra_env"]
        assert extra.get("ENSEMBLE_INSTALL_DEMO") == "1", extra
        # the var reaches the executor env through the explicit-extra merge
        built = uj.executor_env(extra)
        assert built.get("ENSEMBLE_INSTALL_DEMO") == "1", built

    def test_live_target_does_not_forward_the_demo_confirm(
        self, drain: _DrainHarness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(b) A live-target arm ⇒ NOT forwarded: the live lane keeps its own
        ENSEMBLE_UPGRADE_LIVE factor and the demo confirm never leaks in."""
        home = tmp_path / "fake-home"
        home.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
        monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
        demo_install = self._prepare_install(home / "agents-ensemble-demo")
        assert drain.arm_and_drain(
            "promote", "r-demo-fwd-live", env="live", install_dir=demo_install,
        ) is True
        extra = drain.calls[0]["extra_env"]
        assert "ENSEMBLE_INSTALL_DEMO" not in extra, extra

    def test_sandbox_target_does_not_forward_the_demo_confirm(
        self, drain: _DrainHarness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(b) A sandbox-target arm ⇒ NOT forwarded (the sandbox lane is
        exempt from the demo gate by design)."""
        home = tmp_path / "fake-home"
        home.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
        monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
        demo_install = self._prepare_install(home / "agents-ensemble-demo")
        assert drain.arm_and_drain(
            "promote", "r-demo-fwd-sbx", env="sandbox", install_dir=demo_install,
        ) is True
        extra = drain.calls[0]["extra_env"]
        assert "ENSEMBLE_INSTALL_DEMO" not in extra, extra

    def test_unknown_target_does_not_forward_the_demo_confirm(
        self, drain: _DrainHarness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(b) An unknown / empty target ⇒ NOT forwarded (fail-closed)."""
        home = tmp_path / "fake-home"
        home.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
        monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
        demo_install = self._prepare_install(home / "agents-ensemble-demo")
        assert drain.arm_and_drain(
            "promote", "r-demo-fwd-unknown", env="", install_dir=demo_install,
        ) is True
        extra = drain.calls[0]["extra_env"]
        assert "ENSEMBLE_INSTALL_DEMO" not in extra, extra

    def test_demo_target_with_a_non_demo_install_dir_is_not_forwarded(
        self, drain: _DrainHarness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(b) A demo-target arm whose install dir is NOT a demo candidate ⇒
        NOT forwarded — the scoping is never a blanket export."""
        home = tmp_path / "fake-home"
        home.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
        monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
        other = self._prepare_install(tmp_path / "not-the-demo-install")
        assert drain.arm_and_drain(
            "promote", "r-demo-fwd-other", install_dir=other,
        ) is True
        extra = drain.calls[0]["extra_env"]
        assert "ENSEMBLE_INSTALL_DEMO" not in extra, extra

    def test_layer1_demo_home_shape_is_forwarded(
        self, drain: _DrainHarness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The Layer-1 demo HOME shape (HOME's basename IS the demo install
        dir) is a demo candidate too — the pin mirrors lib.sh's
        _install_dir_candidates."""
        home = tmp_path / "layer1" / "agents-ensemble-demo"
        home.mkdir(parents=True)
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
        monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
        demo_install = self._prepare_install(home)
        assert drain.arm_and_drain(
            "promote", "r-demo-fwd-layer1", install_dir=demo_install,
        ) is True
        extra = drain.calls[0]["extra_env"]
        assert extra.get("ENSEMBLE_INSTALL_DEMO") == "1", extra

    def test_restart_arm_does_not_forward_the_demo_confirm(
        self, drain: _DrainHarness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The RESTART lane is untouched by the demo gate (it has its own
        live-only guard) ⇒ never forwards the demo confirm."""
        home = tmp_path / "fake-home"
        home.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
        monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
        demo_install = self._prepare_install(home / "agents-ensemble-demo")
        assert drain.arm_and_drain(
            "restart", "r-demo-fwd-restart", install_dir=demo_install,
        ) is True
        extra = drain.calls[0]["extra_env"]
        assert "ENSEMBLE_INSTALL_DEMO" not in extra, extra

    def test_confirm_var_is_not_in_the_allowlist_or_the_prefixes(self) -> None:
        """DISCIPLINE pin: the var rides the EXPLICIT-extra merge ONLY — the
        allowlist and the prefix list stay untouched (the allowlist's own
        comments pin that confirm vars cross the systemd boundary through the
        explicit-extra merge alone)."""
        assert "ENSEMBLE_INSTALL_DEMO" not in uj.EXECUTOR_ENV_ALLOWLIST
        assert "ENSEMBLE_INSTALL_DEMO" not in uj.EXECUTOR_ENV_PREFIXES
        assert not any(
            p.startswith("ENSEMBLE_INSTALL_DEMO") for p in uj.EXECUTOR_ENV_PREFIXES
        )

    def test_ambient_demo_confirm_does_not_leak_through_executor_env(self) -> None:
        """DISCIPLINE pin: an AMBIENT ENSEMBLE_INSTALL_DEMO=1 in the daemon's
        own environment is stripped by executor_env (allowlist path) — only
        the explicit-extra merge carries it."""
        import os as _os
        prev = _os.environ.get("ENSEMBLE_INSTALL_DEMO")
        _os.environ["ENSEMBLE_INSTALL_DEMO"] = "1"
        try:
            env = uj.executor_env(None)
            assert "ENSEMBLE_INSTALL_DEMO" not in env, env
        finally:
            if prev is None:
                _os.environ.pop("ENSEMBLE_INSTALL_DEMO", None)
            else:
                _os.environ["ENSEMBLE_INSTALL_DEMO"] = prev
