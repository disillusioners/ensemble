"""Probe-outcome truthfulness — v0.33.9 truthfulness-trio, item 3.

The daemon's self-probe (``daemon/tools/upgrade_tools.py``) and the sibling
shell surface (``scripts/upgrade/status.sh`` via ``lib.sh``'s classifier)
both used to flatten a TIMEOUT and a CONNECTION-REFUSED into one ambiguous
"not answering". This module pins the STRUCTURED outcome contract on BOTH
surfaces and their agreement:

FROZEN CONTRACT — both surfaces, exact substrings
  * timeout    -> "did not answer in <N>s"   (N = that surface's probe
                 budget: python 3.0, shell 5)
  * refused    -> "not reachable (connection refused)"
  * answered   -> unchanged renders (livez version=..., readyz
                 status=... reasons=...)
  * the phrase "not answering" MUST NOT appear in any probe render.
  * the outcome CLASS must agree across the two surfaces; the seconds
    need not (different budgets).
  * never null, never "-" for an outcome.
  * a reachable-but-non-2xx daemon is NOT "not answering": urllib raises
    ``HTTPError`` (a ``URLError`` subclass) — it is rendered as
    "answered with HTTP <code>".

``probe_outcome_class`` below is the SINGLE class vocabulary for both
surfaces; ``tests/unit/tools/test_upgrade_tools.py`` (release_info vs
status.sh parity pin) and ``tests/mocks/upgrade_tools_live_safety_mock.py``
(live-safety S1) import it, so the two surfaces can never drift apart
again.

Network discipline: every live probe here targets a LOCAL stub server or a
just-closed ephemeral port inside the test process — never a real install
port, never a daemon, never a live install path.
"""
from __future__ import annotations

import os
import re
import socket
import subprocess
import threading
import time
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

import daemon.tools.upgrade_tools as ut

# Repo root: tests/unit/tools/test_probe_outcome_truthfulness.py -> parents[3].
REPO_ROOT = Path(__file__).resolve().parents[3]
STATUS_SH = REPO_ROOT / "scripts" / "upgrade" / "status.sh"

# ── The frozen budgets (never changed by this contract — only rendered) ─────
PYTHON_PROBE_BUDGET_S = ut._PROBE_TIMEOUT_S  # 3.0 → rendered "3.0"
SHELL_PROBE_BUDGET_S = 5  # lib.sh _probe_once_classified curl --max-time

# ── The outcome-class vocabulary (shared by BOTH surfaces) ──────────────────
CLASS_TIMEOUT = "timeout"
CLASS_REFUSED = "refused"
CLASS_ANSWERED = "answered"
CLASS_HTTP_ERROR = "http-error"
CLASS_UNAVAILABLE = "unavailable"
CLASS_ERROR = "error"

# Exact failure renders (the frozen substrings, stated once).
RENDER_REFUSED = "not reachable (connection refused)"
RENDER_ANSWERED_DEGRADED = "answered but the body was not valid JSON"
RENDER_UNAVAILABLE = "self-probe unavailable (no daemon port resolved)"


def probe_outcome_class(render_text: str) -> str:
    """The outcome CLASS of a probe render line — python OR shell.

    This is the cross-surface agreement point: both surfaces render the
    failure state in their own words, but the CLASS extracted here must be
    EQUAL for the same daemon state. Legacy "not answering" renders map to
    the dedicated ``not-answering`` class so a regression is visible as a
    class mismatch, never as a silent pass.
    """
    if "did not answer in " in render_text:
        return CLASS_TIMEOUT
    if RENDER_REFUSED in render_text:
        return CLASS_REFUSED
    if "answered with HTTP " in render_text:
        return CLASS_HTTP_ERROR
    if RENDER_UNAVAILABLE in render_text:
        return CLASS_UNAVAILABLE
    if "probe failed (" in render_text:
        return CLASS_ERROR
    if "not answering" in render_text:
        return "not-answering"  # the OLD flat render — a defect by this contract
    if (
        "version=" in render_text
        or "status=" in render_text
        or RENDER_ANSWERED_DEGRADED in render_text
    ):
        return CLASS_ANSWERED
    return "unclassified"


