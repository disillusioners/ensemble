"""Unit tests for ``daemon/tools/upgrade_tools.py`` — the P2.2 tool surface
(all 4 tools: release_info, upgrade_status, system_restart, system_upgrade).

Covers the phase2-plan T6/T7/T8 acceptance translated from session-smoke to
committed, reproducible-from-tree tests (review minor #3):

* **Read-pair parity (T6)** — ``release_info`` output fields 1:1 against the
  REAL ``scripts/upgrade/status.sh`` field set, on a /tmp fixture install
  tree with the REAL P2.1 journal schema (written by lib.sh itself:
  releases/current symlink, manifest identity fields, in_flight txn,
  history, quarantine, lock, .launcher-state). ``upgrade_status``
  round-trips a run: run_id from an armed pending_op → in-flight read →
  terminal read keyed by the SAME run_id (the cross-death join).
* **Refusal matrix** — EVERY distinct ``reason=<token>`` asserted by name,
  each in its own test (tool-api-design §2 error vocabulary).
* **3-factor LIVE gate (§4.3)** — each factor missing ALONE refuses;
  spoofed origin sources stamp NO window; fabricated user_confirmed alone
  refuses; the PASS case runs ONLY under a FAKE live marker with a /tmp
  fixture install dir (never a real live anything).
* **Nonce lifecycle through the tool** — mint on dry_run → consume on armed
  → replay refused → TTL expiry.
* **Sequencing (D2/D3)** — armed tools return with NO process spawned
  inside the call (Popen recorder + marker + journal assertions); the
  restart banner reads RESTART SCHEDULED, the upgrade banner UPGRADE
  ARMED (N5 wording, P2.3 — armed/deferred, not scheduled); a second
  arm while active is pipeline-busy naming the run_id.
* **dry_run default TRUE** — the default call mutates nothing (journal
  byte-identical, no lock, no marker, zero spawns), except the labeled
  live-nonce mint on a fake-live dry_run.

Live-safety: no test touches ~/agents-ensemble, port 9797, prod DB, or any
real install. ``ENSEMBLE_SELF_ENV`` is monkeypatched; install dirs are
redirected to ``tmp_path`` fixtures; the only subprocess invocations are
read-only status.sh runs and restart.sh refusal probes (the deliberately-
mismatched --run-id preflight, and the M6 no-arg/explicit-target checks —
every one exits 78 BEFORE any stop step). Subprocess env dicts carry a
fake tmp HOME (M3): no test can reach a real ~/agents-ensemble* path.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import re
import shutil
import subprocess
import errno
import pathlib
import pwd
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

import daemon.tools.upgrade_db_preflight as udp
import daemon.tools.upgrade_tools as ut
from daemon.tools import upgrade_journal as uj
from daemon.tools.job_queue import create_job_tools
from daemon.tools.upgrade_tools import create_upgrade_tools
from tests.unit.tools.test_probe_outcome_truthfulness import (
    CLASS_REFUSED,
    probe_outcome_class,
)
from tests.unit.tools.test_upgrade_db_preflight import (
    _ARTIFACT_NEWEST,
    build_registry_engine,
    insert_registry_row,
)

# Repo root: tests/unit/tools/test_upgrade_tools.py -> parents[3].
REPO_ROOT = Path(__file__).resolve().parents[3]
LIB_SH = REPO_ROOT / "scripts" / "upgrade" / "lib.sh"

UPGRADE_TOOL_NAMES = {"release_info", "upgrade_status", "system_restart", "system_upgrade"}

# A sandbox port for the status.sh parity + executor-env fixtures: none of
# dev 8079 / demo 7979 / prod 9797, and never bound by these tests. Same
# name+type as test_upgrade_journal.py's SANDBOX_PORT (a shared test module
# is P2.3 — until then keep the two aligned).
SANDBOX_PORT = 8399

INSTANCE_ID = "inst-upgrade-tests-1"


# ── Fixture builders ─────────────────────────────────────────────────────────


def _write_manifest(install: Path, version: str, *, rollback_safe: bool = True) -> None:
    rel = install / "releases" / version
    rel.mkdir(parents=True, exist_ok=True)
    (rel / "manifest.json").write_text(
        json.dumps(
            {
                "version": version,
                "binary_version": f"v{version}",
                "staged_at": "2026-08-22T09:00:00Z",
                "rollback_safe": rollback_safe,
                "known_schema_gen": 14,
            }
        ),
        encoding="utf-8",
    )


def _isolated_home(base: Path) -> str:
    """M3 (P2.2 fix pass 2026-08-23): a fake HOME for subprocess env dicts.

    Sandbox ``resolve_env`` canon-checks the REAL ``$HOME/agents-ensemble*``
    paths (``_canon_dir "$HOME/agents-ensemble"`` — a live-path READ on any
    host with an install), and a ``live`` target would read the install's
    ``.env`` directly. Pointing HOME at a throwaway tmp dir removes the last
    real-home dependency from these tests — no subprocess here can reach a
    real ``~/agents-ensemble*`` path."""
    home = base / "fake-home"
    home.mkdir(exist_ok=True)
    return str(home)


@pytest.fixture
def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Staged-install fixture: journal (Python writer), two releases with
    manifests, current symlink → 1.2.2.

    Hermeticity (phase 6, promote-preflight-hang): scrub the ambient
    ``ENSEMBLE_UPGRADE_SCRIPTS_DIR`` pin — this suite can run INSIDE the
    daemon's own environment (e.g. from an agent shell), which carries the
    live-shaped pin; the phase-6 arm-time guard makes that leak OBSERVABLE
    (a stale pinned dir refuses the arm), so without the scrub every
    arm-exercising test would judge the HOST's pinned checkout instead of
    the fallback resolution the tests were written against. Tests that
    deliberately pin a fixture dir (e.g. the malformed-argv preflight
    test) set the var themselves AFTER this scrub."""
    monkeypatch.delenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", raising=False)
    inst = tmp_path / "install"
    (inst / "releases").mkdir(parents=True)
    uj.journal_init(inst)
    uj.ensure_extensions(inst)
    _write_manifest(inst, "1.2.2")
    _write_manifest(inst, "1.2.3")
    (inst / "current").symlink_to("releases/1.2.2")
    return inst


@pytest.fixture
def unresolved_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Force ``_self_env_marker()`` to return None (auto-derive signals all
    silenced) — the new ``env-marker-absent`` contract requires explicit
    setup because the auto-derive path would otherwise pick up ambient
    ``POSTGRES_DB`` / install-dir topology from the host (e.g. this dev
    host's ``~/agents-ensemble/.env`` carries POSTGRES_DB=ensemble_prod
    and would auto-resolve live).

    Silences every signal the resolver reads:
    * ``ENSEMBLE_SELF_ENV`` unset
    * ``POSTGRES_DB`` unset
    * ``Path.home()`` redirected to ``<tmp>/fake-home`` — no
      ``agents-ensemble`` / ``agents-ensemble-demo`` subdirs
    * ``sys.frozen = False`` — disables the frozen-binary topology path

    Returns ``tmp_path`` so callers can write install fixtures there.
    Tests that need an install-dir pair the auto-derive-routed resolver
    with an explicit ``monkeypatch.setattr(ut, "_resolve_install_dir",
    ...)`` — the resolver receives the same path but the env string is
    forced to None.
    """
    monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    fake_home = tmp_path / "fake-home"
    fake_home.mkdir(exist_ok=True)
    monkeypatch.setattr(Path, "home", lambda: fake_home)
    monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
    return tmp_path


@pytest.fixture
def no_spawn(monkeypatch: pytest.MonkeyPatch) -> list:
    """Recorder replacing the executor-spawn seam — any spawn attempt inside
    a tool call lands here and fails the zero-spawn asserts (D2/D3: the
    actor tools return BEFORE any execution; the daemonized executor fires
    post-turn). Patches the spawn_executor seam (NOT subprocess.Popen —
    subprocess is a shared module and these tests run their own status.sh
    subprocesses)."""
    calls: list = []

    def _recorder(*args: Any, **kwargs: Any) -> tuple[int, str]:
        calls.append((args, kwargs))
        raise AssertionError(
            f"spawn_executor fired inside the tool call: {args!r} — actor "
            "tools must return BEFORE any execution (D2/D3 arm→return→poll)"
        )

    monkeypatch.setattr(ut, "spawn_executor", _recorder)
    monkeypatch.setattr(uj, "spawn_executor", _recorder)
    return calls


def test_static_no_direct_process_spawn_in_tools_module() -> None:
    """Static companion to the ``no_spawn`` recorder above (D2/D3): the
    tools module itself must contain NO direct process-spawn reference —
    not ``subprocess``, ``Popen``, ``system``, nor ``posix_spawn`` (it
    imports none today; this pins the absence so a future direct-spawn
    regression in a tool body fails the suite). All execution flows
    through the daemonized ``spawn_executor`` seam. AST walk (Names /
    Attributes / import modules + aliases) so docstrings and comments
    that DISCUSS the discipline cannot false-positive; mirrors the
    no-BashProcessRegistry pin in test_upgrade_journal.py."""
    import ast

    source = (REPO_ROOT / "daemon" / "tools" / "upgrade_tools.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)
    code_names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    attr_names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    imported = {
        a.name
        for n in ast.walk(tree)
        if isinstance(n, (ast.Import, ast.ImportFrom))
        for a in n.names
    }
    from_modules = {
        n.module
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.module
    }
    for forbidden in ("subprocess", "Popen", "system", "posix_spawn"):
        assert forbidden not in code_names | attr_names | imported | from_modules, (
            f"upgrade_tools.py executable code references {forbidden!r} — "
            "direct spawning is forbidden; ALL execution must flow through "
            "the daemonized spawn_executor seam (D2/D3 arm→return→post-turn)"
        )
    # The positive half of the contract: the seam itself stays imported.
    assert "spawn_executor" in imported


def test_opt_out_falses_pinned_to_proactive_false_bools() -> None:
    """S2 pin: ``_OPT_OUT_FALSES`` (in upgrade_tools.py) is hand-copied
    from ``daemon.config._PROACTIVE_FALSE_BOOLS``. A drift between the two
    would silently broaden or narrow the opt-out vocabulary — operators
    who rely on the documented ``0|false|no|off`` set would get a
    different result than ``ENSEMBLE_EMPTY_RESPONSE_GUARD`` does on the
    same switch. We chose the test-pinned approach over an import because
    ``daemon.config`` has heavy module-load cost and is not on the
    critical path of the tool layer; the test imports it just-in-time
    and asserts set equality.

    If the canonical ``_PROACTIVE_FALSE_BOOLS`` ever changes, this test
    fires — update ``_OPT_OUT_FALSES`` to match (the commit message
    should call out the vocabulary change so operators know).
    """
    from daemon.config import _PROACTIVE_FALSE_BOOLS

    assert set(ut._OPT_OUT_FALSES) == set(_PROACTIVE_FALSE_BOOLS), (
        f"_OPT_OUT_FALSES drift: upgrade_tools={sorted(ut._OPT_OUT_FALSES)} "
        f"vs daemon.config._PROACTIVE_FALSE_BOOLS={sorted(_PROACTIVE_FALSE_BOOLS)}"
    )


class TestReadEnvValue:
    """Direct coverage of ``_read_env_value`` (S4 completion — reviewer
    APPROVED-WITH-NOTES commissioned follow-up on commit ``beac30b9``).

    The function is the shell-style .env parser used by
    ``_auto_derive_env`` to cross-check POSTGRES_DB in the install-dir
    ``.env`` files. Reviewer case shapes (a)-(f) all map cleanly to
    real production branches in ``daemon/tools/upgrade_tools.py:303-333``
    (none of the suggested cases were imagined — every shape is a
    real code path):

    * (a) ``export POSTGRES_DB=ensemble_prod\\n`` → tests ``export ``
      prefix strip (line 320-321) + value trim (line 327) + return.
    * (b) ``POSTGRES_DB="ensemble_prod"\\n`` (double quotes) → tests
      quote-strip (line 328-329) + return.
    * (c) ``POSTGRES_DB='ensemble_prod'\\n`` (single quotes) → tests
      quote-strip single (line 328-329) + return.
    * (d) ``# comment\\nPOSTGRES_DB=ensemble_prod\\n`` → tests comment
      skip (line 318).
    * (e) ``INVALID_LINE_NO_EQUALS\\nPOSTGRES_DB=ensemble_prod\\n`` →
      tests malformed-line skip (line 322-323).
    * (f) ``POSTGRES_DB= ensemble_prod  \\n`` (unquoted, padded) → tests
      value trim (line 327).

    Plus the error/refusal branches the reviewer's list implicitly
    relies on: missing file, wrong key, OSError, blank-line skip,
    mismatched quotes (NOT stripped — quote-strip is a matched-pair
    check, single-side quotes pass through verbatim), and combined
    shapes (export + quote; export + padded).
    """

    def test_returns_none_for_missing_file(self, tmp_path: Path) -> None:
        """Missing file branch (line 314-315): ``not env_file.is_file()``
        short-circuits to ``None`` — never raises. The resolver relies
        on this for the "no install-dir .env yet" path."""
        missing = tmp_path / "no-such.env"
        assert ut._read_env_value(missing, "POSTGRES_DB") is None

    def test_returns_none_when_key_absent(self, tmp_path: Path) -> None:
        """Wrong-key skip branch (line 325-326): a file with OTHER
        keys but not the queried one returns ``None`` (not the last
        seen value). The resolver relies on this when cross-checking
        POSTGRES_DB."""
        env_file = tmp_path / "install.env"
        env_file.write_text(
            "PATH=/usr/bin\nOTHER_KEY=other_value\n", encoding="utf-8"
        )
        assert ut._read_env_value(env_file, "POSTGRES_DB") is None

    def test_returns_none_when_file_unreadable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """OSError branch (line 331-332): the parser never raises on a
        read error — a corrupt .env must not crash the resolver.
        ``read_text`` raises ``PermissionError`` (a subclass of
        ``OSError``); we patch the file path resolution to force an
        OSError on the read without depending on filesystem
        permissions."""
        env_file = tmp_path / "install.env"
        env_file.write_text("POSTGRES_DB=ensemble_prod\n", encoding="utf-8")

        def _boom_read_text(*_args, **_kwargs):
            raise PermissionError("read denied (test)")

        monkeypatch.setattr(Path, "read_text", _boom_read_text)
        assert ut._read_env_value(env_file, "POSTGRES_DB") is None

    @pytest.mark.parametrize(
        "raw,expected",
        [
            # Reviewer case (a) — 'export ' prefix strip + trim
            ("export POSTGRES_DB=ensemble_prod\n", "ensemble_prod"),
            # Reviewer case (b) — double-quote strip
            ('POSTGRES_DB="ensemble_prod"\n', "ensemble_prod"),
            # Reviewer case (c) — single-quote strip
            ("POSTGRES_DB='ensemble_prod'\n", "ensemble_prod"),
            # Reviewer case (d) — comment skip (leading # line)
            ("# this is a comment\nPOSTGRES_DB=ensemble_prod\n", "ensemble_prod"),
            # Reviewer case (e) — malformed-line skip (no '=')
            (
                "INVALID_LINE_NO_EQUALS\nPOSTGRES_DB=ensemble_prod\n",
                "ensemble_prod",
            ),
            # Reviewer case (f) — value trim (unquoted, padded)
            ("POSTGRES_DB=  ensemble_prod  \n", "ensemble_prod"),
        ],
    )
    def test_reviewer_case_shapes(
        self, raw: str, expected: str, tmp_path: Path
    ) -> None:
        """S4-COMPLETION: pins every reviewer-suggested case shape to
        the real production branch it exercises. Each parametrize case
        is a self-contained .env file; the assertion checks the
        returned value matches the expected (post-parse) result."""
        env_file = tmp_path / "install.env"
        env_file.write_text(raw, encoding="utf-8")
        assert ut._read_env_value(env_file, "POSTGRES_DB") == expected

    def test_blank_lines_skipped(
        self, tmp_path: Path
    ) -> None:
        """Blank-line skip branch (line 318: ``if not line``). The
        parser must skip blank lines between entries — common in
        hand-edited .env files."""
        env_file = tmp_path / "install.env"
        env_file.write_text(
            "\n"
            "\n"
            "POSTGRES_DB=ensemble_prod\n"
            "\n",
            encoding="utf-8",
        )
        assert ut._read_env_value(env_file, "POSTGRES_DB") == "ensemble_prod"

    def test_mismatched_quotes_not_stripped(self, tmp_path: Path) -> None:
        """Quote-strip is a matched-pair check (line 328:
        ``v[0] == v[-1] and v[0] in ("'", '"')``). A single-side quote
        (``ensemble_prod"`` or ``"ensemble_prod``) does NOT match the
        pair-check, so the quote(s) pass through verbatim. This pins
        the parser to NOT over-eagerly strip."""
        env_file = tmp_path / "install.env"
        env_file.write_text(
            'POSTGRES_DB=ensemble_prod"\n', encoding="utf-8"
        )
        # Single trailing double-quote is NOT a matched pair → returned
        # verbatim (with the trailing quote preserved).
        assert ut._read_env_value(env_file, "POSTGRES_DB") == 'ensemble_prod"'

    def test_export_prefix_with_quoted_value(self, tmp_path: Path) -> None:
        """Combined: ``export `` prefix + quoted value. Both
        transforms apply — the prefix is stripped (line 320-321)
        and the surrounding quotes are stripped (line 328-329)."""
        env_file = tmp_path / "install.env"
        env_file.write_text(
            "export POSTGRES_DB=\"ensemble_prod\"\n", encoding="utf-8"
        )
        assert ut._read_env_value(env_file, "POSTGRES_DB") == "ensemble_prod"

    def test_export_prefix_with_leading_whitespace(self, tmp_path: Path) -> None:
        """``export `` prefix with leading whitespace in the line —
        the parser strips the prefix, then ``lstrip()`` removes any
        whitespace between the prefix and the key (line 321).
        """
        env_file = tmp_path / "install.env"
        env_file.write_text(
            "    export   POSTGRES_DB=ensemble_prod\n", encoding="utf-8"
        )
        assert ut._read_env_value(env_file, "POSTGRES_DB") == "ensemble_prod"

    def test_quote_must_be_matching_not_just_single_side(
        self, tmp_path: Path
    ) -> None:
        """Defensive: ``'ensemble_prod"`` (single+double mixed) does
        NOT match the matched-pair check (line 328: ``v[0] == v[-1]``
        — single quote != double quote). The value is returned
        verbatim (NOT stripped)."""
        env_file = tmp_path / "install.env"
        env_file.write_text(
            "POSTGRES_DB='ensemble_prod\"\n", encoding="utf-8"
        )
        # Mixed quotes → no strip.
        assert (
            ut._read_env_value(env_file, "POSTGRES_DB")
            == "'ensemble_prod\""
        )

    def test_inline_whitespace_around_equals_is_tolerated(
        self, tmp_path: Path
    ) -> None:
        """``POSTGRES_DB = ensemble_prod`` (spaces around ``=``) is
        parsed as: ``k = "POSTGRES_DB "``, ``v = " ensemble_prod"``;
        the key-side strip (``k.strip() != key`` on line 325)
        removes the trailing space before the match, and the value-
        side strip (line 327) removes the leading space from the
        value. Result: the value is returned trimmed. This pins the
        parser's actual lenient-on-whitespace behavior so a future
        tightening doesn't surprise callers.
        """
        env_file = tmp_path / "install.env"
        env_file.write_text(
            "POSTGRES_DB = ensemble_prod\n", encoding="utf-8"
        )
        # Tolerates spaces around `=`: value returned trimmed.
        assert ut._read_env_value(env_file, "POSTGRES_DB") == "ensemble_prod"


@pytest.fixture
def parity_port_free() -> None:
    """Pre-flight guard for the parity fixture: status.sh probes
    ``http://localhost:$PORT/livez`` and the parity test asserts the
    "not answering" verdict — if something ALREADY listens on SANDBOX_PORT
    that assertion is unreliable (a foreign listener answering /livez is
    not a parity failure). Skip loudly instead. Fail-loud semantics stay:
    this guard only fires when the port is occupied, which is itself the
    anomaly worth surfacing. Bind-check only — no waits, no connects."""
    import socket

    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind((host, SANDBOX_PORT))
        except OSError:
            pytest.skip(
                f"SANDBOX_PORT {SANDBOX_PORT} already bound on {host} — the "
                "/livez 'not answering' parity assertions would be unreliable"
            )
        except (AttributeError, ValueError):  # pragma: no cover — no IPv6 here
            continue


@pytest.fixture
def harness(install: Path, monkeypatch: pytest.MonkeyPatch, no_spawn: list):
    """A wired tool harness aimed at the /tmp fixture:

    * ENSEMBLE_SELF_ENV=demo (fake staged marker)
    * _resolve_install_dir → the fixture dir (never a real install)
    * a mock manager with: no-op task repo (busy-check=idle), a marker
      recorder for set_pending_system_execution, port 0 (probes degrade
      without network), and NO queue repository by default.
    Returns (tools dict, markers list, install).
    """
    monkeypatch.setenv("ENSEMBLE_SELF_ENV", "demo")
    monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)

    manager = _base_manager()  # no-network port, idle task repo, no queue repo
    markers: list[dict] = []
    manager.set_pending_system_execution = MagicMock(
        side_effect=lambda iid, spec: markers.append(dict(spec))
    )

    tools = _build_tools(manager)
    assert set(tools) >= UPGRADE_TOOL_NAMES
    return tools, markers, install


def _journal_bytes(install: Path) -> bytes:
    return uj.journal_path(install).read_bytes()


def _build_tools(manager) -> dict:
    """create_upgrade_tools → {name: tool} dict (the 4 upgrade tools +
    whatever else the mock manager yields)."""
    return {t.name: t for t in create_upgrade_tools(manager, INSTANCE_ID, agent_id="ari")}


def _base_manager() -> MagicMock:
    """Mock manager: no-network port, idle task repo, no queue repo."""
    manager = MagicMock(name="InstanceManager")
    manager.config.daemon.port = 0  # falsy → _self_port None → no network
    task_repo = MagicMock(name="task_repo")
    task_repo.has_instance_busy = MagicMock(return_value=False)
    manager._task_repo = task_repo
    manager._queue_repository = None
    return manager


def _refusal_reason(result: str) -> str | None:
    m = re.search(r"REFUSED — reason=([a-z0-9-]+)", result)
    return m.group(1) if m else None


# ── promote-db-preflight-validation (T6 #7): the DEFAULT-PASS accommodation ──
#
# The new arm-path check (upgrade_tools Step 0b) is LIVE-only and reads the
# dump-lane registry. Every `live_harness` test arms through `_base_manager()`
# — a MagicMock whose engine yields no registry row — so WITHOUT this
# accommodation each live arm refuses `db-preflight-*` before the nonce burn
# and the pre-existing `UPGRADE ARMED` asserts fail.
#
# The accommodation is a DEFAULT-PASS stub on the module-attribute seam the
# tool resolves at call time (`udp.evaluate_db_preflight`) — the seam exists
# for exactly this purpose (decisions.md §TEST-HARNESS ACCOMMODATION). ONLY
# the verdict is stubbed: the post-verdict writes (`db_preflight_validated`
# row + the D3 record through the REAL `record_db_preflight`) still run
# against the /tmp fixture install, so the arm path is exercised unchanged
# apart from the registry read. No test-awareness branch enters production
# code (decisions.md §REJECTED ALTERNATIVE).
#
# `_REAL_EVALUATE_DB_PREFLIGHT` is captured at IMPORT time: a capture inside a
# test body would capture the STUB and silently no-op.
_REAL_EVALUATE_DB_PREFLIGHT = udp.evaluate_db_preflight


async def _default_pass_verdict(*_args: Any, **_kwargs: Any) -> udp.DbPreflightVerdict:
    """A PASSING ``validated`` verdict built from the module's own result type.

    Fresh ``finished_at`` (now, UTC) so the age is inside every bound; a
    non-empty artifact name and ``bytes > 0``; ``integrity_ok=True``.

    ASYNC on purpose: the arm path ``await``s the seam, so a sync stub would
    raise "object can't be awaited" inside the check (a fail-closed
    ``db-preflight-registry-unavailable`` — never a pass).
    """
    row = udp.ArtifactRow(
        lane=udp.DB_PREFLIGHT_LANE,
        artifact="pg_dumpall-fixture-default-pass.pgdump.zst",
        bytes=1024,
        finished_at=datetime.now(timezone.utc),
        integrity_ok=True,
    )
    return udp.DbPreflightVerdict.validated(row)


def _no_pwd_entry(_uid) -> None:
    """A pwd lookup that finds NO entry — this is what makes
    ``pathlib.Path.expanduser()`` raise RuntimeError (py3.13+: "Could not
    determine home directory"), i.e. the REAL failure mode of an
    unexpandable ``~`` (Tidier #2's resolution-error trigger)."""
    raise KeyError("no such user")


def _raising_resolver(_install_dir):
    """A scripts-dir resolver that fails the way a broken pin does — the
    Tidier #2 seam (a resolution error must become a CLEAN refusal at the
    call site, never the generic tool-handler escape)."""
    raise RuntimeError("Could not determine home directory.")


async def _arm_restart(harness) -> str:
    """Armed demo restart; returns the run_id (fails loudly if refused)."""
    tools, markers, install = harness
    result = await tools["system_restart"].ainvoke(
        {"target_env": "demo", "reason": "test arm", "dry_run": False}
    )
    assert "RESTART SCHEDULED" in result, result
    return markers[-1]["run_id"]


# ── Read-pair parity vs status.sh (T6) ───────────────────────────────────────


class TestReadPairParity:
    """``release_info`` field set vs ``scripts/upgrade/status.sh`` on the SAME
    /tmp fixture install tree — the journal, releases, symlink, lock, and
    launcher state are written by the REAL P2.1 tooling (lib.sh), so the
    parity is against ground truth, not a mirrored fixture."""

    @pytest.fixture
    def parity_fixture(self, tmp_path: Path) -> Path:
        """A rich fixture written ENTIRELY by lib.sh: journal with
        current/previous, an open promote txn, a quarantined release,
        four release dirs, a held lock, and a .launcher-state."""
        inst = tmp_path / "parity-install"
        (inst / "releases").mkdir(parents=True)
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": _isolated_home(tmp_path),  # M3: never the real home
            "GOMODCACHE": "/home/nea/go/pkg/mod",
            "GOCACHE": "/home/nea/.cache/go-build",
            "INSTALL_DIR": str(inst),
            "POSTGRES_DB": "ensemble_sandbox",
        }
        script = (
            ". lib.sh\n"
            "journal_init\n"
            'journal_set_current "1.2.2"\n'
            'journal_set_previous "1.2.1"\n'
            'journal_open_txn promote "1.2.3"\n'
            'journal_quarantine "1.2.0"\n'
            "journal_history_append commit 'prior run committed'\n"
            'mkdir -p "$INSTALL_DIR/releases/1.2.0" "$INSTALL_DIR/releases/1.2.1"\n'
            'ln -sfn releases/1.2.2 "$INSTALL_DIR/current"\n'
            'mkdir -p "$INSTALL_DIR/releases/rollback.lock.d"\n'
            'printf \'4242\\n\' > "$INSTALL_DIR/releases/rollback.lock.d/owner"\n'
            'printf \'r-parity-lock\\n\' > "$INSTALL_DIR/releases/rollback.lock.d/run_id"\n'
            'printf \'%s\\n\' "$(date +%s)" > "$INSTALL_DIR/releases/rollback.lock.d/heartbeat"\n'
            "cat > \"$INSTALL_DIR/.launcher-state\" <<'LAUNCHER_STATE'\n"
            "last_exit=0\n"
            "crash_count=0\n"
            "window_start=1\n"
            "last_backoff=0\n"
            "notified_75=0\n"
            "last_uptime=600\n"
            "LAUNCHER_STATE\n"
        )
        rc = subprocess.run(
            ["bash", "-c", script],
            env=env,
            cwd=str(REPO_ROOT / "scripts" / "upgrade"),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert rc.returncode == 0, rc.stderr
        # Guard: the fixture must live ONLY under tmp_path (relative-path
        # pollution of the repo tree is a hard failure).
        assert (inst / "current").is_symlink()
        assert not (REPO_ROOT / "scripts" / "upgrade" / "current").exists()
        assert not (REPO_ROOT / "scripts" / "upgrade" / "releases").exists()
        for ver, safe in (("1.2.2", True), ("1.2.3", True), ("1.2.0", False)):
            _write_manifest(inst, ver, rollback_safe=safe)
        return inst

    def _run_status_sh(self, inst: Path) -> str:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": _isolated_home(inst.parent),  # M3: never the real home
            "GOMODCACHE": "/home/nea/go/pkg/mod",
            "GOCACHE": "/home/nea/.cache/go-build",
            "TARGET": "sandbox",
            "INSTALL_DIR": str(inst),
            "PORT": str(SANDBOX_PORT),
            "POSTGRES_DB": "ensemble_sandbox",
        }
        rc = subprocess.run(
            ["bash", str(REPO_ROOT / "scripts" / "upgrade" / "status.sh"), "sandbox"],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert rc.returncode == 0, rc.stderr
        return rc.stdout

    async def _run_release_info(self, inst: Path, monkeypatch) -> str:
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "sandbox")
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: inst)
        manager = MagicMock()
        manager.config.daemon.port = SANDBOX_PORT
        manager._task_repo = None
        tools = _build_tools(manager)
        return await tools["release_info"].ainvoke({})

    @staticmethod
    def _parse_status_sh(out: str) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        for raw in out.splitlines():
            line = raw.split("]: ", 1)[-1]  # strip the upgrade-status[sbx]: tag
            if m := re.match(
                r"^resolved env: target=(\S+) dir=(\S+) port=(\S+) db=(\S+)$", line
            ):
                fields["env_triple"] = m.groups()
            elif m := re.match(r"^current -> (\S+)$", line):
                fields["current"] = m.group(1)
            elif line.startswith("pipeline lock:"):
                fields["lock"] = (
                    "free"
                    if line.endswith("free")
                    else re.search(r"owner=(\S+) run_id=(\S+) heartbeat=(\d+)", line).groups()
                )
            elif m := re.match(r"^daemon :(\S+) /livez: (.+)$", line):
                fields["livez"] = (m.group(1), m.group(2))
            elif m := re.match(r"^\s{4}(\S+)\s+(.*)$", line):
                name, rest = m.groups()
                if "rollback_safe=" in rest or "protocol artifact" in rest:
                    rb_m = re.search(r"rollback_safe=(\S+)", rest)
                    fields.setdefault("releases", {})[name] = {
                        "rollback_safe": rb_m.group(1) if rb_m else "?",
                        "quarantined": "QUARANTINED" in rest,
                        "artifact": "protocol artifact" in rest,
                    }
            elif line.startswith('{"current"'):
                fields["journal_raw"] = json.loads(line)
        return fields

    @staticmethod
    def _parse_release_info(out: str) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        in_releases_block = False
        for line in out.splitlines():
            if line == "releases:":
                in_releases_block = True
                continue
            if line.startswith("changelog:") or not line.startswith(" "):
                in_releases_block = False
            if m := re.match(
                r"^resolved env: target=(\S+) dir=(\S+) port=(\S+) db=(\S+)$", line
            ):
                fields["env_triple"] = m.groups()
            elif m := re.match(r"^current=(\S+) \(via install-root current → (.+)\)$", line):
                fields["current"] = m.group(2)
            elif m := re.match(
                r"^alias releases/current: target=(\S+) state=(\S+) journal-match=(\S+)$",
                line,
            ):
                fields["alias"] = {
                    "target": m.group(1),
                    "state": m.group(2),
                    "journal_match": m.group(3),
                }
            elif line.startswith("alias: WARNING — "):
                fields.setdefault("alias_warnings", []).append(line)
            elif line.startswith("pipeline lock:"):
                if line.endswith("free"):
                    fields["lock"] = "free"
                else:
                    m = re.search(r"owner=(\S+) run_id=(\S+) heartbeat=(\d+)", line)
                    fields["lock"] = m.groups()
            elif m := re.match(r"^daemon :(\S+) /livez: (.+)$", line):
                fields["livez"] = (m.group(1), m.group(2))
            elif line.startswith("journal: current="):
                m = re.match(
                    r"^journal: current=(\S+) previous=(\S+) in-flight=(.+?) "
                    r"rollbacks_24h=(\d+)/(\d+) cooldown=(\S+) quarantine=(\[.*\])$",
                    line,
                )
                if m:
                    cur, prev, inflight, rb, cap, cooldown, quar = m.groups()
                    fields["journal_summary"] = {
                        "current": None if cur == "None" else cur,
                        "previous": None if prev == "None" else prev,
                        "in_flight": inflight,
                        "rollback_24h": int(rb),
                        "rollback_cap": int(cap),
                        "quarantine": json.loads(quar.replace("'", '"')),
                    }
            elif in_releases_block and (m := re.match(r"^\s{2}(\S+)\s+(.*)$", line)):
                name, rest = m.groups()
                if "rollback_safe=" in rest or "protocol artifact" in rest:
                    rb_m = re.search(r"rollback_safe=(\S+)", rest)
                    fields.setdefault("releases", {})[name] = {
                        "rollback_safe": rb_m.group(1) if rb_m else "?",
                        "quarantined": "QUARANTINED" in rest,
                        "artifact": "protocol artifact" in rest,
                    }
        return fields

    async def test_release_info_field_set_matches_status_sh(
        self, parity_port_free: None, parity_fixture: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        status_out = self._run_status_sh(parity_fixture)
        info_out = await self._run_release_info(parity_fixture, monkeypatch)
        s = self._parse_status_sh(status_out)
        i = self._parse_release_info(info_out)

        # 1. Resolved env triple — exact (target/dir/port/db).
        assert i["env_triple"] == s["env_triple"], (
            f"env triple diverged:\n status.sh={s['env_triple']}\n "
            f"release_info={i['env_triple']}"
        )

        # 2. current symlink target.
        assert i["current"] == s["current"]

        # 3. Journal identity: current/previous/in-flight/quarantine.
        assert i["journal_summary"]["current"] == s["journal_raw"]["current"]
        assert i["journal_summary"]["previous"] == s["journal_raw"]["previous"]
        assert i["journal_summary"]["quarantine"] == s["journal_raw"]["quarantined"]
        inf = s["journal_raw"]["in_flight"]
        # The in-flight fragment renders '<kind> target=<t> started_at=…'.
        assert i["journal_summary"]["in_flight"].startswith(f"{inf['kind']} ")
        assert f"target={inf['target']}" in i["journal_summary"]["in_flight"]
        # Rollback counters with the cap denominator.
        assert (
            i["journal_summary"]["rollback_24h"]
            == s["journal_raw"]["rollback_window_count"]["24h"]
        )
        assert i["journal_summary"]["rollback_cap"] == 12

        # 4. Releases inventory: same names, same rollback_safe value, same
        #    quarantine tag, same protocol-artifact labelling.
        assert set(i["releases"]) == set(s["releases"]), (
            f"release names diverged: {set(i['releases']) ^ set(s['releases'])}"
        )
        for name in s["releases"]:
            assert i["releases"][name] == s["releases"][name], (
                f"release {name} diverged: status.sh={s['releases'][name]} "
                f"release_info={i['releases'][name]}"
            )

        # 5. Pipeline lock: same state, same owner/run_id (heartbeat value
        #    compared positionally; release_info appends an age note).
        assert i["lock"][0] == s["lock"][0]  # owner
        assert i["lock"][1] == s["lock"][1]  # run_id
        assert i["lock"][2] == s["lock"][2]  # heartbeat epoch

        # 6. /livez probe line: same port, same STRUCTURED probe-outcome
        #    class (v0.33.9 truthfulness-trio item 3). The sandbox port has
        #    NO listener, so BOTH surfaces must classify "refused" — and the
        #    old flat "not answering" verdict is banned on both. (Re-pointed
        #    pin: the guard's MEANING is unchanged — the two surfaces AGREE.)
        assert i["livez"][0] == s["livez"][0]
        i_class = probe_outcome_class(i["livez"][1])
        s_class = probe_outcome_class(s["livez"][1])
        assert i_class == s_class, (
            f"probe-outcome class diverged: release_info={i_class!r} "
            f"({i['livez'][1]!r}) vs status.sh={s_class!r} ({s['livez'][1]!r})"
        )
        assert i_class == CLASS_REFUSED, (
            f"sandbox fixture port {i['livez'][0]} has NO listener — both "
            f"surfaces must classify 'refused'; got release_info={i_class!r}, "
            f"status.sh={s_class!r}"
        )
        assert "not answering" not in i["livez"][1]
        assert "not answering" not in s["livez"][1]

        # 7. release_info carries the additional §7 observability surface
        #    (launcher state, upgrade.log tail) — additive, never missing.
        assert "launcher" in info_out
        assert "upgrade.log" in info_out


class TestCurrentPointerDisplay:
    """relcur-pointer M3 — the pointer display must name the REAL source.

    A staged install has TWO ``current`` pointers:

    * ``<install>/current`` — the INSTALL-ROOT pointer the launcher
      resolves and ``_current_symlink()`` READS;
    * ``<install>/releases/current`` — the convenience/fence ALIAS owned by
      the ceremony.

    The display used to label the install-root read as ``(via releases/
    current → …)`` — the label LIED about the source and made an operator
    believe ``release_info`` read the alias (it never did). The label now
    names the real source, and the alias gets its OWN status line
    (target / resolves-or-DANGLING / matches-journal) plus a WARNING-tone
    note on dangling/mismatch.
    """

    @staticmethod
    async def _current_section(tools) -> str:
        return await tools["release_info"].ainvoke({"section": "current"})

    @staticmethod
    def _set_journal_current(install: Path, version: str | None) -> None:
        data = uj.journal_read(install)
        data["current"] = version
        uj.journal_write(install, data)

    async def test_current_line_names_the_install_root_source(self, harness) -> None:
        """The value comes from the install-root symlink — say so."""
        tools, _, install = harness
        out = await self._current_section(tools)
        assert (
            "current=1.2.2 (via install-root current → releases/1.2.2)" in out
        ), out
        # The old, lying label must be gone from the whole surface.
        assert "via releases/current" not in out, out

    async def test_alias_absent_prints_no_alias_line(self, harness) -> None:
        """No ``releases/current`` on the fixture → NO alias line at all
        (an absent alias is not drift — the M2 boot check reports that
        shape separately)."""
        tools, _, install = harness
        assert not (install / "releases" / "current").is_symlink()
        out = await self._current_section(tools)
        assert "alias releases/current:" not in out, out
        assert "alias: WARNING" not in out, out

    async def test_alias_present_clean(self, harness) -> None:
        """Alias present, resolves, matches the journal current → status
        line, NO warning."""
        tools, _, install = harness
        self._set_journal_current(install, "1.2.2")
        (install / "releases" / "current").symlink_to("1.2.2")
        out = await self._current_section(tools)
        assert (
            "alias releases/current: target=1.2.2 state=resolves journal-match=yes"
            in out
        ), out
        assert "alias: WARNING" not in out, out

    async def test_alias_dangling_is_flagged(self, harness) -> None:
        """Alias points at a MISSING release dir → DANGLING + a WARNING
        note in the D-FA5.3 dangling-note family."""
        tools, _, install = harness
        self._set_journal_current(install, "1.2.2")
        (install / "releases" / "current").symlink_to("9.9.9")
        out = await self._current_section(tools)
        assert (
            "alias releases/current: target=9.9.9 state=DANGLING journal-match=no"
            in out
        ), out
        assert "alias: WARNING — alias-dangling:" in out, out
        assert "D-FA5.3" in out, out
        # Dangling AND different from the journal current → both tokens.
        assert "alias-mismatch" in out, out

    async def test_alias_mismatch_is_flagged(self, harness) -> None:
        """Alias resolves but names a different release than the journal
        current → journal-match=no + a mismatch WARNING."""
        tools, _, install = harness
        self._set_journal_current(install, "1.2.2")
        (install / "releases" / "current").symlink_to("1.2.3")
        out = await self._current_section(tools)
        assert (
            "alias releases/current: target=1.2.3 state=resolves journal-match=no"
            in out
        ), out
        assert "alias: WARNING — alias-mismatch:" in out, out
        # Resolves → NOT dangling: the dangling token must not fire.
        assert "alias-dangling" not in out, out

    async def test_alias_without_journal_current_reports_unknown(self, harness) -> None:
        """No journal current to compare against → journal-match=unknown
        (never a silent 'yes')."""
        tools, _, install = harness
        self._set_journal_current(install, None)
        (install / "releases" / "current").symlink_to("1.2.2")
        out = await self._current_section(tools)
        assert (
            "alias releases/current: target=1.2.2 state=resolves journal-match=unknown"
            in out
        ), out
        assert "alias: WARNING" not in out, out

    async def test_dry_run_preflight_names_the_install_root_source(
        self, harness
    ) -> None:
        """The upgrade PREFLIGHT carried the same lying label — it now
        names the real source too."""
        tools, _, install = harness
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "dry_run": True}
        )
        assert "UPGRADE PREFLIGHT (dry-run)" in out, out
        assert "current=1.2.2 (via install-root current)" in out, out
        assert "via releases/current" not in out, out


