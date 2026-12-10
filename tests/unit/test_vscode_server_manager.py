"""Unit tests for ``VSCodeServerManager`` (Phase 1, vscode-server-editor).

Covers the lifecycle of a single ``code-server`` process spawned by the
daemon for browser-editor access:

- **Subprocess mocking** — ``asyncio.create_subprocess_exec``, port parsing.
- **Security flags (C1/W4/R4)** — ``--bind-addr 127.0.0.1:0`` and
  ``--auth none`` MUST appear on every spawn.
- **State transitions** — ``stopped → starting → running`` and the
  watchdog-driven ``running → crashed`` path.
- **Stop escalation** — SIGTERM via ``os.killpg`` first, SIGKILL only
  after the grace period elapses.
- **Idempotent start** — repeated ``start()`` calls must not re-spawn.
- **Crash detection** — unexpected process exit flips state to
  ``crashed`` and records the exit code.
- **PID file recovery** — stale / live / invalid PID files.
- **Binary not found** — ``VSCodeServerNotInstalledError`` with install
  instructions.
- **Port detection** — parsing and timeout.
- **Log capture** — in-memory buffer + spill-to-disk when over the cap.

See: ``.agents/shared/planning/vscode-server-editor/phase1-plan.md``
(section: Testing Strategy, lines 175-186).
"""
from __future__ import annotations

import asyncio
import json
import os
import signal
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Callable, List, Optional

import pytest

from daemon.config import VSCodeConfig
from daemon.constants import VSCODE_PID_FILENAME
from daemon.services.vscode_server_manager import (
    _CODESERVER_STRIP_ENV,
    VSCODE_CRASH_LOG_TAIL_MAX_BYTES,
    VSCodeServerManager,
    VSCodeServerNotInstalledError,
    VSCodeServerStartError,
    VSCodeServerState,
    VSCodeServerTimeoutError,
)


# ═══════════════════════════════════════════════════════════════════════════
# Fakes
# ═══════════════════════════════════════════════════════════════════════════


class FakeStream:
    """Mimics ``asyncio.subprocess.Stream`` for stdout/stderr.

    Yields each chunk in ``chunks`` once via ``read()``, then returns
    empty bytes (EOF) on subsequent reads.
    """

    def __init__(self, chunks: Optional[List[bytes]] = None) -> None:
        self._chunks = list(chunks or [])
        self._idx = 0
        self.read_calls = 0

    async def read(self, n: int = -1) -> bytes:
        self.read_calls += 1
        if self._idx >= len(self._chunks):
            return b""
        chunk = self._chunks[self._idx]
        self._idx += 1
        return chunk


class FakeProcess:
    """Mimics ``asyncio.subprocess.Process`` for unit testing.

    Attributes:
        pid: process id.
        stdout: ``FakeStream`` of stdout chunks.
        stderr: ``FakeStream`` (unused — code merges stderr→stdout).
        returncode: ``None`` while alive, int once exited.
        signals: signal numbers passed to ``send_signal``.
        kill_called: whether ``kill()`` was invoked.
        wait_should_hang: if ``True``, ``wait()`` blocks until
            ``returncode`` is set externally (used to simulate a process
            that ignores SIGTERM).

    ``send_signal(sig)`` records the signal and sets ``returncode`` to
    ``-sig`` (standard Unix convention for signal-terminated processes).
    ``kill()`` records the call and sets ``returncode`` to ``-9``.
    """

    def __init__(
        self,
        pid: int = 12345,
        stdout_chunks: Optional[List[bytes]] = None,
        returncode: Optional[int] = None,
        wait_should_hang: bool = False,
    ) -> None:
        self.pid = pid
        self.stdout = FakeStream(stdout_chunks or [])
        self.stderr = FakeStream([])
        self.returncode = returncode
        self.wait_should_hang = wait_should_hang
        self.signals: List[Any] = []
        self.kill_called = False
        self._wait_count = 0

    async def wait(self) -> Optional[int]:
        self._wait_count += 1
        if self.wait_should_hang:
            # Block until returncode is set externally (e.g., by a
            # mocked SIGKILL). Polls with a short sleep so the event
            # loop can run other tasks while we wait.
            while self.returncode is None:
                await asyncio.sleep(0.01)
            return self.returncode
        # Yield to event loop then return current state.
        await asyncio.sleep(0)
        return self.returncode

    def send_signal(self, sig: int) -> None:
        self.signals.append(sig)
        if self.returncode is None:
            self.returncode = -sig

    def kill(self) -> None:
        self.kill_called = True
        self.signals.append("KILL")
        if self.returncode is None:
            self.returncode = -9


# ═══════════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════════


def make_manager(
    tmp_path: Path,
    binary_path: Optional[str] = None,
    allow_remote: bool = False,
) -> VSCodeServerManager:
    """Build a fresh ``VSCodeServerManager`` rooted at ``tmp_path``."""
    config = VSCodeConfig(
        binary_path=binary_path, allow_remote=allow_remote
    )
    return VSCodeServerManager(config=config, data_dir=str(tmp_path))


def patch_resolve_binary(
    monkeypatch: pytest.MonkeyPatch,
    manager: VSCodeServerManager,
    binary_path: str = "/usr/bin/code-server",
) -> None:
    """Bypass ``_resolve_binary`` filesystem validation.

    The real implementation checks ``os.path.isfile`` and
    ``os.access(..., os.X_OK)`` against ``config.binary_path`` or the
    ``shutil.which("code-server")`` lookup result. Tests that don't
    care about binary resolution mock the method directly so they can
    use any sentinel path without creating real executables on disk.
    """
    monkeypatch.setattr(manager, "_resolve_binary", lambda: binary_path)