def assert_truthful_render(line: str) -> None:
    """No probe render may flatten, nullify or dash an outcome."""
    assert "not answering" not in line, (
        f"flat 'not answering' render resurfaced: {line!r}"
    )
    assert probe_outcome_class(line) not in {"unclassified", "not-answering"}, (
        f"probe render carries no outcome class (never null, never '-'): {line!r}"
    )


# A livez probe line, as rendered by EITHER surface:
#   failure:  daemon :8399 /livez: not reachable (connection refused)
#   answered: daemon :8399 /livez version=1.2.2
_LIVEZ_LINE_RE = re.compile(r"^daemon :(\S+) /livez(?::| version=)\s?(.*)$")
PROBE_LIVEZ_LINE_RE = _LIVEZ_LINE_RE  # exported name for the mock/parity importers


def livez_probe_lines(out: str) -> list[str]:
    """All livez probe lines from EITHER surface's output (tag-stripped)."""
    lines: list[str] = []
    for raw in out.splitlines():
        line = raw.split("]: ", 1)[-1] if "]: " in raw else raw
        if _LIVEZ_LINE_RE.match(line.strip()):
            lines.append(line.strip())
    return lines


def one_livez_line(out: str, surface: str) -> str:
    lines = livez_probe_lines(out)
    assert len(lines) == 1, (
        f"{surface}: expected exactly ONE livez probe line, got {lines!r}"
    )
    return lines[0]


# ═══════════════════════════ local stub daemon ══════════════════════════════
class _StubDaemon:
    """A LOCAL stub daemon for probe-outcome tests.

    Answers a canned HTTP response, or accepts and STALLS (never answers)
    to exercise the timeout classes at the REAL probe budgets. Binds an
    ephemeral port on 127.0.0.1 (clients fall back to it from ::1);
    daemon threads; never a real install port.
    """

    def __init__(
        self,
        *,
        status: int = 200,
        body: bytes = b'{"version": "9.9.9-probe"}',
        stall: bool = False,
        routes: dict[str, tuple[int, bytes]] | None = None,
    ) -> None:
        stall_seconds = 20.0
        # routes: path → (status, body); falls back to the flat status/body.
        route_map = routes or {"*": (status, body)}

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def do_GET(self) -> None:  # noqa: N802 (stdlib name)
                if stall:
                    # Accept + hold: the CLIENT's socket timeout (3.0s
                    # python / 5s curl) fires first — never the stub's.
                    time.sleep(stall_seconds)
                    return
                resp_status, resp_body = route_map.get(
                    self.path, route_map.get("*", (404, b""))
                )
                self.send_response(resp_status)
                self.send_header(
                    "Content-Type",
                    "application/json" if resp_status == 200 else "text/plain",
                )
                self.send_header("Content-Length", str(len(resp_body)))
                self.end_headers()
                self.wfile.write(resp_body)

            def log_message(self, fmt: str, *args: Any) -> None:
                pass

        self._srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = int(self._srv.server_address[1])
        self._thread = threading.Thread(
            target=self._srv.serve_forever, daemon=True
        )
        self._thread.start()

    def close(self) -> None:
        self._srv.shutdown()
        self._srv.server_close()

    def __enter__(self) -> "_StubDaemon":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def free_tcp_port() -> int:
    """A JUST-RELEASED ephemeral port: nothing listens on it (refused)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


# ═══════════════════════════ harness helpers ════════════════════════════════
def _isolated_home(tmp_path: Path) -> Path:
    """M3 fence: HOME is a tmp dir — never the real home."""
    home = tmp_path / "fakehome"
    home.mkdir(parents=True, exist_ok=True)
    return home


def _fixture_install(tmp_path: Path) -> Path:
    """Minimal staged install (journal + current symlink) written by the REAL
    lib.sh writers — same shape as the parity fixture in
    tests/unit/tools/test_upgrade_tools.py, scoped to what the probe
    renders need. Lives ONLY under tmp_path."""
    inst = tmp_path / "probe-outcome-install"
    (inst / "releases").mkdir(parents=True)
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(_isolated_home(tmp_path)),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
        "INSTALL_DIR": str(inst),
        "POSTGRES_DB": "ensemble_sandbox",
    }
    script = (
        ". lib.sh\n"
        "journal_init\n"
        'journal_set_current "1.2.2"\n'
        'mkdir -p "$INSTALL_DIR/releases/1.2.2"\n'
        'ln -sfn releases/1.2.2 "$INSTALL_DIR/current"\n'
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
    assert (inst / "current").is_symlink()
    # Fence: the fixture must live ONLY under tmp_path (no repo-tree pollution).
    assert not (REPO_ROOT / "scripts" / "upgrade" / "current").exists()
    assert not (REPO_ROOT / "scripts" / "upgrade" / "releases").exists()
    return inst


def _probe_manager(port: int) -> MagicMock:
    manager = MagicMock(name="InstanceManager")
    manager.config.daemon.port = port
    manager._task_repo = None
    manager._queue_repository = None
    return manager


def _tools_for(
    install: Path, port: int, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    """Real create_upgrade_tools aimed at the tmp fixture + the given port."""
    monkeypatch.setenv("ENSEMBLE_SELF_ENV", "sandbox")
    monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: install)
    return {
        t.name: t
        for t in ut.create_upgrade_tools(
            _probe_manager(port), "inst-probe-outcome", agent_id="ari"
        )
    }


def _run_status_sh(install: Path, port: int, tmp_path: Path) -> str:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(_isolated_home(tmp_path)),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
        "TARGET": "sandbox",
        "INSTALL_DIR": str(install),
        "PORT": str(port),
        "POSTGRES_DB": "ensemble_sandbox",
    }
    rc = subprocess.run(
        ["bash", str(STATUS_SH), "sandbox"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert rc.returncode == 0, rc.stderr
    return rc.stdout


def test_module_under_test_is_this_worktree() -> None:
    """The venv's editable .pth may point at ANOTHER worktree — the probe
    module under test must be THIS tree's, or every result here is untrusted."""
    assert Path(ut.__file__).resolve().parents[2] == REPO_ROOT, (
        f"daemon imported from {ut.__file__} — NOT this worktree; "
        "the probe-outcome results are untrusted"
    )


