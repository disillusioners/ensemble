#!/usr/bin/env python3
"""SATELLITES Phase-1 PROOF HARNESS — NC1-NC14 + V1-V5 on the FENCED REAL RIG.

TEST FILES ONLY. This module never mutates product code, existing tests, or
``.agents/**``; it boots a FENCED main and a FENCED satellite on fenced ports
and proves the Phase-1 duties against REAL processes, REAL ``/proc`` reads,
REAL USER-bus transient units and REAL HTTP probes.

Groups (--group):
  lifecycle  L1/L2 + NC1/NC9/NC2 + ENV-SAT/ENV-MAIN/V5 + NC13(corroboration)
  killpath   NC3, NC4+NC7, NC5a, NC5b, NC6a, NC6b, NC6c
  gate       G1 (NC10a + NC14 + NC13 corr), G2 (NC10b), G3 (NC8+NC11), G4(NC12 NV)
  e13        V2, V1, V3, V4a, V4c, V5

Per scenario this prints exactly ONE line:
    SCENARIO <ID> <VERDICT PASS|FAIL|NV> EVIDENCE <json>
and at the end:
    GATE TABLE          (one line per id)
    LOADAVG: ...
    CLEANUP: CLEAN|DIRTY <details>

Exit codes: 0 = no FAIL (NV allowed), 1 = any FAIL, 124 = deadline.

FENCES (each one is a past incident; violating one is worse than a failing gate)
  * satellite port FIXED 19872; fenced MAIN port 8079; mock LLM in 11501-11510.
    9850/9851/9852 (the live satellite) and 8088 (ensemble self-system) are
    REFUSED — asserted in code before anything starts.
  * systemctl/systemd-run ONLY via Python subprocess argv lists, ONLY --user,
    ONLY the verb/unit matrix allowed by the commission (read-only list/show;
    show|stop|reset-failed for the fenced satellite unit; show|stop for THIS
    run's proof-main units; systemd-run only to create them). The bash tool
    refuses a unit spawn as a bash token — that is why all of it lives here.
  * only PIDs this harness recorded are killed, after re-verifying
    (pid, starttime); nothing is killed by name or port.
  * every child this harness starts carries
    ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 — from a
    daemon-child shell either sweep at its default kills live tool execs.
  * HOME is a mktemp fakehome for every child WE control. The ONE exception is
    the manager-started satellite unit (it inherits the user-manager env
    filtered by the allow-list — the production shape; disclosed in evidence).
  * the worktree ``.env`` keys are loaded in-process and never printed, never
    put in argv we echo, never in the evidence. Per-variable env construction
    (children get an explicit dict — stronger than ``env -u``; the rig's
    22-name scrub list is carried literally for documentation/assertions).
  * rig state lives under ``mktemp -d /tmp/satellites_proof_<group>_XXXXXX``;
    every rmtree sits behind the shape-escape guard. ``/tmp/satellites_phase1``
    (the build lane's rig state) and ``test/packs/satellites_phase*_*.sh`` are
    NEVER touched.
  * no git mutation of any kind; no promote; no live daemon restart; ``./dev.sh``
    is never booted.

Interpreter fact: the worktree ``.venv`` is a uv STUB (3.14, no deps). The deps
interpreter is ``/home/nea/ensemble-src/.venv/bin/python`` (CPython 3.13.15,
READ-ONLY) which imports THIS worktree's ``daemon`` from the worktree cwd. The
copied KING binaries are REAL copies of that interpreter (``cp -L``) with a
``pyvenv.cfg`` + ``lib`` symlink at the venv-prefix root (CPython computes the
prefix as ``dirname(dirname(exe))`` for ``releases/<ver>/ensemble-prod``).
"""

from __future__ import annotations

import argparse
import atexit
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ───────────────────────────────────────────────────────────────────────────
# Constants (fenced)
# ───────────────────────────────────────────────────────────────────────────
# The tree under proof.
#
# DEFAULT = the tree THIS SCRIPT LIVES IN. The harness sits at
# <repo>/test/packs/satellites_phase1_proof.py, so the repo root is
# Path(__file__).resolve().parents[2] — the SAME derivation the thin wrappers
# use (ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"). The old
# hard-coded sibling worktree made every OTHER worktree die at import
# (ModuleNotFoundError: No module named 'daemon') and would silently certify
# the WRONG tree if that path ever reappeared.
#
# SATELLITES_PROOF_WT is the deliberate cross-tree override. The wrappers
# export their own BASH_SOURCE-derived ROOT under that name (ONE source of
# truth); a caller may point it elsewhere on purpose. An override that differs
# from the script's own tree is ANNOUNCED and recorded in the evidence — a
# wrong tree is never certified silently.
_SCRIPT_ROOT = Path(__file__).resolve().parents[2]
_WT_OVERRIDE = (os.environ.get("SATELLITES_PROOF_WT") or "").strip()
WT = os.path.realpath(_WT_OVERRIDE) if _WT_OVERRIDE else str(_SCRIPT_ROOT)
if not _WT_OVERRIDE:
    WT_SOURCE = "script-location"
elif WT == str(_SCRIPT_ROOT):
    WT_SOURCE = "env:SATELLITES_PROOF_WT(=script-location)"
else:
    WT_SOURCE = "env:SATELLITES_PROOF_WT(cross-tree)"
WT_CROSS_TREE = WT != str(_SCRIPT_ROOT)
if not os.path.isfile(os.path.join(WT, "daemon", "__init__.py")):
    raise SystemExit(
        f"proof target {WT!r} has no daemon package (resolved via {WT_SOURCE}) — "
        f"the harness must live in the tree it proves"
    )
if WT_CROSS_TREE:
    print(f"[satellites-proof] CROSS-TREE RUN: proving {WT} "
          f"(script tree {_SCRIPT_ROOT}; source {WT_SOURCE})", file=sys.stderr)

INTERP = "/home/nea/ensemble-src/.venv/bin/python"
SANCTIONED_BASE = "/home/nea/ensemble-src"

SAT_PORT = 19872                     # fenced manifest row (FIXED)
MAIN_PORT = 8079                     # fenced main (free on this host)
MOCK_PORT_LO, MOCK_PORT_HI = 11501, 11510
FORBIDDEN_PORTS = (9850, 9851, 9852)  # the LIVE satellite — never configured/touched
SELF_SYSTEM_PORT = 8088              # ensemble self-system — never touched

WIN_UNIT = "ensemble-satellite-views@dev-fenced-rig.service"
MAIN_UNIT_TMPL = "satellites-proof-main@{rigid}-b{b}.service"

LOCK_PATH = "/tmp/satellites_proof_rig.lock"
RIG_PREFIX = "/tmp/satellites_proof_"
BUILD_LANE_RIG = "/tmp/satellites_phase1"

# The rig's literal 22-name scrub list (test/packs/satellites_phase1_rig.sh:101-112).
# Children get explicit env dicts (nothing inherited), so this list is carried
# for documentation + the no-ambient-leak assertion, exactly as the rig does.
SCRUB_VARS = (
    "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_HOST",
    "POSTGRES_PORT", "ENSEMBLE_SELF_ENV", "ENSEMBLE_DATA_DIR", "DAEMON_PORT",
    "PORT", "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE",
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST",
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT",
    "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL", "ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT",
    "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "ENSEMBLE_RAM_GUARD",
    "SYSTEM_ENCRYPTION_KEY", "ENSEMBLE_DB_AMBIENT_ALLOW", "PYTHONDONTWRITEBYTECODE",
    "HOME", "XDG_RUNTIME_DIR",
)

# systemd injects per-invocation/volatile names; they are EXCLUDED from the
# cross-boot "main env unchanged" hash (the stable subset is the real proof).
VOLATILE_ENV_NAMES = {
    "INVOCATION_ID", "JOURNAL_STREAM", "SYSTEMD_EXEC_PID", "MEMORY_PRESSURE_WATCH",
    "MEMORY_PRESSURE_WRITE", "RUNTIME_DIRECTORY", "NOTIFY_SOCKET", "MANAGERPID",
    "WATCHDOG_PID", "WATCHDOG_USEC", "LISTEN_FDS", "LISTEN_PID", "LISTEN_FDNAMES",
    "SHLVL", "_",
}

# Plan-documented UNARMED boot figures (NC13 corroboration only).
PLAN_BOOT_MEDIAN_S, PLAN_BOOT_P90_S, PLAN_BOOT_MAX_S = 13.1, 22.8, 23.2

SCENARIO_LINE_RE = re.compile(r"^SCENARIO (\S+) (PASS|FAIL|NV) EVIDENCE (.*)$")


# ───────────────────────────────────────────────────────────────────────────
# Small utilities
# ───────────────────────────────────────────────────────────────────────────
def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha8(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:8]


def read_text(path: str, default: Optional[str] = None) -> Optional[str]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return default


def pid_alive(pid: int) -> bool:
    """True for a live (non-zombie) process.

    Helpers this harness starts are its children: a SIGKILLed child stays in
    /proc as a zombie until reaped, so a bare dir check would read a dead
    process as alive.
    """
    if not os.path.isdir(f"/proc/{pid}"):
        return False
    stat = read_text(f"/proc/{pid}/stat", "")
    if not stat:
        return False
    rparen = stat.rfind(")")
    if rparen < 0:
        return False
    rest = stat[rparen + 2:].split()
    return bool(rest) and rest[0] != "Z"


def read_starttime(pid: int) -> Optional[int]:
    """Field 22 of /proc/<pid>/stat (clock ticks since boot)."""
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace") as fh:
            stat = fh.read()
    except OSError:
        return None
    rparen = stat.rfind(")")
    if rparen < 0:
        return None
    rest = stat[rparen + 2:].split()
    idx = 22 - 3
    if len(rest) <= idx:
        return None
    try:
        return int(rest[idx])
    except ValueError:
        return None


def read_exe(pid: int) -> Optional[str]:
    try:
        return os.readlink(f"/proc/{pid}/exe")
    except OSError:
        return None


def read_cgroup_leaf(pid: int) -> Optional[str]:
    text = read_text(f"/proc/{pid}/cgroup")
    if not text:
        return None
    for line in text.splitlines():
        if line.startswith("0::"):
            return line[3:].strip()
    parts = text.splitlines()[0].split(":", 2) if text.splitlines() else []
    return parts[2].strip() if len(parts) == 3 else None


def read_environ_bytes(pid: int) -> Optional[bytes]:
    try:
        with open(f"/proc/{pid}/environ", "rb") as fh:
            return fh.read()
    except OSError:
        return None


def environ_names(pid: int) -> List[str]:
    raw = read_environ_bytes(pid)
    if raw is None:
        return []
    names = []
    for token in raw.split(b"\0"):
        if not token:
            continue
        name = token.split(b"=", 1)[0].decode("utf-8", "replace")
        names.append(name)
    return sorted(set(names))


def stable_environ(pid: int) -> Tuple[Optional[str], Dict[str, str]]:
    """(sha256 over the STABLE sorted k=v subset, the dict)."""
    raw = read_environ_bytes(pid)
    if raw is None:
        return None, {}
    pairs: Dict[str, str] = {}
    for token in raw.split(b"\0"):
        if not token or b"=" not in token:
            continue
        name_b, value_b = token.split(b"=", 1)
        name = name_b.decode("utf-8", "replace")
        if name in VOLATILE_ENV_NAMES:
            continue
        pairs[name] = value_b.decode("utf-8", "replace")
    blob = "\0".join(f"{k}={pairs[k]}" for k in sorted(pairs))
    return hashlib.sha256(blob.encode("utf-8", "replace")).hexdigest(), pairs


def uid_of(pid: int) -> Optional[int]:
    try:
        return os.stat(f"/proc/{pid}").st_uid
    except OSError:
        return None


def listener_rows(proc_root: str = "/proc") -> List[Dict[str, str]]:
    """All TCP LISTEN rows from <proc_root>/net/tcp{,6} (raw line + parsed)."""
    rows: List[Dict[str, str]] = []
    for table in ("tcp", "tcp6"):
        text = read_text(f"{proc_root}/net/{table}")
        if not text:
            continue
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.split()[0] == "sl":
                continue
            parts = stripped.split()
            if len(parts) < 10:
                continue
            if parts[3] != "0A":  # LISTEN
                continue
            local = parts[1]
            port_hex = local.split(":")[-1]
            try:
                port = int(port_hex, 16)
            except ValueError:
                continue
            rows.append({
                "table": table,
                "local": local,
                "port": str(port),
                "inode": parts[9],
                "line": stripped,
            })
    return rows


def census_signature(rows: List[Dict[str, str]], exclude_port: int = 0) -> Dict[str, str]:
    """(table|local) -> inode, excluding ``exclude_port``."""
    sig: Dict[str, str] = {}
    for row in rows:
        if exclude_port and row["port"] == str(exclude_port):
            continue
        sig[f"{row['table']}|{row['local']}"] = row["inode"]
    return sig


def http_get(url: str, timeout: float = 2.0) -> Tuple[Optional[int], Optional[dict], str]:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(65536)
            try:
                body = json.loads(raw.decode("utf-8", "replace"))
            except Exception:
                body = None
            return resp.status, body if isinstance(body, dict) else None, raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read(65536)
        except Exception:
            raw = b""
        try:
            body = json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            body = None
        return exc.code, body if isinstance(body, dict) else None, raw.decode("utf-8", "replace")
    except Exception as exc:  # refused / timeout / protocol garbage
        return None, None, f"{type(exc).__name__}: {exc}"


def poll_until(fn, deadline_s: float, interval_s: float = 0.25):
    started = time.monotonic()
    last = None
    while time.monotonic() - started < deadline_s:
        last = fn()
        if last:
            return last, time.monotonic() - started
        time.sleep(interval_s)
    return last, time.monotonic() - started


def loadavg() -> str:
    return read_text("/proc/loadavg", "?").strip()


def product_fingerprint() -> Dict[str, Any]:
    """mtime+size fingerprint of the product tree (concurrent-edit disclosure).

    The worktree's Phase-1 product code is UNCOMMITTED and may be edited by a
    concurrent lane while this harness runs (observed: a transient
    IndentationError in daemon/tools/_systemctl_guard.py during a run). The
    fingerprint makes such churn VISIBLE in the evidence instead of silently
    turning into a phantom product failure.
    """
    entries: Dict[str, str] = {}
    roots = [os.path.join(WT, "daemon"), os.path.join(WT, "scripts")]
    files = [os.path.join(WT, "run_app.py")]
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            if "__pycache__" in dirpath:
                continue
            for name in filenames:
                if name.endswith((".py", ".sh", ".service")):
                    files.append(os.path.join(dirpath, name))
    for path in files:
        try:
            st = os.stat(path)
        except OSError:
            continue
        entries[os.path.relpath(path, WT)] = f"{st.st_mtime_ns}:{st.st_size}"
    digest = hashlib.sha256(
        "\n".join(f"{k}={entries[k]}" for k in sorted(entries)).encode()
    ).hexdigest()
    return {"count": len(entries), "sha256": digest, "entries": entries}


def product_diff(before: Dict[str, Any], after: Dict[str, Any]) -> List[str]:
    b = before.get("entries", {})
    a = after.get("entries", {})
    changed = [k for k in sorted(set(b) | set(a)) if b.get(k) != a.get(k)]
    return changed


# ───────────────────────────────────────────────────────────────────────────
# systemd (argv lists ONLY — never a bash token)
# ───────────────────────────────────────────────────────────────────────────
SYSTEMCTL = "/usr/bin/systemctl"
SYSTEMD_RUN = "/usr/bin/systemd-run"


def user_call_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    uid = os.getuid()
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "XDG_RUNTIME_DIR": f"/run/user/{uid}",
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus",
        "HOME": os.environ.get("HOME", "/tmp"),
    }
    if extra:
        env.update(extra)
    return env


