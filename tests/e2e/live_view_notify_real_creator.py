#!/usr/bin/env python3
"""FENCED REAL-BOOT GREEN HARNESS — the sidecar ``/notify`` door against a
REAL, daemon-created creator.

WHAT THIS PROVES (the Emperor's required behaviour, 2026-12-18)
-----------------------------------------------------------------
A creator that is ``completed`` (BETWEEN TURNS) is LIVE-BUT-IDLE. It must
be woken through the SAME enqueue path the ensemble FE uses — MAIN's
``POST /api/instances/{id}/messages`` revives a terminal instance
(``daemon/services/instance_messaging.py:3363-3400``) — and the sidecar's
``POST /views/public/interactive/{view_id}/notify`` door must do the same
for a chat-bound creator.

POST-FIX (commit ``61bfb4ccd``, the product fix this harness MEASURES):
the door gate is DELETED — ``daemon/services/sidecar_message_lane.py``
no longer carries ``TERMINAL_CREATOR_STATUSES`` and the router's
``creator_instance_terminal`` mapping is gone. The SHARED lane is the
SOLE wake/refuse authority (FE parity): refused = not-found + superseded
ONLY. The revive prelude is DB-only — the SIDECAR flips ``status →
running`` and writes the PENDING Task + MessageQueue + JobItem trio;
MAIN claims it via its DB-poll claim path (``claim_pending_task`` +
``EligiblePendingSweepService`` backstop) and the sidecar's
``safe_notify_all_pools`` is a NO-OP (pre-existing wake gap) ⇒ EXPECT a
poll-interval latency between the PENDING write and MAIN's claim.
THIS HARNESS MEASURES THAT LATENCY (it does not assume it).

THE HARNESS MEASURES BOTH VERDICTS (both are printed, both are honest):

``today``      (PRE-FIX CHARACTERIZATION — EXPECTED TO FAIL ON A
               post-fix; kept so nobody misreads the green) — PASS iff
               A(between-turns) → 503 ``creator_instance_status:"terminal"``
               AND zero notify-lane ``message_queue`` rows for A; B(mid-turn)
               → 200 ``creator_signal:"queued"`` with ≥1 notify-lane row;
               C(superseded) → refused; unknown → refused (``not_found``).

``required``   (the Emperor's behaviour) — PASS iff A(between-turns) →
               200 ``committed:true`` AND ≥1 notify-lane ``message_queue``
               row for A AND A is woken on the SAME instance (status →
               running → completed) AND the instance count for the run is
               unchanged (the never-spawn fence intact) AND the
               consumed/``assistant_after``/``notify_text_in_turn`` proof
               holds for A; the rest as in ``today``. With
               ``--extra-terminal-leg`` the E-leg checks (an ``error``/
               ``failed`` creator, driven through the daemon, woken by
               the same door) join ``required``.

WAKE-LATENCY INSTRUMENTATION (for A, and E when enabled)
--------------------------------------------------------
For each woken creator the harness records UTC timestamps (ms precision
at the 0.25 s poll cadence) for ``notify_sent_at`` (just before the
POST), ``response_at``, ``status_running_at`` (first ``running`` — the
DB row is polled every 0.25 s by ONE dedicated poller subprocess),
``task_claimed_at`` (the PENDING Task — ``work_id == job_id`` — leaves
``pending``; ``task.started_at`` is the claim stamp), ``turn_start_at``
(the mock LLM receives a request whose prompt carries the notify
marker), ``turn_end_at`` (the creator back to a terminal status). The
four deltas (notify→running, notify→claim, notify→turn_start,
notify→turn_end) are reported, and MAIN's log is grepped for the
claim/sweep line carrying the task/work id.

Exit code: ``--expect both|required`` → the ``required`` verdict (the
GREEN gate; on a PRE-FIX tree it is RED ⇒ rc 1); ``--expect today`` →
the pre-fix characterization verdict.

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
relaxing the 5-minute cap.  ``park`` = everything ``red`` does EXCEPT the
notifies: it boots the rig, writes ``<wave>/park.json`` (the coordinates
a browser worker needs), prints ``PARKED <path>``, waits for
``<wave>/release`` (poll 1 s, max 180 s), then runs the normal teardown
(exit 0 on release, exit 2 on expiry).  ``--extra-terminal-leg`` adds the
E creator.

THE SPLIT-PHASE CAVEAT (measured 2026-12-19): the split phases only work
where the harness's PARENT process group survives the phase exit — the
daemons are spawned with ``start_new_session=True``, but a systemd unit
with ``KillMode=control-group`` (the sandboxed execution environment)
takes the whole cgroup down with the phase → the next phase cannot reach
the daemons.  The single-process ``all`` flow has no such exposure, and
``park`` is SELF-CONTAINED (it boots its own rig) for the same reason.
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

#: The marker that makes the mock return HTTP 500 (the leg-E failed
#: turn: the creator is driven into ``error``/``failed`` THROUGH the
#: daemon — never by a row edit).
FAIL_MARKER = "[[FAIL]]"

#: The notify note prefix — the per-creator marker the mock watches for
#: (``notify-real-creator A`` lands verbatim inside the §7 fence's
#: ``Viewer note:`` line of the lane message).
NOTIFY_NOTE_PREFIX = "notify-real-creator"

#: The wake-timeline poll cadence (the ≤0.5 s contract; 0.25 s).
WAKE_POLL_S = 0.25

#: The wake-timeline deadline (the queue-admission poll interval plus
#: the shared dev DB's admission backlog plus one full turn). The
#: poller runs in the BACKGROUND (the harness joins it at the end), so
#: a long admission latency does not eat the wave's wall clock.
WAKE_DEADLINE_S = 120.0

#: The park release-wait cap (must fit the 290 s watchdog with the boot).
PARK_RELEASE_TIMEOUT_S = 180.0

#: The creator states a wake proof may end in.
WAKE_FINAL_STATES = ("completed", "error", "failed")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha8(value: str) -> str:
    return E.sha8(value)


# ─────────────────────────────────────────────────────────────────────
# The mock LLM (a child process of this module — ``--serve-mock``)
# ─────────────────────────────────────────────────────────────────────


class _MockState:
    """The mock server's process-wide state."""

    def __init__(self, log_path: Path, markers: list[str] | None = None) -> None:
        self.log_path = log_path
        self.release = threading.Event()
        self.lock = threading.Lock()
        self.calls: list[dict[str, Any]] = []
        self.held = 0
        #: The needles the mock watches each request for (the per-creator
        #: notify notes + the markers). Recorded per call as
        #: ``markers_seen`` — the wake instrumentation reads them back
        #: through ``GET /control/state``.
        self.markers: list[str] = list(markers or [])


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
        raw_text = raw.decode("utf-8", "replace")
        try:
            payload = json.loads(raw_text or "{}")
        except Exception:  # noqa: BLE001
            payload = {}
        messages = payload.get("messages") or []
        tools = payload.get("tools") or []
        # THE CURRENT TURN'S USER MESSAGE — the marker scope. The
        # markers are honored only when they ride the turn's OWN user
        # message (the LAST user/human message), NEVER when they only
        # survive in the HISTORY: the [[FAIL]] marker must fail the turn
        # it was sent with and NOT the continuation turn that follows it
        # (the marker would otherwise live in the transcript forever and
        # every later turn would fail too). The provider client's OWN
        # internal retries re-send the SAME payload → the marker is
        # still the last user message → the retry fails too (the failure
        # is a real 500, not a one-shot).
        last_user_content = ""
        for message in reversed(messages):
            role = str(message.get("role") or message.get("type") or "").lower()
            if role in ("user", "human"):
                last_user_content = str(message.get("content") or "")
                break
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
            # THE WAKE-INSTRUMENTATION FIELDS: which watched needles the
            # prompt carried, the last user message head (evidence, NOT
            # the full prompt — never log a whole prompt), and whether
            # this call was forced-failed.
            "markers_seen": [m for m in self.state.markers if m in raw_text],
            "last_message_head": last_user_content[:300],
            "forced_fail": False,
        }
        with self.state.lock:
            self.state.calls.append(record)
        # THE FAIL: the turn's own user message carries ``[[FAIL]]`` → the
        # mock answers HTTP 500 and the leg-E creator is driven into
        # ``error``/``failed`` THROUGH the daemon (the real task-failure
        # lane), never by a row edit.
        if FAIL_MARKER in last_user_content:
            with self.state.lock:
                record["forced_fail"] = True
            self._json(
                500,
                {
                    "error": {
                        "message": "mock forced failure ([FAIL] marker)",
                        "type": "mock_forced_failure",
                        "param": None,
                        "code": 500,
                    }
                },
            )
            return
        # The HOLD: the turn's own user message carries the marker → this
        # call blocks until the harness releases it (the mid-turn
        # creator).
        if HOLD_MARKER in last_user_content:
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