# ══════════════════════ python surface — frozen contract ════════════════════
class TestFrozenContractPythonSurface:
    """release_info / upgrade_status renders (daemon/tools/upgrade_tools.py)."""

    async def test_refused_renders_not_reachable(self, tmp_path, monkeypatch):
        inst = _fixture_install(tmp_path)
        port = free_tcp_port()
        tools = _tools_for(inst, port, monkeypatch)
        out = await tools["release_info"].ainvoke({})
        line = one_livez_line(out, "release_info")
        assert_truthful_render(line)
        assert line == f"daemon :{port} /livez: {RENDER_REFUSED}", line
        assert probe_outcome_class(line) == CLASS_REFUSED

    async def test_timeout_renders_python_budget(self, tmp_path, monkeypatch):
        inst = _fixture_install(tmp_path)
        with _StubDaemon(stall=True) as stub:
            tools = _tools_for(inst, stub.port, monkeypatch)
            out = await tools["release_info"].ainvoke({})
        line = one_livez_line(out, "release_info")
        assert_truthful_render(line)
        assert f"did not answer in {PYTHON_PROBE_BUDGET_S:.1f}s" in line, line
        assert probe_outcome_class(line) == CLASS_TIMEOUT

    @pytest.mark.parametrize("code", [503, 404])
    async def test_http_error_renders_code(self, tmp_path, monkeypatch, code):
        inst = _fixture_install(tmp_path)
        with _StubDaemon(status=code, body=b'{"detail": "warming up"}') as stub:
            tools = _tools_for(inst, stub.port, monkeypatch)
            out = await tools["release_info"].ainvoke({})
        line = one_livez_line(out, "release_info")
        assert_truthful_render(line)
        assert f"answered with HTTP {code}" in line, line
        assert probe_outcome_class(line) == CLASS_HTTP_ERROR

    async def test_answered_render_unchanged(self, tmp_path, monkeypatch):
        inst = _fixture_install(tmp_path)
        with _StubDaemon(status=200, body=b'{"version": "9.9.9-probe"}') as stub:
            tools = _tools_for(inst, stub.port, monkeypatch)
            out = await tools["release_info"].ainvoke({})
        line = one_livez_line(out, "release_info")
        assert_truthful_render(line)
        assert line == f"daemon :{stub.port} /livez version=9.9.9-probe", line
        assert probe_outcome_class(line) == CLASS_ANSWERED

    async def test_answered_with_unparseable_body(self, tmp_path, monkeypatch):
        inst = _fixture_install(tmp_path)
        with _StubDaemon(status=200, body=b"<html>not json</html>") as stub:
            tools = _tools_for(inst, stub.port, monkeypatch)
            out = await tools["release_info"].ainvoke({})
        line = one_livez_line(out, "release_info")
        assert_truthful_render(line)
        assert line == f"daemon :{stub.port} /livez: {RENDER_ANSWERED_DEGRADED}", line
        assert probe_outcome_class(line) == CLASS_ANSWERED  # it DID answer

    async def test_unavailable_renders_no_port(self, tmp_path, monkeypatch):
        inst = _fixture_install(tmp_path)
        tools = _tools_for(inst, 0, monkeypatch)  # port 0 → no self port
        out = await tools["release_info"].ainvoke({})
        line = one_livez_line(out, "release_info")
        assert_truthful_render(line)
        assert line == f"daemon :? /livez: {RENDER_UNAVAILABLE}", line
        assert probe_outcome_class(line) == CLASS_UNAVAILABLE

    async def test_readyz_failure_renders_outcome(self, tmp_path, monkeypatch):
        """livez answers, readyz serves 503 → the readyz line carries the
        STRUCTURED outcome (never a flattened "not answering" value)."""
        inst = _fixture_install(tmp_path)
        with _StubDaemon(
            routes={
                "/livez": (200, b'{"version": "9.9.9-probe"}'),
                "/readyz": (503, b'{"detail": "warming up"}'),
            }
        ) as stub:
            tools = _tools_for(inst, stub.port, monkeypatch)
            out = await tools["release_info"].ainvoke({})
        assert "/readyz: answered with HTTP 503" in out, out
        assert "not answering" not in out
        readyz_line = next(
            ln for ln in out.splitlines() if ln.startswith(f"daemon :{stub.port} /readyz")
        )
        assert probe_outcome_class(readyz_line) == CLASS_HTTP_ERROR