class TestUpgradeStatusRoundTrip:
    """run_id from an armed pending_op → in-flight read → terminal read keyed
    by the SAME run_id — the cross-death join (§2.4 / D-FA1.1)."""

    async def test_round_trip_same_run_id(self, harness) -> None:
        tools, markers, install = harness
        run_id = await _arm_restart(harness)

        # In-flight read, keyed by the armed run_id.
        in_flight = await tools["upgrade_status"].ainvoke({"run_id": run_id})
        assert "txn=IN-FLIGHT kind=restart" in in_flight
        assert f"run: {run_id}" in in_flight
        assert f"run_id={run_id} matches the active pipeline run" in in_flight
        assert f"pending-op: run_id={run_id} kind=restart" in in_flight

        # Simulate the executor completing (restart.sh's journal semantics).
        uj.journal_history_append(
            install, "restart", f"intentional restart run_id={run_id} completed"
        )
        uj.journal_update_field(install, "in_flight", None)
        uj.clear_pending_op(install)
        uj.lock_release(install)

        # Terminal read, SAME run_id (the post-restart poll).
        terminal = await tools["upgrade_status"].ainvoke({"run_id": run_id})
        assert "TERMINAL" in terminal
        assert "outcome=restarted (intentional)" in terminal
        assert run_id in terminal  # the run's history detail names the join key
        assert "not active — terminal events in tail below" in terminal

    async def test_unknown_run_id_error_with_fallback(self, harness) -> None:
        tools, _, _ = harness
        result = await tools["upgrade_status"].ainvoke({"run_id": "r-bogus-9999"})
        assert "Error: upgrade_status — unknown run_id=r-bogus-9999" in result
        assert "UPGRADE STATUS" in result  # latest self-env state follows

    async def test_terminal_upgrade_outcome_labels(self, harness) -> None:
        tools, _, install = harness
        uj.journal_history_append(install, "commit", "promote committed")
        result = await tools["upgrade_status"].ainvoke({})
        assert "TERMINAL" in result
        assert "outcome=committed" in result

    async def test_tail_clamped(self, harness) -> None:
        tools, _, install = harness
        uj.journal_update_field(
            install,
            "in_flight",
            {"kind": "promote", "target": "1.2.3", "started_at": uj.now_iso(),
             "flipped": False, "owner_pid": 999},
        )
        for n in range(150):
            uj.journal_history_append(install, "sweep", f"event {n}")
        result = await tools["upgrade_status"].ainvoke({"tail": 500})
        # tail clamps to 100
        assert "journal tail (last 100)" in result


# ── v0.15.3 P1 Item 5 — _terminal_outcome terminal-class filter ──────────────


class TestTerminalOutcomeFilter:
    """``nonce_consumed`` (and every other transition event) no longer
    masquerades as TERMINAL: ``_terminal_outcome`` walks reversed history and
    returns the FIRST entry whose event is in ``uj._TERMINAL_EVENTS``; no
    terminal match → ``(None, None)``. Sibling tests — the existing
    terminal-label tests above are untouched."""

    def test_terminal_outcome_returns_latest_terminal(self, install: Path) -> None:
        """Latest terminal wins — transition events after it are skipped."""
        uj.journal_history_append(install, "commit", "older run committed")
        uj.journal_history_append(install, "rollback", "a rollback happened")
        uj.journal_history_append(install, "nonce_consumed", "a fresh arm burned its nonce")
        journal = uj.journal_read(install)
        event, entry = ut._terminal_outcome(journal)
        assert event == "rollback"
        assert entry is not None and entry["event"] == "rollback"

    def test_terminal_outcome_filters_nonce_consumed(self, install: Path) -> None:
        uj.journal_history_append(install, "commit", "promote committed")
        uj.journal_history_append(
            install, "nonce_consumed", "arm burned its nonce"
        )
        journal = uj.journal_read(install)
        event, _entry = ut._terminal_outcome(journal)
        assert event == "commit"  # latest TERMINAL — not nonce_consumed

    def test_terminal_outcome_returns_none_when_armed(self, install: Path) -> None:
        """Armed-not-finished: history carries ONLY nonce_consumed → the
        outcome is (None, None), NOT a terminal event."""
        uj.journal_history_append(
            install, "nonce_consumed", "arm burned its nonce"
        )
        journal = uj.journal_read(install)
        assert ut._terminal_outcome(journal) == (None, None)

    def test_terminal_outcome_restart_event_still_terminal(self, install: Path) -> None:
        """The restart lane's successful-completion event (restart.sh:240)
        stays terminal for STATUS display — derived via
        ``_TERMINAL_OUTCOME_EVENTS = uj._TERMINAL_EVENTS + ("restart",)``.
        (It is deliberately NOT in the reconcile tuple — a restart event
        must never close a promote pending_op.)"""
        uj.journal_history_append(
            install, "restart", "intentional restart complete"
        )
        event, _entry = ut._terminal_outcome(uj.journal_read(install))
        assert event == "restart"

    def test_terminal_outcome_preserves_early_returns(self, install: Path) -> None:
        assert ut._terminal_outcome(None) == ("unknown", None)
        assert ut._terminal_outcome({"history": "not-a-list"}) == ("idle", None)
        assert ut._terminal_outcome({"history": []}) == ("idle", None)
        uj.journal_init(install)  # empty journal → idle
        assert ut._terminal_outcome(uj.journal_read(install)) == ("idle", None)

    def test_outcome_label_nonce_consumed_awaiting(self) -> None:
        """Label demoted (v0.15.3 P1 Item 5): 'awaiting executor (pending)'
        replaces 'live-confirmation nonce consumed' (the old string exists
        nowhere else — grep-verified)."""
        assert ut._OUTCOME_LABELS["nonce_consumed"] == "awaiting executor (pending)"
        assert "live-confirmation nonce consumed" not in ut._OUTCOME_LABELS.values()

    async def test_status_pending_not_terminal_for_armed_journal(
        self, harness
    ) -> None:
        """Consumer-level pin: an armed journal (nonce_consumed, no
        pending_op, no in_flight) reports PENDING — never TERMINAL."""
        tools, _, install = harness
        uj.journal_history_append(
            install, "nonce_consumed", "arm burned its nonce"
        )
        result = await tools["upgrade_status"].ainvoke({})
        assert "PENDING" in result
        assert "TERMINAL" not in result

    def test_outcome_labels_cover_all_terminal_outcome_events(self) -> None:
        """Label-coverage guard (reviewer finding #1 acceptance test):
        every key in ``_TERMINAL_OUTCOME_EVENTS`` MUST have a
        ``_OUTCOME_LABELS`` entry. The next vocabulary growth fails loudly
        here instead of silently leaking raw keys via
        ``_OUTCOME_LABELS.get(event_key, event_key)`` at the consumer."""
        missing = sorted(
            k for k in ut._TERMINAL_OUTCOME_EVENTS
            if k not in ut._OUTCOME_LABELS
        )
        assert missing == [], (
            f"_OUTCOME_LABELS missing entries for terminal events: {missing!r}. "
            "Every key in _TERMINAL_OUTCOME_EVENTS must have a label."
        )

    def test_terminal_outcome_refusal_event_labeled(self, install: Path) -> None:
        """Cause ① added ``refusal`` to ``uj._TERMINAL_EVENTS``; the
        derived ``_TERMINAL_OUTCOME_EVENTS`` grew silently. Pin: a
        journal whose latest terminal event is ``refusal`` resolves via
        ``_terminal_outcome`` AND the label maps to the human string
        (not the raw key). The label-coverage guard above is the
        cross-cut pin; this is the per-event behavioral pin for the
        canonical pre-mutation case."""
        uj.journal_history_append(
            install, "refusal", "pre-mutation refusal (cause ①)"
        )
        event, _entry = ut._terminal_outcome(uj.journal_read(install))
        assert event == "refusal"
        assert ut._OUTCOME_LABELS[event] == "refused (pre-mutation)"


# ── Read-pair refusals + fail-open ───────────────────────────────────────────