def serve_mock(
    port: int, log_path: Path, markers: list[str] | None = None
) -> int:
    """Run the mock LLM until SIGTERM (the ``--serve-mock`` mode)."""
    state = _MockState(log_path, markers=markers)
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
        self.env_values["ENSEMBLE_CONFIG"] = str(self.wave_config_path())
        self.evidence["env_fingerprints"] = {
            key: sha8(value)
            for key, value in sorted(self.env_values.items())
            if key.startswith(("POSTGRES", "OPENAI", "SYSTEM_ENCRYPTION"))
        }
        self.evidence["env_source"] = {
            key: ("WT/.env" if key in fence_env else "per-run")
            for key in sorted(self.env_values)
        }

    def wave_config_path(self) -> Path:
        """The wave-local ``config.yaml`` the rig boots against.

        WHY A COPY: the E leg drives a creator into ``error``/``failed``
        through a REAL HTTP 500 from the mock. The daemon classifies a
        500 as TRANSIENT and retries it against the operator budget
        (``queue.llm_retry_transient_attempts: 10`` ≈ 17 min of
        exponential-jitter backoff) — that does not fit a 290 s rig.
        The E leg therefore boots against a wave-local COPY of the
        worktree's ``config.yaml`` whose transient budget is 1 (the
        failed turn then ends on the FIRST 500 — the real failure lane,
        not a shortened one).

        THE PRODUCT TREE IS NEVER TOUCHED: the copy lives inside the
        wave root (removed by the teardown) and the worktree's
        ``config.yaml`` is read-only input. WITHOUT the E leg the copy
        is byte-identical to the original (the default rig is
        unchanged).
        """
        assert self.root is not None
        target = self.root / "config.yaml"
        try:
            original = (WT / "config.yaml").read_text(encoding="utf-8")
        except OSError as exc:
            raise E.HarnessError(f"the worktree config.yaml is unreadable: {exc}")
        text = original
        if bool(self.args.extra_terminal_leg):
            text, count = re.subn(
                r"^(\s*)llm_retry_transient_attempts:\s*\d+\s*$",
                r"\1llm_retry_transient_attempts: 1",
                original,
                count=1,
                flags=re.MULTILINE,
            )
            if count != 1:
                raise E.HarnessError(
                    "the E leg needs exactly one llm_retry_transient_attempts "
                    f"line in config.yaml (found {count}) — refusing to boot"
                )
        target.write_text(text, encoding="utf-8")
        return target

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
            # THE WAVE-LOCAL CONFIG (the E leg's transient-retry fence —
            # see ``wave_config_path``). The worktree's config.yaml is
            # NEVER edited; the copy lives in the wave root.
            "ENSEMBLE_CONFIG": self.env_values.get(
                "ENSEMBLE_CONFIG", str(WT / "config.yaml")
            ),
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
        "out = {'sees_row': {}, 'status_read': {}, 'superseded_ids': [], 'database': None}\n"
        "with engine.connect() as conn:\n"
        "    out['database'] = conn.exec_driver_sql('SELECT current_database()').scalar()\n"
        "for iid in json.loads(os.environ['LOOKUP_IDS']):\n"
        "    row = repo.get(iid)\n"
        "    out['sees_row'][iid] = row is not None\n"
        "    out['status_read'][iid] = getattr(row, 'status', None) if row is not None else None\n"
        "    with engine.connect() as conn2:\n"
        "        fenced = conn2.exec_driver_sql(\n"
        "            'SELECT COUNT(*) FROM instance_supersessions '\n"
        "            'WHERE predecessor_instance_id = %s AND status = %s',\n"
        "            (iid, 'pending'),\n"
        "        ).scalar()\n"
        "    if fenced:\n"
        "        out['superseded_ids'].append(iid)\n"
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
    # POST-FIX PREDICTION (the door gate is deleted — the shared lane is
    # the sole wake/refuse authority, FE parity): refused = not_found +
    # superseded + terminated (creator_instance_terminated); every other
    # status (completed / error / failed / running / idle) is ENQUEUED
    # (the is_terminal_revival branch revives it). The old pre-fix
    # prediction ("terminal-refusal") is gone — this harness measures
    # the FIX, it does not re-assert the deleted gate.
    superseded_ids = set(payload.get("superseded_ids") or [])
    status_read = payload.get("status_read") or {}
    payload["predicted_branch"] = {
        iid: (
            "superseded-refusal"
            if iid in superseded_ids
            else ("not_found" if not payload.get("sees_row", {}).get(iid)
                  else ("creator_instance_terminated"
                        if status_read.get(iid) == "terminated" else "enqueue"))
        )
        for iid in instance_ids
    }
    return payload


# ─────────────────────────────────────────────────────────────────────
# Wake-latency instrumentation (GREEN legs)
# ─────────────────────────────────────────────────────────────────────


def _iso_epoch(value: Any) -> float | None:
    """Parse an ISO timestamp (aware, or naive-UTC digits) to epoch s.

    The daemon's naive-UTC columns (``task.started_at`` /
    ``task.completed_at``) are assume-UTC per the house policy; the
    mock's and this harness's stamps carry ``+00:00``.
    """
    if not value:
        return None
    text = str(value)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def mock_control_get(harness: RealCreatorHarness, path: str) -> Any:
    """One GET against the mock's control surface (state / released)."""
    url = f"http://127.0.0.1:{harness.llm_port}{path}"
    code, _h, body = E.http_call("GET", url, timeout=10.0)
    if code != 200:
        raise E.HarnessError(f"mock control {path} -> {code}")
    return json.loads(body)


def mock_calls(harness: RealCreatorHarness) -> list[dict[str, Any]]:
    """The mock's request log (the per-call ``markers_seen`` evidence)."""
    return mock_control_get(harness, "/control/state").get("calls") or []