# ══════════════════════ shell surface — frozen contract ═════════════════════
class TestFrozenContractShellSurface:
    """status.sh renders (scripts/upgrade/status.sh + lib.sh classifier)."""

    def test_refused_renders_not_reachable(self, tmp_path):
        inst = _fixture_install(tmp_path)
        port = free_tcp_port()
        out = _run_status_sh(inst, port, tmp_path)
        line = one_livez_line(out, "status.sh")
        assert_truthful_render(line)
        assert line == f"daemon :{port} /livez: {RENDER_REFUSED}", line
        assert probe_outcome_class(line) == CLASS_REFUSED

    def test_timeout_renders_shell_budget(self, tmp_path):
        inst = _fixture_install(tmp_path)
        with _StubDaemon(stall=True) as stub:
            out = _run_status_sh(inst, stub.port, tmp_path)
        line = one_livez_line(out, "status.sh")
        assert_truthful_render(line)
        assert f"did not answer in {SHELL_PROBE_BUDGET_S}s" in line, line
        assert probe_outcome_class(line) == CLASS_TIMEOUT

    def test_http_error_503_never_becomes_answered(self, tmp_path):
        inst = _fixture_install(tmp_path)
        with _StubDaemon(status=503, body=b'{"detail": "warming up"}') as stub:
            out = _run_status_sh(inst, stub.port, tmp_path)
        line = one_livez_line(out, "status.sh")
        assert_truthful_render(line)
        assert "answered with HTTP 503" in line, line
        assert probe_outcome_class(line) == CLASS_HTTP_ERROR
        # the answered gate is _probe_once's VERBATIM class list: a 503 is
        # NOT answered — no version= is ever rendered from a 503 body.
        assert "version=" not in line

    def test_answered_render_unchanged(self, tmp_path):
        inst = _fixture_install(tmp_path)
        with _StubDaemon(status=200, body=b'{"version": "9.9.9-probe"}') as stub:
            out = _run_status_sh(inst, stub.port, tmp_path)
        line = one_livez_line(out, "status.sh")
        assert_truthful_render(line)
        assert line == f"daemon :{stub.port} /livez version=9.9.9-probe", line
        assert probe_outcome_class(line) == CLASS_ANSWERED