class TestReadPairRefusals:
    async def test_env_self_match_read_both_directions(self, harness) -> None:
        tools, _, _ = harness  # self-env=demo
        out = await tools["release_info"].ainvoke({"target_env": "live"})
        assert _refusal_reason(out) == "env-self-match"
        out2 = await tools["upgrade_status"].ainvoke({"target_env": "live"})
        assert _refusal_reason(out2) == "env-self-match"

    async def test_env_self_match_read_live_self_refuses_demo(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A (fake) live-resident daemon cannot address demo either — the
        self-match rule is symmetric (§3.2)."""
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")  # FAKE live marker
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)
        manager = MagicMock()
        manager.config.daemon.port = 0
        manager._task_repo = None
        tools = _build_tools(manager)
        out = await tools["release_info"].ainvoke({"target_env": "demo"})
        assert _refusal_reason(out) == "env-self-match"

    async def test_invalid_target_env_read_schema_fail_closed(self, harness) -> None:
        """Read tools carry Literal-typed target_env — an invalid enum value
        is rejected at the SCHEMA layer (pydantic ValidationError), which is
        the fail-closed analogue of the actor tools' invalid-target-env
        refusal string (str-typed params, refusal in the body)."""
        from pydantic import ValidationError

        tools, _, _ = harness
        with pytest.raises(ValidationError):
            await tools["release_info"].ainvoke({"target_env": "prod"})
        with pytest.raises(ValidationError):
            await tools["upgrade_status"].ainvoke({"target_env": "prod"})

    async def test_marker_absent_reads_fail_open(
        self, unresolved_env: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Marker absent + no auto-derive signal: reads STILL answer (S-31
        fail-open) — omitted target and target=dev are both self-consistent
        for the unresolved (dev-context) representation.

        New contract (D-FA2.3 supersession 2026-09-22): the
        ``unresolved_env`` fixture forces the resolver to return None by
        silencing every signal the auto-derivation path reads. Without
        that silencing, an ambient ``POSTGRES_DB=ensemble_prod`` (or a
        canonical install-dir .env under ``$HOME``) would auto-derive
        ``live``/``demo``/``dev`` instead.
        """
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: None)
        manager = MagicMock()
        manager.config.daemon.port = 0
        manager._task_repo = None
        tools = _build_tools(manager)
        out = await tools["release_info"].ainvoke({})
        assert "RELEASE INFO" in out and "auto-derivation found no signal" in out
        assert "REFUSED" not in out
        out_dev = await tools["release_info"].ainvoke({"target_env": "dev"})
        assert "REFUSED" not in out_dev
        # …but a cross-env read is still refused while unresolved.
        out_live = await tools["release_info"].ainvoke({"target_env": "live"})
        assert _refusal_reason(out_live) == "env-self-match"

    async def test_no_install_dir_reads_render_honestly(
        self, harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Cycle-3 MAJOR-1 regression: ``install_dir=None`` (dev repo
        checkout / unresolved env) must render the honest "no staged
        install dir" lines — the read pair RENDERS, never TypeErrors into
        an ``Error:`` prefix. The b9bee5cd twin-helper reroute deleted the
        local ``_lock_run_id``'s ``Path | None`` guard; journal
        ``lock_run_id`` is None-hardened (Option A) to restore parity."""
        tools, _, _ = harness  # self-env=demo, resolver overridden below
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: None)

        status = await tools["upgrade_status"].ainvoke({})
        assert (
            "journal: none (no staged install dir — dev repo checkout or "
            "unresolved env; no pipeline runs to poll)" in status
        )
        assert "pipeline lock: unknown (no install dir)" in status
        assert "Error:" not in status  # TypeError path renders as Error:, never here

        info = await tools["release_info"].ainvoke({})
        assert (
            "releases: none (no staged install dir — dev repo checkout or "
            "unresolved env)" in info
        )
        assert (
            "journal: none (no staged install dir — dev repo checkout or "
            "unresolved env)" in info
        )
        assert "Error:" not in info

    async def test_release_info_sections_and_errors(self, harness) -> None:
        from pydantic import ValidationError

        tools, _, install = harness
        all_out = await tools["release_info"].ainvoke({})
        assert "RELEASE INFO" in all_out
        releases_out = await tools["release_info"].ainvoke({"section": "releases"})
        assert "releases:" in releases_out
        journal_out = await tools["release_info"].ainvoke({"section": "journal"})
        assert "journal (raw" in journal_out
        # section is Literal-typed: an unknown section is rejected at the
        # schema layer (fail-closed before the body's defensive branch).
        with pytest.raises(ValidationError):
            await tools["release_info"].ainvoke({"section": "bogus"})
        # version is free-form str: unknown version reaches the body's
        # structured error.
        unknown_ver = await tools["release_info"].ainvoke({"version": "9.9.9"})
        assert "unknown version '9.9.9'" in unknown_ver
        known_ver = await tools["release_info"].ainvoke(
            {"section": "changelog", "version": "1.2.3"}
        )
        assert "1.2.3" in known_ver and "binary_version=v1.2.3" in known_ver

    async def test_reads_never_mutate(self, harness) -> None:
        tools, _, install = harness
        before = _journal_bytes(install)
        await tools["release_info"].ainvoke({})
        await tools["upgrade_status"].ainvoke({})
        await tools["release_info"].ainvoke({"section": "journal"})
        assert _journal_bytes(install) == before
        assert not (install / "releases" / "rollback.lock.d").exists()


# ── Actor env gates (both tools) ─────────────────────────────────────────────


class TestActorEnvGates:
    async def test_invalid_target_env_actor(self, harness) -> None:
        tools, _, _ = harness
        for name, extra in (
            ("system_restart", {"reason": "fix pool size"}),
            ("system_upgrade", {}),
        ):
            out = await tools[name].ainvoke(dict(extra, target_env="production"))
            assert _refusal_reason(out) == "invalid-target-env", (name, out)
        # Omitted target_env is schema-required for ACTOR tools — the
        # fail-closed analogue at the validation layer.
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            await tools["system_restart"].ainvoke({"reason": "fix pool size"})

    async def test_env_marker_absent_actor_fail_closed(
        self, unresolved_env: Path, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """New contract: actor tools refuse env-marker-absent only when
        ``_self_env_marker()`` returns None — i.e. when no explicit
        marker AND no auto-derive signal resolves. The
        ``unresolved_env`` fixture silences every signal the resolver
        reads so the contract is exercised cleanly (without the fixture
        the test host's ambient ``POSTGRES_DB`` / install-dir topology
        would auto-derive the env and the actor tool would not refuse).

        The D-FA2.3 supersession keeps the SAME refusal token
        (``env-marker-absent``) and the SAME fail-closed posture —
        today's contract is preserved verbatim when the operator sets
        ``ENSEMBLE_SELF_ENV=false`` (or has no launch evidence).
        """
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)
        manager = MagicMock()
        manager.config.daemon.port = 0
        manager._task_repo = None
        tools = _build_tools(manager)
        for name, kwargs in (
            ("system_restart", {"reason": "fix pool size"}),
            ("system_upgrade", {}),
        ):
            out = await tools[name].ainvoke(dict(kwargs, target_env="demo"))
            assert _refusal_reason(out) == "env-marker-absent", (name, out)

    async def test_env_self_match_actor_both_directions(self, harness) -> None:
        tools, _, _ = harness  # self=demo
        out = await tools["system_restart"].ainvoke(
            {"target_env": "live", "reason": "fix pool size"}
        )
        assert _refusal_reason(out) == "env-self-match"
        out2 = await tools["system_upgrade"].ainvoke({"target_env": "sandbox"})
        assert _refusal_reason(out2) == "env-self-match"

    @pytest.mark.parametrize(
        "spoof",
        ["Live", "LIVE", "LIVE ", "livé", "production", "demo;live", "l i v e"],
    )
    async def test_spoofed_env_marker_unresolved(
        self,
        unresolved_env: Path,
        install: Path,
        monkeypatch: pytest.MonkeyPatch,
        spoof: str,
    ) -> None:
        """Case/unicode/punct-spoofed markers resolve to UNRESOLVED (the
        marker is a non-normalizing exact enum match) → actor tools refuse
        env-marker-absent, never treating the spoof as live.

        New contract (D-FA2.3 supersession 2026-09-22): the spoofed value
        is NOT in ``VALID_ENVS`` so ``_explicit_marker()`` returns None;
        the resolver then falls through to auto-derive. The
        ``unresolved_env`` fixture silences every signal the auto-derive
        path reads so the spoof → unresolved → fail-closed contract is
        exercised cleanly. Without the silencing, a host whose ambient
        ``POSTGRES_DB=ensemble_prod`` would resolve live through the
        auto-derive path — that is INTENTIONAL behavior (the env is
        independently live-shaped) and is covered by the new auto-
        derive tests.
        """
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", spoof)
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)
        manager = MagicMock()
        manager.config.daemon.port = 0
        manager._task_repo = None
        tools = _build_tools(manager)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "live", "reason": "fix pool size"}
        )
        assert _refusal_reason(out) == "env-marker-absent", (spoof, out)
        out2 = await tools["system_upgrade"].ainvoke({"target_env": "live"})
        assert _refusal_reason(out2) == "env-marker-absent", (spoof, out2)


# ── Auto-resolution (D-FA2.3 supersession, 2026-09-22 user directive) ────────


class TestAutoResolution:
    """The ENSEMBLE_SELF_ENV marker is OPTIONAL with explicit opt-out. The
    resolver auto-derives the env from launch evidence when the marker is
    absent and the operator did not opt out via a false-value marker.
    Auto-derived envs apply the same gates as explicit-marker envs
    (env-self-match, live 3-factor, live restart refusal).

    These tests exercise the contract on a clean tmp_path home (no real
    ``~/agents-ensemble*`` paths involved — the only thing being checked is
    the resolver's classification of the configured launch evidence).
    """

    def test_explicit_marker_wins_over_auto_derive(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The highest-priority signal is the explicit marker. Even when
        POSTGRES_DB would auto-derive a different env (here live), an
        explicit ``ENSEMBLE_SELF_ENV=demo`` marker WINS — the operator's
        staging intent overrides the daemon's ambient evidence.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        live_env = fake_home / "agents-ensemble" / ".env"
        live_env.parent.mkdir()
        live_env.write_text("POSTGRES_DB=ensemble_prod\nPORT=9797\n", encoding="utf-8")
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.setenv("POSTGRES_DB", "ensemble_prod")
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        # Sanity: without the marker, auto-derive WOULD resolve live.
        assert ut._auto_derive_env() == "live"
        # With an explicit demo marker, demo wins.
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "demo")
        assert ut._self_env_marker() == "demo"
        assert ut._self_env_source() == "explicit"

    @pytest.mark.parametrize("opt_out", ["0", "false", "no", "off", "FALSE", "  off  "])
    def test_opt_out_falses_preserve_fail_closed(
        self, opt_out: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """``ENSEMBLE_SELF_ENV=0|false|no|off`` (case-insensitive,
        whitespace-trimmed — ``_PROACTIVE_FALSE_BOOLS`` vocabulary)
        preserves today's fail-closed ``unresolved`` behavior verbatim.
        The resolver returns None and ``_self_env_source() == "opted-out"``
        so the marker-line display tells the operator the env was
        deliberately disabled.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        live_env = fake_home / "agents-ensemble" / ".env"
        live_env.parent.mkdir()
        live_env.write_text("POSTGRES_DB=ensemble_prod\n", encoding="utf-8")
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", opt_out)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        # Sanity: without the opt-out, auto-derive WOULD resolve live.
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        assert ut._auto_derive_env() == "live"
        # With the opt-out, fail-closed.
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", opt_out)
        assert ut._self_env_marker() is None
        assert ut._self_env_source() == "opted-out"

    def test_auto_derive_live_via_install_dir_topology(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Auto-derive live when ``~/agents-ensemble/.env`` exists AND
        POSTGRES_DB (either in the .env or in the daemon's env) is
        ``ensemble_prod``. The cross-check is the reason a leftover .env
        from a prior install cannot falsely label a dev checkout as live.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        live_env = fake_home / "agents-ensemble" / ".env"
        live_env.parent.mkdir()
        live_env.write_text(
            "POSTGRES_DB=ensemble_prod\nPORT=9797\n",
            encoding="utf-8",
        )
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        assert ut._self_env_marker() == "live"
        assert ut._self_env_source() == "auto"

    def test_auto_derive_live_via_ambient_postgres_db(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Auto-derive live when the daemon's own ``$POSTGRES_DB`` is
        ``ensemble_prod`` AND ``~/agents-ensemble/.env`` exists with a
        matching POSTGRES_DB. The install-dir topology + DB cross-check
        is what enables the derivation.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        live_env = fake_home / "agents-ensemble" / ".env"
        live_env.parent.mkdir()
        live_env.write_text("POSTGRES_DB=ensemble_prod\n", encoding="utf-8")
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.setenv("POSTGRES_DB", "ensemble_prod")
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        assert ut._self_env_marker() == "live"

    def test_auto_derive_demo_via_install_dir_topology(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Auto-derive demo when ``~/agents-ensemble-demo/.env`` exists
        AND POSTGRES_DB (either source) is ``ensemble_demo``.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        demo_env = fake_home / "agents-ensemble-demo" / ".env"
        demo_env.parent.mkdir()
        demo_env.write_text(
            "POSTGRES_DB=ensemble_demo\nPORT=7979\n",
            encoding="utf-8",
        )
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        assert ut._self_env_marker() == "demo"

    def test_auto_derive_dev_via_postgres_db(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Auto-derive dev when no install-dir topology resolves AND
        ``$POSTGRES_DB=ensemble_dev``. Repo checkouts that point at the
        docker-compose local PG resolve dev this way (matches the v0.13.9
        demo launch flow that staged POSTGRES_DB for the dev checkout).
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.setenv("POSTGRES_DB", "ensemble_dev")
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        assert ut._self_env_marker() == "dev"
        assert ut._self_env_source() == "auto"

    def test_auto_derive_sandbox_via_frozen_binary(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Auto-derive sandbox when running as a frozen PyInstaller
        binary AND ``<install>/releases/`` exists AND the install dir is
        NOT the canonical live/demo home. The frozen-binary + releases/
        pair is the most reliable signal because the staged payload
        carries no ``INSTALL_DIR`` env.

        Stage.sh stages the binary at
        ``<install>/releases/<ver>/ensemble-prod`` (stage.sh:5-17), so
        the test creates exactly that layout: install/releases/v0/ensemble-prod.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        sandbox_root = tmp_path / "sandbox-install"
        sandbox_release = sandbox_root / "releases" / "v0.13.0"
        sandbox_release.mkdir(parents=True)
        binary = sandbox_release / "ensemble-prod"
        binary.touch()
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", True, raising=False)
        monkeypatch.setattr(ut.sys, "executable", str(binary), raising=False)
        assert ut._self_env_marker() == "sandbox"
        # And _resolve_install_dir must also return the install dir.
        assert ut._resolve_install_dir("sandbox") == sandbox_root

    def test_auto_derive_sandbox_falls_back_when_install_matches_live_or_demo(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Frozen binary at ``<live-install>/releases/<ver>/ensemble-prod``
        does NOT auto-derive sandbox — the install-dir match takes
        precedence and the resolver continues the topology chain. The
        frozen-binary sandbox requires the install dir to be UNCANONICAL.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        # Frozen binary at the canonical live install dir.
        live_root = fake_home / "agents-ensemble"
        live_release = live_root / "releases" / "v0.13.0"
        live_release.mkdir(parents=True)
        binary = live_release / "ensemble-prod"
        binary.touch()
        # Canonical live install .env matches.
        live_env = fake_home / "agents-ensemble" / ".env"
        live_env.write_text("POSTGRES_DB=ensemble_prod\n", encoding="utf-8")
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", True, raising=False)
        monkeypatch.setattr(ut.sys, "executable", str(binary), raising=False)
        # Live topology wins (install-dir .env POSTGRES_DB=ensemble_prod).
        assert ut._self_env_marker() == "live"

    def test_auto_derive_unresolved_when_no_signal(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """No signal → ``unresolved`` (today's env-marker-absent contract
        preserved). The marker-line display shows
        ``auto-derivation found no signal`` so the operator can diagnose.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        assert ut._self_env_marker() is None
        assert ut._self_env_source() == "auto-unresolved"

    def test_auto_derive_ignores_unrelated_postgres_db(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """An unrelated ``$POSTGRES_DB`` value (e.g. ``somedb``) does NOT
        resolve any env — only the canonical DB names do. The single-
        signal POSTGRES_DB fallback was rejected by D-FA2.3.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.setenv("POSTGRES_DB", "somedb")
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        assert ut._self_env_marker() is None

    async def test_release_info_shows_auto_resolved_env_no_marker(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """``release_info`` with no marker set but unambiguous
        auto-derive evidence reports the resolved env (the operator can
        see exactly which path produced the resolution). The marker line
        shows ``auto-derived self-env=live`` so a misconfiguration is
        visible immediately — not silently attributed to the staged
        marker.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        live_install = fake_home / "agents-ensemble"
        live_install.mkdir()
        (live_install / "releases").mkdir()
        (live_install / ".env").write_text(
            "POSTGRES_DB=ensemble_prod\nPORT=9797\n", encoding="utf-8"
        )
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: live_install)
        manager = MagicMock()
        manager.config.daemon.port = 9797
        manager._task_repo = None
        tools = _build_tools(manager)
        out = await tools["release_info"].ainvoke({})
        assert "RELEASE INFO" in out
        # The auto-derived env line is the operator-visible signal.
        assert "auto-derived self-env=live" in out
        assert "REFUSED" not in out

    async def test_auto_resolved_live_still_requires_three_factor_gate(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """An auto-resolved live daemon still goes through the 3-factor
        live gate. This is the HARD SAFETY INVARIANT: auto-resolution
        changes identity DETECTION, NEVER the gates. A live-resident
        daemon whose env was auto-derived (no staged marker) still must
        pass ``user_confirmed`` + user-origin window + nonce content
        match BEFORE any live action.

        Two scenarios pinned with concrete tokens (S3 strengthening — the
        old assertion ``"REFUSED" in out or "CONFIRMATION" in out`` was
        too weak; both tokens can fire for the wrong reasons and a
        regression that flips one for the other would not have been
        caught):

        * **dry_run on auto-resolved live**: gate is NOT evaluated
          (dry_run is a preflight that mints the nonce for live) — the
          concrete token is ``CONFIRMATION REQUIRED (live)`` and the
          mint persists exactly one ``pending_actions`` nonce record.
          The env DID resolve as live (NOT as unresolved), so the gate
          path is reachable on the armed follow-up.
        * **armed on auto-resolved live WITHOUT a window**: factor 2
          fails — the concrete token is ``user-confirmation-missing``
          (and the marker-line shows ``auto-derived self-env=live``).
          This is the user-direction invariant: auto-derive changes
          identity DETECTION, NEVER the gate.
        """
        from daemon.tools import upgrade_journal as uj

        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        live_install = fake_home / "agents-ensemble"
        live_install.mkdir()
        (live_install / "releases").mkdir()
        # Real journal so the dry_run nonce mint can persist.
        uj.journal_init(live_install)
        uj.ensure_extensions(live_install)
        (live_install / "releases" / "1.2.3").mkdir(parents=True, exist_ok=True)
        (live_install / "releases" / "1.2.3" / "manifest.json").write_text(
            json.dumps(
                {
                    "version": "1.2.3",
                    "binary_version": "v1.2.3",
                    "staged_at": "2026-08-22T09:00:00Z",
                    "rollback_safe": True,
                    "known_schema_gen": 14,
                }
            ),
            encoding="utf-8",
        )
        (live_install / ".env").write_text(
            "POSTGRES_DB=ensemble_prod\nPORT=9797\n", encoding="utf-8"
        )
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: live_install)
        manager = MagicMock(name="InstanceManager")
        manager.config.daemon.port = 9797
        manager._task_repo = None
        manager._user_origin_windows = {}  # NO window → factor 2 fails on armed
        manager.set_pending_system_execution = MagicMock()
        tools = _build_tools(manager)

        # Scenario A: dry_run on auto-resolved live. Env resolved (NOT
        # unresolved) — concrete token is the live-nonce CONFIRMATION
        # REQUIRED line. (The ``release_info`` marker-line that shows
        # ``auto-derived self-env=live`` is exercised separately by
        # ``test_release_info_shows_auto_resolved_env_no_marker``.)
        out_dry = await tools["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3"}
        )
        assert "CONFIRMATION REQUIRED (live): nonce CONFIRM-" in out_dry, out_dry
        assert "env-marker-absent" not in out_dry
        # The dry_run mint persisted exactly one pending_actions nonce
        # record (the labeled mutation).
        journal = uj.journal_read(live_install)
        assert len(journal.get("pending_actions", {})) == 1

        # Scenario B: armed on auto-resolved live WITHOUT a window.
        # 3-factor gate fires — concrete token is user-confirmation-missing
        # (factor 2 binding). The nonce record from scenario A is
        # irrelevant to the gate (no window stamped on this turn).
        # We fabricate a nonce string to prove the gate cannot be
        # bypassed by supplying ANY nonce.
        out_armed = await tools["system_upgrade"].ainvoke(
            {
                "target_env": "live",
                "version": "1.2.3",
                "dry_run": False,
                "user_confirmed": True,
                "nonce": "CONFIRM-FABRICATED-BYPASS-PROBE",
            }
        )
        assert _refusal_reason(out_armed) == "user-confirmation-missing", out_armed
        assert "user-origin message" in out_armed
        # Nothing armed; no markers; no spawn.
        assert manager.set_pending_system_execution.call_count == 0

    async def test_auto_resolved_live_refuses_restart_outright(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """agent-restart: an auto-resolved live daemon WITHOUT user
        provenance refuses ``system_restart`` with
        ``no-user-provenance`` (the A2 outright refusal is superseded —
        the provenance gate applies identically to auto-derived envs).
        ZERO journal mutation on the refusal."""
        import json as _json
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        live_install = fake_home / "agents-ensemble"
        live_install.mkdir()
        (live_install / "releases").mkdir()
        (live_install / ".env").write_text(
            "POSTGRES_DB=ensemble_prod\nPORT=9797\n", encoding="utf-8"
        )
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: live_install)
        manager = MagicMock()
        manager.config.daemon.port = 9797
        manager._task_repo = None
        # NO user-origin window, NO inherited window (agent-initiated).
        manager._user_origin_windows = {}
        manager._inherited_provenance_windows = {}
        manager._user_origin_last_stamp = {}
        tools = _build_tools(manager)
        uj.journal_init(live_install)
        before = uj.journal_path(live_install).read_bytes()
        # dry_run renders the VERDICT (read-only) and names the failing
        # token; dry_run=false is a REAL refusal with the same token.
        out_dry = await tools["system_restart"].ainvoke(
            {
                "target_env": "live",
                "reason": "apply worker_pool_size 5→7",
                "dry_run": True,
                "user_confirmed": True,
                "nonce": "CONFIRM-ABCDEFGH",
            }
        )
        assert "no-user-provenance" in out_dry, out_dry
        assert not out_dry.startswith("Error: RESTART REFUSED"), out_dry  # verdict formatter, not _refusal
        out = await tools["system_restart"].ainvoke(
            {
                "target_env": "live",
                "reason": "apply worker_pool_size 5→7",
                "dry_run": False,
                "user_confirmed": True,
                "nonce": "CONFIRM-ABCDEFGH",
            }
        )
        assert _refusal_reason(out) == "no-user-provenance", out
        # Zero journal mutation by the refused (and dry) attempts on the
        # PIPELINE fields; the refused-attempt audit row is ADDITIVE
        # (restart_audits outcome=refused — N-5).
        data = uj.journal_read(live_install)
        assert data.get("pending_op") is None
        assert data.get("in_flight") is None
        row = (data.get("restart_audits") or {}).get(
            _json.loads(_json.dumps({})) and "" or ""
        )
        audits = data.get("restart_audits") or {}
        assert any(
            (r or {}).get("outcome") == "refused"
            and (r or {}).get("refusal_token") == "no-user-provenance"
            for r in audits.values()
        ), audits

    async def test_auto_derive_env_self_match_refuses_cross_env(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """An auto-resolved demo daemon refuses a cross-env target
        (live) with ``env-self-match``. Self-match applies to auto-
        derived envs the same way it applies to explicit-marker envs —
        the operator UX is identical from the tool surface's POV.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        demo_install = fake_home / "agents-ensemble-demo"
        demo_install.mkdir()
        (demo_install / "releases").mkdir()
        (demo_install / ".env").write_text(
            "POSTGRES_DB=ensemble_demo\nPORT=7979\n", encoding="utf-8"
        )
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: demo_install)
        manager = MagicMock()
        manager.config.daemon.port = 7979
        manager._task_repo = None
        tools = _build_tools(manager)
        out = await tools["release_info"].ainvoke({"target_env": "live"})
        assert _refusal_reason(out) == "env-self-match", out

    # ── W1: garbage marker handling ──────────────────────────────────────────
    # Garbage markers (typo / wrong case / punct-spoof / unicode look-alike)
    # are silently discarded by the resolver — the operator sees the
    # auto-derive result, but the marker-line and refusal-text surface
    # WHY their marker was not honored (reviewer APPROVED-WITH-NOTES
    # commissioned item W1). Two outcomes are tested: garbage + auto-
    # derive succeeds (self-env resolved, marker-line shows IGNORED);
    # garbage + auto-derive fails (self-env unresolved, marker-line
    # shows IGNORED + auto-derivation found no signal). Each emits a
    # WARNING log.

    def test_garbage_marker_falls_through_to_auto_derive(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """W1: ``ENSEMBLE_SELF_ENV=prod`` (typo / unrecognized value)
        falls through to auto-derive. The resolver does NOT refuse; the
        marker is silently IGNORED — but a WARNING is logged and the
        marker-line surfaces the ignored state so the operator
        understands WHY their marker was not honored.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        live_env = fake_home / "agents-ensemble" / ".env"
        live_env.parent.mkdir()
        live_env.write_text(
            "POSTGRES_DB=ensemble_prod\nPORT=9797\n", encoding="utf-8"
        )
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "prod")  # garbage
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        # Resolver falls through to auto-derive; the IGNORED marker
        # does not prevent resolution.
        assert ut._self_env_marker() == "live"
        assert ut._self_env_source() == "ignored-garbage"

    @pytest.mark.parametrize("garbage", ["prod", "flase", "production", "demo;live"])
    def test_garbage_marker_wrong_case_or_typo(
        self, garbage: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """W1 parametrize: every garbage shape (typo / wrong case /
        punct-spoof) is detected and logged. Explicit enum match is
        case-sensitive (the marker is a non-normalizing exact enum
        match — wrong-case values like 'Live' / 'LIVE' are NOT
        treated as 'live'; they are garbage). Punct-spoofs and typos
        are garbage. The opt-out check is the only case-insensitive
        comparison.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        live_env = fake_home / "agents-ensemble" / ".env"
        live_env.parent.mkdir()
        live_env.write_text(
            "POSTGRES_DB=ensemble_prod\nPORT=9797\n", encoding="utf-8"
        )
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", garbage)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        assert ut._is_garbage_marker() is True
        # Resolver still resolves (auto-derive succeeds): the IGNORED
        # marker does not block resolution.
        assert ut._self_env_marker() == "live"
        assert ut._self_env_source() == "ignored-garbage"

    def test_garbage_marker_with_no_signal_logs_and_unresolved(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog
    ) -> None:
        """W1: garbage marker + no auto-derive signal → unresolved,
        AND a WARNING log captures the ignored raw value so the
        operator can see the typo in the daemon log. This is the
        operator-facing signal that closes the silent fall-through
        hole.
        """
        # Use the unresolved_env silencing pattern inline (the fixture
        # already deletes ENSEMBLE_SELF_ENV; here we set it to
        # garbage AFTER the silencing).
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "flase")  # typo of 'false'
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        # Resolver returns None (auto-derive found no signal), but the
        # source is "ignored-garbage" — NOT "auto-unresolved".
        with caplog.at_level("WARNING", logger="daemon.tools.upgrade_tools"):
            assert ut._self_env_marker() is None
            assert ut._self_env_source() == "ignored-garbage"
        # WARNING was logged with the raw value. The log message uses
        # ``%r`` so the raw value is repr'd (single-quoted) — the
        # assertion checks for the rendered message fragment.
        assert any(
            "ENSEMBLE_SELF_ENV='flase'" in rec.getMessage()
            for rec in caplog.records
        ), [rec.getMessage() for rec in caplog.records]

    def test_garbage_marker_line_reports_ignored_value_when_resolved(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """W1: when the marker is garbage AND auto-derive resolves,
        the marker-line prints the IGNORED raw value AND the
        auto-derived env (so the operator sees both: their typo was
        ignored AND the resolver fell back to multi-signal
        auto-derivation).
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        live_env = fake_home / "agents-ensemble" / ".env"
        live_env.parent.mkdir()
        live_env.write_text(
            "POSTGRES_DB=ensemble_prod\nPORT=9797\n", encoding="utf-8"
        )
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "prod")
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        line = ut._marker_line(ut._self_env_marker())
        # Does NOT claim ABSENT — the marker IS set (just ignored).
        assert "ABSENT" not in line, line
        # Shows the raw value with an IGNORED annotation.
        assert "ENSEMBLE_SELF_ENV=<prod>" in line, line
        assert "IGNORED" in line, line
        # Shows the auto-derived env with the multi-signal rationale.
        assert "auto-derived self-env=live" in line, line

    def test_garbage_marker_line_reports_ignored_when_unresolved(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """W1: when the marker is garbage AND auto-derive finds no
        signal, the marker-line prints the IGNORED raw value AND
        the auto-derivation-failed message — the operator sees the
        typo, not a misleading ABSENT.
        """
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "production")
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        line = ut._marker_line(ut._self_env_marker())
        # Marker IS set, so the line must NOT say ABSENT — it must say
        # IGNORED with the raw value.
        assert "ABSENT" not in line, line
        assert "ENSEMBLE_SELF_ENV=<production>" in line, line
        assert "IGNORED" in line, line
        # And the auto-derivation-failed clause is present so the
        # operator knows the resolver also tried to auto-derive.
        assert "auto-derivation found no signal" in line, line

    # ── S1: refusal-text accuracy per source state ────────────────────────────
    # The ``env-marker-absent`` refusal token is the SAME in every case
    # (the fail-closed contract is preserved verbatim — the tool cannot
    # resolve the env), but the remediation hint differs because the
    # operator's next step differs. Three states are tested: explicit
    # opt-out, ignored-garbage, and auto-unresolved. Without this
    # branching the refusal would say "no opt-out via false" even when
    # the operator DID opt out, misdirecting them.

    async def test_refusal_text_accurate_when_operator_opted_out(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, install: Path
    ) -> None:
        """S1: opt-out (ENSEMBLE_SELF_ENV=false) → refusal text
        tells the operator they explicitly opted out, and points them
        at removing the opt-out to re-enable. NEVER claims "no opt-out
        via false" — that wording is wrong here.
        """
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "false")
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)
        manager = MagicMock()
        manager.config.daemon.port = 0
        manager._task_repo = None
        tools = _build_tools(manager)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size"}
        )
        assert _refusal_reason(out) == "env-marker-absent", out
        # Operator DID opt out — the hint must reflect that.
        assert "explicitly opted out" in out, out
        assert "no opt-out via false" not in out, out
        # And it points at the remediation (remove opt-out OR set
        # explicit marker OR unset to auto-derive).
        assert "remove the opt-out" in out, out

    async def test_refusal_text_accurate_when_garbage_marker(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, install: Path
    ) -> None:
        """S1: garbage marker (ENSEMBLE_SELF_ENV=prod) → refusal text
        tells the operator the value was IGNORED, surfaces the valid
        forms, and distinguishes from the opt-out / auto-unresolved
        cases. Uses the ``unresolved_env``-equivalent silencing
        (no ENSEMBLE_SELF_ENV, no POSTGRES_DB, no install-dir
        evidence, sys.frozen=False) so the auto-derive path returns
        None and the resolver falls through to the refused path.
        """
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "prod")  # garbage
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)
        manager = MagicMock()
        manager.config.daemon.port = 0
        manager._task_repo = None
        tools = _build_tools(manager)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size"}
        )
        assert _refusal_reason(out) == "env-marker-absent", out
        # Operator set a typo — the hint reflects that.
        assert "IGNORED" in out, out
        assert "warning" in out.lower() or "WARNING" in out, out
        # And it lists the valid forms.
        assert "dev|demo|live|sandbox" in out, out
        # It does NOT conflate with the opt-out case.
        assert "explicitly opted out" not in out, out
        # It does NOT conflate with the auto-unresolved case either
        # (which would say "no ENSEMBLE_SELF_ENV marker, no opt-out").
        assert "no ENSEMBLE_SELF_ENV marker, no opt-out" not in out, out

    async def test_refusal_text_accurate_when_no_signal(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, install: Path
    ) -> None:
        """S1: no marker, no opt-out, no auto-derive signal → refusal
        text tells the operator no marker is set and points at setting
        one OR providing unambiguous launch evidence.
        """
        # unresolved_env-equivalent setup inline (fixture deletes
        # ENSEMBLE_SELF_ENV; here we want the same effect without
        # the fixture's home redirect interfering with install path).
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)
        manager = MagicMock()
        manager.config.daemon.port = 0
        manager._task_repo = None
        tools = _build_tools(manager)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size"}
        )
        assert _refusal_reason(out) == "env-marker-absent", out
        # No marker, no opt-out — the hint reflects that.
        assert "no ENSEMBLE_SELF_ENV marker" in out, out
        # And points at the remediation.
        assert "auto-derivation" in out, out
        # Does NOT claim the operator opted out.
        assert "explicitly opted out" not in out, out
        # Does NOT claim the operator set garbage.
        assert "IGNORED" not in out, out

    # ── S4: empty / whitespace-only marker → auto-derive ─────────────────────
    # The marker parser (``_read_marker_value``) trims whitespace and
    # treats empty / whitespace-only as ABSENT (post-trim = empty → None).
    # These tests cover the parsing branches end-to-end through
    # ``_self_env_marker()`` so the contract is locked at the
    # observable surface.

    @pytest.mark.parametrize("empty_marker", ["", " ", "   ", "\t", "\n", "  \t  "])
    def test_empty_or_whitespace_marker_means_absent(
        self, empty_marker: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """S4: an empty-string OR whitespace-only marker is treated
        as ABSENT — NOT as garbage — so the resolver falls through
        to auto-derivation without logging a garbage WARNING. The
        ``_read_marker_value`` parser trims and returns None for
        these cases (the resolved-env source is ``auto`` or
        ``auto-unresolved``, never ``ignored-garbage``).
        """
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", empty_marker)
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        # _read_marker_value collapses these to None.
        assert ut._read_marker_value() is None
        # NOT garbage.
        assert ut._is_garbage_marker() is False
        # Source is auto / auto-unresolved — never ignored-garbage.
        source = ut._self_env_source()
        assert source in ("auto", "auto-unresolved"), source

    # ── S5: parametrized explicit-wins over contradictory auto-evidence ──────
    # The explicit marker is the highest-priority signal. The existing
    # ``test_explicit_marker_wins_over_auto_derive`` covers ONE combo
    # (marker='demo' + POSTGRES_DB=ensemble_prod). This parametrized
    # test covers the four valid (marker, conflicting-POSTGRES_DB)
    # combos so a regression that flips the precedence for any one
    # env is caught.

    @pytest.mark.parametrize(
        "marker,planted_dir,planted_db,conflicting_auto",
        [
            # Each case plants install-dir evidence for one env (the
            # auto-derive target) and sets the marker to a DIFFERENT
            # env. The marker must win over the contradictory
            # install-dir evidence. The 4 cases cover all 4 valid
            # marker values.
            ("demo", "agents-ensemble", "ensemble_prod", "live"),
            ("live", "agents-ensemble-demo", "ensemble_demo", "demo"),
            ("dev", "agents-ensemble", "ensemble_prod", "live"),
            ("sandbox", "agents-ensemble", "ensemble_prod", "live"),
        ],
    )
    def test_explicit_marker_wins_over_any_conflicting_auto_signal(
        self,
        marker: str,
        planted_dir: str,
        planted_db: str,
        conflicting_auto: str,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """S5: the explicit marker wins over any contradictory auto-
        evidence — the operator's staging intent overrides ambient
        signals. Parametrized across the 4 valid marker values (one
        case per value) so a regression that flipped precedence for
        ONE env (e.g. dev losing to live) is caught.

        Each case plants install-dir .env evidence for one env (the
        conflicting auto target) and sets the marker to a DIFFERENT
        env. Without the marker, auto-derive resolves to the planted
        env; with the marker set, the marker wins.
        """
        fake_home = tmp_path / "fake-home"
        fake_home.mkdir()
        # Plant install-dir evidence for the conflicting auto target.
        planted_env = fake_home / planted_dir / ".env"
        planted_env.parent.mkdir()
        planted_env.write_text(f"POSTGRES_DB={planted_db}\n", encoding="utf-8")
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", marker)
        # Ambient POSTGRES_DB unset — the install-dir evidence is the
        # sole signal for the auto-derive path (matches the live / demo
        # branches in _auto_derive_env).
        monkeypatch.delenv("POSTGRES_DB", raising=False)
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        monkeypatch.setattr(ut.sys, "frozen", False, raising=False)
        # Sanity check: WITHOUT the marker, auto-derive resolves to
        # conflicting_auto (the planted env). This proves the test
        # scenario is meaningful — there IS contradictory evidence.
        monkeypatch.delenv("ENSEMBLE_SELF_ENV", raising=False)
        assert ut._auto_derive_env() == conflicting_auto, (
            f"test sanity: planted {planted_dir}/{planted_db} must "
            f"auto-derive to {conflicting_auto!r} for the explicit-wins "
            f"assertion to be meaningful"
        )
        # With the marker set, the marker wins — auto-derive is bypassed.
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", marker)
        assert ut._self_env_marker() == marker, (
            f"explicit marker {marker} must win over "
            f"conflicting auto={conflicting_auto} "
            f"(planted {planted_dir}/{planted_db})"
        )
        assert ut._self_env_source() == "explicit"


# ── system_restart matrix ────────────────────────────────────────────────────


class TestSystemRestartMatrix:
    async def test_unknown_mode(self, harness) -> None:
        tools, _, _ = harness
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "mode": "force"}
        )
        assert _refusal_reason(out) == "unknown-mode"

    async def test_live_restart_agent_initiated_refused_no_provenance(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """agent-restart §8 case 2: agent-initiated (no window) on LIVE ⇒
        ``no-user-provenance`` + ZERO pipeline mutation (FAKE live
        marker; /tmp fixture install). Supersedes the A2 unconditional
        refusal — user_confirmed/nonce alone never pass the gate."""
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)
        manager = MagicMock()
        manager.config.daemon.port = 0
        manager._task_repo = None
        manager._user_origin_windows = {}
        manager._inherited_provenance_windows = {}
        manager._user_origin_last_stamp = {}
        tools = _build_tools(manager)
        for dry in (True, False):
            out = await tools["system_restart"].ainvoke(
                {
                    "target_env": "live",
                    "reason": "apply worker_pool_size 5→7",
                    "dry_run": dry,
                    "user_confirmed": True,  # even with every confirm factor
                    "nonce": "CONFIRM-ABCDEFGH",
                }
            )
            if dry:
                # rev-5: dry-run renders the read-only VERDICT naming the
                # token — never the refusal STRING, zero mutation.
                assert "no-user-provenance" in out, (dry, out)
                assert not out.startswith("Error: RESTART REFUSED"), (dry, out)
                assert _refusal_reason(out) is None, (dry, out)
                assert "NO mutation happened" in out
            else:
                assert _refusal_reason(out) == "no-user-provenance", (dry, out)
                assert "no live user-origin provenance" in out
        # pipeline untouched (no pending_op/in_flight/lock)
        data = uj.journal_read(install)
        assert data.get("pending_op") is None
        assert data.get("in_flight") is None
        assert not uj.lock_dir(install).exists()

    async def test_no_staged_install(self, harness, monkeypatch) -> None:
        tools, _, _ = harness
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: None)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size"}
        )
        assert _refusal_reason(out) == "no-staged-install"

    async def test_journal_unavailable_absent(self, harness, install) -> None:
        tools, _, _ = harness
        uj.journal_path(install).unlink()
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
        )
        assert _refusal_reason(out) == "journal-unavailable"
        assert "absent" in out  # distinct from no-staged-install (nit #11)

    async def test_journal_unavailable_torn(self, harness, install) -> None:
        tools, _, _ = harness
        uj.journal_path(install).write_text('{"current":', encoding="utf-8")
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
        )
        assert _refusal_reason(out) == "journal-unavailable"
        assert "torn" in out

    async def test_arm_failure_unwinds_in_flight_wedge(
        self, harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """P2.2 fix pass: arming throws BETWEEN the in_flight write and the
        pending_op write (disk full) — the except path must best-effort
        clear in_flight so the journal never claims a live txn with no
        pending_op (the partial-arm wedge), and the error carries a
        remediation hint."""
        tools, _, install = harness

        def _boom(install_dir, op):
            raise OSError("disk full (test)")

        monkeypatch.setattr(uj, "write_pending_op", _boom)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
        )
        assert out.startswith("Error: system_restart failed while arming")
        assert "unwound" in out  # remediation hint present
        journal = uj.journal_read(install)
        assert journal["in_flight"] is None, "wedge: in_flight must be cleared"
        assert uj.read_pending_op(install) is None
        assert uj.lock_run_id(install) is None  # lock released too

    async def test_reconcile_failure_does_not_gate_journal_read(
        self, harness, monkeypatch: pytest.MonkeyPatch, caplog
    ) -> None:
        """P2.2 fix pass: reconcile_pending_op raising must never blind the
        tool — the journal READ status alone decides (journal-unavailable
        only when the read says torn/absent), and the failure is logged."""
        tools, _, install = harness

        def _boom(install_dir):
            raise RuntimeError("reconcile exploded (test)")

        monkeypatch.setattr(uj, "reconcile_pending_op", _boom)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": True}
        )
        assert _refusal_reason(out) is None, out
        assert "RESTART VERDICT" in out  # healthy journal read → verdict
        assert any(
            "reconcile_pending_op failed" in str(r.message) for r in caplog.records
        )

    async def test_pipeline_busy_in_flight_txn_names_run_id(self, harness) -> None:
        """A LIVE in-flight txn blocks the arm and names its run_id.

        D1 (2026-11-11) RE-BASELINE (the oracle, not the intent, changed):
        the fixture txn used to be ``owner_pid: 999`` with NO heartbeat —
        i.e. an ORPHANED txn under the shared reclaim predicate (dead owner
        + stale heartbeat), which the arm now DISPOSES instead of refusing
        on (the 2026-11-11 starvation: three disagreeing mechanisms, only
        the shell preflight could clear it). The refusal's INTENT — a live
        txn blocks the arm and names the run_id — is unchanged; the txn is
        now live (a live owner pid + a FRESH heartbeat), and the orphan
        cell has its own companion pins in
        ``TestStaleTxnReclaimArmLane``."""
        tools, _, install = harness
        uj.journal_update_field(
            install,
            "in_flight",
            {"kind": "promote", "target": "1.2.3", "started_at": uj.now_iso(),
             "flipped": False, "owner_pid": os.getpid(),
             "last_heartbeat": int(time.time()), "run_id": "r-busy-1"},
        )
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
        )
        assert _refusal_reason(out) == "pipeline-busy"
        assert "r-busy-1" in out

    async def test_pipeline_busy_pending_op_names_run_id(self, harness) -> None:
        tools, _, install = harness
        op = uj.PendingOp(
            run_id="r-pending-1", kind="restart", env="demo", owner_pid=999
        )
        uj.write_pending_op(install, op)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
        )
        assert _refusal_reason(out) == "pipeline-busy"
        assert "r-pending-1" in out

    async def test_pipeline_busy_lock_held_names_run_id(self, harness) -> None:
        tools, _, install = harness
        uj.lock_acquire(install, "r-lock-1", owner_pid=os.getpid())
        try:
            out = await tools["system_restart"].ainvoke(
                {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
            )
            assert _refusal_reason(out) == "pipeline-busy"
            assert "r-lock-1" in out
        finally:
            uj.lock_release(install)

    async def test_restart_under_burst_abort(self, harness, install) -> None:
        tools, _, _ = harness
        (install / ".launcher-state").write_text(
            "last_exit=1\n"
            f"crash_count=6\n"
            f"window_start={int(__import__('time').time())}\n"
            "last_backoff=300\nnotified_75=0\nlast_uptime=5\n",
            encoding="utf-8",
        )
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
        )
        assert _refusal_reason(out) == "restart-under-burst-abort"

    async def test_burst_abort_not_latched_when_window_aged(
        self, harness, install
    ) -> None:
        """Same crash budget but the 600s window aged out → NOT latched (the
        refusal must not fire on a stale burst signature)."""
        tools, markers, _ = harness
        (install / ".launcher-state").write_text(
            "last_exit=1\ncrash_count=9\n"
            f"window_start={int(__import__('time').time()) - 700}\n"
            "last_backoff=300\nnotified_75=0\nlast_uptime=5\n",
            encoding="utf-8",
        )
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
        )
        assert "RESTART SCHEDULED" in out, out

    async def test_executor_scripts_unavailable(self, harness, monkeypatch) -> None:
        tools, _, _ = harness
        monkeypatch.setattr(ut, "_resolve_scripts_dir", lambda install_dir: None)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
        )
        assert _refusal_reason(out) == "executor-scripts-unavailable"

    async def test_dry_run_default_true_zero_mutation(self, harness, no_spawn) -> None:
        tools, markers, install = harness
        before = _journal_bytes(install)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "preview"}
        )  # dry_run defaults TRUE
        assert "RESTART VERDICT (dry-run, zero mutation)" in out
        assert "NO mutation happened" in out
        assert _journal_bytes(install) == before
        assert not (install / "releases" / "rollback.lock.d").exists()
        assert markers == []
        assert no_spawn == []

    async def test_armed_demo_returns_scheduled_no_spawn(self, harness, no_spawn) -> None:
        """D2 sequencing: armed restart returns BEFORE any stop signal — no
        process spawned by the tool itself; marker + journal set instead."""
        tools, markers, install = harness
        before_lock_free = not (install / "releases" / "rollback.lock.d").exists()
        assert before_lock_free
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "sequencing test", "dry_run": False}
        )
        assert "RESTART SCHEDULED" in out
        m = re.search(r"run_id=(r-\S+)", out)
        assert m, out
        run_id = m.group(1)
        # No execution inside the call (the recorder raises on any Popen).
        assert no_spawn == []
        # The durable state IS set: journal txn + pending op + D2 marker.
        data = uj.journal_read(install)
        assert data["in_flight"]["kind"] == "restart"
        assert data["in_flight"]["run_id"] == run_id
        assert data["pending_op"]["run_id"] == run_id
        assert data["pending_restart"] == run_id
        assert (install / "releases" / "rollback.lock.d" / "run_id").read_text().strip() == run_id
        # The in-memory post-turn trigger is armed (execution happens later).
        assert len(markers) == 1
        assert markers[0]["kind"] == "restart"
        assert markers[0]["run_id"] == run_id
        assert markers[0]["install_dir"] == str(install)

    async def test_second_arm_while_active_pipeline_busy(self, harness) -> None:
        tools, markers, install = harness
        first = await _arm_restart(harness)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "second", "dry_run": False}
        )
        assert _refusal_reason(out) == "pipeline-busy"
        assert first in out  # the ACTIVE run_id is named

    async def test_armed_journal_readable_by_restart_sh_preflight(
        self, harness
    ) -> None:
        """Cross-writer handoff: the tool-armed journal is parseable by
        restart.sh's preflight. Probed SAFELY — a deliberately MISMATCHED
        --run-id makes restart.sh exit 78 at preflight, BEFORE any stop
        step (its own run-id interference guard)."""
        tools, markers, install = harness
        await _arm_restart(harness)
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": _isolated_home(install.parent),  # M3: never the real home
            "GOMODCACHE": "/home/nea/go/pkg/mod",
            "GOCACHE": "/home/nea/.cache/go-build",
            "INSTALL_DIR": str(install),
            "PORT": str(SANDBOX_PORT),
            "POSTGRES_DB": "ensemble_sandbox",
        }
        rc = subprocess.run(
            [
                "bash",
                str(REPO_ROOT / "scripts" / "upgrade" / "restart.sh"),
                "sandbox",
                "--run-id",
                "r-deliberately-wrong",
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert rc.returncode == 78, (rc.returncode, rc.stdout, rc.stderr)
        assert "does not match --run-id" in (rc.stdout + rc.stderr)

    async def test_restart_sh_requires_explicit_target(self, install: Path) -> None:
        """M6 (P2.2 fix pass): a no-arg restart.sh invocation refuses
        exit 78 — the silent ``${TARGET:-demo}`` default is GONE (it used
        to aim a no-arg call at the REAL demo install). ``TARGET`` env
        remains an accepted explicit channel and gets PAST the target
        check (failing later on the deliberately missing --run-id)."""
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": _isolated_home(install.parent),  # M3: never the real home
            "GOMODCACHE": "/home/nea/go/pkg/mod",
            "GOCACHE": "/home/nea/.cache/go-build",
            "INSTALL_DIR": str(install),
            "PORT": str(SANDBOX_PORT),
            "POSTGRES_DB": "ensemble_sandbox",
        }
        rc = subprocess.run(
            ["bash", str(REPO_ROOT / "scripts" / "upgrade" / "restart.sh")],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert rc.returncode == 78, (rc.returncode, rc.stdout, rc.stderr)
        assert "explicit target required" in (rc.stdout + rc.stderr)
        # TARGET env = explicit channel → passes the target check, then
        # refuses on the (deliberately) absent --run-id instead.
        rc2 = subprocess.run(
            ["bash", str(REPO_ROOT / "scripts" / "upgrade" / "restart.sh")],
            env={**env, "TARGET": "sandbox"},
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert rc2.returncode == 78, (rc2.returncode, rc2.stdout, rc2.stderr)
        assert "explicit --run-id required" in (rc2.stdout + rc2.stderr)


# ── system_upgrade matrix ────────────────────────────────────────────────────


class TestSystemUpgradeMatrix:
    async def test_no_staged_install(self, harness, monkeypatch) -> None:
        tools, _, _ = harness
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: None)
        out = await tools["system_upgrade"].ainvoke({"target_env": "demo"})
        assert _refusal_reason(out) == "no-staged-install"

    async def test_journal_unavailable(self, harness, install) -> None:
        tools, _, _ = harness
        uj.journal_path(install).unlink()
        out = await tools["system_upgrade"].ainvoke({"target_env": "demo"})
        assert _refusal_reason(out) == "journal-unavailable"

    async def test_reconcile_failure_does_not_gate_journal_read(
        self, harness, monkeypatch: pytest.MonkeyPatch, caplog
    ) -> None:
        """P2.2 fix pass (system_upgrade site): a reconcile exception is
        logged and never gates — the journal READ status decides alone."""
        tools, _, _ = harness

        def _boom(install_dir):
            raise RuntimeError("reconcile exploded (test)")

        monkeypatch.setattr(uj, "reconcile_pending_op", _boom)
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "dry_run": True}
        )
        assert _refusal_reason(out) is None, out
        assert "UPGRADE PREFLIGHT" in out  # healthy journal read → preflight
        assert any(
            "reconcile_pending_op failed" in str(r.message) for r in caplog.records
        )

    async def test_target_not_staged_no_default(self, harness) -> None:
        """No version given and no staged-but-not-current release (only the
        current release exists) → target-not-staged."""
        tools, _, install = harness
        # remove 1.2.3 → only current 1.2.2 remains
        import shutil

        shutil.rmtree(install / "releases" / "1.2.3")
        out = await tools["system_upgrade"].ainvoke({"target_env": "demo"})
        assert _refusal_reason(out) == "target-not-staged"

    async def test_target_not_staged_explicit_version(self, harness) -> None:
        tools, _, _ = harness
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "9.9.9"}
        )
        assert _refusal_reason(out) == "target-not-staged"

    async def test_target_quarantined(self, harness, install) -> None:
        tools, _, _ = harness
        uj.journal_update_field(install, "quarantined", ["1.2.3"])
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3"}
        )
        assert _refusal_reason(out) == "target-quarantined"

    async def test_manifest_unsafe_rollback_safe_false(self, harness, tmp_path) -> None:
        tools, _, install = harness
        _write_manifest(install, "1.9.9", rollback_safe=False)
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.9.9"}
        )
        assert _refusal_reason(out) == "manifest-unsafe"
        assert "rollback_safe=false" in out

    async def test_manifest_unsafe_missing_manifest(self, harness, install) -> None:
        tools, _, _ = harness
        (install / "releases" / "1.8.8").mkdir()
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.8.8"}
        )
        assert _refusal_reason(out) == "manifest-unsafe"

    async def test_rollback_cap_exceeded(self, harness, install) -> None:
        """The ENTRY-side cap refusal (the cap is 12/24h, ADR-005 D2).

        The refusal TEXT carries the cap denominator — "(12/24h)" — so an
        operator can read the budget the refusal refers to.
        """
        tools, _, _ = harness
        uj.journal_update_field(
            install,
            "rollback_window_count",
            {"24h": 12, "window_start": uj.now_iso()},
        )
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert _refusal_reason(out) == "rollback-cap-exceeded"
        assert "(12/24h)" in out, out

    async def test_rollback_cap_boundary_two_allowed(self, harness) -> None:
        """One BELOW the cap is ALLOWED (11 of 12 → the entry proceeds).

        (The node id is historical — it was written when the cap was 3 and
        the boundary was "two allowed"; the arithmetic it pins is now
        "one below the cap is allowed".)
        """
        tools, markers, install = harness
        uj.journal_update_field(
            install,
            "rollback_window_count",
            {"24h": 11, "window_start": uj.now_iso()},
        )
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert "UPGRADE ARMED" in out, out  # 11 < 12 → proceeds

    async def test_rollback_cap_window_aged_resets(self, harness) -> None:
        """An AGED window reads 0 — the cap is not armed (the seed is AT the
        cap, so the leg only passes when the window really expired)."""
        tools, _, install = harness
        aged = uj.iso_plus(uj.now_iso(), -90000)  # 25h ago
        uj.journal_update_field(
            install, "rollback_window_count", {"24h": 12, "window_start": aged}
        )
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert "UPGRADE ARMED" in out, out  # aged window → count 0

    async def test_cooldown_active_armed_refused(self, harness, install) -> None:
        tools, _, _ = harness
        uj.journal_update_field(
            install, "cooldown_until", uj.iso_plus(uj.now_iso(), 600)
        )
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert _refusal_reason(out) == "cooldown-active"
        # dry_run only REPORTS the cooldown (preview, not refusal) —
        # D-FA4.2 entry-side semantics.
        preview = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3"}
        )
        assert "dry-run" in preview and "cooldown=active-until=" in preview
        assert "REFUSED" not in preview

    async def test_layout_divergence_dangling_current(self, harness, install) -> None:
        tools, _, _ = harness
        (install / "current").unlink()
        (install / "current").symlink_to("releases/nonexistent")
        out = await tools["system_upgrade"].ainvoke({"target_env": "demo"})
        assert _refusal_reason(out) == "layout-divergence"

    async def test_executor_scripts_unavailable(self, harness, monkeypatch) -> None:
        tools, _, _ = harness
        monkeypatch.setattr(ut, "_resolve_scripts_dir", lambda install_dir: None)
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert _refusal_reason(out) == "executor-scripts-unavailable"

    async def test_pipeline_busy_armed(self, harness, install) -> None:
        tools, _, _ = harness
        op = uj.PendingOp(
            run_id="r-up-busy", kind="promote", env="demo", owner_pid=999,
            target="1.2.3",
        )
        uj.write_pending_op(install, op)
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert _refusal_reason(out) == "pipeline-busy"
        assert "r-up-busy" in out

    async def test_dry_run_default_true_zero_mutation(self, harness, no_spawn) -> None:
        tools, markers, install = harness
        before = _journal_bytes(install)
        out = await tools["system_upgrade"].ainvoke({"target_env": "demo"})
        assert "UPGRADE PREFLIGHT (dry-run)" in out
        assert "NO mutation happened" in out
        assert "target=1.2.3" in out  # latest staged-not-current default
        assert _journal_bytes(install) == before
        assert markers == []
        assert no_spawn == []
        # demo dry_run issues NO nonce (nonce is live-only)
        assert "CONFIRMATION REQUIRED" not in out
        assert "CONFIRM-" not in out

    async def test_armed_demo_returns_scheduled_no_spawn(self, harness, no_spawn) -> None:
        """D3 sequencing: armed upgrade returns before any promote execution."""
        tools, markers, install = harness
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert "UPGRADE ARMED" in out
        m = re.search(r"run_id=(r-\S+)", out)
        assert m, out
        run_id = m.group(1)
        assert no_spawn == []
        data = uj.journal_read(install)
        assert data["pending_op"]["kind"] == "promote"
        assert data["pending_op"]["run_id"] == run_id
        assert data["pending_op"]["target"] == "1.2.3"
        # Non-live: no confirmation bookkeeping.
        assert data["pending_op"]["nonce"] is None
        assert data["pending_op"]["confirmed_by_human"] is False
        assert markers[0]["kind"] == "promote"
        assert markers[0]["run_id"] == run_id

    async def test_second_arm_while_active_pipeline_busy(self, harness) -> None:
        tools, _, install = harness
        first_out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        first_run = re.search(r"run_id=(r-\S+)", first_out).group(1)
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert _refusal_reason(out) == "pipeline-busy"
        assert first_run in out


# ── LIVE 3-factor gate (§4.3) — FAKE live marker + /tmp fixture ONLY ─────────


@pytest.fixture
def live_harness(install: Path, monkeypatch: pytest.MonkeyPatch):
    """FAKE live marker + /tmp fixture install, mock manager carrying the
    REAL window dict + marker recorder. Module-level (hoisted from
    TestLiveThreeFactorGate in the P2.2 fix pass) so the fix-pass classes
    share the exact same harness shape.

    promote-db-preflight-validation (T6 #7): also installs the DEFAULT-PASS
    verdict stub on the module-attribute seam (`udp.evaluate_db_preflight`),
    so the pre-existing live arm-path tests keep reaching `UPGRADE ARMED`
    through the new live-only backup-artifact check. `TestArmPreflightDbPreflight`
    overrides this default in every node. ONLY the verdict is stubbed — the
    post-verdict journal row and the D3 record still run for real.
    """
    monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")  # FAKE
    monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)
    monkeypatch.setattr(udp, "evaluate_db_preflight", _default_pass_verdict)
    manager = _base_manager()  # no-network port, idle task repo, no queue repo
    windows: dict[str, dict] = {}
    manager._user_origin_windows = windows
    markers: list[dict] = []
    manager.set_pending_system_execution = MagicMock(
        side_effect=lambda iid, spec: markers.append(dict(spec))
    )
    tools = _build_tools(manager)
    return {
        "tools": tools,
        "markers": markers,
        "install": install,
        "manager": manager,
        "windows": windows,
        "monkeypatch": monkeypatch,
    }


class TestLiveThreeFactorGate:
    """self-env is a FAKE live marker aimed at a /tmp fixture install — the
    ONLY live-shaped surface these tests may touch (hard constraint). Every
    armed-live call that is not a full 3-factor PASS must refuse."""

    @staticmethod
    def _stamp_window(live, *, source="api", msg_id="m-1", content=None):
        """Stamp a valid user-origin window (the server-side marker the
        REAL stamp site produces) + a queue row for the message."""
        live["windows"][INSTANCE_ID] = {
            "source": source,
            "message_id": msg_id,
            "stamped_at": uj.now_iso(),
            "expires_at": uj.iso_plus(uj.now_iso(), 600),
        }
        if content is not None:
            row = MagicMock(name=f"MessageRow[{msg_id}]")
            row.content = content
            repo = MagicMock(name="queue_repo")
            repo.get = MagicMock(return_value=row)
            live["manager"]._queue_repository = repo

    @staticmethod
    async def _mint_nonce(live) -> tuple[str, str, str]:
        """dry_run on fake-live issues the nonce; returns (run_id, nonce,
        grouped_rendering)."""
        _out, run_id, nonce, grouped = await TestLiveThreeFactorGate._mint_nonce_full(live)
        return run_id, nonce, grouped

    async def test_dry_run_issues_nonce_labeled_mutation_only(
        self, live_harness, no_spawn
    ) -> None:
        """Mint: dry_run on live issues a nonce, persists it, and the ONLY
        journal delta is the labeled pending_actions nonce record."""
        before = json.loads(_journal_bytes(live_harness["install"]))
        mint_out, run_id, nonce, grouped = await self._mint_nonce_full(live_harness)
        assert "NOTE: this preflight persisted ONLY the nonce" in mint_out
        assert f"run_id={run_id}" in mint_out
        after = json.loads(_journal_bytes(live_harness["install"]))
        # Only pending_actions changed (the labeled nonce mint).
        delta = {
            k: (before.get(k), after.get(k))
            for k in set(before) | set(after)
            if before.get(k) != after.get(k)
        }
        assert set(delta) == {"pending_actions"}, f"unexpected delta: {delta.keys()}"
        # No lock, no marker, no spawn on the mint path.
        assert not (live_harness["install"] / "releases" / "rollback.lock.d").exists()
        assert live_harness["markers"] == []
        assert no_spawn == []

    @staticmethod
    async def _mint_nonce_full(live) -> tuple[str, str, str, str]:
        """dry_run on fake-live issues the nonce; returns
        (output, run_id, nonce, grouped_rendering)."""
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3"}
        )
        assert "CONFIRMATION REQUIRED (live): nonce CONFIRM-" in out, out
        m = re.search(r"nonce (CONFIRM-[A-Z2-7-]+)", out)
        nonce_grouped = m.group(1)
        actions = uj.journal_read(live["install"])["pending_actions"]
        assert len(actions) == 1, "dry_run must persist exactly one nonce record"
        (run_id, rec), = actions.items()
        return out, run_id, rec["nonce"], nonce_grouped

    async def test_factor1_missing_param_false(self, live_harness) -> None:
        live = live_harness
        run_id, nonce, grouped = await self._mint_nonce(live)
        self._stamp_window(live, content=f"yes please {grouped}")
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "nonce": grouped}  # user_confirmed defaults False
        )
        assert _refusal_reason(out) == "user-confirmation-missing"
        assert "user_confirmed" in out

    async def test_factor2_missing_spoofed_origin_no_window(self, live_harness) -> None:
        """Spoofed origin (internal_agent:/agent:/cascade_resume/scheduler
        never stamp a window) → refusal even with param + valid nonce."""
        live = live_harness
        run_id, nonce, grouped = await self._mint_nonce(live)
        # NO window stamped (exactly what a spoofed-origin turn looks like).
        self._stamp_window(live, content=grouped)
        live["windows"].clear()  # simulate internal-origin turn: window absent
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "user-confirmation-missing"
        assert "user-origin message" in out

    async def test_factor2_window_expired(self, live_harness) -> None:
        live = live_harness
        _, _, grouped = await self._mint_nonce(live)
        self._stamp_window(live, content=grouped)
        live["windows"][INSTANCE_ID]["expires_at"] = uj.iso_plus(uj.now_iso(), -60)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "user-confirmation-missing"
        assert "expired" in out

    async def test_factor3_row_lacks_nonce(self, live_harness) -> None:
        """Valid window + matching nonce param, but the triggering human
        message CONTENT does not carry the nonce → factor 3 refuses."""
        live = live_harness
        _, nonce, grouped = await self._mint_nonce(live)
        self._stamp_window(live, content="yes go ahead please")  # no nonce echo
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "user-confirmation-missing"
        assert "carrying nonce" in out

    async def test_fabricated_user_confirmed_alone_refuses(self, live_harness) -> None:
        """user_confirmed=true with NO window and NO nonce — the fabricated
        param never unlocks live."""
        live = live_harness
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True}
        )
        assert _refusal_reason(out) == "user-confirmation-missing"
        assert "user-origin message" in out  # factor 2 is the binding one
        # Nothing armed by the fabricated call.
        assert live["markers"] == []

    async def test_fabricated_nonce_with_no_window_refuses(self, live_harness) -> None:
        """S3 armed-spoof case: user_confirmed=true with a FABRICATED
        nonce string + NO genuine user-origin window → REFUSED. This is
        the user-direction hard invariant: the gate cannot be bypassed
        by supplying ANY nonce string. Without factor 2 (the server-
        side window the dispatch seam stamps on genuine user-
        origin turns), factor 1 (user_confirmed param) and factor 3
        (nonce content match) cannot unlock live.

        The threat model: an attacker / spoofed caller fabricates a
        nonce string and sets user_confirmed=True, hoping the gate
        will look at factors 1+3 and bypass factor 2. The gate's
        factor-2 check fires first (window is None → fail), so the
        fabricated nonce never gets evaluated — exactly the
        invariant this test pins.
        """
        live = live_harness
        # No window stamped on this turn (forged origin path).
        assert live["windows"] == {}
        # A fabricated nonce string — does NOT exist in the journal's
        # pending_actions. Also NOT echoed in any human message (no
        # window, no queue row).
        out = await live["tools"]["system_upgrade"].ainvoke(
            {
                "target_env": "live",
                "version": "1.2.3",
                "dry_run": False,
                "user_confirmed": True,
                "nonce": "CONFIRM-FAKEFABFABFABFAB",  # arbitrary forged string
            }
        )
        # The gate cannot be bypassed — factor 2 binds (no window).
        assert _refusal_reason(out) == "user-confirmation-missing", out
        assert "user-origin message" in out, out
        # And the fabricated nonce is not in the journal's pending_actions
        # (the gate never reached the nonce-content check).
        data = uj.journal_read(live["install"])
        assert (
            "CONFIRM-FAKEFABFABFABFAB" not in data.get("pending_actions", {})
        )
        # Nothing armed.
        assert live["markers"] == []

    async def test_nonce_mismatch(self, live_harness) -> None:
        live = live_harness
        await self._mint_nonce(live)
        self._stamp_window(live, content="CONFIRM-ZZZZZZZZ")
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": "CONFIRM-ZZZZZZZZ"}
        )
        assert _refusal_reason(out) == "nonce-mismatch"

    async def test_nonce_expired(self, live_harness) -> None:
        live = live_harness
        run_id, nonce, grouped = await self._mint_nonce(live)
        self._stamp_window(live, content=grouped)
        # Force the TTL into the past.
        data = uj.journal_read(live["install"])
        data["pending_actions"][run_id]["ttl_expires_at"] = uj.iso_plus(
            uj.now_iso(), -60
        )
        uj.journal_write(live["install"], data)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "nonce-expired"

    async def test_nonce_ttl_boundary_8h_minus_1s_still_valid(self, live_harness) -> None:
        """ADR-036, widened to 8h by the Emperor directive 2026-12-20 (it had
        been 60min since 2026-09-30): a nonce aged to NONCE_TTL_S - 1s of its
        window is STILL VALID — the comparison is strict (``now > ttl``), so
        an in-window record (ttl = now + NONCE_TTL_S - 1s) returns
        ``now <= ttl`` → not expired → the 3-factor gate proceeds and the
        tool arms the fake-live /tmp install (FIX-BACK review hygiene N4 —
        positive assertion of the real success token, not the reviewer's
        guess). The offset is SYMBOLIC (NONCE_TTL_S - 1), so the pin stays
        TTL-agnostic."""
        live = live_harness
        from daemon.tools.upgrade_journal import NONCE_TTL_S
        run_id, nonce, grouped = await self._mint_nonce(live)
        self._stamp_window(live, content=grouped)
        # Sanity: the fresh mint must carry the 8h TTL.
        assert NONCE_TTL_S == 8 * 60 * 60, NONCE_TTL_S
        data = uj.journal_read(live["install"])
        # Set TTL to NONCE_TTL_S - 1 (= 1s inside the window) — boundary.
        data["pending_actions"][run_id]["ttl_expires_at"] = uj.iso_plus(
            uj.now_iso(), NONCE_TTL_S - 1
        )
        uj.journal_write(live["install"], data)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        # Nonce is still in-window → the 3-factor gate passes → the tool
        # proceeds to ARM the fake-live /tmp install. The terminal token
        # is the success-banner first line, defined at
        # ``daemon/tools/upgrade_tools.py:2869``:
        #   f"UPGRADE ARMED — run_id={run_id} env={self_env} target={version} mode=promote"
        # The same token is pinned for the canonical fake-live PASS path
        # by ``test_full_pass_consumes_nonce_and_arms`` (line :2713).
        # (The reviewer's suggestion of ``noop-on-demo-or-non-staged`` was
        # a guess — that token does NOT exist in the current code.)
        assert "UPGRADE ARMED" in out, (
            f"expected in-window nonce to arm the gate ('UPGRADE ARMED' "
            f"banner per upgrade_tools.py:2869), got: {out}"
        )
        assert _refusal_reason(out) is None, (
            f"in-window nonce should NOT be a refusal, got refusal "
            f"reason={_refusal_reason(out)!r}: {out}"
        )

    async def test_nonce_ttl_boundary_8h_plus_1s_expired(self, live_harness) -> None:
        """Expiry backdated to now − (NONCE_TTL_S + 1) so strict now > ttl fires with proportional margin."""
        from daemon.tools.upgrade_journal import NONCE_TTL_S
        live = live_harness
        run_id, nonce, grouped = await self._mint_nonce(live)
        self._stamp_window(live, content=grouped)
        data = uj.journal_read(live["install"])
        # ttl = now - (NONCE_TTL_S + 1) → "TTL+1s past the upper edge of a
        # NONCE_TTL_S-wide window whose mint was ≈ now". The gate's
        # ``now > ttl_expires_at`` check fires True → nonce-expired refusal.
        data["pending_actions"][run_id]["ttl_expires_at"] = uj.iso_plus(
            uj.now_iso(), -(NONCE_TTL_S + 1)
        )
        uj.journal_write(live["install"], data)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "nonce-expired", (
            f"expected nonce-expired at TTL+1s past, got: {out}"
        )

    # ── user-origin WINDOW boundary (60min, SEPARATE from the nonce TTL) ──
    # The 2026-12-20 split widened the promote NONCE to 8h while the
    # user-origin provenance WINDOW stays at the 60min DF-4 hazard
    # boundary. These two pins exercise the gate's window leg with the
    # real live_harness helpers, and the width-lock assert keeps the
    # window from silently following the nonce to 8h.

    async def test_user_origin_window_boundary_minus_1s_still_valid(
        self, live_harness
    ) -> None:
        """A window stamped at USER_ORIGIN_WINDOW_S - 1s is still valid:
        the comparison is strict (``now > expires_at``), so the 3-factor
        gate proceeds and the tool arms the fake-live /tmp install."""
        from daemon.tools.upgrade_journal import USER_ORIGIN_WINDOW_S
        live = live_harness
        # Width-lock: the window must NOT follow the nonce TTL to 8h.
        assert USER_ORIGIN_WINDOW_S == 60 * 60, USER_ORIGIN_WINDOW_S
        run_id, nonce, grouped = await self._mint_nonce(live)
        self._stamp_window(live, content=grouped)
        live["windows"][INSTANCE_ID]["expires_at"] = uj.iso_plus(
            uj.now_iso(), USER_ORIGIN_WINDOW_S - 1
        )
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) is None, (
            f"in-window user-origin marker should NOT be a refusal, got "
            f"reason={_refusal_reason(out)!r}: {out}"
        )
        assert "UPGRADE ARMED" in out, (
            f"expected in-window user-origin marker to arm the gate, got: {out}"
        )

    async def test_user_origin_window_boundary_expired(
        self, live_harness
    ) -> None:
        """A window whose expires_at is already past (strict now > expires)
        refuses ``user-confirmation-missing`` and the text NAMES the window
        as expired (W1 hardening: the failing value is stated, not guessed)."""
        from daemon.tools.upgrade_journal import USER_ORIGIN_WINDOW_S
        live = live_harness
        # Width-lock: the window must NOT follow the nonce TTL to 8h.
        assert USER_ORIGIN_WINDOW_S == 60 * 60, USER_ORIGIN_WINDOW_S
        run_id, nonce, grouped = await self._mint_nonce(live)
        self._stamp_window(live, content=grouped)
        live["windows"][INSTANCE_ID]["expires_at"] = uj.iso_plus(
            uj.now_iso(), -1
        )
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "user-confirmation-missing", out
        assert "user-origin window" in out, (
            f"the refusal must name the user-origin window, got: {out}"
        )
        assert "expired at" in out, (
            f"the refusal must state the expired window, got: {out}"
        )

    # ── width-lock counter-mutations (pure predicates, journal-twin) ─────
    # Each predicate is the pin for ONE control; the mutants prove each pin
    # reds on the mutation it guards and stays green on the OTHER control's
    # mutation (the two widths must stay independent).

    @staticmethod
    def _nonce_width_pin(value: int) -> bool:
        """The NONCE pin as a pure predicate (8h, Emperor directive)."""
        return value == 8 * 60 * 60

    @staticmethod
    def _window_width_pin(value: int) -> bool:
        """The WINDOW pin as a pure predicate (60min, DF-4 boundary)."""
        return value == 60 * 60

    def test_counter_mutation_nonce_reverted_reds_nonce_only(self) -> None:
        """Reverting the nonce width to 60min REDS only the NONCE pin."""
        from daemon.tools.upgrade_journal import (
            NONCE_TTL_S,
            USER_ORIGIN_WINDOW_S,
        )
        assert self._nonce_width_pin(NONCE_TTL_S)
        assert self._window_width_pin(USER_ORIGIN_WINDOW_S)
        mutant = 60 * 60  # the pre-directive ADR-036 width
        assert not self._nonce_width_pin(mutant), (
            "NONCE pin failed to redden on the 60min revert mutant"
        )
        assert self._window_width_pin(mutant), (
            "WINDOW pin reddened on a NONCE-only mutation"
        )

    def test_counter_mutation_window_widened_reds_window_only(self) -> None:
        """Widening the window to 8h REDS only the WINDOW pin."""
        from daemon.tools.upgrade_journal import (
            NONCE_TTL_S,
            USER_ORIGIN_WINDOW_S,
        )
        assert self._nonce_width_pin(NONCE_TTL_S)
        assert self._window_width_pin(USER_ORIGIN_WINDOW_S)
        mutant = 8 * 60 * 60  # the nonce width must NOT leak into the window
        assert not self._window_width_pin(mutant), (
            "WINDOW pin failed to redden on the 8h widening mutant"
        )
        assert self._nonce_width_pin(mutant), (
            "NONCE pin reddened on a WINDOW-only mutation"
        )

    async def test_nonce_verification_unavailable(self, live_harness) -> None:
        """The MessageQueue row is unreadable (daemon restarted — rows wiped
        at boot) → fail-closed nonce-verification-unavailable (D-FA3.3)."""
        live = live_harness
        _, nonce, grouped = await self._mint_nonce(live)
        self._stamp_window(live, content=grouped)
        repo = MagicMock()
        repo.get = MagicMock(side_effect=RuntimeError("row wiped"))
        live["manager"]._queue_repository = repo
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "nonce-verification-unavailable"

    async def test_full_pass_consumes_nonce_and_arms(
        self, live_harness, no_spawn
    ) -> None:
        """The 3-factor PASS case (FAKE live marker, /tmp fixture): the
        armed call carries the nonce record's run_id (the mint and the arm
        share one cross-death join key) and burns the nonce single-use."""
        live = live_harness
        run_id, nonce, grouped = await self._mint_nonce(live)
        self._stamp_window(live, source="api", msg_id="m-confirm", content=grouped)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert "UPGRADE ARMED" in out, out
        assert f"run_id={run_id}" in out, (
            f"armed run_id must equal the nonce record's run_id ({run_id}): {out}"
        )
        assert "nonce consumed (confirmed_source=api)" in out
        # Journal: nonce burned single-use + op carries the confirmation.
        data = uj.journal_read(live["install"])
        assert data["pending_actions"][run_id]["consumed_at"] is not None
        assert data["pending_op"]["nonce"] == nonce
        assert data["pending_op"]["nonce_consumed"] is True
        assert data["pending_op"]["confirmed_by_human"] is True
        assert data["pending_op"]["confirmed_source"] == "api"
        assert any(
            e["event"] == "nonce_consumed" for e in data["history"]
        )
        # Sequencing holds on live too: no spawn inside the call.
        assert no_spawn == []
        assert live["markers"][0]["kind"] == "promote"
        assert live["markers"][0]["run_id"] == run_id

    async def test_replay_after_consume_refused(self, live_harness) -> None:
        """Single-use: after a successful armed pass, replaying the same
        nonce (even with a fresh valid window + content) → nonce-already-
        used."""
        live = live_harness
        run_id, nonce, grouped = await self._mint_nonce(live)
        self._stamp_window(live, content=grouped)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert "UPGRADE ARMED" in out
        # Simulate the promote completing so the pipeline is free again.
        uj.journal_history_append(live["install"], "commit", f"run {run_id} committed")
        uj.clear_pending_op(live["install"])
        uj.lock_release(live["install"])
        # Fresh window + the same nonce echo.
        self._stamp_window(live, msg_id="m-replay", content=grouped)
        replay = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(replay) == "nonce-already-used", replay

    async def test_live_refusals_never_mutate_pipeline(
        self, live_harness, no_spawn
    ) -> None:
        """Every live armed refusal leaves the pipeline untouched (no lock,
        no pending_op) — refusal paths are read-only."""
        live = live_harness
        _, _, grouped = await self._mint_nonce(live)
        before = _journal_bytes(live["install"])
        live["windows"].clear()
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "user-confirmation-missing"
        assert _journal_bytes(live["install"]) == before
        assert not (live["install"] / "releases" / "rollback.lock.d").exists()
        assert live["markers"] == []
        assert no_spawn == []


# ── v0.15.3 P1 Item 3 — arm preflight BEFORE the nonce burn ─────────────────


class TestArmPreflightBeforeBurn:
    """The preflight sits AFTER the lock acquire but BEFORE the nonce burn
    (the plan's recommended slot): a refused preflight releases the lock,
    journals its refusal (best-effort — the live read-only carve-out
    applies), and returns cleanly with the nonce UNUSED. Five checks, five
    tokens:
    Check 1 — ``executor-scripts-unavailable`` (reused).
    Check 1b — ``preflight-stop-script-missing`` (the stop-script sibling,
    2026-11-11).
    Check 2 — ``preflight-argv-unconstructable``.
    Check 3 — ``preflight-argv-malformed``.
    Check 4 — ``stale-scripts-dir`` (the scripts-dir provenance verdict).
    The Check-3 leg (the malformed-argv fixture) was UPDATED to lay out the
    stop-script sibling so it still reaches its INTENDED refusal — the
    preflight's other legs are untouched."""

    @staticmethod
    async def _armed_call(live) -> tuple[str, str]:
        run_id, _nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        TestLiveThreeFactorGate._stamp_window(
            live, source="api", msg_id="m-preflight", content=grouped
        )
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        return run_id, out

    @staticmethod
    def _assert_nonce_intact(live, run_id: str) -> None:
        data = uj.journal_read(live["install"])
        assert data["pending_actions"][run_id]["consumed_at"] is None, (
            "refused preflight must NEVER burn the nonce"
        )
        assert data["pending_op"] is None
        assert not (live["install"] / "releases" / "rollback.lock.d").exists()
        assert live["markers"] == []

    async def test_arm_preflight_refuses_unresolvable_scripts(
        self, live_harness, monkeypatch
    ) -> None:
        """Check 1 — scripts unresolvable → REUSED token
        ``executor-scripts-unavailable`` (redundant with the pre-lock arm-time
        refusal by intent); nonce NOT burned."""
        live = live_harness
        monkeypatch.setattr(ut, "_resolve_scripts_dir", lambda _dir: None)
        run_id, out = await self._armed_call(live)
        assert _refusal_reason(out) == "executor-scripts-unavailable", out
        self._assert_nonce_intact(live, run_id)

    async def test_arm_preflight_refuses_unconstructable_argv(
        self, live_harness
    ) -> None:
        """Check 2 — a confirmed_source that is not a string (corrupt window
        marker) makes the verified-arm argv/env construction invalid → NEW
        token ``preflight-argv-unconstructable``; nonce NOT burned."""
        live = live_harness
        run_id, nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        TestLiveThreeFactorGate._stamp_window(
            live, source=12345, msg_id="m-bad-source", content=grouped
        )
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "preflight-argv-unconstructable", out
        assert "confirmed_source must be a string" in out
        self._assert_nonce_intact(live, run_id)

    async def test_arm_preflight_refuses_malformed_argv(
        self, live_harness, tmp_path: Path, monkeypatch
    ) -> None:
        """Check 3 — a promote.sh whose case statement lacks
        ``--f2-verified-closed`` would kill the run at its unknown-flag trap
        AFTER the nonce was spent → NEW token ``preflight-argv-malformed``
        refuses pre-burn; promote.sh itself is READ ONLY (never edited)."""
        live = live_harness
        stale_scripts = tmp_path / "stale-scripts" / "upgrade"
        stale_scripts.mkdir(parents=True)
        (stale_scripts / "lib.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        (stale_scripts / "promote.sh").write_text(
            "#!/usr/bin/env bash\n"
            "# fixture: a promote.sh WITHOUT the --f2-verified-closed case\n"
            'case "$arg" in\n    demo|live|sandbox) TARGET_ARG="$arg" ;;\nesac\n',
            encoding="utf-8",
        )
        # Check 1b requires the stop-script sibling one level up — lay it
        # out so this leg reaches its INTENDED refusal (Check 3), not the
        # sibling gate.
        stop_sh = stale_scripts.parent / "stop-ensemble.sh"
        stop_sh.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        stop_sh.chmod(0o755)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(stale_scripts))
        run_id, out = await self._armed_call(live)
        assert _refusal_reason(out) == "preflight-argv-malformed", out
        assert "--f2-verified-closed" in out
        self._assert_nonce_intact(live, run_id)

    async def test_arm_preflight_passes_nonce_burns_after_checks(
        self, live_harness
    ) -> None:
        """Control: with healthy scripts + sane fields the preflight passes
        and the burn happens AFTER it (the full-pass behavior is intact —
        sibling control for the three refusal tests)."""
        live = live_harness
        run_id, out = await self._armed_call(live)
        assert "UPGRADE ARMED" in out, out
        data = uj.journal_read(live["install"])
        assert data["pending_actions"][run_id]["consumed_at"] is not None
        assert data["pending_op"]["nonce_consumed"] is True


# ── promote-db-preflight-validation T6 #2 — the arm-path class ──────────────
# (phase1-plan.md §TEST MATRIX pins (c)/(d)/(e)/(M2) arm-path halves + T6 #8.)
#
# EVERY node here OVERRIDES the `live_harness` default-pass stub — except the
# (α) ordering node, which by design wraps the STUB (it needs the arm to reach
# the burn; the plan records that single exception). The REAL verdict function
# is reached only through `_REAL_EVALUATE_DB_PREFLIGHT`, captured at import
# time — a capture inside a test body would capture the stub and silently
# no-op.
#
# PATCH TARGETS (patching the wrong one SILENTLY NO-OPS — plan cycle-2 F11):
#   * `journal_lock_acquire` is an ALIASED IMPORT in upgrade_tools
#     (`lock_acquire as journal_lock_acquire`) ⇒ patch `ut.journal_lock_acquire`,
#     never `uj.lock_acquire`;
#   * `consume_pending_action` is called as a MODULE ATTRIBUTE
#     (`uj.consume_pending_action(...)`) ⇒ patch `uj.consume_pending_action`;
#   * the verdict seam is a MODULE ATTRIBUTE (`udp.evaluate_db_preflight(...)`)
#     ⇒ patch `udp.evaluate_db_preflight`.


# B7 (round 2): an ADDED line carrying one of these tokens is off-list no
# matter what the allowlist says — the substring allowlist it replaces let a
# `journal_fail_loud` line through on a `journal_warn_loud` signature.
_FORBIDDEN_ADDED_TOKENS: tuple[str, ...] = ("journal_fail_loud",)

# The lane's base as a COMMIT (never a branch name): the sanctioned promote.sh
# change was made from this commit, so `base..HEAD -- promote.sh` is exactly
# the two sanctioned hunks (upstream touched promote.sh nowhere in between —
# measured: git log 2a734280b..4250b3849 -- scripts/upgrade/promote.sh is
# empty).  A legitimate future promote.sh change must re-pin BOTH constants.
_PROMOTE_SHELL_BASE = "2a734280b1867a138863760a51577856f2f0d99b"
# The EXACT sanctioned change: (sign, full line text) for every non-comment
# changed line of `git diff -U0 _PROMOTE_SHELL_BASE HEAD -- promote.sh`.
# RE-PINNED (round-4 W-9, documented): the two sanctioned `+` lines gained a
# trailing `|| true` after their `journal_warn_loud` call — the SAME two hunks
# for the SAME sanctioned purpose (plan §G1(ii)'s two RECORD-gate loudness
# hunks), NO new hunk (the two-hunk count vs the base is re-measured = 2).
# Why: under `set -e` an `|| { …; journal_warn_loud …; }` fallback whose LAST
# command is the helper EXITS (the helper returns non-zero by contract);
# harmless today (promote.sh is `set -u` only), fatal the moment `set -e`
# arrives.  The pin stays EXACT-FORM: these are the new exact lines.
_PROMOTE_SHELL_ALLOWED_LINES: tuple[tuple[str, str], ...] = (
    ('-', 'PREV_JSON="$(journal_read)"'),
    ('+', 'PREV_JSON="$(journal_read 2>/dev/null)" || { PREV_JSON=""; journal_warn_loud "promote 8b: the journal read FAILED — DEGRADED MODE (the in-ceremony rollback continues on the in-memory CAPTURED_PREVIOUS; the journal\'s intent is unavailable)" || true; }'),
    ('-', 'journal_quarantine "$VERSION"              || journal_fail_loud "rollback bookkeeping: quarantine $VERSION (it stays promotable — operator must quarantine manually or re-stage)"'),
    ('+', 'journal_quarantine "$VERSION"              || journal_warn_loud "rollback bookkeeping: quarantine $VERSION (it stays promotable — operator must quarantine manually or re-stage)" || true'),
)


def _shell_untouched_status(
    repo: Path,
    *,
    base_ref: str = "origin/latest",
    base_commit: str | None = None,
    paths: list[str] | None = None,
    allowed_commit_lines: tuple[tuple[str, str], ...] | None = None,
    max_allowed_hunks: int | None = None,
) -> tuple[str, str]:
    """``(status, detail)`` with status in ``{"clean", "dirty", "skip"}`` for
    the shell ``paths`` (default: promote.sh + lib.sh).

    BASE RULE: with ``base_commit`` (the lane's base as a COMMIT sha — B7
    round 2) the committed range is ``base_commit..HEAD`` and the pin RUNS on
    a DETACHED checkout (the canonical checkout is detached).  Without it the
    base is ``git merge-base HEAD <base_ref>`` and a DETACHED HEAD SKIPS
    (merge-base is undefined as a lane base there: a vacuous pass on an
    ancestor, a false red on a diverged checkout); a non-git export skips in
    both forms.  The helper never hardcodes a base — the caller owns it.  A
    skip is reported with its reason; a GUARD test must refuse it, not
    accept it.

    ``paths`` narrows the checked file set; the default is the historical
    pair.  It exists because the tear-proof lane's change set TOUCHES
    ``lib.sh`` BY DESIGN, so the lane-time pin covers the PROMOTE shell only
    — see ``test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks``.

    ``allowed_commit_lines`` (B7 round 2 — EXACT FORM, replacing the substring
    allowlist): the committed-range leg admits a changed line only when it
    is a COMMENT line (added OR removed — ``#`` after the sign) or its
    ``(sign, full line text)`` pair is in the allowlist — the sign AND the
    whole line must match, so a ``journal_fail_loud`` line can never satisfy
    a ``journal_warn_loud`` signature by sharing a message substring.
    Independently of the allowlist, an ADDED line carrying a token in
    ``_FORBIDDEN_ADDED_TOKENS`` is always off-list.  With
    ``max_allowed_hunks`` the diff may not exceed that hunk count (a third
    comment-only hunk is caught HERE — comment lines are exempt from the
    line check, not from the cap).  The UNCOMMITTED worktree leg stays
    byte-strict regardless.  With ``None`` (the default) the committed-range
    leg keeps the strict byte comparison.
    """

    shell_paths = (
        paths
        if paths is not None
        else [
            "scripts/upgrade/promote.sh",
            "scripts/upgrade/lib.sh",
        ]
    )

    def _run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )

    if _run("rev-parse", "--git-dir").returncode != 0:
        return "skip", "non-git export"
    if base_commit is not None:
        if _run("cat-file", "-e", f"{base_commit}^{{commit}}").returncode != 0:
            return (
                "skip",
                f"base commit {base_commit[:9]} is not present in this repository",
            )
        base = base_commit
    else:
        head = _run("rev-parse", "--abbrev-ref", "HEAD")
        if head.returncode != 0:
            return "skip", "non-git export"
        if head.stdout.decode().strip() == "HEAD":
            return "skip", "detached HEAD — merge-base is undefined as a lane base"
        mb = _run("merge-base", "HEAD", base_ref)
        if mb.returncode != 0 or not mb.stdout.decode().strip():
            return "skip", f"no merge-base with {base_ref}"
        base = mb.stdout.decode().strip()
    if allowed_commit_lines is None:
        if _run("diff", "--quiet", base, "HEAD", "--", *shell_paths).returncode != 0:
            return "dirty", f"committed range {base[:9]}..HEAD touches the shell"
    else:
        committed = _run("diff", base, "HEAD", "--", *shell_paths)
        if committed.returncode != 0:
            return "skip", f"git diff {base}..HEAD failed"
        changed: list[tuple[str, str]] = []
        hunks = 0
        for line in committed.stdout.decode(errors="replace").splitlines():
            if line.startswith("@@"):
                hunks += 1
                continue
            if line.startswith(("+++", "---")):
                continue
            if line.startswith(("+", "-")):
                changed.append((line[0], line[1:]))
        off_list: list[str] = []
        for sign, body in changed:
            is_comment = body.lstrip().startswith("#")
            sanctioned = (sign, body) in allowed_commit_lines
            forbidden = sign == "+" and any(
                tok in body for tok in _FORBIDDEN_ADDED_TOKENS
            )
            if forbidden or not (is_comment or sanctioned):
                off_list.append(f"{sign}{body}")
        if off_list:
            return (
                "dirty",
                f"committed range {base[:9]}..HEAD touches the shell OUTSIDE "
                f"the sanctioned lines ({len(off_list)} off-list lines; first: "
                f"{off_list[0][:160]!r})",
            )
        if max_allowed_hunks is not None and hunks > max_allowed_hunks:
            return (
                "dirty",
                f"committed range {base[:9]}..HEAD carries {hunks} hunks in the "
                f"shell (the sanctioned set is <= {max_allowed_hunks})",
            )
    if _run("diff", "--quiet", "HEAD", "--", *shell_paths).returncode != 0:
        return "dirty", "uncommitted edits touch the shell"
    return "clean", f"base={base[:9]}"


class TestArmPreflightDbPreflight:
    """The backup-artifact validation check in the arm path (Step 0b).

    The check sits AFTER the lock acquire and BEFORE the nonce burn; every
    refusal releases the lock, journals its row (except the torn path) and
    leaves the nonce unspent; the LOCK-RELEASE BELT makes every unexpected
    exit lock-free (`a check that exists to refuse loudly must NEVER be able
    to wedge the pipeline`).

    SEAM DISPOSITION PER NODE (the `live_harness` default-pass stub is the
    baseline the class must displace where the REAL verdict is under test):

    * REAL verdict via `_real_seam(...)` — every node that asserts a refusal,
      a real pass, or a pure constant: pre-lock, torn-journal, both dry-run
      nodes, (ζ), (η), both arm-refusal nodes, the PendingOp-capture node, the
      M2 live node, the non-live mode-gate node (on the demo `harness`, never
      stubbed), and the executor-boundary / shell-untouched / planted-edit
      pins. Each asserts
      `udp.evaluate_db_preflight is not _default_pass_verdict`.
    * DEFAULT STUB kept, deliberately — (α) ONLY, because the ordering claim
      needs the arm to reach the burn AND asserts the arm resolves the SAME
      seam attribute the tool uses, so wrapping the stub is what proves the
      patch target is live.
    * PURITY-ONLY NODES — the executor-boundary, shell-untouched and
      planted-edit pins are assertions on constants / a git diff; they never
      invoke the tool, so neither stub nor real verdict is reachable from them.
      They still perform the `_real_seam(...)` override (and assert it), so the
      class-wide "the default stub is displaced in every node" invariant holds
      literally, not just in spirit.
    * `test_existing_live_arm_path_suite_stays_green_under_default_pass` (T6
      #8) asserts the stub IS resolved in leg 1 — that IS its non-vacuity
      proof.
    """

    # ── seam helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _seam_is_default_stub() -> None:
        """The fixture's default-pass accommodation is installed."""
        assert udp.evaluate_db_preflight is _default_pass_verdict

    @staticmethod
    def _real_seam(monkeypatch: pytest.MonkeyPatch) -> None:
        """Point the seam at the REAL verdict function (import-time capture)."""
        monkeypatch.setattr(udp, "evaluate_db_preflight", _REAL_EVALUATE_DB_PREFLIGHT)
        assert udp.evaluate_db_preflight is not _default_pass_verdict
        assert udp.evaluate_db_preflight is _REAL_EVALUATE_DB_PREFLIGHT

    @staticmethod
    def _wire_engine(live, engine) -> None:  # noqa: ANN001
        """Give the tool's manager the real registry engine."""
        live["manager"].engine = engine

    @staticmethod
    def _wrap_sync(fn, tag: str, log: list):  # noqa: ANN001, ANN202
        def _recorder(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
            result = fn(*args, **kwargs)
            log.append(tag)
            return result

        return _recorder

    @staticmethod
    def _wrap_async(fn, tag: str, log: list):  # noqa: ANN001, ANN202
        async def _recorder(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
            result = await fn(*args, **kwargs)
            log.append(tag)
            return result

        return _recorder

    @staticmethod
    def _arm_ordering(monkeypatch: pytest.MonkeyPatch, log: list) -> None:
        """Install the three WRAPPING CALL-THROUGH recorders (plan F11)."""
        monkeypatch.setattr(
            ut, "journal_lock_acquire", TestArmPreflightDbPreflight._wrap_sync(
                ut.journal_lock_acquire, "lock", log
            )
        )
        monkeypatch.setattr(
            uj, "consume_pending_action", TestArmPreflightDbPreflight._wrap_sync(
                uj.consume_pending_action, "burn", log
            )
        )
        monkeypatch.setattr(
            udp, "evaluate_db_preflight", TestArmPreflightDbPreflight._wrap_async(
                udp.evaluate_db_preflight, "verdict", log
            )
        )

    @staticmethod
    def _history_events(install: Path) -> list[dict]:
        return [
            entry
            for entry in uj.journal_read(install).get("history", [])
            if isinstance(entry, dict) and str(entry.get("event", "")).startswith("db_preflight")
        ]

    def _refused_rows(self, install: Path) -> list[dict]:
        return [
            entry
            for entry in self._history_events(install)
            if entry.get("event") == "db_preflight_refused"
        ]

    # ── (α) the ORDERING pin ───────────────────────────────────────────────

    async def test_db_preflight_runs_after_lock_acquire_before_nonce_burn(
        self, live_harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(e)(3): ``["lock", "verdict", "burn"]`` — EXACTLY, in that order.

        Wrapping CALL-THROUGH recorders (each calls the real function, then
        appends its tag) so a recorder that never fired cannot pass. The
        sole node of this class that wraps the DEFAULT-PASS stub: it needs the
        arm to reach the burn (the plan records this single exception).

        Also asserts the HANDOFF invariant: the lock dir is STILL HELD after
        ``UPGRADE ARMED`` (the tool hands it to the executor at drain) — a bare
        ``finally: release`` in the belt is RED here.
        """
        live = live_harness
        self._seam_is_default_stub()
        log: list[str] = []
        self._arm_ordering(monkeypatch, log)

        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)

        assert log == ["lock", "verdict", "burn"], log
        assert "UPGRADE ARMED" in out, out
        assert (live["install"] / "releases" / "rollback.lock.d").is_dir(), (
            "the success path KEEPS the lock for the executor handoff — a bare "
            "`finally: release` belt would have removed it"
        )

    # ── (β) the pre-lock invariant (M4) ───────────────────────────────────

    async def test_pre_lock_refusal_writes_no_db_preflight_row(
        self, live_harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A refusal that fires BEFORE the lock acquire writes NO
        ``db_preflight_*`` row and never reaches the check.

        Source: the 3-factor gate (`user_confirmed=False` on live) — pre-lock by
        construction.
        """
        live = live_harness
        self._real_seam(monkeypatch)
        log: list[str] = []
        self._arm_ordering(monkeypatch, log)

        _, _nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        TestLiveThreeFactorGate._stamp_window(live, content=grouped)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "nonce": grouped}  # user_confirmed defaults False
        )

        assert _refusal_reason(out) == "user-confirmation-missing", out
        assert log == [], log
        assert self._history_events(live["install"]) == []
        assert uj.read_pending_op(live["install"]) is None
        assert not (live["install"] / "releases" / "rollback.lock.d").exists()

    # ── (γ) an arm-entry torn journal never reaches the check ──────────────

    async def test_arm_entry_torn_journal_refuses_journal_unavailable_pre_lock(
        self, live_harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An arm-entry torn journal is refused by the PRE-EXISTING
        ``journal-unavailable`` (pre-lock, nonce unspent) — the new check is
        never reached, so its ``journal-torn`` token stays RACE-WINDOW-ONLY.
        """
        live = live_harness
        self._real_seam(monkeypatch)
        log: list[str] = []
        self._arm_ordering(monkeypatch, log)

        _, _nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        TestLiveThreeFactorGate._stamp_window(live, content=grouped)

        torn = '{"current":'
        uj.journal_path(live["install"]).write_text(torn, encoding="utf-8")

        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )

        assert _refusal_reason(out) == "journal-unavailable", out
        assert log == [], log
        assert uj.journal_path(live["install"]).read_text(encoding="utf-8") == torn
        assert not (live["install"] / "releases" / "rollback.lock.d").exists()

    # ── (δ)/(F14) the dry-run legs ─────────────────────────────────────────

    async def test_live_dry_run_full_dump_refusal_leaves_journal_bytes_unchanged(
        self, live_harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(d)/(cycle-2 F3): a LIVE dry-run ``full-dump`` refusal is pre-lock,
        so it writes NO ``db_preflight_refused`` row and NO nonce — the journal
        BYTES are unchanged.
        """
        live = live_harness
        self._real_seam(monkeypatch)
        before = _journal_bytes(live["install"])

        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": True,
             "db_preflight": "full-dump"}
        )

        assert _refusal_reason(out) == "db-preflight-full-dump-unavailable", out
        assert _journal_bytes(live["install"]) == before
        assert uj.journal_read(live["install"]).get("pending_actions") == {}
        assert self._history_events(live["install"]) == []

    async def test_dry_run_plan_string_no_longer_claims_pg_dump_preflight(
        self, live_harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(F14): the dry-run PLAN line no longer claims a dump leg.

        Non-vacuous: the PLAN line itself must be present.
        """
        live = live_harness
        self._real_seam(monkeypatch)

        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": True}
        )

        assert "PLAN:" in out, out
        assert "pg_dump preflight" not in out, out
        assert "backup-artifact validation" in out, out

    async def test_dry_run_refuses_full_dump_before_nonce_mint(
        self, live_harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(d)/(M5): the SAME token fires at DRY-RUN time, BEFORE any nonce is
        minted — the human is never shown a green preflight for a request the
        arm will refuse."""
        live = live_harness
        self._real_seam(monkeypatch)

        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": True,
             "db_preflight": "full-dump"}
        )
        assert _refusal_reason(out) == "db-preflight-full-dump-unavailable", out
        assert "CONFIRMATION REQUIRED" not in out, out
        assert uj.journal_read(live["install"]).get("pending_actions") == {}

        unknown = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": True,
             "db_preflight": "snapshot"}
        )
        assert _refusal_reason(unknown) == "db-preflight-mode-unknown", unknown
        assert uj.journal_read(live["install"]).get("pending_actions") == {}

    # ── (d) the executor boundary + PendingOp capture ──────────────────────

    def test_db_preflight_opt_in_not_in_executor_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(d)(i)(ii) — the v1-transport REGRESSION GUARD: the WITHDRAWN
        ``ENSEMBLE_PROMOTE_DB_PREFLIGHT`` transport is absent from the allowlist
        and matches no prefix. It cannot fail for this plan; it exists so a
        resurrection trips it."""
        self._real_seam(monkeypatch)  # the class invariant (pure assertion)
        assert "ENSEMBLE_PROMOTE_DB_PREFLIGHT" not in uj.EXECUTOR_ENV_ALLOWLIST
        assert not any(
            "ENSEMBLE_PROMOTE_DB_PREFLIGHT".startswith(p)
            for p in uj.EXECUTOR_ENV_PREFIXES
        )

    def test_db_preflight_max_age_knob_not_in_executor_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(d)(iii) — the knob that DOES exist must never cross the executor
        boundary either (T0c shape)."""
        self._real_seam(monkeypatch)  # the class invariant (pure assertion)
        knob = "ENSEMBLE_PROMOTE_DB_PREFLIGHT_MAX_AGE_S"
        assert knob not in uj.EXECUTOR_ENV_ALLOWLIST
        assert not any(knob.startswith(p) for p in uj.EXECUTOR_ENV_PREFIXES)

    def test_db_preflight_opt_in_not_in_verified_arm_extras(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(d)(i-b) — the executor-boundary half that CAN fail: on a VERIFIED op
        the extras are identical with and without ``db_preflight``, for argv AND
        env, and the baseline is non-empty (``([], {}) == ([], {})`` would pass
        for an UNVERIFIED op — the non-vacuity guard)."""
        self._real_seam(monkeypatch)  # the class invariant (pure assertion)
        verified = uj.PendingOp(
            run_id="r-verified-1",
            kind="promote",
            env="live",
            target="1.2.3",
            nonce="abc",
            nonce_consumed=True,
            confirmed_by_human=True,
            confirmed_source="api:m-1",
        )
        assert uj.is_verified_arm(verified) is True, "fixture is not a verified op"

        base_argv, base_env = uj._verified_arm_extras(
            dataclasses.replace(verified, db_preflight=None)
        )
        with_mode_argv, with_mode_env = uj._verified_arm_extras(
            dataclasses.replace(verified, db_preflight="full-dump")
        )

        # Non-vacuity: the VERIFIED baseline is NOT the unverified ([], {}).
        assert base_argv == ["--f2-verified-closed"], base_argv
        assert set(base_env) >= {"ENSEMBLE_UPGRADE_LIVE", "F2_VERIFIED_NOTE"}, base_env
        # The opt-in changes nothing at the executor boundary.
        assert with_mode_argv == base_argv
        assert with_mode_env == base_env

    async def test_db_preflight_opt_in_captured_in_pending_op(
        self, live_harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """(d)(ii): the value is BOUND INTO the PendingOp and survives a
        write→read round trip (a hand-inserted dict key would be written and
        then silently dropped by ``from_json``).

        Runs through the REAL verdict against a REAL validating registry, so
        this node also proves the opt-in path is the real one (override of the
        default-pass stub asserted).
        """
        live = live_harness
        self._real_seam(monkeypatch)
        engine = build_registry_engine(tmp_path, tag="optin")
        insert_registry_row(engine)
        self._wire_engine(live, engine)

        run_id, _nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        TestLiveThreeFactorGate._stamp_window(
            live, source="api", msg_id="m-optin", content=grouped
        )
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped,
             "db_preflight": "validation-only"}
        )
        assert "UPGRADE ARMED" in out, out
        data = uj.journal_read(live["install"])
        assert data["pending_op"]["db_preflight"] == "validation-only"

        # The round trip through the dataclass serializer.
        op = uj.read_pending_op(live["install"])
        assert op is not None
        assert op.db_preflight == "validation-only"
        assert op.run_id == run_id

    # ── (ζ)/(η) the LOCK-RELEASE BELT ──────────────────────────────────────

    async def test_arm_db_preflight_unexpected_exception_refuses_registry_unavailable_releases_lock(
        self, live_harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(ζ) — ladder arm (4): an UNEXPECTED exception from the check FAILS
        CLOSED as ``db-preflight-registry-unavailable`` (never the tool's
        generic ``system_upgrade failed:`` escape), leaves the nonce unspent, no
        ``pending_op``, no marker, and the belt releases the lock.
        """
        live = live_harness

        async def _boom(*_args, **_kwargs):
            raise RuntimeError("injected")

        monkeypatch.setattr(udp, "evaluate_db_preflight", _boom)
        assert udp.evaluate_db_preflight is not _default_pass_verdict

        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)

        assert _refusal_reason(out) == "db-preflight-registry-unavailable", out
        assert "system_upgrade failed:" not in out, out
        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)
        refused = self._refused_rows(live["install"])
        assert refused, self._history_events(live["install"])
        assert "token=db-preflight-registry-unavailable" in refused[0]["detail"]
        assert "unexpected RuntimeError" in refused[0]["detail"]

    async def test_arm_db_preflight_cancelled_error_releases_lock_nonce_unspent(
        self, live_harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(η) — ladder arm (5): an ``asyncio.CancelledError`` from the check is
        NEVER swallowed (the house rider). It PROPAGATES, the belt releases the
        lock as it unwinds, and the token is readable from the best-effort
        ``db_preflight_refused`` row (there is no tool string to parse).
        """
        live = live_harness

        async def _cancel(*_args, **_kwargs):
            raise asyncio.CancelledError()

        monkeypatch.setattr(udp, "evaluate_db_preflight", _cancel)
        assert udp.evaluate_db_preflight is not _default_pass_verdict

        run_id, _nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        TestLiveThreeFactorGate._stamp_window(
            live, source="api", msg_id="m-cancel", content=grouped
        )
        with pytest.raises(asyncio.CancelledError):
            await live["tools"]["system_upgrade"].ainvoke(
                {"target_env": "live", "version": "1.2.3", "dry_run": False,
                 "user_confirmed": True, "nonce": grouped}
            )

        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)
        assert not (live["install"] / "releases" / "rollback.lock.d").exists()
        refused = self._refused_rows(live["install"])
        assert refused, self._history_events(live["install"])
        assert "token=db-preflight-registry-unavailable" in refused[0]["detail"]
        assert "interrupted" in refused[0]["detail"]

    # ── (c) the arm-path refusal nodes (REAL verdict, REAL registry) ───────

    async def test_arm_refuses_no_backup_releases_lock_and_rows(
        self, live_harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """(c): zero registry rows ⇒ ``db-preflight-no-backup`` through the REAL
        verdict against a REAL empty registry — lock released, nonce unspent, no
        ``pending_op``, and the journal-always row names the token."""
        live = live_harness
        self._real_seam(monkeypatch)
        self._wire_engine(live, build_registry_engine(tmp_path, tag="empty"))

        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)

        assert _refusal_reason(out) == "db-preflight-no-backup", out
        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)
        refused = self._refused_rows(live["install"])
        assert refused, self._history_events(live["install"])
        assert "token=db-preflight-no-backup" in refused[0]["detail"]
        assert uj.journal_read(live["install"])["db_preflight"] is None

    async def test_arm_refuses_registry_unavailable_releases_lock_and_rows(
        self, live_harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """(c): the relation ABSENT ⇒ ``db-preflight-registry-unavailable``
        through the REAL verdict — same lock/nonce/row invariants."""
        live = live_harness
        self._real_seam(monkeypatch)
        self._wire_engine(
            live, build_registry_engine(tmp_path, table=False, view=False, tag="absent")
        )

        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)

        assert _refusal_reason(out) == "db-preflight-registry-unavailable", out
        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)
        refused = self._refused_rows(live["install"])
        assert refused, self._history_events(live["install"])
        assert "token=db-preflight-registry-unavailable" in refused[0]["detail"]
        # The CAUSE is named but driver-specific: PostgreSQL reports 42P01
        # ("relation absent"); SQLite reports a bare "no such table", which the
        # classifier maps to the connection-failure arm. Both are the SAME
        # token; the free text is what differs (never asserted as the PG
        # wording here — that assertion belongs to the hermetic module's shape
        # check, which does not depend on the driver's SQLSTATE).
        assert " reason=db-preflight-registry-unavailable " in refused[0]["detail"]

    # ── (F1) arm-path MODE gate (real coverage hole) ────────────────────────

    async def test_arm_refuses_full_dump_under_lock_releases_lock(
        self, live_harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """F1 — REAL COVERAGE HOLE: the ARM-PATH mode gate has a node.

        An ARMED call with ``db_preflight='full-dump'`` is refused by the mode
        gate, which is the FIRST action inside ``evaluate_db_preflight`` (before
        the env gate and before any registry read), so NO registry row is needed
        and the mock engine is never touched. The mode gate fires in EVERY
        environment, so it refuses here regardless of env.

        Asserts: refusal reason, nonce intact (consumed_at None, pending_op
        None, rollback.lock.d ABSENT, markers empty), a ``db_preflight_refused``
        history row carrying the token, and no D3 record.
        """
        live = live_harness
        self._real_seam(monkeypatch)

        run_id, _nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        TestLiveThreeFactorGate._stamp_window(
            live, source="api", msg_id="m-full-dump-arm", content=grouped
        )
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped,
             "db_preflight": "full-dump"}
        )

        assert _refusal_reason(out) == "db-preflight-full-dump-unavailable", out
        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)
        refused = self._refused_rows(live["install"])
        assert refused, self._history_events(live["install"])
        assert "token=db-preflight-full-dump-unavailable" in refused[0]["detail"]
        assert uj.journal_read(live["install"])["db_preflight"] is None

    # ── (F5) matrix (b)(3) arm-path clause (integrity flip) ───────────────

    async def test_arm_refuses_broken_newest_releases_lock_and_rows(
        self, live_harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """F5 — matrix (b)(3) requires the integrity-flip refusal to append
        ``db_preflight_refused`` on the ARM path. A real registry row with
        ``integrity_ok`` false, driven through the REAL verdict on the ARM
        path, refuses ``db-preflight-artifact-broken``; the artifact is NAMED
        in the refusal text; nonce intact, lock released, ``db_preflight_refused``
        row present, and the ``db_preflight`` record is NOT mutated to
        ``skipped`` (absent/None — a refusal writes no D3 record).
        """
        live = live_harness
        self._real_seam(monkeypatch)
        engine = build_registry_engine(tmp_path, tag="broken")
        insert_registry_row(engine, integrity_ok=False)
        self._wire_engine(live, engine)

        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)

        assert _refusal_reason(out) == "db-preflight-artifact-broken", out
        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)
        refused = self._refused_rows(live["install"])
        assert refused, self._history_events(live["install"])
        assert "token=db-preflight-artifact-broken" in refused[0]["detail"]
        assert _ARTIFACT_NEWEST in refused[0]["detail"]
        assert uj.journal_read(live["install"])["db_preflight"] is None

    # ── (M2) the environment matrix ────────────────────────────────────────

    async def test_db_preflight_skipped_when_not_live(
        self, harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(M2): on a NON-live env the registry validation is SKIPPED entirely
        (no DB read, no refusal, no ``db_preflight_*`` row, no record write) and
        the armed output says so EXPLICITLY — never a silent pass.

        The manager's engine stays the MagicMock: any DB read would refuse, so a
        green arm IS the proof that no read happened.
        """
        tools, markers, install = harness
        assert udp.evaluate_db_preflight is not _default_pass_verdict

        out = await _arm_demo_promote(tools)

        assert "UPGRADE ARMED" in out, out
        # L6 pin: the env-skip verdict is SKIPPED-BY-ENV (built from
        # udp.VERDICT_SKIPPED_BY_ENV), NOT the bare SKIPPED that the
        # identity-unchanged skip prints — the two must be distinguishable.
        assert (
            "db-preflight: "
            f"{udp.VERDICT_SKIPPED_BY_ENV.upper()} (self_env=demo)" in out
        ), out
        assert "db-preflight: SKIPPED (" not in out, out
        assert self._history_events(install) == []
        assert uj.journal_read(install)["db_preflight"] is None
        assert markers and markers[-1]["kind"] == "promote"

    async def test_mode_gate_fires_in_a_non_live_environment(
        self, harness
    ) -> None:
        """(M2)/(d) — the MODE gate PRECEDES the environment gate (T1 #8a;
        N-5): a ``full-dump`` / unrecognised mode requested on a NON-live
        environment is REFUSED by the mode gate — the non-live skip never
        swallows a mode refusal into a green arm.

        The demo ``harness`` is never stubbed, so the arm runs the REAL
        verdict, whose FIRST action is the mode gate: the mock engine is
        never touched and the registry is never read. Asserts per mode: the
        refusal reason (never ``UPGRADE ARMED``, never a SKIPPED line), no
        execution scheduled, the lock released, a ``db_preflight_refused``
        history row carrying the token (the arm-path site writes it under the
        held lock in EVERY environment), and no D3 record.

        MUTATION PROOF (measured in-lane): moving the environment gate ahead
        of the mode gate inside ``evaluate_db_preflight`` turns the
        ``full-dump`` call into a green ``UPGRADE ARMED`` with a ``SKIPPED
        (self_env=demo)`` line — this node goes RED at its first assertion
        — and before it existed no other node in either test module caught
        that reorder (the mutant survived all 45).
        """
        tools, markers, install = harness
        assert udp.evaluate_db_preflight is not _default_pass_verdict

        expected = (
            ("full-dump", udp.TOK_FULL_DUMP_UNAVAILABLE),
            ("snapshot", udp.TOK_MODE_UNKNOWN),
        )
        for mode, token in expected:
            out = await tools["system_upgrade"].ainvoke(
                {"target_env": "demo", "version": "1.2.3", "dry_run": False,
                 "db_preflight": mode}
            )
            assert "UPGRADE ARMED" not in out, out
            assert "db-preflight: SKIPPED" not in out, out
            assert _refusal_reason(out) == token, out

        assert markers == [], "a mode refusal must not schedule an execution"
        assert not (install / "releases" / "rollback.lock.d").exists()
        refused = self._history_events(install)
        assert [entry["event"] for entry in refused] == [
            "db_preflight_refused",
            "db_preflight_refused",
        ], refused
        assert f"token={udp.TOK_FULL_DUMP_UNAVAILABLE}" in refused[0]["detail"]
        assert f"token={udp.TOK_MODE_UNKNOWN}" in refused[1]["detail"]
        assert uj.journal_read(install)["db_preflight"] is None

    # ── (M2, lock-release order) the refusal append rides UNDER the lock ──

    async def test_arm_refusal_journals_under_lock_belt_is_sole_release(
        self, harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """M2 (lock-release order): every journal append a REFUSED arm makes
        — the explicit ``db_preflight_refused`` row AND the ``refusal`` row
        written by ``_refusal`` → ``_journal_refusal_event`` — is observed
        WHILE THE LOCK IS STILL HELD; the ``finally`` belt is the SINGLE
        release point (no arm releases early).

        Why this is the safe order: ``journal_history_append`` is an
        unlocked read-modify-write of ``state.json`` that never acquires the
        lock itself (caller discipline serializes it), so the held lock is
        the ONLY thing standing between the append and a concurrent
        holder's RMW. The ``pipeline-busy`` carve-out in
        ``_journal_refusal_event`` keys on the REASON TOKEN, never on the
        lock, so holding the lock cannot suppress the row.

        NON-LIVE on purpose (the demo ``harness``): on live
        ``_journal_refusal_event`` returns at the live carve-out BEFORE any
        append, so a live harness could never observe the ``refusal`` row
        and this ordering would be untestable (vacuous) there. The
        ``full-dump`` mode gate drives the REAL verdict to REFUSED on demo.

        PATCH-TARGET: ``journal_lock_release`` is an ALIASED import bound in
        the ``ut`` namespace — patching ``uj.lock_release`` is a silent
        no-op. Both append sites resolve ``uj.journal_history_append`` as a
        module attribute at call time, so patching ``uj`` captures both.

        Non-vacuous (red on the pre-fix order): with an explicit
        ``journal_lock_release`` before ``return _refusal(...)``, the log is
        ``[append:db_preflight_refused, release, append:refusal, release]``
        — two releases, and a release PRECEDES the refusal append — so the
        single-release and last-entry assertions both fail.
        """
        tools, _markers, install = harness
        assert udp.evaluate_db_preflight is not _default_pass_verdict
        log: list[str] = []
        monkeypatch.setattr(
            ut, "journal_lock_release",
            self._wrap_sync(ut.journal_lock_release, "release", log),
        )
        real_append = uj.journal_history_append

        def _recording_append(install_dir, event, detail):  # noqa: ANN001, ANN202
            result = real_append(install_dir, event, detail)
            log.append(f"append:{event}")
            return result

        monkeypatch.setattr(uj, "journal_history_append", _recording_append)

        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False,
             "db_preflight": "full-dump"}
        )

        assert _refusal_reason(out) == udp.TOK_FULL_DUMP_UNAVAILABLE, out
        # Both rows DID append (non-live) — the ordering claim below is about
        # real events, not an early-returned carve-out.
        assert "append:db_preflight_refused" in log, log
        assert "append:refusal" in log, log
        # The belt is the SINGLE release and it is LAST: no append — the
        # explicit row or the ``refusal`` row — ran after the lock was gone.
        assert log.count("release") == 1, log
        assert log[-1] == "release", log
        # …and the lock really is gone afterwards (no wedge).
        assert not (install / "releases" / "rollback.lock.d").exists()

    async def test_db_preflight_runs_when_live(
        self, live_harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """(M2): on LIVE the validation RUNS — a real registry row validates, the
        ``db_preflight_validated`` row is written and the D3 record lands."""
        live = live_harness
        self._real_seam(monkeypatch)
        engine = build_registry_engine(tmp_path, tag="valid")
        insert_registry_row(engine)
        self._wire_engine(live, engine)

        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)

        assert "UPGRADE ARMED" in out, out
        assert "db-preflight: VALIDATED" in out, out
        assert (live["install"] / "releases" / "rollback.lock.d").is_dir()
        events = self._history_events(live["install"])
        assert [e["event"] for e in events].count("db_preflight_validated") == 1, events
        record = uj.journal_read(live["install"])["db_preflight"]
        assert record["verdict"] == "validated"
        assert record["artifact"].endswith(".pgdump.zst")

    # ── (e) the shell-untouched pin + its mutation proof ───────────────────

    def test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(e)(1): the PROMOTE shell's change is CONFINED to the two
        sanctioned hunks — measured against the lane's base COMMIT, so the
        pin RUNS in the canonical (detached) checkout.

        WHAT IT PERMITS, and why: plan §G1(ii) admits exactly TWO promote.sh
        hunks — (1) the UNCHECKED journal read degrading (``journal_read`` →
        ``journal_read 2>/dev/null`` + the non-exiting ``journal_warn_loud
        "promote 8b:…"``) and (2) the quarantine bookkeeping
        ``journal_fail_loud`` → ``journal_warn_loud`` swap.  Both are
        RECORD-gate loudness changes: a failed journal read, or a failed
        quarantine write after the repoint landed, must not abort the
        promote.  Every OTHER changed line is off-list — an edited or NEW
        ``journal_fail_loud`` (never admitted, allowlist or not), a
        gate/flip/soak/F2 line, ANYTHING else; comment lines (added OR
        removed) are exempt; the diff may carry at most TWO hunks.

        HOW: ``_shell_untouched_status(REPO_ROOT, paths=[promote.sh],
        base_commit=_PROMOTE_SHELL_BASE, allowed_commit_lines=…,
        max_allowed_hunks=2)``.  The base is the COMMIT the sanctioned change
        was made from, not a branch name: a commit sha is defined on a
        DETACHED checkout (the canonical checkout IS detached), so the pin
        runs there; the old branch-name form SKIPPED there — a skipped guard
        is not a guard.  A skip for ANY remaining reason (non-git export,
        base object missing) is a FAIL here, never a silent pass.  A
        legitimate future promote.sh change must re-pin both constants.
        """
        self._real_seam(monkeypatch)  # the class invariant (pure assertion)
        status, detail = _shell_untouched_status(
            REPO_ROOT,
            paths=["scripts/upgrade/promote.sh"],
            base_commit=_PROMOTE_SHELL_BASE,
            allowed_commit_lines=_PROMOTE_SHELL_ALLOWED_LINES,
            max_allowed_hunks=2,
        )
        if status == "skip":
            pytest.fail(
                "the promote-shell pin did NOT run — a skipped guard is not a "
                f"guard (B7 round 2): {detail}"
            )
        assert status == "clean", detail

    def test_shell_untouched_pin_detects_a_planted_edit(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(e)(1) MUTATION PROOF: the same helper reports ``dirty`` for a
        COMMITTED edit, ``dirty`` for an UNCOMMITTED edit, ``clean`` for an
        untouched tree and ``skip`` on a detached HEAD — so the pin above cannot
        pass vacuously."""
        self._real_seam(monkeypatch)  # the class invariant (pure assertion)
        repo = tmp_path / "shell-pin-repo"
        (repo / "scripts" / "upgrade").mkdir(parents=True)

        def _git(*args: str) -> str:
            r = subprocess.run(
                ["git", "-C", str(repo), *args],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            )
            assert r.returncode == 0, (args, r.stderr.decode()[:300])
            return r.stdout.decode().strip()

        _git("init", "-q")
        _git("config", "user.email", "t@t")
        _git("config", "user.name", "t")
        for rel in ("promote.sh", "lib.sh"):
            (repo / "scripts" / "upgrade" / rel).write_text(
                "#!/usr/bin/env bash\n# base\n", encoding="utf-8"
            )
        _git("add", "-A")
        _git("commit", "-q", "-m", "base")
        _git("branch", "main")
        _git("checkout", "-q", "-b", "feature/x")

        # Untouched feature branch ⇒ clean.
        assert _shell_untouched_status(repo, base_ref="main")[0] == "clean"

        # An UNCOMMITTED edit ⇒ dirty (the worktree leg).
        lib = repo / "scripts" / "upgrade" / "lib.sh"
        lib.write_text("#!/usr/bin/env bash\n# planted (uncommitted)\n", encoding="utf-8")
        status, detail = _shell_untouched_status(repo, base_ref="main")
        assert status == "dirty", detail
        assert "uncommitted" in detail, detail

        # The SAME edit COMMITTED ⇒ dirty on the committed range, clean worktree.
        _git("add", "-A")
        _git("commit", "-q", "-m", "planted edit")
        status, detail = _shell_untouched_status(repo, base_ref="main")
        assert status == "dirty", detail
        assert "committed range" in detail, detail

        # A detached checkout ⇒ skip (a merge-base there is not a lane base).
        _git("checkout", "-q", "--detach", "HEAD")
        status, detail = _shell_untouched_status(repo, base_ref="main")
        assert status == "skip", detail
        assert "detached" in detail, detail

    def test_shell_pin_allowlist_legs(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """(e)(2) ALLOWLIST MUTATION LEGS (B7 round 2) — each on a THROWAWAY
        scratch git repo under tmp_path, never the worktree.  The base file
        carries the two ORIGINAL sanctioned lines (spaced so the sanctioned
        change stays TWO hunks); ``feature/x`` applies the sanctioned change
        and then ONE planted shape.  The helper is driven with the lane's real
        ``_PROMOTE_SHELL_ALLOWED_LINES`` and ``max_allowed_hunks=2``.

          control   the sanctioned change alone                  ⇒ clean
          (i-a)     + a THIRD code hunk (``exit 78``)            ⇒ dirty, off-list
          (i-b)     + a THIRD comment-only hunk                  ⇒ dirty, the HUNK CAP
          (ii)      + an ADDED ``journal_fail_loud`` line quoting the sanctioned
                      message text (the substring hole)          ⇒ dirty
          (iii)     + a REMOVED non-comment line, no signature   ⇒ dirty
          (iv)      + a REMOVED comment line                     ⇒ clean (B7(c))

        Pre-fix (substring allowlist, added-comment-only exemption) legs
        (ii) and (iv) returned the WRONG verdict — the hole and the
        rule/code mismatch; (i-a)/(i-b)/(iii) were simply uncovered.
        """
        self._real_seam(monkeypatch)  # the class invariant (pure assertion)
        removed = [b for s, b in _PROMOTE_SHELL_ALLOWED_LINES if s == "-"]
        added = [b for s, b in _PROMOTE_SHELL_ALLOWED_LINES if s == "+"]
        assert len(removed) == len(added) == 2
        fillers = "".join(f"# filler {i}\n" for i in range(8))
        base_text = (
            "#!/usr/bin/env bash\n# base\n" + removed[0] + "\n" + fillers
            + removed[1] + "\n" + fillers + "exit 0\n"
        )
        sanctioned = base_text.replace(removed[0], added[0]).replace(
            removed[1], added[1]
        )

        def _git(repo: Path, *args: str) -> str:
            r = subprocess.run(
                ["git", "-C", str(repo), *args],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            )
            assert r.returncode == 0, (args, r.stderr.decode()[:300])
            return r.stdout.decode().strip()

        def _verdict(name: str, feature_text: str) -> tuple[str, str]:
            repo = tmp_path / name
            (repo / "scripts" / "upgrade").mkdir(parents=True)
            _git(repo, "init", "-q")
            _git(repo, "config", "user.email", "t@t")
            _git(repo, "config", "user.name", "t")
            (repo / "scripts" / "upgrade" / "promote.sh").write_text(base_text, encoding="utf-8")
            (repo / "scripts" / "upgrade" / "lib.sh").write_text(
                "#!/usr/bin/env bash\n# base\n", encoding="utf-8"
            )
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", "base")
            _git(repo, "branch", "main")
            _git(repo, "checkout", "-q", "-b", "feature/x")
            (repo / "scripts" / "upgrade" / "promote.sh").write_text(feature_text, encoding="utf-8")
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", "feature")
            return _shell_untouched_status(
                repo,
                base_commit=_git(repo, "rev-parse", "main"),
                paths=["scripts/upgrade/promote.sh"],
                allowed_commit_lines=_PROMOTE_SHELL_ALLOWED_LINES,
                max_allowed_hunks=2,
            )

        status, detail = _verdict("allow-control", sanctioned)
        assert status == "clean", detail

        status, detail = _verdict("allow-third-code-hunk", sanctioned + "exit 78\n")
        assert status == "dirty" and "off-list" in detail, detail

        status, detail = _verdict("allow-third-comment-hunk", sanctioned + "# extra commentary\n")
        assert status == "dirty" and "hunks" in detail, detail

        planted = (
            'journal_quarantine "$VERSION" || journal_fail_loud '
            '"rollback bookkeeping: quarantine $VERSION (PLANTED)"'
        )
        status, detail = _verdict(
            "allow-substring-hole", sanctioned.replace(added[1], added[1] + "\n" + planted)
        )
        assert status == "dirty" and "journal_fail_loud" in detail, detail

        status, detail = _verdict("allow-removed-code-line", sanctioned.replace("exit 0\n", ""))
        assert status == "dirty" and "off-list" in detail, detail

        status, detail = _verdict("allow-removed-comment-line", sanctioned.replace("# base\n", ""))
        assert status == "clean", detail

    # ── T6 #8 — the Success-Criterion-#13 proof node ───────────────────────

    async def test_existing_live_arm_path_suite_stays_green_under_default_pass(
        self, live_harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """T6 #8 — THREE legs in ONE node.

        (1) NON-VACUITY: the seam attribute the tool resolves at call time IS
            the default-pass accommodation.
        (2) GREEN: the canonical PRE-EXISTING armed call still reaches
            ``UPGRADE ARMED``, burns the nonce, writes ``pending_op`` — and KEEPS
            the lock (that is why leg 3 needs the inter-leg unwind).
        (3) RED: with the REAL verdict function on the same mock manager the arm
            REFUSES ``db-preflight-*`` and the nonce stays unspent.

        The inter-leg unwind mirrors ``test_replay_after_consume_refused``
        (commit row → ``clear_pending_op`` → ``lock_release``); without it leg 3
        would hit the PRE-LOCK ``pipeline-busy`` refusal and prove nothing. The
        unwound state is asserted immediately so a no-op unwind fails LOUDLY
        here instead of misreading as ``pipeline-busy``.
        """
        live = live_harness
        install = live["install"]

        # ── leg 1: non-vacuity ──
        assert udp.evaluate_db_preflight is _default_pass_verdict

        # ── leg 2: GREEN on the pre-existing armed call ──
        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)
        assert "UPGRADE ARMED" in out, out
        data = uj.journal_read(install)
        assert data["pending_actions"][run_id]["consumed_at"] is not None
        assert data["pending_op"]["nonce_consumed"] is True
        assert (install / "releases" / "rollback.lock.d").is_dir(), (
            "the armed success path keeps the lock for the executor handoff"
        )
        markers_after_leg2 = len(live["markers"])

        # ── the inter-leg unwind (the house precedent) ──
        uj.journal_history_append(install, "commit", f"run {run_id} committed")
        uj.clear_pending_op(install)
        uj.lock_release(install)
        assert not (install / "releases" / "rollback.lock.d").exists(), (
            "the unwind must be REAL — a no-op here would surface as a "
            "pipeline-busy misread in leg 3"
        )
        assert uj.read_pending_op(install) is None

        # ── leg 3: RED with the REAL verdict against the mock engine ──
        run_id2, _nonce2, grouped2 = await TestLiveThreeFactorGate._mint_nonce(live)
        TestLiveThreeFactorGate._stamp_window(
            live, source="api", msg_id="m-preflight-red", content=grouped2
        )
        monkeypatch.setattr(udp, "evaluate_db_preflight", _REAL_EVALUATE_DB_PREFLIGHT)
        assert udp.evaluate_db_preflight is _REAL_EVALUATE_DB_PREFLIGHT

        red_out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped2}
        )

        reason = _refusal_reason(red_out)
        assert reason is not None and reason.startswith("db-preflight-"), red_out
        after = uj.journal_read(install)
        assert after["pending_actions"][run_id2]["consumed_at"] is None, (
            "the real verdict must not burn the nonce"
        )
        assert after["pending_op"] is None
        assert not (install / "releases" / "rollback.lock.d").exists()
        assert len(live["markers"]) == markers_after_leg2, (
            "a refused arm must not schedule an execution"
        )


def test_full_doc_args_block_names_db_preflight() -> None:
    """T5 #2 acceptance (note B1): ``tool_help`` renders the ``_full_doc_``
    ``Args:`` block, so the new parameter MUST be documented THERE — not merely
    in the kebab-token list.

    The ``Args:`` block is LOCATED (``Args:`` .. ``LIVE 3-factor gate``) and
    the underscore form is asserted inside that slice: the kebab token list
    never carries ``db_preflight:``, so the slice is what proves placement.
    """
    full_doc = None
    manager = _base_manager()
    for tool in create_upgrade_tools(manager, INSTANCE_ID, agent_id="ari"):
        if getattr(tool, "name", None) == "system_upgrade":
            full_doc = getattr(tool, "_full_doc_", None)
    if not isinstance(full_doc, str) or "Args:" not in full_doc:
        # The Tool wrapper does not re-export ``_full_doc_`` in every build —
        # fall back to the source text so the pin never passes vacuously by
        # silently finding nothing.
        source = (REPO_ROOT / "daemon" / "tools" / "upgrade_tools.py").read_text(
            encoding="utf-8"
        )
        marker = 'system_upgrade._full_doc_ = """\\'
        start = source.index(marker)
        end = source.index('"""', start + len(marker))
        full_doc = source[start + len(marker): end]

    args_start = full_doc.index("Args:")
    args_end = full_doc.index("LIVE 3-factor gate")
    assert args_end > args_start, "the Args: block must precede the LIVE gate block"
    args_block = full_doc[args_start:args_end]

    assert "db_preflight:" in args_block, args_block[-800:]
    assert "full-dump" in args_block, args_block[-800:]
    # Modes are documented as REFUSALS, never as capabilities.
    assert "db-preflight-full-dump-unavailable" in args_block, args_block[-800:]
    assert "db-preflight-mode-unknown" in args_block, args_block[-800:]
    # The executor boundary is stated, so an operator cannot believe the value
    # rides the shell lane.
    assert "never crosses the executor boundary" in args_block, args_block[-800:]
    # RACE-WINDOW-ONLY is stated for the torn token (plan T5 #2 / cycle-2 F2).
    assert "RACE-WINDOW-ONLY" in full_doc
    # No kubectl literal may enter a daemon string (F12-i).
    assert "kubectl" not in full_doc


# ── v0.29.16 promote-halt class (2026-11-11) — Check 1b, the stop-script
# ── sibling: the layout gap that let the missing sibling sail through arming
# ── and abort mid-promote rc=127 ────────────────────────────────────────────


class TestArmPreflightStopScriptSibling:
    """Check 1b — the stop-script sibling. The promote stop step resolves its
    stop script as the SIBLING ONE LEVEL UP of the resolved scripts dir (lib.sh
    ``stop_via_stop_script``: ``$(dirname ...)/../stop-ensemble.sh``); a
    scripts tree whose parent lacks the sibling used to sail through arming
    and abort MID-PROMOTE (bash: No such file or directory → rc=127 → B4
    abort — the 2026-11-11 v0.29.16 live promote halt). The preflight refuses
    BEFORE the nonce burn, naming the expected path + the canonical repo
    source. The EXECUTABLE requirement is conservative hardening — every
    consumer invokes ``bash stop-ensemble.sh`` and lib.sh itself tests only
    ``-f``, so exec is not a runtime need (the MISSING sibling is what kills
    the run). NON-VACUITY: disabling the CHECK turns the two refusal legs RED
    (the no-check mutant); disabling the RESOLVE (raw override returned)
    turns the two W5 override pins RED (relative/tilde spellings named
    un-resolved); this class is the pin that kills both."""

    @staticmethod
    def _scripts_tree(tmp_path: Path, *, name: str = "ops-scripts") -> Path:
        """A synthetic scripts dir that passes Checks 1-3 (lib.sh present;
        promote.sh carrying the ``--f2-verified-closed`` case) — everything
        EXCEPT the stop sibling, which each leg arranges itself. Non-git +
        stamp-less → Check 4's provenance branch WARNS only (never refuses),
        so the pass leg arms. ``name`` lets the W5 override pins spell
        relative/tilde overrides against a distinctive dir."""
        d = tmp_path / name / "upgrade"
        d.mkdir(parents=True)
        (d / "lib.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        (d / "promote.sh").write_text(
            "#!/usr/bin/env bash\n"
            "# fixture: promote.sh WITH the verified-arm flag case\n"
            'case "$arg" in\n'
            "    --f2-verified-closed) ;;\n"
            '    demo|live|sandbox) TARGET_ARG="$arg" ;;\n'
            "esac\n",
            encoding="utf-8",
        )
        return d

    @staticmethod
    def _expected_sibling(scripts: Path) -> Path:
        """The exact path the promote stop step resolves (and the gate
        requires): the sibling one level up of the scripts dir."""
        return scripts.parent / "stop-ensemble.sh"

    async def test_refuses_missing_sibling_names_expected_path(
        self, live_harness, tmp_path: Path, monkeypatch
    ) -> None:
        """(a) sibling ABSENT → refuse ``preflight-stop-script-missing``
        naming the exact expected path AND the canonical repo source; the
        nonce is NOT burned and the lock is released."""
        live = live_harness
        scripts = self._scripts_tree(tmp_path)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(scripts))
        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)
        assert _refusal_reason(out) == "preflight-stop-script-missing", out
        assert str(self._expected_sibling(scripts)) in out, (
            f"the refusal must name the exact expected path: {out}"
        )
        assert "scripts/stop-ensemble.sh" in out, (
            f"the refusal must name the canonical repo source: {out}"
        )
        assert "sibling" in out and "stop-ensemble.sh" in out, (
            "the refusal must name the SIBLING resolution leg (W4: the old "
            f"$(pwd)/scripts fallback is deleted — sibling-only world): {out}"
        )
        assert "watchdog-watcher.sh" in out, (
            "the refusal must say why the fallback misses in install "
            f"layouts: {out}"
        )
        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)

    async def test_passes_present_executable_sibling_arms(
        self, live_harness, tmp_path: Path, monkeypatch
    ) -> None:
        """(b) sibling PRESENT + EXECUTABLE → the preflight passes and the
        arm proceeds (nonce burned AFTER the checks — the full-pass behavior
        is intact under the new gate)."""
        live = live_harness
        scripts = self._scripts_tree(tmp_path)
        sibling = self._expected_sibling(scripts)
        sibling.write_text(
            "#!/usr/bin/env bash\n# fixture stop-ensemble.sh (never executed)\n",
            encoding="utf-8",
        )
        sibling.chmod(0o755)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(scripts))
        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)
        assert "UPGRADE ARMED" in out, out
        data = uj.journal_read(live["install"])
        assert data["pending_actions"][run_id]["consumed_at"] is not None
        assert data["pending_op"]["nonce_consumed"] is True
        assert live["markers"], (
            "a passing preflight must reach the executor marker (the arm "
            "really happened)"
        )

    async def test_refuses_unexecutable_sibling(
        self, live_harness, tmp_path: Path, monkeypatch
    ) -> None:
        """(c) sibling PRESENT but NOT EXECUTABLE (chmod 644) → refuse —
        conservative hardening, NOT a runtime requirement: every consumer
        invokes ``bash stop-ensemble.sh`` (lib.sh stop_via_stop_script,
        deploy.sh, Makefile) and lib.sh itself tests only ``-f``; the gate
        holds the sibling to a launcher-grade contract."""
        live = live_harness
        scripts = self._scripts_tree(tmp_path)
        sibling = self._expected_sibling(scripts)
        sibling.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        sibling.chmod(0o644)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(scripts))
        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)
        assert _refusal_reason(out) == "preflight-stop-script-missing", out
        assert str(self._expected_sibling(scripts)) in out, (
            f"the refusal must name the exact expected path: {out}"
        )
        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)

    async def test_refusal_resolves_relative_override_before_deciding(
        self, live_harness, tmp_path: Path, monkeypatch
    ) -> None:
        """W5 — a RELATIVE ``ENSEMBLE_UPGRADE_SCRIPTS_DIR`` override is
        resolved to ABSOLUTE before the gate decides: the refusal names the
        daemon-CWD-independent absolute sibling path (the executor runs with
        ``cwd=install_dir`` — upgrade_journal Popen — so a daemon-CWD-relative
        scripts dir would diverge between the gate's decision, the arm
        marker, and the payload's own resolution). Mutant-kill: a resolver
        that returns the RAW override names a relative path here → RED."""
        live = live_harness
        scripts = self._scripts_tree(tmp_path, name="rel-scripts")
        monkeypatch.chdir(tmp_path)  # the daemon CWD the relative pin reads against
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", "./rel-scripts/upgrade")
        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)
        assert _refusal_reason(out) == "preflight-stop-script-missing", out
        assert str(self._expected_sibling(scripts)) in out, (
            f"the refusal must name the RESOLVED ABSOLUTE sibling path: {out}"
        )
        assert "rel-scripts/stop-ensemble.sh" not in out.replace(
            str(self._expected_sibling(scripts)), ""
        ), f"the refusal must NOT name a daemon-CWD-relative path: {out}"
        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)

    async def test_refusal_resolves_tilde_override_before_deciding(
        self, live_harness, tmp_path: Path, monkeypatch
    ) -> None:
        """W5 — an UNEXPANDED ``~/...`` override is expanduser().resolve()d
        before the gate decides: the refusal names the absolute path under
        the daemon's HOME, never the literal ``~/...`` spelling."""
        live = live_harness
        scripts = self._scripts_tree(tmp_path, name="home-scripts")
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
        monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", "~/home-scripts/upgrade")
        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)
        assert _refusal_reason(out) == "preflight-stop-script-missing", out
        assert str(self._expected_sibling(scripts)) in out, (
            f"the refusal must name the RESOLVED ABSOLUTE sibling path: {out}"
        )
        assert "~/home-scripts" not in out, (
            f"the refusal must NOT carry the unexpanded tilde path: {out}"
        )
        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)

    async def test_resolution_runtime_error_refuses_cleanly(
        self, live_harness, tmp_path: Path, monkeypatch
    ) -> None:
        """Tidier #2 — a RESOLUTION error is a CLEAN refusal, never the
        generic "system_upgrade failed:" escape. The trigger is REAL (not a
        monkeypatched resolver): an unexpandable ``~`` — HOME unset and the
        pwd lookup failing — makes ``expanduser()`` raise RuntimeError
        (py3.13+). The arm refuses with the dedicated token, the nonce is
        NOT burned, and no pipeline lock is left behind."""
        live = live_harness
        monkeypatch.setenv(
            "ENSEMBLE_UPGRADE_SCRIPTS_DIR", "~/unresolvable/upgrade"
        )
        monkeypatch.delenv("HOME", raising=False)
        monkeypatch.setattr(pwd, "getpwuid", _no_pwd_entry)
        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)
        assert _refusal_reason(out) == "scripts-dir-unresolvable", out
        assert "Error: system_upgrade failed" not in out, (
            f"the resolution error escaped to the generic handler: {out}"
        )
        assert "ENSEMBLE_UPGRADE_SCRIPTS_DIR" in out, out
        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)

    async def test_resolution_oserror_refuses_cleanly(
        self, live_harness, tmp_path: Path, monkeypatch
    ) -> None:
        """Tidier #2 — the OSError class is handled at the SAME seam as
        RuntimeError (one coherent catch, not two narrow ones). The trigger
        is MONKEYPATCHED — DISCLOSED: on py3.13+ (the project floor) a
        symlink loop no longer raises from ``resolve()`` and no other real
        OSError trigger is available in-test — so the pin is the SEAM's
        behavior, not the trigger's realism."""
        live = live_harness
        scripts = self._scripts_tree(tmp_path)
        real_resolve = pathlib.Path.resolve

        def _boom(self, *a, **k):
            if str(self).startswith(str(tmp_path / "ops-scripts")):
                raise OSError(errno.ELOOP, "simulated symlink loop")
            return real_resolve(self, *a, **k)

        monkeypatch.setattr(pathlib.Path, "resolve", _boom)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(scripts))
        run_id, out = await TestArmPreflightBeforeBurn._armed_call(live)
        assert _refusal_reason(out) == "scripts-dir-unresolvable", out
        assert "Error: system_upgrade failed" not in out, (
            f"the resolution error escaped to the generic handler: {out}"
        )
        TestArmPreflightBeforeBurn._assert_nonce_intact(live, run_id)

    async def test_resolution_failure_refuses_cleanly_restart_lane(
        self, harness, monkeypatch
    ) -> None:
        """Tidier #2 — the RESTART lane shares the resolver seam (the
        review's :2894 anchor is THIS lane, not the upgrade dry-run): a
        resolution error refuses cleanly there too — the dedicated token,
        never the generic "system_restart failed:" escape — and the restart
        is NOT scheduled (zero pipeline mutation)."""
        tools, markers, install = harness
        monkeypatch.setattr(ut, "_resolve_scripts_dir", _raising_resolver)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "resolver seam",
             "mode": "graceful-now", "dry_run": False}
        )
        assert _refusal_reason(out) == "scripts-dir-unresolvable", out
        assert "Error: system_restart failed" not in out, (
            f"the resolution error escaped to the generic handler: {out}"
        )
        assert markers == []
        assert uj.journal_read(install).get("pending_op") is None