def wake_timeline_poller(
    harness: RealCreatorHarness,
    *,
    instance_id: str,
    work_id: str,
    marker: str,
    notify_sent_iso: str,
    deadline_s: float,
    poll_s: float = WAKE_POLL_S,
) -> dict[str, Any]:
    """START the wake poller (a BACKGROUND subprocess) — returns a handle.

    A per-iteration ``db_query`` would pay a fresh interpreter + psycopg
    connect per poll — far too slow for the ≤0.5 s contract. This poller
    connects ONCE and loops in-process: the instance row (the status
    transitions), the Task row (``work_id == job_id`` — the claim stamp
    ``started_at`` + ``completed_at``), the JobItem row (the queue
    admission state) and the mock's request log (the first call whose
    prompt carries the notify marker). It prints ONE JSON timeline at
    the end. Read-only: it never writes a row.

    IT RUNS IN THE BACKGROUND so the notify sequence continues while the
    wake is observed — the shared dev DB's queue-admission latency (the
    job processor's poll interval plus the admission backlog) can be
    MINUTES, and the wave's wall clock is capped at 290 s. The harness
    joins the poller (``join_wake_poller``) before it reads the
    consumed/transcript evidence.
    """
    assert harness.root is not None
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
    env.update(
        {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONDONTWRITEBYTECODE": "1",
            "POLL_INSTANCE_ID": instance_id,
            "POLL_WORK_ID": work_id,
            "POLL_MARKER": marker,
            "POLL_NOTIFY_SENT": notify_sent_iso,
            "POLL_DEADLINE_S": str(deadline_s),
            "POLL_S": str(poll_s),
            "MOCK_STATE_URL": f"http://127.0.0.1:{harness.llm_port}/control/state",
        }
    )
    snippet = (
        "import json, os, time, urllib.request, psycopg\n"
        "from datetime import datetime, timezone\n"
        "\n"
        "def iso():\n"
        "    return datetime.now(timezone.utc).isoformat()\n"
        "\n"
        "def iso_epoch(v):\n"
        "    if not v:\n"
        "        return None\n"
        "    try:\n"
        "        p = datetime.fromisoformat(str(v))\n"
        "    except ValueError:\n"
        "        return None\n"
        "    if p.tzinfo is None:\n"
        "        p = p.replace(tzinfo=timezone.utc)\n"
        "    return p.timestamp()\n"
        "\n"
        "iid = os.environ['POLL_INSTANCE_ID']\n"
        "work_id = os.environ['POLL_WORK_ID']\n"
        "marker = os.environ['POLL_MARKER']\n"
        "notify_sent = os.environ['POLL_NOTIFY_SENT']\n"
        "deadline = float(os.environ['POLL_DEADLINE_S'])\n"
        "poll_s = float(os.environ.get('POLL_S', '0.25'))\n"
        "sent_epoch = iso_epoch(notify_sent)\n"
        "conn = psycopg.connect(host=os.environ['POSTGRES_HOST'], "
        "port=os.environ['POSTGRES_PORT'], dbname=os.environ['POSTGRES_DB'], "
        "user=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'])\n"
        "events = []\n"
        "last_status = None\n"
        "status_running_at = None\n"
        "status_running_at_db = None\n"
        "turn_end_at = None\n"
        "final_status = None\n"
        "task_claimed_at = None\n"
        "task_started_at_db = None\n"
        "task_completed_at_db = None\n"
        "task_final_status_db = None\n"
        "task_status_trace = []\n"
        "job_admission_state = None\n"
        "job_queue_id = None\n"
        "job_created_at = None\n"
        "job_state_trace = []\n"
        "mock_turn_start_at = None\n"
        "mock_call_markers = None\n"
        "start = time.time()\n"
        "polls = 0\n"
        "while time.time() - start < deadline:\n"
        "    polls += 1\n"
        "    now = iso()\n"
        "    now_epoch = time.time()\n"
        "    try:\n"
        "        cur = conn.execute('SELECT status, updated_at FROM instances "
        "WHERE instance_id = %s', (iid,))\n"
        "        row = cur.fetchone()\n"
        "        st = row[0] if row else None\n"
        "        if st != last_status:\n"
        "            events.append({'at': now, 'rel_s': round(now_epoch - sent_epoch, 3), "
        "'event': 'instance_status=' + str(st)})\n"
        "        if st == 'running' and status_running_at is None:\n"
        "            status_running_at = now\n"
        "            status_running_at_db = row[1] if row else None\n"
        "        if last_status == 'running' and st in ('completed', 'error', 'failed') and turn_end_at is None:\n"
        "            turn_end_at = now\n"
        "            final_status = st\n"
        "        last_status = st\n"
        "    except Exception as exc:\n"
        "        events.append({'at': now, 'event': 'instance_read_error=' "
        "+ type(exc).__name__})\n"
        "    try:\n"
        "        cur = conn.execute('SELECT status, started_at, completed_at FROM task "
        "WHERE work_id = %s', (work_id,))\n"
        "        trow = cur.fetchone()\n"
        "        if trow:\n"
        "            tstatus, tstart, tdone = trow\n"
        "            if not task_status_trace or task_status_trace[-1][1] != tstatus:\n"
        "                task_status_trace.append([now, str(tstatus)])\n"
        "                events.append({'at': now, 'rel_s': round(now_epoch - sent_epoch, 3), "
        "'event': 'task_status=' + str(tstatus)})\n"
        "            if tstatus != 'pending' and task_claimed_at is None:\n"
        "                task_claimed_at = now\n"
        "                task_started_at_db = tstart\n"
        "                events.append({'at': now, 'rel_s': round(now_epoch - sent_epoch, 3), "
        "'event': 'task_claimed status=' + str(tstatus)})\n"
        "            if tdone and task_completed_at_db is None:\n"
        "                task_completed_at_db = tdone\n"
        "            task_final_status_db = tstatus\n"
        "    except Exception as exc:\n"
        "        events.append({'at': now, 'event': 'task_read_error=' + type(exc).__name__})\n"
        "    try:\n"
        "        cur = conn.execute('SELECT admission_state, queue_id, created_at "
        "FROM job_queue_items WHERE job_id = %s AND deleted_at IS NULL', (work_id,))\n"
        "        jrow = cur.fetchone()\n"
        "        if jrow:\n"
        "            jstate, jqueue, jcreated = jrow\n"
        "            job_queue_id = str(jqueue)\n"
        "            job_created_at = str(jcreated)\n"
        "            if not job_state_trace or job_state_trace[-1][1] != str(jstate):\n"
        "                job_state_trace.append([now, str(jstate)])\n"
        "                events.append({'at': now, 'rel_s': round(now_epoch - sent_epoch, 3), "
        "'event': 'job_admission_state=' + str(jstate)})\n"
        "            job_admission_state = str(jstate)\n"
        "    except Exception as exc:\n"
        "        events.append({'at': now, 'event': 'job_read_error=' + type(exc).__name__})\n"
        "    try:\n"
        "        with urllib.request.urlopen(os.environ['MOCK_STATE_URL'], timeout=3) as resp:\n"
        "            calls = json.loads(resp.read().decode()).get('calls') or []\n"
        "        for call in calls:\n"
        "            seen = call.get('markers_seen') or []\n"
        "            if marker in seen and mock_turn_start_at is None:\n"
        "                c_epoch = iso_epoch(call.get('at'))\n"
        "                if c_epoch is None or sent_epoch is None or c_epoch >= sent_epoch:\n"
        "                    mock_turn_start_at = call.get('at')\n"
        "                    mock_call_markers = seen\n"
        "                    events.append({'at': now, 'rel_s': round(now_epoch - sent_epoch, 3), "
        "'event': 'mock_request_with_marker'})\n"
        "    except Exception as exc:\n"
        "        events.append({'at': now, 'event': 'mock_read_error=' + type(exc).__name__})\n"
        "    if turn_end_at and task_completed_at_db:\n"
        "        break\n"
        "    time.sleep(poll_s)\n"
        "conn.close()\n"
        "print(json.dumps({'polls': polls, 'events': events, "
        "'status_running_at': status_running_at, 'status_running_at_db': "
        "str(status_running_at_db), 'turn_end_at': turn_end_at, "
        "'final_status': final_status, 'task_claimed_at': task_claimed_at, "
        "'task_started_at_db': str(task_started_at_db), "
        "'task_completed_at_db': str(task_completed_at_db), "
        "'task_final_status_db': task_final_status_db, "
        "'task_status_trace': task_status_trace, "
        "'job_admission_state': job_admission_state, "
        "'job_queue_id': job_queue_id, 'job_created_at': job_created_at, "
        "'job_state_trace': job_state_trace, "
        "'mock_turn_start_at': mock_turn_start_at, "
        "'mock_call_markers': mock_call_markers, 'deadline_reached': "
        "(time.time() - start) >= deadline}, default=str))\n"
    )
    proc = subprocess.Popen(
        [str(harness.venv_python()), "-c", snippet],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    return {
        "proc": proc,
        "instance_id": instance_id,
        "work_id": work_id,
        "marker": marker,
        "deadline_s": deadline_s,
    }


def join_wake_poller(handle: dict[str, Any], timeout_s: float = 240.0) -> dict[str, Any]:
    """JOIN the background poller → its JSON timeline (or an error row)."""
    proc = handle.get("proc")
    if proc is None:
        return {"error": "no poller handle"}
    try:
        out, err = proc.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return {"error": "the wake poller timed out", "stderr": err[-800:]}
    if proc.returncode != 0:
        return {"error": "the wake poller failed: " + (err or "").strip()[-1500:]}
    try:
        return json.loads(out.strip().splitlines()[-1])
    except Exception as exc:  # noqa: BLE001
        return {"error": f"the wake poller output is unreadable: {exc}",
                "stdout_head": (out or "")[-400:]}


def grep_main_claim_log(
    harness: RealCreatorHarness,
    *,
    instance_id: str,
    work_id: str,
    job_id: str,
    since_iso: str,
) -> list[str]:
    """MAIN's claim/sweep lines around the wake (the log evidence).

    Grepped (never assumed): the worker's claim line carries the task id
    + the instance prefix, the JobItem activation carries the work_id
    prefix, and the ``EligiblePendingSweepService`` line names the
    healed row count. Only OUR instance/work needles match — a shared
    dev DB's other traffic never lands here.
    """
    assert harness.root is not None
    needles = (
        f"instance={instance_id[:8]}",
        f"work_id={work_id[:8]}",
        job_id[:8],
        "claimed task",
        "EligiblePendingSweepService",
        "claim_pending_task",
        # The ADMISSION lane: the job processor's own lines for OUR job
        # (the "start_job:" attempt + its DEFERRED reason) and the
        # per-cycle admission trace.
        "start_job",
        "DEFERRED",
        "_process_next_job",
    )
    floor = _iso_epoch(since_iso)
    out: list[str] = []
    for name in ("ensemble.log", "main.log"):
        path = harness.root / "logs" / name
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            if not any(n in line for n in needles):
                continue
            stamp = line.split(" - ", 1)[0].strip()
            epoch = None
            try:
                epoch = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").replace(
                    tzinfo=timezone.utc
                ).timestamp()
            except ValueError:
                epoch = None
            if floor is not None and epoch is not None and epoch + 2.0 < floor:
                continue
            out.append(f"[{name}] {line.strip()[-400:]}")
    return out[-40:]