# ════════════════════ cross-surface agreement (THE pin) ═════════════════════
class TestCrossSurfaceAgreement:
    """THE two surfaces must agree on the outcome CLASS (seconds may differ)."""

    async def test_refused_agrees(self, tmp_path, monkeypatch):
        inst = _fixture_install(tmp_path)
        port = free_tcp_port()
        shell_line = one_livez_line(_run_status_sh(inst, port, tmp_path), "status.sh")
        tools = _tools_for(inst, port, monkeypatch)
        py_line = one_livez_line(await tools["release_info"].ainvoke({}), "release_info")
        assert probe_outcome_class(shell_line) == probe_outcome_class(py_line), (
            f"shell={shell_line!r} vs python={py_line!r}"
        )
        assert probe_outcome_class(shell_line) == CLASS_REFUSED
        assert "not answering" not in shell_line + py_line

    async def test_http_error_agrees(self, tmp_path, monkeypatch):
        inst = _fixture_install(tmp_path)
        with _StubDaemon(status=503, body=b'{"detail": "warming up"}') as stub:
            shell_line = one_livez_line(
                _run_status_sh(inst, stub.port, tmp_path), "status.sh"
            )
            tools = _tools_for(inst, stub.port, monkeypatch)
            py_line = one_livez_line(
                await tools["release_info"].ainvoke({}), "release_info"
            )
        assert probe_outcome_class(shell_line) == probe_outcome_class(py_line), (
            f"shell={shell_line!r} vs python={py_line!r}"
        )
        assert probe_outcome_class(shell_line) == CLASS_HTTP_ERROR

    async def test_timeout_agrees_with_different_budgets(self, tmp_path, monkeypatch):
        inst = _fixture_install(tmp_path)
        with _StubDaemon(stall=True) as stub:
            shell_line = one_livez_line(
                _run_status_sh(inst, stub.port, tmp_path), "status.sh"
            )
            tools = _tools_for(inst, stub.port, monkeypatch)
            py_line = one_livez_line(
                await tools["release_info"].ainvoke({}), "release_info"
            )
        assert probe_outcome_class(shell_line) == probe_outcome_class(py_line), (
            f"shell={shell_line!r} vs python={py_line!r}"
        )
        assert probe_outcome_class(shell_line) == CLASS_TIMEOUT
        # the seconds differ by design (python 3.0 vs shell 5)
        assert f"did not answer in {PYTHON_PROBE_BUDGET_S:.1f}s" in py_line
        assert f"did not answer in {SHELL_PROBE_BUDGET_S}s" in shell_line

    async def test_answered_agrees(self, tmp_path, monkeypatch):
        inst = _fixture_install(tmp_path)
        with _StubDaemon(status=200, body=b'{"version": "9.9.9-probe"}') as stub:
            shell_line = one_livez_line(
                _run_status_sh(inst, stub.port, tmp_path), "status.sh"
            )
            tools = _tools_for(inst, stub.port, monkeypatch)
            py_line = one_livez_line(
                await tools["release_info"].ainvoke({}), "release_info"
            )
        assert probe_outcome_class(shell_line) == probe_outcome_class(py_line), (
            f"shell={shell_line!r} vs python={py_line!r}"
        )
        assert probe_outcome_class(shell_line) == CLASS_ANSWERED