# ── P2.2 fix pass (2026-08-23) — gate hardening + the forged-source seam ────


class TestRestartArmPreflightStopScriptSibling:
    """W2 (2026-11-11): the RESTART arm's stop-script sibling gate — the
    restart lane's mirror of PR1's promote-arm gate (the same exposure).

    The restart stop step resolves its stop script through lib.sh
    ``stop_via_stop_script`` → the SIBLING one level up of the CALLING
    script's dir (restart.sh lives in scripts/upgrade/, so the leg is
    ``<scripts_dir>/../stop-ensemble.sh``) and the ``$(pwd)/scripts/
    stop-ensemble.sh`` fallback. BOTH legs miss in the install layout
    (make install ships only watchdog-watcher.sh into
    <install_dir>/scripts/ — Makefile:375-377) ⇒ bash: No such file or
    directory → rc=127 → the ceremony aborts MID-STOP (the v0.29.16
    2026-11-11 halt class). The gate refuses BEFORE any journal mutation.
    """

    @staticmethod
    def _scripts_tree(tmp_path: Path, *, name: str = "restart-scripts") -> Path:
        """A synthetic scripts dir that passes the earlier checks (lib.sh +
        restart.sh present) — everything EXCEPT the stop sibling."""
        d = tmp_path / name / "upgrade"
        d.mkdir(parents=True)
        (d / "lib.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        (d / "restart.sh").write_text(
            "#!/usr/bin/env bash\n# fixture: restart.sh (never executed)\n",
            encoding="utf-8",
        )
        return d

    @staticmethod
    def _expected_sibling(scripts: Path) -> Path:
        return scripts.parent / "stop-ensemble.sh"

    async def test_refuses_missing_sibling_names_expected_path(
        self, harness, tmp_path: Path, monkeypatch
    ) -> None:
        """(a) sibling ABSENT → refuse ``preflight-stop-script-missing``
        naming the exact expected path; the restart is NOT scheduled (zero
        pipeline mutation) and the lock is released."""
        tools, markers, install = harness
        scripts = self._scripts_tree(tmp_path)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(scripts))
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "sibling probe", "dry_run": False}
        )
        assert _refusal_reason(out) == "preflight-stop-script-missing", out
        assert str(self._expected_sibling(scripts)) in out, (
            f"the refusal must name the exact expected path: {out}"
        )
        assert "restart NOT scheduled" in out or "NOT scheduled" in out, out
        assert markers == [], "the arm must not have fired"
        data = uj.journal_read(install)
        assert data.get("pending_op") is None, "zero pipeline mutation"
        assert data.get("in_flight") is None, "zero pipeline mutation"
        assert uj.lock_run_id(install) is None, "the lock must be released"

    async def test_refuses_unexecutable_sibling(
        self, harness, tmp_path: Path, monkeypatch
    ) -> None:
        """(b) sibling PRESENT but NOT EXECUTABLE → refuse (conservative
        hardening: every consumer invokes ``bash stop-ensemble.sh`` and
        lib.sh itself only tests -f)."""
        tools, _markers, _install = harness
        scripts = self._scripts_tree(tmp_path)
        sibling = self._expected_sibling(scripts)
        sibling.write_text(
            "#!/usr/bin/env bash\n# fixture stop-ensemble.sh\n", encoding="utf-8"
        )
        sibling.chmod(0o644)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(scripts))
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "sibling probe", "dry_run": False}
        )
        assert _refusal_reason(out) == "preflight-stop-script-missing", out

    async def test_passes_present_executable_sibling_arms(
        self, harness, tmp_path: Path, monkeypatch
    ) -> None:
        """(c) sibling PRESENT + EXECUTABLE → the gate passes and the arm
        proceeds (the restart is scheduled)."""
        tools, markers, _install = harness
        scripts = self._scripts_tree(tmp_path)
        sibling = self._expected_sibling(scripts)
        sibling.write_text(
            "#!/usr/bin/env bash\n# fixture stop-ensemble.sh (never executed)\n",
            encoding="utf-8",
        )
        sibling.chmod(0o755)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(scripts))
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "sibling probe", "dry_run": False}
        )
        assert "RESTART SCHEDULED" in out, out
        assert markers, "the arm must really have fired"