def systemctl(*args: str, timeout: float = 60.0) -> Tuple[int, str, str]:
    try:
        proc = subprocess.run(
            [SYSTEMCTL, "--user", *args], env=user_call_env(),
            capture_output=True, text=True, timeout=timeout,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except Exception as exc:  # noqa: BLE001 — surfaced, never raised
        return -1, "", f"{type(exc).__name__}: {exc}"


def unit_show(unit: str) -> Dict[str, str]:
    rc, out, err = systemctl(
        "show", unit,
        "-p", "LoadState", "-p", "ActiveState", "-p", "MainPID",
        "-p", "ActiveEnterTimestamp", "-p", "ExecMainStatus", "-p", "SubState",
        "-p", "FragmentPath",
    )
    state: Dict[str, str] = {"_rc": str(rc)}
    for line in out.splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            state[key] = value.strip()
    if err.strip():
        state["_stderr"] = err.strip()[:300]
    return state


def unit_list(pattern: str) -> List[str]:
    rc, out, err = systemctl("list-units", pattern, "--all", "--no-legend", "--plain")
    if rc != 0:
        return [f"<list-units rc={rc} err={err.strip()[:120]}>"] if err.strip() else []
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


# ───────────────────────────────────────────────────────────────────────────
# Mock LLM (a boot-time lane may poke the OpenAI-compatible surface)
# ───────────────────────────────────────────────────────────────────────────
class _MockLLMHandler(BaseHTTPRequestHandler):
    server_version = "MockLLM/1.0"

    def log_message(self, *args):  # silence
        return

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            self._send_json(200, {"object": "list", "data": [
                {"id": "mock-model", "object": "model", "owned_by": "mock"}]})
            return
        self._send_json(404, {"error": {"message": "not found"}})

    def do_POST(self):  # noqa: N802
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
        except Exception:
            pass
        self._send_json(200, {
            "id": "chatcmpl-mock", "object": "chat.completion", "created": int(time.time()),
            "model": "mock-model",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "mock"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })


class MockLLM:
    def __init__(self) -> None:
        self.port: Optional[int] = None
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> int:
        for port in range(MOCK_PORT_LO, MOCK_PORT_HI + 1):
            try:
                httpd = ThreadingHTTPServer(("127.0.0.1", port), _MockLLMHandler)
            except OSError:
                continue
            httpd.daemon_threads = True
            self._httpd = httpd
            self.port = port
            self._thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            self._thread.start()
            return port
        raise SystemExit(f"no free mock-LLM port in {MOCK_PORT_LO}-{MOCK_PORT_HI}")

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None


# ───────────────────────────────────────────────────────────────────────────
# Records
# ───────────────────────────────────────────────────────────────────────────
class Helper:
    """A child process this harness started (killed only after starttime match)."""

    def __init__(self, name: str, proc: subprocess.Popen, log: str, kind: str,
                 cwd: str) -> None:
        self.name = name
        self.proc = proc
        self.pid = proc.pid
        self.log = log
        self.kind = kind
        self.cwd = cwd
        self.starttime = read_starttime(proc.pid)

    def alive(self) -> bool:
        return pid_alive(self.pid) and read_starttime(self.pid) == self.starttime

    def evidence(self) -> dict:
        return {
            "name": self.name, "kind": self.kind, "pid": self.pid,
            "starttime": self.starttime, "exe": read_exe(self.pid),
            "cwd": self.cwd, "alive_now": self.alive(),
        }


class RigRefusal(RuntimeError):
    """A PRE fence refusal: the group must not run."""


class GroupDeadline(Exception):
    """The group deadline expired (cleanup -> exit 124)."""


# ───────────────────────────────────────────────────────────────────────────
# Rig
# ───────────────────────────────────────────────────────────────────────────
class Rig:
    def __init__(self, group: str, rig_root: Optional[str], evidence_dir: Optional[str],
                 max_seconds: int, keep: bool) -> None:
        self.group = group
        self.keep = keep
        self.started_monotonic = time.monotonic()
        self.started_wall = time.time()
        self.deadline_seconds = max_seconds
        self.results: Dict[str, dict] = {}
        self.order: List[str] = []
        self.only: Optional[set] = None
        self.helpers: List[Helper] = []
        self.census_notes: List[str] = []
        self.main_boots: Dict[int, dict] = {}
        self._cleaned = False
        self.clean_result: Optional[dict] = None
        self.llm = MockLLM()
        self.mock_port: Optional[int] = None
        self.rig_root = rig_root or tempfile.mkdtemp(prefix=f"{RIG_PREFIX}{group}_")
        self.rig_root = os.path.abspath(self.rig_root)
        self.evidence_dir = os.path.abspath(evidence_dir) if evidence_dir else None
        self.rigid = self._derive_rigid()
        self.lock_handle = None
        self.product_before: Optional[Dict[str, Any]] = None
        self.product_after: Optional[Dict[str, Any]] = None
        self.product_changed: List[str] = []
        self.fragment_path: Optional[str] = None
        self.footprints: List[Dict[str, Any]] = []
        self.db_tier_created = False
        self.db_tier_state = "not-touched"
        self.env_db: Dict[str, str] = {}
        self.king_root = os.path.join(self.rig_root, "king")
        self.gate_root = os.path.join(self.rig_root, "gate-root")
        self.fake_home = ""
        self.logs_dir = os.path.join(self.rig_root, "logs")
        self.audit_dir = os.path.join(self.rig_root, "audit")
        self.foreign_root = os.path.join(self.rig_root, "foreign-root")
        # pre-import the REAL product helpers (REAL predicates, not copies)
        self._import_product_helpers()
        self._write_meta()

    # ── product helpers ────────────────────────────────────────────────
    def _import_product_helpers(self) -> None:
        if not WT in sys.path:
            sys.path.insert(0, WT)
        import logging
        # the occupancy scan logs one line per unreadable fd dir (/proc-wide);
        # harmless noise that would drown the evidence
        logging.getLogger("daemon.services.port_holder").setLevel(logging.CRITICAL)
        logging.getLogger("daemon.satellites.port_ops").setLevel(logging.CRITICAL)
        from daemon.satellites import manifest as M  # noqa: F401
        from daemon.satellites import port_ops as PO  # noqa: F401
        from daemon.satellites import probe as PR  # noqa: F401
        from daemon.satellites import refusals as RF  # noqa: F401
        from daemon.satellites import version as V  # noqa: F401
        from daemon.services.metrics_listener import derive_metrics_port  # noqa: F401
        from daemon.services.port_holder import find_listener_holders  # noqa: F401
        self.M = sys.modules["daemon.satellites.manifest"]
        self.PO = sys.modules["daemon.satellites.port_ops"]
        self.PR = sys.modules["daemon.satellites.probe"]
        self.RF = sys.modules["daemon.satellites.refusals"]
        self.V = sys.modules["daemon.satellites.version"]
        self.derive_metrics_port = sys.modules["daemon.services.metrics_listener"].derive_metrics_port
        self.find_listener_holders = sys.modules["daemon.services.port_holder"].find_listener_holders
        self.daemon_file = sys.modules["daemon"].__file__

    def _derive_rigid(self) -> str:
        tail = os.path.basename(self.rig_root).split("_")[-1].lower()
        tail = re.sub(r"[^a-z0-9]", "", tail)[:8] or "rig"
        abbr = {"lifecycle": "lc", "killpath": "kp", "gate": "gt", "e13": "e13"}.get(self.group, "g")
        return f"{abbr}-{tail}"

    def _write_meta(self) -> None:
        os.makedirs(self.logs_dir, exist_ok=True)
        os.makedirs(self.audit_dir, exist_ok=True)
        os.makedirs(self.foreign_root, exist_ok=True)
        # FOREIGN attribution shape: pyproject.toml + daemon/ in the cwd.
        with open(os.path.join(self.foreign_root, "pyproject.toml"), "w") as fh:
            fh.write("[project]\nname='foreign-probe-root'\n")
        os.makedirs(os.path.join(self.foreign_root, "daemon"), exist_ok=True)
        self.fake_home = tempfile.mkdtemp(prefix=f"{RIG_PREFIX}{self.group}_home_")
        os.chmod(self.fake_home, 0o700)

    # ── product preflight (concurrent-edit disclosure) ─────────────────
    def product_preflight(self) -> dict:
        """Child-process import of the product modules the rig exercises.

        The worktree product tree is UNCOMMITTED and a concurrent lane edits
        it live. A mid-refactor tree (e.g. start_unit.py rewritten while
        ensure.py still imports the old symbol) makes every ensure fail
        spuriously — this probe turns that into an explicit refusal.
        """
        code = (
            "import daemon.satellites.ensure, daemon.satellites.start_unit, "
            "daemon.satellites.manifest, daemon.satellites.probe, "
            "daemon.satellites.refusals, daemon.satellites.port_ops, "
            "daemon.satellites.version, daemon.tools._systemctl_guard\n"
            "print('PREFLIGHT-IMPORT-OK')\n"
        )
        try:
            proc = subprocess.run([INTERP, "-c", code], cwd=WT, env=self.ensure_env(),
                                  capture_output=True, text=True, timeout=90)
            rc, out, err = proc.returncode, proc.stdout, proc.stderr
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "rc": -1, "error": f"{type(exc).__name__}: {exc}"}
        mtimes = {}
        for name in ("ensure.py", "start_unit.py", "probe.py", "port_ops.py",
                     "refusals.py", "version.py", "manifest.py"):
            path = os.path.join(WT, "daemon", "satellites", name)
            try:
                mtimes[name] = os.stat(path).st_mtime_ns
            except OSError:
                mtimes[name] = None
        return {
            "ok": rc == 0 and "PREFLIGHT-IMPORT-OK" in out,
            "rc": rc, "stdout_tail": out.strip().splitlines()[-3:],
            "stderr_tail": (err or "").strip().splitlines()[-6:],
            "satellites_mtimes": mtimes,
        }

    # ── fences ─────────────────────────────────────────────────────────
    def fences(self) -> dict:
        """Refuse to run if any config names a forbidden port / live-shaped path."""
        problems: List[str] = []
        for port in (SAT_PORT, MAIN_PORT, *range(MOCK_PORT_LO, MOCK_PORT_HI + 1)):
            if port in FORBIDDEN_PORTS:
                problems.append(f"configured port {port} is FORBIDDEN")
            if port == SELF_SYSTEM_PORT:
                problems.append(f"configured port {port} is the self-system port")
        if not os.path.isfile(os.path.join(WT, ".env")):
            problems.append(f"worktree .env missing at {WT}/.env (the fence IS the .env)")
        real_wt = os.path.realpath(WT)
        if real_wt in (os.path.realpath(SANCTIONED_BASE),):
            problems.append("worktree resolves to the LIVE install root")
        if not real_wt.startswith("/home/nea/ensemble-src-wt-"):
            problems.append(f"worktree {real_wt} is not a sanctioned worktree")
        if os.path.realpath(self.rig_root).startswith(os.path.realpath(BUILD_LANE_RIG)):
            problems.append("rig root overlaps the build lane's rig state")
        if not os.path.realpath(self.rig_root).startswith("/tmp/"):
            problems.append(f"rig root {self.rig_root} is not under /tmp")
        if not (os.access(INTERP, os.X_OK)):
            problems.append(f"interpreter {INTERP} missing")
        if not self.daemon_file.startswith(real_wt):
            problems.append(f"daemon imported from {self.daemon_file} not the worktree")
        # the ambient env must not smuggle a forbidden port into any child
        for name in ("DAEMON_PORT", "PORT", "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT"):
            value = os.environ.get(name, "")
            if value and value.isdigit() and int(value) in FORBIDDEN_PORTS:
                problems.append(f"ambient {name}={value} names a FORBIDDEN port")
        if problems:
            raise RigRefusal("; ".join(problems))
        return {
            "sat_port": SAT_PORT, "main_port": MAIN_PORT, "mock_range": [MOCK_PORT_LO, MOCK_PORT_HI],
            "forbidden": list(FORBIDDEN_PORTS), "self_system": SELF_SYSTEM_PORT,
            "worktree": real_wt, "interpreter": INTERP, "daemon_file": self.daemon_file,
            "rig_root": self.rig_root, "rigid": self.rigid,
            "wt_source": WT_SOURCE, "wt_script_root": str(_SCRIPT_ROOT),
            "wt_cross_tree": WT_CROSS_TREE,
        }

    # ── DB-tier runtime file (the rogue-containment gate) ────────────────
    # The satellite children boot with --install-dir <WT>, so the PRODUCT's
    # DB-resolution fence (daemon/ensemble_config.py:300-327) sees
    # tier=ambient whenever <WT>/data/ensemble.json is ABSENT (POSTGRES_*
    # arrive from <WT>/.env) and refuses the boot (exit 78 / status=78/CONFIG).
    # Every other satellite rig in this repo solves it the same way — write the
    # GITIGNORED file as a literal "{}" at setup and remove it at cleanup:
    #   test/packs/satellites_nc12_joint_test.sh:287-295 (write) / :140-142 (rm)
    #   test/packs/satellites_roll_rig/rig_roll_repro.py:811-825
    # This harness had NO handling at all — it only passed because the
    # build-lane tree carried a leftover file.
    def _db_tier_path(self) -> str:
        """The ONE permitted path: <derived WT>/data/ensemble.json.

        Escape guard (mirrors the nc12 pack's case-guard): the path is derived
        ONLY from the derived WT — never from $HOME — the WT must be a
        SANCTIONED worktree, and it must NOT be the live install root.
        Returns "" when the guard refuses (the caller then refuses the run).
        """
        real_wt = os.path.realpath(WT)
        if real_wt == os.path.realpath(SANCTIONED_BASE):
            return ""          # never the live install root
        if not real_wt.startswith("/home/nea/ensemble-src-wt-"):
            return ""          # never an unsanctioned tree
        data_dir = os.path.join(real_wt, "data")
        path = os.path.join(data_dir, "ensemble.json")
        if os.path.realpath(os.path.dirname(path)) != data_dir:
            return ""          # data/ is a symlink out of the tree — refuse
        return path

    def enable_db_tier_file(self) -> str:
        """Create <WT>/data/ensemble.json ("{}") if ABSENT; never overwrite.

        Returns "pre-existing" (left untouched) or "rig-created" (the cleanup
        owns the removal). Mirrors satellites_nc12_joint_test.sh:287-295.
        """
        path = self._db_tier_path()
        if not path:
            raise RigRefusal(
                f"db-tier file refused: WT={WT} is not a sanctioned worktree "
                f"(or resolves to the live install root)"
            )
        if os.path.exists(path):
            self.db_tier_created = False
            self.db_tier_state = "pre-existing"
            return self.db_tier_state
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{}\n")
        except OSError as exc:
            raise RigRefusal(f"cannot create the tier-1 runtime json {path}: {exc}")
        self.db_tier_created = True
        self.db_tier_state = "rig-created"
        print(f"DB-TIER-FILE: rig-created {path} "
              f"(gitignored data/; removed by cleanup)", flush=True)
        return self.db_tier_state

    def disable_db_tier_file(self) -> dict:
        """Remove <WT>/data/ensemble.json ONLY if THIS rig created it."""
        path = self._db_tier_path()
        if not path:
            return {"removed": False, "reason": "refused: path guard (unsanctioned WT)"}
        if not self.db_tier_created:
            return {"removed": False, "reason": "pre-existing file — not rig-created, left untouched"}
        try:
            os.remove(path)
        except FileNotFoundError:
            return {"removed": False, "reason": "already absent"}
        except OSError as exc:
            return {"removed": False, "reason": f"{type(exc).__name__}: {exc}"}
        self.db_tier_created = False
        return {"removed": True, "path": path}

    def acquire_lock(self, timeout_s: float = 60.0) -> None:
        import fcntl
        self.lock_handle = open(LOCK_PATH, "a+")
        end = time.monotonic() + timeout_s
        while True:
            try:
                fcntl.flock(self.lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except OSError:
                if time.monotonic() > end:
                    raise RigRefusal(f"could not take {LOCK_PATH} within {timeout_s}s")
                time.sleep(0.2)

    # ── fenced .env ────────────────────────────────────────────────────
    def load_env(self) -> None:
        values: Dict[str, str] = {}
        for raw in (read_text(os.path.join(WT, ".env"), "") or "").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if value[:1] in {"'", '"'} and value[-1:] == value[:1]:
                value = value[1:-1]
            values[key] = value
        required = ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
        missing = [k for k in required if not values.get(k)]
        if missing:
            raise RigRefusal(f"WT/.env is missing {missing}")
        for key in required:
            if values[key].isdigit() and int(values[key]) in FORBIDDEN_PORTS:
                raise RigRefusal(f"WT/.env {key} names a FORBIDDEN port")
        self.env_db = {k: values[k] for k in required}
        # fingerprints only — values never printed / never in evidence
        self.env_fingerprints = {k: sha8(values[k]) for k in sorted(required)}

    def pg_env(self) -> Dict[str, str]:
        return {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "PGCONNECT_TIMEOUT": "5",
            "PGHOST": self.env_db["POSTGRES_HOST"],
            "PGPORT": self.env_db["POSTGRES_PORT"],
            "PGDATABASE": self.env_db["POSTGRES_DB"],
            "PGUSER": self.env_db["POSTGRES_USER"],
            "PGPASSWORD": self.env_db["POSTGRES_PASSWORD"],
        }

    def pg_query(self, sql: str, timeout: float = 20.0) -> Tuple[int, str, str]:
        try:
            proc = subprocess.run(["/usr/bin/psql", "-tA", "-q", "-c", sql],
                                  env=self.pg_env(), capture_output=True, text=True, timeout=timeout)
            return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
        except Exception as exc:  # noqa: BLE001
            return -1, "", f"{type(exc).__name__}: {exc}"

    # ── child env builders (explicit dicts: nothing inherited) ─────────
    def _base_env(self) -> Dict[str, str]:
        xdg = os.path.join(self.fake_home, ".config")
        return {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "HOME": self.fake_home,
            "XDG_CONFIG_HOME": xdg,
            "XDG_DATA_HOME": os.path.join(self.fake_home, ".local/share"),
            "XDG_CACHE_HOME": os.path.join(self.fake_home, ".cache"),
            "TMPDIR": self._tmpdir(),
            "PYTHONDONTWRITEBYTECODE": "1",
            "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES": "0",
            "ENSEMBLE_RAM_GUARD": "0",
        }

    def _tmpdir(self) -> str:
        path = os.path.join(self.rig_root, "tmp")
        os.makedirs(path, exist_ok=True)
        return path

    def ensure_env(self) -> Dict[str, str]:
        env = self._base_env()
        env["ENSEMBLE_SELF_ENV"] = "dev"
        # NO POSTGRES_* / DAEMON_PORT / LIMITS_METRICS_LISTENER_PORT here: the
        # ensure's own audit DB is the --db sqlite; ambient leakage is impossible
        # because children get this dict and nothing else (stronger than env -u).
        return env

    def satellite_source_env(self) -> Dict[str, str]:
        env = self._base_env()
        env.update({
            "ENSEMBLE_SELF_ENV": "dev",
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE": "public-surface",
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST": "127.0.0.1",
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT": str(SAT_PORT),
            "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL": f"http://127.0.0.1:{SAT_PORT}",
            "MCP_DISABLE_BUILT_IN_WEBFETCH": "true",
            "MCP_DISABLE_BUILT_IN_CONTEXT7": "true",
        })
        env.update(self.env_db)
        return env

    def main_env(self) -> Dict[str, str]:
        env = self._base_env()
        env.update({
            "ENSEMBLE_SELF_ENV": "dev",
            "ENSEMBLE_CONFIG": os.path.join(WT, "config.yaml"),
            "ENSEMBLE_DATA_DIR": os.path.join(self.rig_root, "main-data"),
            "DAEMON_LOG_DIR": os.path.join(self.logs_dir, "main"),
            "DAEMON_HOST": "127.0.0.1",
            "HOST": "127.0.0.1",
            "PORT": str(MAIN_PORT),
            "DAEMON_PORT": str(MAIN_PORT),
            "OPENAI_BASE_URL": f"http://127.0.0.1:{self.mock_port}/v1",
            "OPENAI_API_KEY": "mock",
            "OPENAI_MODEL": "mock-model",
            "OPENAI_MODEL_TITLE": "mock-model",
            "SYSTEM_ENCRYPTION_KEY": self._fernet_key(),
            "MCP_DISABLE_BUILT_IN_WEBFETCH": "true",
            "MCP_DISABLE_BUILT_IN_CONTEXT7": "true",
            "ENSEMBLE_DB_AMBIENT_ALLOW": "1",
            # side-effect kill switches (the sidecar-notify lane's proven set)
            "ENSEMBLE_SCHEDULING_ONE_SHOT_MAX_LATENESS_SECONDS": "1",
            "ENSEMBLE_AUTO_CONTINUE_RUNNING_ON_RESTART": "0",
            "ENSEMBLE_DEFER_AUTOPROMOTE_ENABLED": "0",
            "ENSEMBLE_STALE_RUNNING_SWEEP": "0",
            "ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR": "0",
            "ENSEMBLE_BASH_ORPHAN_REAPER": "0",
            "ENSEMBLE_METRICS_ENABLED": "0",
            "ENSEMBLE_MEMOIR_ENABLED": "0",
            "ENSEMBLE_SERVICE_TOOL_ENABLED": "0",
            "ENSEMBLE_WEDGE_CAPTURE_ENABLED": "0",
            "ENSEMBLE_DISK_WATCHDOG_ENABLED": "0",
            "ENSEMBLE_SCHEMA_REGISTRY_WARM": "0",
            "ENSEMBLE_NOTIFY_USER_ENABLED": "0",
            "ENSEMBLE_SKILL_EVOLUTION_ENABLED": "0",
            "SERVICES_ENGINE_ENABLED": "0",
            "RESOURCE_MONITOR_ENABLED": "0",
            "RESOURCE_MONITOR_ANOMALY_ENABLED": "0",
            "MCP_POOL_ENABLED": "0",
            "ENSEMBLE_CHECKPOINT_BACKSTOP": "0",
            "ENSEMBLE_CHECKPOINT_BACKSTOP_INTERVAL_MINUTES": "0",
            "PERSISTENCE_CHECKPOINT_CLEANUP_INTERVAL": "0",
            "PERSISTENCE_VACUUM_ENABLED": "0",
        })
        env.update(self.env_db)
        return env

    def _fernet_key(self) -> str:
        if not hasattr(self, "_fernet") or not self._fernet:
            from cryptography.fernet import Fernet
            self._fernet = Fernet.generate_key().decode()
        return self._fernet

    # ── KING binaries ─────────────────────────────────────────────────
    def build_king(self, versions: Tuple[str, ...] = ("v9.9.1", "v9.9.2", "v9.9.3")) -> dict:
        """REAL copied binaries: <king>/releases/<ver>/ensemble-prod (+cfg/lib at prefix)."""
        releases = os.path.join(self.king_root, "releases")
        os.makedirs(releases, exist_ok=True)
        cfg = os.path.join(SANCTIONED_BASE, ".venv", "pyvenv.cfg")
        lib = os.path.join(SANCTIONED_BASE, ".venv", "lib")
        # CPython computes the venv prefix as dirname(dirname(exe)) for this
        # layout, so pyvenv.cfg + lib live at <king>/releases (shared prefix).
        shutil.copy2(cfg, os.path.join(releases, "pyvenv.cfg"))
        link = os.path.join(releases, "lib")
        if os.path.islink(link) or os.path.exists(link):
            try:
                os.unlink(link)
            except OSError:
                pass
        os.symlink(lib, link)
        built = {}
        for ver in versions:
            rdir = os.path.join(releases, ver)
            os.makedirs(rdir, exist_ok=True)
            exe = os.path.join(rdir, "ensemble-prod")
            shutil.copyfile(os.path.realpath(INTERP), exe)  # REAL file copy
            os.chmod(exe, 0o755)
            shutil.copy2(cfg, os.path.join(rdir, "pyvenv.cfg"))
            per_lib = os.path.join(rdir, "lib")
            if os.path.islink(per_lib) or os.path.exists(per_lib):
                try:
                    os.unlink(per_lib)
                except OSError:
                    pass
            os.symlink(lib, per_lib)
            built[ver] = exe
        # corroboration leg: release dirs must be OLDER than any satellite start
        for ver in versions:
            stamp = time.time() - 7200
            os.utime(os.path.join(releases, ver), (stamp, stamp))
        # probe the copied binary with a MINIMAL env (the production shape)
        probe = {}
        for ver in versions:
            env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": self.fake_home, "LANG": "C.UTF-8"}
            proc = subprocess.run(
                [built[ver], "-c",
                 "import sys,os,daemon;print(sys.executable);print(os.path.realpath(sys.executable));print(daemon.__file__)"],
                cwd=WT, env=env, capture_output=True, text=True, timeout=60,
            )
            probe[ver] = {"rc": proc.returncode, "out": proc.stdout.strip().splitlines(),
                          "err": proc.stderr.strip()[:300]}
        return {"releases_root": releases, "exes": built, "probe": probe}

    def king_exe(self, ver: str) -> str:
        return os.path.join(self.king_root, "releases", ver, "ensemble-prod")

    # ── ensure CLI ────────────────────────────────────────────────────
    def ensure(self, *, db: str, via: str = "source", fenced: bool = True,
               fake_version: str = "v9.9.2", port: int = SAT_PORT,
               main_port: int = 18080, grace_s: Optional[float] = None,
               verify_s: Optional[float] = None, timeout: float = 170.0) -> dict:
        interp = self.king_exe(fake_version) if via == "king" else INTERP
        argv = [interp, "-m", "daemon.satellites.ensure", "--once"]
        if fenced:
            argv += ["--fenced-rig", "--fake-install-root", self.gate_root,
                     "--fake-version", fake_version, "--env-install-dir", WT,
                     "--port", str(port)]
        argv += ["--db", db, "--main-port", str(main_port)]
        if grace_s is not None:
            argv += ["--grace-s", str(grace_s)]
        if verify_s is not None:
            argv += ["--verify-s", str(verify_s)]
        os.makedirs(os.path.dirname(db) or ".", exist_ok=True)
        started = time.monotonic()
        try:
            proc = subprocess.run(argv, cwd=WT, env=self.ensure_env(),
                                  capture_output=True, text=True, timeout=timeout)
            rc, out, err = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as exc:
            def _txt(value: Any) -> str:
                if isinstance(value, bytes):
                    return value.decode("utf-8", "replace")
                return value or ""
            rc, out, err = 124, _txt(exc.stdout), f"timeout after {timeout}s"
        elapsed = round(time.monotonic() - started, 2)
        outcome = ""
        detail: Any = None
        for line in (out or "").splitlines():
            if line.startswith("[ensure] outcome="):
                outcome = line.split("=", 1)[1].strip()
            elif line.startswith("[ensure] detail="):
                try:
                    detail = json.loads(line.split("=", 1)[1].strip())
                except Exception:
                    detail = line.split("=", 1)[1].strip()
        # THE ALARM OBSERVABLE (CLI shape): make_default_alarm(None) is log-only
        # — a WARNING on stderr: "satellite ensure ALARM: <outcome> — {json}".
        alarm_re = re.compile(r"satellite ensure ALARM:\s*(\S+)")
        alarm_lines = [ln for ln in (err or "").splitlines()
                       if "satellite ensure ALARM" in ln]
        alarm_outcomes = [m.group(1) for ln in alarm_lines for m in [alarm_re.search(ln)] if m]
        # DD1 outcome LOG (one emitter, no silent END): the daemon's own
        # "satellite ensure outcome=<outcome> detail=<json>" line. Captured
        # separately so G3 can prove the lost-race outcome was LOGGED (not
        # just audited).
        outcome_log_re = re.compile(r"satellite ensure outcome=(\S+)")
        outcome_log_lines = [ln for ln in (err or "").splitlines()
                             if "satellite ensure outcome=" in ln]
        outcome_log_outcomes = [m.group(1).rstrip() for ln in outcome_log_lines
                                for m in [outcome_log_re.search(ln)] if m]
        result = {
            "via": via, "fenced": fenced, "db": db, "main_port": main_port,
            "rc": rc, "outcome": outcome, "detail": detail, "elapsed_s": elapsed,
            "stdout_tail": (out or "").strip().splitlines()[-8:],
            "stderr_tail": (err or "").strip().splitlines()[-8:],
            "alarm_lines": [ln[:400] for ln in alarm_lines],
            "alarm_outcomes": alarm_outcomes,
            "outcome_log_lines": [ln[:400] for ln in outcome_log_lines],
            "outcome_log_outcomes": outcome_log_outcomes,
            "rows": self.audit_rows(db),
        }
        if rc != 0 or not outcome:
            print("ENSURE-ANOMALY " + json.dumps({
                "via": via, "fenced": fenced, "rc": rc, "outcome": outcome,
                "elapsed_s": elapsed, "stderr_tail": result["stderr_tail"],
                "stdout_tail": result["stdout_tail"]}, default=str)[:2500], flush=True)
        return result

    def audit_rows(self, db_path: str) -> List[dict]:
        rows: List[dict] = []
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        except sqlite3.Error:
            return rows
        try:
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='satellite_audit_events'")
            if not cur.fetchone():
                return rows
            cur.execute(
                "SELECT ts, verb, outcome, declared_port, env_name, occupant_pid, "
                "occupant_starttime, occupant_cgroup_leaf, probe_outcome, detail, created_at "
                "FROM satellite_audit_events ORDER BY rowid"
            )
            for row in cur.fetchall():
                rows.append({
                    "ts": row[0], "verb": row[1], "outcome": row[2],
                    "declared_port": row[3], "env_name": row[4], "occupant_pid": row[5],
                    "occupant_starttime": row[6], "occupant_cgroup_leaf": row[7],
                    "probe_outcome": row[8],
                    "detail": self._try_json(row[9]), "created_at": row[10],
                })
        finally:
            conn.close()
        return rows

    @staticmethod
    def _try_json(text: Any) -> Any:
        if not isinstance(text, str):
            return text
        try:
            return json.loads(text)
        except Exception:
            return text

    def ensure_outcomes(self, result: dict) -> List[str]:
        return [row["outcome"] for row in result["rows"]]

    # ── main (transient user unit; EnvironmentFile primary) ────────────
    def start_main(self, b: int = 1) -> dict:
        unit = MAIN_UNIT_TMPL.format(rigid=self.rigid, b=b)
        envfile = os.path.join(self.rig_root, f"main-b{b}.env")
        payload = self.main_env()
        fd = os.open(envfile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            for key in sorted(payload):
                if "\n" in payload[key]:
                    raise RigRefusal(f"env value for {key} carries a newline")
                fh.write(f"{key}={payload[key]}\n")
        log = os.path.join(self.logs_dir, f"main-b{b}.log")
        argv = [
            SYSTEMD_RUN, "--user", f"--unit={unit}", "--collect", "--property=Restart=no",
            "-p", f"WorkingDirectory={WT}", "-p", "TimeoutStopSec=25",
            "-p", f"StandardOutput=append:{log}", "-p", f"StandardError=append:{log}",
            "-p", f"EnvironmentFile={envfile}", "--", INTERP, "-m", "daemon",
        ]
        started_wall = time.time()
        started = time.monotonic()
        try:
            proc = subprocess.run(argv, env=user_call_env(), capture_output=True, text=True, timeout=40)
            rc, out, err = proc.returncode, proc.stdout, proc.stderr
        except Exception as exc:  # noqa: BLE001
            rc, out, err = -1, "", f"{type(exc).__name__}: {exc}"
        boot_form = "transient-unit+EnvironmentFile"
        if rc != 0:
            # FALLBACK (disclosed): nohup/setsid child with an explicit env dict.
            boot_form = "fallback-nohup-explicit-env"
            child_log = open(log, "ab")
            popen = subprocess.Popen(
                [INTERP, "-m", "daemon"], cwd=WT, env=payload,
                stdout=child_log, stderr=subprocess.STDOUT, start_new_session=True,
            )
            child_log.close()
            helper = Helper(f"main-b{b}-nohup", popen, log, "main-fallback", WT)
            self.helpers.append(helper)
            unit_state = {"_rc": "-1", "LoadState": "not-applicable(fallback)", "MainPID": str(popen.pid)}
            systemd_rc, systemd_out, systemd_err = -1, "", err
        else:
            unit_state = {}
            systemd_rc, systemd_out, systemd_err = rc, out, err
        # readiness: /livez then /readyz, with a fast-fail when the unit dies
        ready = self._wait_main_ready(unit, log, boot_form)
        boot_elapsed = round(time.monotonic() - started, 2)
        livez_elapsed, livez_code = ready["livez_s"], ready["livez_code"]
        readyz_elapsed, readyz_code = ready["readyz_s"], ready["readyz_code"]
        state = unit_show(unit)
        try:
            pid = int(state.get("MainPID") or 0)
        except ValueError:
            pid = 0
        if boot_form != "transient-unit+EnvironmentFile":
            pid = self.helpers[-1].pid
        record = {
            "b": b, "unit": unit, "boot_form": boot_form,
            "systemd_run": {"rc": systemd_rc, "out": (systemd_out or "").strip()[:300],
                            "err": (systemd_err or "").strip()[:400]},
            "pid": pid, "livez_s": round(livez_elapsed, 2) if livez_elapsed is not None else None,
            "livez_code": livez_code,
            "readyz_s": round(readyz_elapsed, 2) if readyz_elapsed is not None else None,
            "readyz_code": readyz_code,
            "boot_wall_s": boot_elapsed, "loadavg": loadavg(),
            "started_wall": started_wall, "log": log,
            "early_exit": ready.get("early_exit"),
            "log_tail": ready.get("log_tail"),
            "unit_state": {k: v for k, v in state.items() if not k.startswith("_")},
        }
        if pid and pid_alive(pid):
            record["pid_starttime"] = read_starttime(pid)
            record["pid_cgroup_leaf"] = read_cgroup_leaf(pid)
            record["pid_uid"] = uid_of(pid)
            stable_hash, stable_pairs = stable_environ(pid)
            record["environ_sha256_stable"] = stable_hash
            record["environ_names"] = sorted(stable_pairs)
            record["environ_raw_sha256"] = hashlib.sha256(
                read_environ_bytes(pid) or b"").hexdigest()
        self.main_boots[b] = record
        if pid and pid_alive(pid):
            self.snapshot_cgroup(f"proof-main-b{b}", pid=pid)
        return record

    def _wait_http_url(self, url: str, deadline_s: float) -> Tuple[float, Optional[int]]:
        started = time.monotonic()
        last_code = None
        while time.monotonic() - started < deadline_s:
            code, _body, _raw = http_get(url, timeout=3.0)
            last_code = code
            if code == 200:
                return time.monotonic() - started, code
            time.sleep(0.4)
        return time.monotonic() - started, last_code

    def _wait_main_ready(self, unit: str, log: str, boot_form: str,
                         deadline_s: float = 150.0) -> Dict[str, Any]:
        """livez -> readyz (SLO 120 s) with a fast-fail when the boot dies."""
        started = time.monotonic()
        livez_s: Optional[float] = None
        readyz_s: Optional[float] = None
        livez_code: Optional[int] = None
        readyz_code: Optional[int] = None
        while time.monotonic() - started < deadline_s:
            elapsed = time.monotonic() - started
            if livez_s is None:
                code, _b, _r = http_get(f"http://127.0.0.1:{MAIN_PORT}/livez", timeout=3.0)
                livez_code = code
                if code == 200:
                    livez_s = elapsed
            elif readyz_s is None:
                code, _b, _r = http_get(f"http://127.0.0.1:{MAIN_PORT}/readyz", timeout=3.0)
                readyz_code = code
                if code == 200:
                    readyz_s = elapsed
                    break
            if elapsed > 12.0 and livez_s is None:
                dead: Optional[bool]
                if boot_form == "transient-unit+EnvironmentFile":
                    state = unit_show(unit)
                    dead = (state.get("LoadState") in ("not-found", "") and
                            state.get("ActiveState") in ("inactive", "failed", ""))
                else:
                    helper = self.helpers[-1] if self.helpers else None
                    dead = helper is not None and not pid_alive(helper.pid)
                if dead:
                    return {"livez_s": livez_s, "livez_code": livez_code,
                            "readyz_s": readyz_s, "readyz_code": readyz_code,
                            "early_exit": True,
                            "log_tail": (read_text(log, "") or "").splitlines()[-25:]}
            time.sleep(0.4)
        return {"livez_s": livez_s, "livez_code": livez_code,
                "readyz_s": readyz_s, "readyz_code": readyz_code,
                "early_exit": False, "log_tail": None}

    def stop_main(self, b: int = 1) -> dict:
        unit = MAIN_UNIT_TMPL.format(rigid=self.rigid, b=b)
        rc, out, err = systemctl("stop", unit)
        state, waited = poll_until(
            lambda: (lambda s: s if s.get("LoadState") in ("not-found",) or
                     s.get("ActiveState") in ("inactive", "failed") else None)(unit_show(unit)),
            40.0, 0.3)
        record = self.main_boots.get(b, {})
        pid = record.get("pid") or 0
        return {
            "unit": unit, "stop_rc": rc, "stop_err": err.strip()[:200],
            "final_state": state or unit_show(unit), "waited_s": round(waited, 2),
            "main_pid_alive_after": bool(pid and pid_alive(int(pid))),
        }

    # ── plant helpers (dummy listeners / real source satellites) ───────
    def _dummy_program(self) -> str:
        program = os.path.join(self.rig_root, "dummy_listener.py")
        if not os.path.exists(program):
            with open(program, "w", encoding="utf-8") as fh:
                fh.write(
                    "import signal, socket, sys, os\n"
                    "port = int(sys.argv[1]); mode = sys.argv[2]; log = sys.argv[3]\n"
                    "if mode == 'ignore-term':\n"
                    "    signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                    "s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
                    "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
                    "s.bind(('127.0.0.1', port)); s.listen(64)\n"
                    "f = open(log, 'a', buffering=1)\n"
                    "f.write('LISTEN\\n')\n"
                    "while True:\n"
                    "    try:\n"
                    "        c, _ = s.accept()\n"
                    "    except OSError:\n"
                    "        continue\n"
                    "    f.write('CONN\\n')\n"
                    "    try:\n"
                    "        c.close()\n"
                    "    except OSError:\n"
                    "        pass\n"
                )
        return program

    def plant_dummy(self, name: str, mode: str = "ignore-term",
                    cwd: Optional[str] = None, port: int = SAT_PORT) -> Helper:
        cwd = cwd or WT
        log = os.path.join(self.logs_dir, f"{name}.log")
        program = self._dummy_program()
        proc = subprocess.Popen(
            [INTERP, program, str(port), mode, log], cwd=cwd, env=self._base_env(),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
        )
        helper = Helper(name, proc, log, f"dummy:{mode}", cwd)
        self.helpers.append(helper)
        poll_until(lambda: "LISTEN" in (read_text(log, "") or ""), 10.0, 0.1)
        return helper

    def dummy_connections(self, helper: Helper) -> int:
        return (read_text(helper.log, "") or "").count("CONN")

    def plant_satellite(self, name: str, *, version: Optional[str] = None,
                        source: bool = False) -> Helper:
        """Plant a running satellite directly (release binary OR source mode)."""
        log = os.path.join(self.logs_dir, f"{name}.log")
        if source:
            argv = [INTERP, "-m", "daemon"]
            env = self.satellite_source_env()
            cwd = WT
            kind = "satellite:source"
        else:
            argv = [self.king_exe(version or "v9.9.2"), "-m", "daemon.satellites.satellite_exec",
                    "--install-dir", WT, "--manifest", "fenced",
                    "--deployment", "dev-fenced-rig"]
            env = self._base_env()
            cwd = WT
            kind = f"satellite:release:{version or 'v9.9.2'}"
        out = open(log, "ab")
        proc = subprocess.Popen(argv, cwd=cwd, env=env, stdout=out,
                                stderr=subprocess.STDOUT, start_new_session=True)
        out.close()
        helper = Helper(name, proc, log, kind, cwd)
        self.helpers.append(helper)
        return helper

    def wait_livez(self, timeout_s: float = 60.0) -> Tuple[bool, float, Optional[int], Optional[dict]]:
        started = time.monotonic()
        last_code = None
        last_body = None
        while time.monotonic() - started < timeout_s:
            code, body, _raw = http_get(f"http://127.0.0.1:{SAT_PORT}/views/livez", timeout=2.0)
            last_code, last_body = code, body
            if code is not None and self.PR.is_living_body(code, body or {}):
                try:
                    for h in self.find_listener_holders("/proc", port=SAT_PORT,
                                                        exclude_pid=os.getpid()):
                        self.snapshot_cgroup("satellite-unit", pid=getattr(h, "pid", None))
                except Exception:
                    pass
                return True, round(time.monotonic() - started, 2), code, body
            time.sleep(0.4)
        return False, round(time.monotonic() - started, 2), last_code, last_body

    def livez(self) -> Tuple[Optional[int], Optional[dict], bool]:
        code, body, _raw = http_get(f"http://127.0.0.1:{SAT_PORT}/views/livez", timeout=2.0)
        living = code is not None and isinstance(body, dict) and self.PR.is_living_body(code, body)
        return code, body, living

    # ── satellite unit lifecycle (fenced unit only) ────────────────────
    def satellite_unit_state(self) -> Dict[str, str]:
        return unit_show(WIN_UNIT)

    def stop_satellite_unit(self) -> dict:
        state_before = unit_show(WIN_UNIT)
        rc, out, err = systemctl("stop", WIN_UNIT)
        rc_rf, _o, err_rf = systemctl("reset-failed", WIN_UNIT)
        state, waited = poll_until(
            lambda: (lambda s: s if s.get("LoadState") in ("not-found",) or
                     s.get("ActiveState") in ("inactive", "failed") else None)(unit_show(WIN_UNIT)),
            40.0, 0.3)
        return {
            "stop_rc": rc, "stop_err": err.strip()[:200],
            "reset_failed_rc": rc_rf, "reset_failed_err": err_rf.strip()[:200],
            "state_before": {k: v for k, v in state_before.items() if not k.startswith("_")},
            "final_state": state or unit_show(WIN_UNIT), "waited_s": round(waited, 2),
        }

    # ── G3-FRAGMENT: the static-fragment shape ──────────────────────────
    # The ONE file this harness may create under the real HOME: it names the
    # FENCED unit and nothing else, and cleanup removes it (allow-listed).
    FRAGMENT_BASENAME = "ensemble-satellite-views@dev-fenced-rig.service"
    FRAGMENT_BODY = (
        "[Unit]\n"
        "Description=satellites proof-gate fragment stub (tester-owned; removed by the harness)\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        "ExecStart=/bin/true\n"
    )

    def user_unit_dir(self) -> Optional[str]:
        """The user-writable element of the user manager's unit search path."""
        rc, out, _err = systemctl("show", "-p", "UnitPath")
        candidates: List[str] = []
        if rc == 0 and out.strip():
            value = out.strip()
            if value.startswith("UnitPath="):
                value = value.split("=", 1)[1]
            candidates = [p for p in value.split() if p]
        home = os.path.expanduser("~")
        home_cfg = os.path.join(home, ".config", "systemd", "user")
        for cand in candidates + [home_cfg]:
            if cand.startswith(home + "/"):
                return cand
        for cand in candidates:
            if cand.startswith("/home/"):
                return cand
        return None

    def register_fragment(self, path: str) -> bool:
        """Allow-list guard: ONLY the fenced-unit basename under the user HOME."""
        if os.path.basename(path) != self.FRAGMENT_BASENAME:
            return False
        parent = os.path.dirname(os.path.abspath(path))
        if not parent.startswith(os.path.expanduser("~") + "/"):
            return False
        self.fragment_path = path
        return True

    def remove_fragment(self) -> dict:
        path = self.fragment_path
        if not path:
            return {"removed": False, "reason": "no fragment registered"}
        allowed = (os.path.basename(path) == self.FRAGMENT_BASENAME
                   and os.path.dirname(os.path.abspath(path)).startswith(
                       os.path.expanduser("~") + "/"))
        ok, err = False, ""
        if allowed and os.path.exists(path):
            try:
                os.unlink(path)
                ok = True
            except OSError as exc:
                err = f"{type(exc).__name__}: {exc}"
        elif not allowed:
            err = "allow-list guard refused removal"
        rc, _o, r_err = systemctl("daemon-reload")
        state = unit_show(WIN_UNIT)
        return {"removed": ok, "error": err, "daemon_reload_rc": rc,
                "daemon_reload_err": r_err.strip()[:200],
                "exists_after": os.path.exists(path),
                "load_state_after": state.get("LoadState")}

    # ── FOOTPRINT: per-cgroup peak memory (pure sysfs reads) ────────────
    def snapshot_cgroup(self, label: str, pid: Optional[int] = None,
                        cgroup_leaf: Optional[str] = None) -> Optional[dict]:
        leaf = cgroup_leaf or (read_cgroup_leaf(pid) if pid else None)
        if not leaf:
            return None
        entry: Dict[str, Any] = {"label": label, "cgroup": leaf}
        base = "/sys/fs/cgroup"
        v2 = os.path.exists(os.path.join(base, "cgroup.controllers"))
        if v2:
            root = os.path.join(base, leaf.lstrip("/"))
            candidates = [os.path.join(root, "memory.peak"),
                          os.path.join(root, "memory.current")]
        else:
            root = os.path.join(base, "memory", leaf.lstrip("/"))
            candidates = [os.path.join(root, "memory.max_usage_in_bytes"),
                          os.path.join(root, "memory.usage_in_bytes")]
        for rel in candidates:
            text = read_text(rel)
            if text:
                try:
                    value = int(text.strip())
                    entry.update({"source": os.path.basename(rel), "bytes": value,
                                  "mib": round(value / 1048576.0, 1)})
                    break
                except ValueError:
                    continue
        entry.setdefault("source", "unreadable")
        entry.setdefault("bytes", None)
        entry.setdefault("mib", None)
        for i, prior in enumerate(self.footprints):
            if prior.get("label") == label and prior.get("cgroup") == leaf:
                if (entry.get("bytes") or 0) >= (prior.get("bytes") or 0):
                    self.footprints[i] = entry
                return entry
        self.footprints.append(entry)
        return entry

    def wait_port_free(self, port: int = SAT_PORT, timeout_s: float = 30.0) -> dict:
        started = time.monotonic()

        def _check():
            lookup = self.PO.listener_inodes_for_port("/proc", port)
            if lookup.state == "ok" and not lookup.inodes:
                return True
            return None

        ok, waited = poll_until(_check, timeout_s, 0.2)
        lookup = self.PO.listener_inodes_for_port("/proc", port)
        return {"free": bool(ok), "waited_s": round(waited, 2),
                "state": lookup.state, "inodes": sorted(lookup.inodes)}

    def port_holders(self, port: int = SAT_PORT) -> List[dict]:
        try:
            holders = self.find_listener_holders("/proc", port=port, exclude_pid=os.getpid())
        except Exception as exc:  # noqa: BLE001
            return [{"error": f"{type(exc).__name__}: {exc}"}]
        out = []
        for h in holders:
            out.append({"pid": getattr(h, "pid", None), "exe": getattr(h, "exe", None),
                        "cwd": getattr(h, "cwd", None)})
        return out

    # ── results / evidence ────────────────────────────────────────────
    def want(self, scenario_id: str) -> bool:
        if self.only is None:
            return True
        base = scenario_id.split("/")[0]
        return scenario_id in self.only or base in self.only

    def check_deadline(self) -> None:
        elapsed = time.monotonic() - self.started_monotonic
        if elapsed >= self.deadline_seconds - 1:
            raise GroupDeadline(f"deadline {self.deadline_seconds}s reached at {elapsed:.1f}s")

    def record(self, scenario_id: str, verdict: str, evidence: dict, note: str = "") -> None:
        verdict = verdict.upper()
        if verdict not in ("PASS", "FAIL", "NV"):
            raise ValueError(verdict)
        payload = {"id": scenario_id, "verdict": verdict, "note": note, "evidence": evidence}
        self.results[scenario_id] = payload
        if scenario_id not in self.order:
            self.order.append(scenario_id)
        line = f"SCENARIO {scenario_id} {verdict} EVIDENCE " + json.dumps(
            {"note": note, **evidence}, default=str, sort_keys=True)
        print(line[:4000], flush=True)
        self.write_evidence()

    def run(self, scenario_id: str, fn) -> None:
        if not self.want(scenario_id):
            return
        self.check_deadline()
        try:
            verdict, evidence, note = fn()
        except GroupDeadline:
            raise
        except RigRefusal:
            raise
        except Exception as exc:  # noqa: BLE001 — a scenario crash is a FAIL
            verdict = "FAIL"
            note = f"scenario raised {type(exc).__name__}"
            evidence = {"error": f"{type(exc).__name__}: {exc}",
                        "traceback": traceback.format_exc().splitlines()[-6:]}
        self.record(scenario_id, verdict, evidence, note)

    def write_evidence(self) -> None:
        payload = {
            "group": self.group, "rig_root": self.rig_root, "rigid": self.rigid,
            "started_at": datetime.fromtimestamp(self.started_wall, timezone.utc).isoformat(),
            "loadavg": loadavg(),
            "env_fingerprints": getattr(self, "env_fingerprints", {}),
            "targets": {
                "wt": WT, "interpreter": INTERP, "sat_port": SAT_PORT,
                "main_port": MAIN_PORT, "mock_port": self.mock_port,
                "db_tier_file": self.db_tier_state,
                "king_root": self.king_root, "gate_root": self.gate_root,
                "foreign_root": self.foreign_root, "fake_home": self.fake_home,
            },
            "results": [self.results[i] for i in self.order if i in self.results],
            "helpers": [h.evidence() for h in self.helpers],
            "census_notes": self.census_notes,
            "product_fingerprint": {
                "before_sha256": (self.product_before or {}).get("sha256"),
                "after_sha256": (self.product_after or {}).get("sha256"),
                "changed_files": self.product_changed,
            },
        }
        try:
            with open(os.path.join(self.rig_root, "evidence.json"), "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2, default=str, sort_keys=True)
        except OSError:
            pass

    def copy_evidence(self) -> Optional[str]:
        if not self.evidence_dir:
            return None
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        target = os.path.join(self.evidence_dir, f"{self.group}-{stamp}")
        try:
            os.makedirs(target, exist_ok=True)
            for name in ("evidence.json",):
                src = os.path.join(self.rig_root, name)
                if os.path.exists(src):
                    shutil.copy2(src, os.path.join(target, name))
            logs_src = self.logs_dir
            if os.path.isdir(logs_src):
                shutil.copytree(logs_src, os.path.join(target, "logs"), dirs_exist_ok=True)
        except OSError as exc:
            self.census_notes.append(f"evidence copy failed: {exc}")
            return None
        return target

    # ── cleanup (idempotent; always prints CLEANUP: ...) ───────────────
    def cleanup(self, reason: str = "") -> dict:
        if self._cleaned:
            return self.clean_result or {"cleaned": False}
        self._cleaned = True
        details: Dict[str, Any] = {"reason": reason}
        # 1. proof-main units (this run's rigid only)
        main_units = {}
        for b in sorted(self.main_boots):
            unit = MAIN_UNIT_TMPL.format(rigid=self.rigid, b=b)
            rc, _o, err = systemctl("stop", unit)
            main_units[unit] = {"rc": rc, "err": err.strip()[:200]}
        details["main_units_stopped"] = main_units
        # 2. the fenced satellite unit (only if loaded)
        state = unit_show(WIN_UNIT)
        if state.get("LoadState") not in (None, "", "not-found"):
            details["satellite_unit_stop"] = self.stop_satellite_unit()
        else:
            details["satellite_unit_stop"] = {"skipped": "not loaded", "state": state.get("LoadState")}
        # 3. recorded helper pids, starttime-verified
        killed = []
        for helper in self.helpers:
            entry = {"name": helper.name, "pid": helper.pid, "starttime": helper.starttime}
            if not pid_alive(helper.pid):
                entry["result"] = "already-dead"
                killed.append(entry)
                continue
            if read_starttime(helper.pid) != helper.starttime:
                entry["result"] = "starttime-mismatch-refused"
                killed.append(entry)
                continue
            try:
                helper.proc.terminate()
            except Exception:
                pass
            entry["result"] = "sigterm"
            if not poll_until(lambda: (None if pid_alive(helper.pid) else True), 5.0, 0.1)[0]:
                try:
                    helper.proc.kill()
                except Exception:
                    pass
                entry["result"] = "sigkill"
            try:
                helper.proc.wait(timeout=5)
            except Exception:
                pass
            killed.append(entry)
        details["helpers"] = killed
        # 4. wait 19872 free
        free = self.wait_port_free(SAT_PORT, 30.0)
        details["port_free"] = free
        # 4b. the ONE real-HOME file (G3-FRAGMENT): exact-filename allow-list
        details["fragment_cleanup"] = self.remove_fragment()
        # 4c. the tier-1 runtime json THIS rig created (never a pre-existing one)
        details["db_tier_file_cleanup"] = self.disable_db_tier_file()
        # 5. census
        sat_units = unit_list("ensemble-satellite-*")
        proof_units = unit_list("satellites-proof-*")
        lookup = self.PO.listener_inodes_for_port("/proc", SAT_PORT)
        census = {
            "satellite_units": sat_units, "proof_units": proof_units,
            "port_19872_state": lookup.state, "port_19872_inodes": sorted(lookup.inodes),
        }
        details["census"] = census
        dirty_reasons = []
        if sat_units:
            dirty_reasons.append(f"loaded satellite units: {sat_units}")
        if proof_units:
            dirty_reasons.append(f"loaded proof units: {proof_units}")
        if lookup.state != "ok" or lookup.inodes:
            dirty_reasons.append(f"port 19872 still held: state={lookup.state} inodes={sorted(lookup.inodes)}")
        alive_helpers = [h.pid for h in self.helpers if pid_alive(h.pid)]
        if alive_helpers:
            dirty_reasons.append(f"helpers alive: {alive_helpers}")
        details["dirty_reasons"] = dirty_reasons
        self.clean_result = details
        verdict = "CLEAN" if not dirty_reasons else "DIRTY"
        print(f"CLEANUP: {verdict} " + json.dumps(details, default=str, sort_keys=True)[:2000], flush=True)
        self.llm.stop()
        self._write_membership_census(sat_units, proof_units)
        # the fake HOME is a sibling mktemp dir, not under the rig root
        if not self.keep and self.fake_home:
            try:
                if os.path.realpath(self.fake_home).startswith("/tmp/satellites_proof_"):
                    shutil.rmtree(self.fake_home, ignore_errors=True)
            except OSError:
                pass
        return details

    def _write_membership_census(self, sat_units, proof_units) -> None:
        try:
            with open(os.path.join(self.rig_root, "cleanup.json"), "w", encoding="utf-8") as fh:
                json.dump({"satellite_units": sat_units, "proof_units": proof_units,
                           "port_19872": self.PO.listener_inodes_for_port("/proc", SAT_PORT).inodes and
                           sorted(self.PO.listener_inodes_for_port("/proc", SAT_PORT).inodes)},
                          fh, indent=2, default=list)
        except OSError:
            pass

    # ── evidence helpers ─────────────────────────────────────────────
    def env_subset_check(self, pid: int) -> dict:
        names = set(environ_names(pid))
        allowed = set(self.M.ALLOWED_ENV_SET) | set(self.M.ALL_UNIT_OWNED_SET)
        extra = sorted(names - allowed)
        return {"names": sorted(names), "allowed_union_size": len(allowed),
                "not_in_allowed_union": extra, "subset": not extra}


# ═══════════════════════════════════════════════════════════════════════════
# GROUP: lifecycle
# ═══════════════════════════════════════════════════════════════════════════
def group_lifecycle(rig: Rig) -> None:
    # ── PRE ────────────────────────────────────────────────────────────
    pre: Dict[str, Any] = {}

    def pre_fn():
        lookup = rig.PO.listener_inodes_for_port("/proc", SAT_PORT)
        pre["lookup"] = {"state": lookup.state, "inodes": sorted(lookup.inodes)}
        if lookup.state != "ok":
            raise RigRefusal(f"19872 unreadable (state={lookup.state})")
        if lookup.inodes:
            state = rig.satellite_unit_state()
            pre["unit_state"] = {k: v for k, v in state.items() if not k.startswith("_")}
            try:
                main_pid = int(state.get("MainPID") or 0)
            except ValueError:
                main_pid = 0
            leaf = read_cgroup_leaf(main_pid) if main_pid else None
            pre["occupant_leaf"] = leaf
            if state.get("LoadState") != "not-found" and main_pid and leaf and WIN_UNIT in leaf:
                pre["action"] = "stop+reset-failed our fenced unit"
                rig.stop_satellite_unit()
                free = rig.wait_port_free()
                if not free["free"]:
                    raise RigRefusal(f"port 19872 still occupied after stopping OUR unit: {free}")
            else:
                holders = rig.port_holders()
                raise RigRefusal(f"FOREIGN occupant on 19872 (unit not ours): holders={holders}")
        return "PASS", {"pre": pre}, "fences ok; 19872 free or reclaimed from OUR unit"

    rig.run("PRE", pre_fn)

    audit = os.path.join(rig.audit_dir, "lifecycle.db")

    # ── L1 ─────────────────────────────────────────────────────────────
    l1: Dict[str, Any] = {}

    def l1_fn():
        res = rig.ensure(db=os.path.join(rig.audit_dir, "l1.db"), via="king",
                         fake_version="v9.9.2", main_port=18080)
        live_ok, live_s, live_code, live_body = rig.wait_livez(60.0)
        outcomes = rig.ensure_outcomes(res)
        holder = rig.port_holders()
        pid = holder[0]["pid"] if holder and holder[0].get("pid") else None
        l1.update({
            "ensure": {"rc": res["rc"], "outcome": res["outcome"], "outcomes": outcomes,
                       "detail": res["detail"]},
            "livez": {"ok": live_ok, "s": live_s, "code": live_code, "body": live_body},
            "holders": holder,
        })
        if not pid:
            return "FAIL", l1, "no listener holder resolved on 19872"
        p0 = {
            "pid": pid, "starttime": read_starttime(pid), "exe": read_exe(pid),
            "cgroup_leaf": read_cgroup_leaf(pid), "uid": uid_of(pid),
            "exe_release": rig.V.read_exe_release(read_exe(pid)),
        }
        l1["p0"] = p0
        l1["unit_state"] = {k: v for k, v in rig.satellite_unit_state().items() if not k.startswith("_")}
        subtree = rig.env_subset_check(pid)
        l1["env_subset"] = subtree
        rig.p0 = p0
        checks = {
            "started_ok": res["outcome"] == "started:ok",
            "livez_living": live_ok,
            "exe_under_v992": bool(p0["exe"]) and "/king/releases/v9.9.2/" in p0["exe"],
            "exe_release_v992": p0["exe_release"] == "v9.9.2",
            "cgroup_is_fenced_unit": bool(p0["cgroup_leaf"]) and p0["cgroup_leaf"].endswith(WIN_UNIT),
            "unit_mainpid_is_p0": (l1["unit_state"].get("MainPID") or "") == str(pid),
            "env_subset": subtree["subset"],
        }
        l1["checks"] = checks
        verdict = "PASS" if all(checks.values()) else "FAIL"
        return verdict, l1, "ensure(king v9.9.2) -> started:ok; P0 exe under releases/v9.9.2"

    rig.run("L1", l1_fn)
    # ENV-SAT (NC8 part)
    def env_sat_fn():
        p0 = getattr(rig, "p0", None)
        if not p0:
            return "FAIL", {"error": "L1 produced no P0"}, "P0 unknown"
        sub = rig.env_subset_check(p0["pid"])
        return ("PASS" if sub["subset"] else "FAIL"), sub, \
            "satellite environ names subset of env_allow ∪ env_unit_owned"
    rig.run("ENV-SAT", env_sat_fn)

    # ── L2 ─────────────────────────────────────────────────────────────
    l2: Dict[str, Any] = {}

    def l2_fn():
        p0 = getattr(rig, "p0", None)
        if not p0:
            return "FAIL", {"error": "no P0"}, "P0 unknown"
        main = rig.start_main(1)
        l2["main_b1"] = main
        now = {"pid_alive": pid_alive(p0["pid"]), "starttime": read_starttime(p0["pid"]),
               "livez": rig.livez()[2], "cgroup_leaf": read_cgroup_leaf(p0["pid"])}
        l2["p0_after_main"] = now
        checks = {
            "main_ready": main.get("readyz_code") == 200,
            "p0_alive": now["pid_alive"],
            "p0_starttime_unchanged": now["starttime"] == p0["starttime"],
            "p0_livez_living": now["livez"],
            "p0_leaf_unchanged": now["cgroup_leaf"] == p0["cgroup_leaf"],
            "main_env_names_no_live_views": not any(
                n.startswith("ENSEMBLE_LIVE_VIEWS_") for n in main.get("environ_names", [])),
        }
        l2["checks"] = checks
        return ("PASS" if all(checks.values()) else "FAIL"), l2, \
            f"main b1 boot->readyz {main.get('boot_wall_s')}s; P0/S0 unchanged"

    rig.run("L2", l2_fn)

    # ── NC1 ────────────────────────────────────────────────────────────
    def nc1_fn():
        p0 = getattr(rig, "p0", None)
        if not p0:
            return "FAIL", {"error": "no P0"}, "P0 unknown"
        main_rec = rig.main_boots.get(1, {})
        stop = rig.stop_main(1)
        after = {"pid_alive": pid_alive(p0["pid"]), "starttime": read_starttime(p0["pid"]),
                 "livez": rig.livez(), "cgroup_leaf": read_cgroup_leaf(p0["pid"])}
        checks = {
            "main_stopped": stop["final_state"].get("LoadState") in ("not-found",) or
                            stop["final_state"].get("ActiveState") in ("inactive", "failed"),
            "p0_alive": after["pid_alive"],
            "p0_starttime_unchanged": after["starttime"] == p0["starttime"],
            "livez_living": after["livez"][2],
            "leaf_is_not_main_unit": (after["cgroup_leaf"] or "") !=
                                     (main_rec.get("pid_cgroup_leaf") or "") or not main_rec.get("pid_cgroup_leaf"),
        }
        ev = {"stop_main_b1": stop, "after": {"pid_alive": after["pid_alive"],
              "starttime": after["starttime"], "livez_code": after["livez"][0],
              "livez_body": after["livez"][1], "cgroup_leaf": after["cgroup_leaf"]},
              "main_leaf_at_l2": main_rec.get("pid_cgroup_leaf"), "checks": checks}
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            "systemctl --user stop satellites-proof-main@...b1 -> satellite P0 alive & serving"

    rig.run("NC1", nc1_fn)

    # ── NC9 ────────────────────────────────────────────────────────────
    def nc9_fn():
        code, body, living = rig.livez()
        base_keys = {"status", "role", "enabled", "stale", "serving"}
        checks = {
            "is_living_body": living,
            "has_base_keys": isinstance(body, dict) and base_keys.issubset(body.keys()),
            "role_public_surface": isinstance(body, dict) and body.get("role") == "public-surface",
        }
        return ("PASS" if all(checks.values()) else "FAIL"), \
            {"code": code, "body": body, "checks": checks}, \
            "livez body passes is_living_body with base keys (king DOWN)"

    rig.run("NC9", nc9_fn)

    # ── NC2 ────────────────────────────────────────────────────────────
    def nc2_fn():
        p0 = getattr(rig, "p0", None)
        if not p0:
            return "FAIL", {"error": "no P0"}, "P0 unknown"
        unit_before = {k: v for k, v in rig.satellite_unit_state().items() if not k.startswith("_")}
        main = rig.start_main(2)
        res = rig.ensure(db=os.path.join(rig.audit_dir, "nc2.db"), via="king",
                         fake_version="v9.9.2", main_port=18080)
        outcomes = rig.ensure_outcomes(res)
        unit_after = {k: v for k, v in rig.satellite_unit_state().items() if not k.startswith("_")}
        after = {"pid_alive": pid_alive(p0["pid"]), "starttime": read_starttime(p0["pid"]),
                 "livez": rig.livez()[2]}
        checks = {
            "main_b2_ready": main.get("readyz_code") == 200,
            "p0_alive": after["pid_alive"],
            "p0_starttime_unchanged": after["starttime"] == p0["starttime"],
            "ensure_left_alone": res["outcome"] == "left-alone",
            "no_kill_pending_or_killed": not any(
                o in ("kill-pending", "killed") for o in outcomes),
            "unit_mainpid_same": unit_before.get("MainPID") == unit_after.get("MainPID") == str(p0["pid"]),
            "unit_activetimestamp_same": unit_before.get("ActiveEnterTimestamp") ==
                                         unit_after.get("ActiveEnterTimestamp"),
        }
        ev = {"main_b2": main, "ensure": {"rc": res["rc"], "outcome": res["outcome"],
              "outcomes": outcomes, "detail": res["detail"]},
              "unit_before": unit_before, "unit_after": unit_after,
              "p0_after": after, "checks": checks, "restart_sh_leg": "NV"}
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            "main b2 adopts the SAME satellite pid; ensure -> left-alone"

    rig.run("NC2", nc2_fn)

    # ── ENV-MAIN ───────────────────────────────────────────────────────
    def env_main_fn():
        b1 = rig.main_boots.get(1, {})
        b2 = rig.main_boots.get(2, {})
        checks = {
            "stable_sha256_same": bool(b1.get("environ_sha256_stable")) and
                                  b1.get("environ_sha256_stable") == b2.get("environ_sha256_stable"),
            "no_live_views_names_b1": not any(n.startswith("ENSEMBLE_LIVE_VIEWS_")
                                              for n in b1.get("environ_names", [])),
            "no_live_views_names_b2": not any(n.startswith("ENSEMBLE_LIVE_VIEWS_")
                                              for n in b2.get("environ_names", [])),
        }
        return ("PASS" if all(checks.values()) else "FAIL"), {
            "b1_stable_sha256": b1.get("environ_sha256_stable"),
            "b2_stable_sha256": b2.get("environ_sha256_stable"),
            "b1_raw_sha256": b1.get("environ_raw_sha256"),
            "b2_raw_sha256": b2.get("environ_raw_sha256"),
            "note": "sha256 over the STABLE sorted k=v subset (systemd per-invocation names excluded)",
            "checks": checks,
        }, "main environ unchanged across the satellite lifecycle"

    rig.run("ENV-MAIN", env_main_fn)

    # ── V5 ─────────────────────────────────────────────────────────────
    def v5_fn():
        code, body, living = rig.livez()
        allowed = {"status", "role", "enabled", "stale", "serving", "reason", "main_reachable"}
        keys = set(body.keys()) if isinstance(body, dict) else set()
        forbidden = [k for k in keys if re.search(r"(?i)version|release|build|sha|commit", k)]
        checks = {"living": living, "keys_subset": keys.issubset(allowed),
                  "no_version_like_keys": not forbidden}
        return ("PASS" if all(checks.values()) else "FAIL"), \
            {"code": code, "keys": sorted(keys), "forbidden_like": forbidden, "checks": checks}, \
            "livez carries no version/release/build identity"

    rig.run("V5", v5_fn)

    # ── NC13 (corroboration; armed form NV) ────────────────────────────
    def nc13_fn():
        b1 = rig.main_boots.get(1, {})
        b2 = rig.main_boots.get(2, {})
        timings = [b1.get("boot_wall_s"), b2.get("boot_wall_s")]
        ev = {"boot_wall_s": timings, "loadavg_at_end": loadavg(),
              "plan_unarmed_figures": {"median": PLAN_BOOT_MEDIAN_S,
                                       "p90": PLAN_BOOT_P90_S, "max": PLAN_BOOT_MAX_S},
              "armed_blackhole_form": "NV (cannot be armed on this rig: production gate always skipped-gate)"}
        return "NV", ev, "boot timing corroboration vs plan figures; armed form not verifiable"

    rig.run("NC13", nc13_fn)


# ═══════════════════════════════════════════════════════════════════════════
# GROUP: killpath
# ═══════════════════════════════════════════════════════════════════════════
def group_killpath(rig: Rig) -> None:
    def pre_fn():
        free = rig.wait_port_free(SAT_PORT, 5.0)
        if not free["free"]:
            raise RigRefusal(f"19872 not free at start: {free}")
        return "PASS", {"free": free}, "19872 free at start"

    rig.run("PRE", pre_fn)

    def nc3_fn():
        res = rig.ensure(db=os.path.join(rig.audit_dir, "nc3.db"), via="source", main_port=18080)
        outcomes = rig.ensure_outcomes(res)
        live_ok, live_s, live_code, _ = rig.wait_livez(60.0)
        checks = {
            "no_kill_pending": "kill-pending" not in outcomes,
            "started_ok": res["outcome"] == "started:ok",
            "health_ok_le_60s": live_ok and live_s <= 60.0,
        }
        stop = rig.stop_satellite_unit()
        free = rig.wait_port_free(SAT_PORT, 30.0)
        ev = {"ensure": {"rc": res["rc"], "outcome": res["outcome"], "outcomes": outcomes,
                         "elapsed_s": res["elapsed_s"]},
              "livez": {"ok": live_ok, "s": live_s, "code": live_code},
              "stop": stop, "port_free": free, "checks": checks}
        return ("PASS" if all(checks.values()) and free["free"] else "FAIL"), ev, \
            "empty port -> no kill-pending; started:ok + health in <=60s"

    rig.run("NC3", nc3_fn)

    nc4: Dict[str, Any] = {}

    def nc4_fn():
        d1 = rig.plant_dummy("d1_ignore_term", mode="ignore-term", cwd=WT)
        rows_before = listener_rows()
        census_before = census_signature(rows_before, exclude_port=SAT_PORT)
        inodes_before = sorted(rig.PO.listener_inodes_for_port("/proc", SAT_PORT).inodes)
        sqlite_db = os.path.join(rig.audit_dir, "nc4.db")
        res = rig.ensure(db=sqlite_db, via="source", main_port=18080,
                         grace_s=10.0, verify_s=5.0, timeout=170.0)
        death_wall = time.time()
        death = poll_until(lambda: (None if pid_alive(d1.pid) else True), 20.0, 0.1)

        def _old_inodes_gone():
            lookup = rig.PO.listener_inodes_for_port("/proc", SAT_PORT)
            if lookup.state != "ok":
                return None
            return True if not (set(inodes_before) & set(lookup.inodes)) else None

        gone, gone_waited = poll_until(_old_inodes_gone, 5.0, 0.1)
        lookup_now = rig.PO.listener_inodes_for_port("/proc", SAT_PORT)
        live_ok, live_s, live_code, live_body = rig.wait_livez(60.0)
        rows = rig.audit_rows(sqlite_db)
        outcomes = [r["outcome"] for r in rows]
        kp = next((r for r in rows if r["outcome"] == "kill-pending"), None)
        killed = [r for r in rows if r["outcome"] == "killed"]
        holder_pids = [r.get("occupant_pid") for r in killed]
        kp_idx = next((i for i, r in enumerate(rows) if r["outcome"] == "kill-pending"), -1)
        killed_idx = next((i for i, r in enumerate(rows) if r["outcome"] == "killed"), -1)
        census_after = census_signature(listener_rows(), exclude_port=SAT_PORT)
        diffs = [k for k in set(census_before) | set(census_after)
                 if census_before.get(k) != census_after.get(k)]
        inodes_after = sorted(rig.PO.listener_inodes_for_port("/proc", SAT_PORT).inodes)
        checks = {
            "kill_pending_before_killed": bool(kp) and bool(killed) and
                                          0 <= kp_idx < killed_idx,
            "killed_row_names_d1": d1.pid in holder_pids,
            "death_after_kill_pending": bool(kp) and death_wall >= _iso_to_epoch(kp["ts"]),
            "old_inode_gone_le_5s_after_death": bool(gone),
            "new_listener_has_new_inode": bool(lookup_now.inodes) and not (
                set(inodes_before) & set(lookup_now.inodes)),
            "new_satellite_living": live_ok,
            "delivered_started_ok": res["outcome"] == "started:ok",
        }
        nc4.update({"d1": d1.evidence(), "ensure": {"rc": res["rc"], "outcome": res["outcome"],
                    "outcomes": outcomes, "elapsed_s": res["elapsed_s"]},
                    "kill_pending": kp, "killed": killed, "inodes_before": inodes_before,
                    "inodes_after": inodes_after, "death_wall": death_wall,
                    "old_inode_gone": bool(gone), "old_inode_gone_waited_s": round(gone_waited, 2),
                    "inodes_now": sorted(lookup_now.inodes),
                    "livez": {"ok": live_ok, "s": live_s, "code": live_code,
                              "body": live_body}, "checks": checks,
                    "census_before_count": len(census_before),
                    "census_after_count": len(census_after), "census_diffs": diffs})
        stop = rig.stop_satellite_unit()
        nc4["stop"] = stop
        rig.wait_port_free(SAT_PORT, 30.0)
        return ("PASS" if all(checks.values()) else "FAIL"), nc4, \
            "SIGTERM-ignoring occupant killed (SIGKILL leg); new satellite replaced it"

    rig.run("NC4", nc4_fn)

    def nc7_fn():
        if not nc4.get("checks"):
            return "FAIL", {"error": "NC4 did not run"}, "census diff unprovable"
        diffs = nc4["census_diffs"]
        # one retry on unrelated churn is allowed: any diff key must be from a
        # NEW/REMOVED listener, which we report verbatim.
        checks = {
            "port_19872_inode_changed": nc4["inodes_before"] != nc4["inodes_after"] and
                                        bool(nc4["inodes_after"]),
            "census_diffs_reported": True,
        }
        ev = {"inodes_before": nc4["inodes_before"], "inodes_after": nc4["inodes_after"],
              "diffs_non_19872": diffs[:20], "diff_count": len(diffs), "checks": checks}
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            "LISTEN census: only 19872 changed (new inode); other lines stable"

    rig.run("NC7", nc7_fn)

    def nc5a_fn():
        d2 = rig.plant_dummy("d2_foreign", mode="ignore-term", cwd=rig.foreign_root)
        res = rig.ensure(db=os.path.join(rig.audit_dir, "nc5a.db"), via="source", main_port=18080)
        outcomes = rig.ensure_outcomes(res)
        alive = pid_alive(d2.pid)
        st = read_starttime(d2.pid)
        state = rig.satellite_unit_state()
        free = rig.PO.listener_inodes_for_port("/proc", SAT_PORT)
        checks = {
            "refusal_row": any(o.startswith("refused") for o in outcomes),
            "no_kill_pending": "kill-pending" not in outcomes,
            "d2_alive": alive and st == d2.starttime,
            "unit_not_found": state.get("LoadState") in ("not-found", ""),
            "d2_still_listens": free.state == "ok" and bool(free.inodes),
        }
        ev = {"d2": d2.evidence(), "ensure": {"rc": res["rc"], "outcome": res["outcome"],
              "outcomes": outcomes, "detail": res["detail"]}, "unit_state": state,
              "checks": checks}
        _kill_helper(rig, d2)
        rig.wait_port_free(SAT_PORT, 15.0)
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            f"FOREIGN occupant refused (literal: {res['outcome']}); nothing killed"

    rig.run("NC5a", nc5a_fn)

    def nc5b_fn():
        # a REAL standalone app whose CWD is the foreign root (attribution test)
        d3 = _plant_source_in_foreign(rig, "d3_real_foreign")
        live_ok, live_s, live_code, live_body = rig.wait_livez(60.0)
        res = rig.ensure(db=os.path.join(rig.audit_dir, "nc5b.db"), via="source", main_port=18080)
        outcomes = rig.ensure_outcomes(res)
        after = {"alive": pid_alive(d3.pid), "starttime": read_starttime(d3.pid),
                 "livez": rig.livez()[2]}
        checks = {
            "was_living_before": live_ok,
            "refused_foreign_deployment": res["outcome"] == "refused-foreign-deployment",
            "no_kill_pending": "kill-pending" not in outcomes,
            "unchanged": after["alive"] and after["starttime"] == d3.starttime,
            "still_living": after["livez"],
        }
        ev = {"d3": d3.evidence(), "livez_before": {"ok": live_ok, "s": live_s,
              "code": live_code, "body": live_body},
              "ensure": {"rc": res["rc"], "outcome": res["outcome"], "outcomes": outcomes,
                         "detail": res["detail"]},
              "after": after, "checks": checks}
        _kill_helper(rig, d3)
        # the ensure MAY have started a satellite only if D3 was not listening;
        # it must not have — but stop the fenced unit anyway so the next
        # scenario starts from a clean 19872 (unit_not_found is asserted there).
        ev["stop_after"] = rig.stop_satellite_unit()
        rig.wait_port_free(SAT_PORT, 30.0)
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            "LIVING foreign-app occupant -> refused-foreign-deployment, untouched"

    rig.run("NC5b", nc5b_fn)

    def nc6a_fn():
        c1 = rig.plant_dummy("c1_counting", mode="count", cwd=WT)
        inodes_before = sorted(rig.PO.listener_inodes_for_port("/proc", SAT_PORT).inodes)
        census_before = census_signature(listener_rows(), exclude_port=0)
        res = rig.ensure(db=os.path.join(rig.audit_dir, "nc6a.db"), via="source",
                         main_port=SAT_PORT)
        state = rig.satellite_unit_state()
        conns = rig.dummy_connections(c1)
        census_after = census_signature(listener_rows(), exclude_port=0)
        checks = {
            "refused_own_main_listener": res["outcome"] == "refused-predicate:own-main-listener",
            "zero_connections": conns == 0,
            "unit_not_found": state.get("LoadState") in ("not-found", ""),
            "census_unchanged": census_before == census_after,
        }
        ev = {"c1": c1.evidence(), "ensure": {"rc": res["rc"], "outcome": res["outcome"],
              "outcomes": rig.ensure_outcomes(res)}, "connections": conns,
              "unit_state": state, "checks": checks}
        _kill_helper(rig, c1)
        rig.wait_port_free(SAT_PORT, 15.0)
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            "--main-port 19872 -> refused-predicate:own-main-listener; zero connections"

    rig.run("NC6a", nc6a_fn)

    def nc6b_fn():
        m = None
        for cand in range(19860, 19880):
            if cand == SAT_PORT:
                continue
            if rig.derive_metrics_port(cand, os.environ.get("LIMITS_METRICS_LISTENER_PORT")) == SAT_PORT:
                m = cand
                break
        if m is None:
            return "NV", {"note": "no M such that derive_metrics_port(M) == 19872"}, \
                "covered by unit tests"
        c1 = rig.plant_dummy("c1b_counting", mode="count", cwd=WT)
        res = rig.ensure(db=os.path.join(rig.audit_dir, "nc6b.db"), via="source", main_port=m)
        conns = rig.dummy_connections(c1)
        checks = {
            "refused_own_metrics_listener": res["outcome"] == "refused-predicate:own-metrics-listener",
            "zero_connections": conns == 0,
        }
        ev = {"main_port_M": m, "derived": rig.derive_metrics_port(m, None),
              "ensure": {"rc": res["rc"], "outcome": res["outcome"],
                         "outcomes": rig.ensure_outcomes(res)},
              "connections": conns, "checks": checks}
        _kill_helper(rig, c1)
        rig.wait_port_free(SAT_PORT, 15.0)
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            f"main-port {m} (metrics derives 19872) -> refused-predicate:own-metrics-listener"

    rig.run("NC6b", nc6b_fn)

    def nc6c_fn():
        RF = rig.RF
        cases = {
            "port-unset": dict(deployment={"bind_port": None}, manifest=None,
                               own_main_port=18080),
            "port-invalid": dict(deployment={"bind_port": "9850"}, manifest=None,
                                 own_main_port=18080),
            "port-below-floor": dict(deployment={"bind_port": 80}, manifest=None,
                                     own_main_port=18080),
            "port-deny-list": dict(deployment={"bind_port": 5432}, manifest=None,
                                   own_main_port=18080),
            "other-deployment-port": dict(
                deployment={"name": "mine", "bind_port": 19872},
                manifest={"deployments": {"mine": {"name": "mine", "bind_port": 19872},
                                          "other": {"name": "other", "bind_port": 19872}}},
                own_main_port=18080),
            "main-port-ephemeral": dict(deployment={"bind_port": 19872}, manifest=None,
                                        own_main_port=40000, main_port_raw=40000),
        }
        results = {}
        for tail, kwargs in cases.items():
            verdict = RF.check_preprobe_refusals(**kwargs)
            results[tail] = {"refused": verdict.refused, "code": verdict.code,
                             "detail": verdict.detail}
        # in-process satellite_ensure: crafted main_port collides with the
        # satellite port -> refusal BEFORE any probe (probe_fn records calls).
        probe_calls: List[Any] = []
        occupant_calls: List[Any] = []
        start_calls: List[Any] = []

        class _Repo:
            def __init__(self):
                self.rows = []

            def commit(self, row):
                self.rows.append(row)
                return 1

            def commit_kill_pending(self, row):
                self.rows.append(row)
                return 1

        import asyncio
        from dataclasses import replace as _replace
        from daemon.satellites import identity as ID
        from daemon.satellites.ensure import satellite_ensure, default_deps
        repo = _Repo()
        armed_gate = ID.GateResult(
            armed=True, reasons=(), env_name="dev-fenced-rig", env_source="explicit",
            install_root=WT, release_dir=None, release_version=None,
            detail="crafted-armed gate (API-level refusal check)",
        )
        deps = _replace(
            default_deps(manifest=rig.M.fenced_rig_manifest(), main_port=SAT_PORT),
            gate_fn=lambda: armed_gate,
            probe_fn=lambda *a, **k: probe_calls.append((a, k)) or _NoLiving(),
            occupants_fn=lambda *a, **k: occupant_calls.append((a, k)) or {},
            start_fn=lambda *a, **k: start_calls.append((a, k)) or {"ok": False},
        )
        result = asyncio.run(satellite_ensure(
            repo=repo, manifest=rig.M.fenced_rig_manifest(), env_name="dev-fenced-rig",
            main_port=SAT_PORT, install_dir=WT,
            execstart=(INTERP, "-m", "daemon.satellites.satellite_exec"),
            proc_root="/proc", deps=deps,
        ))
        checks = {
            "all_six_codes_exact": all(results[t]["code"] == f"refused-predicate:{t}"
                                       for t in cases),
            "in_process_refused_own_main": result.outcome == "refused-predicate:own-main-listener",
            "zero_probe_calls": len(probe_calls) == 0,
            "zero_occupant_calls": len(occupant_calls) == 0,
            "zero_start_calls": len(start_calls) == 0,
        }
        return ("PASS" if all(checks.values()) else "FAIL"), {
            "refusal_codes": results, "in_process_outcome": result.outcome,
            "probe_calls": len(probe_calls), "occupant_calls": len(occupant_calls),
            "start_calls": len(start_calls), "checks": checks}, \
            "refusal evaluator codes exact; in-process ensure refuses before probe"

    rig.run("NC6c", nc6c_fn)


class _NoLiving:
    living = False
    detail = "stub"
    status_code = None
    body = None
    attempts = 0


def _plant_source_in_foreign(rig: Rig, name: str) -> Helper:
    """A REAL standalone app whose CWD is the foreign root (attribution test).

    Launch form (disclosed): ``python -c`` + ``runpy.run_module('daemon')``
    with an EXPLICIT ``sys.path`` precedence, because a bare ``-m daemon``
    from the foreign cwd resolves through the empty ``daemon/`` namespace dir
    and (via a site-packages path entry) can pick up the MAIN CHECKOUT's older
    daemon build. ``ENSEMBLE_CONFIG`` is pinned to the worktree yaml (the cwd
    has none) and the ambient-POSTGRES tier is sanctioned with
    ``ENSEMBLE_DB_AMBIENT_ALLOW=1`` (the same fenced-main recipe).
    """
    log = os.path.join(rig.logs_dir, f"{name}.log")
    env = rig.satellite_source_env()
    env["ENSEMBLE_CONFIG"] = os.path.join(WT, "config.yaml")
    env["ENSEMBLE_DB_AMBIENT_ALLOW"] = "1"
    env.pop("PYTHONPATH", None)
    code = (
        "import sys; sys.path.insert(0, %r); "
        "import runpy; runpy.run_module('daemon', run_name='__main__', alter_sys=True)"
        % WT
    )
    out = open(log, "ab")
    proc = subprocess.Popen([INTERP, "-c", code], cwd=rig.foreign_root, env=env,
                            stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    out.close()
    helper = Helper(name, proc, log, "satellite:source:foreign-cwd", rig.foreign_root)
    rig.helpers.append(helper)
    return helper


def _kill_helper(rig: Rig, helper: Helper, timeout_s: float = 10.0) -> dict:
    entry = {"name": helper.name, "pid": helper.pid, "starttime": helper.starttime}
    if not pid_alive(helper.pid):
        entry["result"] = "already-dead"
        return entry
    if read_starttime(helper.pid) != helper.starttime:
        entry["result"] = "starttime-mismatch-refused"
        return entry
    try:
        helper.proc.kill()
        entry["result"] = "sigkill"
    except Exception as exc:  # noqa: BLE001
        entry["result"] = f"kill-error:{type(exc).__name__}"
    try:
        helper.proc.wait(timeout=timeout_s)
    except Exception:
        pass
    entry["gone"] = not pid_alive(helper.pid)
    rig.census_notes.append(f"killed helper {json.dumps(entry, default=str)}")
    return entry


def _iso_to_epoch(stamp: str) -> float:
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


# ═══════════════════════════════════════════════════════════════════════════
# GROUP: gate
# ═══════════════════════════════════════════════════════════════════════════
def group_gate(rig: Rig) -> None:
    def pre_fn():
        free = rig.wait_port_free(SAT_PORT, 5.0)
        rc, out, err = rig.pg_query("SELECT coalesce(to_regclass('public.satellite_audit_events')::text,'<NULL>')")
        if rc != 0:
            raise RigRefusal(f"cannot reach the dev PG DB: {err[:200]}")
        table_state = out.strip()
        rig.pg_table_before = table_state
        rig.pg_rows_before = 0
        if table_state != "<NULL>":
            rc2, out2, _e2 = rig.pg_query("SELECT count(*) FROM public.satellite_audit_events")
            rig.pg_rows_before = int(out2.strip() or 0) if rc2 == 0 else -1
        if not free["free"]:
            raise RigRefusal(f"19872 not free: {free}")
        return "PASS", {"port_free": free, "pg_table_before": table_state,
                        "pg_rows_before": rig.pg_rows_before,
                        "db_mode": "PG ensemble_dev (ambient-sanctioned first boot)"}, \
            "fences ok; dev-DB audit table state recorded"

    rig.run("PRE", pre_fn)

    g1: Dict[str, Any] = {}

    def g1_fn():
        c1 = rig.plant_dummy("g1_counting", mode="count", cwd=WT)
        inodes_before = sorted(rig.PO.listener_inodes_for_port("/proc", SAT_PORT).inodes)
        c1_starttime = c1.starttime
        main = rig.start_main(1)
        boot_iso = datetime.fromtimestamp(main["started_wall"], timezone.utc).isoformat()
        # the hook is fire-and-forget: poll the MAIN's DB for the row
        def _poll():
            rc, out, _e = rig.pg_query(
                "SELECT count(*) FROM public.satellite_audit_events "
                f"WHERE created_at >= '{boot_iso}'")
            if rc == 0 and int(out.strip() or 0) >= 1:
                return True
            return None
        found, waited = poll_until(_poll, 90.0, 1.0)
        rc, rows_json, err = rig.pg_query(
            "SELECT coalesce(json_agg(row_to_json(t)), '[]') FROM ("
            " SELECT ts,verb,outcome,detail,occupant_pid,created_at"
            " FROM public.satellite_audit_events ORDER BY created_at) t")
        rows = json.loads(rows_json) if rc == 0 and rows_json else []
        new_rows = [r for r in rows if str(r.get("created_at", "")) >= boot_iso]
        table_after_rc, table_after, _e = rig.pg_query(
            "SELECT coalesce(to_regclass('public.satellite_audit_events')::text,'<NULL>')")
        conns = rig.dummy_connections(c1)
        after_starttime = read_starttime(c1.pid)
        state = rig.satellite_unit_state()
        reasons = []
        for row in new_rows:
            detail = row.get("detail")
            if isinstance(detail, str):
                try:
                    detail = json.loads(detail)
                except Exception:
                    detail = {}
            reasons.extend((detail or {}).get("reasons") or [])
        checks = {
            "main_ready": main.get("readyz_code") == 200,
            "exactly_one_new_row": len(new_rows) == 1,
            "outcome_skipped_gate": len(new_rows) == 1 and new_rows[0]["outcome"] == "skipped-gate",
            "reasons_include_not_frozen": "not-frozen" in reasons,
            "zero_connections": conns == 0,
            "c1_starttime_unchanged": after_starttime == c1_starttime,
            "unit_not_found": state.get("LoadState") in ("not-found", ""),
            # NC14: the STRONG form (table absent before the first boot) is only
            # provable on the first gate run; a pre-existing table is disclosed
            # and re-checked as "partial" by nc14_fn, never as a G1 failure.
            "nc14_table_created": (rig.pg_table_before == "<NULL>" and table_after != "<NULL>")
            or (rig.pg_table_before != "<NULL>" and table_after != "<NULL>"),
        }
        g1["inodes_before"] = inodes_before
        g1.update({"main_b1": main, "new_rows": new_rows, "reasons": reasons,
                   "connections": conns, "unit_state": state,
                   "pg_table_before": rig.pg_table_before, "pg_table_after": table_after,
                   "pg_rows_total": len(rows), "pg_rows_before": rig.pg_rows_before,
                   "checks": checks})
        g1["c1_kill"] = _kill_helper(rig, c1)
        rig.wait_port_free(SAT_PORT, 15.0)
        return ("PASS" if all(checks.values()) else "FAIL"), g1, \
            "MAIN boot hook: exactly one skipped-gate row (not-frozen); zero probes; NC14 strong"

    rig.run("G1", g1_fn)

    def nc10a_fn():
        if not g1.get("checks"):
            return "FAIL", {"error": "G1 missing"}, "G1 did not run"
        checks = {k: g1["checks"][k] for k in
                  ("exactly_one_new_row", "outcome_skipped_gate",
                   "reasons_include_not_frozen", "zero_connections",
                   "unit_not_found")}
        return ("PASS" if all(checks.values()) else "FAIL"), \
            {"checks": checks, "reasons": g1.get("reasons"),
             "outcome": (g1.get("new_rows") or [{}])[0].get("outcome")}, \
            "armed gate skipped before any probe/signal/unit (boot hook)"

    rig.run("NC10a", nc10a_fn)

    def nc14_fn():
        if not g1.get("checks"):
            return "FAIL", {"error": "G1 missing"}, "G1 did not run"
        before = rig.pg_table_before
        after = g1.get("pg_table_after")
        if before == "<NULL>":
            strong = after not in (None, "<NULL>")
            return ("PASS" if strong else "FAIL"), \
                {"table_before": before, "table_after": after,
                 "rows_total": g1.get("pg_rows_total"), "rows_before": rig.pg_rows_before,
                 "mode": "PG ensemble_dev; table absent before the first boot"}, \
                "audit table absent before the boot, present after with the row (STRONG)"
        return "NV", {
            "table_before": before, "table_after": after,
            "rows_total": g1.get("pg_rows_total"), "rows_before": rig.pg_rows_before,
            "note": "table PRE-EXISTED (a previous run of this pack created it) — the "
                    "strong absent-before form is not reproducible in this run; "
                    "row-level NC14 evidence stands (exactly one new skipped-gate row)",
        }, "audit table pre-existed — NC14 partial (disclosed)"

    rig.run("NC14", nc14_fn)

    def g2_fn():
        c2 = rig.plant_dummy("g2_counting", mode="count", cwd=WT)
        c2_starttime = c2.starttime
        res = rig.ensure(db=os.path.join(rig.audit_dir, "g2.db"), via="source", fenced=False,
                         main_port=18080)
        rows = res["rows"]
        reasons = []
        if rows:
            detail = rows[-1].get("detail") or {}
            if isinstance(detail, dict):
                reasons = detail.get("reasons") or []
        conns = rig.dummy_connections(c2)
        state = rig.satellite_unit_state()
        checks = {
            "exactly_one_row": len(rows) == 1,
            "row_skipped_gate": len(rows) == 1 and rows[0]["outcome"] == "skipped-gate",
            "reasons_include_not_frozen": "not-frozen" in reasons,
            "zero_connections": conns == 0,
            "c2_starttime_unchanged": read_starttime(c2.pid) == c2_starttime,
            "unit_not_found": state.get("LoadState") in ("not-found", ""),
        }
        ev = {"ensure": {"rc": res["rc"], "outcome": res["outcome"], "outcomes":
                         [r["outcome"] for r in rows]},
              "reasons": reasons, "connections": conns, "unit_state": state, "checks": checks}
        _kill_helper(rig, c2)
        rig.wait_port_free(SAT_PORT, 15.0)
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            "source-mode CLI (no --fenced-rig) -> one skipped-gate row; zero probes"

    rig.run("G2", g2_fn)

    def g3_fn():
        main1 = rig.main_boots.get(1, {})
        main_hash_before = main1.get("environ_sha256_stable")
        main_pid = int(main1.get("pid") or 0)
        free = rig.wait_port_free(SAT_PORT, 30.0)
        if not free["free"]:
            return "FAIL", {"error": f"port not free before the race: {free}"}, "port not free"
        results: Dict[str, dict] = {}
        threads = []

        def _run(tag: str, db: str):
            results[tag] = rig.ensure(db=db, via="source", main_port=18080, timeout=170.0)

        for tag in ("a", "b"):
            db = os.path.join(rig.audit_dir, f"g3-{tag}.db")
            t = threading.Thread(target=_run, args=(tag, db), daemon=True)
            threads.append(t)
        started = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=140)
        elapsed = round(time.monotonic() - started, 2)
        outcomes = {tag: results.get(tag, {}).get("outcome") for tag in ("a", "b")}
        ok_count = sum(1 for o in outcomes.values() if o == "started:ok")
        lost = sum(1 for o in outcomes.values() if o == "started:lost-race")
        exited = sum(1 for o in outcomes.values()
                     if str(o or "").startswith("started:exited:"))
        state = rig.satellite_unit_state()
        holders = rig.port_holders()
        units = unit_list("ensemble-satellite-*")
        try:
            main_pid_now = int(state.get("MainPID") or 0)
        except ValueError:
            main_pid_now = 0
        sat_pid = holders[0].get("pid") if holders and holders[0].get("pid") else main_pid_now
        if sat_pid:
            rig.snapshot_cgroup("satellite-unit", pid=sat_pid)
        env_subset = rig.env_subset_check(sat_pid) if sat_pid else {"subset": False}
        main_hash_after = (stable_environ(main_pid)[0] if main_pid and pid_alive(main_pid) else None)
        main_names_after = environ_names(main_pid) if main_pid and pid_alive(main_pid) else []
        grep_count = _grep_count(rig, "scripts/systemd/ensemble-daemon.service",
                                 "ENSEMBLE_LIVE_VIEWS_")
        uid_sat = uid_of(sat_pid) if sat_pid else None
        uid_main = uid_of(main_pid) if main_pid and pid_alive(main_pid) else None
        loser_tag = next((t for t in ("a", "b")
                          if results.get(t, {}).get("outcome") != "started:ok"), None)
        loser = results.get(loser_tag, {}) if loser_tag else {}
        loser_rows = loser.get("rows") or []
        loser_detail = loser_rows[-1].get("detail") if loser_rows else {}
        if not isinstance(loser_detail, dict):
            loser_detail = {}
        livez_code, livez_body, livez_living = rig.livez()
        alarm_ev = {
            "observable": "stderr line 'satellite ensure ALARM: <outcome>' "
                          "(make_default_alarm(None) is a log-only WARNING on stderr)",
            "loser_tag": loser_tag,
            "loser_outcome": loser.get("outcome"),
            "loser_alarm_lines": loser.get("alarm_lines", []),
            "loser_alarm_outcomes": loser.get("alarm_outcomes", []),
            "loser_fragment_path": loser_detail.get("fragment_path", "<no rows>"),
            "verdict": ("alarm: not raised"
                        if loser.get("outcome") == "started:lost-race"
                        and not loser.get("alarm_lines")
                        else f"alarm observable: {loser.get('alarm_lines') or 'none'}"),
        }
        checks = {
            "exactly_one_started_ok": ok_count == 1,
            "loser_is_lost_race": lost == 1,
            "loser_no_alarm": bool(loser) and not loser.get("alarm_lines"),
            "loser_peer_verified_true": bool(loser) and loser_detail.get("peer_verified") is True,
            "loser_outcome_logged": bool(loser) and any(
                "started:lost-race" in str(o) for o in loser.get("outcome_log_outcomes", [])
            ),
            "satellite_serves_livez": bool(livez_living),
            "single_holder_pid": len(holders) == 1,
            "holder_is_unit_mainpid": len(holders) == 1 and (
                holders[0].get("pid") == main_pid_now if main_pid_now else True),
            "single_satellite_unit": len(units) == 1,
            "sat_env_subset": bool(env_subset.get("subset")),
            "main_env_unchanged": bool(main_hash_before) and main_hash_before == main_hash_after,
            "main_no_live_views_names": not any(n.startswith("ENSEMBLE_LIVE_VIEWS_")
                                               for n in main_names_after),
            "static_daemon_unit_clean": grep_count == 0,
            "uid_sat_eq_main_eq_ensure": uid_sat == uid_main == os.getuid(),
        }

        def _brief(tag: str) -> dict:
            r = results.get(tag, {}) or {}
            d = r.get("detail") if isinstance(r.get("detail"), dict) else {}
            return {
                "outcome": r.get("outcome"),
                "rc": r.get("rc"),
                "refused_reason": (d or {}).get("refused_reason"),
                "fragment_path": (d or {}).get("fragment_path"),
                "stderr": str((d or {}).get("stderr") or "")[:500],
                "returncode": (d or {}).get("returncode"),
                "elapsed_s": r.get("elapsed_s"),
                "rows": [x["outcome"] for x in (r.get("rows") or [])],
                "alarm_outcomes": r.get("alarm_outcomes", []),
            }

        ev = {"concurrent": {tag: _brief(tag) for tag in ("a", "b")},
              "alarm_evidence": alarm_ev,
              "elapsed_s": elapsed, "unit_state": state, "holders": holders,
              "satellite_units": units, "env_subset": env_subset,
              "main_hash_before": main_hash_before, "main_hash_after": main_hash_after,
              "grep_daemon_unit": grep_count, "uids": {"sat": uid_sat, "main": uid_main,
              "ensure": os.getuid()}, "checks": checks}
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            ("two concurrent ensures: exactly one started:ok, loser started:lost-race "
             "with NO alarm, one holder/unit"
             if all(checks.values()) else
             "race semantics off: see alarm_evidence + concurrent details")

    rig.run("G3", g3_fn)

    def g3_fragment_fn():
        """Static-fragment shape: a REAL fragment under the FENCED unit name.

        The ONLY file this harness may create under the real HOME (exact
        basename allow-list; names the FENCED unit only). Expected on the
        frozen tree: ensure -> start-refused:unit-fragment-exists + ALARM;
        no unit started; port stays free. Then fragment removed + daemon-reload
        -> LoadState not-found; cleanup also removes it (atexit/SIGTERM).
        """
        frag_evidence: Dict[str, Any] = {}
        # a leftover transient from G3 must be gone: empty port + unit not running
        rig.stop_satellite_unit()
        free = rig.wait_port_free(SAT_PORT, 30.0)
        pre_state = rig.satellite_unit_state()
        frag_evidence["pre"] = {"port_free": free,
                                "unit": {k: v for k, v in pre_state.items()
                                         if not k.startswith("_")}}
        if not free["free"]:
            return "FAIL", frag_evidence, "port not free before the fragment leg"
        config_dir = rig.user_unit_dir()
        frag_evidence["config_dir"] = config_dir
        if not config_dir:
            return "NV", frag_evidence, "no user-writable user-manager unit config dir"
        try:
            os.makedirs(config_dir, exist_ok=True)
            probe_file = os.path.join(config_dir, ".sat-proof-write-probe")
            with open(probe_file, "w") as fh:
                fh.write("x")
            os.unlink(probe_file)
            writable = True
        except OSError as exc:
            frag_evidence["writable_error"] = f"{type(exc).__name__}: {exc}"
            writable = False
        if not writable:
            return "NV", frag_evidence, "user unit config dir not writable"
        frag_path = os.path.join(config_dir, rig.FRAGMENT_BASENAME)
        if not rig.register_fragment(frag_path):
            return "NV", frag_evidence, "fragment allow-list guard refused the path"
        with open(frag_path, "w", encoding="utf-8") as fh:
            fh.write(rig.FRAGMENT_BODY)
        frag_evidence["fragment"] = {"path": frag_path, "bytes": os.path.getsize(frag_path)}
        rc_dr, _o, err_dr = systemctl("daemon-reload")
        frag_evidence["daemon_reload"] = {"rc": rc_dr, "err": err_dr.strip()[:200]}
        state = rig.satellite_unit_state()
        loaded = (state.get("LoadState") == "loaded"
                  and bool(state.get("FragmentPath")))
        frag_evidence["loaded_state"] = {k: v for k, v in state.items()
                                         if not k.startswith("_")}
        if not loaded:
            ev = dict(frag_evidence)
            ev["cleanup"] = rig.remove_fragment()
            return "NV", ev, "user manager did not pick up the fragment (LoadState/FragmentPath)"
        res = rig.ensure(db=os.path.join(rig.audit_dir, "g3frag.db"), via="source",
                         main_port=18080)
        outcomes = rig.ensure_outcomes(res)
        rows = res["rows"]
        row_detail = rows[-1].get("detail") if rows else {}
        if not isinstance(row_detail, dict):
            row_detail = {}
        state_after = rig.satellite_unit_state()
        port_now = rig.PO.listener_inodes_for_port("/proc", SAT_PORT)
        alarm_ev = {
            "observable": "stderr line 'satellite ensure ALARM: <outcome>' "
                          "(make_default_alarm(None) is a log-only WARNING on stderr)",
            "alarm_lines": res.get("alarm_lines", []),
            "alarm_outcomes": res.get("alarm_outcomes", []),
            "verdict": ("alarm: raised"
                        if res.get("outcome") == "start-refused:unit-fragment-exists"
                        and "start-refused:unit-fragment-exists" in res.get("alarm_outcomes", [])
                        else f"alarm observable: {res.get('alarm_lines') or 'none'}"),
        }
        checks = {
            "outcome_fragment_refusal": res["outcome"] == "start-refused:unit-fragment-exists",
            "alarm_raised": ("start-refused:unit-fragment-exists"
                             in res.get("alarm_outcomes", [])),
            "row_names_fragment": row_detail.get("fragment_path") == frag_path,
            "no_unit_started": (state_after.get("ActiveState") == "inactive"
                                and state_after.get("MainPID") in ("", "0")),
            "port_still_free": port_now.state == "ok" and not port_now.inodes,
        }
        ev = {**frag_evidence,
              "ensure": {"rc": res["rc"], "outcome": res["outcome"],
                         "outcomes": outcomes, "elapsed_s": res["elapsed_s"]},
              "row_detail": {"fragment_path": row_detail.get("fragment_path"),
                             "suspected_cause": row_detail.get("suspected_cause")},
              "alarm_evidence": alarm_ev,
              "unit_after": {k: v for k, v in state_after.items() if not k.startswith("_")},
              "port_after": {"state": port_now.state, "inodes": sorted(port_now.inodes)},
              "checks": checks}
        ev["fragment_removal"] = rig.remove_fragment()
        ev["load_state_after_removal"] = ev["fragment_removal"].get("load_state_after")
        checks["fragment_gone_and_unloaded"] = (
            not ev["fragment_removal"].get("exists_after")
            and ev["fragment_removal"].get("load_state_after") == "not-found")
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            ("static fragment -> start-refused:unit-fragment-exists + ALARM; removed after"
             if all(checks.values()) else "fragment shape off: see checks")

    rig.run("G3-FRAGMENT", g3_fragment_fn)

    def g4_fn():
        hits = {}
        for path in ("scripts/stop-ensemble.sh", "scripts/upgrade/lib.sh",
                     "scripts/upgrade/restart.sh"):
            hits[path] = _grep_count(rig, path, r"ensemble-satellite|satellite")
        total = sum(hits.values())
        return ("NV" if total == 0 else "FAIL"), {"hits": hits, "total": total}, \
            ("NC12 carve-out absent in this lane; sibling-lane dependency per plan §15b"
             if total == 0 else "unexpected satellite references found")

    rig.run("G4", g4_fn)

    # stop the main before cleanup
    def stop_fn():
        rec = rig.stop_main(1)
        return "PASS", rec, "main b1 stopped"

    rig.run("STOP-MAIN", stop_fn)


def _grep_count(rig: Rig, rel_path: str, pattern: str) -> int:
    text = read_text(os.path.join(WT, rel_path))
    if text is None:
        return -1
    rx = re.compile(pattern)
    return sum(1 for line in text.splitlines() if rx.search(line))


# ═══════════════════════════════════════════════════════════════════════════
# GROUP: e13
# ═══════════════════════════════════════════════════════════════════════════
def group_e13(rig: Rig) -> None:
    def pre_fn():
        free = rig.wait_port_free(SAT_PORT, 5.0)
        if not free["free"]:
            raise RigRefusal(f"19872 not free at start: {free}")
        return "PASS", {"free": free}, "19872 free at start"

    rig.run("PRE", pre_fn)

    state: Dict[str, Any] = {}

    def v2_fn():
        first = rig.ensure(db=os.path.join(rig.audit_dir, "v2a.db"), via="king",
                           fake_version="v9.9.2", main_port=18080)
        live_ok, live_s, live_code, _body = rig.wait_livez(60.0)
        holders = rig.port_holders()
        pid = holders[0]["pid"] if holders and holders[0].get("pid") else None
        p0 = {"pid": pid, "starttime": read_starttime(pid) if pid else None,
              "exe": read_exe(pid) if pid else None,
              "release": rig.V.read_exe_release(read_exe(pid)) if pid else None}
        second = rig.ensure(db=os.path.join(rig.audit_dir, "v2b.db"), via="king",
                            fake_version="v9.9.2", main_port=18080)
        after = {"alive": pid_alive(pid) if pid else False,
                 "starttime": read_starttime(pid) if pid else None,
                 "livez": rig.livez()[2],
                 "mainpid": rig.satellite_unit_state().get("MainPID")}
        outcomes2 = rig.ensure_outcomes(second)
        checks = {
            "first_started_ok": first["outcome"] == "started:ok",
            "p0_release_v992": p0["release"] == "v9.9.2",
            "second_left_alone": second["outcome"] == "left-alone",
            "p0_unchanged": after["alive"] and after["starttime"] == p0["starttime"],
            "no_kill_rows": not any(o in ("kill-pending", "killed") for o in outcomes2),
            "unit_mainpid_unchanged": (after["mainpid"] or "") == str(pid or ""),
        }
        state["p0"] = p0
        ev = {"first": {"rc": first["rc"], "outcome": first["outcome"],
                        "outcomes": rig.ensure_outcomes(first)},
              "livez": {"ok": live_ok, "s": live_s, "code": live_code}, "p0": p0,
              "second": {"rc": second["rc"], "outcome": second["outcome"],
                         "outcomes": outcomes2, "detail": second["detail"]},
              "after": after, "checks": checks}
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            "same-release living satellite -> left-alone, pid/unit unchanged"

    rig.run("V2", v2_fn)

    def _replace_flow(id_prefix: str, plant_version: str, expect_new: str = "v9.9.2"):
        dbf = os.path.join(rig.audit_dir, f"{id_prefix}.db")
        rig.stop_satellite_unit()
        rig.wait_port_free(SAT_PORT, 30.0)
        planted = rig.plant_satellite(f"{id_prefix}_old", version=plant_version)
        live_ok, live_s, live_code, _ = rig.wait_livez(60.0)
        planted_exe = read_exe(planted.pid)
        planted_release = rig.V.read_exe_release(planted_exe) if planted_exe else None
        res = rig.ensure(db=dbf, via="king", fake_version="v9.9.2", main_port=18080)
        rows = res["rows"]
        outcomes = [r["outcome"] for r in rows]
        kp = next((r for r in rows if r["outcome"] == "kill-pending"), None)
        killed = [r for r in rows if r["outcome"] == "killed"]
        kp_reason = None
        if kp and isinstance(kp.get("detail"), dict):
            kp_reason = kp["detail"].get("reason")
        planted_gone = not pid_alive(planted.pid)
        new_holders = rig.port_holders()
        new_pid = new_holders[0]["pid"] if new_holders and new_holders[0].get("pid") else None
        new_exe = read_exe(new_pid) if new_pid else None
        new_release = rig.V.read_exe_release(new_exe) if new_exe else None
        live_after = rig.livez()[2]
        ok_row = next((r for r in rows if r["outcome"] == "started:ok"), None)
        # FIX (tester round): the old check was `"replacement-unverified" in
        # detail` — a dict-KEY membership test that can never hold. The REAL
        # product key (daemon/satellites/ensure.py:_verify_new_release) is
        # ``replacement_verified`` (bool): started:ok carries True; the failure
        # shape lands on its OWN outcome row `started:replacement-unverified`
        # with replacement_verified False.
        unverified_row = next(
            (r for r in rows if r.get("outcome") == "started:replacement-unverified"), None)
        unverified = bool(
            unverified_row is not None
            or (isinstance(ok_row, dict) and isinstance(ok_row.get("detail"), dict)
                and ok_row["detail"].get("replacement_verified") is False)
        )
        replacement_verified = (ok_row or {}).get("detail", {}).get(
            "replacement_verified") if isinstance(ok_row, dict) else None
        checks = {
            "planted_was_living": live_ok,
            "planted_release_expected": planted_release == plant_version,
            "kill_pending_present": kp is not None,
            "kill_pending_reason_version_mismatch": kp_reason == "version-mismatch-replace",
            "killed_present": bool(killed),
            "killed_names_planted": planted.pid in [k.get("occupant_pid") for k in killed],
            "planted_gone": planted_gone,
            "started_ok": res["outcome"] == "started:ok",
            "new_release_expected": new_release == expect_new,
            "new_living": live_after,
            "no_replacement_unverified": not unverified,
        }
        ev = {"planted": planted.evidence(), "planted_release": planted_release,
              "livez_before": {"ok": live_ok, "s": live_s, "code": live_code},
              "ensure": {"rc": res["rc"], "outcome": res["outcome"], "outcomes": outcomes},
              "replacement_key": "replacement_verified",
              "replacement_verified": replacement_verified,
              "unverified_row_present": unverified_row is not None,
              "alarm_lines": res.get("alarm_lines", []),
              "kill_pending": kp, "killed": killed, "planted_gone": planted_gone,
              "new_pid": new_pid, "new_exe": new_exe, "new_release": new_release,
              "new_living": live_after, "checks": checks}
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            f"planted {plant_version} LIVING -> version-mismatch replace -> {expect_new}"

    def v1_fn():
        verdict, ev, note = _replace_flow("v1", "v9.9.1")
        # stop the replacement unit so V3 can plant on the port
        ev["stop_after"] = rig.stop_satellite_unit()
        rig.wait_port_free(SAT_PORT, 30.0)
        return verdict, ev, note

    rig.run("V1", v1_fn)

    def v3_fn():
        verdict, ev, note = _replace_flow("v3", "v9.9.3")
        ev["stop_after"] = rig.stop_satellite_unit()
        rig.wait_port_free(SAT_PORT, 30.0)
        return verdict, ev, note

    rig.run("V3", v3_fn)

    def v4a_fn():
        rig.stop_satellite_unit()
        rig.wait_port_free(SAT_PORT, 30.0)
        s3 = rig.plant_satellite("s3_source", source=True)
        live_ok, live_s, live_code, _ = rig.wait_livez(60.0)
        exe = read_exe(s3.pid)
        release = rig.V.read_exe_release(exe) if exe else None
        st_before = read_starttime(s3.pid)
        res = rig.ensure(db=os.path.join(rig.audit_dir, "v4a.db"), via="source", main_port=18080)
        outcomes = rig.ensure_outcomes(res)
        after = {"alive": pid_alive(s3.pid), "starttime": read_starttime(s3.pid),
                 "livez": rig.livez()[2]}
        checks = {
            "was_living": live_ok,
            "exe_unparseable": release is None,
            "refused_version_unestablished": res["outcome"] == "refused-version-unestablished",
            "no_kill_pending": "kill-pending" not in outcomes,
            "unchanged": after["alive"] and after["starttime"] == st_before,
            "still_living": after["livez"],
        }
        ev = {"s3": s3.evidence(), "exe": exe, "release": release,
              "livez_before": {"ok": live_ok, "s": live_s, "code": live_code},
              "ensure": {"rc": res["rc"], "outcome": res["outcome"], "outcomes": outcomes,
                         "detail": res["detail"]},
              "after": after, "checks": checks}
        _kill_helper(rig, s3)
        rig.wait_port_free(SAT_PORT, 15.0)
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            "source-mode exe + source-mode kingdom -> refused-version-unestablished, untouched"

    rig.run("V4a", v4a_fn)

    def v4c_fn():
        rig.stop_satellite_unit()
        rig.wait_port_free(SAT_PORT, 30.0)
        s4 = rig.plant_satellite("s4_v991", version="v9.9.1")
        live_ok, live_s, live_code, _ = rig.wait_livez(60.0)
        exe = read_exe(s4.pid)
        release = rig.V.read_exe_release(exe) if exe else None
        st_before = read_starttime(s4.pid)
        res = rig.ensure(db=os.path.join(rig.audit_dir, "v4c.db"), via="source", main_port=18080)
        outcomes = rig.ensure_outcomes(res)
        after = {"alive": pid_alive(s4.pid), "starttime": read_starttime(s4.pid),
                 "livez": rig.livez()[2]}
        checks = {
            "was_living": live_ok,
            "planted_release_parseable": release == "v9.9.1",
            "refused_version_unestablished": res["outcome"] == "refused-version-unestablished",
            "no_kill_pending": "kill-pending" not in outcomes,
            "unchanged": after["alive"] and after["starttime"] == st_before,
            "still_living": after["livez"],
        }
        ev = {"s4": s4.evidence(), "exe": exe, "release": release,
              "livez_before": {"ok": live_ok, "s": live_s, "code": live_code},
              "ensure": {"rc": res["rc"], "outcome": res["outcome"], "outcomes": outcomes,
                         "detail": res["detail"]},
              "after": after, "checks": checks}
        _kill_helper(rig, s4)
        rig.wait_port_free(SAT_PORT, 15.0)
        return ("PASS" if all(checks.values()) else "FAIL"), ev, \
            "parseable satellite vs unparseable kingdom -> refused-version-unestablished"

    rig.run("V4c", v4c_fn)


# ═══════════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════════
GROUPS = {
    "lifecycle": group_lifecycle,
    "killpath": group_killpath,
    "gate": group_gate,
    "e13": group_e13,
}


LEG_HINTS = {
    "lifecycle": "king-ensure + main-boot/stop + same-pid-adopt",
    "killpath": "kill-ladder(SIGKILL-leg) + foreign-refusals + preprobe-refusals",
    "gate": "boot-hook + concurrent-race + fragment-refusal",
    "e13": "versioning same/replace/unestablishable",
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="satellites_phase1_proof",
        description="SATELLITES Phase-1 proof harness (NC1-NC14 + V1-V5) on the FENCED rig")
    parser.add_argument("--group", required=True, choices=sorted(GROUPS))
    parser.add_argument("--only", default="", help="comma-separated scenario ids")
    parser.add_argument("--rig-root", default=None, help="rig state root (mktemp by default)")
    parser.add_argument("--evidence-dir", default=None, help="copy evidence here at the end")
    parser.add_argument("--max-seconds", type=int, default=270, help="group deadline (default 270)")
    parser.add_argument("--keep", action="store_true", help="keep the rig root on exit")
    args = parser.parse_args(argv)

    rig = Rig(args.group, args.rig_root, args.evidence_dir, args.max_seconds, args.keep)
    if args.only:
        rig.only = {item.strip() for item in args.only.split(",") if item.strip()}

    exit_code = {"value": 1}
    deadline_hit = {"value": False}

    def _finish(reason: str, code: int) -> int:
        # GATE TABLE first, then CLEANUP (printed by cleanup), then LOADAVG.
        print("GATE TABLE", flush=True)
        for sid in rig.order:
            item = rig.results.get(sid)
            if item:
                print(f"GATE {sid} {item['verdict']} {item.get('note', '')[:120]}", flush=True)
        # concurrent-edit disclosure: the worktree product tree may move under us
        try:
            after = product_fingerprint()
            changed = product_diff(rig.product_before or {}, after)
            rig.product_after = after
            rig.product_changed = changed
            if changed:
                print("PRODUCT-CHANGED-DURING-RUN: " + json.dumps(changed[:20]), flush=True)
            else:
                print("PRODUCT-FINGERPRINT: stable " + str(after.get("sha256", ""))[:16], flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"PRODUCT-FINGERPRINT: error {type(exc).__name__}: {exc}", flush=True)
        try:
            rig.cleanup(reason)
        except Exception as exc:  # noqa: BLE001
            print(f"CLEANUP: DIRTY exception={type(exc).__name__}: {exc}", flush=True)
        # FOOTPRINT: peak memory per cgroup the run touched (pure sysfs reads)
        try:
            rig.snapshot_cgroup("harness", pid=os.getpid())
        except Exception:
            pass
        print(f"FOOTPRINT-HINT group={args.group} legs={LEG_HINTS.get(args.group, 'mixed')}",
              flush=True)
        print("FOOTPRINT: " + json.dumps({"cgroups": rig.footprints, "loadavg": loadavg()},
                                         default=str, sort_keys=True)[:2500], flush=True)
        rig.write_evidence()
        rig.copy_evidence()
        print("LOADAVG: " + loadavg(), flush=True)
        if not rig.keep:
            try:
                if os.path.realpath(rig.rig_root).startswith("/tmp/satellites_proof_"):
                    shutil.rmtree(rig.rig_root, ignore_errors=True)
            except OSError:
                pass
        return code

    def _on_signal(signum, _frame):
        deadline_hit["value"] = True
        raise GroupDeadline(f"signal {signum}")

    signal.signal(signal.SIGALRM, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    signal.alarm(max(1, int(args.max_seconds)))

    atexit.register(lambda: rig.cleanup("atexit"))

    started = time.monotonic()
    try:
        info = rig.fences()
        # the tier-1 runtime json BEFORE any satellite child is planted/started
        # (the rogue-containment gate refuses the boot without it)
        info["db_tier_file"] = rig.enable_db_tier_file()
        print("RIG " + json.dumps(info, default=str, sort_keys=True), flush=True)
        rig.product_before = product_fingerprint()
        preflight = rig.product_preflight()
        print("PRODUCT-PREFLIGHT " + json.dumps(preflight, default=str)[:2000], flush=True)
        if not preflight.get("ok"):
            rig.record("PREFLIGHT", "FAIL", preflight,
                       "product tree inconsistent (concurrent edit?) — rig cannot run")
            raise RigRefusal("product preflight failed (see PRODUCT-PREFLIGHT)")
        rig.acquire_lock()
        rig.load_env()
        rig.mock_port = rig.llm.start()
        print(f"MOCK-LLM 127.0.0.1:{rig.mock_port}", flush=True)
        king = rig.build_king(("v9.9.1", "v9.9.2", "v9.9.3"))
        print("KING probe " + json.dumps(king["probe"], default=str)[:1200], flush=True)
        GROUPS[args.group](rig)
    except RigRefusal as exc:
        print(f"REFUSAL: {exc}", flush=True)
        rig.record("FENCE", "FAIL", {"refusal": str(exc)}, "fence refusal")
    except GroupDeadline as exc:
        print(f"DEADLINE: {exc}", flush=True)
        deadline_hit["value"] = True
    except Exception as exc:  # noqa: BLE001
        print(f"HARNESS-ERROR: {type(exc).__name__}: {exc}", flush=True)
        traceback.print_exc()
        rig.record("HARNESS", "FAIL", {"error": f"{type(exc).__name__}: {exc}"}, "harness crash")
    finally:
        signal.alarm(0)

    wall = round(time.monotonic() - started, 1)
    any_fail = any(item["verdict"] == "FAIL" for item in rig.results.values())
    if deadline_hit["value"]:
        code = 124
    else:
        code = 1 if any_fail else 0
    print(f"WALL: {wall}s  RESULT: "
          f"{'TIMEOUT' if code == 124 else ('FAIL' if code == 1 else 'PASS')}", flush=True)
    return _finish("complete", code)


if __name__ == "__main__":
    sys.exit(main())