# ════════════════ structured outcome units (python internals) ═══════════════
class TestStructuredOutcomeUnits:
    async def test_probe_self_outcome_kinds(self):
        refused = await ut._probe_self(_probe_manager(free_tcp_port()), "/livez")
        assert refused.kind == CLASS_REFUSED and refused.payload is None

        unavailable = await ut._probe_self(_probe_manager(0), "/livez")
        assert unavailable.kind == CLASS_UNAVAILABLE

        with _StubDaemon() as stub:
            answered = await ut._probe_self(_probe_manager(stub.port), "/livez")
        assert answered.kind == CLASS_ANSWERED
        assert answered.payload == {"version": "9.9.9-probe"}

        with _StubDaemon(status=404, body=b"nope") as stub:
            http_err = await ut._probe_self(_probe_manager(stub.port), "/livez")
        assert http_err.kind == CLASS_HTTP_ERROR and http_err.http_code == 404

        with _StubDaemon(stall=True) as stub:
            timeout = await ut._probe_self(_probe_manager(stub.port), "/livez")
        assert timeout.kind == CLASS_TIMEOUT

    def test_urlerror_classification(self):
        refused = ut._classify_url_error(
            urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
        )
        assert refused.kind == CLASS_REFUSED
        timeout = ut._classify_url_error(urllib.error.URLError(TimeoutError()))
        assert timeout.kind == CLASS_TIMEOUT
        other = ut._classify_url_error(urllib.error.URLError("unknown url type"))
        assert other.kind == CLASS_ERROR and "unknown url type" in other.detail

    def test_render_helper_exact_strings(self):
        P = ut.ProbeOutcome
        assert (
            ut._probe_outcome_render(P(CLASS_TIMEOUT, None, None, ""))
            == f"did not answer in {PYTHON_PROBE_BUDGET_S:.1f}s"
        )
        assert ut._probe_outcome_render(P(CLASS_REFUSED, None, None, "")) == RENDER_REFUSED
        assert (
            ut._probe_outcome_render(P(CLASS_HTTP_ERROR, None, 503, ""))
            == "answered with HTTP 503"
        )
        assert (
            ut._probe_outcome_render(P(CLASS_ANSWERED, None, 200, ""))
            == RENDER_ANSWERED_DEGRADED
        )
        assert (
            ut._probe_outcome_render(P(CLASS_UNAVAILABLE, None, None, ""))
            == RENDER_UNAVAILABLE
        )
        assert (
            ut._probe_outcome_render(P(CLASS_ERROR, None, None, "no route to host"))
            == "probe failed (no route to host)"
        )

    def test_budget_constants_unchanged(self):
        """The contract RENDERS the budgets, never changes them."""
        assert ut._PROBE_TIMEOUT_S == 3.0