class TestGateHardeningFixPass:
    """MAJOR-1(b) / MAJOR-2 / M1 of the independent-reviewer fix list: the
    nonce is INSTANCE-bound and ACTION-bound (kind+env+target, §4.2(b)),
    and an unparseable TTL fails CLOSED. Same fake-live marker + /tmp
    fixture discipline as TestLiveThreeFactorGate."""

    OTHER_INSTANCE = "inst-other-4242"

    def _stamp_window_for(
        self, live, instance: str, *, msg_id: str, content: str
    ) -> None:
        """A valid user-origin window + matching human content row for an
        ARBITRARY instance id (the class helper stamps INSTANCE_ID only)."""
        live["windows"][instance] = {
            "source": "api",
            "message_id": msg_id,
            "stamped_at": uj.now_iso(),
            "expires_at": uj.iso_plus(uj.now_iso(), 600),
        }
        row = MagicMock(name=f"MessageRow[{msg_id}]")
        row.content = content
        repo = MagicMock(name="queue_repo")
        repo.get = MagicMock(return_value=row)
        live["manager"]._queue_repository = repo

    async def test_nonce_minted_for_other_instance_refused(
        self, live_harness
    ) -> None:
        """MAJOR-1(b): a nonce minted by instance A must not arm from
        instance B — ``issued_to_instance`` (recorded at mint,
        upgrade_journal.PendingAction) is enforced at the gate. The field
        existed but was never checked before this fix (also closes
        reviewer N2). The refusal must NOT consume the nonce."""
        live = live_harness
        run_id, nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        # A SECOND real toolset with a DIFFERENT current_instance_id, same
        # manager + install dir (the nonce store on disk is shared).
        tools_b = {
            t.name: t
            for t in create_upgrade_tools(
                live["manager"], self.OTHER_INSTANCE, agent_id="ari"
            )
        }
        # Every OTHER factor green: param, valid window, human content
        # carrying the nonce, TTL fresh.
        self._stamp_window_for(live, self.OTHER_INSTANCE, msg_id="m-b", content=grouped)
        out = await tools_b["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "nonce-instance-mismatch", out
        assert live["markers"] == []  # nothing armed
        data = uj.journal_read(live["install"])
        assert data["pending_actions"][run_id]["consumed_at"] is None

    async def test_nonce_action_binding_version_mismatch_refused(
        self, live_harness, no_spawn
    ) -> None:
        """MAJOR-2: mint-for-1.2.3 → arm-with-1.2.2 → refused with the new
        nonce-action-mismatch token (the nonce authorizes exactly the
        kind/env/target it was minted for, §4.2(b)/§4.3); arming with the
        MATCHING version still passes — both directions in one flow."""
        live = live_harness
        run_id, nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        TestLiveThreeFactorGate._stamp_window(live, source="api", msg_id="m-x", content=grouped)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.2", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "nonce-action-mismatch", out
        assert "1.2.3" in out and "1.2.2" in out  # minted-vs-armed named
        assert live["markers"] == []
        # Positive direction: the SAME still-unconsumed nonce + the
        # MATCHING version passes the full 3-factor gate and arms.
        ok = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert "UPGRADE ARMED" in ok, ok
        assert f"run_id={run_id}" in ok

    async def test_nonce_unparseable_ttl_fails_closed(self, live_harness) -> None:
        """M1: an unparseable ``ttl_expires_at`` counts as EXPIRED. Before
        the fix the check was ``ttl is not None and now > ttl`` — a corrupt
        (or hand-edited) nonce record failed OPEN and lived forever."""
        live = live_harness
        run_id, nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        TestLiveThreeFactorGate._stamp_window(live, content=grouped)
        data = uj.journal_read(live["install"])
        data["pending_actions"][run_id]["ttl_expires_at"] = "not-a-timestamp"
        uj.journal_write(live["install"], data)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "nonce-expired", out
        assert live["markers"] == []


class TestForgedSourceDispatchSeam:
    """MAJOR-1(c): the dispatch→stamp→gate seam, exercised piecewise-real.

    The verified attack chain: an agent caller passes
    ``source="telegram:attacker"`` to ``job_create``; the old override
    only fired on the exact default ``"api"`` so the forged source was
    accepted verbatim, threaded through dispatch
    (job_processor → instance_messaging → task_processor → manager), and
    the prefix whitelist stamped a VALID user-origin window — factor 2
    forged with zero human involvement. This chain drives each REAL seam
    in turn:

    (1) the REAL ``job_create`` tool function (agent caller + hostile
        source) → the enqueued source is forced to ``agent:<caller>``;
    (2) the REAL ``InstanceManager.stamp_user_origin_window`` with that
        forced source → NO window (a pre-existing user window is CLEARED);
    (3) the REAL 3-factor gate fed the REAL stamped (empty) window state
        → ``user-confirmation-missing``.

    The fully-wired funnel (real job_processor → instance_messaging →
    task_processor against a live daemon + DB) is integration scope —
    FLAGGED as a proposed tester/P2.3 integration case rather than faked
    here with mocks that re-implement the seam."""

    async def test_forged_source_never_yields_a_user_origin_window(
        self, live_harness
    ) -> None:
        live = live_harness
        # (1) REAL job_create tool: agent caller + hostile source param.
        captured: dict[str, Any] = {}
        job_item = MagicMock(name="JobItem")
        job_item.job_id = "job-forge-1"
        job_item.to_dict.return_value = {"job_id": "job-forge-1", "status": "QUEUED"}

        async def _enqueue(**kwargs: Any) -> MagicMock:
            captured.update(kwargs)
            return job_item

        job_service = MagicMock(name="JobQueueService")
        job_service.enqueue = _enqueue
        job_tools = create_job_tools(
            job_service=job_service,
            queue_mgmt_service=MagicMock(),
            dead_letter_service=MagicMock(),
            current_instance_id=INSTANCE_ID,
            agent_id="ari",
        )
        job_create = next(t for t in job_tools if t.name == "job_create")
        # NIT-7 (P2.3 review cycle 1): the dead ``source`` param is
        # deprecated-and-ignored BY SCHEMA CONTRACT — the description must
        # say so (server derives unconditionally; removal deferred for
        # schema compat). The hostile→derived assertion below is the
        # behavioral enforcement of the same ignore.
        src_field = job_create.args_schema.model_fields["source"]
        assert "DEPRECATED" in (src_field.description or ""), src_field.description
        assert "IGNORED" in (src_field.description or ""), src_field.description
        result = await job_create.ainvoke(
            {
                "agent_id": "ari",
                "message": "relay the upgrade nonce",
                "project_id": "proj-fixpass",
                "source": "telegram:attacker",  # hostile forge attempt
            }
        )
        assert "error" not in result, result
        assert captured.get("source") == "agent:ari", (
            "agent caller's hostile source must be forced to agent:ari, "
            f"got {captured.get('source')!r}"
        )
        # (2) REAL stamp site: the forced source is NOT user-origin — and
        # it must CLEAR a window left by a prior genuine user turn
        # (per-turn semantics — stale authorization never survives).
        from daemon.manager import InstanceManager

        mgr = object.__new__(InstanceManager)  # skip heavy __init__
        mgr._user_origin_windows = {}
        mgr.stamp_user_origin_window(INSTANCE_ID, "api", "m-user-turn")
        assert INSTANCE_ID in mgr._user_origin_windows  # genuine user turn
        mgr.stamp_user_origin_window(INSTANCE_ID, captured["source"], "m-agent-turn")
        assert INSTANCE_ID not in mgr._user_origin_windows  # forced → cleared
        # (3) REAL gate on the REAL stamped window state (chained from (2):
        # the dict the stamp site actually produced) — no user-origin
        # window ⇒ the 3-factor gate cannot pass, whatever the params.
        live["windows"].clear()
        live["windows"].update(mgr._user_origin_windows)
        run_id, nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "user-confirmation-missing", out
        assert "user-origin message" in out
        assert live["markers"] == []  # nothing armed

    async def test_empty_caller_hostile_source_never_verbatim(
        self, live_harness
    ) -> None:
        """MINOR-B (P2.2 carry-over, closed P2.3 B3.5): the source
        derivation is UNCONDITIONAL on the job_create path — the
        empty-caller fallback must not trust the LLM-authored ``source``
        param verbatim either, and must never mint a whitelisted source
        ("api" arms the gate via exact match). Mirrors job_continue's F3
        fallback: ``internal_agent:unknown`` — non-whitelisted, no window."""
        live = live_harness
        captured: dict[str, Any] = {}
        job_item = MagicMock(name="JobItem")
        job_item.job_id = "job-forge-2"
        job_item.to_dict.return_value = {"job_id": "job-forge-2", "status": "QUEUED"}

        async def _enqueue(**kwargs: Any) -> MagicMock:
            captured.update(kwargs)
            return job_item

        job_service = MagicMock(name="JobQueueService")
        job_service.enqueue = _enqueue
        job_tools = create_job_tools(
            job_service=job_service,
            queue_mgmt_service=MagicMock(),
            dead_letter_service=MagicMock(),
            current_instance_id=INSTANCE_ID,
            agent_id="",  # empty caller — the fallback branch
        )
        job_create = next(t for t in job_tools if t.name == "job_create")
        result = await job_create.ainvoke(
            {
                "agent_id": "ari",
                "message": "relay the upgrade nonce",
                "project_id": "proj-fixpass",
                "source": "api",  # hostile: whitelisted source from a tool param
            }
        )
        assert "error" not in result, result
        assert captured.get("source") == "internal_agent:unknown", (
            "empty-caller fallback must never mint/trust a whitelisted "
            f"source, got {captured.get('source')!r}"
        )
        # The REAL stamp site agrees: the fallback source is not user-origin
        # (explicit registry-less classification → fail-closed; the
        # reserved-internal guard rejects it even WITH a registry).
        from daemon.manager import InstanceManager
        from daemon.tools.upgrade_journal import classify_user_origin

        assert classify_user_origin(captured["source"], None) == (
            False,
            "reserved-internal",
        )
        mgr = object.__new__(InstanceManager)  # skip heavy __init__
        mgr._user_origin_windows = {}
        mgr.stamp_user_origin_window(INSTANCE_ID, "api", "m-user-turn")
        assert INSTANCE_ID in mgr._user_origin_windows
        mgr.stamp_user_origin_window(INSTANCE_ID, captured["source"], "m-agent-turn")
        assert INSTANCE_ID not in mgr._user_origin_windows  # fallback → cleared
        assert live["markers"] == []  # nothing armed by this seam check


class TestRegistryBackedUserOriginGate:
    """Verdict §4 acceptance: the window factor is REGISTRY-BACKED. All
    fixtures are fakes (tables of adapter stand-ins) — no live daemon,
    no DB, no arming (the live happy path stays unexercised, per the
    tool contract; the gate is proven at factor boundaries instead)."""

    @staticmethod
    def _fake_registry(table: dict) -> Any:
        """Fake registry: maps source_id → source_type VALUE; ``get``
        returns an adapter stand-in exposing ``.source_type`` (the real
        registry returns adapters — base.py:82-84)."""

        class _Adapter:
            def __init__(self, st: Any) -> None:
                self.source_type = st

        class _Registry:
            def __init__(self, t: dict) -> None:
                self._t = {sid: _Adapter(st) for sid, st in t.items()}

            def get(self, source_id: str) -> Any:
                return self._t.get(source_id)

        return _Registry(table)

    def _stamped_manager(self, table: dict, source: str, msg_id: str):
        """A REAL InstanceManager stamp site over a fake registry; returns
        (manager, windows-dict, last-stamp-dict)."""
        from daemon.manager import InstanceManager

        mgr = object.__new__(InstanceManager)  # skip heavy __init__
        windows: dict[str, dict] = {}
        last: dict[str, dict] = {}
        mgr._user_origin_windows = windows
        mgr._user_origin_last_stamp = last
        mgr.source_registry = self._fake_registry(table)
        mgr.stamp_user_origin_window(INSTANCE_ID, source, msg_id)
        return mgr, windows, last

    async def test_registered_chat_source_window_reaches_factor3(
        self, live_harness
    ) -> None:
        """Brief-add (i) at gate level: a window stamped by the REAL stamp
        site from the live-defect source string ('my-discord-bot:<uid>:<cid>'
        with a REGISTERED discord-typed adapter) passes factor 2 — the gate
        proceeds past the window check and dies at factor 3 (row content),
        WITHOUT arming anything."""
        from daemon.models.source import SourceType

        live = live_harness
        table = {"my-discord-bot": SourceType.discord}
        src = "my-discord-bot:1536944374972416070:1536944376125587492"
        msg_id = "m-chat-turn"
        _, windows, last = self._stamped_manager(table, src, msg_id)
        assert windows.get(INSTANCE_ID), "chat-origin turn must stamp"
        live["windows"].clear()
        live["windows"].update(windows)
        # Queue row for the triggering message, WITHOUT the nonce → the
        # gate must reach factor 3 and refuse THERE (factor 2 passed).
        row = MagicMock(name="MessageRow")
        row.content = "ok fine"
        repo = MagicMock(name="queue_repo")
        repo.get = MagicMock(return_value=row)
        live["manager"]._queue_repository = repo

        run_id, nonce, grouped = await TestLiveThreeFactorGate._mint_nonce(live)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": grouped}
        )
        assert _refusal_reason(out) == "user-confirmation-missing", out
        assert "carrying nonce" in out, out          # factor 3 fired
        assert "user-origin message" not in out, out  # factor 2 PASSED
        assert last[INSTANCE_ID]["detail"] == "registered-chat:discord"
        assert live["markers"] == []  # nothing armed

    async def test_factor2_refusal_names_observed_source(self, live_harness) -> None:
        """Hardening (a) — W1 anomaly: the factor-2 refusal names the
        OBSERVED source value + the classifier's fail-closed detail, not
        just the rule."""
        live = live_harness
        live["manager"]._user_origin_last_stamp = {
            INSTANCE_ID: {
                "source": "internal_agent:developer",
                "message_id": "m-x",
                "stamped": False,
                "detail": "reserved-internal",
                "stamped_at": uj.now_iso(),
            }
        }
        await TestLiveThreeFactorGate._mint_nonce(live)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": "CONFIRM-FABRICATED1"}
        )
        assert _refusal_reason(out) == "user-confirmation-missing", out
        assert "observed source 'internal_agent:developer'" in out, out
        assert "'reserved-internal'" in out, out
        assert "classification:" in out, out
        assert live["markers"] == []

    async def test_unregistered_source_window_cleared_at_gate_level(
        self, live_harness
    ) -> None:
        """Brief-add (ii) at gate level: an unregistered id stamped over a
        registry fixture CLEARS any prior window — the gate refuses with
        the observed-source detail."""
        from daemon.models.source import SourceType

        live = live_harness
        table = {"my-discord-bot": SourceType.discord}
        self._stamped_manager(table, "ghost-source:1:2", "m-ghost")
        windows = live["windows"]
        windows.clear()  # the real stamp site cleared it; mirror the funnel
        live["manager"]._user_origin_last_stamp = {
            INSTANCE_ID: {
                "source": "ghost-source:1:2",
                "stamped": False,
                "detail": "unregistered",
            }
        }
        await TestLiveThreeFactorGate._mint_nonce(live)
        out = await live["tools"]["system_upgrade"].ainvoke(
            {"target_env": "live", "version": "1.2.3", "dry_run": False,
             "user_confirmed": True, "nonce": "CONFIRM-FABRICATED2"}
        )
        assert _refusal_reason(out) == "user-confirmation-missing", out
        assert "observed source 'ghost-source:1:2'" in out, out
        assert "'unregistered'" in out, out
        assert live["markers"] == []


