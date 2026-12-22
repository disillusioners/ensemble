"""PHASE-2 PROOF — the RAG health-probe OWNERSHIP protocol (design §5.3).

WHAT THIS FILE PINS (design §9.1 row 18 / §9.3):

* **M2** — the lease STAND-DOWN: a fresh daemon heartbeat + a live owning
  pid ⇒ the peer stands down (``skipped=true``, ``reason="owner_lease"``,
  exit 0, **ZERO** hits on the fake host);
* **M2b** — the LOCK: with the state lock held by the peer the cycle is
  skipped (``reason="busy"``, exit 0, zero hits);
* **M2c** — the lease reader is **FAIL-OPEN**: a missing / corrupt /
  non-JSON / negative-age / non-numeric sidecar ⇒ **NO OWNER** ⇒ the runner
  PROBES (``reason`` carries ``lease_unreadable``);
* the receipt REASONS vocabulary (``owner_lease`` / ``busy`` /
  ``lease_unreadable`` / ``lease_stale`` / ``owner_dead``);
* the pending re-delivery + the clearing write (the N1a predicate);
* the marker helpers (the shared mechanism BOTH legs import).

TWO LAYERS, ONE PROTOCOL
------------------------
1. **THE MECHANISM** — ``daemon/rag/health_probe_ownership.py`` (the shared
   module the daemon leg AND the runner leg import; the design mandates the
   import, never a re-implementation). It is pinned here with an
   **INJECTABLE CLOCK** (the lease's age is computed from a patched clock,
   so no test depends on wall-clock timing).
2. **THE RUNNER** — ``scripts/maintenance/rag_health_probe.py`` (Leg B — the
   sibling lane's file): the same protocol observed from the OUTSIDE, through
   the CLI's receipt. The runner is driven with a scratch env file, a
   scratch state file and a **fake HTTP host** that counts hits — never the
   live ``.env``, never the live state path, never a real RAG host.

The runner-level legs require the runner to carry the lease/lock contract.
They are SKIPPED (with a loud reason) on a tree whose runner does not
implement it yet — the mechanism layer above is unconditional.
"""

from __future__ import annotations

import importlib.util
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from daemon.rag import health_probe
from daemon.rag import health_probe_ownership as ownership

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNNER_PATH = REPO_ROOT / "scripts" / "maintenance" / "rag_health_probe.py"


# ── the INJECTABLE CLOCK (design §6 A8) ──────────────────────────────────


class _Clock:
    """A patchable ``time.time()`` — the lease's age reference."""

    def __init__(self, now: float) -> None:
        self.now = float(now)

    def time(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += float(seconds)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> _Clock:
    """Patch the ownership module's clock (a whole-second-agnostic float)."""
    fake = _Clock(1_800_000_000.0)
    monkeypatch.setattr(ownership, "time", fake)
    return fake


# ── the fake RAG host (the hit counter) ──────────────────────────────────


class _FakeHost:
    """A local HTTP server that counts the probe's hits."""

    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.hits = 0
        outer = self

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 — the http.server API
                outer.hits += 1
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"status":"ok"}')

            def do_POST(self) -> None:  # noqa: N802 — the http.server API
                outer.hits += 1
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"status":"ok"}')

            def log_message(self, *args: Any) -> None:  # silence the server
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever, daemon=True
        )
        self._thread.start()

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


@pytest.fixture
def fake_host():
    host = _FakeHost(status=200)
    try:
        yield host
    finally:
        host.close()


# ── the runner (imported by PATH — it is a CLI, not a package) ───────────


def _runner_has_the_lease_contract() -> bool:
    """Does the runner carry the lease/lock contract? (the skip gate)."""
    try:
        source = RUNNER_PATH.read_text(encoding="utf-8")
    except OSError:
        return False
    return (
        "health_probe_ownership" in source
        and "owner_lease" in source
        and "state_lock" in source
    )