# ═══════════════ timeout-bound truthfulness (the rendered N) ═══════════════
class TestTimeoutBoundTruthfulness:
    """The rendered N must be the bound that ACTUALLY expired on the path
    that produced the outcome.

    TWO timeout paths with DIFFERENT bounds:
      * the SOCKET path — ``_http_probe_outcome`` opens the URL with
        ``timeout=_PROBE_TIMEOUT_S`` (3.0s) and a socket timeout inside it
        is classified as a timeout by ``_classify_url_error``. This path
        really waited 3.0s.
      * the OUTER path — ``_probe_self`` wraps the fetch in
        ``asyncio.wait_for(..., timeout=_PROBE_TIMEOUT_S + 1.0)`` (4.0s) and
        catches ``asyncio.TimeoutError``. This path really waited 4.0s —
        and ``asyncio.to_thread`` is NOT cancellable, so the thread
        outlives the wait.

    Rendering "3.0s" after waiting 4.0s is a lie, and a truthfulness cut
    must name the bound that expired. The shell sibling (curl --max-time 5,
    rendered from ``_PROBE_MAX_TIME_S``) is OUT OF SCOPE here: it renders
    its OWN real budget.
    """

    @staticmethod
    def _slow_fetch(port, path):
        """A fetch that outlives the outer wait_for bound — the shape that
        expires the OUTER path (the thread is not cancellable)."""
        time.sleep(ut._PROBE_TIMEOUT_S + 1.5)
        return ut.ProbeOutcome(
            ut._PROBE_OUTCOME_ANSWERED, payload={}, http_code=200
        )

    async def test_socket_path_names_the_socket_budget(self):
        with _StubDaemon(stall=True) as stub:
            outcome = await ut._probe_self(_probe_manager(stub.port), "/livez")
        assert outcome.kind == CLASS_TIMEOUT
        render = ut._probe_outcome_render(outcome)
        assert f"did not answer in {ut._PROBE_TIMEOUT_S:.1f}s" in render, render
        # the outcome CARRIES the bound that expired (not a re-stated guess)
        assert getattr(outcome, "timeout_s", None) == ut._PROBE_TIMEOUT_S

    async def test_outer_wait_for_path_names_the_outer_bound(self, monkeypatch):
        monkeypatch.setattr(ut, "_http_probe_outcome", self._slow_fetch)
        outcome = await ut._probe_self(_probe_manager(free_tcp_port()), "/livez")
        assert outcome.kind == CLASS_TIMEOUT
        render = ut._probe_outcome_render(outcome)
        assert f"did not answer in {ut._PROBE_TIMEOUT_S + 1.0:.1f}s" in render, render
        # cross-check: the outer path's number is NOT the socket budget —
        # the two paths must be distinguishable
        assert f"did not answer in {ut._PROBE_TIMEOUT_S:.1f}s" not in render, render
        assert getattr(outcome, "timeout_s", None) == ut._PROBE_TIMEOUT_S + 1.0

    async def test_the_two_paths_are_distinguishable(self, monkeypatch):
        with _StubDaemon(stall=True) as stub:
            sock = await ut._probe_self(_probe_manager(stub.port), "/livez")
        monkeypatch.setattr(ut, "_http_probe_outcome", self._slow_fetch)
        outer = await ut._probe_self(_probe_manager(free_tcp_port()), "/livez")
        sock_render = ut._probe_outcome_render(sock)
        outer_render = ut._probe_outcome_render(outer)
        assert sock_render != outer_render, (sock_render, outer_render)
        assert f"did not answer in {ut._PROBE_TIMEOUT_S:.1f}s" in sock_render
        assert f"did not answer in {ut._PROBE_TIMEOUT_S + 1.0:.1f}s" in outer_render
        assert f"did not answer in {ut._PROBE_TIMEOUT_S:.1f}s" not in outer_render

    def test_the_outer_bound_is_the_wait_for_grace(self):
        outer = getattr(ut, "_PROBE_OUTER_TIMEOUT_S", None)
        assert outer == ut._PROBE_TIMEOUT_S + 1.0


# ═══════════════════════════ class vocabulary ═══════════════════════════════
class TestClassVocabulary:
    @pytest.mark.parametrize(
        "line,expected",
        [
            ("daemon :8399 /livez: did not answer in 3.0s", CLASS_TIMEOUT),
            ("daemon :8399 /livez: did not answer in 5s", CLASS_TIMEOUT),
            ("daemon :8399 /livez: not reachable (connection refused)", CLASS_REFUSED),
            ("daemon :8399 /livez: answered with HTTP 503", CLASS_HTTP_ERROR),
            ("daemon :8399 /livez version=1.2.3", CLASS_ANSWERED),
            ("daemon :8399 /readyz status=degraded reasons=[]", CLASS_ANSWERED),
            (
                "daemon :8399 /livez: answered but the body was not valid JSON",
                CLASS_ANSWERED,
            ),
            (
                "daemon :? /livez: self-probe unavailable (no daemon port resolved)",
                CLASS_UNAVAILABLE,
            ),
            ("daemon :8399 /livez: probe failed (curl rc 6)", CLASS_ERROR),
            (
                "daemon :8399 /livez: not answering (informational — daemon may "
                "be stopped)",
                "not-answering",
            ),
            ("daemon :8399 /livez: -", "unclassified"),
        ],
    )
    def test_vocabulary(self, line, expected):
        assert probe_outcome_class(line) == expected


# ═══════════════════════ file-scope phrase ban ══════════════════════════════
class TestPhraseBanFileScope:
    """'not answering' MUST NOT appear in any probe render — pinned at file
    scope on BOTH touched surfaces so a future edit cannot resurrect it."""

    def test_no_not_answering_in_upgrade_tools_py(self):
        text = (REPO_ROOT / "daemon" / "tools" / "upgrade_tools.py").read_text(
            encoding="utf-8"
        )
        assert "not answering" not in text

    def test_no_not_answering_in_status_sh(self):
        text = (REPO_ROOT / "scripts" / "upgrade" / "status.sh").read_text(
            encoding="utf-8"
        )
        assert "not answering" not in text