class TestReleaseInfoUserOriginProbe:
    """Hardening (b) — the release_info user-origin drift probe (chosen
    over a startup probe: it surfaces at the operator's upgrade decision
    point, and boot-time adapter registration is async/delayed so a
    startup probe would race registration)."""

    @staticmethod
    def _manager_with_registry(table: dict) -> MagicMock:
        manager = _base_manager()

        class _Adapter:
            def __init__(self, st: Any) -> None:
                self.source_type = st

        class _Registry:
            def __init__(self, t: dict) -> None:
                self._t = t

            def get(self, source_id: str) -> Any:
                return self._t.get(source_id)

            def list_adapters(self) -> list[dict]:
                return [
                    {"source_id": sid, "source_type": a.source_type}
                    for sid, a in self._t.items()
                ]

        manager.source_registry = _Registry(table)
        return manager

    async def test_probe_lists_arming_sources_and_drift(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from daemon.models.source import SourceType

        manager = self._manager_with_registry(
            {
                "my-discord-bot": type(
                    "A", (), {"source_type": SourceType.discord}
                )(),
                "my-discord-looking": type(
                    "A", (), {"source_type": SourceType.scheduler}
                )(),
            }
        )
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "sandbox")
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: tmp_path)
        tools = _build_tools(manager)
        out = await tools["release_info"].ainvoke({"section": "user-origin"})
        # The chat-typed arbitrary-id source arms (type decides, not name).
        assert "can arm the live-upgrade gate" in out
        assert "'my-discord-bot'" in out
        # The id that LOOKS like discord but is scheduler-typed → DRIFT.
        assert "user-origin DRIFT" in out
        assert "'my-discord-looking'" in out
        assert "does NOT arm" in out

    async def test_probe_without_registry_degrades_cleanly(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        manager = _base_manager()  # source_registry is a MagicMock — listing
        # comes back non-list → probe must degrade, not crash.
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "sandbox")
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: tmp_path)
        tools = _build_tools(manager)
        out = await tools["release_info"].ainvoke({"section": "user-origin"})
        assert "registry unavailable/empty" in out
        assert 'exact "api"' in out

    async def test_all_section_includes_user_origin_block(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from daemon.models.source import SourceType

        manager = self._manager_with_registry(
            {"plain-bot": type("A", (), {"source_type": SourceType.slack})()}
        )
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "sandbox")
        monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: tmp_path)
        tools = _build_tools(manager)
        out = await tools["release_info"].ainvoke({})  # section=all (default)
        assert "user-origin:" in out
        assert "'plain-bot'" in out


class TestDefaultVersionPick:
    """N6 (P2.3 B3.5): the default-version pick is semver-aware — the old
    ``sorted()[-1]`` lexical pick made 1.2.9 beat 1.2.10. Explicit
    ``version=`` selection is unaffected (covered by the staged-target
    matrix above)."""

    def test_key_numeric_ordering(self) -> None:
        # The exact ledger bug: 1.2.10 must outrank 1.2.9.
        assert ut._version_sort_key("1.2.10") > ut._version_sort_key("1.2.9")
        # Two-segment form of the same class: 1.10 > 1.9.
        assert ut._version_sort_key("1.10") > ut._version_sort_key("1.9")
        # Major/minor/patch monotonicity.
        assert ut._version_sort_key("2.0.0") > ut._version_sort_key("1.99.99")
        assert ut._version_sort_key("1.2.0") > ut._version_sort_key("1.2")

    def test_key_equal_tags(self) -> None:
        assert ut._version_sort_key("1.2.10") == ut._version_sort_key("1.2.10")
        assert ut._version_sort_key("dev-snapshot") == ut._version_sort_key("dev-snapshot")

    def test_key_non_numeric_fallback_below_numeric(self) -> None:
        # Non-numeric tags never outrank a plain numeric release and fall
        # back to lexical order within their own rank.
        assert ut._version_sort_key("1.2.3") > ut._version_sort_key("v1.2.3")
        assert ut._version_sort_key("1.2.3") > ut._version_sort_key("1.2.3-rc1")
        assert ut._version_sort_key("alpha") > ut._version_sort_key("aardvark")

    async def test_default_pick_semver_not_lexical(self, harness) -> None:
        """Through the REAL tool: staged 1.2.9 + 1.2.10 with no explicit
        version → the dry-run preflight targets 1.2.10 (a lexical pick
        would have chosen 1.2.9)."""
        tools, _markers, install = harness
        for v in ("1.2.9", "1.2.10"):
            rel = install / "releases" / v
            rel.mkdir(parents=True, exist_ok=True)
            (rel / "manifest.json").write_text(
                json.dumps(
                    {
                        "version": v,
                        "binary_version": f"v{v}",
                        "staged_at": "2026-08-23T09:00:00Z",
                        "rollback_safe": True,
                        "known_schema_gen": 14,
                    }
                ),
                encoding="utf-8",
            )
        out = await tools["system_upgrade"].ainvoke({"target_env": "demo"})
        assert "target=1.2.10" in out, out
        assert "1.2.10" in out and "releases/1.2.10" in out


class TestVersionSortKeyVPrefix:
    """v0.33.15: the "v" prefix DEFEATED the semantic key — every house
    release tag starts with "v" (v0.33.8, v0.33.9, v0.33.11, v0.33.13),
    so all of them fell to the lexical rank and the lexically-greatest
    won: ``v0.33.9`` beat ``v0.33.13`` and the newest-staged pick named a
    release OLDER than live (authorising a downgrade the rule refuses).
    A v-prefixed numeric tag now keys on the segments AFTER the "v"
    (rank 1), below plain numeric (rank 2), above the lexical fallback
    (rank 0) — ONE tuple shape ``(rank, int-segments, tag)`` on every
    return path."""

    def test_key_v_prefix_chain_the_broken_case(self) -> None:
        # The EXACT ledger bug this module fixes: lexically "v0.33.9" is
        # the GREATEST of the house sequence; semantically it is the
        # OLDEST of these four.
        assert ut._version_sort_key("v0.33.9") < ut._version_sort_key("v0.33.11")
        assert ut._version_sort_key("v0.33.11") < ut._version_sort_key("v0.33.13")
        assert ut._version_sort_key("v0.33.13") < ut._version_sort_key("v0.33.14")

    def test_key_v_prefix_step(self) -> None:
        assert ut._version_sort_key("v0.33.9") > ut._version_sort_key("v0.33.8")

    def test_key_v_prefix_strips_only_the_v_not_the_major(self) -> None:
        # The "v" is stripped from the TAG, not the first segment DROPPED:
        # "v0.33.8" keys on (0, 33, 8) and keeps its 0-major, so a newer
        # major ("v1.0.0") outranks every v0.x tag.
        assert ut._version_sort_key("v1.0.0") > ut._version_sort_key("v0.33.14")
        assert ut._version_sort_key("v0.33.14") > ut._version_sort_key("v0.9.99")

    def test_key_plain_numeric_outranks_v_prefixed(self) -> None:
        assert ut._version_sort_key("1.2.10") > ut._version_sort_key("v1.2.9")
        assert ut._version_sort_key("1.2.3") > ut._version_sort_key("v1.2.3")

    def test_key_numeric_ordering_and_non_numeric_fallback(self) -> None:
        assert ut._version_sort_key("1.2.10") > ut._version_sort_key("1.2.9")
        assert ut._version_sort_key("1.2.3") > ut._version_sort_key("1.2.3-rc1")

    def test_key_non_numeric_fallback_lexical_within_rank(self) -> None:
        # Rank 0 stays plain-lexical among itself; a mixed v-tag ("rc1")
        # can never outrank a numeric release.
        assert ut._version_sort_key("alpha") > ut._version_sort_key("aardvark")
        assert ut._version_sort_key("1.2.3-rc2") > ut._version_sort_key("1.2.3-rc1")
        assert ut._version_sort_key("v0.33.13") > ut._version_sort_key("v0.33.9-rc1")

    def test_key_different_lengths_prefix_first(self) -> None:
        assert ut._version_sort_key("1.2") < ut._version_sort_key("1.2.0")
        assert ut._version_sort_key("1.2.0") < ut._version_sort_key("1.2.10")
        assert ut._version_sort_key("v1.2") < ut._version_sort_key("v1.2.0")
        assert ut._version_sort_key("v1.2.0") < ut._version_sort_key("v1.2.10")

    def test_key_single_shape_on_every_return_path(self) -> None:
        # The union-of-two-shapes signature was itself the hazard: every
        # branch returns ONE (rank, int-segments, tag) tuple now.
        for tag in ("1.2.10", "v0.33.13", "dev-snapshot", "1.2.3-rc1", "v", ""):
            key = ut._version_sort_key(tag)
            assert isinstance(key, tuple) and len(key) == 3, (tag, key)
            rank, segments, tiebreak = key
            assert isinstance(rank, int) and rank in (0, 1, 2), (tag, key)
            assert isinstance(segments, tuple) and all(
                isinstance(s, int) for s in segments
            ), (tag, key)
            assert isinstance(tiebreak, str), (tag, key)

    def test_call_site_max_picks_newest_house_tag(self) -> None:
        # The call-site contract (upgrade_tools max(staged_versions,
        # key=_version_sort_key), :2699 and :4239): over the real house
        # sequence the NEWEST tag wins — the mutant (v-tags back on the
        # lexical rank, exactly as base) picks v0.33.9 here.
        tags = ["v0.33.8", "v0.33.9", "v0.33.11", "v0.33.13", "v0.33.14"]
        assert max(tags, key=ut._version_sort_key) == "v0.33.14"



    def test_key_v_prefix_fail_closed_on_non_decimal_segment(self) -> None:
        # Pins F1 (comparator-guard): the v-branch must FAIL CLOSED on a
        # segment int() cannot parse. str.isdigit() is true for 128 code
        # points int() rejects (superscripts, Ethiopic digits, ...; probe
        # "²" = U+00B2: isdigit() True, isdecimal() False, int() raises).
        # The guard uses isdecimal() so "v0.33.²" does NOT raise and falls
        # to the rank-0 lexical key. Reverting isdecimal() -> isdigit()
        # makes this raise ValueError: invalid literal for int() with base 10.
        key = ut._version_sort_key("v0.33.²")
        assert key == (0, (), "v0.33.²")
        # Shape stays uniform with every other return path: a 3-tuple
        # (rank:int, segments:tuple[int,...], tag:str), even on fallback.
        assert isinstance(key, tuple) and len(key) == 3
        rank, segments, tiebreak = key
        assert isinstance(rank, int) and rank == 0
        assert isinstance(segments, tuple) and all(
            isinstance(s, int) for s in segments
        )
        assert isinstance(tiebreak, str) and tiebreak == "v0.33.²"


class TestRefusalTaxonomy:
    """The documented refusal vocabulary (system_upgrade._full_doc_ +
    system_restart._full_doc_) matches the tokens the tests exercise — no
    token silently unimplemented, none asserted that the docs don't name."""

    UPGRADE_TOKENS = {
        "invalid-target-env",
        "env-marker-absent",
        "env-self-match",
        "target-not-staged",
        "target-quarantined",
        "manifest-unsafe",
        "rollback-cap-exceeded",
        "cooldown-active",
        "pipeline-busy",
        "user-confirmation-missing",
        "nonce-mismatch",
        "nonce-expired",
        "nonce-instance-mismatch",
        "nonce-action-mismatch",
        "nonce-already-used",
        "nonce-verification-unavailable",
        "executor-scripts-unavailable",
        # D1/W6 (2026-11-11): the scripts-dir resolution became fail-closed
        # (PR1) and the arm preflight grew three refusal tokens — all three
        # are DOCUMENTED in system_upgrade._full_doc_ and emitted by the
        # arm. The taxonomy is the doc (D-FA2.2): a token that the code
        # emits but the doc does not name is an unnamed contract.
        "scripts-dir-unresolvable",
        "preflight-stop-script-missing",
        "preflight-argv-unconstructable",
        "preflight-argv-malformed",
        "no-staged-install",
        "journal-unavailable",
        "layout-divergence",
        # promote-db-preflight-validation (2026-11-26): the EIGHT-token
        # backup-artifact validation family — all eight are DOCUMENTED in
        # system_upgrade._full_doc_ (as reason=<token>) and emitted by the
        # arm preflight; the two mode tokens are refused at dry-run time too
        # (before any nonce is minted).
        "db-preflight-registry-unavailable",
        "db-preflight-no-backup",
        "db-preflight-artifact-broken",
        "db-preflight-artifact-empty",
        "db-preflight-artifact-stale",
        "db-preflight-journal-torn",
        "db-preflight-full-dump-unavailable",
        "db-preflight-mode-unknown",
    }
    RESTART_TOKENS = {
        "unknown-mode",
        "invalid-target-env",
        "env-marker-absent",
        "env-self-match",
        # agent-restart (§7.3): the 8 restart-lane tokens —
        # live-restart-refused is REMOVED from the tool vocabulary
        # (re-homed as the restart.sh guard-trip journal event riding
        # executor_exit).
        "pipeline-busy",
        "adoption-in-progress",
        "pipeline-not-settled",
        "cooldown-active",
        "no-user-provenance",
        "reason-required",
        "restart-too-soon",
        "restart-budget-exceeded",
        "restart-under-burst-abort",
        "executor-scripts-unavailable",
        # W2/W6 (2026-11-11): the restart lane gained the stop-script
        # sibling gate (PR1's promote-arm gate, mirrored) and PR1 made the
        # scripts-dir resolution fail-closed on the restart arm too — both
        # tokens are DOCUMENTED in system_restart._full_doc_.
        "scripts-dir-unresolvable",
        "preflight-stop-script-missing",
        "no-staged-install",
        "journal-unavailable",
    }

    def test_documented_tokens_cover_the_exercised_matrix(self) -> None:
        """Every token the refusal matrix above asserts appears verbatim as
        ``reason=<token>`` in the corresponding tool's _full_doc_ — the doc
        is the machine-readable taxonomy (D-FA2.2). Whitespace-normalized
        so line-wrapped tokens still match."""
        manager = MagicMock()
        tools = _build_tools(manager)

        def _norm(doc: str) -> str:
            # Un-wrap hyphenated line breaks, then collapse whitespace.
            unwrapped = re.sub(r"-\s*\n\s*", "-", doc)
            return " ".join(unwrapped.split())

        up_doc = _norm(tools["system_upgrade"]._full_doc_)
        rs_doc = _norm(tools["system_restart"]._full_doc_)
        for token in self.UPGRADE_TOKENS:
            assert f"reason={token}" in up_doc or token in up_doc, (
                f"system_upgrade docs do not name refusal token {token!r}"
            )
        for token in self.RESTART_TOKENS:
            assert f"reason={token}" in rs_doc or token in rs_doc, (
                f"system_restart docs do not name refusal token {token!r}"
            )

    async def test_refusal_strings_carry_machine_readable_token(
        self, harness
    ) -> None:
        """Meta-guard (NIT-E rename, P2.3 B3.5 — was misleadingly
        ``test_every_matrix_token_is_asserted_somewhere_above``, which
        overclaimed a coverage sweep it never performed): sampled REAL
        invocations pin the harness contract the matrix relies on —
        refusal strings really render the machine-readable
        ``Error: <TOOL> REFUSED — reason=<token>:`` form (one restart
        token, one upgrade token; per-token coverage lives in the matrix
        tests above, not here)."""
        tools, _, _ = harness
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "mode": "force"}
        )
        assert out.startswith("Error: RESTART REFUSED — reason=unknown-mode: ")
        out2 = await tools["system_upgrade"].ainvoke({"target_env": "prod"})
        assert out2.startswith("Error: UPGRADE REFUSED — reason=invalid-target-env: ")


# ── Manager drain — the post-turn executor consumer (D-FA1.4 / T5) ──────────