def transcript_notify_proof(
    harness: RealCreatorHarness,
    *,
    instance_id: str,
    needle: str,
    notify_sent_iso: str,
) -> dict[str, Any]:
    """The transcript proof — the notify reached the creator AND an
    assistant turn FOLLOWS it.

    Borrowed from the flipped ``negatives-creator`` arm of the reference
    harness (``tests/e2e/live_view_notify_delivery_e2e.py`` — its
    ``poll_delivery`` consumed/``assistant_after`` discipline at
    :4129 ``_notify_index`` / :4136 ``_next_assistant_index`` /
    :2101 ``MainApi.messages``): the transcript ORDER is the proof — a
    short continuation turn can start AND finish between two polls, so
    the assistant-after ORDER (an assistant message after the notify
    text) is the primary witness. Replicated here with a citing comment
    (the reference file is read-only for this harness — another worker
    is editing it).
    """
    code, _h, body = E.http_call(
        "GET",
        f"{harness.main_base}/api/instances/{instance_id}/messages",
        timeout=30.0,
    )
    if code != 200:
        return {"error": f"GET messages -> {code}", "notify_text_in_transcript": False}
    messages = json.loads(body)

    def _role(message: dict[str, Any]) -> str:
        return str(message.get("role") or message.get("type") or "?")

    notify_index = next(
        (
            i
            for i, m in enumerate(messages)
            if needle in str(m.get("content") or "")
        ),
        None,
    )
    assistant_after = None
    if notify_index is not None:
        assistant_after = next(
            (
                i
                for i in range(notify_index + 1, len(messages))
                if _role(messages[i]) in ("assistant", "ai")
            ),
            None,
        )
    return {
        "notify_text_in_transcript": notify_index is not None,
        "notify_index": notify_index,
        "assistant_after_notify": assistant_after is not None,
        "assistant_index": assistant_after,
        "assistant_head": (
            str((messages[assistant_after] or {}).get("content") or "")[:160]
            if assistant_after is not None
            else None
        ),
        "roles_tail": [_role(m) for m in messages[-8:]],
        "notify_sent_iso": notify_sent_iso,
    }


def message_row_state(
    harness: RealCreatorHarness, message_id: str
) -> dict[str, Any]:
    """The notify lane's MessageQueue row (the ``consumed`` witness)."""
    rows = E.db_query(
        harness,
        "SELECT message_id, status, instance_id, enqueued_at, completed_at, "
        "source FROM message_queue WHERE message_id = '" + str(message_id) + "'",
    )
    return rows[0] if rows else {}


def instrument_creator_wake(
    harness: RealCreatorHarness,
    *,
    label: str,
    view_id: str,
    creator_id: str,
    notify_sent_epoch: float,
    notify_sent_iso: str,
    notify: dict[str, Any],
    response_at_iso: str | None = None,
) -> dict[str, Any]:
    """START the wake measurement for one woken creator (A, or E).

    Runs RIGHT AFTER the notify POST returns (the pre-fix rig polled
    only after the B-release section and always missed the fast
    continuation turn). The poller runs in the BACKGROUND — the notify
    sequence continues while the wake is observed — and
    ``finalize_creator_wake`` joins it and reads the consumed row, the
    transcript proof and MAIN's claim/admission log lines.
    """
    body = notify.get("body") if isinstance(notify.get("body"), dict) else {}
    job_id = str(body.get("job_id") or "")
    message_id = str(body.get("message_id") or "")
    marker = f"{NOTIFY_NOTE_PREFIX} {label}"
    handle: dict[str, Any] = {}
    if job_id:
        handle = wake_timeline_poller(
            harness,
            instance_id=creator_id,
            work_id=job_id,
            marker=marker,
            notify_sent_iso=notify_sent_iso,
            deadline_s=WAKE_DEADLINE_S,
        )
    else:
        handle = {"error": "the notify body carried no job_id — nothing to watch"}
    return {
        "label": label,
        "job_id": job_id,
        "message_id": message_id,
        "marker": marker,
        "creator_id": creator_id,
        "view_id": view_id,
        "notify_sent_at": notify_sent_iso,
        "notify_sent_at_epoch": notify_sent_epoch,
        "response_at": response_at_iso or now_iso(),
        "handle": handle,
    }


def finalize_creator_wake(
    harness: RealCreatorHarness, started: dict[str, Any]
) -> dict[str, Any]:
    """JOIN the poller + read the consumed/transcript/log evidence."""
    label = started.get("label") or "?"
    job_id = started.get("job_id") or ""
    message_id = started.get("message_id") or ""
    marker = started.get("marker") or ""
    notify_sent_epoch = float(started.get("notify_sent_at_epoch") or 0.0)
    notify_sent_iso = started.get("notify_sent_at") or ""
    response_at_iso = started.get("response_at") or now_iso()
    poller = join_wake_poller(started.get("handle") or {})
    mrow = message_row_state(harness, message_id) if message_id else {}
    transcript = transcript_notify_proof(
        harness,
        instance_id=str(started.get("creator_id") or ""),
        needle=marker,
        notify_sent_iso=notify_sent_iso,
    )
    mock_seen = False
    for call in mock_calls(harness):
        if marker in (call.get("markers_seen") or []):
            c_epoch = _iso_epoch(call.get("at"))
            if c_epoch is None or c_epoch >= notify_sent_epoch:
                mock_seen = True
                break
    claim_lines = (
        grep_main_claim_log(
            harness,
            instance_id=str(started.get("creator_id") or ""),
            work_id=job_id,
            job_id=job_id,
            since_iso=notify_sent_iso,
        )
        if job_id
        else []
    )

    def delta(to_iso: Any) -> float | None:
        epoch = _iso_epoch(to_iso)
        if epoch is None:
            return None
        return round(epoch - notify_sent_epoch, 3)

    # The claim stamp: the DB's own ``task.started_at`` when present,
    # else the poller's first non-pending observation.
    claim_iso = poller.get("task_started_at_db") or poller.get("task_claimed_at")
    running_iso = poller.get("status_running_at") or poller.get("status_running_at_db")
    turn_end_iso = poller.get("turn_end_at") or poller.get("task_completed_at_db")
    timeline = {
        "label": label,
        "job_id": job_id,
        "message_id": message_id,
        "notify_sent_at": notify_sent_iso,
        "notify_sent_at_epoch": notify_sent_epoch,
        "response_at": response_at_iso,
        "status_running_at": running_iso,
        "task_claimed_at": claim_iso,
        "task_claimed_source": (
            "task.started_at" if poller.get("task_started_at_db") else "poller"
        ),
        "turn_start_at": poller.get("mock_turn_start_at"),
        "turn_end_at": turn_end_iso,
        "final_status": poller.get("final_status"),
        "deltas_s": {
            "notify_to_response": round(
                (_iso_epoch(response_at_iso) or notify_sent_epoch)
                - notify_sent_epoch,
                3,
            ),
            "notify_to_running": delta(running_iso),
            "notify_to_claim": delta(claim_iso),
            "notify_to_turn_start": delta(poller.get("mock_turn_start_at")),
            "notify_to_turn_end": delta(turn_end_iso),
        },
        "poller": poller,
        "events": poller.get("events") or [],
        "mock_marker_seen": mock_seen,
        "mock_call_markers": poller.get("mock_call_markers"),
        "message_row": mrow,
        "transcript": transcript,
        "main_claim_log_lines": claim_lines,
    }
    harness.stream_write("wake-timeline", timeline)
    harness.phase(
        f"wake_timeline_{label}",
        notify_to_running=timeline["deltas_s"]["notify_to_running"],
        notify_to_claim=timeline["deltas_s"]["notify_to_claim"],
        notify_to_turn_start=timeline["deltas_s"]["notify_to_turn_start"],
        notify_to_turn_end=timeline["deltas_s"]["notify_to_turn_end"],
        final_status=timeline["final_status"],
        mock_marker_seen=mock_seen,
    )
    return timeline


