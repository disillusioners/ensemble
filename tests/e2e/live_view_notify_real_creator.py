#!/usr/bin/env python3
"""FENCED REAL-BOOT RED HARNESS — the sidecar ``/notify`` door against a
REAL, daemon-created creator.

WHAT THIS PROVES (the Emperor's required behaviour, 2026-12-18)
-----------------------------------------------------------------
A creator that is ``completed`` (BETWEEN TURNS) is LIVE-BUT-IDLE. It must
be woken through the SAME enqueue path the ensemble FE uses — MAIN's
``POST /api/instances/{id}/messages`` revives a terminal instance
(``daemon/services/instance_messaging.py:3363-3400``) — and the sidecar's
``POST /views/public/interactive/{view_id}/notify`` door must do the same
for a chat-bound creator.

TODAY the door refuses it: ``daemon/services/sidecar_message_lane.py``
refuses a creator whose status is in ``TERMINAL_CREATOR_STATUSES``
(``{completed, error, terminated, failed}``) — the door is deliberately
NARROWER THAN MAIN. A REAL chat-bound Ari root that finished its turn is
therefore refused with ``creator_signal:"refused:creator_instance_not_found"``
and ``creator_instance_status:"terminal"``.

THIS HARNESS MEASURES BOTH VERDICTS (both are printed, both are honest):

``today``      (characterization of the CURRENT behaviour) — PASS iff
               A(between-turns) → 503 ``creator_instance_status:"terminal"``
               AND zero notify-lane ``message_queue`` rows for A; B(mid-turn)
               → 200 ``creator_signal:"queued"`` with ≥1 notify-lane row;
               C(superseded) → refused; unknown → refused (``not_found``).

``required``   (the Emperor's behaviour) — PASS iff A(between-turns) →
               200 ``committed:true`` AND ≥1 notify-lane ``message_queue``
               row for A AND A is woken on the SAME instance (status →
               running → completed) AND the instance count for the run is
               unchanged (the never-spawn fence intact); the rest as in
               ``today``.

Exit code: ``--expect both|required`` → the ``required`` verdict (RED
today ⇒ rc 1); ``--expect today`` → the ``today`` verdict.

THE RIG
-------
* REAL boot: ``python -m daemon`` for MAIN (127.0.0.1:8077) and for the
  public-surface sidecar (127.0.0.1:9850), both against the SAME dev
  PostgreSQL database (the worktree ``.env``'s POSTGRES_*, parsed INSIDE
  this process and never echoed).
* A MOCK LLM (``http.server`` on 127.0.0.1:11500) — never a real
  provider. It serves ``GET /v1/models`` and ``POST /v1/chat/completions``
  (SSE when the daemon asks for ``stream: true``, which it does by
  default — ``daemon/graph.py`` ``clean_llm_config``). A prompt carrying
  ``[[HOLD]]`` blocks the call until ``POST /control/release`` — that is
  how the mid-turn creator is held deterministically.
* The MOCK runs as a CHILD PROCESS of this module (``--serve-mock``) so
  the split phases (``up`` / ``red`` / ``down``) can share one mock across
  process boundaries (a thread would die with its phase).
* The REAL public viewer lane: passcode POST → grant cookie → served shell
  page → the bootstrap write token → ``/answer`` → ``/notify``.

REUSE BY IMPORT (this file NEVER modifies the reference harness)
---------------------------------------------------------------
``tests/e2e/live_view_notify_delivery_e2e.py`` is imported as ``E`` and
its helpers are used AS-IS: ``read_env_file`` (:637), ``http_call`` (:924),
``wait_for_http`` (:967), ``Process`` (:989), ``sha8`` (:633),
``port_free``/``listener_pid`` (:655/:665), ``free_bytes``/
``check_disk_backstop`` (:906/:913), ``_shared_cache_dirs`` (:889),
``SIDE_EFFECT_OVERRIDES`` (:566), ``HarnessError`` (:596),
``publish_interactive_view`` (:2145), ``render_interactive_page_inproc``
(:2221), ``Viewer`` (:2250), ``answer_and_notify`` (:2328),
``db_query`` (:2367), ``lane_counts`` (:2400), ``job_rows`` (:2427),
``message_queue_rows`` (:2438), ``notify_stamp_state`` (:2450),
``MainApi`` (:2066).

THE FENCES (each one is a past incident)
----------------------------------------
* ZERO product-code edits — this file, its shell wrapper and its pack
  wrapper are the only three new files.
* BOTH boots carry ``ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`` AND
  ``ENSEMBLE_RAM_GUARD=0`` (either sweep at its default kills live tool
  execs).
* NEVER kill by port or by name — only the PIDs this harness recorded,
  after a ``/proc/<pid>/cmdline`` check that the process is OUR
  ``python -m daemon`` under OUR wave root. The live sidecar on
  ``192.168.1.151:9850`` is NEVER touched (we bind 127.0.0.1 only).
* NEVER resolve live-shaped paths — the wave root is a ``mktemp -d``
  under /tmp and ``$HOME`` inside the rig is the wave's fake home.
* ``ENSEMBLE_SELF_ENV=dev``; the shared dev database is used in
  run-id-namespaced rows only; the teardown deletes ONLY rows this run
  recorded.
* No ``#`` comment inside a backslash-continued command (the shell
  wrappers use one physical line per command).
* The reference e2e's ``/tmp/notify-e2e-wave.lock`` is NEVER taken —
  this harness owns ``/tmp/notify-real-creator-wave.lock``.

PHASES
------
``all`` (default) = ``up`` → ``red`` → ``down``.  The split phases share
one wave root through ``<wave>/state.json`` + the pointer file
``/tmp/notify-real-creator-current.json``, so a phase can be run without
relaxing the 5-minute cap.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
WT = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

# REUSE BY IMPORT — the reference harness (never modified by this file).
import live_view_notify_delivery_e2e as E  # noqa: E402

# ─────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────

#: The wave root prefix. DELIBERATELY NOT ``notify-e2e-``: the reference
#: harness's stale-wave sweeper globs ``notify-e2e-????????`` and would
#: delete a wave that is not its own.
WAVE_PREFIX = "notify-real-creator-"

#: The pointer file that tells a split phase where the wave root is.
POINTER_PATH = Path("/tmp/notify-real-creator-current.json")

#: THIS harness's own wave lock (the reference harness owns a different one).
LOCK_PATH = Path("/tmp/notify-real-creator-wave.lock")

DEFAULT_MAIN_PORT = 8077
DEFAULT_SIDECAR_PORT = 9850
DEFAULT_LLM_PORT = 11500

#: The boot deadline per process (the house Boot SLO is 120 s).
BOOT_DEADLINE_S = 180.0
BOOT_SLO_S = 120.0

#: The chat-source types (the DB's own set —
#: ``daemon/repositories/instance/repository.py:1418``).
CHAT_SOURCE_TYPES = ("telegram", "slack", "discord", "whatsapp")

#: The agents tried for the creator (the live creator was an Ari root;
#: the reference e2e's creator agent is ``worker``).
CREATOR_AGENT_CANDIDATES = ("ari", "worker")

#: The marker that holds a mock-LLM call open (mid-turn determinism).
HOLD_MARKER = "[[HOLD]]"

#: The hold's safety net (the mock never holds forever).
HOLD_TIMEOUT_S = 120.0


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha8(value: str) -> str:
    return E.sha8(value)


# ─────────────────────────────────────────────────────────────────────
# The mock LLM (a child process of this module — ``--serve-mock``)
# ─────────────────────────────────────────────────────────────────────


class _MockState:
    """The mock server's process-wide state."""

    def __init__(self, log_path: Path) -> None:
        self.log_path = log_path
        self.release = threading.Event()
        self.lock = threading.Lock()
        self.calls: list[dict[str, Any]] = []
        self.held = 0