class TestManagerDrainPendingExecution:
    """The REAL ``InstanceManager.drain_pending_system_execution`` with the
    executor-spawn seam mocked (monkeypatched on ``daemon.tools.
    upgrade_journal`` — the method imports that module at call time and
    reads the attribute off it, so the patch lands). Manager built via
    ``object.__new__`` (precedent: the stamp-site test in
    test_upgrade_journal.py) — the method only touches
    ``_pending_system_executions`` plus the journal module, so no heavy
    manager state is needed. All fixtures /tmp-only; the spawn stub never
    executes anything; no network, no live."""

    EXECUTOR_PID = 424242

    @pytest.fixture
    def drain_mgr(self):
        from daemon.manager import InstanceManager

        mgr = object.__new__(InstanceManager)  # skip heavy __init__
        mgr._pending_system_executions = {}
        return mgr

    @pytest.fixture
    def spawn_calls(self, monkeypatch: pytest.MonkeyPatch) -> list:
        """Recorder replacing the REAL spawn seam. Captures argv / install
        dir / extra_env AND whether the arm lock was still held AT SPAWN
        TIME — the probe that proves the promote handoff ordering
        (lock released BEFORE spawn) and the restart adoption (lock still
        held when the executor takes over)."""
        calls: list = []

        def _rec(
            argv, install_dir, extra_env=None, *, run_id=None,
            unit_prefix: str = "ensemble-upgrade-",
            unit_properties=None,
            identity_stamper=None,
        ) -> tuple:
            inst = Path(str(install_dir))
            calls.append(
                {
                    "argv": list(argv),
                    "install": inst,
                    "extra_env": dict(extra_env or {}),
                    "unit_prefix": unit_prefix,
                    # D2-8 (promote-preflight-hang phase 2): the seam gained a
                    # kw-only ``unit_properties``; captured so the kind-scoping
                    # (promote ⇒ RuntimeMaxSec, restart ⇒ None) is assertable.
                    "unit_properties": (
                        list(unit_properties)
                        if unit_properties is not None
                        else None
                    ),
                    "lock_held_at_spawn": uj.lock_dir(inst).exists(),
                }
            )
            # D3-E3 (Wave 5): the stub models the LEGACY branch (its note
            # is the legacy note) — the identity stamper is accepted but
            # deliberately NOT invoked, exactly as the legacy branch of
            # the real seam does.
            return self.EXECUTOR_PID, "(daemonized, start_new_session)"

        monkeypatch.setattr(uj, "spawn_executor", _rec)
        return calls

    @pytest.fixture
    def scripts_dir(self, tmp_path: Path) -> Path:
        """Stub pipeline scripts — path-composed only, NEVER executed
        (the spawn seam is mocked); they document the argv contract."""
        sd = tmp_path / "scripts" / "upgrade"
        sd.mkdir(parents=True)
        for name in ("restart.sh", "promote.sh"):
            (sd / name).write_text(
                "#!/usr/bin/env bash\n# fixture stub — never executed (spawn seam mocked)\n",
                encoding="utf-8",
            )
        return sd

    def _arm(
        self, mgr, install: Path, scripts_dir: Path, spec: dict
    ) -> str:
        """Plant a marker mirroring the REAL arm-path spec shape
        (daemon/tools/upgrade_tools.py _set_execution_marker payloads)."""
        iid = spec.pop("instance_id")
        mgr._pending_system_executions[iid] = {
            "install_dir": str(install),
            "scripts_dir": str(scripts_dir),
            "port": 7979,
            **spec,
        }
        return iid

    async def test_restart_kind_argv_lock_adoption_and_owner_flip(
        self, drain_mgr, install, scripts_dir, spawn_calls
    ) -> None:
        run_id = "r-drain-restart-1"
        uj.lock_acquire(install, run_id)  # the tool-acquired arm lock
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id=run_id, kind="restart", env="demo", reason="nightly",
                armed_by_instance="inst-drain-1",
            ),
        )
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-1", "kind": "restart", "env": "demo",
             "run_id": run_id, "target": "1.2.2", "reason": "nightly"},
        )
        assert await drain_mgr.drain_pending_system_execution(iid) is True

        [call] = spawn_calls
        assert call["argv"] == [
            "bash", str(scripts_dir / "restart.sh"), "demo",
            "--run-id", run_id, "--reason", "nightly",
        ]
        assert call["install"] == install
        assert call["extra_env"]["INSTALL_DIR"] == str(install)
        assert call["extra_env"]["PORT"] == "7979"
        # Adoption: the arm lock is NOT released — restart.sh owns it from
        # here (its own preflight closes the txn + pending_op).
        assert call["lock_held_at_spawn"] is True
        assert uj.lock_dir(install).exists()
        # One shot: the marker is consumed.
        assert iid not in drain_mgr._pending_system_executions
        # The journal pending_op flips to the spawned executor's identity.
        op = uj.read_pending_op(install)
        assert op is not None and op.run_id == run_id
        assert op.owner_pid == self.EXECUTOR_PID
        assert op.owner_kind == "executor"
        assert op.trigger == "post-turn-callback"

    async def test_promote_kind_lock_handoff_before_spawn(
        self, drain_mgr, install, scripts_dir, spawn_calls
    ) -> None:
        run_id = "r-drain-promote-1"
        uj.lock_acquire(install, run_id)  # the arm-time lock
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id=run_id, kind="promote", env="demo", target="1.2.3",
                armed_by_instance="inst-drain-2",
            ),
        )
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-2", "kind": "promote", "env": "demo",
             "run_id": run_id, "target": "1.2.3"},
        )
        assert await drain_mgr.drain_pending_system_execution(iid) is True

        [call] = spawn_calls
        assert call["argv"] == [
            "bash", str(scripts_dir / "promote.sh"), "demo",
            "--version", "1.2.3",
        ]
        # Handoff: the arm-time lock is released BEFORE spawn (observed at
        # spawn time) — promote.sh re-acquires it at its own preflight, so
        # exactly one lock holder exists at any moment.
        assert call["lock_held_at_spawn"] is False
        assert not uj.lock_dir(install).exists()
        assert iid not in drain_mgr._pending_system_executions

    async def test_promote_argv_includes_f2_flag_when_verified(
        self, drain_mgr, install, scripts_dir, spawn_calls
    ) -> None:
        """VERIFIED side (v0.15.3 P1 Item 1 — user ratification 2026-09-26):
        a 3-factor-verified LIVE promote pending_op makes the drain append
        ``--f2-verified-closed`` to the argv AND pass the
        ``ENSEMBLE_UPGRADE_LIVE``/``F2_VERIFIED_NOTE`` env extras. Sibling to
        the unverified exact-list pin above (which stays untouched)."""
        run_id = "r-drain-live-1"
        uj.lock_acquire(install, run_id)
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id=run_id, kind="promote", env="live", target="1.2.3",
                armed_by_instance="inst-drain-live",
                nonce="CONFIRM-ABCDEFGH",
                nonce_consumed=True,
                confirmed_by_human=True,
                confirmed_source="my-discord-bot:123",
            ),
        )
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-live", "kind": "promote", "env": "live",
             "run_id": run_id, "target": "1.2.3"},
        )
        assert await drain_mgr.drain_pending_system_execution(iid) is True

        [call] = spawn_calls
        assert call["argv"] == [
            "bash", str(scripts_dir / "promote.sh"), "live",
            "--version", "1.2.3",
            "--f2-verified-closed",
        ]
        assert call["extra_env"]["ENSEMBLE_UPGRADE_LIVE"] == "1"
        assert call["extra_env"]["F2_VERIFIED_NOTE"] == f"my-discord-bot:123:{run_id}"

    async def test_promote_verified_fields_nonlive_env_stays_unflagged(
        self, drain_mgr, install, scripts_dir, spawn_calls
    ) -> None:
        """M-11 at the drain level: confirmed_source + nonce_consumed with
        env=demo must NOT flag or pass live env — the 5th conjunct is the
        safe-by-construction guard (the drain test for the env=demo truth
        table row)."""
        run_id = "r-drain-demo-vf"
        uj.lock_acquire(install, run_id)
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id=run_id, kind="promote", env="demo", target="1.2.3",
                armed_by_instance="inst-drain-demo-vf",
                nonce="CONFIRM-ABCDEFGH",
                nonce_consumed=True,
                confirmed_by_human=True,
                confirmed_source="my-discord-bot:123",
            ),
        )
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-demo-vf", "kind": "promote", "env": "demo",
             "run_id": run_id, "target": "1.2.3"},
        )
        assert await drain_mgr.drain_pending_system_execution(iid) is True

        [call] = spawn_calls
        assert call["argv"] == [
            "bash", str(scripts_dir / "promote.sh"), "demo",
            "--version", "1.2.3",
        ]  # unverified: byte-identical to the pin above — no flag
        assert "ENSEMBLE_UPGRADE_LIVE" not in call["extra_env"]
        assert "F2_VERIFIED_NOTE" not in call["extra_env"]

    async def test_spawn_seam_refuses_when_pending_op_missing(
        self, drain_mgr, install, scripts_dir, spawn_calls, monkeypatch
    ) -> None:
        """R-M5-2 / Item-1 pre-spawn guard: when the durable pending_op is
        gone at the spawn seam (torn/lost journal write), the drain refuses
        to spawn and journals ``executor_orphaned`` (emit-NOTHING class,
        NOT in _TERMINAL_EVENTS) with the spec kind + install dir."""
        uj.lock_acquire(install, "r-drain-orphan")
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-orphan", "kind": "promote", "env": "demo",
             "run_id": "r-drain-orphan", "target": "1.2.3"},
        )
        real_read = uj.read_pending_op
        monkeypatch.setattr(uj, "read_pending_op", lambda _dir: None)
        assert await drain_mgr.drain_pending_system_execution(iid) is False
        monkeypatch.setattr(uj, "read_pending_op", real_read)
        assert spawn_calls == []  # refused — nothing spawned
        assert iid not in drain_mgr._pending_system_executions  # one shot
        events = [e for e in uj.journal_read(install)["history"]]
        orphan = [e for e in events if e["event"] == "executor_orphaned"]
        assert len(orphan) == 1
        assert "kind=promote" in orphan[0]["detail"]
        assert str(install) in orphan[0]["detail"]
        assert "(reason=executor-orphaned)" in orphan[0]["detail"]
        assert orphan[0]["ts"]  # payload ts rides the history entry

    async def test_spawn_seam_refuses_run_id_mismatch_even_when_verified(
        self, drain_mgr, install, scripts_dir, spawn_calls
    ) -> None:
        """M-2 attestation-seam run_id binding: a STALE marker (run_id X)
        drained against a NEWER verified pending_op (run_id Y) must NOT
        spawn — and must never ride the newer op's verified-arm attestation.
        The mismatch folds into the R-M5-2 pre-spawn guard: the durable
        journal vouches for run Y while the marker asks for run X →
        unverifiable → ``executor_orphaned``, nothing spawned, the newer
        verified op left byte-untouched."""
        newer_run_id = "r-drain-live-2"
        stale_run_id = "r-drain-live-1-stale"
        uj.lock_acquire(install, newer_run_id)
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id=newer_run_id, kind="promote", env="live", target="1.2.4",
                armed_by_instance="inst-drain-live-2",
                nonce="CONFIRM-ZZZZZZZZZZ",
                nonce_consumed=True,
                confirmed_by_human=True,
                confirmed_source="my-discord-bot:456",
            ),
        )
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-live-1", "kind": "promote",
             "env": "live", "run_id": stale_run_id, "target": "1.2.3"},
        )
        assert await drain_mgr.drain_pending_system_execution(iid) is False
        assert spawn_calls == []  # refused — nothing spawned, nothing attested
        assert iid not in drain_mgr._pending_system_executions  # one shot
        events = [e for e in uj.journal_read(install)["history"]]
        orphan = [e for e in events if e["event"] == "executor_orphaned"]
        assert len(orphan) == 1
        assert "kind=promote" in orphan[0]["detail"]
        assert stale_run_id in orphan[0]["detail"]
        assert "(reason=executor-orphaned)" in orphan[0]["detail"]
        # The NEWER verified op is untouched: still the durable record, no
        # executor stamp, attestation state intact.
        op = uj.read_pending_op(install)
        assert op is not None and op.run_id == newer_run_id
        assert op.owner_pid == 0
        assert op.owner_kind == "tool-arm"
        assert op.nonce_consumed is True
        assert op.confirmed_by_human is True

    async def test_spawn_seam_passes_when_marker_run_id_matches_verified_op(
        self, drain_mgr, install, scripts_dir, spawn_calls
    ) -> None:
        """M-2 pass side (the pair to the mismatch refusal above): marker
        run_id == pending_op run_id on a verified arm → the pre-spawn guard
        PASSES, the spawn fires WITH the F2 attestation, and the post-spawn
        owner stamp lands on the SAME matching op."""
        run_id = "r-drain-live-match"
        uj.lock_acquire(install, run_id)
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id=run_id, kind="promote", env="live", target="1.2.4",
                armed_by_instance="inst-drain-live-match",
                nonce="CONFIRM-MATCH1234",
                nonce_consumed=True,
                confirmed_by_human=True,
                confirmed_source="my-discord-bot:789",
            ),
        )
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-live-match", "kind": "promote",
             "env": "live", "run_id": run_id, "target": "1.2.4"},
        )
        assert await drain_mgr.drain_pending_system_execution(iid) is True
        [call] = spawn_calls
        assert call["argv"] == [
            "bash", str(scripts_dir / "promote.sh"), "live",
            "--version", "1.2.4",
            "--f2-verified-closed",
        ]
        assert call["extra_env"]["ENSEMBLE_UPGRADE_LIVE"] == "1"
        assert call["extra_env"]["F2_VERIFIED_NOTE"] == f"my-discord-bot:789:{run_id}"
        # Matching run: the owner stamp lands on the SAME op.
        op = uj.read_pending_op(install)
        assert op is not None and op.run_id == run_id
        assert op.owner_pid == self.EXECUTOR_PID
        assert op.owner_kind == "executor"

    async def test_spawn_seam_enqueues_into_sweep_reaper_queue(
        self, drain_mgr, install, scripts_dir, spawn_calls
    ) -> None:
        """Item 2: EVERY armed executor is enqueued into the sweep service's
        reaper queue — UNCONDITIONALLY (no is_verified_arm gate; the
        unverified exit-78 case is the observability point). The service is
        REAL (constructed, not started — enqueue is queue-only); the spawn
        seam stays patched (daemon.tools.upgrade_journal.spawn_executor,
        NEVER subprocess.Popen — P2.2 gotcha)."""
        from daemon.services.upgrade_journal_sweep import (
            UpgradeJournalSweepService,
        )

        run_id = "r-drain-reap-1"
        uj.lock_acquire(install, run_id)
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id=run_id, kind="restart", env="demo", reason="nightly",
                armed_by_instance="inst-drain-reap",
            ),
        )
        sweep = UpgradeJournalSweepService(install)
        drain_mgr._upgrade_journal_sweep = sweep
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-reap", "kind": "restart", "env": "demo",
             "run_id": run_id, "reason": "nightly"},
        )
        assert await drain_mgr.drain_pending_system_execution(iid) is True
        job = sweep._reaper_queue.get_nowait()
        assert job.pid == self.EXECUTOR_PID
        assert job.install_dir == install
        assert job.run_id == run_id
        # argv_summary is bounded at 80 chars/item (plan: ReaperJob contract)
        assert all(len(item) <= 80 for item in job.argv_summary)
        assert job.argv_summary[0] == "bash"
        assert job.argv_summary[1] == str(scripts_dir / "restart.sh")[:80]
        # No sweep wired (getattr None) → drain still succeeds.
        drain_mgr._upgrade_journal_sweep = None
        iid2 = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-reap-2", "kind": "restart", "env": "demo",
             "run_id": run_id, "reason": "nightly"},
        )
        assert await drain_mgr.drain_pending_system_execution(iid2) is True

    async def test_spawn_seam_enqueue_failure_never_raises(
        self, drain_mgr, install, scripts_dir, spawn_calls
    ) -> None:
        """The never-raises contract holds through a broken reaper: a
        raising enqueue is logged, the drain still returns True, the spawn
        already happened."""
        class _Broken:
            def enqueue_reaper(self, *a, **k):
                raise RuntimeError("queue exploded")

        run_id = "r-drain-reap-broken"
        uj.lock_acquire(install, run_id)
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id=run_id, kind="restart", env="demo", reason="nightly",
                armed_by_instance="inst-drain-broken",
            ),
        )
        drain_mgr._upgrade_journal_sweep = _Broken()
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-broken", "kind": "restart", "env": "demo",
             "run_id": run_id, "reason": "nightly"},
        )
        assert await drain_mgr.drain_pending_system_execution(iid) is True
        assert len(spawn_calls) == 1  # spawn happened; enqueue failure logged

    async def test_unknown_kind_refused_no_spawn(
        self, drain_mgr, install, scripts_dir, spawn_calls
    ) -> None:
        uj.lock_acquire(install, "r-drain-unknown")
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-3", "kind": "hibernate", "env": "demo",
             "run_id": "r-drain-unknown"},
        )
        assert await drain_mgr.drain_pending_system_execution(iid) is False
        assert spawn_calls == []  # refused — nothing spawned
        assert uj.lock_dir(install).exists()  # journal/lock untouched
        # … and the marker is still consumed (never retried blindly).
        assert iid not in drain_mgr._pending_system_executions

    async def test_no_marker_returns_false(self, drain_mgr) -> None:
        assert await drain_mgr.drain_pending_system_execution("inst-none") is False

    async def test_spawn_extra_env_composes_to_allowlist_only(
        self, drain_mgr, install, scripts_dir, spawn_calls, monkeypatch
    ) -> None:
        """Bridge from drain to the REAL executor env: the extra_env the
        drain passes is exactly what spawn_executor merges over the
        allowlist — poison the ambient env and confirm the composition a
        real child would receive excludes every non-allowlisted var."""
        monkeypatch.setenv("ENSEMBLE_UPGRADE_LIVE", "1")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test-do-not-leak")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-do-not-leak")
        # Fixture completion (v0.15.3 P1 Item 1 — NOT a pin flip): the drain
        # now refuses a spawn with no durable pending_op (R-M5-2 guard), so
        # the fixture mirrors production arming, which ALWAYS writes the op
        # (upgrade_tools.py write_pending_op) before setting the marker. The
        # pins below (poison strip :3423-3434, allowed-set :3439-3444) are
        # byte-identical to their pre-v0.15.3 form.
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id="r-drain-env-1", kind="restart", env="demo", reason="env",
                armed_by_instance="inst-drain-4",
            ),
        )
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-4", "kind": "restart", "env": "demo",
             "run_id": "r-drain-env-1", "reason": "env"},
        )
        assert await drain_mgr.drain_pending_system_execution(iid) is True
        [call] = spawn_calls
        composed = uj.executor_env(call["extra_env"])
        assert "ENSEMBLE_UPGRADE_LIVE" not in composed
        assert "OPENAI_API_KEY" not in composed
        assert "ANTHROPIC_API_KEY" not in composed
        assert composed["INSTALL_DIR"] == str(install)
        assert composed["PORT"] == "7979"
        allowed = (
            set(uj.EXECUTOR_ENV_ALLOWLIST)
            | {"INSTALL_DIR", "PORT"}
            | {k for k in os.environ if k.startswith(uj.EXECUTOR_ENV_PREFIXES)}
        )
        assert set(composed) <= allowed

    async def test_spawn_executor_systemd_unavailable_caught_at_drain_seam(
        self, drain_mgr, install, scripts_dir, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Re-land: the drain-seam NARROW handler for
        ``uj.ExecutorSystemdUnavailable`` (architecture-recommendation.md
        §5.3 :115 / ruling R6, originally landed in
        ``27b48af20`` + stripped by ``d1a771253``).

        End-to-end pin: spawn_executor raises
        ``ExecutorSystemdUnavailable`` (after journaling ``refusal``
        with the ``executor-systemd-unavailable`` token, mirroring
        the REAL spawn seam at ``upgrade_journal.py:2121-2145``).
        The drain's narrow handler catches it BEFORE the broad
        ``except Exception`` — drain returns ``False``, never raises,
        loud warning logged, marker consumed (one shot per armed op),
        pending_op falls through to the spawn-seam journal-closed
        state (no ``expires_at + RECONCILE_GRACE_S`` wait).

        Without the narrow handler, the broad except catches the
        exception, the loud-warning + narrow ``return False`` path is
        skipped, the "drain failed" wording fires instead — the
        designed loud-refusal-preserving path is lost.
        """
        run_id = "r-drain-sysd-unavail-1"
        uj.lock_acquire(install, run_id)  # the tool-acquired arm lock
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id=run_id, kind="promote", env="demo",
                target="1.2.3", armed_by_instance="inst-drain-sysd",
            ),
        )
        iid = self._arm(
            drain_mgr, install, scripts_dir,
            {"instance_id": "inst-drain-sysd", "kind": "promote", "env": "demo",
             "run_id": run_id, "target": "1.2.3"},
        )

        # Patch spawn_executor to mimic the LOUD refusal path: journal
        # the refusal event with the executor-systemd-unavailable
        # token (mirror of ``_refuse_systemd_unavailable`` at
        # ``upgrade_journal.py:2121-2145``), THEN raise.
        def _loud_refusal_spawn(
            argv, install_dir, extra_env=None, *, run_id=None,
            unit_prefix: str = "ensemble-upgrade-",
            unit_properties=None,
            identity_stamper=None,  # D3-E3: accepted, never reached (refusal raises first)
        ):
            from daemon.tools.upgrade_journal import ExecutorSystemdUnavailable
            detail = (
                "executor spawn refused: systemd transient unit "
                "unavailable on a unit-managed host — NO legacy "
                "setsid fallback (kill-class guard); reason: bus-down"
            )
            uj.journal_history_append(
                install_dir,
                "refusal",
                f"{detail} (reason={uj.EXECUTOR_SYSTEMD_UNAVAILABLE_TOKEN})",
            )
            raise ExecutorSystemdUnavailable(detail)

        monkeypatch.setattr(uj, "spawn_executor", _loud_refusal_spawn)

        # The drain's narrow handler catches the raised
        # ExecutorSystemdUnavailable BEFORE the broad except:
        result = await drain_mgr.drain_pending_system_execution(iid)
        # Never-raises contract preserved (the broad except is a
        # safety net; the narrow handler is the loud-refusal path).
        assert result is False, (
            "drain MUST return False on loud refusal, never raise "
            "(narrow handler returns False; broad except is unreachable "
            "for ExecutorSystemdUnavailable)"
        )
        # Marker is consumed (one shot per armed op — the brief says
        # the marker stays consumed even on loud refusal).
        assert iid not in drain_mgr._pending_system_executions
        # The journal carries the refusal event with the
        # executor-systemd-unavailable token (spawn_executor journals
        # before raising — pin the end-to-end shape).
        events = uj.journal_read(install)["history"]
        refusal_entries = [
            e for e in events
            if e["event"] == "refusal"
            and uj.EXECUTOR_SYSTEMD_UNAVAILABLE_TOKEN in (e.get("detail") or "")
        ]
        assert refusal_entries, (
            f"drain-seam test: refusal journal entry missing "
            f"executor-systemd-unavailable token; got events={events!r}"
        )
        # The arm lock state on the promote lane: promote.sh is
        # designed to re-acquire the lock at its preflight, so the
        # drain releases BEFORE the spawn call (manager.py:4495).
        # On the loud-refusal path the spawn never happens, so the
        # lock stays released — promote.sh would have to re-acquire
        # at its preflight (it won't run on this path). The
        # assertion is the structural pin that the narrow handler
        # did NOT release the lock in addition to what the
        # pre-spawn promote branch already did.
        assert not uj.lock_dir(install).exists()


# ═══════ phase 6 arm-time provenance — verifier-fix legs (W-1/W-3) ═══════════
#
# The independent verifier's 2026-10-30 iteration-1 review found three
# load-bearing branches of the scripts-dir provenance guard with ZERO executed
# coverage, plus an unguarded exception source inside the arm's lock window.
# These legs drive the REAL `system_upgrade` arm path (Pack I's seam probe
# cannot see the caller-side carve-out — it lives inline in the arm):
#
#   W-1  a probe that cannot RUN degrades to a refusal and the pipeline lock
#        is RELEASED (before the fix the exception unwound the arm's generic
#        `except Exception`, which releases nothing → orphaned lock until the
#        300 s stale-break);
#   W-3a floor-unset on an EXPLICITLY pinned dir REFUSES (D6-10/D-31);
#   W-3b the caller's fallback-dir downgrade: an EPHEMERAL (unpinned) dir
#        that the guard refuses only WARNS, and the arm proceeds;
#   W-3c a pinned dir with no lib.sh REFUSES as `scripts-dir-unusable`.
#
# Every leg also asserts the ARM-ROW SIDE-EFFECT (the `arm-scripts-provenance`
# journal row): a verdict that never reaches the journal is not provenance.


def _pinned_scripts(tmp_path: Path, *, stamp: str | None = "deadbeef",
                    lib: bool = True, promote: bool = True,
                    git_shaped: bool = False) -> Path:
    """A scratch pinned scripts dir. ``git_shaped`` plants a bare ``.git``
    entry — enough for the guard's git-SHAPE classification without needing a
    real repository (the probe itself is stubbed or raising in these legs).
    Also lays out the stop-script sibling one level up (present + executable)
    — Check 1b of the arm preflight requires it, so provenance legs that mean
    to reach Check 4 get the full layout (the sibling-gate legs build their
    own trees)."""
    d = tmp_path / "pinned-scripts" / "upgrade"
    d.mkdir(parents=True, exist_ok=True)
    if lib:
        (d / "lib.sh").write_text(
            "#!/usr/bin/env bash\n"
            + (f"PIPELINE_SCRIPTS_REV={stamp}\n" if stamp is not None else ""),
            encoding="utf-8",
        )
    if promote:
        (d / "promote.sh").write_text(
            "#!/usr/bin/env bash\n# fixture promote.sh (never executed here)\n",
            encoding="utf-8",
        )
    if git_shaped:
        (d / ".git").mkdir()
    sibling = d.parent / "stop-ensemble.sh"
    sibling.write_text(
        "#!/usr/bin/env bash\n# fixture stop-ensemble.sh (never executed)\n",
        encoding="utf-8",
    )
    sibling.chmod(0o755)
    return d


def _fake_probe(rev_rc: int = 0, rev: str = "deadbeef" * 5,
                status_rc: int = 0, status: str = ""):
    """A hermetic stand-in for ``uj.bounded_git_probe`` (no git dependency)."""

    def _probe(cwd, *args):
        if args[:1] == ("rev-parse",):
            return rev_rc, (rev + "\n" if rev_rc == 0 else ""), ""
        if args[:1] == ("status",):
            return status_rc, status, ""
        return 128, "", "unexpected probe in this fixture"

    return _probe


def _prov_rows(install: Path) -> list[dict]:
    history = uj.journal_read(install).get("history") or []
    return [r for r in history if r.get("event") == "arm-scripts-provenance"]


async def _arm_demo_promote(tools, version: str = "1.2.3") -> str:
    return await tools["system_upgrade"].ainvoke(
        {"target_env": "demo", "version": version, "dry_run": False}
    )


class TestArmtimeRollbackTargetInvariant:
    """AC-D5-14 (self-service-promote Wave 3, LD-3): at ARM, pre-nonce,
    the would-be rollback target (the current symlink's release) must be
    present ∧ not quarantined ∧ rollback_safe — else a NAMED refusal
    (never a mid-ceremony halt-for-human for this class). The nonce is
    NOT burned, the lock is released, nothing is armed."""

    async def test_d5_14_not_rollback_safe_refuses_pre_nonce(
        self, harness
    ) -> None:
        tools, markers, install = harness
        # the would-be rollback target (current -> 1.2.2) declares
        # rollback_safe:false — the ceremony could never auto-recover
        _write_manifest(install, "1.2.2", rollback_safe=False)
        out = await _arm_demo_promote(tools)
        assert _refusal_reason(out) == "rollback-target-not-rollback-safe", out
        assert "1.2.2" in out, out
        # pre-nonce: nothing armed, no pending_op, lock released
        assert markers == []
        assert uj.journal_read(install).get("pending_op") is None
        assert not uj.lock_dir(install).exists()

    async def test_d5_14_quarantined_refuses_pre_nonce(
        self, harness
    ) -> None:
        tools, markers, install = harness
        uj.journal_update_field(install, "quarantined", ["1.2.2"])
        out = await _arm_demo_promote(tools)
        assert _refusal_reason(out) == "rollback-target-quarantined", out
        assert markers == []
        assert uj.journal_read(install).get("pending_op") is None
        assert not uj.lock_dir(install).exists()

    async def test_d5_14_missing_release_dir_refuses_pre_nonce(
        self, harness, tmp_path: Path
    ) -> None:
        tools, markers, install = harness
        # a DANGLING current symlink (the release dir is gone)
        import shutil

        shutil.rmtree(install / "releases" / "1.2.2")
        out = await _arm_demo_promote(tools)
        assert _refusal_reason(out) == "rollback-target-missing", out
        assert markers == []
        assert uj.journal_read(install).get("pending_op") is None
        assert not uj.lock_dir(install).exists()

    async def test_d5_14_safe_target_still_arms(
        self, harness, no_spawn
    ) -> None:
        """The control: a present, unquarantined, rollback_safe would-be
        target does NOT trip the invariant (the arm proceeds — the
        existing armed legs rely on this and stay green)."""
        tools, markers, install = harness
        out = await _arm_demo_promote(tools)
        assert "UPGRADE ARMED" in out
        assert markers, "the arm must have proceeded"


class TestScriptsDirProvenanceArmPath:
    """The four executed legs the verifier found missing (W-1/W-3)."""

    async def test_w1_probe_error_refuses_and_releases_the_lock(
        self, harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """W-1: ``bounded_git_probe`` RAISES (absent git / 30 s bound). The
        guard must degrade to a refusal — never the arm's generic
        ``Error: system_upgrade failed:`` string — and the pipeline lock
        acquired at arm time must be GONE (the defect's orphaned-lock
        consequence: a `pipeline-busy` refusal on every retry until the 300 s
        stale-break)."""
        tools, markers, install = harness
        pinned = _pinned_scripts(tmp_path, stamp="deadbeef", git_shaped=True)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(pinned))

        real_run = uj.subprocess.run

        def _boom(argv, *a, **k):
            if isinstance(argv, (list, tuple)) and argv and str(argv[0]).endswith("git"):
                raise subprocess.TimeoutExpired(cmd="git", timeout=30)
            return real_run(argv, *a, **k)

        monkeypatch.setattr(uj.subprocess, "run", _boom)

        out = await _arm_demo_promote(tools)
        assert _refusal_reason(out) == "stale-scripts-dir", out
        assert str(pinned) in out, f"the pinned dir did not take effect: {out}"
        assert "git-probe-error" in out, out
        assert not out.startswith("Error: system_upgrade failed"), (
            "the probe exception escaped to the arm's generic handler (W-1 "
            f"regression): {out}"
        )
        # side-effects: no lock, nothing armed, no executor marker
        assert not uj.lock_dir(install).exists(), "orphaned pipeline lock (W-1)"
        assert uj.journal_read(install).get("pending_op") is None
        assert markers == []
        rows = _prov_rows(install)
        assert rows, "the arm-scripts-provenance row is missing (journal-always)"
        assert "verdict=refuse" in rows[-1]["detail"], rows[-1]
        assert "git-probe-error" in rows[-1]["detail"], rows[-1]

    async def test_w3a_floor_unset_on_an_explicit_pin_refuses(
        self, harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """W-3a: an EXPLICITLY pinned git-shaped dir while the shipped floor is
        UNSET (the pre-release state, D-31) REFUSES fail-closed — the loud
        runtime backstop for a mis-made release — and releases the lock."""
        tools, markers, install = harness
        pinned = _pinned_scripts(tmp_path, stamp="deadbeef", git_shaped=True)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(pinned))
        monkeypatch.setattr(ut, "PIPELINE_SCRIPTS_FLOOR_COMMIT", "")
        monkeypatch.setattr(uj, "bounded_git_probe", _fake_probe())

        out = await _arm_demo_promote(tools)
        assert _refusal_reason(out) == "stale-scripts-dir", out
        assert str(pinned) in out, f"the pinned dir did not take effect: {out}"
        assert "floor-unset" in out, out
        assert not uj.lock_dir(install).exists()
        assert markers == []
        rows = _prov_rows(install)
        assert rows and "verdict=refuse" in rows[-1]["detail"], rows
        assert "floor-unset" in rows[-1]["detail"], rows[-1]

    async def test_w3b_fallback_dir_downgrades_refusal_to_warning(
        self, harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """W-3b: the CALLER's carve-out. With NO explicit pin the dir is a
        FALLBACK resolution, so a guard refusal is downgraded to a WARNING
        (§4.2 backward compatibility) — the arm PROCEEDS, and both the arm
        row and the tool's output say `verdict=warn` + `fallback-dir`."""
        tools, markers, install = harness
        fallback = _pinned_scripts(tmp_path, stamp=None, git_shaped=True)
        monkeypatch.delenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", raising=False)
        monkeypatch.setattr(ut, "_resolve_scripts_dir", lambda _d: fallback)
        monkeypatch.setattr(ut, "PIPELINE_SCRIPTS_FLOOR_COMMIT", "")
        monkeypatch.setattr(uj, "bounded_git_probe", _fake_probe())

        out = await _arm_demo_promote(tools)
        assert "UPGRADE ARMED" in out, out
        assert str(fallback) in out, f"the fallback dir was not judged: {out}"
        assert "verdict=warn" in out, out
        assert "fallback-dir" in out, out
        rows = _prov_rows(install)
        assert rows and "verdict=warn" in rows[-1]["detail"], rows
        assert "fallback-dir" in rows[-1]["detail"], rows[-1]
        assert "refusal downgraded to WARNING" in rows[-1]["detail"], rows[-1]
        # the arm really happened (the downgrade is not a silent no-op)
        assert uj.journal_read(install).get("pending_op") is not None
        assert markers, "the executor marker is missing on a successful arm"

    async def test_w3c_scripts_dir_unusable_refuses(
        self, harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """W-3c: a dir that is not a scripts tree (no lib.sh) REFUSES as
        `scripts-dir-unusable` — the guard's first branch, previously with zero
        executed coverage.

        REACHABILITY (recorded, D-42): `_resolve_scripts_dir` itself requires
        lib.sh, so through the resolver this branch is reachable only via a
        TOCTOU (lib.sh removed between resolution and the guard) or a future
        caller that does not pre-filter; the CALLER's handling — refusal token,
        lock release, journal row — is what this leg pins, and it is identical
        whichever way the state arises."""
        tools, markers, install = harness
        pinned = _pinned_scripts(tmp_path, lib=False, git_shaped=False)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(pinned))
        monkeypatch.setattr(ut, "_resolve_scripts_dir", lambda _d: pinned)
        monkeypatch.setattr(uj, "bounded_git_probe", _fake_probe())

        out = await _arm_demo_promote(tools)
        assert _refusal_reason(out) == "stale-scripts-dir", out
        assert str(pinned) in out, f"the pinned dir did not take effect: {out}"
        assert "scripts-dir-unusable" in out, out
        assert not uj.lock_dir(install).exists()
        assert markers == []
        rows = _prov_rows(install)
        assert rows and "verdict=refuse" in rows[-1]["detail"], rows
        assert "scripts-dir-unusable" in rows[-1]["detail"], rows[-1]


# ══════════════════════════════════════════════════════════════════════════
# D4-b (self-service-promote Wave 5, §2.6): the ARM-TIME READER — the
# scripts-pin SELF-ADVANCE. AC-D4-1/-2/-3 + AC-D4-4/-7 (the coverage and
# parity halves). Real git fixtures in tmp (the pin "worktree" is a plain
# clone — the advance is a worktree-local HEAD move, never a fetch).
# ══════════════════════════════════════════════════════════════════════════

_FAMILY_CONTENTS = {
    rel: f"#!/usr/bin/env bash\n# fixture family member {rel}\n"
    for rel in uj.EXECUTOR_FAMILY_PATHS
}
_FAMILY_CONTENTS["scripts/upgrade/lib.sh"] = (
    "#!/usr/bin/env bash\nPIPELINE_SCRIPTS_REV={rev}\n"
)


def _git(*args, cwd: Path) -> str:
    r = subprocess.run(
        ["git", "-C", str(cwd), *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    assert r.returncode == 0, (args, r.stderr.decode()[:300])
    return r.stdout.decode().strip()


def _build_pin_fixture(tmp_path: Path, *, stamp: str = "a" * 40) -> dict:
    """A real git repo shaped like the scripts pin: a HEAD line carrying an
    OLDER family copy (behind the floor by construction — no shared
    history with the floor line) + a floor commit F + a target T (a
    descendant of F, all 17 family paths present). Returns
    ``{"pin": pin_scripts_dir, "floor": F, "target": T, "manifest": …}``
    with a manifest whose maps hash the family content AT T."""
    pin = tmp_path / "pin-repo"
    pin.mkdir()
    _git("init", "-q", "-b", "main", cwd=pin)
    # the HEAD line: an OLDER family copy (the pin's current stale state —
    # scripts/upgrade PRESENT with an old stamp, so the dir resolves and
    # the guard's stamp parse works)
    for rel in uj.EXECUTOR_FAMILY_PATHS:
        p = pin / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            _FAMILY_CONTENTS[rel].format(rev="0" * 40), encoding="utf-8"
        )
        p.chmod(0o755)
    _git("add", "-A", cwd=pin)
    _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
         "-m", "stale base (older family copy)", cwd=pin)
    # the floor→target line on an ORPHAN branch (no shared history with
    # HEAD ⇒ HEAD does not contain the floor — the behind-floor class)
    _git("checkout", "-q", "--orphan", "lane", cwd=pin)
    for rel in uj.EXECUTOR_FAMILY_PATHS:
        p = pin / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(_FAMILY_CONTENTS[rel].format(rev=stamp), encoding="utf-8")
        p.chmod(0o755)
    _git("add", "-A", cwd=pin)
    _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
         "-m", "floor: the family lands", cwd=pin)
    floor = _git("rev-parse", "HEAD", cwd=pin)
    # the target commit T: a descendant of F with one family file changed
    changed = "scripts/upgrade/promote.sh"
    (pin / changed).write_text(
        _FAMILY_CONTENTS[changed].format(rev=stamp)
        + "# target-commit change\n", encoding="utf-8",
    )
    _git("add", "-A", cwd=pin)
    _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
         "-m", "target", cwd=pin)
    target = _git("rev-parse", "HEAD", cwd=pin)
    # back to the stale HEAD line (the pin sits BEHIND the floor)
    _git("checkout", "-q", "main", cwd=pin)
    # the payload manifest: sha256 maps over the family AT T
    import hashlib

    scripts_map: dict[str, str] = {}
    slice_map: dict[str, str] = {}
    for rel in uj.EXECUTOR_FAMILY_PATHS:
        blob = subprocess.run(
            ["git", "-C", str(pin), "show", f"{target}:{rel}"],
            stdout=subprocess.PIPE, check=True,
        ).stdout
        sha = hashlib.sha256(blob).hexdigest()
        if rel.startswith("scripts/"):
            scripts_map[rel[len("scripts/"):]] = sha
        else:
            slice_map[rel] = sha
    manifest = {
        "source_commit": target,
        "scripts_manifest": scripts_map,
        "daemon_slice_manifest": slice_map,
    }
    return {
        "pin": pin / "scripts" / "upgrade", "floor": floor,
        "target": target, "manifest": manifest,
    }