def wake_verdict_facts(timeline: dict[str, Any]) -> dict[str, Any]:
    """The boolean wake facts one timeline proves (A, or E).

    ``woken_same_instance``: the status poll observed ``running`` OR the
    Task row left ``pending`` (``task.started_at`` stamped) — a fast
    continuation turn can cross a poll boundary, so the claimed Task row
    on THIS instance is the equal-rank witness. ``final`` must be a
    terminal state again (the same instance finished its continuation).
    """
    poller = timeline.get("poller") or {}
    claimed = bool(poller.get("task_started_at_db")) or (
        poller.get("task_final_status_db") not in (None, "pending")
    )
    woken = bool(poller.get("status_running_at")) or claimed
    final = poller.get("final_status") or poller.get("task_final_status_db")
    return {
        "woken": woken,
        "final_terminal": final in WAKE_FINAL_STATES,
        "final": final,
        "consumed_row": str((timeline.get("message_row") or {}).get("status") or "")
        == "completed",
        "mock_marker_seen": bool(timeline.get("mock_marker_seen")),
        "notify_text_in_transcript": bool(
            (timeline.get("transcript") or {}).get("notify_text_in_transcript")
        ),
        "assistant_after_notify": bool(
            (timeline.get("transcript") or {}).get("assistant_after_notify")
        ),
    }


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
    notify_markers = [
        f"{NOTIFY_NOTE_PREFIX} {label}" for label in ("A", "B", "C", "unknown", "T", "ST")
    ]
    if bool(harness.args.extra_terminal_leg):
        notify_markers.append(f"{NOTIFY_NOTE_PREFIX} E")
    state["notify_markers"] = notify_markers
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
            "--notify-markers",
            json.dumps(notify_markers),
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
    state["extra_terminal_leg"] = bool(harness.args.extra_terminal_leg)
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

    # T — TERMINATED creator: terminate IMMEDIATELY after creation (status
    # idle/created -> terminated). DELETE on an already-terminal instance
    # is a no-op on status (re-entrancy guard in instance_lifecycle), so
    # driving a turn first would leave status=completed and the leg would
    # never exercise the terminated refusal. The ruling does not depend on
    # turn history, so terminate while non-terminal.
    creator_t = make_creator("T", kind)
    state["creator_t"] = creator_t
    tr_t = api.terminate(creator_t["instance_id"])
    state["creator_t_terminate"] = tr_t
    t_info_after_term = api.instance_info(creator_t["instance_id"])
    state["creator_t_status_after_terminate"] = t_info_after_term.get("status")
    t_row_after_term = measure_instance(
        harness, creator_t["instance_id"], "T_after_terminate"
    )
    state["creator_t_after_terminate_measure"] = t_row_after_term
    harness.phase(
        "creator_t_terminated",
        status=t_info_after_term.get("status"),
        terminate_status=tr_t.get("status_code"),
    )
    # Pre-notify setup gate: FAIL THE RIG LOUD if the row is not
    # genuinely terminated. Prevents ever reporting T evidence on a
    # non-terminated creator.
    if (t_row_after_term.get("row") or {}).get("status") != "terminated":
        raise E.HarnessError(
            "T leg is NOT terminated before notify: status="
            + repr((t_row_after_term.get("row") or {}).get("status"))
        )

    # ST — superseded AND terminated
    creator_st = make_creator("ST", kind)
    state["creator_st"] = creator_st
    state["creator_st_supersession"] = insert_supersession(
        harness, creator_st["instance_id"], state["tag"]
    )
    tr_st = api.terminate(creator_st["instance_id"])
    state["creator_st_terminate"] = tr_st
    st_info_after_term = api.instance_info(creator_st["instance_id"])
    state["creator_st_status_after_terminate"] = st_info_after_term.get("status")
    st_measure = measure_instance(harness, creator_st["instance_id"], "ST_measure")
    state["creator_st_superseded_by"] = (st_measure.get("row") or {}).get("superseded_by")
    harness.phase(
        "creator_st_terminated",
        status=st_info_after_term.get("status"),
        terminate_status=tr_st.get("status_code"),
        superseded_by=state["creator_st_superseded_by"],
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

    # E — OPTIONAL ERROR/FAILED leg (--extra-terminal-leg): driven into
    # error/failed THROUGH the daemon — the turn's prompt carries the
    # mock's ``[[FAIL]]`` marker, the mock answers HTTP 500, the real
    # task-failure lane runs (fail_task → the observer finalizes). The
    # status the daemon ACTUALLY writes is recorded (error vs failed vs
    # other); the notify still runs either way.
    if bool(harness.args.extra_terminal_leg):
        creator_e = make_creator("E", kind)
        state["creator_e"] = creator_e
        state["creator_e_send"] = api.send_message(
            creator_e["instance_id"],
            f"Answer in one short sentence. {FAIL_MARKER}",
        )
        e_failed = wait_for_status(
            harness, creator_e["instance_id"], ("error", "failed"), 60.0
        )
        state["creator_e_after_fail_turn"] = {
            "wait": e_failed,
            "measure": measure_instance(harness, creator_e["instance_id"], "E_after_fail_turn"),
        }
        harness.phase(
            "creator_e_after_fail_turn",
            status=e_failed.get("status"),
            seconds=e_failed.get("elapsed_s"),
        )

    # the views (one per creator + the unknown-creator view)
    views: dict[str, Any] = {}
    view_creators: list[tuple[str, dict[str, Any]]] = [
        ("A", creator_a),
        ("B", creator_b),
        ("C", creator_c),
        ("D", creator_d),
        ("T", creator_t),
        ("ST", creator_st),
    ]
    if bool(harness.args.extra_terminal_leg):
        view_creators.append(("E", state["creator_e"]))
    for label, creator in view_creators:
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
            # THE PASSCODE IS STORED FOR THE PARK PHASE (the browser
            # worker re-authenticates through the real public lane — the
            # write token itself is never exported, only its sha8).
            "passcode": view["passcode"],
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
        "passcode": view["passcode"],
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


def collect_created_instance_ids(state: dict[str, Any]) -> list[str]:
    """A/B/C/D (+ E when the extra-terminal leg ran) — the run's OWN rows."""
    ids = [
        state["creator_a"]["instance_id"],
        state["creator_b"]["instance_id"],
        state["creator_c"]["instance_id"],
        state["creator_d"]["instance_id"],
    ]
    for _k in ("creator_t", "creator_st"):
        _c = state.get(_k) or {}
        if _c.get("instance_id"):
            ids.append(str(_c["instance_id"]))
    creator_e = state.get("creator_e") or {}
    if creator_e.get("instance_id"):
        ids.append(str(creator_e["instance_id"]))
    return ids


# ─────────────────────────────────────────────────────────────────────
# Phase: red — the notify sequence
# ─────────────────────────────────────────────────────────────────────


def phase_red(
    harness: RealCreatorHarness, state: dict[str, Any], *, park: bool = False
) -> dict[str, Any]:
    """The notify sequence: B (mid-turn) → A (between-turns) → C → unknown
    (+ E when ``--extra-terminal-leg``).

    ``park=True`` runs everything EXCEPT the notifies: the rig state is
    prepared, the census + the discriminator are recorded as evidence,
    and the caller (``phase_park``) then writes ``park.json`` and waits
    for the browser worker's release file.
    """
    views = state["views"]
    sequence = ["B", "A", "C", "T", "ST", "unknown"]
    if bool(harness.args.extra_terminal_leg):
        sequence.append("E")
    results: dict[str, Any] = {}

    for label, view in (
        list(views.items()) if park else [(l, views[l]) for l in sequence]
    ):
        creator_id = view["creator_instance_id"]
        before = notify_lane_rows(harness, view["view_id"], creator_id)
        harness.stream_write("lane-counts", {"label": label, "phase": "before", "counts": before})
        row_before = None
        if label == "T":
            row_before = measure_instance(harness, creator_id, "T_before_notify")
        if park:
            # THE PARK VARIATION: the state is prepared, the lane counts
            # are recorded, but NO answer/notify is issued — the browser
            # worker drives the interactive surface while parked.
            measure = measure_instance(harness, creator_id, f"{label}_parked")
            results[label] = {
                "label": label,
                "creator_instance_id": creator_id,
                "creator_kind": view["creator_kind"],
                "view_id": view["view_id"],
                "lane_before": before,
                "measure": measure,
                "auth_lane": view["lane"],
                "parked": True,
            }
            harness.phase(
                f"park_{label}",
                creator_status=measure.get("row", {}).get("status"),
                notify_lane_rows=before.get("creator_message_queue_notify_lane"),
            )
            continue
        answer = api_post(
            f"{harness.sidecar_base}/views/public/interactive/{view['view_id']}/answer",
            {"X-View-Write-Token": view["write_token"]},
            {
                "question_id": view["question_ids"][0],
                "value": f"harness answer for {label}",
            },
        )
        notify_sent_epoch = time.time()
        notify_sent_iso = now_iso()
        notify = api_post(
            f"{harness.sidecar_base}/views/public/interactive/{view['view_id']}/notify",
            {"X-View-Write-Token": view["write_token"]},
            {"message": f"{NOTIFY_NOTE_PREFIX} {label}"},
        )
        # THE RESPONSE STAMP — taken right after the POST returns (never
        # after the wake poller: the poller's runtime is the MEASUREMENT,
        # not the response).
        notify_response_at = now_iso()
        after = notify_lane_rows(harness, view["view_id"], creator_id)
        harness.stream_write("lane-counts", {"label": label, "phase": "after", "counts": after})
        measure = measure_instance(harness, creator_id, label)
        log_lines = sidecar_log_lines(
            harness, creator_id, since=notify_sent_epoch - 2.0, until=time.time() + 2.0
        )
        stamp = E.notify_stamp_state(harness, view["view_id"])
        results[label] = {
            "label": label,
            "creator_instance_id": creator_id,
            "creator_kind": view["creator_kind"],
            "view_id": view["view_id"],
            "answer": answer,
            "notify": notify,
            "notify_sent_at": notify_sent_iso,
            "lane_before": before,
            "lane_after": after,
            "measure": measure,
            "row_before": row_before,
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
        # THE WAKE INSTRUMENTATION — immediately, for the creators whose
        # wake this harness MEASURES (A between-turns; E error/failed).
        # The pre-fix rig polled only AFTER the B-release section and a
        # fast continuation turn always crossed that gap — the rig
        # defect the GREEN grade fixes. Only a 200-queued notify has a
        # job_id to watch. The poller runs in the BACKGROUND: the
        # sequence continues while the wake is observed, and the join
        # happens after the sequence (the queue-admission latency in a
        # shared dev DB can be MINUTES).
        if label in ("A", "T", "E") and notify["status_code"] == 200:
            results[label]["wake_started"] = instrument_creator_wake(
                harness,
                label=label,
                view_id=view["view_id"],
                creator_id=creator_id,
                notify_sent_epoch=notify_sent_epoch,
                notify_sent_iso=notify_sent_iso,
                notify=notify,
                response_at_iso=notify_response_at,
            )

    # T never-woke poll (required verdict): if T was refused (not 200),
    # poll briefly for running to confirm it never woke.
    t_payload = results.get("T") or {}
    t_notify = t_payload.get("notify") or {}
    if (t_payload and not t_payload.get("parked")
            and t_notify.get("status_code") != 200):
        t_creator_id = t_payload.get("creator_instance_id")
        if t_creator_id:
            woke = wait_for_status(harness, str(t_creator_id), ("running",), 15.0)
            results["T"]["woke_poll"] = woke

    # release B (the mid-turn creator) and let its turn finish. PARK
    # SKIPS THIS: B must stay held mid-turn for the browser worker (the
    # worker can POST /control/release itself — park.json says where).
    release = {}
    if park:
        results["B"]["parked_mid_turn"] = True
        harness.phase("park_b_held_mid_turn")
    else:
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

    if park:
        # The park variation ends here — phase_park takes over (the
        # wake/timeline sections below are notify-side evidence).
        return results

    # THE WAKE JOIN — the background pollers are collected here (after
    # the whole notify sequence + B's release), so a long queue
    # admission latency does not eat the wave's wall clock.
    for label in ("A", "T", "E"):
        started = (results.get(label) or {}).get("wake_started")
        if started:
            results[label]["wake_timeline"] = finalize_creator_wake(harness, started)
            if label == "E":
                # E's verdict facts — the same shape as A's.
                e_facts = wake_verdict_facts(results[label]["wake_timeline"])
                e_measure = measure_instance(
                    harness, str(started.get("creator_id") or ""), "E_after_notify"
                )
                results[label]["after_notify"] = {
                    "running": {
                        "status": "running" if e_facts.get("woken") else None,
                        "reached": bool(e_facts.get("woken")),
                        "witness": "wake_timeline",
                    },
                    "final": {
                        "status": e_facts.get("final")
                        or e_measure.get("row", {}).get("status"),
                        "reached": bool(e_facts.get("final_terminal")),
                    },
                    "measure": e_measure,
                    "wake_facts": e_facts,
                }

    # A — is the between-turns creator woken on the SAME instance?
    # The PRIMARY witness is the wake timeline captured IMMEDIATELY
    # after A's notify (above); the status re-reads here are the
    # best-effort witnesses (a fast continuation turn can already be
    # finished by the time this section runs — the pre-fix rig treated
    # that as "never woke", which was a RIG defect, not a product one).
    a_id = state["creator_a"]["instance_id"]
    a_timeline = (results.get("A") or {}).get("wake_timeline") or {}
    a_facts = wake_verdict_facts(a_timeline) if a_timeline else {}
    a_running = {
        "status": "running" if a_facts.get("woken") else None,
        "reached": bool(a_facts.get("woken")),
        "witness": (
            "wake_timeline (status poll OR claimed Task row on this instance)"
            if a_timeline
            else "not instrumented"
        ),
    }
    a_measure = measure_instance(harness, a_id, "A_after_notify")
    a_final = {
        "status": a_facts.get("final") or a_measure.get("row", {}).get("status"),
        "reached": bool(a_facts.get("final_terminal")),
    }
    results["A"]["after_notify"] = {
        "running": a_running,
        "final": a_final,
        "measure": a_measure,
        "wake_facts": a_facts,
    }
    harness.phase(
        "creator_a_after_notify",
        running=a_running.get("status"),
        final=a_final.get("status"),
    )

    # T — after_notify (only when woken/instrumented)
    t_id = state["creator_t"]["instance_id"]
    t_timeline = (results.get("T") or {}).get("wake_timeline") or {}
    t_facts = wake_verdict_facts(t_timeline) if t_timeline else {}
    t_running = {
        "status": "running" if t_facts.get("woken") else None,
        "reached": bool(t_facts.get("woken")),
        "witness": (
            "wake_timeline (status poll OR claimed Task row on this instance)"
            if t_timeline
            else "not instrumented"
        ),
    }
    t_measure = measure_instance(harness, t_id, "T_after_notify")
    t_final = {
        "status": t_facts.get("final") or t_measure.get("row", {}).get("status"),
        "reached": bool(t_facts.get("final_terminal")),
    }
    if results.get("T"):
        results["T"]["after_notify"] = {
            "running": t_running,
            "final": t_final,
            "measure": t_measure,
            "wake_facts": t_facts,
        }

    # the never-spawn fence's census
    state["instances_at_end"] = count_run_instances(harness, state)
    results["instances_at_start"] = state.get("instances_at_start")
    results["instances_at_end"] = state.get("instances_at_end")

    # THE DISCRIMINATOR — the sidecar's own session
    lookup_ids = [
        state["creator_a"]["instance_id"],
        state["creator_b"]["instance_id"],
        state["creator_c"]["instance_id"],
        state["creator_t"]["instance_id"],
        state["creator_st"]["instance_id"],
    ]
    creator_e = state.get("creator_e") or {}
    if creator_e.get("instance_id"):
        lookup_ids.append(str(creator_e["instance_id"]))
    lookups = sidecar_session_lookups(harness, lookup_ids)
    results["sidecar_session"] = lookups
    harness.phase(
        "sidecar_session",
        sees_row=lookups.get("sees_row"),
        status_read=lookups.get("status_read"),
        predicted=lookups.get("predicted_branch"),
        database=lookups.get("database"),
    )
    return results


def phase_park(harness: RealCreatorHarness, state: dict[str, Any]) -> int:
    """The PARK phase — the rig held for a browser worker.

    Everything ``red`` does EXCEPT the notifies (``phase_red(park=True)``),
    then: ``<wave>/park.json`` (the coordinates the worker needs — NEVER
    the raw write token, only its sha8), ``PARKED <path>``, a wait for
    ``<wave>/release`` (poll 1 s, max 180 s), then the normal teardown.
    Exit 0 on release, exit 2 on expiry. B stays HELD mid-turn while
    parked — the worker can POST ``/control/release`` on the mock itself.
    """
    assert harness.root is not None
    results = phase_red(harness, state, park=True)
    state["results"] = results

    views = state.get("views") or {}
    parked_views: list[dict[str, Any]] = []
    for label, view in views.items():
        measure = (results.get(label) or {}).get("measure") or {}
        parked_views.append(
            {
                "label": label,
                "view_id": view["view_id"],
                "url": f"{harness.sidecar_base}/views/public/reports/{view['rel_path']}",
                "passcode": view.get("passcode"),
                "creator_id": view["creator_instance_id"],
                "state": (measure.get("row") or {}).get("status"),
                "write_token_sha8": sha8(str(view.get("write_token") or "")),
                "question_ids": view.get("question_ids") or [],
                "notify_url": (
                    f"{harness.sidecar_base}/views/public/interactive/"
                    f"{view['view_id']}/notify"
                ),
                "answer_url": (
                    f"{harness.sidecar_base}/views/public/interactive/"
                    f"{view['view_id']}/answer"
                ),
            }
        )
    park_doc = {
        "main_base": harness.main_base,
        "sidecar_base": harness.sidecar_base,
        "wave_root": str(harness.root),
        "pids": dict(state.get("pids") or {}),
        "views": parked_views,
        "mock_llm_port": harness.llm_port,
        "mock_control": {
            "state": f"http://127.0.0.1:{harness.llm_port}/control/state",
            "release": f"http://127.0.0.1:{harness.llm_port}/control/release",
            "note": (
                "POST /control/release frees B's held mid-turn call; "
                "GET /control/state reads the request log (markers_seen "
                "carries the per-notify markers)"
            ),
        },
        "notify_note_prefix": NOTIFY_NOTE_PREFIX,
        "hold_marker": HOLD_MARKER,
        "fail_marker": FAIL_MARKER,
        "extra_terminal_leg": bool(state.get("extra_terminal_leg")),
        "release_file": str(harness.root / "release"),
        "created_instance_ids": list(state.get("created_instance_ids") or []),
        "census": {
            "instances_at_start": state.get("instances_at_start"),
        },
        "sidecar_session": results.get("sidecar_session"),
        "parked_at": now_iso(),
    }
    park_path = harness.root / "park.json"
    park_path.write_text(
        json.dumps(park_doc, indent=2, default=str), encoding="utf-8"
    )
    save_state(harness, state)
    print(f"PARKED {park_path}", flush=True)

    release_path = harness.root / "release"
    waited = 0.0
    released = release_path.exists()
    while not released and waited < PARK_RELEASE_TIMEOUT_S:
        time.sleep(1.0)
        waited += 1.0
        released = release_path.exists()
    harness.phase(
        "park_release",
        released=released,
        waited_s=round(waited, 1),
        release_file=str(release_path),
    )
    rc = 0 if released else 2
    # THE NORMAL TEARDOWN in both cases — a parked rig never leaks (the
    # fence: the recorded PIDs after a cmdline check; our own rows only).
    teardown = phase_down(harness, state, keep=bool(harness.args.keep))
    harness.phase("down_done", deleted=teardown.get("deleted_counts"))
    print(json.dumps(teardown, indent=2, default=str), flush=True)
    try:
        POINTER_PATH.unlink()
    except OSError:
        pass
    print(
        f"[park] {'released' if released else 'EXPIRED'} after "
        f"{round(waited, 1)}s — teardown done, rc={rc}",
        flush=True,
    )
    return rc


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
    e_body = body("E")
    t_body = body("T")
    st_body = body("ST")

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

    def wake_facts(label: str) -> dict[str, Any]:
        return ((results.get(label) or {}).get("after_notify") or {}).get(
            "wake_facts"
        ) or {}

    a_lane = lane(results.get("A", {}))
    b_lane = lane(results.get("B", {}))
    e_lane = lane(results.get("E", {}))
    t_lane = lane(results.get("T", {}))
    st_lane = lane(results.get("ST", {}))
    a_running = reached(results.get("A", {}), "running")
    a_final = final_status(results.get("A", {}))
    a_facts = wake_facts("A")
    t_facts = wake_facts("T")
    instances_unchanged = (
        results.get("instances_at_start") is not None
        and results.get("instances_at_end") == results.get("instances_at_start")
    )

    today_checks = {
        "T_row_is_terminated": (
            ((results.get("T", {}).get("row_before") or {}).get("row") or {}).get(
                "status"
            )
            == "terminated"
        ),
        "T_200_queued": (
            status_of(results.get("T", {})) == 200
            and t_body.get("creator_signal") == "queued"
        ),
        "T_rows_plus_one": isinstance(t_lane, int) and t_lane >= 1,
        "T_revived_running": (
            status_of(results.get("T", {})) == 200
        ),
        "T_continuation_turn": bool(t_facts.get("consumed_row"))
        and bool(t_facts.get("assistant_after_notify")),
        "ST_refused_superseded": (
            status_of(results.get("ST", {})) == 503
            and st_body.get("creator_instance_status") == "superseded"
        ),
        "ST_zero_rows": (st_lane == 0),
        "A_200_queued": (
            status_of(results.get("A", {})) == 200
            and a_body.get("creator_signal") == "queued"
        ),
        "C_refused": status_of(results.get("C", {})) == 503,
        "unknown_refused_not_found": (
            status_of(results.get("unknown", {})) == 503
            and u_body.get("creator_instance_status") == "not_found"
        ),
        "never_spawn_instance_count_unchanged": instances_unchanged,
    }
    required_checks = {
        "A_between_turns_200_committed": (
            status_of(results.get("A", {})) == 200
            and a_body.get("committed") is True
        ),
        "A_at_least_one_row": isinstance(a_lane, int) and a_lane >= 1,
        "A_woken_same_instance": a_running
        and (a_final in {"completed", "error", "failed"}),
        "A_consumed": bool(a_facts.get("consumed_row"))
        and bool(a_facts.get("mock_marker_seen")),
        "A_assistant_after": bool(a_facts.get("assistant_after_notify")),
        "A_notify_text_in_turn": bool(a_facts.get("notify_text_in_transcript")),
        "never_spawn_instance_count_unchanged": instances_unchanged,
        "T_row_is_terminated": (
            ((results.get("T", {}).get("row_before") or {}).get("row") or {}).get(
                "status"
            )
            == "terminated"
        ),
        "T_503": status_of(results.get("T", {})) == 503,
        "T_error_creator_instance_terminated": (
            t_body.get("error") == "creator_instance_terminated"
        ),
        "T_signal_refused_creator_instance_terminated": (
            t_body.get("creator_signal") == "refused:creator_instance_terminated"
        ),
        "T_status_terminated": (
            t_body.get("creator_instance_status") == "terminated"
        ),
        "T_zero_rows": (
            t_lane == 0
            and (results.get("T", {}).get("lane_before")
                 == results.get("T", {}).get("lane_after"))
        ),
        "T_row_byte_identical": (
            ((results.get("T", {}).get("row_before") or {}).get("row"))
            == ((results.get("T", {}).get("measure") or {}).get("row"))
        ),
        "T_never_woke": (
            not bool(
                (results.get("T", {}).get("wake_timeline") or {}).get(
                    "status_running_at"
                )
            )
            and not bool(
                (results.get("T", {}).get("woke_poll") or {}).get("reached")
            )
            and not bool(t_facts.get("mock_marker_seen"))
            and (
                ((results.get("T", {}).get("row_before") or {}).get("row"))
                == ((results.get("T", {}).get("measure") or {}).get("row"))
            )
        ),
        "ST_refused_superseded": (
            status_of(results.get("ST", {})) == 503
            and st_body.get("creator_instance_status") == "superseded"
        ),
        "ST_zero_rows": (st_lane == 0),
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
    # THE OPTIONAL E LEG: its checks join ``required`` ONLY when the leg
    # ran (--extra-terminal-leg). An E notify that was REFUSED is still
    # a measured outcome — but the required verdict then fails honestly.
    if bool(state.get("extra_terminal_leg")):
        e_facts = wake_facts("E")
        required_checks.update(
            {
                "E_notify_200_queued": (
                    status_of(results.get("E", {})) == 200
                    and e_body.get("creator_signal") == "queued"
                ),
                "E_at_least_one_row": isinstance(e_lane, int) and e_lane >= 1,
                "E_woken_same_instance": reached(results.get("E", {}), "running")
                and (final_status(results.get("E", {})) in {"completed", "error", "failed"}),
            }
        )
    today_pass = all(today_checks.values())
    required_pass = all(required_checks.values())
    a_timeline = (results.get("A") or {}).get("wake_timeline") or {}
    e_timeline = (results.get("E") or {}).get("wake_timeline") or {}
    return {
        "today": {
            "pass": today_pass,
            "checks": today_checks,
            "note": (
                "PRE-FIX CHARACTERIZATION (the deleted door gate) — "
                "expected to FAIL on A post-fix; not a defect"
            ),
        },
        "required": {
            "pass": required_pass,
            "checks": required_checks,
            "note": (
                "the Emperor's required behaviour (a completed creator is "
                "woken; consumed + assistant_after proven)"
            ),
        },
        "observed": {
            "A_status_code": status_of(results.get("A", {})),
            "A_body": a_body,
            "A_notify_lane_rows": a_lane,
            "A_woke_status_running": a_running,
            "A_final_status": a_final,
            "A_wake_timeline_deltas_s": (a_timeline.get("deltas_s") or {}),
            "B_status_code": status_of(results.get("B", {})),
            "B_body": b_body,
            "B_notify_lane_rows": b_lane,
            "C_status_code": status_of(results.get("C", {})),
            "C_body": c_body,
            "C_creator_instance_status": c_body.get("creator_instance_status"),
            "unknown_status_code": status_of(results.get("unknown", {})),
            "unknown_body": u_body,
            "E_status_code": status_of(results.get("E", {})),
            "E_body": e_body,
            "E_notify_lane_rows": e_lane,
            "T_status_code": status_of(results.get("T", {})),
            "T_body": t_body,
            "T_notify_lane_rows": t_lane,
            "ST_status_code": status_of(results.get("ST", {})),
            "ST_body": st_body,
            "ST_notify_lane_rows": st_lane,
            "E_status_after_fail_turn": (
                ((state.get("creator_e_after_fail_turn") or {}).get("wait") or {}).get(
                    "status"
                )
            ),
            "E_wake_timeline_deltas_s": (e_timeline.get("deltas_s") or {}),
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
                harness.created["instance_ids"] = collect_created_instance_ids(state)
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

    if phase == "park":
        # THE PARK PHASE — SELF-CONTAINED: it boots the rig (the same
        # "up" phase), parks it for a browser worker, waits for the
        # release file, then runs the normal teardown. The boot is part
        # of the park phase's wall clock (the boot ~55 s + the 180 s
        # wait fits the 290 s watchdog).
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
            harness.evidence_dir = (
                Path(args.evidence_dir) if args.evidence_dir else harness.root / "evidence"
            )
            harness.evidence_dir.mkdir(parents=True, exist_ok=True)
            harness.load_env()
            state = {
                "wave_root": str(harness.root),
                "pids": {},
                "created_instance_ids": [],
                "created_view_ids": [],
            }
            try:
                state = phase_up(harness, state)
                harness.created["instance_ids"] = collect_created_instance_ids(state)
                state["created_instance_ids"] = list(harness.created["instance_ids"])
                state["created_view_ids"] = list(harness.created["view_ids"])
                state["created_project_ids"] = list(harness.created["project_ids"])
                state["created_source_ids"] = list(harness.created["source_ids"])
                state["created_supersession_ids"] = list(
                    harness.created["supersession_ids"]
                )
                save_state(harness, state)
                # The park phase does its OWN teardown (it owns the rig
                # for the whole wait).
                return phase_park(harness, state)
            except BaseException:
                try:
                    state.setdefault("pids", {})
                    state["created_instance_ids"] = list(harness.created["instance_ids"])
                    state["created_view_ids"] = list(harness.created["view_ids"])
                    state["created_project_ids"] = list(harness.created["project_ids"])
                    state["created_source_ids"] = list(harness.created["source_ids"])
                    state["created_supersession_ids"] = list(
                        harness.created["supersession_ids"]
                    )
                    phase_down(harness, state, keep=bool(args.keep))
                except Exception as exc:  # noqa: BLE001
                    print(f"[park] teardown after failure: {exc}", file=sys.stderr)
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
                    "E": (state.get("creator_e") or {}).get("path"),
                },
                "extra_terminal_leg": bool(state.get("extra_terminal_leg")),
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
            harness.created["instance_ids"] = collect_created_instance_ids(state)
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
                    "E": (state.get("creator_e") or {}).get("path"),
                },
                "extra_terminal_leg": bool(state.get("extra_terminal_leg")),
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
    print("=== notify-real-creator GREEN harness — summary ===", flush=True)
    print(f"creator kind      : {evidence.get('creator_kind')}", flush=True)
    print(f"creator agent     : {evidence.get('creator_agent')}", flush=True)
    print(f"creator paths     : {json.dumps(evidence.get('creator_paths'))}", flush=True)
    print(f"auth lane         : {evidence.get('auth_lane')}", flush=True)
    print(f"harness runtime   : {evidence.get('harness_runtime_s')}s", flush=True)
    for label in ("A", "B", "C", "T", "ST", "unknown", "E"):
        payload = results.get(label, {})
        notify = payload.get("notify", {})
        body = notify.get("body")
        if not payload:
            continue
        print("", flush=True)
        print(f"--- {label} ({payload.get('creator_kind')}) creator={payload.get('creator_instance_id')}", flush=True)
        if payload.get("parked"):
            print("parked: no notify issued (the park phase)", flush=True)
            print(
                "measured row: "
                + json.dumps((payload.get("measure") or {}).get("row"), default=str),
                flush=True,
            )
            continue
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
        timeline = payload.get("wake_timeline")
        if timeline:
            print(
                "wake timeline: "
                + json.dumps(
                    {
                        "notify_sent_at": timeline.get("notify_sent_at"),
                        "response_at": timeline.get("response_at"),
                        "status_running_at": timeline.get("status_running_at"),
                        "task_claimed_at": timeline.get("task_claimed_at"),
                        "turn_start_at": timeline.get("turn_start_at"),
                        "turn_end_at": timeline.get("turn_end_at"),
                        "deltas_s": timeline.get("deltas_s"),
                        "final_status": timeline.get("final_status"),
                        "mock_marker_seen": timeline.get("mock_marker_seen"),
                        "message_row": timeline.get("message_row"),
                        "transcript": timeline.get("transcript"),
                    },
                    default=str,
                ),
                flush=True,
            )
            print("MAIN claim/sweep log lines:", flush=True)
            for line in timeline.get("main_claim_log_lines") or []:
                print(f"    {line}", flush=True)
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
                        "wake_facts": after_notify.get("wake_facts"),
                    },
                    default=str,
                ),
                flush=True,
            )
    print("", flush=True)
    print("sidecar session: " + json.dumps(results.get("sidecar_session"), indent=2, default=str), flush=True)
    print(
        "verdict today   (latest-today characterization): "
        + json.dumps(verdicts.get("today"), indent=2, default=str),
        flush=True,
    )
    print("verdict required: " + json.dumps(verdicts.get("required"), indent=2, default=str), flush=True)