@pytest.fixture(scope="module")
def runner():
    spec = importlib.util.spec_from_file_location(
        "rag_health_probe_under_test", RUNNER_PATH
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _receipt_of(captured: str) -> dict[str, Any]:
    """The receipt — the LAST stdout line is the machine-readable JSON."""
    lines = [line for line in captured.strip().splitlines() if line.strip()]
    assert lines, "the runner printed no receipt"
    return json.loads(lines[-1])


def _scratch_env_file(tmp_path: Path, base_url: str) -> Path:
    """A scratch env file — NEVER the live ``.env``."""
    path = tmp_path / "scratch.env"
    path.write_text(
        "\n".join(
            [
                f"LIGHTRAG_HOST={base_url}",
                "LIGHTRAG_API_KEY=not-a-secret",
                "LIGHTRAG_WORKSPACE=probe-test",
                "LIGHTRAG_TIMEOUT=5",
                "SYSTEM_ENCRYPTION_KEY=not-a-key",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _run_runner(
    runner,
    tmp_path: Path,
    state_file: Path,
    env_file: Path,
    *,
    base_url: str,
    capsys,
) -> tuple[int, dict[str, Any]]:
    """Run ONE runner cycle and return ``(exit code, receipt)``."""
    argv = [
        "--once",
        "--state-file",
        str(state_file),
        "--env-file",
        str(env_file),
        "--host",
        base_url,
        "--capture-only",
        "--capture-file",
        str(tmp_path / "capture.jsonl"),
        "--json",
    ]
    code = runner.main(argv)
    captured = capsys.readouterr()
    return code, _receipt_of(captured.out)


@pytest.fixture(autouse=True)
def _scrub_the_ambient_env(monkeypatch: pytest.MonkeyPatch):
    """The runner copies its env-file allowlist into ``os.environ`` — the
    ambient names are restored after each test (never leaked)."""
    for name in (
        "LIGHTRAG_HOST",
        "LIGHTRAG_API_KEY",
        "LIGHTRAG_WORKSPACE",
        "LIGHTRAG_TIMEOUT",
        "SYSTEM_ENCRYPTION_KEY",
        "RAG_HEALTH_CAPTURE_FILE",
        "RAG_HEALTH_STATE_FILE",
    ):
        monkeypatch.delenv(name, raising=False)


# ══════════════════════════════════════════════════════════════════════
# LAYER 1 — THE MECHANISM (the shared module both legs import)
# ══════════════════════════════════════════════════════════════════════


def test_m2_a_fresh_daemon_heartbeat_stands_the_peer_down(tmp_path, clock):
    """M2 — a fresh heartbeat + a LIVE owning pid ⇒ the peer stands down."""
    state_file = str(tmp_path / "rag-health-state.json")
    ownership.write_owner_heartbeat(state_file)  # this process ⇒ a live pid

    active, reason = ownership.owner_lease_active(state_file)
    assert active is True, (
        "a fresh daemon heartbeat must stand the peer down "
        f"(got active={active}, reason={reason!r})"
    )
    assert reason == "owner_lease", reason

    # The clock moves on, but the heartbeat stays inside the lease window.
    clock.advance(ownership.OWNER_LEASE_SECONDS - 1)
    active, reason = ownership.owner_lease_active(state_file)
    assert active is True and reason == "owner_lease", (active, reason)


def test_m2_a_stale_heartbeat_with_a_live_pid_stands_down_until_the_bound(
    tmp_path, clock
):
    """M2/A12 — a live pid keeps the stand-down until the HARD bound.

    A daemon-alive-but-broken host must not blind the net for 15 minutes:
    the hard-stale bound is 300 s.
    """
    state_file = str(tmp_path / "rag-health-state.json")
    ownership.write_owner_heartbeat(state_file)

    clock.advance(ownership.OWNER_LEASE_SECONDS + 1)
    active, reason = ownership.owner_lease_active(state_file)
    assert active is True, (
        "a live owner beyond the soft lease still stands the peer down "
        f"(got {active!r}/{reason!r})"
    )
    assert reason == "owner_lease", reason

    clock.advance(
        ownership.RAG_HEALTH_OWNER_HARD_STALE_SECONDS
        - ownership.OWNER_LEASE_SECONDS
        + 1
    )
    active, reason = ownership.owner_lease_active(state_file)
    assert active is False, (
        "beyond the HARD stale bound the stand-down must end (the peer "
        f"probes); got {active!r}/{reason!r}"
    )
    assert reason == "lease_stale", reason


def test_m2b_a_held_lock_is_busy(tmp_path):
    """M2b — the exclusive flock: the loser of the race is told "busy"."""
    state_file = str(tmp_path / "rag-health-state.json")
    with ownership.state_lock(state_file) as first:
        assert first is True, "the first lock must be acquired"
        with ownership.state_lock(state_file) as second:
            assert second is False, (
                "the peer holding the lock must make the second acquisition "
                "report False (the cycle is skipped)"
            )


def test_m2b_the_lock_is_released_after_the_cycle(tmp_path):
    """M2b — the lock is RELEASED (the next cycle can take it)."""
    state_file = str(tmp_path / "rag-health-state.json")
    with ownership.state_lock(state_file) as first:
        assert first is True
    with ownership.state_lock(state_file) as second:
        assert second is True, "the lock must be released when the cycle ends"


def test_m2c_a_missing_sidecar_is_unreadable(tmp_path):
    """M2c — FAIL-OPEN: no sidecar ⇒ NO OWNER ⇒ the peer probes."""
    state_file = str(tmp_path / "rag-health-state.json")
    active, reason = ownership.owner_lease_active(state_file)
    assert active is False
    assert reason == "lease_unreadable", reason


@pytest.mark.parametrize(
    "payload",
    [
        "not json at all",
        "[]",
        '{"owner": "daemon"}',  # no pid / no ts
        '{"owner": "daemon", "pid": 1, "ts": "not-a-number"}',
        '{"owner": "someone-else", "pid": 1, "ts": 1800000000.0}',
    ],
)
def test_m2c_a_corrupt_sidecar_is_unreadable(tmp_path, payload):
    """M2c — a corrupt / non-JSON / non-numeric sidecar ⇒ NO OWNER."""
    state_file = str(tmp_path / "rag-health-state.json")
    ownership.owner_sidecar_path(state_file).write_text(
        payload, encoding="utf-8"
    )
    active, reason = ownership.owner_lease_active(state_file)
    assert active is False, (
        "the lease reader is FAIL-OPEN — a corrupt sidecar must NOT read "
        "as an owner"
    )
    assert reason == "lease_unreadable", reason


def test_m2c_a_future_heartbeat_beyond_the_clamp_is_unreadable(tmp_path, clock):
    """M2c — a heartbeat far in the reader's FUTURE is corrupt, not skew."""
    state_file = str(tmp_path / "rag-health-state.json")
    ownership.write_owner_heartbeat(state_file)
    clock.advance(-(ownership.OWNER_LEASE_AGE_CLAMP_SECONDS + 10))
    active, reason = ownership.owner_lease_active(state_file)
    assert active is False
    assert reason == "lease_unreadable", reason


def test_m2c_a_tolerable_clock_skew_is_still_fresh(tmp_path, clock):
    """M2c — a heartbeat slightly in the future is TOLERATED (clamped)."""
    state_file = str(tmp_path / "rag-health-state.json")
    ownership.write_owner_heartbeat(state_file)
    clock.advance(-1)  # one second of skew — inside the ±5 s clamp
    active, reason = ownership.owner_lease_active(state_file)
    assert active is True, "a tolerable skew must still read as an owner"
    assert reason == "owner_lease", reason


def test_m2c_a_dead_owner_is_a_takeover(tmp_path, clock):
    """M2c — a dead owning pid ⇒ ``owner_dead`` ⇒ the peer takes over."""
    state_file = str(tmp_path / "rag-health-state.json")
    sidecar = ownership.owner_sidecar_path(state_file)
    sidecar.write_text(
        json.dumps(
            {"owner": "daemon", "pid": 2**22, "ts": clock.time() - 1000}
        ),
        encoding="utf-8",
    )
    active, reason = ownership.owner_lease_active(state_file)
    assert active is False
    assert reason == "owner_dead", reason


def test_the_receipt_reason_vocabulary_is_stable():
    """The receipt reasons are a CONTRACT (the operator's journal reads
    them): ``owner_lease`` / ``lease_unreadable`` / ``lease_stale`` /
    ``owner_dead``."""
    source = (
        Path(ownership.__file__).read_text(encoding="utf-8")
    )
    for reason in (
        "owner_lease",
        "lease_unreadable",
        "lease_stale",
        "owner_dead",
    ):
        assert f'"{reason}"' in source, reason


# ── the marker helpers (the shared deferred-clear mechanism) ─────────────


def _state(**kwargs: Any) -> health_probe.RagHealthState:
    return health_probe.RagHealthState(**kwargs)


def test_a_matching_marker_suppresses_the_re_delivery():
    """The marker matches the pending ⇒ it awaits only its clear."""
    state = _state(
        pending_notice="alert", pending_since=42, pending_clear_deferred="alert:42"
    )
    assert ownership.pending_awaits_clear(state) is True
    assert ownership.pending_delivered_payload(state) == ("alert", 42)


def test_a_mismatching_marker_does_not_suppress_the_delivery():
    """A DANGLING marker must NOT suppress a fresh pending."""
    state = _state(
        pending_notice="alert", pending_since=42, pending_clear_deferred="alert:99"
    )
    assert ownership.pending_awaits_clear(state) is False


def test_an_unparseable_marker_is_treated_as_absent():
    """An unparseable marker (the legacy bool build's "True") is ABSENT.

    The fail-safe direction is a bounded duplicate delivery, never a stuck
    pending that is neither delivered nor cleared.
    """
    state = _state(
        pending_notice="alert", pending_since=42, pending_clear_deferred="True"
    )
    assert ownership.pending_awaits_clear(state) is False
    assert ownership.pending_delivered_payload(state) is None


def test_clear_delivered_pending_only_clears_a_match():
    """N1a — the clear is predicated on the pending STILL MATCHING."""
    state = _state(
        pending_notice="alert", pending_since=42, pending_clear_deferred="alert:42"
    )
    assert ownership.clear_delivered_pending(state, ("alert", 99)) is False
    assert state.pending_notice == "alert", "a mismatch must NOT clear"

    assert ownership.clear_delivered_pending(state, ("alert", 42)) is True
    assert state.pending_notice == ""
    assert state.pending_since == 0
    assert state.pending_clear_deferred == ""


def test_clear_stale_marker_clears_a_non_matching_marker():
    """The self-healing leg: a marker that does not match is cleared."""
    state = _state(
        pending_notice="alert", pending_since=42, pending_clear_deferred="alert:99"
    )
    assert ownership.clear_stale_marker(state) is True
    assert state.pending_clear_deferred == ""

    matching = _state(
        pending_notice="alert", pending_since=42, pending_clear_deferred="alert:42"
    )
    assert ownership.clear_stale_marker(matching) is False
    assert matching.pending_clear_deferred == "alert:42"


def test_mark_pending_delivered_stamps_the_payload():
    """The marker carries the DELIVERED payload as ``"<kind>:<since>"``."""
    state = _state()
    ownership.mark_pending_delivered(state, kind="alert", since=42)
    assert state.pending_clear_deferred == "alert:42"
    assert ownership.pending_delivered_payload(state) == ("alert", 42)


# ══════════════════════════════════════════════════════════════════════
# LAYER 2 — THE RUNNER (the CLI's receipt — the out-of-daemon leg)
# ══════════════════════════════════════════════════════════════════════

pytestmark_runner = pytest.mark.skipif(
    not _runner_has_the_lease_contract(),
    reason=(
        "the runner does not carry the lease/lock contract yet (Leg B) — "
        "the mechanism layer above is unconditional"
    ),
)


@pytest.mark.skipif(
    not _runner_has_the_lease_contract(),
    reason="the runner does not carry the lease/lock contract yet (Leg B)",
)
def test_m2_the_runner_stands_down_on_a_fresh_heartbeat(
    runner, tmp_path, fake_host, capsys, monkeypatch
):
    """M2 — the stand-down: no request, no state write, exit 0.

    A fresh daemon heartbeat + a LIVE owning pid (this very process) ⇒ the
    runner stands down: ``skipped=true``, ``reason="owner_lease"``, exit 0
    and **ZERO** hits on the fake host.
    """
    state_file = tmp_path / "rag-health-state.json"
    ownership.write_owner_heartbeat(str(state_file))
    env_file = _scratch_env_file(tmp_path, fake_host.base_url)

    code, receipt = _run_runner(
        runner,
        tmp_path,
        state_file,
        env_file,
        base_url=fake_host.base_url,
        capsys=capsys,
    )

    assert code == 0, f"the stand-down is a successful cycle; got {code}"
    assert receipt.get("skipped") is True, receipt
    assert "owner_lease" in str(receipt.get("reason") or ""), receipt
    assert fake_host.hits == 0, (
        f"the stand-down must make NO request; the fake host saw "
        f"{fake_host.hits} hit(s)"
    )


@pytest.mark.skipif(
    not _runner_has_the_lease_contract(),
    reason="the runner does not carry the lease/lock contract yet (Leg B)",
)
def test_m2b_the_runner_reports_busy_when_the_lock_is_held(
    runner, tmp_path, fake_host, capsys
):
    """M2b — the peer holds the state lock ⇒ the cycle is skipped."""
    state_file = tmp_path / "rag-health-state.json"
    env_file = _scratch_env_file(tmp_path, fake_host.base_url)

    with ownership.state_lock(str(state_file)) as acquired:
        assert acquired is True
        code, receipt = _run_runner(
            runner,
            tmp_path,
            state_file,
            env_file,
            base_url=fake_host.base_url,
            capsys=capsys,
        )

    assert code == 0, f"a busy cycle is a successful no-op; got {code}"
    assert receipt.get("skipped") is True, receipt
    assert "busy" in str(receipt.get("reason") or ""), receipt
    assert fake_host.hits == 0, (
        f"a busy cycle must make NO request; the fake host saw "
        f"{fake_host.hits} hit(s)"
    )


@pytest.mark.skipif(
    not _runner_has_the_lease_contract(),
    reason="the runner does not carry the lease/lock contract yet (Leg B)",
)
@pytest.mark.parametrize(
    "payload",
    ["not json at all", '{"owner": "daemon", "pid": 1, "ts": "nope"}'],
)
def test_m2c_the_runner_probes_on_a_corrupt_sidecar(
    runner, tmp_path, fake_host, capsys, payload
):
    """M2c — the lease reader is FAIL-OPEN: a corrupt sidecar ⇒ the runner
    PROBES (the receipt carries ``lease_unreadable``)."""
    state_file = tmp_path / "rag-health-state.json"
    ownership.owner_sidecar_path(str(state_file)).write_text(
        payload, encoding="utf-8"
    )
    env_file = _scratch_env_file(tmp_path, fake_host.base_url)

    code, receipt = _run_runner(
        runner,
        tmp_path,
        state_file,
        env_file,
        base_url=fake_host.base_url,
        capsys=capsys,
    )

    assert code == 0, f"a probing cycle is a successful cycle; got {code}"
    assert receipt.get("skipped") is False, (
        "a corrupt sidecar must NOT stand the runner down (FAIL-OPEN)"
    )
    assert "lease_unreadable" in json.dumps(receipt), receipt
    assert fake_host.hits >= 1, (
        "the runner MUST probe when the lease is unreadable; the fake host "
        f"saw {fake_host.hits} hit(s)"
    )


@pytest.mark.skipif(
    not _runner_has_the_lease_contract(),
    reason="the runner does not carry the lease/lock contract yet (Leg B)",
)
def test_the_runner_re_delivers_and_clears_an_inherited_pending(
    runner, tmp_path, capsys, monkeypatch
):
    """The pending re-delivery + the clearing write (the N1a predicate).

    A pending set by a previous cycle is re-delivered ONCE (outside the
    grace window) and then CLEARED.
    """
    state_file = tmp_path / "rag-health-state.json"
    host = _FakeHost(status=500)  # the dependency keeps failing
    try:
        grace = 300
        now = int(time.time())
        state = health_probe.RagHealthState(
            cycles=5,
            alert_active=True,
            health_consecutive_failures=3,
            health_first_failure_at="2026-12-22T00:00:00",
            last_failure_at="2026-12-22T00:00:00",
            last_failure_reason="http 500",
            last_probe_at="2026-12-22T00:00:00",
            pending_notice="alert",
            pending_since=now - grace - 60,
        )
        health_probe.save_state_atomic(state_file, state)
        env_file = _scratch_env_file(tmp_path, host.base_url)

        code, receipt = _run_runner(
            runner,
            tmp_path,
            state_file,
            env_file,
            base_url=host.base_url,
            capsys=capsys,
        )

        assert code == 0, code
        assert receipt.get("transition") == "none", (
            "a still-failing dependency produces NO new edge"
        )
        assert host.hits >= 1, "the runner must probe"

        after = health_probe.load_state(state_file)
        assert after.pending_notice == "", (
            "the re-delivered pending must be CLEARED by the runner's "
            "post-delivery write"
        )
    finally:
        host.close()