class TestScriptsPinSelfAdvance:
    """The D4-b reader, unit level (the guard itself is UNCHANGED — these
    legs exercise ``scripts_pin_self_advance`` directly)."""

    def test_ac_d4_1_behind_and_local_advances_to_target(self, tmp_path):
        fx = _build_pin_fixture(tmp_path)
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=fx["manifest"],
        )
        assert status == "advanced", (status, detail)
        assert "coverage=empty" in detail and "parity=byte-identical" in detail
        head = _git("rev-parse", "HEAD", cwd=fx["pin"])
        assert head == fx["target"], "pin HEAD did not move to T"
        # the advance left a CLEAN tree (diff-index quiet)
        r = subprocess.run(
            ["git", "-C", str(fx["pin"]), "diff-index", "--quiet", "HEAD"],
        )
        assert r.returncode == 0

    def test_ac_d4_2_target_absent_is_unavailable_with_exact_command(
        self, tmp_path
    ):
        fx = _build_pin_fixture(tmp_path)
        ghost = "e" * 40
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=ghost, manifest=None,
        )
        assert status == "unavailable", (status, detail)
        assert "NOT present" in detail
        assert f"git -C {fx['pin'].parents[1]} fetch origin" in detail, (
            f"the exact hand command is missing: {detail}"
        )
        assert f"checkout --detach {ghost}" in detail

    def test_ac_d4_3_non_git_pin_is_never_eligible(self, tmp_path):
        plain = _pinned_scripts(tmp_path, stamp="deadbeef", git_shaped=False)
        # the GUARD on a non-git dir: arm/warn, NEVER refuse (F12 intact)
        verdict, _detail = ut.scripts_dir_provenance_verdict(
            plain, floor_commit="f" * 40,
        )
        assert verdict == "arm"
        # the ADVANCE on the same dir: not-eligible (HEAD unresolvable)
        status, detail = ut.scripts_pin_self_advance(
            plain, "f" * 40, target_commit="e" * 40, manifest=None,
        )
        assert status == "not-eligible", (status, detail)

    def test_pin_at_or_after_floor_is_not_eligible(self, tmp_path):
        fx = _build_pin_fixture(tmp_path)
        # advance the pin ONCE, then attempt again: now at-or-after floor
        status, _ = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=fx["manifest"],
        )
        assert status == "advanced"
        status2, detail2 = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=fx["manifest"],
        )
        assert status2 == "not-eligible", (status2, detail2)

    def test_ac_d4_7_target_missing_a_family_path_refuses(self, tmp_path):
        fx = _build_pin_fixture(tmp_path)
        pin = fx["pin"].parents[1]
        # a target line where one family member was DELETED after the floor
        _git("checkout", "-q", "lane", cwd=pin)
        _git("rm", "-q", "scripts/upgrade/status.sh", cwd=pin)
        _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
             "-m", "drop a family member", cwd=pin)
        holed = _git("rev-parse", "HEAD", cwd=pin)
        _git("checkout", "-q", "main", cwd=pin)
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"], target_commit=holed,
            manifest={"source_commit": holed},
        )
        assert status == "unavailable", (status, detail)
        assert "NON-EMPTY" in detail and "status.sh" in detail

    def test_ac_d4_4_parity_mismatch_is_drift(self, tmp_path):
        fx = _build_pin_fixture(tmp_path)
        bad = dict(fx["manifest"])
        bad["scripts_manifest"] = dict(fx["manifest"]["scripts_manifest"])
        bad["scripts_manifest"]["upgrade/lib.sh"] = "0" * 64
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=bad,
        )
        assert status == "drift", (status, detail)
        assert "scripts-pin-drift" in detail
        # the pin was NOT moved (the drift refusal precedes the checkout)
        assert _git("rev-parse", "HEAD", cwd=fx["pin"]) != fx["target"]

    def test_m4_lock_namespace_is_the_shell_mkdir_dir(
        self, tmp_path
    ):
        """Review-fix m4 (2026-11-20): the arm-time advance takes the SAME
        lock namespace as the stage lane (executor_family.sh) — the mkdir
        DIR `<pin_root>.scripts-advance.lock.d`, NOT a private fcntl file
        (the shell lane cannot flock — lib.sh's Bash-3.2/BSD constraint —
        so the dir IS the shared protocol). A HELD dir ⇒ unavailable; a
        successful advance releases it; the OLD `.scripts-advance.lock`
        file namespace is GONE."""
        fx = _build_pin_fixture(tmp_path)
        pin_root = fx["pin"].parents[1]
        lock_dir = pin_root.parent / f"{pin_root.name}.scripts-advance.lock.d"
        lock_dir.mkdir()
        (lock_dir / "owner").write_text("999999\n", encoding="utf-8")
        os.utime(lock_dir)  # fresh ⇒ NOT stale-breakable
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=fx["manifest"],
        )
        assert status == "unavailable", (status, detail)
        assert "advance lock HELD" in detail, detail
        assert lock_dir.exists(), "a foreign-held lock dir must survive"
        # remove the holder → the advance proceeds and RELEASES the lock
        import shutil

        shutil.rmtree(lock_dir)
        status2, detail2 = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=fx["manifest"],
        )
        assert status2 == "advanced", (status2, detail2)
        assert not lock_dir.exists(), "lock dir must be released after use"
        assert not (pin_root.parent / f"{pin_root.name}.scripts-advance.lock"
                    ).exists(), "the old fcntl file namespace must be gone"

    def test_major4_stale_break_refuses_on_a_live_owner(
        self, tmp_path
    ):
        """Cycle-2 MAJOR-4 (2026-11-20): the m4 stale-break gated on the
        DIR MTIME ALONE (frozen since mkdir — no heartbeat refresh
        existed), so a long LIVE checkout's lock crossed 300s and was
        rmtree'd from under its holder (two lanes moved HEAD
        concurrently). The steal is now LIVENESS-GATED: a lock whose
        owner file names a LIVE pid is NEVER stolen — even with BOTH
        clocks (dir mtime + heartbeat) forced >300s stale."""
        import time as _time

        fx = _build_pin_fixture(tmp_path)
        pin_root = fx["pin"].parents[1]
        lock_dir = pin_root.parent / f"{pin_root.name}.scripts-advance.lock.d"
        lock_dir.mkdir()
        (lock_dir / "owner").write_text(f"{os.getpid()}\n", encoding="utf-8")
        stale = _time.time() - 400
        os.utime(lock_dir, (stale, stale))          # dir mtime >300s stale
        (lock_dir / "heartbeat").write_text("0\n", encoding="utf-8")
        os.utime(lock_dir / "heartbeat", (stale, stale))  # heartbeat stale
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=fx["manifest"],
        )
        assert status == "unavailable", (status, detail)
        assert "advance lock HELD" in detail, detail
        assert "LIVE owner" in detail, detail
        assert lock_dir.exists(), "a LIVE owner's lock dir must survive"
        assert (lock_dir / "owner").read_text(
            encoding="utf-8").strip() == str(os.getpid()), (
            "the live owner's lock dir must be UNTOUCHED"
        )
        assert _git("rev-parse", "HEAD", cwd=fx["pin"]) != fx["target"], (
            "the pin must not move under a live owner's lock"
        )

    def test_major4_stale_break_steals_from_a_dead_owner(
        self, tmp_path
    ):
        """MAJOR-4 direction 2: a DEAD owner with BOTH clocks >300s stale
        IS still stale-breakable — the fix tightens the steal, it does
        not disable it (a crashed holder's lock must not wedge the
        advance forever)."""
        import subprocess
        import time as _time

        dead = subprocess.Popen(["true"])   # exits immediately
        dead.wait()
        fx = _build_pin_fixture(tmp_path)
        pin_root = fx["pin"].parents[1]
        lock_dir = pin_root.parent / f"{pin_root.name}.scripts-advance.lock.d"
        lock_dir.mkdir()
        (lock_dir / "owner").write_text(f"{dead.pid}\n", encoding="utf-8")
        (lock_dir / "heartbeat").write_text("0\n", encoding="utf-8")
        stale = _time.time() - 400
        # stamp BOTH clocks stale — dir mtime LAST: creating a file inside
        # the dir bumps the dir mtime, so the utime order matters
        os.utime(lock_dir / "heartbeat", (stale, stale))
        os.utime(lock_dir, (stale, stale))
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=fx["manifest"],
        )
        assert status == "advanced", (status, detail)
        assert not lock_dir.exists(), "the stolen lock must be released"
        assert _git("rev-parse", "HEAD", cwd=fx["pin"]) == fx["target"]

    def test_major4_dead_owner_but_fresh_clock_refuses(
        self, tmp_path
    ):
        """MAJOR-4 discrimination: a DEAD owner alone is NOT enough —
        a fresh heartbeat (or fresh dir mtime) means the holder died a
        moment ago and the lock is not yet stale-breakable; both clocks
        must exceed 300s."""
        import subprocess
        import time as _time

        dead = subprocess.Popen(["true"])
        dead.wait()
        fx = _build_pin_fixture(tmp_path)
        pin_root = fx["pin"].parents[1]
        lock_dir = pin_root.parent / f"{pin_root.name}.scripts-advance.lock.d"
        lock_dir.mkdir()
        (lock_dir / "owner").write_text(f"{dead.pid}\n", encoding="utf-8")
        (lock_dir / "heartbeat").write_text("0\n", encoding="utf-8")
        stale = _time.time() - 400
        # the heartbeat stays FRESH (a holder that was refreshing and just
        # died — the refresher's last stamp); the dir mtime is stale —
        # utime the dir LAST (heartbeat creation bumps the dir mtime)
        os.utime(lock_dir / "heartbeat", (_time.time(), _time.time()))
        os.utime(lock_dir, (stale, stale))
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=fx["manifest"],
        )
        assert status == "unavailable", (status, detail)
        assert "advance lock HELD" in detail, detail
        assert "not yet stale-breakable" in detail, detail
        assert lock_dir.exists(), "a not-yet-stale lock must survive"

    def test_d11_dirty_pin_tree_is_refused_never_moved(
        self, tmp_path
    ):
        """Review-fix d11 (2026-11-20): §2.6(b) fail-closed — a DIRTY
        operator-owned pin worktree is REFUSED (checkout --detach only on
        a clean tree); the lock is still released; HEAD does not move."""
        fx = _build_pin_fixture(tmp_path)
        pin_root = fx["pin"].parents[1]
        (fx["pin"] / "lib.sh").write_text(
            "# operator's local edit\n", encoding="utf-8",
        )
        head_before = _git("rev-parse", "HEAD", cwd=fx["pin"])
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=fx["manifest"],
        )
        assert status == "unavailable", (status, detail)
        assert "DIRTY" in detail, detail
        assert _git("rev-parse", "HEAD", cwd=fx["pin"]) == head_before
        assert (fx["pin"] / "lib.sh").read_text(
            encoding="utf-8") == "# operator's local edit\n"
        lock_dir = pin_root.parent / f"{pin_root.name}.scripts-advance.lock.d"
        assert not lock_dir.exists(), "the advance lock must be released"

    def test_ac_d4_4_manifest_disagreement_refuses_and_advanced_tree_matches_scripts_manifest(
        self, tmp_path
    ):
        """AC-D4-4 (cycle-3 E4 — previously UNPINNED; the gate: 'the
        advanced-tree gate is existence-only; no sha comparison vs
        scripts_manifest'). BOTH directions pinned: a payload manifest
        whose scripts_manifest entry DISAGREES with the target tree
        refuses with status 'drift' (HEAD never moves), and after a
        green advance every family file's WORKING-TREE bytes hash to the
        manifest's recorded sha256 — the advanced tree IS the shipped
        family, byte-for-byte, not merely present."""
        import hashlib

        fx = _build_pin_fixture(tmp_path)
        # (a) the drift refusal: ONE tampered manifest entry
        bad = dict(fx["manifest"])
        sm = dict(bad["scripts_manifest"])
        victim_key = next(iter(sm))
        sm[victim_key] = "f" * 64
        bad["scripts_manifest"] = sm
        head_before = _git("rev-parse", "HEAD", cwd=fx["pin"])
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=bad,
        )
        assert status == "drift", (status, detail)
        assert "scripts-pin-drift" in detail, detail
        assert _git("rev-parse", "HEAD", cwd=fx["pin"]) == head_before, (
            "a drift refusal must never move HEAD"
        )
        # (b) the green advance: the working tree == the manifest maps
        status2, detail2 = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=fx["manifest"],
        )
        assert status2 == "advanced", (status2, detail2)
        assert _git("rev-parse", "HEAD", cwd=fx["pin"]) == fx["target"]
        pin_root = fx["pin"].parents[1]  # fx["pin"] IS the scripts dir
        for rel in uj.EXECUTOR_FAMILY_PATHS:
            if rel.startswith("scripts/"):
                key = rel[len("scripts/"):]
                entry = fx["manifest"]["scripts_manifest"]
            else:
                key = rel
                entry = fx["manifest"]["daemon_slice_manifest"]
            want = entry[key]
            got = hashlib.sha256(
                (pin_root / rel).read_bytes()).hexdigest()
            assert got == want, (
                f"{rel}: working-tree {got[:12]}… != manifest "
                f"{want[:12]}… — the advanced tree diverged from the "
                "shipped family"
            )

    def test_manifest_without_source_commit_is_unavailable(self, tmp_path):
        fx = _build_pin_fixture(tmp_path)
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"], target_commit=None,
            manifest={"version": "9.9.9"},
        )
        assert status == "unavailable", (status, detail)
        assert "no sha-shaped source_commit" in detail

    @pytest.mark.parametrize("bad_owner", ["²", "0", "", "-5", "abc", "12a"])
    def test_owner_parsing_hardened_refuses_invalid_pids(self, tmp_path, bad_owner):
        """Item 5 polish: owner parsing requires isascii() and isdigit() and >0.
        Unicode digits ('²'), '0', '', negatives all refuse cleanly without ValueError."""
        fx = _build_pin_fixture(tmp_path)
        pin_root = fx["pin"].parents[1]
        lock_dir = pin_root.parent / f"{pin_root.name}.scripts-advance.lock.d"
        lock_dir.mkdir()
        (lock_dir / "owner").write_text(f"{bad_owner}\n", encoding="utf-8")
        stale = time.time() - 400
        os.utime(lock_dir, (stale, stale))
        may_steal, reason, _owner = ut._advance_lock_steal_verdict(lock_dir)
        assert not may_steal
        assert "holder cannot be attributed" in reason or "owner file is missing/unreadable" in reason

    @pytest.mark.parametrize("huge_owner", [
        "99999999999999999999",   # 20 digits — the OverflowError class (R3)
        "4194305",                # one ABOVE the 2^22 pid_max ceiling
        "00004194305",            # zero-padded — still above after int()
    ])
    def test_a3_out_of_range_pid_owner_refuses_never_raises(
        self, tmp_path, huge_owner,
    ):
        """Cycle-3 A3: an out-of-range pid can never name a real process
        and os.kill raises OverflowError (not ProcessLookupError) for it —
        the class that ESCAPED the never-raises contract (gate R3 item 4:
        '99999999999999999999' crashed scripts_pin_self_advance). The
        verdict now bounds the pid at the kernel pid_max ceiling
        (2^22 = 4194304): refuse, unattributable, no exception — both at
        the verdict level and through the full advance call."""
        import subprocess as _sp

        dead = _sp.Popen(["true"])
        dead.wait()
        fx = _build_pin_fixture(tmp_path)
        pin_root = fx["pin"].parents[1]
        lock_dir = pin_root.parent / f"{pin_root.name}.scripts-advance.lock.d"
        lock_dir.mkdir()
        (lock_dir / "owner").write_text(f"{huge_owner}\n",
                                        encoding="utf-8")
        (lock_dir / "heartbeat").write_text("0\n", encoding="utf-8")
        stale = time.time() - 400
        os.utime(lock_dir / "heartbeat", (stale, stale))
        os.utime(lock_dir, (stale, stale))
        # verdict level: refuses, never raises
        may_steal, reason, owner_seen = ut._advance_lock_steal_verdict(
            lock_dir)
        assert not may_steal
        assert "cannot be attributed" in reason, reason
        # full-function level: the huge-pid lock does NOT crash the
        # advance (the never-raises contract holds end to end)
        status, detail = ut.scripts_pin_self_advance(
            fx["pin"], fx["floor"],
            target_commit=fx["target"], manifest=fx["manifest"],
        )
        assert status == "unavailable", (status, detail)
        assert "cannot be attributed" in detail, detail
        assert lock_dir.exists(), "the unattributable lock must survive"

    def test_a2_concurrent_steal_race_single_winner(self, tmp_path):
        """Cycle-3 A2 (gate R3 item 2 / RR3-SC4): the pre-A2
        rename-aside steal yielded 2–3 CONCURRENT WINNERS under real
        races (measured both lanes). The CAS acquisition
        (verdict + link-claim + retire + mkdir-CAS) is single-winner BY
        CONSTRUCTION: this pin races N REAL concurrent stealers (threads
        behind a barrier — os.link/os.rename/os.mkdir release the GIL)
        against one planted stale lock and asserts EXACTLY ONE winner.

        The assertions are PROTOCOL PROPERTIES (exactly one winner, zero
        CAS debris, every loser reasoned, the winner holds the lock) —
        the owner file is NEVER read: the lock fast path legitimately
        stamps no owner, so an ownerless winning lock dir is
        protocol-legal (leader decision: pin-side fix, no fast-path
        owner stamp)."""
        import threading

        dead = subprocess.Popen(["true"])
        dead.wait()
        lock_dir = tmp_path / "pin-root.scripts-advance.lock.d"
        lock_dir.mkdir()
        (lock_dir / "owner").write_text(f"{dead.pid}\n", encoding="utf-8")
        (lock_dir / "heartbeat").write_text("0\n", encoding="utf-8")
        stale = time.time() - 400
        os.utime(lock_dir / "heartbeat", (stale, stale))
        os.utime(lock_dir, (stale, stale))

        n = 8
        barrier = threading.Barrier(n)
        results: list[tuple[bool, str]] = []
        results_lock = threading.Lock()

        def stealer() -> None:
            barrier.wait()
            got = ut._advance_lock_acquire(lock_dir)
            with results_lock:
                results.append(got)

        threads = [threading.Thread(target=stealer) for _ in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        assert len(results) == n, f"race lost threads: {n - len(results)}"
        winners = [r for r in results if r[0]]
        assert len(winners) == 1, (
            f"EXACTLY ONE winner required, got {len(winners)} of {n}: "
            f"{results!r}"
        )
        losers = [r for r in results if not r[0]]
        assert len(losers) == n - 1
        for _held, why in losers:
            assert why, "losers must carry a refusal reason"
        # PROTOCOL PROPERTIES (the owner file is NEVER read): the lock
        # FAST PATH (os.mkdir -> held) legitimately stamps NO owner, so a
        # winner that owns an EMPTY lock dir is protocol-legal — reading
        # the owner file made THIS pin flaky (19P/1F over 20 runs; ~10%
        # of the races, 30/300, had the fast path win the freed path).
        #   (P1) the winner HOLDS the lock and refuses nothing
        assert winners[0][0] is True
        assert winners[0][1] == "", (
            f"the winner must carry no refusal reason: {winners[0]!r}")
        #   (P2) the winner's lock sits AT the lock path
        assert lock_dir.exists(), "the winner must hold the lock dir"
        #   (P3) ZERO CAS debris survives — the §7e shape of the bash pin
        #   (the steal-won / steal-claim / retired siblings of the lock
        #   dir), asserted STRICTLY: no sibling may survive the race
        debris = sorted(p.name for p in tmp_path.iterdir()
                        if p.name != lock_dir.name)
        assert not debris, (
            f"CAS debris left behind (steal-won/steal-claim/retired "
            f"siblings): {debris}")
        shutil.rmtree(lock_dir)

    def test_a2_cas_rejects_when_lock_dir_replaced_under_verdict(
        self, tmp_path, monkeypatch,
    ):
        """Cycle-3 A2 CAS re-check: when the dir at the lock path was
        REPLACED after the verdict qualified the stale one (a human
        clear + a fresh acquirer), the retire re-verification RESTORES
        the replacement and refuses — never steals a live replacement."""
        import subprocess as _sp

        dead = _sp.Popen(["true"])
        dead.wait()
        lock_dir = tmp_path / "pin-root.scripts-advance.lock.d"
        lock_dir.mkdir()
        (lock_dir / "owner").write_text(f"{dead.pid}\n", encoding="utf-8")
        (lock_dir / "heartbeat").write_text("0\n", encoding="utf-8")
        stale = time.time() - 400
        os.utime(lock_dir / "heartbeat", (stale, stale))
        os.utime(lock_dir, (stale, stale))

        real_rename = os.rename
        real_link = os.link

        def replacing_link(src, dst):
            r = real_link(src, dst)
            # the claim link just won — the verdict already qualified the
            # OLD stale dir; a human clear + a fresh acquirer REPLACES the
            # dir at the path BEFORE this stealer's retire fires
            shutil.rmtree(lock_dir)
            real_rename(lock_dir.with_name("fresh.lock"), lock_dir)
            (lock_dir / "owner").write_text("999999\n", encoding="utf-8")
            (lock_dir / "heartbeat").write_text(
                f"{int(time.time())}\n", encoding="utf-8")
            return r

        fresh = tmp_path / "fresh.lock"
        fresh.mkdir()
        monkeypatch.setattr(os, "link", replacing_link)
        held, why = ut._advance_lock_acquire(lock_dir)
        assert not held, "a replaced lock must never be stolen"
        assert "REPLACED" in why, why
        assert "restored" in why, why
        monkeypatch.undo()  # restore real rename before asserting layout
        assert (lock_dir / "owner").read_text(
            encoding="utf-8").strip() == "999999", (
            "the fresh replacement must sit at the lock path"
        )
        assert not (tmp_path / "pin-root.scripts-advance.lock.d.retired."
                    f"{os.getpid()}").exists(), "no retired dir may remain"

    def test_a2_marker_of_a_live_stealer_blocks_fail_closed(
        self, tmp_path,
    ):
        """A steal-won marker naming a LIVE stealer (mid-transition)
        blocks every other stealer fail-closed; a marker naming a DEAD
        stealer is reclaimed once (crash recovery)."""
        import threading
        import subprocess as _sp

        lock_dir = tmp_path / "pin-root.scripts-advance.lock.d"
        lock_dir.mkdir()
        (lock_dir / "owner").write_text("424242\n", encoding="utf-8")
        (lock_dir / "heartbeat").write_text("0\n", encoding="utf-8")
        stale = time.time() - 400
        os.utime(lock_dir / "heartbeat", (stale, stale))
        os.utime(lock_dir, (stale, stale))
        marker = tmp_path / "pin-root.scripts-advance.lock.d.steal-won"
        # a LIVE pid + a fresh ts — reclaimable() must say NO
        live = subprocess.Popen(["sleep", "60"])
        try:
            marker.write_text(
                f"{live.pid} {int(time.time())}\n", encoding="utf-8")
            held, why = ut._advance_lock_acquire(lock_dir)
            assert not held
            assert "another steal owns the transition" in why, why
            assert lock_dir.exists(), "the stale lock must survive"
            assert marker.exists(), "the live marker must survive"
        finally:
            live.kill()
            live.wait()
        # the marker names a now-DEAD stealer — reclaimed once, steal OK
        held2, why2 = ut._advance_lock_acquire(lock_dir)
        assert held2, why2
        assert not marker.exists(), "the claimed marker is dropped"
        assert (lock_dir / "owner").read_text(
            encoding="utf-8").strip() == str(os.getpid())
        shutil.rmtree(lock_dir)


class TestScriptsPinSelfAdvanceArmPath:
    """The D4-b reader THROUGH the arm (Check-4 integration): the advance
    fires only on the behind-floor EXPLICIT-pin class; everything else is
    byte-identical (AC-D4-8, pinned by the W legs above)."""

    @staticmethod
    def _rewrite_manifest(install: Path, version: str, **extra) -> None:
        mp = install / "releases" / version / "manifest.json"
        data = json.loads(mp.read_text(encoding="utf-8"))
        data.update(extra)
        mp.write_text(json.dumps(data), encoding="utf-8")

    async def test_ac_d4_1_arm_self_advances_and_proceeds(
        self, harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Behind floor + T local ⇒ the arm PROCEEDS (no stale-scripts-dir
        refusal), the pin HEAD == T, and the journal carries the
        arm-scripts-advance row naming T_old→T_new + coverage."""
        tools, markers, install = harness
        fx = _build_pin_fixture(tmp_path)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(fx["pin"]))
        monkeypatch.setattr(
            ut, "PIPELINE_SCRIPTS_FLOOR_COMMIT", fx["floor"]
        )
        self._rewrite_manifest(
            install, "1.2.3",
            source_commit=fx["target"],
            scripts_manifest=fx["manifest"]["scripts_manifest"],
            daemon_slice_manifest=fx["manifest"]["daemon_slice_manifest"],
        )
        out = await _arm_demo_promote(tools)
        assert "UPGRADE ARMED" in out, out
        assert _git("rev-parse", "HEAD", cwd=fx["pin"]) == fx["target"]
        history = uj.journal_read(install).get("history") or []
        adv = [e for e in history if e.get("event") == "arm-scripts-advance"]
        assert adv, "the arm-scripts-advance row is missing"
        assert "T_old=" in adv[-1]["detail"] and "coverage=empty" in (
            adv[-1]["detail"]
        )
        assert markers, "the executor marker is missing on a successful arm"

    async def test_ac_d4_2_arm_refuses_scripts_advance_unavailable(
        self, harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """T absent locally ⇒ refusal with the NEW token + the exact
        command; nonce NOT burned; lock released; no pending_op."""
        tools, markers, install = harness
        fx = _build_pin_fixture(tmp_path)
        ghost = "e" * 40
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(fx["pin"]))
        monkeypatch.setattr(
            ut, "PIPELINE_SCRIPTS_FLOOR_COMMIT", fx["floor"]
        )
        self._rewrite_manifest(install, "1.2.3", source_commit=ghost)
        out = await _arm_demo_promote(tools)
        assert _refusal_reason(out) == "scripts-advance-unavailable", out
        assert "fetch origin" in out and "checkout --detach" in out, out
        assert not uj.lock_dir(install).exists(), "lock not released"
        assert uj.journal_read(install).get("pending_op") is None
        assert markers == []
        # the pin did NOT move
        assert _git("rev-parse", "HEAD", cwd=fx["pin"]) != ghost

    async def test_ac_d4_4_arm_refuses_scripts_pin_drift(
        self, harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Byte-parity mismatch ⇒ `scripts-pin-drift` refusal (the staged
        tree diverged from its own source commit)."""
        tools, markers, install = harness
        fx = _build_pin_fixture(tmp_path)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(fx["pin"]))
        monkeypatch.setattr(
            ut, "PIPELINE_SCRIPTS_FLOOR_COMMIT", fx["floor"]
        )
        bad_map = dict(fx["manifest"]["scripts_manifest"])
        bad_map["upgrade/lib.sh"] = "1" * 64
        self._rewrite_manifest(
            install, "1.2.3",
            source_commit=fx["target"],
            scripts_manifest=bad_map,
            daemon_slice_manifest=fx["manifest"]["daemon_slice_manifest"],
        )
        out = await _arm_demo_promote(tools)
        assert _refusal_reason(out) == "scripts-pin-drift", out
        assert not uj.lock_dir(install).exists()
        assert markers == []

    async def test_w3a_floor_unset_still_refuses_stale_scripts_dir(
        self, harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """AC-D4-8 companion: the EXISTING refusal classes are untouched —
        a floor-UNSET explicit pin still refuses `stale-scripts-dir` (the
        advance is not-eligible; the W-3a vocabulary byte-identical)."""
        tools, markers, install = harness
        fx = _build_pin_fixture(tmp_path)
        monkeypatch.setenv("ENSEMBLE_UPGRADE_SCRIPTS_DIR", str(fx["pin"]))
        monkeypatch.setattr(ut, "PIPELINE_SCRIPTS_FLOOR_COMMIT", "")
        out = await _arm_demo_promote(tools)
        assert _refusal_reason(out) == "stale-scripts-dir", out
        assert "floor-unset" in out, out
        assert not uj.lock_dir(install).exists()
        assert markers == []


# ══════════════════════════════════════════════════════════════════════════
# D1 (2026-11-11): the ARM lane's half of the ONE stale-txn reclaim
# mechanism. The tool busy-check used to refuse FOREVER on a dead pre-flip
# txn (the 2026-11-11 starvation) — now an ORPHANED txn (dead owner +
# stale heartbeat) is disposed under the shared predicate, while a LIVE
# txn still refuses (fail-closed: no silent double-promote window).
# ══════════════════════════════════════════════════════════════════════════
class TestStaleTxnReclaimArmLane:
    """The busy-check arms consult the SHARED predicate (the shell lane's
    comp3 FAST PATH rule, mirrored in ``upgrade_journal.txn_is_reclaimable``)
    — the same predicate the daemon-side sweep uses."""

    @staticmethod
    def _txn(
        *,
        owner_pid: int | None,
        hb_age_s: int | None,
        kind: str = "promote",
        flipped: bool = False,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        txn: dict[str, Any] = {
            "kind": kind,
            "target": "1.2.3",
            "started_at": uj.now_iso(),
            "flipped": flipped,
        }
        if owner_pid is not None:
            txn["owner_pid"] = owner_pid
        if hb_age_s is not None:
            txn["last_heartbeat"] = int(time.time()) - hb_age_s
        if run_id is not None:
            txn["run_id"] = run_id
        return txn

    @staticmethod
    def _dead_pid() -> int:
        """A pid that is verifiably dead right now (spawn + reap)."""
        proc = subprocess.Popen(["sleep", "0"])
        proc.wait(timeout=10)
        return proc.pid

    async def test_orphaned_txn_does_not_block_the_restart_arm(
        self, harness
    ) -> None:
        """The starvation cell: a dead-owner + stale-heartbeat txn must NOT
        wedge the arm — the txn is reclaimed and the arm proceeds."""
        tools, _, install = harness
        uj.journal_update_field(
            install,
            "in_flight",
            self._txn(owner_pid=self._dead_pid(), hb_age_s=900),
        )
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
        )
        assert _refusal_reason(out) != "pipeline-busy", out
        assert "RESTART SCHEDULED" in out, out
        data = uj.journal_read(install)
        assert (data.get("in_flight") or {}).get("kind") == "restart", (
            "the ORPHANED promote txn must be gone — the arm's OWN restart "
            f"txn is what the journal holds now: {data.get('in_flight')}"
        )

    async def test_live_owner_with_stale_heartbeat_still_blocks(
        self, harness
    ) -> None:
        """A LIVE owner blocks the arm even with a stale heartbeat — the
        fail-closed direction (never trample a live owner's txn)."""
        tools, _, install = harness
        txn = self._txn(owner_pid=os.getpid(), hb_age_s=900)
        uj.journal_update_field(install, "in_flight", txn)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
        )
        assert _refusal_reason(out) == "pipeline-busy", out
        assert uj.journal_read(install).get("in_flight") == txn, (
            "a live txn must be untouched by the arm's reclaim"
        )

    async def test_dead_owner_with_fresh_heartbeat_still_blocks(
        self, harness
    ) -> None:
        """A FRESH heartbeat blocks the arm regardless of the owner state."""
        tools, _, install = harness
        txn = self._txn(owner_pid=self._dead_pid(), hb_age_s=5)
        uj.journal_update_field(install, "in_flight", txn)
        out = await tools["system_restart"].ainvoke(
            {"target_env": "demo", "reason": "fix pool size", "dry_run": False}
        )
        assert _refusal_reason(out) == "pipeline-busy", out
        assert uj.journal_read(install).get("in_flight") == txn

    async def test_orphaned_txn_does_not_block_the_upgrade_arm(
        self, harness
    ) -> None:
        """The same orphan cell on the PROMOTE arm — the incident class
        (the 2026-11-11 orphaned PRE-FLIP promote txn)."""
        tools, _, install = harness
        uj.journal_update_field(
            install,
            "in_flight",
            self._txn(owner_pid=self._dead_pid(), hb_age_s=900),
        )
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert _refusal_reason(out) != "pipeline-busy", out
        assert "UPGRADE ARMED" in out, out

    async def test_live_txn_still_blocks_the_upgrade_arm(self, harness) -> None:
        """A LIVE txn still refuses the promote arm (fail-closed)."""
        tools, _, install = harness
        txn = self._txn(owner_pid=os.getpid(), hb_age_s=5)
        uj.journal_update_field(install, "in_flight", txn)
        out = await tools["system_upgrade"].ainvoke(
            {"target_env": "demo", "version": "1.2.3", "dry_run": False}
        )
        assert _refusal_reason(out) == "pipeline-busy", out
        assert uj.journal_read(install).get("in_flight") == txn


# ═══════════════════════════════════════════════════════════════════════════
# AC-OBS-1 — the arm-time journalctl capture (C-7): the tool lane is the
# ONLY surface that can reach the journal at arm time (the agent lanes
# cannot, and the daemon app log rotates at 10 MB / ~15-20 min ⇒ the
# incident window is gone by the time a human reads it).
#
# The binding shape: BEST-EFFORT + a JOURNALED VERDICT (captured /
# unavailable+reason) and NEVER ARM-BLOCKING (the journal-read privilege
# of the service user is unverified — Appendix B #7).
# ═══════════════════════════════════════════════════════════════════════════
class TestArmJournalctlCapture:
    """AC-OBS-1 — the capture's verdict, its best-effort shape, and its
    never-blocking contract."""

    @staticmethod
    def _rows(install: Path) -> list[dict]:
        history = uj.journal_read(install).get("history") or []
        return [r for r in history if r.get("event") == "arm-journal-capture"]

    async def test_capture_verdict_is_journaled_and_the_arm_proceeds(
        self, harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The happy shape: the capture ran, its verdict is journaled, and
        the arm is NOT blocked by it."""
        tools, markers, install = harness
        monkeypatch.setattr(
            uj,
            "arm_journalctl_capture",
            lambda install_dir, run_id, env_scope: (
                f"captured units=2 lines=42 narrative={install_dir}/x.log"
            ),
        )
        out = await _arm_demo_promote(tools)
        assert _refusal_reason(out) is None, out
        assert "UPGRADE ARMED" in out, out
        rows = self._rows(install)
        assert rows, "the arm-journal-capture verdict row is missing"
        assert rows[-1]["detail"].startswith("captured units=2"), rows[-1]

    async def test_capture_failure_never_blocks_the_arm(
        self, harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A capture that RAISES degrades to a journaled "unavailable"
        verdict — the arm still happens. (The capture is an OBSERVABILITY
        step, never a gate.)"""
        tools, markers, install = harness

        def _boom(*_a, **_k):
            raise RuntimeError("journalctl exploded")

        monkeypatch.setattr(uj, "arm_journalctl_capture", _boom)
        out = await _arm_demo_promote(tools)
        assert _refusal_reason(out) is None, out
        assert "UPGRADE ARMED" in out, out
        rows = self._rows(install)
        assert rows, "the arm-journal-capture verdict row is missing"
        assert "unavailable reason=capture-error(RuntimeError)" in rows[-1][
            "detail"
        ], rows[-1]

    def test_capture_without_journalctl_is_unavailable_not_fatal(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """journalctl absent (or unreadable) ⇒ the verdict says so; nothing
        raises, nothing is written."""
        monkeypatch.setattr(uj.shutil, "which", lambda _n: None)
        verdict = uj.arm_journalctl_capture(install, "r-test-1", "demo")
        assert verdict == "unavailable reason=journalctl-not-found", verdict

    def test_capture_writes_the_excerpt_into_the_run_narrative(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A successful capture APPENDS its excerpt to the run narrative —
        the file the run's own reader surfaces."""
        monkeypatch.setattr(
            uj.shutil, "which", lambda _n: "/usr/bin/journalctl"
        )

        def _fake_excerpt(unit, lines):
            if unit is None:
                return ("system-wide tail", "sysd-1: something happened")
            return (f"unit {unit}", f"{unit}: killed by watchdog")

        monkeypatch.setattr(uj, "_journalctl_excerpt", _fake_excerpt)
        verdict = uj.arm_journalctl_capture(install, "r-test-2", "demo")
        assert verdict.startswith("captured units="), verdict
        narrative, _payload = uj.executor_run_log_paths(
            install, "r-test-2", "demo"
        )
        assert narrative.is_file(), narrative
        text = narrative.read_text(encoding="utf-8")
        assert "arm-journal-capture" in text, text
        assert "killed by watchdog" in text, text
        assert "sysd-1: something happened" in text, text

    def test_capture_with_no_entries_is_unavailable_with_a_reason(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """journalctl present but nothing to show ⇒ an explicit
        "unavailable + reason" verdict (never a silent success)."""
        monkeypatch.setattr(uj.shutil, "which", lambda _n: "/usr/bin/journalctl")
        monkeypatch.setattr(uj, "_journalctl_excerpt", lambda unit, lines: None)
        verdict = uj.arm_journalctl_capture(install, "r-test-3", "demo")
        assert verdict.startswith("unavailable reason="), verdict
        assert "no-journal-entries" in verdict, verdict


# ═══════════════════════════════════════════════════════════════════════════
# AC-OBS-2 — the run narrative surfaces the PAYLOAD log (the executor
# unit's stdio), not only the shell's narrative file. They are different
# files; the verify-phase diagnostics reach the payload log only through
# the shell's unbuffered stderr (F16).
# ═══════════════════════════════════════════════════════════════════════════
class TestPayloadLogTail:
    """AC-OBS-2 — the payload tail is surfaced next to the narrative tail."""

    def test_payload_tail_is_surfaced_beside_the_narrative(
        self, install: Path
    ) -> None:
        narrative, payload = uj.executor_run_log_paths(
            install, "r-obs-2", "demo"
        )
        narrative.parent.mkdir(parents=True, exist_ok=True)
        narrative.write_text("narrative line\n", encoding="utf-8")
        payload.write_text(
            "hand-back verify: budget effective=300s\n"
            "hand-back verify: /livez reports version=0.0.0\n",
            encoding="utf-8",
        )
        out = ut._upgrade_log_tail(install, run_id="r-obs-2")
        assert "upgrade.log tail" in out, out
        assert "narrative line" in out, out
        assert "payload.log tail" in out, out
        assert "hand-back verify: budget effective=300s" in out, out
        assert "version=0.0.0" in out, out

    def test_absent_payload_log_is_not_an_error(self, install: Path) -> None:
        """No payload file (the executor unit never started) ⇒ the tail is
        simply absent — never a rendered error."""
        narrative, _payload = uj.executor_run_log_paths(
            install, "r-obs-2b", "demo"
        )
        narrative.parent.mkdir(parents=True, exist_ok=True)
        narrative.write_text("narrative line\n", encoding="utf-8")
        out = ut._upgrade_log_tail(install, run_id="r-obs-2b")
        assert "narrative line" in out, out
        assert "payload.log tail" not in out, out

    def test_no_run_id_surfaces_no_payload_tail(self, install: Path) -> None:
        """Without a run_id there is no per-run pair to resolve — the
        aggregate-only behaviour is unchanged."""
        out = ut._upgrade_log_tail(install)
        assert "payload.log tail" not in out, out