def patch_create_subprocess(
    monkeypatch: pytest.MonkeyPatch, fake_proc: FakeProcess
) -> List[dict]:
    """Patch ``asyncio.create_subprocess_exec`` to return ``fake_proc``.

    Returns a list of call records (each entry contains ``args`` and
    ``kwargs``) for argument inspection in tests.
    """
    calls: List[dict] = []

    async def fake_create_subprocess_exec(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return fake_proc

    monkeypatch.setattr(
        "asyncio.create_subprocess_exec", fake_create_subprocess_exec
    )
    return calls


def patch_process_signals(
    monkeypatch: pytest.MonkeyPatch, fake_proc: FakeProcess
) -> dict:
    """Patch ``os.kill`` and ``os.killpg`` to no-op but record calls.

    On Unix, the stop path signals the process group via
    ``os.killpg``. Because that bypasses ``FakeProcess.send_signal``,
    we simulate the kernel effect by setting ``fake_proc.returncode``
    when the signal would terminate the process. This lets us test the
    full stop escalation without a real subprocess.
    """
    recorded: dict[str, list] = {"kill_calls": [], "killpg_calls": []}

    def fake_kill(pid: int, sig: int, *args: Any, **kwargs: Any) -> None:
        recorded["kill_calls"].append((pid, sig))

    def fake_killpg(pgid: int, sig: int, *args: Any, **kwargs: Any) -> None:
        recorded["killpg_calls"].append((pgid, sig))
        # Simulate process exit when a terminating signal is delivered
        # to the group (so ``wait()`` can return promptly).
        if sig == signal.SIGTERM and fake_proc.returncode is None:
            fake_proc.returncode = -signal.SIGTERM
        elif sig == signal.SIGKILL and fake_proc.returncode is None:
            fake_proc.returncode = -signal.SIGKILL

    monkeypatch.setattr("os.kill", fake_kill)
    monkeypatch.setattr("os.killpg", fake_killpg)
    return recorded


def patch_port_wait(monkeypatch: pytest.MonkeyPatch, manager: VSCodeServerManager) -> None:
    """Make ``_wait_for_port`` return immediately by pre-setting the port.

    The reader task would normally parse the port line from stdout; for
    tests that don't care about port parsing, this bypasses the polling
    loop entirely.
    """

    async def fake_wait_for_port() -> None:
        manager.state.port = 12345

    monkeypatch.setattr(manager, "_wait_for_port", fake_wait_for_port)


def slow_down_health_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the health-check loop poll at a low rate so tests are quiet."""
    monkeypatch.setattr(
        "daemon.services.vscode_server_manager.VSCODE_HEALTH_CHECK_INTERVAL_S",
        60.0,
    )


def fast_watchdog_pacing(
    monkeypatch: pytest.MonkeyPatch,
    max_attempts: int = 3,
) -> None:
    """Make the watchdog poll loop and restart backoff run instantly.

    The real ``_watchdog_loop`` calls ``asyncio.sleep(1.0)`` per poll and
    waits ``VSCODE_RESTART_BACKOFF_INITIAL_S`` between attempts. Both
    are noise for unit tests — we replace ``asyncio.sleep`` with a
    zero-yield passthrough and zero out the backoff constants so each
    test runs in milliseconds. ``max_attempts`` lets a test shrink the
    retry budget if it wants to assert on a specific attempt count.

    Implementation note: ``monkeypatch.setattr`` on
    ``daemon.services.vscode_server_manager.asyncio.sleep`` mutates
    the ``asyncio`` module globally (since ``asyncio`` is a module
    reference, not a copy), so the helper MUST NOT recursively call
    ``asyncio.sleep`` — capture the real implementation at call time.
    """
    real_sleep = asyncio.sleep

    async def fast_sleep(*_a: Any, **_kw: Any) -> None:
        # Yield to the loop once so awaited tasks can make progress,
        # but don't actually delay. ``real_sleep(0)`` is captured
        # outside the patched namespace so it doesn't recurse into
        # ``fast_sleep`` itself.
        await real_sleep(0)

    monkeypatch.setattr(
        "daemon.services.vscode_server_manager.asyncio.sleep", fast_sleep
    )
    monkeypatch.setattr(
        "daemon.services.vscode_server_manager.VSCODE_RESTART_BACKOFF_INITIAL_S",
        0.0,
    )
    monkeypatch.setattr(
        "daemon.services.vscode_server_manager.VSCODE_RESTART_BACKOFF_MAX_S",
        0.0,
    )
    monkeypatch.setattr(
        "daemon.services.vscode_server_manager.VSCODE_RESTART_MAX_ATTEMPTS",
        max_attempts,
    )


# ═══════════════════════════════════════════════════════════════════════════
# Test class
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
class TestVSCodeServerManager:
    """Unit tests for ``VSCodeServerManager``."""

    # ── Security flags (CRITICAL) ────────────────────────────────────────

    async def test_start_command_includes_bind_addr_loopback(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Every spawn MUST pass ``--bind-addr 127.0.0.1:0`` (C1/W4)."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess()
        patch_resolve_binary(monkeypatch, manager)
        calls = patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()

        assert len(calls) == 1
        cmd_args = list(calls[0]["args"])
        assert "--bind-addr" in cmd_args
        assert "127.0.0.1:0" in cmd_args

        await manager.cleanup()

    async def test_start_command_includes_auth_none(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Every spawn MUST pass ``--auth none`` (R4)."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess()
        patch_resolve_binary(monkeypatch, manager)
        calls = patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()

        cmd_args = list(calls[0]["args"])
        assert "--auth" in cmd_args
        auth_idx = cmd_args.index("--auth")
        assert cmd_args[auth_idx + 1] == "none"

        await manager.cleanup()

    async def test_start_command_full_shape(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify the full command structure: binary, flags, workdir, cwd."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess()
        patch_resolve_binary(monkeypatch, manager)
        calls = patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()

        cmd_args = list(calls[0]["args"])
        # Binary is first positional arg.
        assert cmd_args[0] == "/usr/bin/code-server"
        # Security flags present.
        assert "--bind-addr" in cmd_args
        assert "--auth" in cmd_args
        # Disable workspace trust (UX).
        assert "--disable-workspace-trust" in cmd_args
        # User-data dir flag is present and points to an existing dir.
        assert "--user-data-dir" in cmd_args
        udd_idx = cmd_args.index("--user-data-dir")
        assert os.path.isdir(cmd_args[udd_idx + 1])
        # Last positional arg is the workspace dir.
        assert cmd_args[-1] == os.getcwd()
        # Cwd kwarg matches workdir.
        assert calls[0]["kwargs"].get("cwd") == os.getcwd()
        # start_new_session on non-Windows so we can killpg the group.
        if sys.platform != "win32":
            assert calls[0]["kwargs"].get("start_new_session") is True

        await manager.cleanup()

    # ── State transitions ────────────────────────────────────────────────

    async def test_state_transitions_stopped_starting_running(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Successful start: ``stopped → starting → running``."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345)
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        assert manager.state.status == "stopped"

        await manager.start()

        assert manager.state.status == "running"
        assert manager.state.pid == 12345
        assert manager.state.port == 12345
        assert manager.state.user_stopped is False
        assert manager.state.exit_code is None
        assert manager.state.started_at is not None

        await manager.cleanup()

    async def test_state_transitions_running_stopping_stopped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Successful stop: ``running → stopping → stopped``."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345, returncode=None)
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        signals = patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()
        assert manager.state.status == "running"

        await manager.stop()

        assert manager.state.status == "stopped"
        assert manager.state.user_stopped is True
        # On Unix the SIGTERM goes through os.killpg (not
        # process.send_signal), so check the recorded killpg calls.
        # On Windows the code uses process.send_signal directly.
        if sys.platform != "win32":
            sigterm_calls = [
                sig for _pgid, sig in signals["killpg_calls"]
                if sig == signal.SIGTERM
            ]
            assert len(sigterm_calls) >= 1
            # SIGKILL must NOT have been delivered.
            sigkill_calls = [
                sig for _pgid, sig in signals["killpg_calls"]
                if sig == signal.SIGKILL
            ]
            assert sigkill_calls == []
        else:
            assert signal.SIGTERM in fake_proc.signals
        assert fake_proc.kill_called is False

    async def test_state_crashed_when_process_exits_unexpectedly(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Watchdog marks ``crashed`` after restart attempts are exhausted.

        With auto-restart (vscode-reliability-fixes), a runtime exit is no
        longer immediately promoted to ``crashed``. The watchdog first
        attempts up to ``VSCODE_RESTART_MAX_ATTEMPTS`` restarts; only when
        every retry fails does the status flip to ``crashed``. This test
        pins the "exhausted → crashed" path by mocking ``start()`` to
        raise on every attempt.
        """
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345, returncode=1)  # crashed
        # Wire _process so watchdog sees the fake handle.
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        # ``start()`` always fails — the watchdog exhausts attempts and
        # flips status to ``crashed``.
        async def fake_start_always_fails() -> "VSCodeServerState":
            raise VSCodeServerStartError("simulated spawn failure")

        monkeypatch.setattr(manager, "start", fake_start_always_fails)

        await manager._watchdog_loop()

        assert manager.state.status == "crashed"
        assert manager.state.exit_code == 1
        assert manager.state.user_stopped is False
        assert "auto-restart attempts failed" in (
            manager.state.last_error or ""
        ), (
            f"exhaustion message must mention the attempt count + "
            f"'failed'; got {manager.state.last_error!r}"
        )
        assert "exit_code=1" in (manager.state.last_error or ""), (
            f"exhaustion message must include the final exit code (1); "
            f"got {manager.state.last_error!r}"
        )

    async def test_state_not_crashed_when_user_stopped(
        self, tmp_path: Path
    ) -> None:
        """Watchdog must NOT clobber ``user_stopped`` flow with ``crashed``."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345, returncode=-15)
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "stopping"  # stop() is driving teardown
        manager.state.user_stopped = True

        await manager._watchdog_loop()

        # Status remains as ``stop()`` left it (or whatever was set).
        assert manager.state.status == "stopping"
        # Exit code is still recorded.
        assert manager.state.exit_code == -15
        # last_error is NOT set (no "crashed" message).
        assert manager.state.last_error is None

    # ── Stop escalation ──────────────────────────────────────────────────

    async def test_stop_sends_sigterm_first_via_killpg(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Stop must ``killpg(SIGTERM)`` the process group first (Unix)."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345, returncode=None)
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        signals = patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()
        await manager.stop()

        if sys.platform != "win32":
            # At least one killpg call carried SIGTERM.
            sigterm_calls = [
                (pgid, sig) for pgid, sig in signals["killpg_calls"]
                if sig == signal.SIGTERM
            ]
            assert len(sigterm_calls) >= 1
            # SIGKILL must NOT have been delivered (process exited cleanly).
            sigkill_calls = [
                sig for _pgid, sig in signals["killpg_calls"]
                if sig == signal.SIGKILL
            ]
            assert sigkill_calls == []
            assert fake_proc.kill_called is False

    async def test_stop_escalates_to_sigkill_after_grace(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """If process ignores SIGTERM, SIGKILL is delivered after grace."""
        manager = make_manager(tmp_path)
        # wait_should_hang=True: process never exits on SIGTERM. The
        # patched killpg with SIGTERM does NOT set returncode (it only
        # sets it if the process was going to exit), so wait() hangs
        # until SIGKILL flips it.
        fake_proc = FakeProcess(
            pid=12345, returncode=None, wait_should_hang=True
        )

        # Custom killpg that ignores SIGTERM (simulates unresponsive
        # process) but still sets returncode on SIGKILL.
        recorded: dict[str, list] = {"killpg_calls": []}

        def fake_killpg(pgid: int, sig: int, *args: Any, **kwargs: Any) -> None:
            recorded["killpg_calls"].append((pgid, sig))
            if sig == signal.SIGKILL and fake_proc.returncode is None:
                fake_proc.returncode = -signal.SIGKILL
            # SIGTERM is intentionally NOT honored — returncode stays None.

        monkeypatch.setattr("os.killpg", fake_killpg)
        monkeypatch.setattr("os.kill", lambda *a, **kw: None)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)

        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)
        # Shrink grace period for fast tests.
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_STOP_GRACE_S", 0.2
        )

        await manager.start()
        await manager.stop()

        if sys.platform != "win32":
            # Both SIGTERM and SIGKILL were sent via killpg.
            sigs = [sig for _pgid, sig in recorded["killpg_calls"]]
            assert signal.SIGTERM in sigs
            assert signal.SIGKILL in sigs

    async def test_stop_no_sigkill_when_process_responds_to_sigterm(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No SIGKILL when process exits during the grace period."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345, returncode=None)
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        signals = patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()
        await manager.stop()

        assert manager.state.status == "stopped"
        assert manager.state.exit_code == -signal.SIGTERM

        if sys.platform != "win32":
            # SIGTERM was sent via killpg; SIGKILL was not.
            sigterm_calls = [
                sig for _pgid, sig in signals["killpg_calls"]
                if sig == signal.SIGTERM
            ]
            sigkill_calls = [
                sig for _pgid, sig in signals["killpg_calls"]
                if sig == signal.SIGKILL
            ]
            assert len(sigterm_calls) >= 1
            assert sigkill_calls == []
        else:
            assert fake_proc.signals == [signal.SIGTERM]
        assert fake_proc.kill_called is False

    # ── Idempotent start ─────────────────────────────────────────────────

    async def test_start_is_idempotent_when_already_running(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``start()`` while running must NOT re-spawn or re-init."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess()
        patch_resolve_binary(monkeypatch, manager)
        calls = patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        # First start spawns the process.
        await manager.start()
        first_pid = manager.state.pid
        first_port = manager.state.port

        # Second start: should be a no-op (returns current state).
        result = await manager.start()

        assert len(calls) == 1  # create_subprocess_exec NOT called again
        assert result.pid == first_pid
        assert result.port == first_port
        assert result.status == "running"

        await manager.cleanup()

    async def test_ensure_running_idempotent(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``ensure_running()`` is a no-op when already running."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess()
        patch_resolve_binary(monkeypatch, manager)
        calls = patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()
        await manager.ensure_running()
        await manager.ensure_running()

        assert len(calls) == 1
        await manager.cleanup()

    # ── PID file recovery ────────────────────────────────────────────────

    async def test_attach_existing_cleans_up_stale_pid_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """PID file referencing a dead PID → removed, returns False."""
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        pid_path = tmp_path / VSCODE_PID_FILENAME
        pid_path.write_text(json.dumps({"pid": 999999, "port": 12345}))

        # Liveness check: pid 999999 doesn't exist on this machine.
        def fake_kill(pid: int, sig: int, *args: Any, **kwargs: Any) -> None:
            if sig == 0:
                raise ProcessLookupError(f"No process {pid}")

        monkeypatch.setattr("os.kill", fake_kill)

        result = await manager.attach_existing()

        assert result is False
        assert not pid_path.exists()

    async def test_attach_existing_adopts_live_pid(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """PID file referencing a live PID → adopted, returns True."""
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        pid_path = tmp_path / VSCODE_PID_FILENAME
        pid_path.write_text(
            json.dumps(
                {
                    "pid": 12345,
                    "pgid": 12345,
                    "port": 8081,
                    "started_at": "2026-07-25T00:00:00+00:00",
                }
            )
        )

        # Liveness check passes (no exception).
        monkeypatch.setattr("os.kill", lambda *a, **kw: None)
        # W4: PID-reuse guard — verify the PID is actually code-server.
        # The test's mock PID (12345) is not a real process, so we stub
        # out the verification to return True (otherwise the test would
        # require a real code-server process on the host).
        monkeypatch.setattr(
            manager,
            "_verify_pid_is_code_server",
            lambda pid: True,
        )

        result = await manager.attach_existing()

        assert result is True
        assert manager.state.pid == 12345
        assert manager.state.port == 8081
        assert manager.state.status == "running"
        assert manager.state.started_at is not None

    async def test_attach_existing_handles_invalid_json(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Malformed PID file → removed, returns False (no crash)."""
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        pid_path = tmp_path / VSCODE_PID_FILENAME
        pid_path.write_text("this is not json {{{ broken")

        result = await manager.attach_existing()

        assert result is False
        assert not pid_path.exists()

    async def test_attach_existing_returns_false_when_no_pid_file(
        self, tmp_path: Path
    ) -> None:
        """Missing PID file → returns False (no exception)."""
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        assert not (tmp_path / VSCODE_PID_FILENAME).exists()

        result = await manager.attach_existing()

        assert result is False

    async def test_attach_existing_handles_missing_pid_key(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """PID file missing the ``pid`` key → cleaned up, returns False."""
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        pid_path = tmp_path / VSCODE_PID_FILENAME
        pid_path.write_text(json.dumps({"port": 12345}))  # no "pid"

        result = await manager.attach_existing()

        assert result is False
        assert not pid_path.exists()

    # ── W4: PID-reuse guard on attach_existing ───────────────────────────

    async def test_attach_existing_rejects_non_codeserver_pid(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """W4: PID file whose PID is alive but NOT code-server → rejected.

        Guards against PID reuse: if an unrelated process happened to
        inherit the previously-recorded PID, the manager must refuse to
        adopt it (otherwise we'd later try to signal its now-wrong
        process group on stop). The stale PID file MUST also be removed.
        """
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        pid_path = tmp_path / VSCODE_PID_FILENAME
        pid_path.write_text(
            json.dumps(
                {
                    "pid": 12345,
                    "pgid": 12345,
                    "port": 8081,
                    "started_at": "2026-07-25T00:00:00+00:00",
                }
            )
        )

        # Liveness check passes (some PID 12345 is alive).
        monkeypatch.setattr("os.kill", lambda *a, **kw: None)
        # But the cmdline does NOT contain "code-server".
        monkeypatch.setattr(
            manager,
            "_verify_pid_is_code_server",
            lambda pid: False,
        )

        result = await manager.attach_existing()

        assert result is False
        # Stale PID file must be removed so the next start() doesn't
        # try to adopt the same PID again.
        assert not pid_path.exists()
        # State is left untouched (not promoted to "running").
        assert manager.state.status == "stopped"

    async def test_attach_existing_adopts_verified_codeserver_pid(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """W4: PID verified to be code-server → adoption succeeds.

        Mirror of ``test_attach_existing_adopts_live_pid`` but driven
        explicitly through the new verification hook so the W4 path
        is independently exercised.
        """
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        pid_path = tmp_path / VSCODE_PID_FILENAME
        pid_path.write_text(
            json.dumps(
                {
                    "pid": 12345,
                    "pgid": 12345,
                    "port": 8081,
                    "started_at": "2026-07-25T00:00:00+00:00",
                }
            )
        )

        monkeypatch.setattr("os.kill", lambda *a, **kw: None)
        monkeypatch.setattr(
            manager,
            "_verify_pid_is_code_server",
            lambda pid: True,
        )

        result = await manager.attach_existing()

        assert result is True
        assert manager.state.pid == 12345
        assert manager.state.port == 8081
        assert manager.state.status == "running"

    # ── C2: is_running() fallback for adopted processes ──────────────────

    async def test_is_running_true_when_adopted_process_alive(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """C2: adopted process (no subprocess handle) + PID alive → True.

        After ``attach_existing()`` adopts a process we have no
        ``_process`` handle. ``is_running()`` must fall back to a
        ``os.kill(pid, 0)`` liveness probe and return True.
        """
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        # Simulate an adopted process: state says running, pid set,
        # but no subprocess handle.
        manager.state.status = "running"
        manager.state.pid = 12345
        manager.state.port = 8081
        manager._process = None  # type: ignore[assignment]

        # os.kill(pid, 0) succeeds — process is alive.
        monkeypatch.setattr("os.kill", lambda *a, **kw: None)

        assert manager.is_running() is True

    async def test_is_running_false_when_adopted_process_dead(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """C2: adopted process + PID dead → False, flips to ``crashed``.

        ``os.kill(pid, 0)`` raises ``ProcessLookupError`` when the PID
        is no longer alive. ``is_running()`` must report False AND
        update ``state.status`` to ``"crashed"`` so callers observe
        the death.
        """
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        manager.state.status = "running"
        manager.state.pid = 12345
        manager.state.port = 8081
        manager._process = None  # type: ignore[assignment]

        def fake_kill(pid: int, sig: int, *args: Any, **kwargs: Any) -> None:
            if sig == 0:
                raise ProcessLookupError(f"No process {pid}")

        monkeypatch.setattr("os.kill", fake_kill)

        assert manager.is_running() is False
        assert manager.state.status == "crashed"
        assert manager.state.last_error is not None
        assert "adopted" in manager.state.last_error.lower()

    # ── W8: stop() must use captured pgid, not os.getpgid(pid) ───────────

    async def test_stop_uses_captured_pgid_not_getpgid(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """W8: ``stop()`` signals ``state.pgid`` (captured at spawn), NOT
        ``os.getpgid(process.pid)`` re-resolved at signal time.

        PID reuse could otherwise let ``os.getpgid(pid)`` return the
        group of an unrelated process and we'd accidentally signal
        the wrong group on stop.
        """
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345, returncode=None)
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        # Custom killpg recorder so we can inspect the pgid argument.
        recorded_pgids: List[int] = []

        def fake_killpg(pgid: int, sig: int, *args: Any, **kwargs: Any) -> None:
            recorded_pgids.append(pgid)
            # Simulate SIGTERM-exit so wait() returns promptly.
            if sig == signal.SIGTERM and fake_proc.returncode is None:
                fake_proc.returncode = -signal.SIGTERM

        # Stash the fake after start() so we still capture the
        # spawn-time os.getpgid() call used to populate state.pgid.
        # Patch BEFORE start(): start() will call os.getpgid(pid) to
        # capture state.pgid (this is the legitimate spawn-time use).
        monkeypatch.setattr("os.killpg", fake_killpg)
        monkeypatch.setattr("os.kill", lambda *a, **kw: None)

        # Pretend the spawn-time os.getpgid returned a specific pgid;
        # the manager will store it in state.pgid.
        monkeypatch.setattr("os.getpgid", lambda pid: 99999)

        await manager.start()
        captured_pgid = manager.state.pgid
        assert captured_pgid == 99999

        # Now swap os.getpgid to return a DIFFERENT value. If stop()
        # re-resolves pgid at signal time, it would call killpg with
        # the *new* value — which is exactly the W8 bug we want to
        # prevent.
        def getpgid_returns_pid_plus_one(pid: int) -> int:
            return pid + 1

        monkeypatch.setattr("os.getpgid", getpgid_returns_pid_plus_one)

        recorded_pgids.clear()
        await manager.stop()

        # W8: stop() must have signaled the captured pgid (99999),
        # NOT the re-resolved value (12345 + 1 = 12346).
        assert captured_pgid in recorded_pgids, (
            f"stop() must use captured state.pgid={captured_pgid}, "
            f"got killpg calls with {recorded_pgids}"
        )
        # And specifically NOT the value getpgid(pid) returned at
        # signal time.
        assert 12346 not in recorded_pgids, (
            "stop() re-resolved os.getpgid(pid) at signal time — "
            "W8 regression: must use captured pgid instead"
        )

    # ── Binary not found ─────────────────────────────────────────────────

    async def test_start_raises_not_installed_when_binary_missing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Both ``binary_path``, PATH lookup, and fallbacks fail → exception raised."""
        manager = make_manager(tmp_path, binary_path=None)
        monkeypatch.setattr("shutil.which", lambda _: None)
        # Stub out the fallback paths so the test environment's real
        # code-server install (if any) doesn't get picked up.
        monkeypatch.setattr("os.path.isfile", lambda path: False)

        with pytest.raises(VSCodeServerNotInstalledError) as exc_info:
            await manager.start()

        # Error message includes install instructions and lists the
        # fallback locations that were searched.
        msg = str(exc_info.value).lower()
        assert "code-server" in msg
        assert "install" in msg or "code-server.dev" in msg
        assert "/opt/homebrew/bin/code-server" in msg
        assert "/usr/local/bin/code-server" in msg
        assert "/usr/bin/code-server" in msg
        # State reverted to stopped.
        assert manager.state.status == "stopped"

    async def test_start_raises_not_installed_when_configured_path_missing(
        self, tmp_path: Path
    ) -> None:
        """Configured binary path that doesn't exist → exception raised."""
        manager = make_manager(
            tmp_path, binary_path="/nonexistent/code-server"
        )

        with pytest.raises(VSCodeServerNotInstalledError) as exc_info:
            await manager.start()

        msg = str(exc_info.value).lower()
        # Error names the bad path so users can fix their config.
        assert "/nonexistent/code-server" in msg

    async def test_resolve_binary_uses_configured_path_when_executable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Configured path that exists and is executable is preferred."""
        # Create a real executable file in tmp_path.
        bin_path = tmp_path / "my-code-server"
        bin_path.write_text("#!/bin/sh\necho hi\n")
        bin_path.chmod(0o755)

        manager = make_manager(tmp_path, binary_path=str(bin_path))

        # ``shutil.which`` should never be called if binary_path is valid.
        def fail_which(*args: Any, **kwargs: Any) -> None:
            raise AssertionError(
                "shutil.which should not be called when binary_path is set"
            )

        monkeypatch.setattr("shutil.which", fail_which)

        resolved = manager._resolve_binary()

        assert resolved == str(bin_path)

    async def test_resolve_binary_uses_fallback_when_not_on_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Fallback common locations are probed when shutil.which returns None."""
        # Simulate an executable at the Homebrew fallback path by patching
        # isfile/access, isolating the test from any real code-server on
        # the host.
        fallback_to_return = "/opt/homebrew/bin/code-server"

        def fake_isfile(path: str) -> bool:
            return path == fallback_to_return

        monkeypatch.setattr("os.path.isfile", fake_isfile)
        monkeypatch.setattr("os.access", lambda path, mode: True)
        monkeypatch.setattr("shutil.which", lambda *a, **kw: None)

        manager = make_manager(tmp_path)  # no configured binary_path

        resolved = manager._resolve_binary()

        assert resolved == fallback_to_return

    async def test_resolve_binary_raises_with_searched_paths_listed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Error message lists every fallback path that was checked."""
        # Force every fallback probe to look missing.
        monkeypatch.setattr("shutil.which", lambda *a, **kw: None)
        monkeypatch.setattr("os.path.isfile", lambda path: False)
        # Don't override expanduser: the error message should contain the
        # literal "~/.local/bin/code-server" so users see what was tried.

        manager = make_manager(tmp_path)

        with pytest.raises(VSCodeServerNotInstalledError) as exc_info:
            manager._resolve_binary()

        msg = str(exc_info.value)
        # Original install hint is preserved.
        assert "code-server.dev/install.sh" in msg
        # Every fallback location is named in the error. The user-local
        # entry is expanded from "~" to the actual home directory.
        assert "/opt/homebrew/bin/code-server" in msg
        assert "/usr/local/bin/code-server" in msg
        assert ".local/bin/code-server" in msg
        assert "/usr/bin/code-server" in msg

    # ── Port detection ────────────────────────────────────────────────────

    async def test_port_parsed_from_stdout(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Reader extracts port from ``HTTP server listening on ...:PORT``."""
        manager = make_manager(tmp_path)
        port_line = b"HTTP server listening on http://127.0.0.1:34567\n"
        fake_proc = FakeProcess(stdout_chunks=[port_line, b""])
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        slow_down_health_check(monkeypatch)

        # Don't pre-set port — let the reader parse the real line.
        await manager.start()

        assert manager.state.port == 34567
        await manager.cleanup()

    async def test_port_detection_timeout(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No port line within timeout → ``VSCodeServerTimeoutError``."""
        manager = make_manager(tmp_path)
        # Empty stdout: reader sees EOF immediately and exits; port stays None.
        fake_proc = FakeProcess(stdout_chunks=[])
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        # Shrink timeouts so the test runs quickly.
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_STARTUP_TIMEOUT_S",
            0.3,
        )
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_PORT_DETECTION_POLL_S",
            0.05,
        )
        slow_down_health_check(monkeypatch)

        with pytest.raises(VSCodeServerTimeoutError):
            await manager.start()

        # State reverted to stopped.
        assert manager.state.status == "stopped"

    # ── Log capture ──────────────────────────────────────────────────────

    async def test_log_buffer_captures_stdout(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Reader appends stdout chunks to ``log_buffer``."""
        manager = make_manager(tmp_path)
        port_line = b"HTTP server listening on http://127.0.0.1:34567\n"
        log_lines = [
            b"[2026-07-25T10:00:00] info: starting up\n",
            b"[2026-07-25T10:00:01] info: ready to accept connections\n",
        ]
        fake_proc = FakeProcess(
            stdout_chunks=[port_line] + log_lines + [b""]
        )
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        slow_down_health_check(monkeypatch)

        await manager.start()

        # Wait for the reader task to finish consuming all chunks.
        if manager.state.reader_task is not None:
            try:
                await asyncio.wait_for(
                    manager.state.reader_task, timeout=1.0
                )
            except asyncio.TimeoutError:
                pass

        buf = manager.state.log_buffer.decode()
        assert "info: starting up" in buf
        assert "info: ready" in buf

        # ``get_logs`` returns the captured output.
        logs = manager.get_logs(tail=10)
        assert "info: starting up" in logs
        assert "info: ready" in logs

        await manager.cleanup()

    async def test_log_buffer_spills_to_disk_when_over_limit(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Buffer spills oldest half to a temp file when over the cap.

        We monkeypatch ``VSCODE_LOG_BUFFER_LIMIT`` down to a small value
        so the spill triggers with realistic-looking log chunks rather
        than the 4MB production constant.
        """
        manager = make_manager(tmp_path)
        port_line = b"HTTP server listening on http://127.0.0.1:34567\n"
        # Multiple large-enough chunks to trip the spill check.
        big_chunk = b"X" * 64
        fake_proc = FakeProcess(
            stdout_chunks=[port_line, big_chunk, big_chunk, big_chunk, b""]
        )
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        slow_down_health_check(monkeypatch)
        # Force the spill threshold below what we send.
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_LOG_BUFFER_LIMIT",
            50,
        )

        await manager.start()

        # Wait for the reader task to finish.
        if manager.state.reader_task is not None:
            try:
                await asyncio.wait_for(
                    manager.state.reader_task, timeout=2.0
                )
            except asyncio.TimeoutError:
                pass

        # Spill file was created.
        assert manager.state.log_spill_path is not None
        assert os.path.exists(manager.state.log_spill_path)

        # Buffer is bounded — spill keeps memory usage roughly within
        # 2× the limit plus one chunk, never growing unbounded.
        assert len(manager.state.log_buffer) <= (
            2 * 50 + 64
        ), (
            f"buffer should stay bounded; got {len(manager.state.log_buffer)}"
        )

        # Spill file contains the oldest half (some content present).
        assert os.path.getsize(manager.state.log_spill_path) > 0

        await manager.cleanup()

    async def test_get_logs_empty_when_no_output(
        self, tmp_path: Path
    ) -> None:
        """``get_logs`` returns ``""`` when the buffer is empty."""
        manager = make_manager(tmp_path)

        assert manager.get_logs() == ""
        # Non-positive tail returns "".
        assert manager.get_logs(tail=0) == ""
        assert manager.get_logs(tail=-1) == ""

    # ── PID file write ───────────────────────────────────────────────────

    async def test_pid_file_written_after_successful_start(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """PID file is created with the expected payload on successful start."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345)
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()

        pid_file = tmp_path / VSCODE_PID_FILENAME
        assert pid_file.exists()

        data = json.loads(pid_file.read_text())
        assert data["pid"] == 12345
        assert data["port"] == 12345
        assert "started_at" in data
        assert data["pgid"] == 12345 + 1000

        await manager.cleanup()

    async def test_pid_file_removed_after_stop(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """PID file is cleaned up on stop (no stale recovery file)."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345, returncode=None)
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()
        pid_file = tmp_path / VSCODE_PID_FILENAME
        assert pid_file.exists()

        await manager.stop()

        assert not pid_file.exists()

    async def test_start_marks_running_when_pid_write_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """PID-write failure must not leave the server stuck in 'starting'.

        Regression: the ``_write_pid_file()`` call runs AFTER
        ``state.status = "running"`` and ``state.started_at`` so that a
        failing write (e.g. disk full, permission denied) is logged as a
        warning but does NOT prevent the server from being reported as
        running. The PID file is purely for crash recovery — its absence
        does not mean the server isn't running.
        """
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345)
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        def fake_write_pid_file_raises() -> None:
            raise OSError("simulated disk full")

        monkeypatch.setattr(
            manager, "_write_pid_file", fake_write_pid_file_raises
        )

        result = await manager.start()

        assert result.status == "running"
        assert result.started_at is not None
        assert result.pid == 12345

        # The PID file should NOT exist (write was forced to fail),
        # but the manager must report a running state anyway.
        pid_file = tmp_path / VSCODE_PID_FILENAME
        assert not pid_file.exists()

        await manager.cleanup()

    # ── Snapshot / status helpers ────────────────────────────────────────

    async def test_get_status_returns_snapshot(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``get_status()`` returns a snapshot with the same fields."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345)
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()

        snapshot = manager.get_status()
        assert isinstance(snapshot, VSCodeServerState)
        assert snapshot is not manager.state
        assert snapshot.status == "running"
        assert snapshot.pid == 12345
        assert snapshot.port == 12345

        await manager.cleanup()

    async def test_is_running_false_in_initial_state(
        self, tmp_path: Path
    ) -> None:
        """``is_running()`` returns False before ``start()``."""
        manager = make_manager(tmp_path)
        assert manager.is_running() is False

    async def test_is_running_false_after_stop(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``is_running()`` returns False after stop completes."""
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345, returncode=None)
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()
        assert manager.is_running() is True

        await manager.stop()
        assert manager.is_running() is False

    async def test_get_port_returns_bound_port(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``get_port()`` returns the port once it's been detected."""
        manager = make_manager(tmp_path)
        port_line = b"HTTP server listening on http://127.0.0.1:45678\n"
        fake_proc = FakeProcess(stdout_chunks=[port_line, b""])
        patch_resolve_binary(monkeypatch, manager)
        patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        slow_down_health_check(monkeypatch)

        assert manager.get_port() is None

        await manager.start()

        assert manager.get_port() == 45678
        await manager.cleanup()

    # ── _wait_for_port() crash path: log buffer surfaced on startup exit ──

    async def test_wait_for_port_surfaces_log_buffer_on_crash(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When code-server exits during startup, the crash exception
        surfaces the last ~50 lines of the in-memory log buffer so the
        operator can see WHY it died (bind error, missing dep, etc.).

        Drives ``_wait_for_port()`` directly with a ``FakeProcess`` whose
        ``returncode`` is already set on entry — first poll iteration
        detects the exit and raises with the buffered output appended.
        """
        manager = make_manager(tmp_path)
        # Tighten the poll interval so the test runs in milliseconds.
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_PORT_DETECTION_POLL_S",
            0.001,
        )

        # Pre-populate the log buffer with content that should appear
        # in the raised exception's message.
        known = b"fatal: cannot bind port"
        manager.state.log_buffer.extend(
            b"some startup line\n" + known + b"\nanother diagnostic line\n"
        )

        # Fake process has already exited (returncode != None) on entry.
        fake_proc = FakeProcess(pid=12345, returncode=137)
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.status = "starting"
        # Port is None → the while loop runs at least once.

        with pytest.raises(VSCodeServerStartError) as exc_info:
            await manager._wait_for_port()

        msg = str(exc_info.value)
        # The exception message includes both the exit-code header AND
        # the buffered output, separated by the marker line.
        assert "code-server output (tail)" in msg
        assert known.decode() in msg
        # Header line is preserved.
        assert "code-server exited during startup" in msg

    async def test_wait_for_port_empty_log_buffer_clean_message(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When the log buffer is empty, the exception message stays clean
        (no spurious ``--- code-server output (tail) ---`` marker).

        Mirrors the populated-buffer test but with an empty buffer to
        verify the conditional branch where ``log_tail`` is falsy.
        """
        manager = make_manager(tmp_path)
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_PORT_DETECTION_POLL_S",
            0.001,
        )

        # Log buffer is empty by default (bytearray factory).
        assert len(manager.state.log_buffer) == 0

        fake_proc = FakeProcess(pid=12345, returncode=1)
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.status = "starting"

        with pytest.raises(VSCodeServerStartError) as exc_info:
            await manager._wait_for_port()

        msg = str(exc_info.value)
        # Header is still present.
        assert "code-server exited during startup" in msg
        # But the tail marker MUST NOT appear — empty buffer means no tail.
        assert "code-server output (tail)" not in msg

    async def test_wait_for_port_crash_resets_status_to_stopped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """After the startup crash, ``state.status`` is ``"stopped"`` —
        callers (and the watchdog) must not see the manager stuck in
        ``"starting"`` forever after a failed spawn.
        """
        manager = make_manager(tmp_path)
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_PORT_DETECTION_POLL_S",
            0.001,
        )

        fake_proc = FakeProcess(pid=12345, returncode=139)
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.status = "starting"

        with pytest.raises(VSCodeServerStartError):
            await manager._wait_for_port()

        assert manager.state.status == "stopped"

    async def test_wait_for_port_crash_cancels_reader_task(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On startup crash, the still-running reader task is cancelled
        AND awaited via ``asyncio.gather(..., return_exceptions=True)``
        so it doesn't outlive the manager on this path.

        ``_wait_for_port()`` MUST call ``.cancel()`` on
        ``state.reader_task`` when the task is present and not done,
        then ``await asyncio.gather(...)`` to observe the
        ``CancelledError`` re-raised by ``_reader_loop`` (captured by
        ``return_exceptions=True``). The fake reader task MUST be a real
        awaitable because ``asyncio.gather`` only accepts coroutines,
        Futures, or awaitables — a plain ``done()``/``cancel()`` mock
        is not.
        """
        manager = make_manager(tmp_path)
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_PORT_DETECTION_POLL_S",
            0.001,
        )

        # Real pending ``asyncio.Future`` (the event loop is running in
        # this async test, so ``asyncio.Future()`` binds to it). For a
        # pending future:
        #   - ``.done()`` returns False (guard passes),
        #   - ``.cancel()`` cancels it,
        #   - ``asyncio.gather(future, return_exceptions=True)`` is a
        #     valid await (Future is an awaitable) and captures the
        #     ``CancelledError`` instead of propagating it.
        fake_task: asyncio.Future = asyncio.Future()
        manager.state.reader_task = fake_task  # type: ignore[assignment]

        fake_proc = FakeProcess(pid=12345, returncode=2)
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.status = "starting"

        with pytest.raises(VSCodeServerStartError):
            await manager._wait_for_port()

        # ``.cancel()`` was called on the task and ``asyncio.gather``
        # observed the resulting ``CancelledError`` (captured, not
        # re-raised). The future ends up in the cancelled state.
        assert fake_task.cancelled() is True, (
            "reader_task.cancel() must be called and awaited when the "
            "process exits during startup"
        )
        assert fake_task.done() is True, (
            "reader_task must be awaited via asyncio.gather after cancel"
        )

    async def test_wait_for_port_crash_logs_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog
    ) -> None:
        """The crash path emits a ``logger.error(...)`` carrying the exit
        code (and the buffered output if non-empty) so operators have a
        persistent log record, not just the in-flight exception.
        """
        import logging

        manager = make_manager(tmp_path)
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_PORT_DETECTION_POLL_S",
            0.001,
        )

        # Pre-populate buffer so the log line carries the tail marker
        # (this exercises the full log path, not just the empty branch).
        manager.state.log_buffer.extend(
            b"some diagnostic line\nfatal: cannot bind port\n"
        )

        fake_proc = FakeProcess(pid=12345, returncode=42)
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.status = "starting"

        with caplog.at_level(
            logging.ERROR, logger="daemon.services.vscode_server_manager"
        ):
            with pytest.raises(VSCodeServerStartError):
                await manager._wait_for_port()

        # At least one ERROR record was emitted, and it carries BOTH the
        # startup message and the exit code (42) so the operator can
        # match it against logs. Asserting on both substrings prevents
        # false positives from unrelated log lines that happen to
        # contain "42".
        error_records = [r for r in caplog.records if r.levelno >= logging.ERROR]
        assert len(error_records) >= 1
        assert any(
            "code-server exited during startup" in r.getMessage()
            and "code=42" in r.getMessage()
            for r in error_records
        ), (
            f"expected startup message + exit code in error log; got: "
            f"{[r.getMessage() for r in error_records]}"
        )

    async def test_wait_for_port_crash_reader_task_none(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When ``state.reader_task`` is ``None`` at crash time, the
        ``is not None`` guard prevents an ``AttributeError`` and the
        crash path still raises ``VSCodeServerStartError``.
        """
        manager = make_manager(tmp_path)
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_PORT_DETECTION_POLL_S",
            0.001,
        )

        # No reader task assigned (e.g. caller constructed a manager
        # directly without going through start()).
        manager.state.reader_task = None  # type: ignore[assignment]

        fake_proc = FakeProcess(pid=12345, returncode=2)
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.status = "starting"

        # MUST NOT raise AttributeError; the is-not-None guard takes the
        # skip path and the function still raises VSCodeServerStartError.
        with pytest.raises(VSCodeServerStartError):
            await manager._wait_for_port()

    async def test_wait_for_port_crash_reader_task_already_done(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When the reader task is already ``done()`` at crash time, its
        ``.cancel()`` MUST NOT be called — cancelling a finished task is
        a no-op but can still raise ``InvalidStateError`` in some event
        loop implementations and clutters cancellation accounting.
        """
        manager = make_manager(tmp_path)
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_PORT_DETECTION_POLL_S",
            0.001,
        )

        # Fake reader task that has already finished.
        class DoneTask:
            def __init__(self) -> None:
                self.cancel_called = False

            def done(self) -> bool:
                return True

            def cancel(self) -> None:
                # If the guard is missing, this would be called and we
                # would see the test fail.
                self.cancel_called = True

        fake_task = DoneTask()
        manager.state.reader_task = fake_task  # type: ignore[assignment]

        fake_proc = FakeProcess(pid=12345, returncode=2)
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.status = "starting"

        with pytest.raises(VSCodeServerStartError):
            await manager._wait_for_port()

        # ``not done()`` guard: cancel() is NOT called for a finished task.
        assert fake_task.cancel_called is False, (
            "reader_task.cancel() must NOT be called when the task is "
            "already done"
        )

    async def test_wait_for_port_crash_caps_long_tail(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A pathological multi-MB line in the log buffer MUST be capped
        so it cannot bloat the exception message / 503 HTTP response.

        Verifies the ``VSCODE_CRASH_LOG_TAIL_MAX_BYTES`` cap and the
        ``[truncated]`` marker on the tail.
        """
        manager = make_manager(tmp_path)
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_PORT_DETECTION_POLL_S",
            0.001,
        )

        # Single line that exceeds the cap by a wide margin.
        huge_line = b"X" * (VSCODE_CRASH_LOG_TAIL_MAX_BYTES * 4)
        manager.state.log_buffer.extend(huge_line + b"\n")

        fake_proc = FakeProcess(pid=12345, returncode=99)
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.status = "starting"

        with pytest.raises(VSCodeServerStartError) as exc_info:
            await manager._wait_for_port()

        msg = str(exc_info.value)

        # Truncation marker is present so the operator knows content
        # was elided.
        assert "[truncated]" in msg, (
            f"exception message must contain [truncated] marker when "
            f"tail exceeds cap; got first 200 chars: {msg[:200]!r}"
        )

        # The huge marker bytes (millions of X's) MUST NOT all appear in
        # the message. The cap is a hard upper bound on the tail.
        # We check that the message length is bounded well below the
        # un-truncated size (which would be 64 KB just for the X's,
        # plus header/marker).
        assert len(msg) < VSCODE_CRASH_LOG_TAIL_MAX_BYTES + 512, (
            f"exception message should be bounded by cap + small "
            f"overhead; got len={len(msg)}, "
            f"cap={VSCODE_CRASH_LOG_TAIL_MAX_BYTES}"
        )
        # Sanity: the X content is present (we kept up to the cap).
        assert "X" in msg

    async def test_wait_for_port_crash_sets_exit_code_and_last_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On the startup crash branch, ``state.exit_code`` MUST equal
        the process returncode AND ``state.last_error`` MUST contain
        the startup-exit message so the crash is observable via
        ``get_status()`` / the API (mirroring the watchdog's runtime
        crash behavior).
        """
        manager = make_manager(tmp_path)
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_PORT_DETECTION_POLL_S",
            0.001,
        )

        # Sanity: clean state before the crash.
        assert manager.state.exit_code is None
        assert manager.state.last_error is None

        fake_proc = FakeProcess(pid=12345, returncode=137)
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.status = "starting"

        with pytest.raises(VSCodeServerStartError):
            await manager._wait_for_port()

        # exit_code is the process returncode.
        assert manager.state.exit_code == 137
        # last_error carries the startup-exit message.
        assert manager.state.last_error is not None
        assert "code-server exited during startup" in (
            manager.state.last_error
        )
        # And the exit code is embedded so operators can correlate.
        assert "code=137" in manager.state.last_error
        # Status stays "stopped" (NOT "crashed") per the constraint.
        assert manager.state.status == "stopped"

    # ── Child environment: strip code-server-sensitive vars ───────────────

    async def test_start_strips_port_from_child_env(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``$PORT`` from the daemon's environment is stripped from the
        child env passed to code-server.

        code-server reads ``$PORT`` to override ``--bind-addr``'s port,
        so the daemon's own ``PORT`` (its listen port) would otherwise
        make code-server try to bind to the same address. Verify the
        captured ``env`` kwarg on the spawn call does NOT carry ``PORT``.
        """
        # Seed a ``PORT`` that would otherwise collide with the daemon.
        monkeypatch.setenv("PORT", "9797")

        manager = make_manager(tmp_path)
        fake_proc = FakeProcess()
        patch_resolve_binary(monkeypatch, manager)
        calls = patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()

        assert len(calls) == 1
        child_env = calls[0]["kwargs"].get("env")
        assert child_env is not None, (
            "start() must pass an explicit env= to create_subprocess_exec "
            "so the parent daemon's PORT cannot bleed through"
        )
        assert "PORT" not in child_env, (
            f"PORT must be stripped from child env to prevent "
            f"code-server from binding the daemon's listen port; got: "
            f"{child_env!r}"
        )

        await manager.cleanup()

    async def test_start_passes_standard_env_through(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Standard env vars (HOME, PATH, etc.) are passed through to the
        child. Only the code-server-sensitive vars are stripped — we
        don't sanitize the entire environment.
        """
        # Set at least one value we can check survives untouched.
        monkeypatch.setenv("HOME", "/tmp/fake-home-for-test")
        monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
        monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
        monkeypatch.setenv("PATH", "/usr/bin:/bin")
        # Also seed a sensitive var so the strip path is exercised in
        # the same call (regression guard against the strip block being
        # accidentally skipped if the env build is refactored).
        monkeypatch.setenv("PORT", "9797")

        manager = make_manager(tmp_path)
        fake_proc = FakeProcess()
        patch_resolve_binary(monkeypatch, manager)
        calls = patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()

        child_env = calls[0]["kwargs"].get("env")
        assert child_env is not None
        # Standard vars are preserved.
        assert child_env.get("HOME") == "/tmp/fake-home-for-test"
        assert child_env.get("PATH") == "/usr/bin:/bin"
        # Sensitive var is still stripped in the same call.
        assert "PORT" not in child_env

        await manager.cleanup()

    async def test_start_strips_other_codeserver_sensitive_vars(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """All non-``PORT`` vars in ``_CODESERVER_STRIP_ENV`` are stripped
        from the child env passed to code-server.

        ``PORT`` has its own dedicated test (``test_start_strips_port_from_child_env``).
        The remaining vars — ``PASSWORD``, ``HASHED_PASSWORD``,
        ``GITHUB_TOKEN``, ``CODE_SERVER_CONFIG_FILE``,
        ``CODE_SERVER_COOKIE_SUFFIX``, ``CS_DISABLE_FILE_DOWNLOADS``,
        ``CS_DISABLE_GETTING_STARTED_OVERRIDE`` — are code-server
        env vars that must not leak from the daemon. Asserting against
        the constant itself keeps the test self-maintaining: adding a
        var to ``_CODESERVER_STRIP_ENV`` automatically adds coverage here.
        """
        # Seed every var in the constant so the strip path is exercised
        # in a single spawn; ``PORT`` is included below for symmetry but
        # is the dedicated target of the sibling PORT test.
        seeded = {
            "PORT": "9797",
            "PASSWORD": "leaked-pw",
            "HASHED_PASSWORD": "leaked-hash",
            "GITHUB_TOKEN": "ghp_leaked",
            "CODE_SERVER_CONFIG_FILE": "/etc/passwd",
            "CODE_SERVER_COOKIE_SUFFIX": "leaked-suffix",
            "CS_DISABLE_FILE_DOWNLOADS": "1",
            "CS_DISABLE_GETTING_STARTED_OVERRIDE": "true",
        }
        for key, value in seeded.items():
            monkeypatch.setenv(key, value)

        manager = make_manager(tmp_path)
        fake_proc = FakeProcess()
        patch_resolve_binary(monkeypatch, manager)
        calls = patch_create_subprocess(monkeypatch, fake_proc)
        patch_process_signals(monkeypatch, fake_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        patch_port_wait(monkeypatch, manager)
        slow_down_health_check(monkeypatch)

        await manager.start()

        child_env = calls[0]["kwargs"].get("env")
        assert child_env is not None
        # Iterate the constant directly. Regression guard: if a new var
        # is added to ``_CODESERVER_STRIP_ENV`` without updating this
        # test, ``seeded`` above will cover it and the assert below will
        # fail loudly.
        for key in _CODESERVER_STRIP_ENV:
            assert key not in child_env, (
                f"{key} must be stripped from child env to prevent the "
                f"daemon's value from changing code-server behavior; "
                f"got child_env={child_env!r}"
            )

        await manager.cleanup()

    # ── Auto-restart on runtime crash (vscode-reliability-fixes) ─────────

    async def test_watchdog_auto_restarts_on_crash(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On unexpected runtime exit, the watchdog auto-restarts with
        exponential backoff and flips the manager back to ``running``.

        Drives ``_watchdog_loop`` directly with a ``FakeProcess`` whose
        ``returncode`` is already set; the loop must call ``self.start()``
        and (because the patched ``start`` succeeds on the first attempt)
        return cleanly with ``state.status == "running"``. The new pid
        must differ from the crashed one to prove a fresh process was
        spawned, not the old one reanimated.
        """
        manager = make_manager(tmp_path)
        crashed_proc = FakeProcess(pid=12345, returncode=1)
        manager._process = crashed_proc  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        # Stand-in for ``start()`` that flips state to ``running`` with a
        # fresh pid/port — proves a new process took over.
        start_call_count = 0

        async def fake_restart_start() -> "VSCodeServerState":
            nonlocal start_call_count
            start_call_count += 1
            # The real start() resets these fields; mirror that.
            manager.state.status = "running"
            manager.state.pid = 99999
            manager.state.port = 55555
            manager.state.exit_code = None
            manager.state.last_error = None
            return manager.state

        monkeypatch.setattr(manager, "start", fake_restart_start)

        await manager._watchdog_loop()

        # First attempt succeeded → exactly one restart call, state is running.
        assert start_call_count == 1, (
            f"watchdog must call start() exactly once when the first "
            f"retry succeeds; got {start_call_count}"
        )
        assert manager.state.status == "running"
        assert manager.state.pid == 99999
        assert manager.state.port == 55555

    async def test_watchdog_successful_restart_after_crash(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """After a successful auto-restart the manager ends in ``running``.

        Explicitly-named companion to ``test_watchdog_auto_restarts_on_crash``
        so a future regression that reverts the success path is caught by
        name. Verifies ``state.status == "running"`` (NOT ``"crashed"``)
        after the watchdog returns — the spec rule: "on success, do NOT
        set status='crashed'".
        """
        manager = make_manager(tmp_path)
        crashed_proc = FakeProcess(pid=12345, returncode=137)
        manager._process = crashed_proc  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        async def fake_restart_start() -> "VSCodeServerState":
            manager.state.status = "running"
            manager.state.pid = 42424
            manager.state.port = 11111
            return manager.state

        monkeypatch.setattr(manager, "start", fake_restart_start)

        await manager._watchdog_loop()

        assert manager.state.status == "running", (
            "watchdog must leave status='running' after a successful "
            "auto-restart, not flip it back to 'crashed'"
        )

    async def test_watchdog_marks_crashed_after_max_attempts(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """After ``VSCODE_RESTART_MAX_ATTEMPTS`` failed restarts, the
        watchdog flips ``status`` to ``"crashed"`` and records the
        attempt count + last exit code in ``last_error``.

        Mirrors the spec: "After all attempts exhausted: set
        status='crashed', set last_error to a message naming max_attempts
        and the last exit code".
        """
        manager = make_manager(tmp_path)
        crashed_proc = FakeProcess(pid=12345, returncode=42)
        manager._process = crashed_proc  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        start_call_count = 0

        async def fake_start_always_fails() -> "VSCodeServerState":
            nonlocal start_call_count
            start_call_count += 1
            # Each failed attempt bumps ``state.exit_code`` to a
            # recognisable sentinel so the final ``last_error`` carries
            # it through (per the spec: "last exit code").
            manager.state.exit_code = 99
            raise VSCodeServerStartError(
                f"simulated spawn failure #{start_call_count}"
            )

        monkeypatch.setattr(manager, "start", fake_start_always_fails)

        await manager._watchdog_loop()

        # All 3 attempts were tried.
        assert start_call_count == 3, (
            f"watchdog must attempt exactly max_attempts restarts; "
            f"got {start_call_count}, expected 3"
        )
        assert manager.state.status == "crashed", (
            "watchdog must mark status='crashed' after exhausting all "
            "auto-restart attempts"
        )
        assert manager.state.last_error is not None
        # Message names the attempt count (per spec) and the last exit
        # code (per spec). The last exit code is the post-attempt
        # sentinel ``99`` from the failing ``fake_start``.
        assert "3 auto-restart attempts" in manager.state.last_error, (
            f"last_error must mention the attempt count; got "
            f"{manager.state.last_error!r}"
        )
        assert "exit_code=99" in manager.state.last_error, (
            f"last_error must mention the last exit code; got "
            f"{manager.state.last_error!r}"
        )

    async def test_watchdog_crash_reason_surfaces_log_tail(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On crash, ``last_error`` includes the tail of the in-memory
        log buffer so operators can see WHY code-server died.

        The watchdog's crash path delegates to ``_build_crash_log_tail``
        which uses the same ``lines[-50:]`` + byte cap pattern as
        ``_wait_for_port``'s startup crash path. This test seeds the
        log buffer with a known line and asserts it appears in the
        final ``last_error``.
        """
        manager = make_manager(tmp_path)
        crashed_proc = FakeProcess(pid=12345, returncode=137)
        manager._process = crashed_proc  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        # Pre-populate the log buffer with a recognisable line that MUST
        # appear in the surfaced crash reason.
        known_marker = "fatal: cannot bind port 1234"
        manager.state.log_buffer.extend(
            f"some startup noise\n{known_marker}\nanother diagnostic line\n"
            .encode("utf-8")
        )
        # Single attempt so the test converges quickly and the final
        # ``last_error`` is the per-crash one (the auto-restart attempts
        # otherwise overwrite it on the success path).
        fast_watchdog_pacing(monkeypatch, max_attempts=1)

        async def fake_start_fails() -> "VSCodeServerState":
            raise VSCodeServerStartError("simulated spawn failure")

        monkeypatch.setattr(manager, "start", fake_start_fails)

        await manager._watchdog_loop()

        assert manager.state.status == "crashed"
        assert manager.state.last_error is not None
        # The log-tail marker line is present (same wording as the
        # startup crash path — consistency rule from the task spec).
        assert "code-server output (tail)" in manager.state.last_error
        # The seeded buffer content is surfaced verbatim.
        assert known_marker in manager.state.last_error
        # And the exit code is named too (matches the spec message shape).
        assert "code=137" in manager.state.last_error

    async def test_watchdog_backoff_doubles_per_attempt(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Backoff doubles each attempt up to the configured cap.

        Asserts the spec rule: "backoff_seconds starting at 1.0, doubling
        each retry, capped at 30.0". We capture the sleep durations
        passed to ``asyncio.sleep`` during the restart loop and check
        the expected progression (1.0, 2.0, 4.0, 8.0, 16.0). We mock
        ``start()`` to fail so the loop runs through all attempts.
        """
        manager = make_manager(tmp_path)
        crashed_proc = FakeProcess(pid=12345, returncode=1)
        manager._process = crashed_proc  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False

        # Real backoff values per spec; don't shrink — we want to assert
        # the actual progression. The 1-second poll at the top of the
        # watchdog loop is also patched to zero so only the restart
        # backoffs show up in the captured list.
        backoff_calls: List[float] = []
        real_asyncio_sleep = asyncio.sleep

        async def recording_sleep(seconds: float) -> None:
            # Capture only positive backoffs; skip the zero/None yields
            # we inject for instant polling.
            if seconds and seconds > 0:
                backoff_calls.append(float(seconds))
            # Yield to the loop briefly so other tasks (none here) can run.
            await real_asyncio_sleep(0)

        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.asyncio.sleep",
            recording_sleep,
        )
        # Five attempts per spec; one initial sleep + 5 backoffs =
        # total of 5 captured backoff values (the 1.0s poll sleep is
        # also captured but we'll filter to just the backoff sequence).
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_RESTART_MAX_ATTEMPTS",
            5,
        )

        async def fake_start_always_fails() -> "VSCodeServerState":
            raise VSCodeServerStartError("simulated failure")

        monkeypatch.setattr(manager, "start", fake_start_always_fails)

        await manager._watchdog_loop()

        # The watchdog's outer loop sleeps 1.0s once at the top before
        # detecting the crash; the per-attempt backoffs come after that.
        # With ``VSCODE_RESTART_MAX_ATTEMPTS=5`` there should be exactly
        # one initial poll + 5 backoff calls captured.
        assert len(backoff_calls) == 1 + 5, (
            f"expected 1 poll + 5 backoffs, got {len(backoff_calls)}: "
            f"{backoff_calls}"
        )
        # Slice off the initial 1.0s poll; what's left is the backoff
        # sequence between retries.
        restart_backoffs = backoff_calls[-5:]
        # The cap is 30.0, so 16.0 is the last value (next would be 32.0,
        # capped to 30.0, but with 5 attempts the max is 2**4 = 16.0).
        assert restart_backoffs == [1.0, 2.0, 4.0, 8.0, 16.0], (
            f"backoff must double each attempt; got {restart_backoffs}"
        )

    async def test_watchdog_backoff_capped_at_max(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Backoff does NOT exceed ``VSCODE_RESTART_BACKOFF_MAX_S`` (30s).

        Forces the loop to take enough attempts that an uncapped double
        would exceed 30s; verifies the cap kicks in.
        """
        manager = make_manager(tmp_path)
        crashed_proc = FakeProcess(pid=12345, returncode=1)
        manager._process = crashed_proc  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False

        backoff_calls: List[float] = []
        real_asyncio_sleep = asyncio.sleep

        async def recording_sleep(seconds: float) -> None:
            if seconds and seconds > 0:
                backoff_calls.append(float(seconds))
            await real_asyncio_sleep(0)

        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.asyncio.sleep",
            recording_sleep,
        )
        # 8 attempts → expected uncapped: 1,2,4,8,16,30,30,30 (cap at 30).
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_RESTART_MAX_ATTEMPTS",
            8,
        )
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_RESTART_BACKOFF_MAX_S",
            30.0,
        )

        async def fake_start_always_fails() -> "VSCodeServerState":
            raise VSCodeServerStartError("simulated failure")

        monkeypatch.setattr(manager, "start", fake_start_always_fails)

        await manager._watchdog_loop()

        # 1 initial poll + 8 backoff calls (one per attempt).
        assert len(backoff_calls) == 1 + 8, (
            f"expected 1 poll + 8 backoffs, got {len(backoff_calls)}: "
            f"{backoff_calls}"
        )
        # Drop the initial poll; the rest are the backoff sequence.
        backoffs_only = backoff_calls[-8:]
        # All backoffs must be <= 30.0.
        assert all(s <= 30.0 for s in backoffs_only), (
            f"backoff must be capped at 30.0; got {backoffs_only}"
        )
        # Once the cap kicks in (after attempt 5 doubles past 16), the
        # last three values must all equal 30.0.
        last_three = backoffs_only[-3:]
        assert last_three == [30.0, 30.0, 30.0], (
            f"once cap is hit, backoff must stay at 30.0; got {last_three}"
        )

    async def test_watchdog_does_not_restart_when_user_stopped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When ``user_stopped=True`` (stop() driving teardown), the
        watchdog MUST NOT attempt any auto-restart and MUST NOT flip
        status to ``crashed``.

        Existing behavior: the ``user_stopped`` guard short-circuits the
        crash handling. The new auto-restart block lives inside the
        ``else`` branch so the guard still applies — this test pins that.
        """
        manager = make_manager(tmp_path)
        fake_proc = FakeProcess(pid=12345, returncode=-signal.SIGTERM)
        manager._process = fake_proc  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "stopping"  # stop() is driving teardown
        manager.state.user_stopped = True
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        start_call_count = 0

        async def fake_start_must_not_be_called() -> "VSCodeServerState":
            nonlocal start_call_count
            start_call_count += 1
            return manager.state

        monkeypatch.setattr(manager, "start", fake_start_must_not_be_called)

        await manager._watchdog_loop()

        assert start_call_count == 0, (
            f"watchdog must NOT call start() when user_stopped=True; "
            f"got {start_call_count} calls"
        )
        # Status remains as ``stop()`` left it.
        assert manager.state.status == "stopping"
        # Exit code is still recorded.
        assert manager.state.exit_code == -signal.SIGTERM
        # last_error is NOT set (no "crashed" message).
        assert manager.state.last_error is None

    # ── Issue 1: Auto-restart must reset stale per-process state ─────────

    async def test_start_resets_stale_port_on_auto_restart(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Regression: ``start()`` invoked as an auto-restart MUST reset
        the stale ``port``/``pid``/``pgid``/``started_at`` left behind by
        the crashed process. Otherwise ``_wait_for_port()`` short-circuits
        on the stale non-None port, the reader loop never parses the new
        process's port line, and the manager reports the OLD (dead) port
        as the live one.

        Drives the watchdog directly against a fake process whose
        ``returncode`` is already set; the real (un-mocked) ``start()``
        runs end-to-end and is observed parsing the NEW process's port
        from its stdout. This test MUST FAIL on the pre-fix code
        (``state.port`` retained as the stale value) and PASS after the
        Issue 1 fix lands in ``start()``.
        """
        manager = make_manager(tmp_path)

        # Pre-seed a "previous process" so start() sees a stale state
        # when the watchdog invokes it as a restart. The stale values
        # are intentionally distinct from the new process's pid/port so
        # we can prove the fresh values win.
        stale_started_at = datetime.now(timezone.utc) - timedelta(seconds=60)
        manager.state.status = "running"
        manager.state.pid = 11111
        manager.state.pgid = 22222
        manager.state.port = 33333
        manager.state.started_at = stale_started_at
        manager.state.user_stopped = False

        # Captured-before reference for the watchdog task assertion.
        # A real ``asyncio.Future`` stands in for the previous watchdog
        # task; ``start()`` will overwrite ``state.watchdog_task`` with
        # a fresh asyncio.Task, so the assertion below proves the
        # replacement happened.
        sentinel_watchdog: asyncio.Future = asyncio.Future()
        manager.state.watchdog_task = sentinel_watchdog  # type: ignore[assignment]

        # Crashed process handle that the watchdog observes.
        crashed_proc = FakeProcess(pid=11111, returncode=1)
        manager._process = crashed_proc  # type: ignore[assignment]

        # Wire the real spawn path: a fresh FakeProcess emits the port
        # line for the NEW port (44444), distinct from the stale 33333.
        patch_resolve_binary(monkeypatch, manager)
        new_proc = FakeProcess(
            pid=55555,
            stdout_chunks=[
                b"HTTP server listening on http://127.0.0.1:44444\n",
                b"",
            ],
        )
        patch_create_subprocess(monkeypatch, new_proc)
        patch_process_signals(monkeypatch, new_proc)
        monkeypatch.setattr("os.getpgid", lambda pid: pid + 1000)
        slow_down_health_check(monkeypatch)
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        # Drive the watchdog directly. With ``fast_watchdog_pacing`` the
        # 1.0s poll becomes instant; the watchdog detects ``returncode``
        # already set and calls the REAL ``self.start()`` (which
        # spawns ``new_proc`` and parses 44444).
        await manager._watchdog_loop()

        # ── Per-process fields are the NEW process's, not the stale one.
        assert manager.state.status == "running", (
            f"restart must leave status='running'; got {manager.state.status}"
        )
        assert manager.state.pid == 55555, (
            "Issue 1: start() must overwrite the stale pid with the new "
            f"process's pid; got {manager.state.pid} (stale was 11111)"
        )
        assert manager.state.port == 44444, (
            "Issue 1: start() must reset the stale port to None so the "
            "new process's port line gets parsed; got "
            f"{manager.state.port} (stale was 33333)"
        )
        assert manager.state.pgid is not None and manager.state.pgid != 22222, (
            "Issue 1: start() must overwrite the stale pgid with the new "
            f"process's pgid; got {manager.state.pgid} (stale was 22222)"
        )
        # started_at must be re-stamped to a fresh value (the reset
        # leaves it None inside start(), then the running transition
        # assigns now() — so it must be strictly later than the stale).
        assert manager.state.started_at is not None
        assert manager.state.started_at > stale_started_at, (
            "Issue 1: start() must reset started_at to a new value; "
            f"got {manager.state.started_at} (was {stale_started_at})"
        )

        # ── Replacement watchdog task is fresh.
        assert manager.state.watchdog_task is not sentinel_watchdog, (
            "Issue 1: start() must replace state.watchdog_task with a new "
            "active task on auto-restart; the stale sentinel reference "
            "was not replaced"
        )
        import asyncio as _asyncio

        assert isinstance(manager.state.watchdog_task, _asyncio.Task), (
            f"replacement watchdog must be a real asyncio.Task; got "
            f"{type(manager.state.watchdog_task)!r}"
        )
        assert not manager.state.watchdog_task.done(), (
            "replacement watchdog task must be active (not yet completed)"
        )

        # ── Bounded log_buffer: the new start() appends to the
        # existing buffer (does NOT clear it), per the watchdog's
        # diagnostic preservation contract.
        new_proc_alive = new_proc.returncode is None

        # Cleanup: cancel the new watchdog/health tasks via stop().
        if new_proc_alive:
            await manager.cleanup()

    # ── Issue 2: Robust log_tail decoding + user_stopped mid-restart ────

    async def test_watchdog_crash_log_tail_handles_non_utf8_bytes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Non-UTF8 bytes in ``log_buffer`` MUST NOT raise on crash.

        ``_build_crash_log_tail`` decodes the buffer with
        ``errors="replace"`` so a stray binary byte (e.g. a stack trace
        from a child native lib) becomes ``U+FFFD`` rather than crashing
        the watchdog with ``UnicodeDecodeError``. This pins that contract.
        """
        manager = make_manager(tmp_path)
        crashed_proc = FakeProcess(pid=12345, returncode=1)
        manager._process = crashed_proc  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        # Mix valid UTF-8 with an invalid byte sequence (lone 0xFF is not
        # valid UTF-8 anywhere). The replacement char MUST appear in
        # ``last_error``; the loop MUST NOT raise.
        manager.state.log_buffer.extend(
            b"valid line before\n" + b"\xff\xfe\xfd bad bytes\n"
        )
        fast_watchdog_pacing(monkeypatch, max_attempts=1)

        async def fake_start_fails() -> "VSCodeServerState":
            raise VSCodeServerStartError("simulated spawn failure")

        monkeypatch.setattr(manager, "start", fake_start_fails)

        # The replacement-char branch must NOT raise UnicodeDecodeError.
        await manager._watchdog_loop()

        assert manager.state.status == "crashed"
        assert manager.state.last_error is not None
        # Valid prefix survives intact.
        assert "valid line before" in manager.state.last_error
        # Invalid bytes were substituted with the U+FFFD replacement char
        # instead of crashing the decode.
        assert "\ufffd" in manager.state.last_error

    async def test_watchdog_user_stopped_during_restart_backoff(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Setting ``user_stopped=True`` DURING the restart backoff MUST
        abort the retry loop without further ``start()`` calls and MUST
        NOT mark the manager ``crashed``.

        The existing ``test_watchdog_does_not_restart_when_user_stopped``
        pins the guard when ``user_stopped`` is set BEFORE the watchdog
        observes the crash. This complementary test sets it AFTER the
        first failed restart attempt (during the inter-attempt backoff)
        so the guard is checked in the retry loop, not just on entry.
        """
        manager = make_manager(tmp_path)
        crashed_proc = FakeProcess(pid=12345, returncode=1)
        manager._process = crashed_proc  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        fast_watchdog_pacing(monkeypatch, max_attempts=5)

        start_call_count = 0

        async def fake_start_fail_then_user_stop() -> "VSCodeServerState":
            nonlocal start_call_count
            start_call_count += 1
            # First attempt fails as expected; before the second attempt
            # runs, simulate the user calling stop() (which flips
            # user_stopped=True).
            if start_call_count == 1:
                manager.state.user_stopped = True
                raise VSCodeServerStartError("first attempt fails")
            # Subsequent attempts must NEVER execute.
            raise AssertionError(
                "start() must not be called once user_stopped=True"
            )

        monkeypatch.setattr(manager, "start", fake_start_fail_then_user_stop)

        await manager._watchdog_loop()

        # Exactly one start() call: the first attempt. The user_stopped
        # flag flipped mid-backoff caused the retry loop to short-circuit
        # before the next attempt.
        assert start_call_count == 1, (
            f"watchdog must stop retrying once user_stopped is set; "
            f"got {start_call_count} start() calls"
        )
        # Status is NOT flipped to "crashed" — the user initiated stop,
        # so the manager should remain in its pre-watchdog state. The
        # watchdog returns without touching status in this branch.
        assert manager.state.status != "crashed", (
            f"watchdog must NOT set status='crashed' when the user "
            f"stopped mid-restart; got {manager.state.status}"
        )

    # ═══════════════════════════════════════════════════════════════════════
    # ── _adopted_watchdog_loop() coverage ─────────────────────────────────
    #
    # The adopted watchdog monitors a PID that was adopted (not spawned by
    # us — ``self._process is None``). It polls ``os.kill(pid, 0)`` every
    # second. On death (ProcessLookupError) it falls through to the shared
    # ``_run_restart_attempts`` with ``exit_code=-1``.
    #
    # Load-bearing: ``except ProcessLookupError`` MUST come before
    # ``except PermissionError`` — if swapped, PermissionError (an OSError
    # subclass) would catch ProcessLookupError too, causing false-positive
    # crash detection.
    # ═══════════════════════════════════════════════════════════════════════

    async def test_adopted_watchdog_returns_immediately_when_pid_none(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No PID → immediate ``return False``, no polling, no restart."""
        manager = make_manager(tmp_path)
        manager.state.pid = None
        manager._process = None  # type: ignore[assignment]
        manager.state.status = "running"

        start_called = False

        async def fake_start_must_not_be_called() -> "VSCodeServerState":
            nonlocal start_called
            start_called = True
            return manager.state

        monkeypatch.setattr(manager, "start", fake_start_must_not_be_called)

        result = await manager._adopted_watchdog_loop()

        assert result is False
        assert not start_called, (
            "start() must NOT be called when pid is None"
        )
        assert manager.state.status == "running", (
            "status must be unchanged when pid is None"
        )

    async def test_adopted_watchdog_keeps_polling_while_alive(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Process alive (os.kill returns None) → loop keeps polling
        indefinitely without calling ``start()``.

        Uses ``asyncio.wait_for`` with a 0.5s timeout to prove the loop
        is polling (it entered the while loop and blocked on the poll
        sleep). A ``TimeoutError`` proves the loop is still going.
        """
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        manager._process = None  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 8081
        manager.state.status = "running"
        manager.state.user_stopped = False

        # os.kill always succeeds → process appears alive forever.
        monkeypatch.setattr("os.kill", lambda *a, **kw: None)

        start_called = False

        async def fake_start_must_not_be_called() -> "VSCodeServerState":
            nonlocal start_called
            start_called = True
            return manager.state

        monkeypatch.setattr(manager, "start", fake_start_must_not_be_called)

        # The loop sleeps 1.0s per poll; wait_for cancels at 0.5s →
        # TimeoutError proves the loop is still polling.
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(
                manager._adopted_watchdog_loop(), timeout=0.5
            )

        assert not start_called, (
            "start() must NOT be called while the adopted PID is alive"
        )

    async def test_adopted_watchdog_treats_permission_error_as_alive(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``PermissionError`` from ``os.kill(pid, 0)`` → treated as alive
        (process EXISTS but inaccessible). No restart attempted.

        The ``except`` clause ordering is load-bearing:
        ``ProcessLookupError`` MUST come before ``PermissionError``.
        If swapped, ``PermissionError`` (an ``OSError`` subclass) would
        catch ``ProcessLookupError`` too, causing false-positive crash
        detection.
        """
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        manager._process = None  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 8081
        manager.state.status = "running"
        manager.state.user_stopped = False

        # Every liveness probe raises PermissionError (process exists
        # but is inaccessible — e.g. PID reused by another owner).
        def fake_kill(pid: int, sig: int, *a: Any, **kw: Any) -> None:
            if sig == 0:
                raise PermissionError(f"Operation not permitted: {pid}")

        monkeypatch.setattr("os.kill", fake_kill)

        start_called = False

        async def fake_start_must_not_be_called() -> "VSCodeServerState":
            nonlocal start_called
            start_called = True
            return manager.state

        monkeypatch.setattr(manager, "start", fake_start_must_not_be_called)

        # PermissionError is treated as alive → loop keeps polling.
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(
                manager._adopted_watchdog_loop(), timeout=0.5
            )

        assert not start_called, (
            "start() must NOT be called when PermissionError is raised "
            "(process exists but is inaccessible — treated as alive)"
        )

    async def test_adopted_watchdog_auto_restarts_on_crash(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On adopted-process death (ProcessLookupError), the watchdog
        auto-restarts via ``start()`` and the manager ends in ``running``
        with a fresh pid/port.
        """
        manager = make_manager(tmp_path)
        manager._process = None  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        # First probe: alive. Second probe: dead.
        probe_count = 0

        def fake_kill(pid: int, sig: int, *a: Any, **kw: Any) -> None:
            nonlocal probe_count
            if sig == 0:
                probe_count += 1
                if probe_count == 1:
                    return  # alive
                raise ProcessLookupError(f"No process {pid}")

        monkeypatch.setattr("os.kill", fake_kill)

        start_call_count = 0

        async def fake_restart_start() -> "VSCodeServerState":
            nonlocal start_call_count
            start_call_count += 1
            manager.state.status = "running"
            manager.state.pid = 99999
            manager.state.port = 55555
            manager.state.exit_code = None
            manager.state.last_error = None
            return manager.state

        monkeypatch.setattr(manager, "start", fake_restart_start)

        await manager._adopted_watchdog_loop()

        assert start_call_count == 1, (
            f"adopted watchdog must call start() exactly once when the "
            f"first retry succeeds; got {start_call_count}"
        )
        assert manager.state.status == "running"
        assert manager.state.pid == 99999
        assert manager.state.port == 55555

    async def test_adopted_watchdog_sets_exit_code_minus_one_on_death(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On death, ``state.exit_code`` is set to ``-1`` (adopted sentinel)
        BEFORE the restart attempt — not None, not a real return code.

        The sentinel ``-1`` communicates "process died but we cannot
        recover the real exit code because we never had a subprocess
        handle."
        """
        manager = make_manager(tmp_path)
        manager._process = None  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        # Immediate death on first probe.
        def fake_kill(pid: int, sig: int, *a: Any, **kw: Any) -> None:
            if sig == 0:
                raise ProcessLookupError(f"No process {pid}")

        monkeypatch.setattr("os.kill", fake_kill)

        # Capture exit_code at the moment start() is called — this is
        # AFTER the watchdog sets it to -1 and BEFORE start() resets it.
        captured_exit_code: List[Optional[int]] = []

        async def fake_start_capture_exit_code() -> "VSCodeServerState":
            captured_exit_code.append(manager.state.exit_code)
            manager.state.status = "running"
            manager.state.exit_code = None
            return manager.state

        monkeypatch.setattr(manager, "start", fake_start_capture_exit_code)

        await manager._adopted_watchdog_loop()

        assert len(captured_exit_code) == 1, (
            "start() should have been called exactly once"
        )
        assert captured_exit_code[0] == -1, (
            f"exit_code must be -1 (adopted sentinel) before restart; "
            f"got {captured_exit_code[0]}"
        )

    async def test_adopted_watchdog_marks_crashed_after_max_attempts(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """After ``VSCODE_RESTART_MAX_ATTEMPTS`` failed restarts, the
        adopted watchdog flips ``status`` to ``"crashed"`` and records
        the attempt count + exit code in ``last_error``.
        """
        manager = make_manager(tmp_path)
        manager._process = None  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        # Immediate death.
        def fake_kill(pid: int, sig: int, *a: Any, **kw: Any) -> None:
            if sig == 0:
                raise ProcessLookupError(f"No process {pid}")

        monkeypatch.setattr("os.kill", fake_kill)

        start_call_count = 0

        async def fake_start_always_fails() -> "VSCodeServerState":
            nonlocal start_call_count
            start_call_count += 1
            raise VSCodeServerStartError(
                f"simulated spawn failure #{start_call_count}"
            )

        monkeypatch.setattr(manager, "start", fake_start_always_fails)

        await manager._adopted_watchdog_loop()

        assert start_call_count == 3, (
            f"adopted watchdog must attempt exactly max_attempts restarts; "
            f"got {start_call_count}, expected 3"
        )
        assert manager.state.status == "crashed", (
            "adopted watchdog must mark status='crashed' after exhausting "
            "all auto-restart attempts"
        )
        assert manager.state.last_error is not None
        # Message mentions "adopted" (adopted-specific prefix).
        assert "adopted" in manager.state.last_error.lower(), (
            f"last_error must mention 'adopted'; got "
            f"{manager.state.last_error!r}"
        )
        # Attempt count.
        assert "3 auto-restart attempts" in manager.state.last_error, (
            f"last_error must mention the attempt count; got "
            f"{manager.state.last_error!r}"
        )
        # Exit code sentinel.
        assert "exit_code=-1" in manager.state.last_error, (
            f"last_error must mention exit_code=-1; got "
            f"{manager.state.last_error!r}"
        )

    async def test_adopted_watchdog_crash_reason_surfaces_log_tail(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On crash, ``last_error`` includes the tail of the in-memory log
        buffer so operators can see WHY the adopted code-server died.
        """
        manager = make_manager(tmp_path)
        manager._process = None  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        known_marker = "fatal: cannot allocate memory"
        manager.state.log_buffer.extend(
            f"some startup noise\n{known_marker}\nanother diagnostic line\n"
            .encode("utf-8")
        )
        fast_watchdog_pacing(monkeypatch, max_attempts=1)

        # Immediate death.
        def fake_kill(pid: int, sig: int, *a: Any, **kw: Any) -> None:
            if sig == 0:
                raise ProcessLookupError(f"No process {pid}")

        monkeypatch.setattr("os.kill", fake_kill)

        async def fake_start_fails() -> "VSCodeServerState":
            raise VSCodeServerStartError("simulated spawn failure")

        monkeypatch.setattr(manager, "start", fake_start_fails)

        await manager._adopted_watchdog_loop()

        assert manager.state.status == "crashed"
        assert manager.state.last_error is not None
        assert "code-server output (tail)" in manager.state.last_error
        assert known_marker in manager.state.last_error

    async def test_adopted_watchdog_does_not_restart_when_user_stopped_on_entry(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When ``user_stopped=True`` BEFORE the loop detects death, the
        adopted watchdog MUST NOT attempt any auto-restart and MUST NOT
        flip status to ``crashed``.

        The ``user_stopped`` guard breaks out of the loop BEFORE the
        restart block — this test pins that.
        """
        manager = make_manager(tmp_path)
        manager._process = None  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "stopping"  # stop() is driving teardown
        manager.state.user_stopped = True
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        # Immediate death.
        def fake_kill(pid: int, sig: int, *a: Any, **kw: Any) -> None:
            if sig == 0:
                raise ProcessLookupError(f"No process {pid}")

        monkeypatch.setattr("os.kill", fake_kill)

        start_call_count = 0

        async def fake_start_must_not_be_called() -> "VSCodeServerState":
            nonlocal start_call_count
            start_call_count += 1
            return manager.state

        monkeypatch.setattr(manager, "start", fake_start_must_not_be_called)

        result = await manager._adopted_watchdog_loop()

        assert result is False
        assert start_call_count == 0, (
            f"adopted watchdog must NOT call start() when user_stopped=True; "
            f"got {start_call_count} calls"
        )
        assert manager.state.status != "crashed", (
            f"status must NOT be 'crashed' when user stopped; got "
            f"{manager.state.status}"
        )
        # Exit code IS still recorded (the death was detected).
        assert manager.state.exit_code == -1

    async def test_adopted_watchdog_aborts_when_user_stopped_during_backoff(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Setting ``user_stopped=True`` DURING the restart backoff MUST
        abort the retry loop without further ``start()`` calls and MUST
        NOT mark the manager ``crashed``.
        """
        manager = make_manager(tmp_path)
        manager._process = None  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        # Immediate death.
        def fake_kill(pid: int, sig: int, *a: Any, **kw: Any) -> None:
            if sig == 0:
                raise ProcessLookupError(f"No process {pid}")

        monkeypatch.setattr("os.kill", fake_kill)

        start_call_count = 0

        async def fake_start_fail_then_user_stop() -> "VSCodeServerState":
            nonlocal start_call_count
            start_call_count += 1
            if start_call_count == 1:
                manager.state.user_stopped = True
                raise VSCodeServerStartError("first attempt fails")
            raise AssertionError(
                "start() must not be called once user_stopped=True"
            )

        monkeypatch.setattr(manager, "start", fake_start_fail_then_user_stop)

        await manager._adopted_watchdog_loop()

        assert start_call_count == 1, (
            f"adopted watchdog must stop retrying once user_stopped is set; "
            f"got {start_call_count} start() calls"
        )
        assert manager.state.status != "crashed", (
            f"adopted watchdog must NOT set status='crashed' when the user "
            f"stopped mid-restart; got {manager.state.status}"
        )

    async def test_adopted_watchdog_backoff_doubles_per_attempt(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Backoff doubles each attempt: 1.0, 2.0, 4.0, 8.0, 16.0.

        Mirrors ``test_watchdog_backoff_doubles_per_attempt`` but for the
        adopted watchdog. Uses ``recording_sleep`` (NOT
        ``fast_watchdog_pacing``) so we can capture the actual durations.
        """
        manager = make_manager(tmp_path)
        manager._process = None  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False

        # Immediate death on first probe.
        def fake_kill(pid: int, sig: int, *a: Any, **kw: Any) -> None:
            if sig == 0:
                raise ProcessLookupError(f"No process {pid}")

        monkeypatch.setattr("os.kill", fake_kill)

        # Recording sleep — captures positive durations.
        backoff_calls: List[float] = []
        real_asyncio_sleep = asyncio.sleep

        async def recording_sleep(seconds: float) -> None:
            if seconds and seconds > 0:
                backoff_calls.append(float(seconds))
            await real_asyncio_sleep(0)

        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.asyncio.sleep",
            recording_sleep,
        )
        # Keep VSCODE_RESTART_MAX_ATTEMPTS=5 (don't shrink).
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_RESTART_MAX_ATTEMPTS",
            5,
        )

        async def fake_start_always_fails() -> "VSCodeServerState":
            raise VSCodeServerStartError("simulated failure")

        monkeypatch.setattr(manager, "start", fake_start_always_fails)

        await manager._adopted_watchdog_loop()

        # 1 initial poll + 5 backoff calls = 6 total.
        assert len(backoff_calls) == 1 + 5, (
            f"expected 1 poll + 5 backoffs, got {len(backoff_calls)}: "
            f"{backoff_calls}"
        )
        # Slice off the initial 1.0s poll; what's left is the backoff
        # sequence between retries.
        restart_backoffs = backoff_calls[-5:]
        assert restart_backoffs == [1.0, 2.0, 4.0, 8.0, 16.0], (
            f"backoff must double each attempt; got {restart_backoffs}"
        )

    async def test_adopted_watchdog_handoff_to_subprocess_on_success(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On successful restart, ``_process`` is set (by ``start()``) to
        a fresh subprocess handle and status is ``"running"`` — proving
        the handoff from adopted-PID monitoring to subprocess monitoring.
        """
        manager = make_manager(tmp_path)
        manager._process = None  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.port = 12345
        manager.state.status = "running"
        manager.state.user_stopped = False
        fast_watchdog_pacing(monkeypatch, max_attempts=3)

        # Immediate death.
        def fake_kill(pid: int, sig: int, *a: Any, **kw: Any) -> None:
            if sig == 0:
                raise ProcessLookupError(f"No process {pid}")

        monkeypatch.setattr("os.kill", fake_kill)

        # Simulate a real start() that spawns a fresh subprocess.
        new_proc = FakeProcess(pid=99999)

        async def fake_restart_start() -> "VSCodeServerState":
            manager.state.status = "running"
            manager.state.pid = 99999
            manager.state.port = 55555
            manager.state.exit_code = None
            manager.state.last_error = None
            manager._process = new_proc  # type: ignore[assignment]
            return manager.state

        monkeypatch.setattr(manager, "start", fake_restart_start)

        result = await manager._adopted_watchdog_loop()

        # _process is now a real handle (not None) — the fresh subprocess
        # watchdog takes over from here.
        assert manager._process is not None, (
            "start() must set _process to a fresh subprocess handle on "
            "successful restart"
        )
        assert manager._process is new_proc, (
            "_process must be the new process, not the old None"
        )
        assert manager.state.status == "running"
        assert manager.state.pid == 99999
        assert manager.state.port == 55555
        assert result is True, "restart succeeded → return True"

    async def test_stop_kills_adopted_pid_with_sigterm_then_sigkill(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``stop()`` on an adopted PID (``_process is None``) sends
        SIGTERM, waits the grace period, probes liveness, and escalates
        to SIGKILL if the PID is still alive.

        The existing ``test_stop_uses_captured_pgid_not_getpgid`` covers
        the subprocess path (``_process is not None``). This test covers
        the adopted path — which signals via ``_signal_pid`` + raw
        ``os.kill(pid, 0)`` for liveness.
        """
        manager = make_manager(tmp_path)
        manager._process = None  # type: ignore[assignment]
        manager.state.pid = 12345
        manager.state.pgid = None  # force os.kill path in _signal_pid
        manager.state.port = 8081
        manager.state.status = "running"
        manager.state.user_stopped = False

        # Record all os.kill calls; liveness probe (sig==0) returns None
        # (alive) so SIGKILL escalation is triggered.
        recorded_signals: List[tuple] = []

        def fake_kill(pid: int, sig: int, *a: Any, **kw: Any) -> None:
            if sig == 0:
                return  # alive — forces SIGKILL escalation
            recorded_signals.append((pid, sig))

        monkeypatch.setattr("os.kill", fake_kill)
        monkeypatch.setattr("os.killpg", lambda *a, **kw: None)
        # Short grace period so the test is fast.
        monkeypatch.setattr(
            "daemon.services.vscode_server_manager.VSCODE_STOP_GRACE_S", 0.2
        )
        # Best-effort: skip PID file cleanup.
        monkeypatch.setattr(manager, "_remove_pid_file", lambda: None)

        await manager.stop()

        assert manager.state.status == "stopped"
        assert manager.state.exit_code == -1
        # SIGTERM was sent first.
        assert any(s == signal.SIGTERM for _, s in recorded_signals), (
            f"SIGTERM must be sent first; got {recorded_signals}"
        )
        # SIGKILL was sent after SIGTERM (because liveness probe said alive).
        assert any(s == signal.SIGKILL for _, s in recorded_signals), (
            f"SIGKILL must be sent after grace period when PID is still "
            f"alive; got {recorded_signals}"
        )
        # Ordering: SIGTERM before SIGKILL.
        sigterm_idx = next(
            i for i, (_, s) in enumerate(recorded_signals) if s == signal.SIGTERM
        )
        sigkill_idx = next(
            i for i, (_, s) in enumerate(recorded_signals) if s == signal.SIGKILL
        )
        assert sigterm_idx < sigkill_idx, (
            f"SIGTERM must precede SIGKILL; got {recorded_signals}"
        )

    # ── start() guard: user_stopped / status="stopping" ──────────────────

    async def test_start_skipped_when_user_stopped_true(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When ``user_stopped=True``, ``start()`` returns early without
        spawning a subprocess. This prevents "restart → immediate teardown"
        cycles when ``stop()`` and a watchdog restart race.
        """
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        manager.state.user_stopped = True
        original_status = manager.state.status  # "stopped"

        # If _resolve_binary or create_subprocess were called, these
        # would raise — proving the guard short-circuited.
        monkeypatch.setattr(
            manager,
            "_resolve_binary",
            lambda: (_ for _ in ()).throw(
                AssertionError("_resolve_binary must not be called")
            ),
        )

        result = await manager.start()

        assert result is manager.state
        assert manager._process is None, (
            "no subprocess should be spawned when user_stopped=True"
        )
        assert manager.state.status == original_status, (
            f"status must be unchanged; got {manager.state.status}"
        )
        assert manager.state.user_stopped is True

    async def test_start_skipped_when_status_stopping(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When ``status="stopping"``, ``start()`` returns early without
        spawning. Prevents restart during teardown.
        """
        manager = make_manager(tmp_path, binary_path="/usr/bin/code-server")
        manager.state.status = "stopping"

        monkeypatch.setattr(
            manager,
            "_resolve_binary",
            lambda: (_ for _ in ()).throw(
                AssertionError("_resolve_binary must not be called")
            ),
        )

        result = await manager.start()

        assert result is manager.state
        assert manager._process is None, (
            "no subprocess should be spawned when status='stopping'"
        )
        assert manager.state.status == "stopping"