class _MockHandler(BaseHTTPRequestHandler):
    """The mock OpenAI-compatible surface.

    Serves:
      * ``GET  /v1/models``            → one model (``mock-model``)
      * ``POST /v1/chat/completions``  → an OpenAI-shaped completion
        (SSE when the daemon sends ``stream: true`` — it does by default)
      * ``POST /control/release``      → release every held call
      * ``GET  /control/state``        → the request log (evidence)
    """

    protocol_version = "HTTP/1.1"
    state: _MockState  # injected by serve_mock()

    def log_message(self, *args: Any) -> None:  # noqa: D401
        """SILENT — the base class prints to stderr otherwise."""
        return None

    # ── helpers ────────────────────────────────────────────────────
    def _json(self, code: int, payload: Any) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _sse(self, chunks: list[dict[str, Any]]) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        for chunk in chunks:
            data = ("data: " + json.dumps(chunk) + "\n\n").encode()
            self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
        done = b"data: [DONE]\n\n"
        self.wfile.write(f"{len(done):x}\r\n".encode() + done + b"\r\n")
        self.wfile.write(b"0\r\n\r\n")

    # ── verbs ──────────────────────────────────────────────────────
    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path.endswith("/models"):
            self._json(
                200,
                {
                    "object": "list",
                    "data": [
                        {
                            "id": "mock-model",
                            "object": "model",
                            "created": 0,
                            "owned_by": "mock",
                        }
                    ],
                },
            )
            return
        if path == "/control/state":
            with self.state.lock:
                self._json(200, {"calls": list(self.state.calls)})
            return
        self._json(404, {"error": {"message": f"no route {path}"}})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        if path == "/control/release":
            self.state.release.set()
            self._json(200, {"released": True})
            return
        if not path.endswith("/chat/completions"):
            self._json(404, {"error": {"message": f"no route {path}"}})
            return
        try:
            payload = json.loads(raw.decode("utf-8", "replace") or "{}")
        except Exception:  # noqa: BLE001
            payload = {}
        messages = payload.get("messages") or []
        tools = payload.get("tools") or []
        record = {
            "at": now_iso(),
            "path": path,
            "model": payload.get("model"),
            "stream": bool(payload.get("stream")),
            "stream_options": payload.get("stream_options"),
            "temperature": payload.get("temperature"),
            "has_tools": bool(tools),
            "n_tools": len(tools),
            "n_messages": len(messages),
            "message_roles": [m.get("role") for m in messages],
            "request_keys": sorted(payload.keys()),
            "held": False,
        }
        with self.state.lock:
            self.state.calls.append(record)
        # The HOLD: a prompt carrying the marker blocks this call until
        # the harness releases it (the mid-turn creator).
        if HOLD_MARKER in raw.decode("utf-8", "replace"):
            with self.state.lock:
                record["held"] = True
                self.state.held += 1
            self.state.release.wait(HOLD_TIMEOUT_S)
            with self.state.lock:
                record["released_at"] = now_iso()
                self.state.held -= 1
        model = payload.get("model") or "mock-model"
        text = "Mock answer."
        if payload.get("stream"):
            base = {
                "id": "chatcmpl-mock",
                "object": "chat.completion.chunk",
                "created": 0,
                "model": model,
            }
            self._sse(
                [
                    {**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": None}]},
                    {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
                    {**base, "choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 4, "total_tokens": 16}},
                ]
            )
            return
        self._json(
            200,
            {
                "id": "chatcmpl-mock",
                "object": "chat.completion",
                "created": 0,
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": text},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 4, "total_tokens": 16},
            },
        )


def serve_mock(port: int, log_path: Path) -> int:
    """Run the mock LLM until SIGTERM (the ``--serve-mock`` mode)."""
    state = _MockState(log_path)
    handler = type("_BoundMockHandler", (_MockHandler,), {"state": state})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True

    def _terminate(_signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _terminate)
    signal.signal(signal.SIGINT, _terminate)
    print(f"[mock] listening on 127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        try:
            with state.lock:
                log_path.write_text(
                    json.dumps(state.calls, indent=2, default=str), encoding="utf-8"
                )
            server.server_close()
        except Exception:  # noqa: BLE001
            pass
    return 0


# ─────────────────────────────────────────────────────────────────────
# The harness
# ─────────────────────────────────────────────────────────────────────


class RealCreatorHarness:
    """One fenced real-boot session: mock LLM + MAIN + sidecar."""

    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self._run_start = time.monotonic()
        self.main_port = int(args.main_port)
        self.sidecar_port = int(args.sidecar_port)
        self.llm_port = int(args.llm_port)
        self.main_base = E.main_base(self.main_port)
        self.sidecar_base = E.sidecar_base(self.sidecar_port)
        self.code_root: Path = WT
        self.root: Path | None = None
        self.env_values: dict[str, str] = {}
        self.procs: list[E.Process] = []
        self.created: dict[str, list[str]] = {
            "project_ids": [],
            "instance_ids": [],
            "view_ids": [],
            "mapping_ids": [],
            "supersession_ids": [],
            "source_ids": [],
        }
        self.evidence: dict[str, Any] = {}
        self.evidence_dir: Path | None = None
        self._streams: dict[str, Any] = {}
        self.timeline: list[dict[str, Any]] = []
        #: The daemon's PORT-OWNERSHIP GUARD line (when it refused the
        #: sidecar's port) — recorded in the evidence.
        self.port_guard: str | None = None
        #: True once the wave root was removed: later phase() calls must
        #: NOT re-create it (evidence_dir.mkdir would resurrect it).
        self._fence_gone = False

    # ── fence ───────────────────────────────────────────────────────
    def make_fence(self) -> Path:
        root = Path(tempfile.mkdtemp(prefix=WAVE_PREFIX, dir="/tmp"))
        self.root = root
        for sub in ("home/.config", "home/.local/share", "home/.cache", "logs", "tmp", "data", "sidecar-data"):
            (root / sub).mkdir(parents=True, exist_ok=True)
        return root

    def check_fence(self) -> None:
        """The escape guard: ANY rm must sit behind this shape check."""
        root = self.root
        if root is None:
            raise E.HarnessError("no wave root")
        if not root.name.startswith(WAVE_PREFIX):
            raise E.HarnessError(f"fence escape guard tripped: {root!r}")
        resolved = root.resolve()
        if resolved == Path("/tmp").resolve() or resolved == Path.home():
            raise E.HarnessError(f"fence escape guard tripped (resolved): {root!r}")
        if len(root.name) != len(WAVE_PREFIX) + 8:
            raise E.HarnessError(f"fence escape guard tripped (shape): {root!r}")

    def cleanup_fence(self) -> dict[str, Any]:
        self.check_fence()
        assert self.root is not None
        shutil.rmtree(self.root, ignore_errors=True)
        gone = not self.root.exists()
        self._fence_gone = gone
        return {"wave_dir": str(self.root), "removed": gone}

    # ── env ─────────────────────────────────────────────────────────
    def load_env(self) -> None:
        """The fence env — parsed INSIDE this process, never echoed."""
        fence_env = E.read_env_file(WT / ".env")
        required = (
            "POSTGRES_HOST",
            "POSTGRES_PORT",
            "POSTGRES_DB",
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
        )
        missing = [k for k in required if not fence_env.get(k)]
        if missing:
            raise E.HarnessError(f"WT/.env is missing {missing} (a fenced boot needs them)")
        self.env_values.update(fence_env)
        # The mock LLM's lane + a PER-RUN cipher key (the worktree .env
        # carries no SYSTEM_ENCRYPTION_KEY; the passcode cipher needs the
        # SAME key in both processes and in the in-process mint).
        from cryptography.fernet import Fernet

        self.env_values["SYSTEM_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
        self.env_values["OPENAI_BASE_URL"] = f"http://127.0.0.1:{self.llm_port}/v1"
        self.env_values["OPENAI_API_KEY"] = "mock"
        self.env_values["OPENAI_MODEL"] = "mock-model"
        self.env_values["OPENAI_MODEL_TITLE"] = "mock-model"
        self.evidence["env_fingerprints"] = {
            key: sha8(value)
            for key, value in sorted(self.env_values.items())
            if key.startswith(("POSTGRES", "OPENAI", "SYSTEM_ENCRYPTION"))
        }
        self.evidence["env_source"] = {
            key: ("WT/.env" if key in fence_env else "per-run")
            for key in sorted(self.env_values)
        }

    def base_env(self, *, data_dir: Path, log_dir: Path) -> dict[str, str]:
        """The common fenced environment for BOTH processes.

        The parent environment is dropped except PATH and the locale — an
        ambient POSTGRES_* or OPENAI_* must never leak in.
        """
        assert self.root is not None
        home = self.root / "home"
        shared = E._shared_cache_dirs()
        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "LANG": "C.UTF-8",
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local/share"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "TMPDIR": str(self.root / "tmp"),
            "npm_config_cache": str(shared["npm"]),
            "UV_CACHE_DIR": str(shared["uv"]),
            "PYTHONDONTWRITEBYTECODE": "1",
            "ENSEMBLE_SELF_ENV": "dev",
            # THE TWO SWEEPS — either one at its default kills live tool
            # execs (a daemon-child shell MUST pin both).
            "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES": "0",
            "ENSEMBLE_RAM_GUARD": "0",
            "ENSEMBLE_DATA_DIR": str(data_dir),
            "DAEMON_LOG_DIR": str(log_dir),
            "DAEMON_HOST": "127.0.0.1",
            "HOST": "127.0.0.1",
            "PORT": str(self.main_port),
            "DAEMON_PORT": str(self.main_port),
            "POSTGRES_HOST": self.env_values["POSTGRES_HOST"],
            "POSTGRES_PORT": self.env_values["POSTGRES_PORT"],
            "POSTGRES_DB": self.env_values["POSTGRES_DB"],
            "POSTGRES_USER": self.env_values["POSTGRES_USER"],
            "POSTGRES_PASSWORD": self.env_values["POSTGRES_PASSWORD"],
            # THE MOCK LLM (never a real provider).
            "OPENAI_BASE_URL": self.env_values["OPENAI_BASE_URL"],
            "OPENAI_API_KEY": self.env_values["OPENAI_API_KEY"],
            "OPENAI_MODEL": self.env_values["OPENAI_MODEL"],
            "OPENAI_MODEL_TITLE": self.env_values["OPENAI_MODEL_TITLE"],
            "SYSTEM_ENCRYPTION_KEY": self.env_values["SYSTEM_ENCRYPTION_KEY"],
            # THE MCP FENCE (2026-12-19 harness quick fix): the webfetch
            # / context7 builtins spawn uvx/npx children whose cold start
            # (a fresh wave HOME => an empty package cache, no
            # UV_CACHE_DIR in the MCP default env) stalled MAIN >60 s and
            # the creator mappings POST timed out with a bare
            # TimeoutError BEFORE any verdict. The MCP lane is NOT under
            # test in this rig; disabling the two builtins is the
            # documented fence (bootstrap skips+deactivates the rows,
            # warmup skips registration, preload skips the rows; a later
            # normal boot re-activates the shared dev-DB rows).
            "MCP_DISABLE_BUILT_IN_WEBFETCH": "true",
            "MCP_DISABLE_BUILT_IN_CONTEXT7": "true",
            # A first boot against the shared dev DB is the ambient tier.
            "ENSEMBLE_DB_AMBIENT_ALLOW": "1",
        }
        env.update(E.SIDE_EFFECT_OVERRIDES)
        # The two sweeps are pinned AFTER the shared overrides (the
        # overrides carry ENSEMBLE_RAM_GUARD too — both must be "0").
        env["ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES"] = "0"
        env["ENSEMBLE_RAM_GUARD"] = "0"
        return env

    def venv_python(self) -> Path:
        return WT / ".venv" / "bin" / "python"

    # ── evidence ────────────────────────────────────────────────────
    def open_stream(self, name: str) -> Any:
        if name in self._streams:
            return self._streams[name]
        if self.evidence_dir is None:
            return None
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        handle = open(self.evidence_dir / f"{name}.jsonl", "a", encoding="utf-8")
        self._streams[name] = handle
        return handle

    def stream_write(self, name: str, payload: Any) -> None:
        handle = self.open_stream(name)
        if handle is None:
            return
        entry = {"at": now_iso(), "t": round(time.monotonic(), 1), "event": payload}
        handle.write(json.dumps(entry, default=str) + "\n")
        handle.flush()

    def phase(self, name: str, **fields: Any) -> None:
        entry = {"phase": name, "at": now_iso(), "t": round(time.monotonic(), 1)}
        entry.update(fields)
        self.timeline.append(entry)
        if self.evidence_dir is not None and not self._fence_gone:
            self.evidence_dir.mkdir(parents=True, exist_ok=True)
            with open(self.evidence_dir / "timeline.jsonl", "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, default=str) + "\n")
        print(f"[phase] {name} " + json.dumps(fields, default=str)[:400], flush=True)

    def record(self, name: str, payload: Any) -> None:
        self.evidence.setdefault("results", []).append(
            {"name": name, "at": now_iso(), "payload": payload}
        )

    # ── processes ───────────────────────────────────────────────────
    def spawn(self, name: str, argv: list[str], env: dict[str, str]) -> E.Process:
        assert self.root is not None
        log_path = self.root / "logs" / f"{name}.log"
        log_file = open(log_path, "wb")
        proc = subprocess.Popen(
            argv,
            cwd=str(self.code_root),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        log_file.close()
        handle = E.Process(name=name, proc=proc, log_path=log_path)
        self.procs.append(handle)
        return handle

    def boot_main(self) -> dict[str, Any]:
        assert self.root is not None
        env = self.base_env(data_dir=self.root / "data", log_dir=self.root / "logs")
        self._assert_sweep_pins(env, "MAIN")
        proc = self.spawn("main", [str(self.venv_python()), "-m", "daemon"], env)
        booted, code, _body = E.wait_for_http(
            f"{self.main_base}/livez", deadline_s=BOOT_DEADLINE_S, label="MAIN /livez"
        )
        ready_s, ready_code, _ = E.wait_for_http(
            f"{self.main_base}/readyz",
            deadline_s=max(10.0, BOOT_DEADLINE_S - booted),
            label="MAIN /readyz",
        )
        self.phase(
            "main_boot",
            pid=proc.pid,
            port=self.main_port,
            livez_seconds=round(booted, 1),
            readyz_seconds=round(booted + ready_s, 1),
            slo_120s=(booted + ready_s) <= BOOT_SLO_S,
            livez_code=code,
            readyz_code=ready_code,
        )
        return {
            "pid": proc.pid,
            "port": self.main_port,
            "livez_seconds": round(booted, 1),
            "readyz_seconds": round(booted + ready_s, 1),
            "slo_120s": (booted + ready_s) <= BOOT_SLO_S,
        }

    def boot_sidecar(self) -> dict[str, Any]:
        assert self.root is not None
        env = self.base_env(
            data_dir=self.root / "sidecar-data", log_dir=self.root / "logs"
        )
        env.update(
            {
                "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE": "public-surface",
                "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST": "127.0.0.1",
                "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT": str(self.sidecar_port),
                "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL": self.sidecar_base,
            }
        )
        self._assert_sweep_pins(env, "sidecar")
        proc = self.spawn("sidecar", [str(self.venv_python()), "-m", "daemon"], env)
        # THE PORT-OWNERSHIP GUARD (measured 2026-12-19): the daemon
        # refuses a port whose NUMBER a DIFFERENT install holds — the
        # prod sidecar on 192.168.1.151:9850 owns 9850, so a
        # 127.0.0.1:9850 bind from this worktree is refused too (the
        # guard keys on install identity, not on the bind address). The
        # sidecar then exits 78. We NEVER bypass or spoof the guard: we
        # fail LOUD (fast) and the operator picks a free port.
        booted, code, body = self._await_sidecar_liveness(proc)
        try:
            health = json.loads(body) if body else {}
        except Exception:  # noqa: BLE001
            health = {}
        self.phase(
            "sidecar_boot",
            pid=proc.pid,
            port=self.sidecar_port,
            boot_seconds=round(booted, 1),
            health_code=code,
            health=health,
            degraded=str(health.get("status", "")).lower() == "degraded",
            port_guard=self.port_guard,
        )
        return {
            "pid": proc.pid,
            "port": self.sidecar_port,
            "boot_seconds": round(booted, 1),
            "health_code": code,
            "health_body": health,
            "degraded": str(health.get("status", "")).lower() == "degraded",
            "port_guard": self.port_guard,
        }

    def _await_sidecar_liveness(self, proc: E.Process) -> tuple[float, int, bytes]:
        """Wait for ``/views/livez`` — or fail LOUD when the sidecar dies.

        The port-ownership refusal must NOT be waited out (the old
        behaviour waited the full boot deadline); the harness fails
        within seconds and quotes the guard's own line.
        """
        started = time.monotonic()
        deadline = started + BOOT_DEADLINE_S
        last: tuple[int, bytes] | None = None
        while time.monotonic() < deadline:
            if not proc.alive():
                rc = proc.proc.returncode
                text = proc.tail(400)
                guard = find_port_guard_line(text)
                if guard:
                    self.port_guard = guard
                    raise E.HarnessError(
                        "the sidecar was REFUSED the port "
                        f"{self.sidecar_port} by the daemon's PORT-OWNERSHIP "
                        f"GUARD (the sidecar exited with rc={rc}):\n"
                        f"    {guard}\n"
                        "The guard keys on INSTALL IDENTITY, not on the bind "
                        "address, so 127.0.0.1:<port> is refused while "
                        "another install holds that port NUMBER. Re-run with "
                        "a free port: --sidecar-port <free-port> "
                        "(the harness never bypasses or spoofs the guard)."
                    )
                raise E.HarnessError(
                    f"the sidecar exited with rc={rc} before /views/livez "
                    f"answered:\n{text[-1200:]}"
                )
            try:
                code, _headers, body = E.http_call(
                    "GET", f"{self.sidecar_base}/views/livez", timeout=3.0
                )
                last = (code, body)
                if code == 200:
                    return time.monotonic() - started, code, body
            except Exception as exc:  # noqa: BLE001
                last = (-1, f"{type(exc).__name__}: {exc}".encode())
            time.sleep(0.5)
        last_repr = repr(last) if last else "None"
        raise E.HarnessError(
            f"sidecar /views/livez did not answer 200 within "
            f"{BOOT_DEADLINE_S:.0f}s (last={last_repr})"
        )

    @staticmethod
    def _assert_sweep_pins(env: dict[str, str], label: str) -> None:
        """Both sweeps MUST be pinned to "0" in the env we hand the child."""
        for key in ("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "ENSEMBLE_RAM_GUARD"):
            if env.get(key) != "0":
                raise E.HarnessError(
                    f"{label} env is missing the {key}=0 pin (refused to boot)"
                )


# ─────────────────────────────────────────────────────────────────────
# Small helpers
# ─────────────────────────────────────────────────────────────────────


def listening_addresses() -> list[str]:
    """The LISTEN sockets (``ss -ltn``) — the pre-flight port check."""
    try:
        out = subprocess.run(
            ["ss", "-ltn"], capture_output=True, text=True, timeout=10
        ).stdout
    except Exception:  # noqa: BLE001
        return []
    addrs: list[str] = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 4 and parts[0] == "LISTEN":
            addrs.append(parts[3])
    return addrs


def port_is_listening(port: int) -> bool:
    """True when 127.0.0.1:port is LISTEN (the LIVE 192.168.1.151:9850
    bind is a DIFFERENT address and is NOT a conflict)."""
    target = f"127.0.0.1:{port}"
    for addr in listening_addresses():
        if addr == target:
            return True
    return False


def preflight_ports(ports: dict[str, int]) -> dict[str, Any]:
    """Refuse to start when one of OUR addresses is already taken."""
    addrs = listening_addresses()
    conflicts = []
    for label, port in ports.items():
        target = f"127.0.0.1:{port}"
        if target in addrs:
            conflicts.append({"label": label, "port": port, "address": target})
    return {
        "listening": addrs,
        "conflicts": conflicts,
        "refused": bool(conflicts),
    }


def pid_cmdline(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", "replace").replace(
            "\x00", " "
        )
    except OSError:
        return ""


def find_port_guard_line(text: str) -> str | None:
    """The daemon's PORT-OWNERSHIP GUARD line (when it refused the port).

    ``daemon/services/port_ownership.py:931`` (socket-holder) and :978
    (claims-dir) both emit ``PORT OWNERSHIP REFUSED``.
    """
    for line in (text or "").splitlines():
        if "PORT OWNERSHIP REFUSED" in line:
            return line.strip()[-600:]
    return None


def kill_recorded(pid: int, wave_root: str) -> dict[str, Any]:
    """Kill ONLY a recorded PID, after a cmdline check.

    The check is the fence: the process must be OUR ``python -m daemon``
    (or our mock) under OUR wave root. Never kill by port or by name.
    """
    cmdline = pid_cmdline(pid)
    if not cmdline:
        return {"pid": pid, "killed": False, "reason": "no such process"}
    if wave_root not in cmdline:
        return {
            "pid": pid,
            "killed": False,
            "reason": f"cmdline does not carry the wave root ({cmdline[:120]!r})",
        }
    if "-m" not in cmdline and "daemon" not in cmdline and "serve-mock" not in cmdline:
        return {"pid": pid, "killed": False, "reason": f"not our daemon ({cmdline[:120]!r})"}
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as exc:
        return {"pid": pid, "killed": False, "reason": f"{type(exc).__name__}: {exc}"}
    for _ in range(50):
        time.sleep(0.2)
        if not pid_cmdline(pid):
            return {"pid": pid, "killed": True, "method": "SIGTERM"}
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    time.sleep(0.5)
    return {"pid": pid, "killed": True, "method": "SIGKILL"}


def db_exec(harness: RealCreatorHarness, statements: list[tuple[str, tuple]]) -> dict[str, int]:
    """Run the cleanup statements and report the per-table deleted counts."""
    counts: dict[str, int] = {}
    env = {
        k: harness.env_values[k]
        for k in (
            "POSTGRES_HOST",
            "POSTGRES_PORT",
            "POSTGRES_DB",
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
        )
    }
    snippet = (
        "import json, os, psycopg\n"
        "conn = psycopg.connect(host=os.environ['POSTGRES_HOST'], "
        "port=os.environ['POSTGRES_PORT'], dbname=os.environ['POSTGRES_DB'], "
        "user=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'])\n"
        "counts = {}\n"
        "for table, sql in json.loads(os.environ['CLEANUP_STATEMENTS']):\n"
        "    try:\n"
        "        cur = conn.execute(sql)\n"
        "        counts[table] = cur.rowcount\n"
        "        conn.commit()\n"
        "    except Exception as exc:\n"
        "        conn.rollback()\n"
        "        counts[table] = 'ERR: %s' % type(exc).__name__\n"
        "print(json.dumps(counts))\n"
    )
    proc = subprocess.run(
        [str(harness.venv_python()), "-c", snippet],
        env={
            **env,
            "PATH": os.environ.get("PATH", ""),
            "PYTHONDONTWRITEBYTECODE": "1",
            "CLEANUP_STATEMENTS": json.dumps(
                [[table, sql] for table, sql in statements]
            ),
        },
        capture_output=True,
        text=True,
        timeout=180,
    )
    if proc.returncode != 0:
        raise E.HarnessError("cleanup failed: " + proc.stderr.strip()[-1200:])
    try:
        counts = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        counts = {"_error": proc.stdout.strip()[-400:]}
    return counts


def api_post(
    url: str, headers: dict[str, str], json_body: Any
) -> dict[str, Any]:
    """One POST, with the EXACT request recorded (the token redacted)."""
    started = time.monotonic()
    code, resp_headers, body = E.http_call(
        "POST", url, json_body=json_body, headers=headers, timeout=60.0
    )
    try:
        parsed = json.loads(body)
    except Exception:  # noqa: BLE001
        parsed = body.decode("utf-8", "replace")[:2000]
    redacted = {}
    for key, value in (headers or {}).items():
        if key.lower() in {"x-view-write-token", "cookie"}:
            redacted[key] = f"<redacted sha8={sha8(str(value))}>"
        else:
            redacted[key] = value
    return {
        "request": {
            "method": "POST",
            "url": url,
            "path": url.split("127.0.0.1", 1)[-1],
            "headers": redacted,
            "body": json_body,
        },
        "status_code": code,
        "response_headers": {
            k: v
            for k, v in (resp_headers or {}).items()
            if k.lower() in {"content-type", "retry-after", "location"}
        },
        "body": parsed,
        "elapsed_s": round(time.monotonic() - started, 3),
    }


# ─────────────────────────────────────────────────────────────────────
# Creator creation
# ─────────────────────────────────────────────────────────────────────


def ensure_chat_source(api: E.MainApi, harness: RealCreatorHarness) -> dict[str, Any]:
    """A chat source config row (RUNNING-DAEMON route, no adapter start).

    ``POST /api/sources`` with ``enabled=false`` / ``autostart=false``
    writes the row and NEVER starts an adapter (no outbound network).
    The chat-type validator (``daemon/routers/sources.py:244-265``)
    demands ``source_id == source_type`` for a chat type, so the id is
    the type name — a global name in the shared dev DB. When it already
    exists the existing row is REUSED (and never deleted by the
    teardown).
    """
    code, _h, body = E.http_call("GET", f"{harness.main_base}/api/sources")
    existing = None
    if code == 200:
        try:
            payload = json.loads(body)
        except Exception:  # noqa: BLE001
            payload = {}
        items = payload.get("sources") if isinstance(payload, dict) else payload
        for item in items or []:
            if isinstance(item, dict) and item.get("source_type") in CHAT_SOURCE_TYPES:
                existing = item
                break
    created = False
    if existing is None:
        code, _h, body = E.http_call(
            "POST",
            f"{harness.main_base}/api/sources",
            json_body={
                "source_id": "telegram",
                "source_type": "telegram",
                "name": "notify-real-creator (ephemeral)",
                "config": {"polling_enabled": False, "default_agent": "ari"},
                "credentials": {},
                "enabled": False,
                "autostart": False,
            },
        )
        if code == 201:
            created = True
            existing = json.loads(body)
        elif code == 409:
            # Someone else owns the global "telegram" id — reuse it.
            code2, _h2, body2 = E.http_call("GET", f"{harness.main_base}/api/sources/telegram")
            if code2 == 200:
                existing = json.loads(body2)
            else:
                raise E.HarnessError(
                    f"POST /api/sources -> {code} and GET /api/sources/telegram -> {code2}"
                )
        else:
            raise E.HarnessError(f"POST /api/sources -> {code}: {body[:400]!r}")
    source_id = str(existing.get("source_id"))
    harness.created["source_ids"].append(source_id) if created else None
    harness.phase(
        "chat_source",
        source_id=source_id,
        source_type=existing.get("source_type"),
        created_by_this_run=created,
    )
    return {
        "source_id": source_id,
        "source_type": existing.get("source_type"),
        "created_by_this_run": created,
    }


def create_chat_creator(
    api: E.MainApi,
    harness: RealCreatorHarness,
    source_id: str,
    *,
    label: str,
    agent_id: str,
    external_user_id: str,
) -> dict[str, Any]:
    """A CHAT-BOUND root, created by the RUNNING daemon.

    ``POST /api/sources/{source_id}/mappings`` →
    ``manager.spawn_instance_async(..., source_type=source.source_type)``
    → the daemon's SINGLE writer for ``instance_metadata["source_type"]``
    (``daemon/services/instance_lifecycle.py:2469-2476``).
    """
    code, _h, body = E.http_call(
        "POST",
        f"{harness.main_base}/api/sources/{source_id}/mappings",
        json_body={
            "external_user_id": external_user_id,
            "agent_id": agent_id,
            "metadata": {"harness": "notify-real-creator", "label": label},
        },
    )
    if code != 201:
        raise E.HarnessError(
            f"POST /api/sources/{source_id}/mappings -> {code}: {body[:400]!r}"
        )
    payload = json.loads(body)
    instance_id = payload.get("agent_instance_id")
    if not instance_id:
        raise E.HarnessError(f"the mapping response carried no instance id: {payload!r}")
    instance_id = str(instance_id)
    harness.created["instance_ids"].append(instance_id)
    harness.created["mapping_ids"].append(str(payload.get("mapping_id") or ""))
    return {
        "instance_id": instance_id,
        "mapping_id": payload.get("mapping_id"),
        "agent_id": agent_id,
        "kind": "chat",
        "path": "running-daemon: POST /api/sources/{source_id}/mappings",
    }


def create_plain_creator(
    api: E.MainApi, harness: RealCreatorHarness, *, label: str, agent_id: str
) -> dict[str, Any]:
    """A PLAIN root, created by the RUNNING daemon (``POST /api/instances``)."""
    code, _h, body = E.http_call(
        "POST",
        f"{harness.main_base}/api/instances",
        json_body={"agent_id": agent_id},
    )
    if code != 201:
        raise E.HarnessError(f"POST /api/instances -> {code}: {body[:400]!r}")
    payload = json.loads(body)
    instance_id = str(payload["instance_id"])
    harness.created["instance_ids"].append(instance_id)
    return {
        "instance_id": instance_id,
        "agent_id": agent_id,
        "kind": "plain",
        "path": "running-daemon: POST /api/instances",
    }


def pick_creator_agent(harness: RealCreatorHarness) -> str:
    """The agent that can actually run in this fence (``ari`` first)."""
    for candidate in CREATOR_AGENT_CANDIDATES:
        if (WT / "agents" / candidate / "meta.json").exists():
            return candidate
    raise E.HarnessError(f"no creator agent found among {CREATOR_AGENT_CANDIDATES}")


# ─────────────────────────────────────────────────────────────────────
# Measurement
# ─────────────────────────────────────────────────────────────────────


def measure_instance(
    harness: RealCreatorHarness, instance_id: str, label: str
) -> dict[str, Any]:
    """The MEASURE: the raw row + the daemon's view + the database name."""
    sql = (
        "SELECT i.instance_id, i.status, i.parent_id, i.agent_id, "
        "i.created_at, i.updated_at, i.last_activity_at, "
        "(i.metadata->>'source_type') AS source_type, "
        "(i.metadata->>'title') AS title, "
        "s.successor_instance_id AS superseded_by, "
        "s.status AS supersession_status, "
        "current_database() AS database "
        "FROM instances i "
        "LEFT JOIN instance_supersessions s "
        "ON s.predecessor_instance_id = i.instance_id "
        f"WHERE i.instance_id = '{instance_id}'"
    )
    rows = E.db_query(harness, sql)
    row = rows[0] if rows else {}
    view = {}
    try:
        code, _h, body = E.http_call(
            "GET", f"{harness.main_base}/api/instances/{instance_id}", timeout=30.0
        )
        if code == 200:
            view = json.loads(body)
    except Exception as exc:  # noqa: BLE001
        view = {"_error": f"{type(exc).__name__}: {exc}"}
    return {
        "label": label,
        "instance_id": instance_id,
        "row": row,
        "view": {
            "status": view.get("status"),
            "agent_id": view.get("agent_id"),
            "parent_id": view.get("parent_id"),
            "project_id": view.get("project_id"),
            "current_task": view.get("current_task"),
            "is_processing": view.get("is_processing"),
            "liveness": view.get("liveness"),
            "keys": sorted(view.keys())[:40],
        },
        "database": row.get("database"),
    }


def notify_lane_rows(
    harness: RealCreatorHarness, view_id: str, instance_id: str
) -> dict[str, Any]:
    """The lane counts + the CREATOR-scoped proof.

    ``message_queue`` carries BOTH the creator's own turn messages AND
    the notify lane's rows — so the creator-scoped count is reported
    twice: ALL rows, and the NOTIFY-LANE rows only (``source =
    'live-view-interactive'``). The verdict uses the notify-lane count.
    """
    prefix = f"qa-notify:{view_id}:%"
    rows = E.db_query(
        harness,
        "SELECT "
        "(SELECT COUNT(*) FROM job_queue_items WHERE idempotency_key LIKE "
        f"'{prefix}') AS job_queue_items, "
        "(SELECT COUNT(*) FROM message_queue mq JOIN task t ON "
        "t.message_id = mq.message_id WHERE t.work_id IN (SELECT job_id "
        "FROM job_queue_items WHERE idempotency_key LIKE "
        f"'{prefix}')) AS message_queue, "
        "(SELECT COUNT(*) FROM task WHERE work_id IN (SELECT job_id FROM "
        f"job_queue_items WHERE idempotency_key LIKE '{prefix}')) AS task, "
        "(SELECT COUNT(*) FROM job_locks jl WHERE jl.job_id IN (SELECT "
        "job_id FROM job_queue_items WHERE idempotency_key LIKE "
        f"'{prefix}')) AS job_locks, "
        f"(SELECT COUNT(*) FROM message_queue WHERE instance_id = '{instance_id}') "
        "AS creator_message_queue_all, "
        "(SELECT COUNT(*) FROM message_queue WHERE instance_id = "
        f"'{instance_id}' AND source = 'live-view-interactive') "
        "AS creator_message_queue_notify_lane",
    )
    return rows[0] if rows else {}


def sidecar_session_lookups(
    harness: RealCreatorHarness, instance_ids: list[str]
) -> dict[str, Any]:
    """THE DISCRIMINATOR: the SIDECAR's own session sees the row?

    Built EXACTLY as the sidecar builds it: the sidecar's OWN env (its
    ``ENSEMBLE_DATA_DIR`` and its ``ensemble.json`` resolution) →
    ``EnsembleConfig.load_or_create`` → ``create_postgres_engine`` →
    ``create_instance_repository(engine, create_tables=False)`` →
    ``repo.get(instance_id)`` — the door's own lookup
    (``daemon/services/sidecar_message_lane.py:321-323``).
    """
    assert harness.root is not None
    env = harness.base_env(
        data_dir=harness.root / "sidecar-data", log_dir=harness.root / "logs"
    )
    env["PYTHONPATH"] = str(harness.code_root)
    env["LOOKUP_IDS"] = json.dumps(instance_ids)
    snippet = (
        "import json, os\n"
        "from pathlib import Path\n"
        "from daemon.ensemble_config import EnsembleConfig\n"
        "from daemon.repositories.factory import create_postgres_engine\n"
        "from daemon.repositories import create_instance_repository\n"
        "data_dir = Path(os.environ['ENSEMBLE_DATA_DIR'])\n"
        "ec = EnsembleConfig.load_or_create(data_dir)\n"
        "engine = create_postgres_engine(ec, manager_pool_size=2)\n"
        "repo = create_instance_repository(engine=engine, create_tables=False)\n"
        "out = {'sees_row': {}, 'status_read': {}, 'database': None}\n"
        "with engine.connect() as conn:\n"
        "    out['database'] = conn.exec_driver_sql('SELECT current_database()').scalar()\n"
        "for iid in json.loads(os.environ['LOOKUP_IDS']):\n"
        "    row = repo.get(iid)\n"
        "    out['sees_row'][iid] = row is not None\n"
        "    out['status_read'][iid] = getattr(row, 'status', None) if row is not None else None\n"
        "print(json.dumps(out, default=str))\n"
    )
    proc = subprocess.run(
        [str(harness.venv_python()), "-c", snippet],
        cwd=str(harness.code_root),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if proc.returncode != 0:
        raise E.HarnessError(
            "the sidecar-session lookup failed: " + proc.stderr.strip()[-1500:]
        )
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    terminal = {"completed", "error", "terminated", "failed"}
    payload["predicted_branch"] = {
        iid: (
            "terminal-refusal"
            if str(payload.get("status_read", {}).get(iid) or "") in terminal
            else ("not_found" if not payload.get("sees_row", {}).get(iid) else "enqueue")
        )
        for iid in instance_ids
    }
    return payload


# ─────────────────────────────────────────────────────────────────────
# The views (the REAL public lane)
# ─────────────────────────────────────────────────────────────────────


def publish_view(
    harness: RealCreatorHarness,
    *,
    creator_instance_id: str,
    creator_agent_id: str,
    project_id: str,
    title: str,
    rel_path: str,
) -> dict[str, Any]:
    payload = E.publish_interactive_view(
        harness,
        creator_instance_id=creator_instance_id,
        creator_agent_id=creator_agent_id,
        project_id=project_id,
        title=title,
        questions=[
            {
                "text": "What should the notify harness check?",
                "type": "text",
                "required": True,
                "options": None,
                "recommended": None,
            }
        ],
        rel_path=rel_path,
    )
    harness.created["view_ids"].append(payload["view_id"])
    return payload


def viewer_for(
    harness: RealCreatorHarness, view: dict[str, Any], rel_path: str
) -> tuple[E.Viewer, str, dict[str, Any]]:
    """The REAL public lane: passcode → grant cookie → shell → write token."""
    viewer = E.Viewer("reports", rel_path, harness.sidecar_base)
    posted = viewer.enter_passcode(view["passcode"])
    if not posted.get("set_cookie_present"):
        raise E.HarnessError(f"the passcode POST granted no cookie: {posted}")
    shell = viewer.shell_page()
    bootstrap = shell.pop("_bootstrap", None) or {}
    token = bootstrap.get("token") or view.get("write_token")
    if not token:
        raise E.HarnessError("the served page carried no bootstrap token")
    return viewer, token, {
        "passcode_status": posted.get("status_code"),
        "shell_status": shell.get("status_code"),
        "shell_bytes": shell.get("bytes"),
        "bootstrap_present": shell.get("bootstrap_present"),
        "write_token_sha8": sha8(str(token)),
        "auth_lane": "public-passcode (per-run Fernet key)",
    }


# ─────────────────────────────────────────────────────────────────────
# Phase: up
# ─────────────────────────────────────────────────────────────────────


def phase_up(harness: RealCreatorHarness, state: dict[str, Any]) -> dict[str, Any]:
    """Boot the rig and build every creator + view."""
    assert harness.root is not None
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    state["run_id"] = run_id
    state["started_at"] = now_iso()
    state["tag"] = f"notifyrc-{run_id}"

    # 1. the mock LLM (a child process so the phases can share it)
    mock_log = harness.root / "llm.log"
    mock_proc = harness.spawn(
        "mock",
        [
            str(harness.venv_python()),
            str(Path(__file__).resolve()),
            "--serve-mock",
            "--llm-port",
            str(harness.llm_port),
            "--mock-log",
            str(mock_log),
        ],
        harness.base_env(data_dir=harness.root / "data", log_dir=harness.root / "logs"),
    )
    # wait for the mock to answer
    for _ in range(60):
        try:
            code, _h, _b = E.http_call(
                "GET", f"http://127.0.0.1:{harness.llm_port}/v1/models", timeout=2.0
            )
            if code == 200:
                break
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.25)
    else:
        raise E.HarnessError("the mock LLM never answered /v1/models")
    state["pids"] = {"mock": mock_proc.pid}
    harness.phase("mock_up", pid=mock_proc.pid, port=harness.llm_port)

    # 2. MAIN, then the sidecar (MAIN owns the schema)
    state["main"] = harness.boot_main()
    state["pids"]["main"] = state["main"]["pid"]
    state["sidecar"] = harness.boot_sidecar()
    state["pids"]["sidecar"] = state["sidecar"]["pid"]
    if state["sidecar"].get("degraded"):
        raise E.HarnessError("the sidecar came up degraded")

    api = E.MainApi(harness)
    agent_id = pick_creator_agent(harness)
    state["creator_agent"] = agent_id
    harness.phase("creator_agent", agent_id=agent_id)

    project = api.create_project(f"{state['tag']}-real-creator")
    harness.created["project_ids"].append(project["project_id"])
    state["project_id"] = project["project_id"]

    source = ensure_chat_source(api, harness)
    state["source"] = source

    kind = str(harness.args.creator_kind)
    state["creator_kind"] = kind

    def make_creator(label: str, want_kind: str) -> dict[str, Any]:
        if want_kind == "chat":
            return create_chat_creator(
                api,
                harness,
                source["source_id"],
                label=label,
                agent_id=agent_id,
                external_user_id=f"{state['tag']}-{label}",
            )
        return create_plain_creator(api, harness, label=label, agent_id=agent_id)

    # A — BETWEEN TURNS (its turn must finish before the notify)
    creator_a = make_creator("A", kind)
    state["creator_a"] = creator_a
    sent_a = api.send_message(creator_a["instance_id"], "Answer in one short sentence.")
    state["creator_a_send"] = sent_a
    a_done = wait_for_status(harness, creator_a["instance_id"], ("completed", "error", "failed"), 90.0)
    state["creator_a_after_turn"] = {
        "wait": a_done,
        "measure": measure_instance(harness, creator_a["instance_id"], "A_after_turn"),
    }
    harness.phase(
        "creator_a_after_turn",
        status=a_done.get("status"),
        seconds=a_done.get("elapsed_s"),
    )

    # B — MID TURN (the mock holds its LLM call)
    creator_b = make_creator("B", kind)
    state["creator_b"] = creator_b
    state["creator_b_send"] = api.send_message(
        creator_b["instance_id"], f"Answer in one short sentence. {HOLD_MARKER}"
    )
    b_running = wait_for_status(harness, creator_b["instance_id"], ("running",), 60.0)
    state["creator_b_running"] = {
        "wait": b_running,
        "measure": measure_instance(harness, creator_b["instance_id"], "B_mid_turn"),
    }
    harness.phase("creator_b_running", status=b_running.get("status"))

    # C — SUPERSEDED (the e2e's own mechanism — a supersession ROW)
    creator_c = make_creator("C", kind)
    state["creator_c"] = creator_c
    state["creator_c_supersession"] = insert_supersession(
        harness, creator_c["instance_id"], state["tag"]
    )

    # D — the OTHER kind, driven through a turn (the completed transition
    #     is measured for BOTH kinds)
    other_kind = "plain" if kind == "chat" else "chat"
    creator_d = make_creator("D", other_kind)
    state["creator_d"] = creator_d
    state["creator_d_send"] = api.send_message(
        creator_d["instance_id"], "Answer in one short sentence."
    )
    d_done = wait_for_status(harness, creator_d["instance_id"], ("completed", "error", "failed"), 90.0)
    state["creator_d_after_turn"] = d_done
    harness.phase("creator_d_after_turn", kind=other_kind, status=d_done.get("status"))

    # the views (one per creator + the unknown-creator view)
    views: dict[str, Any] = {}
    for label, creator in (
        ("A", creator_a),
        ("B", creator_b),
        ("C", creator_c),
        ("D", creator_d),
    ):
        rel = f"qa/{state['tag']}-{label}.html"
        view = publish_view(
            harness,
            creator_instance_id=creator["instance_id"],
            creator_agent_id=agent_id,
            project_id=state["project_id"],
            title=f"{state['tag']} {label}",
            rel_path=rel,
        )
        viewer, token, lane = viewer_for(harness, view, rel)
        views[label] = {
            "view_id": view["view_id"],
            "rel_path": rel,
            "write_token": token,
            "question_ids": view["question_ids"],
            "creator_instance_id": creator["instance_id"],
            "creator_kind": creator["kind"],
            "lane": lane,
        }
        harness.phase(
            f"view_{label}",
            view_id=view["view_id"],
            creator=creator["instance_id"],
            token_sha8=sha8(str(token)),
        )
    # the UNKNOWN creator view (a random uuid that is not an instance)
    unknown_id = str(uuid.uuid4())
    rel = f"qa/{state['tag']}-unknown.html"
    view = publish_view(
        harness,
        creator_instance_id=unknown_id,
        creator_agent_id=agent_id,
        project_id=state["project_id"],
        title=f"{state['tag']} unknown",
        rel_path=rel,
    )
    viewer, token, lane = viewer_for(harness, view, rel)
    views["unknown"] = {
        "view_id": view["view_id"],
        "rel_path": rel,
        "write_token": token,
        "question_ids": view["question_ids"],
        "creator_instance_id": unknown_id,
        "creator_kind": "unknown",
        "lane": lane,
    }
    harness.phase("view_unknown", view_id=view["view_id"], creator=unknown_id)
    state["views"] = views

    # the instance census (the never-spawn fence's baseline)
    state["instances_at_start"] = count_run_instances(harness, state)
    state["up_finished_at"] = now_iso()
    return state


def wait_for_status(
    harness: RealCreatorHarness,
    instance_id: str,
    wanted: tuple[str, ...],
    deadline_s: float,
) -> dict[str, Any]:
    """Poll the daemon's own view until the status is one of ``wanted``."""
    started = time.monotonic()
    last = None
    while time.monotonic() - started < deadline_s:
        try:
            code, _h, body = E.http_call(
                "GET", f"{harness.main_base}/api/instances/{instance_id}", timeout=15.0
            )
            if code == 200:
                payload = json.loads(body)
                last = payload.get("status")
                if last in wanted:
                    return {
                        "status": last,
                        "elapsed_s": round(time.monotonic() - started, 2),
                        "reached": True,
                    }
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.75)
    return {
        "status": last,
        "elapsed_s": round(time.monotonic() - started, 2),
        "reached": False,
        "wanted": list(wanted),
    }


def insert_supersession(
    harness: RealCreatorHarness, predecessor_id: str, tag: str
) -> dict[str, Any]:
    """The e2e's own supersession mechanism (a ``instance_supersessions`` ROW).

    The reference harness writes the row directly
    (``live_view_notify_delivery_e2e.py:3810-3847``); the fence reads it
    BY ROW EXISTENCE (``daemon/services/supersession.py:1151``).
    """
    successor_id = str(uuid.uuid4())
    row_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    sql = (
        "INSERT INTO instance_supersessions "
        "(id, created_at, predecessor_instance_id, successor_instance_id, "
        "binding_source_id, binding_external_user_id, status) VALUES ("
        f"'{row_id}', '{now}', '{predecessor_id}', '{successor_id}', "
        f"'{tag}', '{tag}', 'pending')"
    )
    env = {
        k: harness.env_values[k]
        for k in (
            "POSTGRES_HOST",
            "POSTGRES_PORT",
            "POSTGRES_DB",
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
        )
    }
    snippet = (
        "import os, psycopg\n"
        "conn = psycopg.connect(host=os.environ['POSTGRES_HOST'], "
        "port=os.environ['POSTGRES_PORT'], dbname=os.environ['POSTGRES_DB'], "
        "user=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'])\n"
        "conn.execute(" + repr(sql) + ")\n"
        "conn.commit()\n"
        "conn.close()\n"
        "print('ok')\n"
    )
    proc = subprocess.run(
        [str(harness.venv_python()), "-c", snippet],
        env={**env, "PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise E.HarnessError("supersession insert failed: " + proc.stderr.strip()[-800:])
    harness.created["supersession_ids"].append(row_id)
    return {
        "supersession_id": row_id,
        "predecessor_instance_id": predecessor_id,
        "successor_instance_id": successor_id,
        "status": "pending",
    }


def count_run_instances(harness: RealCreatorHarness, state: dict[str, Any]) -> int:
    """The instance census for this run (the never-spawn fence)."""
    rows = E.db_query(
        harness,
        "SELECT COUNT(*) AS c FROM instances WHERE created_at >= "
        f"'{state.get('started_at', '1970-01-01')}'",
    )
    return int(rows[0]["c"]) if rows else 0


# ─────────────────────────────────────────────────────────────────────
# Phase: red — the notify sequence
# ─────────────────────────────────────────────────────────────────────


def phase_red(harness: RealCreatorHarness, state: dict[str, Any]) -> dict[str, Any]:
    """The notify sequence: B (mid-turn) → A (between-turns) → C → unknown."""
    views = state["views"]
    sequence = ["B", "A", "C", "unknown"]
    results: dict[str, Any] = {}

    for label in sequence:
        view = views[label]
        creator_id = view["creator_instance_id"]
        before = notify_lane_rows(harness, view["view_id"], creator_id)
        harness.stream_write("lane-counts", {"label": label, "phase": "before", "counts": before})
        answer = api_post(
            f"{harness.sidecar_base}/views/public/interactive/{view['view_id']}/answer",
            {"X-View-Write-Token": view["write_token"]},
            {
                "question_id": view["question_ids"][0],
                "value": f"harness answer for {label}",
            },
        )
        t0 = time.time()
        notify = api_post(
            f"{harness.sidecar_base}/views/public/interactive/{view['view_id']}/notify",
            {"X-View-Write-Token": view["write_token"]},
            {"message": f"notify-real-creator {label}"},
        )
        after = notify_lane_rows(harness, view["view_id"], creator_id)
        harness.stream_write("lane-counts", {"label": label, "phase": "after", "counts": after})
        measure = measure_instance(harness, creator_id, label)
        log_lines = sidecar_log_lines(
            harness, creator_id, since=t0 - 2.0, until=time.time() + 2.0
        )
        stamp = E.notify_stamp_state(harness, view["view_id"])
        results[label] = {
            "label": label,
            "creator_instance_id": creator_id,
            "creator_kind": view["creator_kind"],
            "view_id": view["view_id"],
            "answer": answer,
            "notify": notify,
            "lane_before": before,
            "lane_after": after,
            "measure": measure,
            "sidecar_log_lines": log_lines,
            "notify_stamp_state": stamp,
            "auth_lane": view["lane"],
        }
        harness.phase(
            f"notify_{label}",
            status_code=notify["status_code"],
            creator_signal=(
                notify["body"].get("creator_signal")
                if isinstance(notify["body"], dict)
                else None
            ),
            creator_instance_status=(
                notify["body"].get("creator_instance_status")
                if isinstance(notify["body"], dict)
                else None
            ),
            notify_lane_rows=after.get("creator_message_queue_notify_lane"),
        )

    # release B (the mid-turn creator) and let its turn finish
    release = {}
    try:
        code, _h, body = E.http_call(
            "POST",
            f"http://127.0.0.1:{harness.llm_port}/control/release",
            json_body={},
            timeout=10.0,
        )
        release = {"status_code": code}
    except Exception as exc:  # noqa: BLE001
        release = {"error": f"{type(exc).__name__}: {exc}"}
    b_id = state["creator_b"]["instance_id"]
    b_view = views["B"]["view_id"]
    b_done = wait_for_status(harness, b_id, ("completed", "error", "failed"), 90.0)
    b_measure = measure_instance(harness, b_id, "B_after_turn")
    b_rows = E.job_rows(harness, b_view)
    b_messages = E.message_queue_rows(harness, b_view)
    results["B"]["release"] = release
    results["B"]["after_turn"] = {
        "wait": b_done,
        "measure": b_measure,
        "job_rows": b_rows,
        "message_queue_rows": b_messages,
    }
    harness.phase("creator_b_after_turn", status=b_done.get("status"))

    # A — is the between-turns creator woken on the SAME instance?
    a_id = state["creator_a"]["instance_id"]
    a_running = wait_for_status(harness, a_id, ("running",), 15.0)
    # Only a WOKEN creator can finish; polling a still-completed one
    # would just burn 60 s of the wave budget.
    a_final = (
        wait_for_status(harness, a_id, ("completed", "error", "failed"), 60.0)
        if a_running.get("reached")
        else {"status": a_running.get("status"), "reached": False, "skipped": "never woke"}
    )
    a_measure = measure_instance(harness, a_id, "A_after_notify")
    results["A"]["after_notify"] = {
        "running": a_running,
        "final": a_final,
        "measure": a_measure,
    }
    harness.phase(
        "creator_a_after_notify",
        running=a_running.get("status"),
        final=a_final.get("status"),
    )

    # the never-spawn fence's census
    state["instances_at_end"] = count_run_instances(harness, state)
    results["instances_at_start"] = state.get("instances_at_start")
    results["instances_at_end"] = state.get("instances_at_end")

    # THE DISCRIMINATOR — the sidecar's own session
    lookups = sidecar_session_lookups(
        harness,
        [
            state["creator_a"]["instance_id"],
            state["creator_b"]["instance_id"],
            state["creator_c"]["instance_id"],
        ],
    )
    results["sidecar_session"] = lookups
    harness.phase(
        "sidecar_session",
        sees_row=lookups.get("sees_row"),
        status_read=lookups.get("status_read"),
        predicted=lookups.get("predicted_branch"),
        database=lookups.get("database"),
    )
    return results


def sidecar_log_lines(
    harness: RealCreatorHarness, creator_id: str, *, since: float, until: float
) -> list[str]:
    """The sidecar's own log lines around the notify (creator/creator/refused)."""
    assert harness.root is not None
    path = harness.root / "logs" / "sidecar.log"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    needles = ("creator", "refused", "terminal", "not_found", creator_id[:8])
    out: list[str] = []
    for line in text.splitlines():
        if any(n in line for n in needles):
            out.append(line[-400:])
    return out[-40:]


# ─────────────────────────────────────────────────────────────────────
# Verdicts
# ─────────────────────────────────────────────────────────────────────


def compute_verdicts(
    results: dict[str, Any], state: dict[str, Any]
) -> dict[str, Any]:
    """BOTH verdicts — computed, printed, honest."""

    def body(label: str) -> dict[str, Any]:
        payload = results.get(label, {})
        notify = payload.get("notify", {})
        b = notify.get("body")
        return b if isinstance(b, dict) else {}

    a_body = body("A")
    b_body = body("B")
    c_body = body("C")
    u_body = body("unknown")

    def status_of(payload: dict[str, Any]) -> Any:
        notify = (payload or {}).get("notify") or {}
        return notify.get("status_code")

    def reached(payload: dict[str, Any], key: str) -> bool:
        step = ((payload or {}).get("after_notify") or {}).get(key) or {}
        return bool(step.get("reached"))

    def final_status(payload: dict[str, Any]) -> Any:
        step = ((payload or {}).get("after_notify") or {}).get("final") or {}
        return step.get("status")

    def lane(payload: dict[str, Any]) -> Any:
        return (payload.get("lane_after") or {}).get("creator_message_queue_notify_lane")

    a_lane = lane(results.get("A", {}))
    b_lane = lane(results.get("B", {}))
    a_running = reached(results.get("A", {}), "running")
    a_final = final_status(results.get("A", {}))
    instances_unchanged = (
        results.get("instances_at_start") is not None
        and results.get("instances_at_end") == results.get("instances_at_start")
    )

    today_checks = {
        "A_between_turns_503_terminal": (
            status_of(results.get("A", {})) == 503
            and a_body.get("creator_instance_status") == "terminal"
        ),
        "A_zero_notify_lane_rows": (a_lane == 0),
        "B_midturn_200_queued": (
            status_of(results.get("B", {})) == 200
            and b_body.get("creator_signal") == "queued"
        ),
        "B_at_least_one_row": isinstance(b_lane, int) and b_lane >= 1,
        "C_refused": status_of(results.get("C", {})) == 503,
        "unknown_refused_not_found": (
            status_of(results.get("unknown", {})) == 503
            and u_body.get("creator_instance_status") == "not_found"
        ),
    }
    required_checks = {
        "A_between_turns_200_committed": (
            status_of(results.get("A", {})) == 200
            and a_body.get("committed") is True
        ),
        "A_at_least_one_row": isinstance(a_lane, int) and a_lane >= 1,
        "A_woken_same_instance": a_running and (a_final in {"completed", "error", "failed"}),
        "never_spawn_instance_count_unchanged": instances_unchanged,
        "B_midturn_200_queued": (
            status_of(results.get("B", {})) == 200
            and b_body.get("creator_signal") == "queued"
        ),
        "B_at_least_one_row": isinstance(b_lane, int) and b_lane >= 1,
        "C_refused": status_of(results.get("C", {})) == 503,
        "unknown_refused_not_found": (
            status_of(results.get("unknown", {})) == 503
            and u_body.get("creator_instance_status") == "not_found"
        ),
    }
    today_pass = all(today_checks.values())
    required_pass = all(required_checks.values())
    return {
        "today": {
            "pass": today_pass,
            "checks": today_checks,
            "note": "characterization of the CURRENT door behaviour",
        },
        "required": {
            "pass": required_pass,
            "checks": required_checks,
            "note": "the Emperor's required behaviour (a completed creator is woken)",
        },
        "observed": {
            "A_status_code": status_of(results.get("A", {})),
            "A_body": a_body,
            "A_notify_lane_rows": a_lane,
            "A_woke_status_running": a_running,
            "A_final_status": a_final,
            "B_status_code": status_of(results.get("B", {})),
            "B_body": b_body,
            "B_notify_lane_rows": b_lane,
            "C_status_code": status_of(results.get("C", {})),
            "C_body": c_body,
            "C_creator_instance_status": c_body.get("creator_instance_status"),
            "unknown_status_code": status_of(results.get("unknown", {})),
            "unknown_body": u_body,
            "instances_at_start": results.get("instances_at_start"),
            "instances_at_end": results.get("instances_at_end"),
        },
    }


# ─────────────────────────────────────────────────────────────────────
# Phase: down — the teardown
# ─────────────────────────────────────────────────────────────────────


def phase_down(
    harness: RealCreatorHarness, state: dict[str, Any], *, keep: bool
) -> dict[str, Any]:
    """Kill the RECORDED pids (cmdline-checked) and delete ONLY our rows."""
    wave_root = str(harness.root or state.get("wave_root") or "")
    kills: list[dict[str, Any]] = []
    for name in ("sidecar", "main", "mock"):
        pid = (state.get("pids") or {}).get(name)
        if not pid:
            continue
        kills.append({"name": name, **kill_recorded(int(pid), wave_root)})

    instance_ids = list(state.get("created_instance_ids") or harness.created["instance_ids"])
    view_ids = list(harness.created["view_ids"])
    project_ids = list(harness.created["project_ids"])
    source_ids = list(harness.created["source_ids"])
    supersession_ids = list(harness.created["supersession_ids"])

    def in_list(values: list[str]) -> str:
        return ", ".join(f"'{v}'" for v in values) if values else "''"

    statements: list[tuple[str, str]] = []
    if view_ids:
        vid = in_list(view_ids)
        statements.append(("live_view_interactive_view_notify_state", f"DELETE FROM live_view_interactive_view_notify_state WHERE view_id IN ({vid})"))
        statements.append(("live_view_interactive_commits", f"DELETE FROM live_view_interactive_commits WHERE view_id IN ({vid})"))
        statements.append(("live_view_interactive_answers", f"DELETE FROM live_view_interactive_answers WHERE view_id IN ({vid})"))
        statements.append(("live_view_interactive_question_details", f"DELETE FROM live_view_interactive_question_details WHERE view_id IN ({vid})"))
        statements.append(("live_view_interactive_question_embeds", f"DELETE FROM live_view_interactive_question_embeds WHERE view_id IN ({vid})"))
        statements.append(("live_view_interactive_questions", f"DELETE FROM live_view_interactive_questions WHERE view_id IN ({vid})"))
        statements.append(("live_view_interactive_views", f"DELETE FROM live_view_interactive_views WHERE id IN ({vid})"))
    if instance_ids:
        iid = in_list(instance_ids)
        patterns = ", ".join(f"'qa-notify:{v}:%'" for v in view_ids) if view_ids else "''"
        statements.append(("job_locks", f"DELETE FROM job_locks WHERE job_id IN (SELECT job_id FROM job_queue_items WHERE instance_id IN ({iid}))"))
        statements.append(("job_queue_items", f"DELETE FROM job_queue_items WHERE instance_id IN ({iid}) OR idempotency_key LIKE ANY (ARRAY[{patterns}])"))
        statements.append(("task", f"DELETE FROM task WHERE instance_id IN ({iid})"))
        statements.append(("message_queue", f"DELETE FROM message_queue WHERE instance_id IN ({iid})"))
        statements.append(("instance_supersessions", f"DELETE FROM instance_supersessions WHERE predecessor_instance_id IN ({iid}) OR id IN ({in_list(supersession_ids)})"))
        statements.append(("instance_mappings", f"DELETE FROM instance_mappings WHERE agent_instance_id IN ({iid})"))
        statements.append(("instances", f"DELETE FROM instances WHERE instance_id IN ({iid})"))
    if project_ids:
        statements.append(("projects", f"DELETE FROM projects WHERE project_id IN ({in_list(project_ids)})"))
    if source_ids:
        statements.append(("source_configs", f"DELETE FROM source_configs WHERE source_id IN ({in_list(source_ids)})"))

    counts: dict[str, Any] = {}
    try:
        counts = db_exec(harness, statements)
    except Exception as exc:  # noqa: BLE001
        counts = {"_error": f"{type(exc).__name__}: {exc}"}

    fence = {"removed": False}
    if not keep:
        try:
            fence = harness.cleanup_fence()
        except Exception as exc:  # noqa: BLE001
            fence = {"removed": False, "error": f"{type(exc).__name__}: {exc}"}
    else:
        harness.phase("kept", wave_root=str(harness.root))
    return {"kills": kills, "deleted_counts": counts, "fence": fence}


# ─────────────────────────────────────────────────────────────────────
# State file (the split phases)
# ─────────────────────────────────────────────────────────────────────


def state_path(harness: RealCreatorHarness) -> Path:
    assert harness.root is not None
    return harness.root / "state.json"


def save_state(harness: RealCreatorHarness, state: dict[str, Any]) -> None:
    path = state_path(harness)
    path.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")
    pointer = {
        "wave_root": str(harness.root),
        "state": str(path),
        "updated_at": now_iso(),
    }
    POINTER_PATH.write_text(json.dumps(pointer, indent=2), encoding="utf-8")


def load_state() -> tuple[Path, dict[str, Any]]:
    """Find the wave root (the pointer first, then the explicit flag)."""
    if POINTER_PATH.exists():
        try:
            pointer = json.loads(POINTER_PATH.read_text())
            root = Path(pointer["wave_root"])
            path = Path(pointer.get("state") or (root / "state.json"))
            if path.exists():
                return root, json.loads(path.read_text())
        except Exception:  # noqa: BLE001
            pass
    raise E.HarnessError(
        f"no wave state found ({POINTER_PATH} is missing or stale) — run the 'up' phase first"
    )


def wave_lock():
    """THIS harness's own wave lock (the reference e2e's lock is NEVER taken)."""
    handle = open(LOCK_PATH, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise E.HarnessError(
            f"another notify-real-creator wave holds {LOCK_PATH}: {exc}"
        ) from exc
    return handle


def _install_signal_handlers() -> None:
    """SIGTERM/SIGINT → SystemExit so the ``finally`` teardown still runs.

    The wrapper's watchdog terminates this process on its 290 s cap; a
    bare SIGTERM would skip the teardown and leak the MAIN/sidecar
    children (they are in their own sessions — the group signal never
    reaches them).
    """

    def _handler(signum: int, _frame: Any) -> None:
        raise SystemExit(128 + signum)

    for signum in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(signum, _handler)
        except (ValueError, OSError):
            pass


# ─────────────────────────────────────────────────────────────────────
# The runner
# ─────────────────────────────────────────────────────────────────────


def run(args: argparse.Namespace) -> int:
    phase = str(args.phase)
    harness = RealCreatorHarness(args)
    _install_signal_handlers()

    if phase == "up":
        with wave_lock():
            preflight = preflight_ports(
                {"main": harness.main_port, "sidecar": harness.sidecar_port, "llm": harness.llm_port}
            )
            if preflight["refused"]:
                raise E.HarnessError(
                    "a required address is already LISTEN: "
                    + json.dumps(preflight["conflicts"])
                )
            ok, why = E.check_disk_backstop()
            if not ok:
                raise E.HarnessError(why)
            harness.make_fence()
            harness.evidence_dir = Path(args.evidence_dir) if args.evidence_dir else harness.root / "evidence"
            harness.evidence_dir.mkdir(parents=True, exist_ok=True)
            harness.load_env()
            state: dict[str, Any] = {
                "wave_root": str(harness.root),
                "pids": {},
                "created_instance_ids": [],
                "created_view_ids": [],
            }
            try:
                state = phase_up(harness, state)
                harness.created["instance_ids"] = [
                    state["creator_a"]["instance_id"],
                    state["creator_b"]["instance_id"],
                    state["creator_c"]["instance_id"],
                    state["creator_d"]["instance_id"],
                ]
                state["created_instance_ids"] = list(harness.created["instance_ids"])
                state["created_view_ids"] = list(harness.created["view_ids"])
                state["created_project_ids"] = list(harness.created["project_ids"])
                state["created_source_ids"] = list(harness.created["source_ids"])
                state["created_supersession_ids"] = list(harness.created["supersession_ids"])
                save_state(harness, state)
                harness.phase("up_done", wave_root=str(harness.root))
                print(f"[up] wave root: {harness.root}", flush=True)
                return 0
            except BaseException:
                # The up phase failed (Exception OR the watchdog's
                # SystemExit) — tear the rig down (the same fences).
                try:
                    state.setdefault("pids", {})
                    state["created_instance_ids"] = list(harness.created["instance_ids"])
                    state["created_view_ids"] = list(harness.created["view_ids"])
                    state["created_project_ids"] = list(harness.created["project_ids"])
                    state["created_source_ids"] = list(harness.created["source_ids"])
                    state["created_supersession_ids"] = list(harness.created["supersession_ids"])
                    phase_down(harness, state, keep=bool(args.keep))
                except Exception as exc:  # noqa: BLE001
                    print(f"[up] teardown after failure: {exc}", file=sys.stderr)
                raise

    if phase in {"red", "down"}:
        root, state = load_state()
        harness.root = root
        harness.evidence_dir = (
            Path(args.evidence_dir) if args.evidence_dir else root / "evidence"
        )
        harness.evidence_dir.mkdir(parents=True, exist_ok=True)
        harness.load_env()
        harness.created["instance_ids"] = list(state.get("created_instance_ids") or [])
        harness.created["view_ids"] = list(state.get("created_view_ids") or [])
        harness.created["project_ids"] = list(state.get("created_project_ids") or [])
        harness.created["source_ids"] = list(state.get("created_source_ids") or [])
        harness.created["supersession_ids"] = list(state.get("created_supersession_ids") or [])
        if phase == "red":
            results = phase_red(harness, state)
            verdicts = compute_verdicts(results, state)
            evidence = {
                "run_id": state.get("run_id"),
                "wave_root": str(root),
                "creator_kind": state.get("creator_kind"),
                "creator_agent": state.get("creator_agent"),
                "creator_paths": {
                    "A": (state.get("creator_a") or {}).get("path"),
                    "B": (state.get("creator_b") or {}).get("path"),
                    "C": (state.get("creator_c") or {}).get("path"),
                    "D": (state.get("creator_d") or {}).get("path"),
                },
                "auth_lane": "public-passcode (per-run Fernet key)",
                "ports": {
                    "main": harness.main_port,
                    "sidecar": harness.sidecar_port,
                    "llm": harness.llm_port,
                },
                "port_guard": harness.port_guard,
                "harness_runtime_s": round(time.monotonic() - harness._run_start, 1),
                "results": results,
                "verdicts": verdicts,
                "timeline": harness.timeline,
            }
            out = harness.evidence_dir / "evidence.json"
            out.write_text(json.dumps(evidence, indent=2, default=str), encoding="utf-8")
            print_summary(evidence, verdicts, harness)
            state["results"] = results
            state["verdicts"] = verdicts
            save_state(harness, state)
            expect = str(args.expect)
            if expect == "today":
                rc = 0 if verdicts["today"]["pass"] else 1
            else:
                rc = 0 if verdicts["required"]["pass"] else 1
            print(f"HARNESS VERDICT: {'PASS' if rc == 0 else 'FAIL'} (expect={expect})", flush=True)
            return rc
        # down
        teardown = phase_down(harness, state, keep=bool(args.keep))
        harness.phase("down_done", deleted=teardown.get("deleted_counts"))
        print(json.dumps(teardown, indent=2, default=str), flush=True)
        try:
            POINTER_PATH.unlink()
        except OSError:
            pass
        return 0

    # all
    with wave_lock():
        preflight = preflight_ports(
            {"main": harness.main_port, "sidecar": harness.sidecar_port, "llm": harness.llm_port}
        )
        if preflight["refused"]:
            raise E.HarnessError(
                "a required address is already LISTEN: "
                + json.dumps(preflight["conflicts"])
            )
        ok, why = E.check_disk_backstop()
        if not ok:
            raise E.HarnessError(why)
        harness.make_fence()
        harness.evidence_dir = Path(args.evidence_dir) if args.evidence_dir else harness.root / "evidence"
        harness.evidence_dir.mkdir(parents=True, exist_ok=True)
        harness.load_env()
        state = {
            "wave_root": str(harness.root),
            "pids": {},
            "created_instance_ids": [],
            "created_view_ids": [],
        }
        rc = 1
        try:
            state = phase_up(harness, state)
            harness.created["instance_ids"] = [
                state["creator_a"]["instance_id"],
                state["creator_b"]["instance_id"],
                state["creator_c"]["instance_id"],
                state["creator_d"]["instance_id"],
            ]
            state["created_instance_ids"] = list(harness.created["instance_ids"])
            state["created_view_ids"] = list(harness.created["view_ids"])
            state["created_project_ids"] = list(harness.created["project_ids"])
            state["created_source_ids"] = list(harness.created["source_ids"])
            state["created_supersession_ids"] = list(harness.created["supersession_ids"])
            save_state(harness, state)
            results = phase_red(harness, state)
            verdicts = compute_verdicts(results, state)
            evidence = {
                "run_id": state.get("run_id"),
                "wave_root": str(harness.root),
                "creator_kind": state.get("creator_kind"),
                "creator_agent": state.get("creator_agent"),
                "creator_paths": {
                    "A": (state.get("creator_a") or {}).get("path"),
                    "B": (state.get("creator_b") or {}).get("path"),
                    "C": (state.get("creator_c") or {}).get("path"),
                    "D": (state.get("creator_d") or {}).get("path"),
                },
                "auth_lane": "public-passcode (per-run Fernet key)",
                "ports": {
                    "main": harness.main_port,
                    "sidecar": harness.sidecar_port,
                    "llm": harness.llm_port,
                },
                "port_guard": harness.port_guard,
                "harness_runtime_s": round(time.monotonic() - harness._run_start, 1),
                "results": results,
                "verdicts": verdicts,
                "timeline": harness.timeline,
            }
            (harness.evidence_dir / "evidence.json").write_text(
                json.dumps(evidence, indent=2, default=str), encoding="utf-8"
            )
            print_summary(evidence, verdicts, harness)
            expect = str(args.expect)
            if expect == "today":
                rc = 0 if verdicts["today"]["pass"] else 1
            else:
                rc = 0 if verdicts["required"]["pass"] else 1
            print(f"HARNESS VERDICT: {'PASS' if rc == 0 else 'FAIL'} (expect={expect})", flush=True)
        finally:
            try:
                teardown = phase_down(harness, state, keep=bool(args.keep))
                harness.phase("down_done", deleted=teardown.get("deleted_counts"))
                print("[teardown] " + json.dumps(teardown.get("deleted_counts"), default=str), flush=True)
            except Exception as exc:  # noqa: BLE001
                print(f"[teardown] FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
            try:
                POINTER_PATH.unlink()
            except OSError:
                pass
        return rc


def print_summary(
    evidence: dict[str, Any], verdicts: dict[str, Any], harness: RealCreatorHarness
) -> None:
    """The human summary — A's and B's request/response VERBATIM."""
    results = evidence.get("results", {})
    print("", flush=True)
    print("=== notify-real-creator RED harness — summary ===", flush=True)
    print(f"creator kind      : {evidence.get('creator_kind')}", flush=True)
    print(f"creator agent     : {evidence.get('creator_agent')}", flush=True)
    print(f"creator paths     : {json.dumps(evidence.get('creator_paths'))}", flush=True)
    print(f"auth lane         : {evidence.get('auth_lane')}", flush=True)
    print(f"harness runtime   : {evidence.get('harness_runtime_s')}s", flush=True)
    for label in ("A", "B", "C", "unknown"):
        payload = results.get(label, {})
        notify = payload.get("notify", {})
        body = notify.get("body")
        print("", flush=True)
        print(f"--- {label} ({payload.get('creator_kind')}) creator={payload.get('creator_instance_id')}", flush=True)
        print(
            "request: "
            + json.dumps(
                {
                    "method": (notify.get("request") or {}).get("method"),
                    "url": (notify.get("request") or {}).get("url"),
                    "headers": (notify.get("request") or {}).get("headers"),
                    "body": (notify.get("request") or {}).get("body"),
                },
                default=str,
            ),
            flush=True,
        )
        print(f"response status: {notify.get('status_code')}", flush=True)
        print("response body: " + json.dumps(body, indent=2, default=str), flush=True)
        print(
            "lane rows (before/after): "
            + json.dumps(
                {
                    "before": payload.get("lane_before"),
                    "after": payload.get("lane_after"),
                },
                default=str,
            ),
            flush=True,
        )
        measure = payload.get("measure") or {}
        print(
            "measured row: "
            + json.dumps(measure.get("row"), default=str),
            flush=True,
        )
        after_turn = payload.get("after_turn")
        if after_turn:
            print(
                "after_turn (consumed rows): "
                + json.dumps(
                    {
                        "wait": after_turn.get("wait"),
                        "job_rows": after_turn.get("job_rows"),
                        "message_queue_rows": after_turn.get("message_queue_rows"),
                    },
                    default=str,
                ),
                flush=True,
            )
        after_notify = payload.get("after_notify")
        if after_notify:
            print(
                "after_notify: "
                + json.dumps(
                    {
                        "running": after_notify.get("running"),
                        "final": after_notify.get("final"),
                    },
                    default=str,
                ),
                flush=True,
            )
    print("", flush=True)
    print("sidecar session: " + json.dumps(results.get("sidecar_session"), indent=2, default=str), flush=True)
    print("verdict today   : " + json.dumps(verdicts.get("today"), indent=2, default=str), flush=True)
    print("verdict required: " + json.dumps(verdicts.get("required"), indent=2, default=str), flush=True)


# ─────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="live_view_notify_real_creator",
        description=(
            "Fenced real-boot RED harness for the sidecar /notify door against a "
            "REAL daemon-created creator (completed vs running)."
        ),
    )
    parser.add_argument(
        "--phase", choices=["all", "up", "red", "down"], default="all",
        help="all (default) = up → red → down",
    )
    parser.add_argument(
        "--creator-kind", choices=["chat", "plain"], default="chat",
        help="the creator kind for A/B/C (default chat); D is always the other kind",
    )
    parser.add_argument(
        "--expect", choices=["both", "required", "today"], default="both",
        help="both|required (default) → the required verdict's rc; today → today's rc",
    )
    parser.add_argument("--sidecar-port", type=int, default=DEFAULT_SIDECAR_PORT)
    parser.add_argument("--main-port", type=int, default=DEFAULT_MAIN_PORT)
    parser.add_argument("--llm-port", type=int, default=DEFAULT_LLM_PORT)
    parser.add_argument("--evidence-dir", default="", help="default <wave>/evidence")
    parser.add_argument("--keep", action="store_true", help="keep the wave root")
    parser.add_argument(
        "--serve-mock", action="store_true", help="internal: run the mock LLM and exit"
    )
    parser.add_argument("--mock-log", default="", help="internal: the mock's call log")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(argv if argv is not None else sys.argv[1:]))
    if args.serve_mock:
        log_path = Path(args.mock_log) if args.mock_log else Path("/tmp/notifyrc-mock.log")
        return serve_mock(int(args.llm_port), log_path)
    try:
        return run(args)
    except E.HarnessError as exc:
        print(f"HARNESS ERROR: {exc}", file=sys.stderr, flush=True)
        return getattr(exc, "exit_code", 1)
    except Exception as exc:  # noqa: BLE001
        print(f"UNEXPECTED ERROR: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