# ─────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="live_view_notify_real_creator",
        description=(
            "Fenced real-boot GREEN harness for the sidecar /notify door against "
            "a REAL daemon-created creator (completed vs running); --expect today "
            "runs the pre-fix characterization verdict."
        ),
    )
    parser.add_argument(
        "--phase", choices=["all", "up", "red", "down", "park"], default="all",
        help="all (default) = up → red → down; park = the browser-worker "
             "hold (up → park writes park.json and waits for <wave>/release)",
    )
    parser.add_argument(
        "--creator-kind", choices=["chat", "plain"], default="chat",
        help="the creator kind for A/B/C (default chat); D is always the other kind",
    )
    parser.add_argument(
        "--extra-terminal-leg", action="store_true",
        help="add the E creator (driven into error/failed THROUGH the "
             "daemon via the mock's [FAIL] marker) and join its checks "
             "into the required verdict",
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
    parser.add_argument(
        "--notify-markers", default="",
        help="internal: JSON list of needles the mock records per request",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(argv if argv is not None else sys.argv[1:]))
    if args.serve_mock:
        log_path = Path(args.mock_log) if args.mock_log else Path("/tmp/notifyrc-mock.log")
        markers: list[str] = []
        if args.notify_markers:
            try:
                markers = list(json.loads(args.notify_markers))
            except Exception:  # noqa: BLE001 — a bad marker list degrades to none
                markers = []
        return serve_mock(int(args.llm_port), log_path, markers=markers)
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
