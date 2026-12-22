#!/usr/bin/env python3
"""Real-boot E2E harness for the sidecar ``/notify`` message-lane delivery.

WHAT THIS PROVES (the Emperor's ruling, 2026-12-17)
---------------------------------------------------
The public-surface sidecar's ``/notify`` reuses the SHARED message lane
(``InstanceMessagingService.enqueue_message_job`` through the narrow typed
door, ``daemon/services/sidecar_message_lane.py``): the sidecar process
writes the SAME rows MAIN's notify writes (``MessageQueue`` + ``Task`` +
``JobItem`` with ``JobItem.job_id == Task.work_id``), so MAIN claims AND
finalizes them.  This harness boots the REAL MAIN and the REAL sidecar
(``python -m daemon``) against the SAME dev PostgreSQL database and drives
the REAL viewer flow (passcode gate -> grant cookie -> shell page ->
``/answer`` -> ``/commit`` -> ``/notify``) to observe delivery.

SCENARIOS (parameterised)
-------------------------
    smoke      boot both processes, publish, drive ONE notify, prove the
               creator transcript carries it, tear down.  THE FENCE
               REGRESSION GUARD — it stays intact in every later commit.
    delivery-midturn
               the creator is RUNNING with a slow tool call IN FLIGHT at
               notify time; the notify must land at the creator's NEXT
               LLM call (the transcript ORDER is the proof) and the lane
               rows must reach their terminal states.
    delivery-idle
               the creator is non-terminal idle at notify time; the notify
               wakes a REAL turn (status RUNNING + an assistant turn) and
               the same poll observes the terminal states.
    custom-agent
               a creator that is a DB-DEFINED custom agent (created via the
               product's own repository + lifecycle service before boot) ->
               200 notified:true + the PERSISTED stamp == answer_set_hash
               + delivered, resolved by the SIDECAR's discovery; an
               undiscoverable agent_id -> 503 refused:enqueue_failed
               (creator_instance_status agent_not_found) + zero lane rows
               + the dedup stamp NOT burned.
    scale-midturn / scale-idle
               N notifies with DISTINCT answer-set hashes (cap lifted),
               each a 200 notified:true whose body echoes the persisted
               stamp (the DB stamp is re-checked once after the batch: the
               last notify's hash), each observed to finalization — and
               each asserted to reach TERMINAL SUCCESS (the job "done"
               AND its task "completed").  The PROBE (parallel queue
               unblocked) is sent BEFORE the batch-finalization wait and
               must itself reach TERMINAL (its message consumed + its task
               completed — not merely an HTTP 200).  The run ends with
               the MEASURED per-notify finalization latency + the
               predicted N_max.  N DEFAULTS TO THE CONTRACT's 10 (MA-10);
               ``--scale-n`` sets N; ``--creator-model`` pins the
               creator's model (the scale legs default to the fastest
               model the proxy publishes); ``--creator-style fast``
               exists (the scale default) and keeps each wake turn to
               one short sentence.  A wave that cannot finalize inside
               the budget ends with a loud "budget exhausted: finalized
               k/N" FAIL — never a SIGTERM from the cap.
    negatives-cap-dedup
               the default cap: 5 distinct notifies queue (200
               notified:true, each stamping its own hash), the 6th is 429
               (+ Retry-After, error notify_rate_limited, creator_signal
               capped, the limit/count/window fields, zero rows, the stamp
               untouched); a repeat of the committed hash STILL answers
               200 notified:false no_changes_since_last_notify (the
               short-circuit predates the cap, costs nothing and writes no
               new row — fix round 2 did NOT turn it into a refusal).
    negatives-creator
               a TERMINAL creator -> 200 queued (notified:true; the door
               carries NO status gate and the shared lane revives the
               terminated creator, writing the lane rows and consuming a
               continuation turn); a SUPERSEDED creator -> 503
               refused:creator_instance_not_found (creator_instance_status
               superseded; NO notified key, NO hash echo, the dedup stamp
               NOT burned, zero lane rows, the creator NOT revived, the
               supersession row and the instance status unchanged).

THE NOTIFY CONTRACT (fix round 2 — the shapes these scenarios assert)
---------------------------------------------------------------------
Derived from the product code at the FINAL product HEAD
(``daemon/routers/live_view_interactive.py`` +
``daemon/services/sidecar_message_lane.py``), cross-checked against the
developer's unit oracle (``tests/unit/test_live_view_notify_message_lane.py``):

* SUCCESS — ``200`` carries ``notified: true`` ONLY when the signal is
  ``queued`` (a dispatch Task exists — the ONLY success authority) AND
  the dedup stamp is PERSISTED and equals ``answer_set_hash``. The body's
  ``last_notified_hash`` is READ BACK from the DB (never echoed from the
  commit payload), ``creator_instance_status`` is ``ok``, and the
  creator's instance id never appears.
* REFUSAL — ``503`` with the closed taxonomy row in ``error``, the human
  detail in ``reason``, the additive ``creator_instance_status``, and
  ``creator_signal: refused:<row>`` AGREEING with ``error``. A refusal
  NEVER claims delivery: no ``notified`` key, no hash echo, no
  ``notified_at``. The commit row IS durable (``committed_at`` present)
  but the dedup stamp is NOT burned.
* DEDUP — a repeat with the same answer-set hash STILL answers ``200``
  with ``notified: false`` + ``reason: no_changes_since_last_notify``
  (the short-circuit runs BEFORE the cap; it is unchanged by fix round 2).
* CAP — ``429`` with ``error: notify_rate_limited`` + ``creator_signal:
  capped`` + the ``limit`` / ``window_seconds`` / ``count`` /
  ``retry_after_seconds`` fields and a matching ``Retry-After`` header.
  Nothing is written and the stamp is untouched.

EVERY notify in EVERY scenario is RECORDED before it is asserted (the
``notify-observation <label>`` entries in the evidence): the exact HTTP
status, the REDACTED body and the PERSISTED stamp state read after the
call — so the gate report can quote what the Emperor will literally see.

IMPLEMENTED SCENARIOS = the ``SCENARIOS`` dict below (it is the
authority: a name that is not in that dict is NOT runnable, and this
docstring never advertises a scenario the dict does not hold).

PACK GROUPING (measured, see the report): each group must fit under
its cap (``timeout 600`` for scale-*, ``timeout 300`` otherwise).
MEASURED per-notify finalization on the DEFAULT
creator model: mid-turn ~30 s, idle ~130 s (SERIALIZED on the creator's
turn) — with the scale legs now on a FAST model the rate is ~30 s per
notify, and the run PRINTS the measured rate + the predicted N_max.
The delivery legs are TWO groups.

THE PACK BUDGET (the poll windows are DERIVED, never fixed)
-----------------------------------------------------------
* The outer cap is SCENARIO-AWARE (gate-owner authorization
  2026-12-18, the review council's MA-10 recommendation): 600 s for
  ``scale-*`` ONLY, 300 s for every other scenario.  The harness NEVER
  raises it.  It DERIVES its poll windows instead: ``poll_window =
  (pack start + budget) - now - reserve``, where the budget is
  ``NOTIFY_E2E_PACK_BUDGET_S`` when set, else the applied cap minus the
  reserve (scale: 600 - 40 = 560 s; others: 280 s), and the reserve
  (40 s) covers the probe + the children-first teardown + the evidence
  write.  A fixed 240 s window could not fit inside a wave that already
  spent ~90 s on the boot + publish, so the scale legs were KILLED by
  the cap with their evidence unwritten.
* THE PROBE GOES FIRST: the parallel-queue-unblocked probe is sent right
  after the N notifies are enqueued — BEFORE the batch-finalization
  wait — so it is on the wire (and in the evidence stream) even when the
  batch poll runs out of budget.  Its 200 = the queue still accepts work
  while the batch drains.
* INCREMENTAL EVIDENCE: every notify observation, every batch-poll
  snapshot (with the per-job first-finalized latency), the probe result
  and the lane counts are APPENDED to the evidence dir AS THEY HAPPEN
  (``<stream>.jsonl``, flushed + fsynced).  Only ``timeline.jsonl``
  survived a cap-killed wave before; now the body-level evidence does
  too.
* THE CREATOR'S MODEL (TTQA): the scale legs default to a FAST chat
  model.  The harness probes the proxy's model list ONCE
  (``GET {OPENAI_BASE_URL}/models`` — the key is never printed, only the
  ids are recorded) and picks the fastest class it finds
  (mini/flash/haiku/...); ``--creator-model`` pins one; if none exists
  it says so and keeps the daemon default.  The model rides the
  PRODUCT's own declared-model slot (a DB-defined custom agent's
  ``llm_model`` — the same field ``POST /api/custom-agents`` carries)
  and the instance is created by the product's own
  ``POST /api/instances``: no product file is touched and no metadata is
  hand-written.  WHY: the scale leg proves the JOB/QUEUE machinery, not
  the model's verbosity.
* THE EXIT ORDER: the spawned children die FIRST (SIGTERM -> <=10 s ->
  SIGKILL, by exact pid), THEN the evidence is written, THEN the wave
  dir is removed, THEN ``wave-teardown.json`` lands (the child pids, the
  exit statuses, the elapsed times).  A MAIN outliving its wave was
  MEASURED (~4 min, jobs still finalizing against the dev DB).

CREATOR STYLE (a scenario override, ``--creator-style fast|realistic``)
-----------------------------------------------------------------------
The default is ``realistic`` (every leg untouched). ``fast`` shapes the
notify note to forbid tool use and demand a ONE-SENTENCE reply, so each
wake turn is ~5-15 s. WHY (TTQA): LLM turn latency is the bottleneck in
the scale legs; the leg proves the JOB/QUEUE machinery (10 notifies ->
jobs finalized, locks 0, parallel queue unblocked), not the creator's
verbosity. The scale scenarios default to the fast style; the delivery
legs stay realistic.

PORTS (OVERRIDABLE — documented ENV OVERRIDES)
----------------------------------------------
* ``--main-port`` (default 8079) and ``--sidecar-port`` (default 9850).
  Both processes are ASSERTED to have bound the REQUESTED port (the
  bind-retry log line is the witness) — a mismatch refuses the run.
  A pack that runs beside another lane's run overrides both (e.g. 18079 /
  19850) so the two never collide.

FENCES (the house rules, carried by the RUN)
--------------------------------------------
* ``ROOT=$(mktemp -d /tmp/notify-e2e-XXXXXX)`` with the escape guard before
  ANY ``rm``; ``HOME=$ROOT/home`` (FAKE_HOME) + XDG dirs under it.
* MAIN ``ENSEMBLE_DATA_DIR=$ROOT/data``; sidecar
  ``ENSEMBLE_DATA_DIR=$ROOT/sidecar-data`` (empty -> postgres auto-detect
  from ``POSTGRES_*``).  Both are VERIFIED on ``ensemble_dev``.
* ``POSTGRES_*`` + ``DAEMON_PORT`` are parsed SILENTLY from ``WT/.env``
  (never echoed; fingerprints only).  ``SYSTEM_ENCRYPTION_KEY`` comes from
  the dev checkout's ``/home/nea/ensemble-src/.env`` (READ-ONLY) or the
  fence when present.
* ``ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`` EXPLICIT, ``ENSEMBLE_SELF_ENV=dev``,
  ``DAEMON_LOG_DIR=$ROOT/logs``, ``PYTHONDONTWRITEBYTECODE=1``,
  ``PYTHONPATH`` = the code root.
* bind 127.0.0.1 only.  Refuse to boot if 8079 / 9850 is occupied (never
  kill a foreign listener).  Kill every spawned process by EXACT PID.
* ``--code-sha`` / ``--code-root``: export a PRISTINE tree
  (``git archive <sha> | tar -x -C $ROOT/code``) so a measured run is
  immune to concurrent product edits; ``daemon.__file__`` is asserted
  under the code root.

WAVE-SCRATCH HYGIENE (the disk backstop)
---------------------------------------
* Every wave removes its OWN root on every exit path: the ``finally``
  teardown, an ``atexit`` hook, and SIGTERM/SIGINT handlers that raise
  ``SystemExit`` (so the ``finally`` still runs). The escape guard runs
  before any ``rm``.
* Evidence (``evidence.json``, ``timeline.jsonl``, ``*.log.gz``) is written
  to ``/tmp/notify-e2e-evidence-<stamp>-<pid>/`` OUTSIDE the root BEFORE
  removal. The copied logs are TAIL-CAPPED (last 2 MB) and gzipped.
* At runner start: a sweep removes STALE roots (older than 20 min, with no
  live process referencing them; never a fresh < 3 min dir), logging
  name+size and the reclaimed bytes.
* One live wave at a time: an exclusive ``flock`` (``/tmp/notify-e2e-wave.lock``
  + holder pid). A second wave refuses with exit 2.
* Disk backstop: refuse to start when ``/`` has less than 8 GiB free.
* The package caches (``npm_config_cache`` / ``UV_CACHE_DIR``) are SHARED
  across waves instead of re-fetched per wave.
* The teardown prints/records the wave dir size, the reclaimed bytes and the
  per-child breakdown.

Run::

    .venv/bin/python tests/e2e/live_view_notify_delivery_e2e.py smoke
    .venv/bin/python tests/e2e/live_view_notify_delivery_e2e.py --code-sha $(git rev-parse HEAD) delivery

Exit codes: 0 PASS, 1 FAIL, 2 another wave holds the lock (or the disk
backstop refused), 97 the fence escape guard tripped, 98 a port was
occupied (refused to boot), 99 a preflight (env / import) refused.
"""

from __future__ import annotations

import argparse
import asyncio
import atexit
import errno
import fcntl
import gzip
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ─────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────

WT = Path(__file__).resolve().parents[2]

#: The DEFAULT ports. Both are OVERRIDABLE (``--main-port`` /
#: ``--sidecar-port``) so a pack can run beside another lane's run on
#: 8079/9850 — the override is documented in the header (ENV OVERRIDES)
#: and ASSERTED (both processes must bind the requested port).
DEFAULT_MAIN_PORT = 8079
DEFAULT_SIDECAR_PORT = 9850

BOOT_DEADLINE_S = 240.0
BOOT_SLO_S = 120.0

#: Wave-scratch hygiene (the disk backstop).  Each wave root is
#: ``/tmp/notify-e2e-<8 chars>``; a crashed/killed run used to leave it
#: behind (~0.65 GB each measured: code export ~409-448 MB + HOME caches
#: ~185 MB + logs).  The sweep at runner start removes a STALE root only:
#: older than ``STALE_AFTER_MINUTES``, never fresh (< ``FRESH_MINUTES``),
#: and never one a live process still references.
STALE_AFTER_MINUTES = 20
FRESH_MINUTES = 3
WAVE_DIR_GLOB = "notify-e2e-????????"
#: The single-wave lock (one MAIN+sidecar pair at a time on this host).
WAVE_LOCK_PATH = "/tmp/notify-e2e-wave.lock"
#: The disk backstop: refuse to start a wave below this free space.
MIN_FREE_BYTES = 8 * 1024 ** 3  # 8 GiB
#: Cap on the per-log copy into the evidence dir (tail, then gzip).
EVIDENCE_LOG_TAIL_BYTES = 2 * 1024 * 1024

#: THE PACK BUDGET (the wall clock the pack gives this wave).
#:
#: The OUTER cap is SCENARIO-AWARE (gate-owner authorization
#: 2026-12-18): 600 s for scale-* ONLY, 300 s for every other scenario
#: (the wrapper's ``timeout`` selects it and exports it as
#: ``NOTIFY_E2E_PACK_CAP_S``).  The harness NEVER raises it.  What the
#: harness does instead is DERIVE its poll windows from the budget:
#: ``poll_window = (pack_start + budget) - now - reserve``.  A fixed
#: 240 s poll window could not fit inside a wave that already spent
#: 90 s on the boot + publish, so the leg was killed by the cap with its
#: evidence unwritten.  The budget is ``NOTIFY_E2E_PACK_BUDGET_S`` when
#: set; otherwise the scale legs get ``cap - reserve`` (560 s) and the
#: other scenarios keep 280 s.
PACK_BUDGET_ENV = "NOTIFY_E2E_PACK_BUDGET_S"
PACK_BUDGET_S_DEFAULT = 280.0

#: THE OUTER CAP (the wrapper's ``timeout``), exported by the wrapper so
#: the harness derives its budget from the SAME number it is killed by.
PACK_CAP_ENV = "NOTIFY_E2E_PACK_CAP_S"
PACK_CAP_S_DEFAULT = 300.0
PACK_CAP_S_SCALE = 600.0
#: The scenario-name prefix that carries the 600 s cap (the gate owner's
#: authorization covers ``scale-*`` ONLY).
SCALE_SCENARIO_PREFIX = "scale"

#: The reserve the poll window leaves for the PROBE + the teardown
#: (the children-first kill + the evidence write + the wave-dir removal).
#: The lead's floor is 40 s; the measured teardown (2 children x
#: SIGTERM->SIGKILL) + the evidence + the ~600 MB dir removal is ~34 s.
POLL_RESERVE_S = 40.0

#: The model-id CLASSES the scale legs look for, FASTEST FIRST.  The
#: proxy publishes family members ("agentic-Main", "agentic-mini",
#: "coding-free", "opendesign-flash", ...); a mini/flash/haiku-class
#: member is the small chat model the scale legs want (TTQA — the leg
#: proves the JOB/QUEUE machinery, not the creator's verbosity).
FAST_MODEL_CLASSES: tuple[str, ...] = (
    "mini", "flash", "haiku", "lite", "nano", "tiny",
    "turbo", "fast", "quick", "free",
)

#: A model id must LOOK like an id before it is ever put on a wire: the
#: id comes from an EXTERNAL service (the proxy's model list), so it is
#: DATA, never an instruction — it is only ever matched against the
#: class patterns above and validated against this charset.
MODEL_ID_SAFE_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,64}$")


#: The evidence scratch (the G7 sweep's destination).  It lives INSIDE
#: the worktree's gitignored ``.pytest-scratch/`` so a moved evidence
#: dir can never reach git.
EVIDENCE_SCRATCH_REL = Path(".pytest-scratch") / "notify-e2e-evidence"
EVIDENCE_DIR_GLOB = "notify-e2e-evidence-*"


def sweep_old_evidence(
    *,
    hours: float,
    dest: Path | None = None,
    source: Path | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """G7: MOVE the evidence dirs older than ``hours`` into the scratch.

    The evidence dirs (``/tmp/notify-e2e-evidence-<stamp>-<pid>``) are
    written OUTSIDE the wave root (the wave-dir removal never touches
    them), so they accumulate.  This moves the OLD ones (mtime older than
    the cutoff) into ``<wt>/.pytest-scratch/notify-e2e-evidence/`` — the
    worktree's GITIGNORED scratch — so a later reviewer can inspect them
    without /tmp filling up and without any chance of a git add.

    A MOVE, never a delete: the evidence is never destroyed.  The
    destination is created on demand; a name collision gets a suffix.
    ``source``/``dest`` are injectable so the hygiene test can drive the
    sweep against its OWN sandbox (a live sweep must never touch another
    lane's evidence).
    """
    moved: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    cutoff = (time.time() if now is None else now) - hours * 3600.0
    target = (
        Path(dest) if dest is not None else (WT / EVIDENCE_SCRATCH_REL)
    )
    origin = Path(source) if source is not None else Path("/tmp")
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {
            "moved": moved, "skipped": skipped, "errors": errors,
            "destination": str(target),
            "destination_error": f"{type(exc).__name__}: {exc}",
        }
    for entry in sorted(origin.glob(EVIDENCE_DIR_GLOB)):
        source_dir = entry
        try:
            if not source_dir.is_dir():
                continue
            if source_dir.stat().st_mtime >= cutoff:
                skipped.append({"name": source_dir.name, "reason": "fresh"})
                continue
            destination = target / source_dir.name
            if destination.exists():
                destination = target / (
                    f"{source_dir.name}-{int(now or time.time())}"
                )
            shutil.move(str(source_dir), str(destination))
            moved.append({
                "name": source_dir.name,
                "to": str(destination),
                "bytes": dir_size_bytes(destination),
            })
        except OSError as exc:
            errors.append({
                "name": source_dir.name, "error": f"{type(exc).__name__}: {exc}",
            })
    return {
        "moved": moved,
        "skipped": skipped,
        "errors": errors,
        "destination": str(target),
        "source": str(origin),
    }


def _is_scale_scenario(scenario: str | None) -> bool:
    """True for the ``scale-*`` scenarios (the 600 s cap's ONLY subjects)."""
    return str(scenario or "").startswith(SCALE_SCENARIO_PREFIX)


def _pack_cap_s(scenario: str | None) -> tuple[float, str]:
    """The OUTER cap applied to this run (seconds) and where it came from.

    The wrapper's ``timeout`` is the authority; it exports the applied
    number as ``NOTIFY_E2E_PACK_CAP_S``.  When the env is absent (a
    direct harness invocation) the SAME selection rule is re-derived:
    scale-* -> 600 s (gate-owner authorization 2026-12-18), everything
    else -> 300 s.

    Returns ``(cap_s, source)`` with source ``env:<VAR>`` /
    ``scale-override`` / ``default``.
    """
    raw = os.environ.get(PACK_CAP_ENV, "")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = 0.0
    if value > 0:
        return value, f"env:{PACK_CAP_ENV}"
    if _is_scale_scenario(scenario):
        return PACK_CAP_S_SCALE, "scale-override"
    return PACK_CAP_S_DEFAULT, "default"


def _pack_budget_s(cap_s: float, scenario: str | None = None) -> float:
    """The wave's internal wall-clock budget (in seconds).

    ``NOTIFY_E2E_PACK_BUDGET_S`` wins when set (the operator knows the
    pack).  Otherwise the budget FOLLOWS the applied outer cap: the
    scale scenarios get ``cap - POLL_RESERVE_S`` (600 - 40 = 560 s) so
    the N=10 contract fits at the measured ~30 s per notify; every other
    scenario keeps the 280 s default.  A non-numeric or non-positive
    value falls back to the derived default (never a zero/negative
    budget).
    """
    raw = os.environ.get(PACK_BUDGET_ENV, "")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = 0.0
    if value > 0:
        return value
    if _is_scale_scenario(scenario):
        return max(0.0, cap_s - POLL_RESERVE_S)
    return PACK_BUDGET_S_DEFAULT


def probe_model_ids(harness: Harness) -> dict[str, Any]:
    """Probe the proxy's model list ONCE — the IDS only, never the key.

    ``GET {OPENAI_BASE_URL}/models`` with the key from the dev .env.  The
    key is never printed, never recorded and never leaves the process;
    only the model IDS are returned (they are the input to the
    fast-model pick).  The list is EXTERNAL DATA: it is only ever
    matched against :data:`FAST_MODEL_CLASSES` and validated against
    :data:`MODEL_ID_SAFE_RE` — it is never executed and never obeyed.
    """
    base = str(harness.env_values.get("OPENAI_BASE_URL", "") or "").rstrip("/")
    key = str(harness.env_values.get("OPENAI_API_KEY", "") or "")
    out: dict[str, Any] = {
        "base_host": base.split("/")[2] if base.count("/") >= 2 else None,
        "key_present": bool(key),
        "model_ids": [],
        "error": None,
    }
    if not base or not key:
        out["error"] = "the dev .env carries no OPENAI_BASE_URL/OPENAI_API_KEY"
        return out
    try:
        request = urllib.request.Request(
            base + "/models", headers={"Authorization": "Bearer " + key}
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001 — a probe failure is not fatal
        out["error"] = f"{type(exc).__name__}: {exc}"
        return out
    ids = sorted(
        {
            str(item.get("id") or "").strip()
            for item in (payload.get("data") or [])
            if isinstance(item, dict) and item.get("id")
        }
    )
    out["model_ids"] = [i for i in ids if MODEL_ID_SAFE_RE.match(i)]
    out["model_count"] = len(out["model_ids"])
    return out


def pick_fast_model(
    model_ids: list[str], *, default_model: str | None = None
) -> tuple[str | None, str]:
    """Pick the FASTEST chat model among the probed ids.

    The classes are tried in order (:data:`FAST_MODEL_CLASSES`); within a
    class the id whose FAMILY matches the daemon's default model wins
    (a drop-in for the creator's tier), then the lexicographically first
    id.  Returns ``(model_id, reason)`` — ``(None, reason)`` when no
    candidate exists (the caller then keeps the daemon default and says
    so in the evidence).
    """
    family = (default_model or "").split("-")[0].lower()
    for klass in FAST_MODEL_CLASSES:
        candidates = [
            mid for mid in model_ids
            if klass in mid.lower() and MODEL_ID_SAFE_RE.match(mid)
        ]
        if not candidates:
            continue
        same_family = sorted(
            (c for c in candidates if c.lower().startswith(family)),
            key=lambda c: (len(c), c),
        )
        if same_family:
            return same_family[0], f"class:{klass} (same family as {default_model})"
        return sorted(candidates, key=lambda c: (len(c), c))[0], f"class:{klass}"
    return None, "no fast-class model in the proxy's model list"


def main_base(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def sidecar_base(port: int) -> str:
    return f"http://127.0.0.1:{port}"

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]

#: The creator agent used by the scenarios (a file-defined agent whose
#: meta.json exists in the tree).
CREATOR_AGENT = "worker"

#: The dev checkout whose .env carries the LLM keys (READ-ONLY source).
DEV_CHECKOUT = Path("/home/nea/ensemble-src")

#: The LLM keys taken from the dev checkout (never echoed).
LLM_KEYS = ("OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL")

#: Extra env keys the harness may need from the dev checkout when the
#: worktree fence does not carry them (SYSTEM_ENCRYPTION_KEY is read by
#: the passcode cipher on BOTH processes).
EXTRA_KEYS = ("SYSTEM_ENCRYPTION_KEY",)

#: Side-effect kill switches, set OFF on every boot where the switch
#: exists (documented as ENV OVERRIDES in the report).
SIDE_EFFECT_OVERRIDES: dict[str, str] = {
    # The scheduler adapter would re-fire the dev DB's due schedules
    # against the shared database (source_configs rows are autostart).
    "ENSEMBLE_SCHEDULING_ONE_SHOT_MAX_LATENESS_SECONDS": "1",
    # Background sweeps and supervisors that touch shared rows.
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
    "ENSEMBLE_RAM_GUARD": "0",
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
}


class HarnessError(RuntimeError):
    """A harness-level refusal (preflight, port, fence)."""

    def __init__(self, message: str, exit_code: int = 1) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def _custom_agent_discovery_lines(proc: Process) -> list[str]:
    """The sidecar's OWN custom-agent discovery lines (the resolution proof).

    The sidecar lifespan mirrors MAIN's ``discover_custom_agents`` sweep
    (``daemon/standalone_public_lifespan.py``), so the line
    ``[LiveViews] custom-agent discovery: registered N`` proves the
    SIDECAR process resolved the DB-defined custom agents. MAIN logs its
    own line separately (``[Startup] custom-agent discovery``) — the two
    are cited side by side so the reader can see which process did what.
    """
    try:
        text = proc.log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [
        line for line in text.splitlines()
        if "custom-agent discovery" in line
    ]


# ─────────────────────────────────────────────────────────────────────
# Small helpers
# ─────────────────────────────────────────────────────────────────────


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha8(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:8]


def read_env_file(path: Path) -> dict[str, str]:
    """Parse a dotenv file SILENTLY (never echo values)."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if value[:1] in {"'", '"'} and value[-1:] == value[:1]:
            value = value[1:-1]
        values[key] = value
    return values


def port_free(port: int) -> bool:
    """True when nothing is LISTENING on 127.0.0.1:port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        try:
            return probe.connect_ex(("127.0.0.1", port)) != 0
        except OSError:
            return True


def listener_pid(port: int) -> str | None:
    """Best-effort listener pid attribution for the refusal message."""
    try:
        out = subprocess.run(
            ["ss", "-ltnpH", f"sport = :{port}"],
            capture_output=True, text=True, timeout=5,
        ).stdout
    except Exception:  # noqa: BLE001
        return None
    match = re.search(r"pid=(\d+)", out)
    return match.group(1) if match else None


# ─────────────────────────────────────────────────────────────────────
# Wave-scratch hygiene (teardown + retention)
# ─────────────────────────────────────────────────────────────────────


def dir_size_bytes(path: Path) -> int:
    """Best-effort recursive size (symlinks counted by lstat, never followed)."""
    total = 0
    try:
        for dirpath, dirnames, filenames in os.walk(path, onerror=lambda _e: None):
            for name in filenames + dirnames:
                try:
                    total += os.lstat(os.path.join(dirpath, name)).st_size
                except OSError:
                    continue
    except OSError:
        pass
    return total


def _human_bytes(n: int) -> str:
    value = float(n)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{n} B"


def path_referenced_by_live_process(target: Path) -> tuple[bool, str]:
    """True when a LIVE process has ``target`` as cwd, an open fd, or in its environ.

    Scans ``/proc/*`` of the OWN user only (a foreign user's environ is not
    readable and must not be).  ``environ`` is inspected for the path
    substring but NEVER printed.  A process is live when its ``stat`` state
    is not zombie/dead.  Returns (referenced, witness) where witness is a
    short ``pid:reason`` string for the log.
    """
    needle = str(target)
    me = os.getuid()
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return False, ""
    for pid in pids:
        base = Path("/proc") / pid
        try:
            if base.stat().st_uid != me:
                continue
            stat = (base / "stat").read_text()
            state = stat.rsplit(")", 1)[-1].split()[0]
            if state in {"Z", "X"}:
                continue
            try:
                if os.readlink(base / "cwd").startswith(needle):
                    return True, f"{pid}:cwd"
            except OSError:
                pass
            try:
                for fd in os.listdir(base / "fd"):
                    try:
                        if os.readlink(base / "fd" / fd).startswith(needle):
                            return True, f"{pid}:fd"
                    except OSError:
                        continue
            except OSError:
                pass
            try:
                environ = (base / "environ").read_bytes()
                if needle.encode() in environ:
                    return True, f"{pid}:environ"
            except OSError:
                pass
        except (OSError, IndexError):
            continue
    return False, ""


def _guarded_rmtree(target: Path, *, base: Path | None = None) -> bool:
    """Remove a wave root ONLY behind the escape-guard shape check.

    ``base`` defaults to ``/tmp`` (the production fence); the hygiene test
    passes its own tmp base so it never touches a real wave dir.
    """
    base = Path("/tmp") if base is None else base
    prefix = str(base / "notify-e2e-")
    resolved = target.resolve()
    if not str(target).startswith(prefix):
        return False
    if not str(resolved).startswith(prefix):
        return False
    if resolved == base or resolved == Path.home():
        return False
    if len(target.name) != len("notify-e2e-XXXXXXXX"):
        return False
    shutil.rmtree(target, ignore_errors=True)
    return not target.exists()


def sweep_stale_wave_dirs(*, log=print, base: Path | None = None) -> dict[str, Any]:
    """Remove STALE wave roots (the retention sweep at runner start).

    A candidate is removed only when ALL hold: name matches
    ``notify-e2e-<8 chars>``, age > ``STALE_AFTER_MINUTES`` (and never a
    fresh < ``FRESH_MINUTES`` dir), and no live process references it
    (cwd / fd / environ).  Evidence dirs (``notify-e2e-evidence-*``) do
    NOT match the 8-char glob shape and are never swept.  Logs name+size
    per sweep and reports the reclaimed bytes.
    """
    removed: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    now = time.time()
    base = Path("/tmp") if base is None else base
    try:
        candidates = sorted(base.glob(WAVE_DIR_GLOB))
    except OSError:
        candidates = []
    for candidate in candidates:
        if not candidate.is_dir():
            continue
        try:
            age_min = (now - candidate.stat().st_mtime) / 60.0
        except OSError:
            continue
        entry = {"name": candidate.name, "age_min": round(age_min, 1)}
        if age_min < FRESH_MINUTES:
            kept.append({**entry, "why": "fresh"})
            continue
        if age_min <= STALE_AFTER_MINUTES:
            kept.append({**entry, "why": "young"})
            continue
        live, witness = path_referenced_by_live_process(candidate)
        if live:
            kept.append({**entry, "why": f"live:{witness}"})
            continue
        size = dir_size_bytes(candidate)
        removed_ok = _guarded_rmtree(candidate, base=base)
        if removed_ok:
            entry["bytes"] = size
            removed.append(entry)
            log(f"[sweep] removed stale wave dir {candidate.name} "
                f"({_human_bytes(size)}, age {age_min:.0f} min)")
        else:
            kept.append({**entry, "why": "remove_failed"})
    reclaimed = sum(int(item["bytes"]) for item in removed)
    for item in kept:
        log(f"[sweep] kept {item['name']} ({item['why']}, age {item['age_min']} min)")
    log(f"[sweep] reclaimed {_human_bytes(reclaimed)} "
        f"({len(removed)} dir(s) removed, {len(kept)} kept)")
    return {"removed": removed, "kept": kept, "reclaimed_bytes": reclaimed}


class WaveLock:
    """An exclusive wave lock (one MAIN+sidecar pair at a time).

    ``flock`` on a /tmp file + the holder's pid inside it.  A lock held by a
    LIVE process refuses the second wave (exit 2); a lock file whose holder
    is dead is reclaimed (flock is released by the kernel at process exit,
    so the flock attempt itself is the authority).
    """

    def __init__(self, path: str = WAVE_LOCK_PATH) -> None:
        self.path = Path(path)
        self.handle: Any = None
        self.acquired = False

    def acquire(self) -> tuple[bool, str]:
        self.handle = open(self.path, "a+", encoding="utf-8")
        try:
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in {errno.EAGAIN, errno.EACCES}:
                holder = ""
                try:
                    self.handle.seek(0)
                    holder = self.handle.read().strip()
                except OSError:
                    pass
                return False, (
                    f"another notify-e2e wave holds {self.path} "
                    f"(holder pid={holder or 'unknown'}); refusing to run a "
                    "second MAIN+sidecar pair"
                )
            raise
        self.acquired = True
        self.handle.seek(0)
        self.handle.truncate()
        self.handle.write(str(os.getpid()))
        self.handle.flush()
        return True, ""

    def release(self) -> None:
        if self.handle is None:
            return
        if self.acquired:
            # Only the holder clears the pid: a refused second wave must
            # never erase the live holder's marker.
            try:
                self.handle.seek(0)
                self.handle.truncate()
                fcntl.flock(self.handle, fcntl.LOCK_UN)
            except OSError:
                pass
            self.acquired = False
        try:
            self.handle.close()
        except OSError:
            pass
        self.handle = None


def _shared_cache_dirs() -> dict[str, Path]:
    """The cross-wave package caches (created on first use, never swept).

    They sit beside the wave roots (``/tmp/notify-e2e-shared-cache-*``)
    but NOT under the 8-char wave glob, so the stale sweep can never
    remove them.
    """
    base = Path("/tmp/notify-e2e-shared-cache")
    dirs = {"npm": base / "npm", "uv": base / "uv"}
    for path in dirs.values():
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    return dirs


def free_bytes(path: str = "/") -> int:
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return 0


def check_disk_backstop(*, required: int = MIN_FREE_BYTES) -> tuple[bool, str]:
    """The pre-run disk check: refuse to start below the floor."""
    avail = free_bytes("/")
    if avail < required:
        return False, (
            f"only {_human_bytes(avail)} free on / (need >= "
            f"{_human_bytes(required)}); refusing to start a wave"
        )
    return True, f"{_human_bytes(avail)} free on /"


def http_call(
    method: str,
    url: str,
    *,
    json_body: Any = None,
    form_body: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
    timeout: float = 60.0,
    follow_redirects: bool = True,
) -> tuple[int, dict[str, str], bytes]:
    """A minimal HTTP client (no third-party deps on the harness)."""
    data: bytes | None = None
    hdrs = dict(headers or {})
    if json_body is not None:
        data = json.dumps(json_body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    elif form_body is not None:
        data = urllib.parse.urlencode(form_body).encode()
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    if cookies:
        hdrs["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    request = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    opener = (
        urllib.request.build_opener()
        if follow_redirects
        else urllib.request.build_opener(_NoRedirect)
    )
    try:
        with opener.open(request, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


import urllib.parse  # noqa: E402  (kept below the docstring constants)


def wait_for_http(
    url: str, *, deadline_s: float, label: str, expect: tuple[int, ...] = (200,)
) -> tuple[float, int, bytes]:
    """Poll ``url`` until it answers one of ``expect`` (or the deadline)."""
    started = time.monotonic()
    last: tuple[int, bytes] | None = None
    while time.monotonic() - started < deadline_s:
        try:
            code, _headers, body = http_call("GET", url, timeout=3.0)
            last = (code, body)
            if code in expect:
                return time.monotonic() - started, code, body
        except Exception as exc:  # noqa: BLE001
            last = (-1, f"{type(exc).__name__}: {exc}".encode())
        time.sleep(0.5)
    last_repr = repr(last) if last else "None"
    raise HarnessError(
        f"{label} did not answer {expect} within {deadline_s:.0f}s "
        f"(last={last_repr})"
    )


@dataclass
class Process:
    """One spawned daemon process (exact-PID teardown)."""

    name: str
    proc: subprocess.Popen
    log_path: Path
    started_at: float = field(default_factory=time.monotonic)

    @property
    def pid(self) -> int:
        return self.proc.pid

    def alive(self) -> bool:
        return self.proc.poll() is None

    def tail(self, lines: int = 60) -> str:
        try:
            text = self.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        return "\n".join(text.splitlines()[-lines:])


# ─────────────────────────────────────────────────────────────────────
# The harness
# ─────────────────────────────────────────────────────────────────────


class Harness:
    """One fenced real-boot session: MAIN + sidecar on the same dev DB."""

    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.main_port: int = int(getattr(args, "main_port", DEFAULT_MAIN_PORT))
        self.sidecar_port: int = int(
            getattr(args, "sidecar_port", DEFAULT_SIDECAR_PORT)
        )
        self.main_base = main_base(self.main_port)
        self.sidecar_base = sidecar_base(self.sidecar_port)
        self.procs: list[Process] = []
        self.root: Path | None = None
        self._fence_base: Path = Path("/tmp")
        self.code_root: Path | None = None
        self.env_values: dict[str, str] = {}
        self.evidence: dict[str, Any] = {}
        self.evidence_dir: Path | None = None
        self.results: list[dict[str, Any]] = []
        self.timeline: list[dict[str, Any]] = []
        self.logs_copied: list[dict[str, Any]] = []
        # THE PACK BUDGET: the wave's wall clock.  The poll windows are
        # DERIVED from it (never a fixed 240 s) so a leg finishes — or
        # fails WITH its evidence — inside the pack's cap.  The cap is
        # SCENARIO-AWARE (scale-* -> 600 s, others -> 300 s; the wrapper
        # applies the same rule) and the budget follows it.
        self.started_monotonic = time.monotonic()
        self.pack_cap_s, self.pack_cap_source = _pack_cap_s(
            getattr(args, "scenario", None)
        )
        self.budget_s = _pack_budget_s(
            self.pack_cap_s, getattr(args, "scenario", None)
        )
        # The incremental evidence streams (appended AS THE EVENTS HAPPEN
        # so a cap-killed wave is still auditable at body level).
        self._streams: dict[str, Any] = {}
        # The children-first teardown's record (one entry per child).
        self.child_kill_log: list[dict[str, Any]] = []
        # The creator's model (the scale legs' TTQA lever) + its source.
        self.creator_model: str | None = None
        self.creator_model_source: str = "daemon-default"
        self.model_list_ids: list[str] = []
        self.creator_agent_id: str | None = None
        self.tag_prefix = f"notify-e2e-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
        self.created: dict[str, list[str]] = {
            "project_ids": [], "instance_ids": [], "view_ids": [],
            "custom_agents": [],
        }
        self.custom_agent_id: str | None = None
        self.custom_agent_user_name: str | None = None
        # The teardown safety net: an atexit hook + SIGTERM/SIGINT handlers
        # that raise SystemExit (so the run() finally still executes).
        self._wave_finished = False
        self._installed_handlers: dict[int, Any] = {}
        atexit.register(self._atexit_cleanup)

    # ── fence ─────────────────────────────────────────────────────────

    def make_fence(self, *, base: Path | None = None) -> None:
        base = Path("/tmp") if base is None else base
        self._fence_base = base
        root = Path(tempfile.mkdtemp(prefix="notify-e2e-", dir=str(base)))
        self.root = root
        (root / "home").mkdir()
        for sub in (".config", ".local/share", ".cache", "logs"):
            (root / "home" / sub).mkdir(parents=True, exist_ok=True)
        (root / "data").mkdir()
        (root / "sidecar-data").mkdir()
        (root / "logs").mkdir()
        (root / "tmp").mkdir()
        self._install_signal_handlers()

    def _install_signal_handlers(self) -> None:
        """SIGTERM/SIGINT -> SystemExit so the finally teardown still runs.

        A bare SIGTERM (the pack's ``timeout``) kills the interpreter and
        the ``finally`` never executes; converting it to SystemExit unwinds
        the stack normally.  The prior handlers are restored at cleanup.
        """
        def _handler(signum: int, _frame: Any) -> None:
            raise SystemExit(128 + signum)

        for signum in (signal.SIGTERM, signal.SIGINT):
            try:
                self._installed_handlers[signum] = signal.signal(signum, _handler)
            except (ValueError, OSError):
                pass

    def _restore_signal_handlers(self) -> None:
        for signum, previous in self._installed_handlers.items():
            try:
                signal.signal(signum, previous)
            except (ValueError, OSError):
                pass
        self._installed_handlers.clear()

    def _atexit_cleanup(self) -> None:
        """Last-resort net when the interpreter exits without a finally.

        THE CHILDREN DIE FIRST here too: a leaked MAIN outlives the wave
        and keeps finalizing jobs against the shared dev DB (MEASURED:
        ~4 min).  Then the wave root is removed.
        """
        if self._wave_finished or self.root is None:
            return
        self._wave_finished = True
        try:
            self.check_fence()
        except HarnessError:
            return
        try:
            self._kill_children(grace_s=5.0)
        except Exception:  # noqa: BLE001 — the net must never raise
            pass
        shutil.rmtree(self.root, ignore_errors=True)
        if not self.root.exists():
            print(f"[atexit] removed leaked wave dir {self.root}", file=sys.stderr)

    def check_fence(self) -> None:
        """The escape guard: ANY rm must sit behind this shape check."""
        root = self.root
        prefix = str(self._fence_base / "notify-e2e-")
        if root is None or not str(root).startswith(prefix):
            raise HarnessError(f"fence escape guard tripped: {root!r}")
        resolved = root.resolve()
        if resolved == self._fence_base.resolve() or resolved == Path.home():
            raise HarnessError(f"fence escape guard tripped (resolved): {root!r}")
        if len(root.name) != len("notify-e2e-XXXXXXXX"):
            raise HarnessError(f"fence escape guard tripped (shape): {root!r}")

    def cleanup_fence(self) -> dict[str, Any]:
        """Remove the wave root (the escape guard runs BEFORE any rm).

        Returns the teardown measurement: the dir size at teardown, the
        reclaimed bytes, and whether the dir is gone.
        """
        self.check_fence()
        assert self.root is not None
        size = dir_size_bytes(self.root)
        # The breakdown (what dominates a wave) rides the evidence JSON.
        breakdown = []
        for child in sorted(self.root.iterdir(), key=lambda c: c.name):
            if child.is_dir() and not child.is_symlink():
                child_bytes = dir_size_bytes(child)
            else:
                try:
                    child_bytes = child.lstat().st_size
                except OSError:
                    child_bytes = 0
            breakdown.append({"name": child.name, "bytes": child_bytes})
        breakdown.sort(key=lambda item: int(item["bytes"]), reverse=True)
        shutil.rmtree(self.root, ignore_errors=True)
        gone = not self.root.exists()
        self._wave_finished = True
        self._restore_signal_handlers()
        result = {
            "wave_dir": str(self.root),
            "bytes_at_teardown": size,
            "human_at_teardown": _human_bytes(size),
            "reclaimed_bytes": size if gone else 0,
            "removed": gone,
            "breakdown": breakdown[:8],
        }
        print(
            f"[teardown] wave dir {self.root.name}: {_human_bytes(size)} "
            f"-> {'removed' if gone else 'STILL PRESENT'}",
            file=sys.stderr,
        )
        return result

    def mark_kept(self) -> None:
        """``--keep``: the wave root is deliberately retained (no atexit rm)."""
        self._wave_finished = True
        self._restore_signal_handlers()

    # ── env ───────────────────────────────────────────────────────────

    def load_env(self) -> None:
        fence_env = read_env_file(WT / ".env")
        required_fence = (
            "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
            "POSTGRES_USER", "POSTGRES_PASSWORD", "DAEMON_PORT",
        )
        missing = [k for k in required_fence if not fence_env.get(k)]
        if missing:
            raise HarnessError(
                f"WT/.env is missing {missing} (a fenced boot needs them)"
            )
        self.env_values.update(fence_env)
        # The LLM keys (and the cipher key when the fence lacks it) come
        # from the dev checkout READ-ONLY. Parse silently; never echo.
        dev_env = read_env_file(DEV_CHECKOUT / ".env")
        missing_llm = [k for k in LLM_KEYS if not dev_env.get(k)]
        if missing_llm:
            raise HarnessError(
                f"the dev checkout {DEV_CHECKOUT}/.env is missing {missing_llm} "
                "— the creator turns need a real LLM (do not guess, do not "
                "use the live install's env)"
            )
        for key in LLM_KEYS + EXTRA_KEYS:
            if dev_env.get(key):
                self.env_values[key] = dev_env[key]
        # The fence's own values win for the DB and the port.
        self.env_values["DAEMON_PORT"] = fence_env["DAEMON_PORT"]
        self.evidence["env_fingerprints"] = {
            key: sha8(value)
            for key, value in sorted(self.env_values.items())
            if key.startswith(("POSTGRES", "OPENAI", "SYSTEM_ENCRYPTION", "DAEMON"))
        }
        self.evidence["env_source"] = {
            key: ("WT/.env" if key in fence_env else str(DEV_CHECKOUT / ".env"))
            for key in sorted(self.env_values)
        }

    def create_custom_agent_row(
        self,
        code_root: Path,
        *,
        llm_model: str | None = None,
        tools_allow: list[str] | None = None,
    ) -> str:
        """Create a DB-defined custom agent the way the product does.

        Uses the SAME repository + lifecycle service the daemon's
        ``POST /api/custom-agents`` route uses (R-A1: config row + v1
        approved prompt_versions in one transaction). Runs in the
        harness process against the shared dev DB BEFORE boot, so both
        MAIN and the sidecar discover it at startup (the sidecar
        lifespan mirrors ``discover_custom_agents``).

        ``llm_model`` is the PRODUCT's own declared-model slot (the same
        field the HTTP route's body carries): the spawned instance
        resolves it as the agent's model, so the scale legs can put the
        creator on a fast chat model WITHOUT touching a product file and
        WITHOUT hand-rolling a metadata write.

        Returns the wire-form agent_id (``custom:<user_name>``).
        """
        import sys
        if str(code_root) not in sys.path:
            sys.path.insert(0, str(code_root))
        # Build a psycopg engine from the fence env (same shape the
        # daemon uses).
        from sqlalchemy import create_engine
        from sqlalchemy.engine import URL
        host = self.env_values["POSTGRES_HOST"]
        port = int(self.env_values["POSTGRES_PORT"])
        db = self.env_values["POSTGRES_DB"]
        user = self.env_values["POSTGRES_USER"]
        password = self.env_values["POSTGRES_PASSWORD"]
        url = URL.create(
            drivername="postgresql+psycopg",
            username=user,
            password=password,
            host=host,
            port=port,
            database=db,
        ).render_as_string(hide_password=False)
        engine = create_engine(url, echo=False, pool_pre_ping=True)

        from daemon.repositories.factory import (
            create_custom_agent_config_repository,
        )
        from daemon.repositories.prompt_version.repository import (
            PromptVersionRepository,
            ActorContext,
        )
        from daemon.services.custom_agent_lifecycle_service import (
            CustomAgentLifecycleService,
        )
        import asyncio

        cfg_repo = create_custom_agent_config_repository(
            engine=engine, create_tables=True
        )
        pv_repo = PromptVersionRepository(engine=engine)
        # Ensure prompt_versions table exists too.
        try:
            from sqlmodel import SQLModel
            from daemon.repositories.prompt_version.models import (
                PromptVersion, PromptAuditEvent, PromptTemplateBaseline,
            )
            SQLModel.metadata.create_all(engine)
        except Exception:
            pass
        svc = CustomAgentLifecycleService(
            config_repo=cfg_repo, prompt_version_repo=pv_repo
        )
        user_name = "notifye2e" + self.tag_prefix.replace("-", "").lower()[-8:]
        # keep it short / valid (alphanumeric + hyphen + underscore)
        user_name = "notifye2e" + str(int(time.time()))[-6:]
        actor = ActorContext(
            subject="notify-e2e-harness@example.com",
            auth_method="session",
            instance_id=None,
            agent_id=None,
            version_tag="",
        )

        async def _run():
            return await svc.create_custom_agent(
                user_name=user_name,
                name=f"Notify E2E {user_name}",
                actor=actor,
                soul_md=(
                    "You are a notify-e2e custom agent. "
                    "When asked to summarize, answer in one short sentence."
                ),
                description="ephemeral custom agent (notify e2e)",
                # The PRODUCT's declared-model slot (the HTTP route's
                # body carries the same field) + the tools the scale
                # legs need (the mid-turn leg runs a slow bash call).
                **({"llm_model": llm_model} if llm_model else {}),
                **({"tools_allow": tools_allow} if tools_allow else {}),
            )

        result = asyncio.run(_run())
        agent_id = result["agent_id"]
        self.custom_agent_id = agent_id
        self.custom_agent_user_name = user_name
        self.created.setdefault("custom_agent_ids", []).append(agent_id)
        try:
            engine.dispose()
        except Exception:
            pass
        return agent_id

    def base_env(self, *, data_dir: Path, log_dir: Path) -> dict[str, str]:
        """The common fenced environment for BOTH processes.

        NOT inherited: the parent environment is dropped except PATH and
        the locale (an ambient POSTGRES_* or OPENAI_* must never leak in).
        """
        home = self.root / "home"  # type: ignore[union-attr]
        shared = _shared_cache_dirs()
        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "LANG": "C.UTF-8",
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local/share"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "TMPDIR": str(self.root / "tmp"),  # type: ignore[union-attr]
            # The package-manager caches are SHARED across waves (measured:
            # ~109 MB .npm + ~76 MB uv per wave when each wave re-fetched
            # them). They are caches, not state: sharing them is safe and
            # the stale sweep never touches them (they live outside the
            # wave root).
            "npm_config_cache": str(shared["npm"]),
            "UV_CACHE_DIR": str(shared["uv"]),
            "PYTHONDONTWRITEBYTECODE": "1",
            "ENSEMBLE_SELF_ENV": "dev",
            "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES": "0",
            "ENSEMBLE_DATA_DIR": str(data_dir),
            "DAEMON_LOG_DIR": str(log_dir),
            "DAEMON_HOST": "127.0.0.1",
            "HOST": "127.0.0.1",
            "POSTGRES_HOST": self.env_values["POSTGRES_HOST"],
            "POSTGRES_PORT": self.env_values["POSTGRES_PORT"],
            "POSTGRES_DB": self.env_values["POSTGRES_DB"],
            "POSTGRES_USER": self.env_values["POSTGRES_USER"],
            "POSTGRES_PASSWORD": self.env_values["POSTGRES_PASSWORD"],
            # The bind port is the KNOB (the fence .env carries the
            # dev port; a pack-parallel run overrides it). The config
            # substitutes ${PORT:-8088} from the env, so PORT and
            # DAEMON_PORT must BOTH carry the requested port.
            "PORT": str(self.main_port),
            "HOST": "127.0.0.1",
            "DAEMON_PORT": str(self.main_port),
            "DAEMON_HOST": "127.0.0.1",
            # The dev checkout's LLM lane (a real LLM for the creator turns).
            "OPENAI_BASE_URL": self.env_values["OPENAI_BASE_URL"],
            "OPENAI_API_KEY": self.env_values["OPENAI_API_KEY"],
            "OPENAI_MODEL": self.env_values["OPENAI_MODEL"],
            # A first boot against the shared dev DB is the ambient tier.
            "ENSEMBLE_DB_AMBIENT_ALLOW": "1",
            # The RAM guard's own budget must not refusal-loop the boot.
            "ENSEMBLE_RAM_GUARD": "0",
            # Scale scenarios lift the per-view notify cap (default 5/hour)
            # so 10 notifies with distinct hashes all queue. Other
            # scenarios keep the default cap to exercise the 429 path.
            **({"ENSEMBLE_LIVE_VIEW_NOTIFY_MAX_PER_HOUR": "1000"}
               if str(getattr(self.args, "scenario", "")).startswith("scale")
               else {}),
        }
        if self.env_values.get("SYSTEM_ENCRYPTION_KEY"):
            env["SYSTEM_ENCRYPTION_KEY"] = self.env_values["SYSTEM_ENCRYPTION_KEY"]
        env.update(SIDE_EFFECT_OVERRIDES)
        return env

    # ── code root ────────────────────────────────────────────────────

    def prepare_code_root(self) -> None:
        """Pristine export (``--code-sha``) or the worktree (``--code-root``).

        The export is SPARSE: the daemon import + boot only needs the
        product tree, never the test corpus or the agent record dirs
        (``.agents`` is 198 MB of planning/RESULTS tracked content).  The
        sparse set is the whole top-level tree MINUS the pure-record
        dirs; a missing required path falls back to the full archive
        (correctness over bytes).
        """
        if self.args.code_root:
            self.code_root = Path(self.args.code_root).resolve()
            return
        sha = self.args.code_sha
        if not sha:
            self.code_root = WT
            return
        assert self.root is not None
        target = self.root / "code"
        target.mkdir()
        sparse = self._sparse_export(sha, target)
        if not sparse:
            # Fallback: the full archive (a sparse set that misses a
            # required path must never boot a half tree).
            shutil.rmtree(target, ignore_errors=True)
            target.mkdir()
            archive = subprocess.run(
                ["git", "archive", sha],
                cwd=str(WT), capture_output=True, check=True,
            )
            subprocess.run(
                ["tar", "-x", "-C", str(target)],
                input=archive.stdout, check=True,
            )
        self.code_root = target
        self.record("code_export", {
            "sparse": sparse,
            "bytes": dir_size_bytes(target),
            "human": _human_bytes(dir_size_bytes(target)),
        })

    #: The top-level trees dropped from the sparse code export: pure
    #: record dirs (agent planning/RESULTS/evidence) and the test corpus.
    #: ``.agents/shared/metrics/tool-categories.json`` is the one runtime
    #: read under ``.agents`` and is re-added explicitly.
    SPARSE_EXCLUDES = (
        ".agents", "tests", "test", "test-results", "legacy",
        "docs", "backup", "str", "spike", "tools",
    )

    def _sparse_export(self, sha: str, target: Path) -> bool:
        # An exclude magic path can never be RE-INCLUDED in the same
        # pathspec list (git applies excludes last), so the one runtime
        # read under .agents rides a SECOND archive into the same target.
        pathspecs = [f":(exclude){name}" for name in self.SPARSE_EXCLUDES]
        for extra in (None, ".agents/shared/metrics/tool-categories.json"):
            if extra:
                # Its OWN archive: an exclude magic path can never be
                # re-included beside the excludes (they apply last).
                argv = ["git", "archive", sha, f":(top){extra}"]
            else:
                argv = ["git", "archive", sha, ":(top)", *pathspecs]
            archive = subprocess.run(
                argv, cwd=str(WT), capture_output=True,
            )
            if archive.returncode != 0:
                return False
            extract = subprocess.run(
                ["tar", "-x", "-C", str(target)], input=archive.stdout,
            )
            if extract.returncode != 0:
                return False
        return True

    def venv_python(self) -> Path:
        return WT / ".venv" / "bin" / "python"

    def assert_import_resolves(self) -> str:
        assert self.code_root is not None
        probe = subprocess.run(
            [
                str(self.venv_python()), "-c",
                "import daemon,sys; print(daemon.__file__)",
            ],
            cwd=str(self.code_root),
            env={
                **{k: v for k, v in os.environ.items() if k in {"PATH", "LANG"}},
                "PYTHONPATH": str(self.code_root),
                "PYTHONDONTWRITEBYTECODE": "1",
                "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES": "0",
                "ENSEMBLE_SELF_ENV": "dev",
            },
            capture_output=True, text=True, timeout=120,
        )
        if probe.returncode != 0:
            raise HarnessError(
                "`import daemon` does not resolve under the code root: "
                + probe.stderr.strip()[-800:]
            )
        resolved = probe.stdout.strip().splitlines()[-1]
        if not resolved.startswith(str(self.code_root)):
            raise HarnessError(
                f"daemon.__file__={resolved} is NOT under the code root "
                f"{self.code_root} (the .pth must lose to cwd+PYTHONPATH)"
            )
        return resolved

    # ── boot ─────────────────────────────────────────────────────────

    def spawn(self, name: str, argv: list[str], env: dict[str, str]) -> Process:
        assert self.root is not None
        log_path = self.root / "logs" / f"{name}.log"
        log_file = open(log_path, "wb")  # noqa: SIM115 (owned by the process)
        proc = subprocess.Popen(
            argv,
            cwd=str(self.code_root),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        log_file.close()
        p = Process(name=name, proc=proc, log_path=log_path)
        self.procs.append(p)
        return p

    def boot_main(self) -> dict[str, Any]:
        assert self.root is not None and self.code_root is not None
        env = self.base_env(
            data_dir=self.root / "data", log_dir=self.root / "logs"
        )
        proc = self.spawn(
            "main", [str(self.venv_python()), "-m", "daemon"], env,
        )
        booted, code, _body = wait_for_http(
            f"{self.main_base}/livez", deadline_s=BOOT_DEADLINE_S,
            label="MAIN /livez",
        )
        ready_s, ready_code, _ = wait_for_http(
            f"{self.main_base}/readyz",
            deadline_s=max(10.0, BOOT_DEADLINE_S - booted),
            label="MAIN /readyz",
        )
        bound = self._assert_bound_port(proc, self.main_port, "MAIN")
        self.phase(
            "main_boot", port=self.main_port, bound_port=bound,
            livez_seconds=round(booted, 1),
            readyz_seconds=round(booted + ready_s, 1),
        )
        return {
            "pid": proc.pid,
            "port": self.main_port,
            "bound_port": bound,
            "livez_seconds": round(booted, 1),
            "readyz_seconds": round(booted + ready_s, 1),
            "livez_code": code,
            "readyz_code": ready_code,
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
        proc = self.spawn(
            "sidecar", [str(self.venv_python()), "-m", "daemon"], env,
        )
        booted, code, body = wait_for_http(
            f"{self.sidecar_base}/views/livez",
            deadline_s=BOOT_DEADLINE_S,
            label="sidecar /views/livez",
        )
        bound = self._assert_bound_port(proc, self.sidecar_port, "sidecar")
        self.phase(
            "sidecar_boot", port=self.sidecar_port, bound_port=bound,
            boot_seconds=round(booted, 1),
            custom_agent_discovery=len(
                _custom_agent_discovery_lines(proc)
            ),
        )
        return {
            "pid": proc.pid,
            "port": self.sidecar_port,
            "bound_port": bound,
            "boot_seconds": round(booted, 1),
            "health_code": code,
            "health_body": json.loads(body) if body else {},
            "slo_120s": booted <= BOOT_SLO_S,
            # THE SIDECAR-SIDE RESOLUTION EVIDENCE: the sidecar's OWN
            # lifespan mirrors MAIN's custom-agent discovery, so a
            # DB-defined custom agent resolves IN THE SIDECAR PROCESS.
            "custom_agent_discovery": _custom_agent_discovery_lines(proc),
        }

    def _assert_bound_port(self, proc: Process, port: int, label: str) -> int:
        """Assert the process bound the REQUESTED port (not the default).

        The bind-retry log line is the proof (``Bound 127.0.0.1:<port> on
        attempt N``). A mismatch means the port knob did not reach the
        process — the run is refused (never silently probed on the wrong
        port).
        """
        deadline = time.monotonic() + 30
        bound: int | None = None
        while time.monotonic() < deadline:
            for line in proc.log_path.read_text(
                encoding="utf-8", errors="replace"
            ).splitlines():
                match = re.search(r"Bound 127\.0\.0\.1:(\d+) on attempt", line)
                if match:
                    bound = int(match.group(1))
                    break
            if bound is not None:
                break
            time.sleep(0.5)
        if bound is None:
            raise HarnessError(f"{label} never logged a bind line")
        if bound != port:
            raise HarnessError(
                f"{label} bound port {bound} but the harness asked for {port}"
            )
        return bound

    # ── budget ─────────────────────────────────────────────────────────

    def budget_deadline(self) -> float:
        """The monotonic deadline of THIS wave (pack start + budget)."""
        return self.started_monotonic + self.budget_s

    def remaining_budget(self, reserve_s: float = POLL_RESERVE_S) -> float:
        """The poll window LEFT: ``deadline - now - reserve``.

        The reserve covers the probe + the children-first teardown + the
        evidence write + the wave-dir removal.  NEVER a fixed window: a
        wave that booted slowly (or a pack with a smaller cap) gets a
        proportionally smaller poll window, so the leg finishes INSIDE
        the cap instead of being killed by it.
        """
        return max(
            0.0, self.budget_deadline() - time.monotonic() - reserve_s
        )

    def budget_report(self) -> dict[str, Any]:
        now = time.monotonic()
        return {
            "budget_s": self.budget_s,
            "budget_source": os.environ.get(PACK_BUDGET_ENV) or "derived",
            "cap_s": self.pack_cap_s,
            "cap_source": self.pack_cap_source,
            "elapsed_s": round(now - self.started_monotonic, 1),
            "remaining_s": round(max(0.0, self.budget_deadline() - now), 1),
            "reserve_s": POLL_RESERVE_S,
        }

    # ── incremental evidence streams ──────────────────────────────────

    #: The streams are appended AS THE EVENTS HAPPEN.  Only
    #: ``timeline.jsonl`` used to survive a cap-killed wave (the final
    #: ``write_evidence`` ran AFTER the scenario), so a killed wave had a
    #: phase trail but no body-level evidence.  Every stream below is
    #: appended + flushed (+fsync) as its event happens.
    STREAM_NAMES = (
        "notify-observations",   # one line per notify: status + body + stamp
        "batch-poll-snapshots",  # the scale poll's per-iteration snapshots
        "probe-results",         # the parallel-queue-unblocked probe
        "lane-counts",           # the lane row counts (every read)
        "wave-events",           # the lifecycle events (boot/teardown/kill)
    )

    def open_stream(self, name: str) -> None:
        """Open ONE append-only JSONL stream in the evidence dir."""
        if self.evidence_dir is None:
            return
        handle = self._streams.get(name)
        if handle is not None:
            return
        try:
            handle = open(
                self.evidence_dir / f"{name}.jsonl", "a", encoding="utf-8"
            )
        except OSError:
            return
        self._streams[name] = handle

    def stream_write(self, name: str, payload: Any) -> None:
        """APPEND one line to a stream and FLUSH it (durably).

        The flush (+fsync) is the whole point: a wave killed by the
        pack's cap must leave the body-level evidence ON DISK, not in a
        buffer that dies with the process.
        """
        handle = self._streams.get(name)
        if handle is None:
            self.open_stream(name)
            handle = self._streams.get(name)
        if handle is None:
            return
        entry = {
            "at": now_iso(),
            "t": round(time.monotonic(), 1),
            "event": payload,
        }
        try:
            handle.write(json.dumps(entry, default=str) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        except (OSError, ValueError, TypeError):
            pass

    def close_streams(self) -> None:
        for handle in self._streams.values():
            try:
                handle.flush()
                os.fsync(handle.fileno())
                handle.close()
            except (OSError, ValueError):
                pass
        self._streams.clear()

    # ── teardown ────────────────────────────────────────────────────

    #: The child's SIGTERM grace.  The daemon DRAINS its in-flight work
    #: on SIGTERM (a graceful shutdown), so the grace is SHORT and the
    #: SIGKILL escalation is unconditional: a cap-killed wave must never
    #: leave a MAIN outliving it (MEASURED: MAIN outlived the wave by
    #: ~4 min while jobs 6-10 kept finalizing against the dev DB).
    CHILD_SIGTERM_GRACE_S = 10.0
    CHILD_SIGKILL_GRACE_S = 5.0

    def _kill_children(
        self, *, grace_s: float | None = None
    ) -> list[dict[str, Any]]:
        """Kill every spawned child BY EXACT PID: SIGTERM -> SIGKILL.

        THE ORDERING IS THE CONTRACT: the children die FIRST (they are
        the only thing that can outlive the wave), THEN the evidence is
        written, THEN the wave dir is removed.  One record per child:
        ``{name, pid, exit_code, sigterm, sigkill, elapsed_s}``.
        """
        grace = self.CHILD_SIGTERM_GRACE_S if grace_s is None else grace_s
        killed: list[dict[str, Any]] = []
        for p in reversed(self.procs):
            started = time.monotonic()
            entry: dict[str, Any] = {"name": p.name, "pid": p.pid}
            if p.alive():
                try:
                    os.kill(p.pid, signal.SIGTERM)
                    entry["sigterm"] = "sent"
                except ProcessLookupError:
                    entry["sigterm"] = "already_gone"
                try:
                    p.proc.wait(timeout=grace)
                    entry["sigterm"] = "exited"
                except subprocess.TimeoutExpired:
                    entry["sigterm"] = "escalated"
                    try:
                        os.kill(p.pid, signal.SIGKILL)
                        entry["sigkill"] = "sent"
                    except ProcessLookupError:
                        entry["sigkill"] = "already_gone"
                    try:
                        p.proc.wait(timeout=self.CHILD_SIGKILL_GRACE_S)
                    except subprocess.TimeoutExpired:
                        entry["sigkill"] = "still_running"
            else:
                entry["sigterm"] = "not_running"
            entry["exit_code"] = p.proc.returncode
            entry["elapsed_s"] = round(time.monotonic() - started, 2)
            killed.append(entry)
            self.stream_write("wave-events", {"event": "child_killed", **entry})
        self.procs.clear()
        return killed

    def teardown(self) -> dict[str, Any]:
        """CHILDREN FIRST, then the ports, then the measurement."""
        started = time.monotonic()
        killed = self._kill_children()
        for port in (self.main_port, self.sidecar_port):
            deadline = time.monotonic() + 10
            while not port_free(port) and time.monotonic() < deadline:
                time.sleep(0.5)
        self.child_kill_log = killed
        result = {
            "processes": killed,
            "elapsed_s": round(time.monotonic() - started, 2),
            "ports_free": {
                self.main_port: port_free(self.main_port),
                self.sidecar_port: port_free(self.sidecar_port),
            },
        }
        self.stream_write("wave-events", {"event": "teardown", **result})
        return result

    def write_wave_teardown(self, final: dict[str, Any]) -> None:
        """WRITE ``wave-teardown.json`` — the cap-kill audit trail.

        ``{child pids, exit statuses, elapsed, the wave dir, the
        reclaimed bytes, the order that ran}``.  It lands AFTER the wave
        dir is removed, so it carries the reclamation measurement too.
        """
        if self.evidence_dir is None:
            return
        payload = {
            "at": now_iso(),
            "order": [
                "kill_children (SIGTERM -> SIGKILL, exact pid)",
                "copy_logs",
                "write_evidence",
                "remove_wave_dir",
                "write_wave_teardown",
            ],
            "children": self.child_kill_log,
            "teardown": final.get("teardown"),
            "wave_teardown": final.get("wave_teardown"),
            "fence": final.get("fence"),
            "budget": final.get("budget"),
        }
        try:
            (self.evidence_dir / "wave-teardown.json").write_text(
                json.dumps(payload, indent=2, default=str), encoding="utf-8"
            )
        except OSError:
            pass

    # ── evidence ────────────────────────────────────────────────────

    def open_evidence(self) -> None:
        # The stamp is SECOND-resolution and other lanes run this harness
        # concurrently on the same host: a pid suffix keeps each run's dir
        # unique (a collision would make a later `ls -dt` read the WRONG
        # run's evidence).
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.evidence_dir = Path(
            f"/tmp/notify-e2e-evidence-{stamp}-{os.getpid()}"
        )
        self.evidence_dir.mkdir(parents=True, exist_ok=False)
        # The streams are OPENED NOW (before the scenario) so a
        # cap-killed wave leaves body-level evidence on disk.
        for name in self.STREAM_NAMES:
            self.open_stream(name)
        self.stream_write(
            "wave-events",
            {"event": "evidence_opened", "budget": self.budget_report()},
        )

    def record(self, name: str, payload: Any) -> None:
        self.results.append({"name": name, "at": now_iso(), "payload": payload})

    def phase(self, name: str, **fields: Any) -> None:
        """Record a phase marker — written IMMEDIATELY to the evidence dir.

        A run killed by the pack's ``timeout <cap>`` never reaches the final
        evidence write, so the timeline is the only record of where the
        budget went. Every line is flushed at once.
        """
        entry = {"phase": name, "at": now_iso(), "t": round(time.monotonic(), 1)}
        entry.update(fields)
        self.timeline.append(entry)
        if self.evidence_dir is not None:
            try:
                with open(self.evidence_dir / "timeline.jsonl", "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry, default=str) + "\n")
                    handle.flush()
            except OSError:
                pass

    def write_evidence(self, final: dict[str, Any]) -> dict[str, Any]:
        """Write the evidence AND RETURN the REDACTED dict.

        MA-7: the caller (``run()``) prints EXACTLY this dict — the raw
        ``final`` never reaches stdout.  The redacted dict is built even
        when the evidence dir is missing (the print must be safe either
        way).
        """
        redacted = _redact(final, secrets=self._secret_values())
        redacted["timeline"] = self.timeline
        if self.evidence_dir is not None:
            (self.evidence_dir / "evidence.json").write_text(
                json.dumps(redacted, indent=2, default=str), encoding="utf-8"
            )
            (self.evidence_dir / "ROWS.md").write_text(
                _rows_markdown(redacted), encoding="utf-8"
            )
        return redacted

    def copy_logs(self) -> None:
        """Copy the daemon logs into the evidence dir: TAIL-CAPPED + gzipped.

        A multi-hundred-MB ``ensemble.log`` must never land in the evidence
        dir: keep the last ``EVIDENCE_LOG_TAIL_BYTES`` (the failure window),
        redact, and gzip.  The full log stays in the wave root until the
        fence is removed.
        """
        if self.evidence_dir is None or self.root is None:
            return
        copied: list[dict[str, Any]] = []
        for log in sorted((self.root / "logs").glob("*.log")):
            try:
                size = log.stat().st_size
                with open(log, "rb") as handle:
                    if size > EVIDENCE_LOG_TAIL_BYTES:
                        handle.seek(size - EVIDENCE_LOG_TAIL_BYTES)
                    tail = handle.read()
            except OSError:
                continue
            text = tail.decode("utf-8", errors="replace")
            if size > EVIDENCE_LOG_TAIL_BYTES:
                text = (
                    f"[... truncated: showing the last {EVIDENCE_LOG_TAIL_BYTES} "
                    f"of {size} bytes ...]\n" + text
                )
            redacted = _redact_text(text, secrets=self._secret_values())
            target = self.evidence_dir / f"{log.stem}.log.gz"
            with gzip.open(target, "wb") as handle:
                handle.write(redacted.encode("utf-8"))
            copied.append({
                "source": log.name, "source_bytes": size,
                "evidence": target.name, "evidence_bytes": target.stat().st_size,
            })
        self.logs_copied = copied

    def _secret_values(self) -> list[str]:
        values = [
            self.env_values.get(k, "")
            for k in ("POSTGRES_PASSWORD", "OPENAI_API_KEY", "SYSTEM_ENCRYPTION_KEY")
        ]
        return [v for v in values if v]


# ─────────────────────────────────────────────────────────────────────
# Redaction
# ─────────────────────────────────────────────────────────────────────

_SENSITIVE_KEYS = (
    "token", "passcode", "password", "cookie", "grant", "api_key",
    "authorization", "secret", "wrapped", "view_write_token",
)


#: The response headers the harness is ALLOWED to keep.  The review's
#: MA-7: a raw header dict carried the live ``Set-Cookie:
#: view_grant=…`` token into the evidence and onto stdout.  Only the
#: status-relevant headers survive; a cookie / authorization / token
#: header is NEVER stored, and a header VALUE that carries a query
#: (a redirect target may carry a grant) is redacted to
#: ``<redacted:sha8>``.
HEADER_ALLOWLIST = ("content-type", "retry-after", "location")


def allowlisted_headers(headers: dict[str, Any] | None) -> dict[str, str]:
    """ONLY the allow-listed, token-free headers.

    Never a cookie, never an authorization, never a set-cookie.  The
    ``location`` value keeps its PATH but its query (a grant token may
    ride there) is rendered as ``<redacted:sha8>``.
    """
    out: dict[str, str] = {}
    for key, value in (headers or {}).items():
        name = str(key).lower()
        if name not in HEADER_ALLOWLIST:
            continue
        text = str(value)
        if name == "location":
            path, sep, query = text.partition("?")
            out[name] = (
                f"{path}?<redacted:{sha8(query)}>" if sep else path
            )
            continue
        out[name] = text
    return out


#: The header-shaped keys the evidence NEVER keeps (MA-7): a cookie /
#: authorization header is DROPPED ENTIRELY — not even its name survives
#: (the value-shape net alone would leave "Set-Cookie" behind).  Exact
#: key matching (so "set_cookie_present", a boolean evidence field, is
#: kept).
_DROPPED_KEYS = (
    "set-cookie", "set_cookie", "cookie", "authorization",
    "proxy-authorization", "www-authenticate",
)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(marker in lowered for marker in _SENSITIVE_KEYS)


def _redact(value: Any, *, secrets: list[str]) -> Any:
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if str(key).lower() in _DROPPED_KEYS:
                # MA-7: a cookie / authorization header is dropped, not
                # renamed — neither its name nor its value reaches the
                # evidence or the printed summary.
                continue
            if _is_sensitive_key(str(key)):
                out[key] = f"<redacted:{sha8(str(item))}>"
            else:
                out[key] = _redact(item, secrets=secrets)
        return out
    if isinstance(value, list):
        return [_redact(item, secrets=secrets) for item in value]
    if isinstance(value, str):
        return _redact_text(value, secrets=secrets)
    return value


#: The VALUE-shape net (MA-7): a token-shaped VALUE is redacted wherever
#: it appears, even when it is not one of the known environment secrets
#: (the live-shaped one is the view_grant cookie).  The known secrets are
#: environment-specific; these shapes are not.
_TOKEN_VALUE_RES = (
    re.compile(r"(view_grant=)([^;\s&\"']+)"),
    re.compile(r"((?:access_|refresh_|id_)?token=)([^&\s\"']+)"),
)


def _redact_text(text: str, *, secrets: list[str]) -> str:
    for secret in secrets:
        if secret and secret in text:
            text = text.replace(secret, f"<redacted:{sha8(secret)}>")
    for pattern in _TOKEN_VALUE_RES:
        text = pattern.sub(
            lambda m: f"{m.group(1)}<redacted:{sha8(m.group(2))}>",
            text,
        )
    return text


def _rows_markdown(evidence: dict[str, Any]) -> str:
    lines = ["# notify delivery harness evidence", ""]
    for result in evidence.get("results", []):
        lines.append(f"## {result['name']}")
        lines.append("```json")
        lines.append(json.dumps(result["payload"], indent=2, default=str))
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────
# Scenario plumbing (the MAIN API, the publish path, the viewer flow)
# ─────────────────────────────────────────────────────────────────────


class MainApi:
    """Thin client over the MAIN's public API (real routes only)."""

    def __init__(self, harness: Harness) -> None:
        self.h = harness

    def create_project(self, name: str) -> dict[str, Any]:
        code, _h, body = http_call(
            "POST", f"{self.h.main_base}/api/projects",
            json_body={
                "name": name,
                "project_type": "software",
                "main_directory": str(self.h.root),
                "description": "notify delivery e2e (ephemeral)",
            },
        )
        if code != 201:
            raise HarnessError(f"POST /api/projects -> {code}: {body[:400]!r}")
        return json.loads(body)

    def spawn_instance(self, agent_id: str, project_id: str) -> dict[str, Any]:
        code, _h, body = http_call(
            "POST", f"{self.h.main_base}/api/instances",
            json_body={"agent_id": agent_id, "project_id": project_id},
        )
        if code != 201:
            raise HarnessError(f"POST /api/instances -> {code}: {body[:400]!r}")
        return json.loads(body)

    def instance_info(self, instance_id: str) -> dict[str, Any]:
        code, _h, body = http_call("GET", f"{self.h.main_base}/api/instances/{instance_id}")
        if code != 200:
            raise HarnessError(f"GET /api/instances/{instance_id} -> {code}")
        return json.loads(body)

    def messages(self, instance_id: str) -> list[dict[str, Any]]:
        code, _h, body = http_call(
            "GET", f"{self.h.main_base}/api/instances/{instance_id}/messages"
        )
        if code != 200:
            raise HarnessError(f"GET messages -> {code}")
        return json.loads(body)

    def send_message(self, instance_id: str, content: str) -> dict[str, Any]:
        code, _h, body = http_call(
            "POST", f"{self.h.main_base}/api/instances/{instance_id}/messages",
            json_body={"content": content},
        )
        return {"status_code": code, "body": _safe_json(body)}

    def terminate(self, instance_id: str) -> dict[str, Any]:
        code, _h, body = http_call(
            "DELETE", f"{self.h.main_base}/api/instances/{instance_id}",
        )
        return {"status_code": code, "body": _safe_json(body)}

    def create_custom_agent(self, user_name: str) -> dict[str, Any]:
        code, _h, body = http_call(
            "POST", f"{self.h.main_base}/api/custom-agents",
            json_body={
                "user_name": user_name,
                "name": f"Notify E2E {user_name}",
                "soul_md": (
                    "You are a notify-e2e custom agent. "
                    "When asked to summarize, answer in one short sentence."
                ),
                "description": "ephemeral custom agent (notify e2e)",
            },
        )
        return {"status_code": code, "body": _safe_json(body)}


def _safe_json(body: bytes) -> Any:
    try:
        return json.loads(body)
    except Exception:  # noqa: BLE001
        return body.decode("utf-8", "replace")[:2000]


#: THE CANONICAL SHELL PAYLOAD (S2). The rigs are HERMETIC — they never
#: build the qa-app bundle — so they bake a hand-written shell page. It
#: must carry the REAL production shape, or the L3/L4 pins are satisfied
#: by a toy that production never serves:
#:   * the shell MARKER in <head>, before every script element;
#:   * exactly ONE executable inline <script nonce="__CSP_NONCE__"
#:     data-ens-boot-guard> — the boot guard;
#:   * ``__VIEWS_ORIGIN__`` exactly once, as a bare JS value;
#:   * the ``#ens-qa-boot-fallback`` container (data-testid + hidden)
#:     as the FIRST child of <body>;
#:   * the bootstrap data block, then the root element, then the build's
#:     entry script + stylesheet;
#:   * FOUR ``__CSP_NONCE__`` occurrences (root attribute, bootstrap
#:     data block, boot guard, entry script — the built-shell pin);
#:   * NO <meta http-equiv="Content-Security-Policy">.
#:
#: ONE definition, handed to BOTH snippets through the environment (the
#: snippets are f-strings — a literal inlined in each of them would
#: drift, and the braces of the bootstrap block would have to be
#: escaped inside the f-string).
_CANONICAL_SHELL = (
    "<!doctype html>\n"
    '<html lang="en">\n'
    "<head>\n"
    '  <meta charset="utf-8">\n'
    '  <meta name="ensemble-view" content="spa-shell">\n'
    "  <title>Q&amp;A</title>\n"
    '  <script nonce="__CSP_NONCE__" data-ens-boot-guard>\n'
    "    var ORIGIN = __VIEWS_ORIGIN__;\n"
    "  </script>\n"
    "</head>\n"
    "<body>\n"
    '  <div id="ens-qa-boot-fallback" data-testid="qa-boot-fallback" hidden>\n'
    '    <h1 data-testid="qa-boot-fallback-title">This Q&amp;A page could not load</h1>\n'
    '    <p data-testid="qa-boot-fallback-body">The interactive view could not be displayed on this host.</p>\n'
    '    <p data-testid="qa-boot-fallback-link-row" hidden>Open the same page on the other host:\n'
    '      <a id="ens-qa-boot-fallback-link" data-testid="qa-boot-fallback-link" rel="noopener noreferrer"></a>\n'
    "      (you will be asked for the passcode again)</p>\n"
    '    <p data-testid="qa-boot-fallback-nolink" hidden>Ask the creator for a link that opens this page on the views origin.</p>\n'
    "  </div>\n"
    '  <script type="application/json" id="ens-qa-bootstrap" '
    'nonce="__CSP_NONCE__">'
    '{"view_id": __VIEW_ID__, "token": __TOKEN__}</script>\n'
    '  <qa-root ngCspNonce="__CSP_NONCE__"></qa-root>\n'
    '  <script src="/views/public/qa-app/entry.js" type="module" '
    'nonce="__CSP_NONCE__"></script>\n'
    '  <link rel="stylesheet" href="/views/public/qa-app/entry.css">\n'
    "</body>\n"
    "</html>\n"
)


def publish_interactive_view(
    harness: Harness,
    *,
    creator_instance_id: str,
    creator_agent_id: str,
    project_id: str,
    title: str,
    questions: list[dict[str, Any]],
    rel_path: str,
) -> dict[str, Any]:
    """Publish an interactive view through the REAL service path.

    Runs IN-PROCESS (the fence env + ``PYTHONPATH`` = the code root) so it
    uses the same ``LiveViewInteractiveService`` the ``view_qa_publish``
    tool uses (create_view with ``creator_instance_id`` + define_questions
    + the template renderer + the passcode mint), against the SAME DB.
    """
    snippet = f'''
import json, sys
from pathlib import Path
from daemon.ensemble_config import EnsembleConfig
from daemon.repositories.factory import create_postgres_engine, DatabaseConfig
from daemon.services.live_view_interactive_service import LiveViewInteractiveService
from daemon.services.view_passcode_service import ViewPasscodeCipher, ViewPasscodeService
from daemon.services.live_view_qa_render import render_qa_shell_page
from daemon.config import load_config, LiveViewNotifyCapConfig

cfg = load_config()
ec = EnsembleConfig.load_or_create(Path({str(harness.root / "data")!r}))
engine = create_postgres_engine(ec, manager_pool_size=2)
svc = LiveViewInteractiveService(engine=engine, notify_cap=LiveViewNotifyCapConfig())
view_id, token = svc.create_view(
    root_name="reports",
    rel_path={rel_path!r},
    title={title!r},
    creator_agent_id={creator_agent_id!r},
    creator_instance_id={creator_instance_id!r},
    project_id={project_id!r},
)
import json as _json
qids = svc.define_questions(view_id, _json.loads(__import__('os').environ['QUESTIONS_JSON']))
cipher = ViewPasscodeCipher()
pcode = ViewPasscodeService(engine=engine, cipher=cipher, strike_ceiling=10)
mint = pcode.mint("reports", {rel_path!r}, None)
page = render_qa_shell_page(
    __import__('os').environ['SHELL_TEMPLATE'], view_id=view_id, write_token=token)
print(json.dumps({{"view_id": view_id, "write_token": token,
                  "passcode": mint.passcode, "question_ids": qids,
                  "page_bytes": len(page.encode())}}))
'''
    env = harness.base_env(
        data_dir=harness.root / "data", log_dir=harness.root / "logs"
    )
    env["PYTHONPATH"] = str(harness.code_root)
    env["QUESTIONS_JSON"] = json.dumps(questions)
    env["SHELL_TEMPLATE"] = _CANONICAL_SHELL
    proc = subprocess.run(
        [str(harness.venv_python()), "-c", snippet],
        cwd=str(harness.code_root), env=env, capture_output=True, text=True,
        timeout=180,
    )
    if proc.returncode != 0:
        raise HarnessError(
            "interactive publish failed: " + proc.stderr.strip()[-1500:]
        )
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    harness.created["view_ids"].append(payload["view_id"])
    # Write the published page file the serving lane reads (reports root).
    rendered = render_shell_page_inproc(harness, payload, questions, title)
    for base in ("data", "sidecar-data"):
        target = harness.root / base / "reports" / rel_path  # type: ignore[operator]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8")
    return payload


def render_shell_page_inproc(
    harness: Harness,
    payload: dict[str, Any],
    questions: list[dict[str, Any]],
    title: str,
) -> str:
    snippet = f'''
import json
from daemon.services.live_view_qa_render import render_qa_shell_page
print(render_qa_shell_page(__import__('os').environ['SHELL_TEMPLATE'], view_id={payload["view_id"]!r}, write_token={payload["write_token"]!r}))
'''
    env = harness.base_env(
        data_dir=harness.root / "data", log_dir=harness.root / "logs"
    )
    env["PYTHONPATH"] = str(harness.code_root)
    env["QUESTIONS_JSON"] = json.dumps(questions)
    env["SHELL_TEMPLATE"] = _CANONICAL_SHELL
    env["QUESTION_IDS_JSON"] = json.dumps(payload["question_ids"])
    proc = subprocess.run(
        [str(harness.venv_python()), "-c", snippet],
        cwd=str(harness.code_root), env=env, capture_output=True, text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise HarnessError("page render failed: " + proc.stderr.strip()[-800:])
    return proc.stdout


class Viewer:
    """The browser-shaped client the served page is written for."""

    def __init__(self, root: str, rel: str, base: str) -> None:
        self.base = base
        self.url = f"{base}/views/public/{root}/{rel}"
        self.cookies: dict[str, str] = {}

    def enter_passcode(self, passcode: str) -> dict[str, Any]:
        code, headers, body = http_call(
            "POST", self.url,
            form_body={"code": passcode},
            headers={"Origin": self.base, "Accept": "text/html"},
            cookies=self.cookies,
            follow_redirects=False,
        )
        set_cookie = headers.get("Set-Cookie") or headers.get("set-cookie") or ""
        grant = re.search(r"view_grant=([^;]+)", set_cookie)
        if grant:
            self.cookies["view_grant"] = grant.group(1)
        # MA-7: NEVER the raw headers (the Set-Cookie carried a live
        # view_grant token) — only the allow-listed, token-free subset,
        # and the redirect target keeps its PATH but not its query.
        allowed = allowlisted_headers(headers)
        return {
            "status_code": code,
            "set_cookie_present": bool(grant),
            "location": allowed.get("location"),
            "body_head": body.decode("utf-8", "replace")[:300],
            "headers": allowed,
        }

    def shell_page(self) -> dict[str, Any]:
        code, headers, body = http_call(
            "GET", self.url, cookies=self.cookies,
            headers={"Accept": "text/html"},
        )
        html = body.decode("utf-8", "replace")
        bootstrap = None
        # S2: parse the ens-qa-bootstrap JSON block (exact id value).
        m = re.search(
            r'<script\b[^>]*\bid=["\']ens-qa-bootstrap["\'][^>]*>(.*?)</script>',
            html, re.DOTALL | re.IGNORECASE,
        )
        if m:
            try:
                bootstrap = json.loads(m.group(1))
            except Exception:  # noqa: BLE001
                bootstrap = None
        # Require both view_id and token to be present and well-shaped.
        if bootstrap is not None:
            vid = bootstrap.get("view_id")
            tok = bootstrap.get("token")
            if not (isinstance(vid, str) and isinstance(tok, str) and vid and tok):
                bootstrap = None
        view_id = bootstrap.get("view_id") if isinstance(bootstrap, dict) else None
        token = bootstrap.get("token") if isinstance(bootstrap, dict) else None
        # PIN: bootstrap must be present — assert, do not silently succeed.
        assert bootstrap is not None, "shell_page: ens-qa-bootstrap block missing or unparseable"
        bootstrap_present = True
        csp = (
            headers.get("Content-Security-Policy")
            or headers.get("content-security-policy")
        )
        return {
            "status_code": code,
            "bytes": len(body),
            "bootstrap_present": bootstrap_present,
            "view_id": view_id,
            # NEVER the token itself in the report.
            "token_fingerprint": sha8(token or ""),
            "csp_present": bool(csp),
            "csp_sha8": sha8(csp or ""),
            "_bootstrap": bootstrap,
        }

    def api(self, action: str, **payload: Any) -> dict[str, Any]:
        code, headers, body = http_call(
            "POST", f"{self.base}/views/public/interactive/{payload.pop('view_id')}/{action}",
            json_body=payload.pop("json"),
            headers=payload.pop("headers"),
        )
        return {
            "status_code": code,
            "retry_after": headers.get("Retry-After") or headers.get("retry-after"),
            "body": _safe_json(body),
        }


def answer_and_notify(
    harness: "Harness",
    viewer: Viewer,
    *,
    label: str,
    view_id: str,
    write_token: str,
    question_id: str,
    answer_text: str,
    note: str = "notify-e2e",
) -> dict[str, Any]:
    """One viewer flow: ``/answer`` then ``/notify``, observed.

    EVERY notify in EVERY scenario flows through here, and the notify is
    RECORDED (``observe_notify``) before the caller asserts anything: the
    exact HTTP status + the redacted body + the persisted stamp state are
    in the evidence no matter which assertion the scenario then makes.
    ``harness`` and ``label`` are REQUIRED — a caller that cannot name the
    observation has no business issuing the notify.
    """
    headers = {"X-View-Write-Token": write_token}
    answer = viewer.api(
        "answer", view_id=view_id, headers=headers,
        json={"question_id": question_id,
              "value": answer_text},
    )
    notify = viewer.api(
        "notify", view_id=view_id, headers=headers, json={"message": note},
    )
    flow = {"answer": answer, "notify": notify, "answer_text": answer_text}
    observe_notify(harness, view_id, label, notify)
    return flow


# ─────────────────────────────────────────────────────────────────────
# DB reads (read-only, through the MAIN's own engine in a subprocess)
# ─────────────────────────────────────────────────────────────────────


def db_query(harness: Harness, sql: str) -> list[dict[str, Any]]:
    """Run ONE read-only statement against the shared dev DB.

    The connection uses the fence's POSTGRES_* (never echoed). Read-only:
    the harness never mutates rows except the tagged test data it creates
    through the real API paths.
    """
    env = {
        k: harness.env_values[k]
        for k in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                  "POSTGRES_USER", "POSTGRES_PASSWORD")
    }
    snippet = (
        "import json, os, psycopg\n"
        "conn = psycopg.connect(host=os.environ['POSTGRES_HOST'], "
        "port=os.environ['POSTGRES_PORT'], dbname=os.environ['POSTGRES_DB'], "
        "user=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'])\n"
        "cur = conn.execute(" + repr(sql) + ")\n"
        "cols = [d.name for d in cur.description] if cur.description else []\n"
        "rows = [dict(zip(cols, r)) for r in cur.fetchall()]\n"
        "print(json.dumps(rows, default=str))\n"
    )
    proc = subprocess.run(
        [str(harness.venv_python()), "-c", snippet],
        env={**env, "PATH": os.environ.get("PATH", ""),
             "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True, text=True, timeout=120,
    )
    if proc.returncode != 0:
        raise HarnessError("db query failed: " + proc.stderr.strip()[-1200:])
    return json.loads(proc.stdout)


def lane_counts(harness: Harness, view_id: str) -> dict[str, int]:
    """The unit spec's measuring stick, scoped to THIS view's notify keys."""
    prefix = f"qa-notify:{view_id}:%"
    rows = db_query(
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
        f"'{prefix}')) AS job_locks",
    )
    counts = rows[0] if rows else {}
    # The lane counts are EVIDENCE: every read is streamed as it happens,
    # so a cap-killed wave still shows the row counts (before/after).
    harness.stream_write(
        "lane-counts", {"view_id": view_id, "counts": counts}
    )
    return counts


def job_rows(harness: Harness, view_id: str) -> list[dict[str, Any]]:
    prefix = f"qa-notify:{view_id}:%"
    return db_query(
        harness,
        "SELECT j.job_id, j.admission_state, j.instance_id, j.idempotency_key, "
        "t.id AS task_id, t.work_id, t.status AS task_status "
        "FROM job_queue_items j LEFT JOIN task t ON t.work_id = j.job_id "
        f"WHERE j.idempotency_key LIKE '{prefix}' ORDER BY j.created_at",
    )


def message_queue_rows(harness: Harness, view_id: str) -> list[dict[str, Any]]:
    prefix = f"qa-notify:{view_id}:%"
    return db_query(
        harness,
        "SELECT mq.message_id, mq.status, mq.instance_id, t.work_id, "
        "t.status AS task_status FROM message_queue mq "
        "JOIN task t ON t.message_id = mq.message_id "
        "WHERE t.work_id IN (SELECT job_id FROM job_queue_items "
        f"WHERE idempotency_key LIKE '{prefix}') ORDER BY mq.enqueued_at",
    )


def notify_stamp_state(harness: Harness, view_id: str) -> dict[str, Any]:
    """The view's PERSISTED dedup stamp row (a read-only DB read).

    The dedup stamp lives in ``live_view_interactive_view_notify_state``
    and is written ONLY by ``mark_notified`` — which the router calls
    solely on the path that earns ``200 notified:true``. A view with no
    successful notify has NO row ⇒ ``last_notified_hash`` is None (this
    is the fix-round-2 contract's ground truth: the body may claim a
    stamp only when THIS row carries it).
    """
    rows = db_query(
        harness,
        "SELECT last_notified_hash, last_notified_at FROM "
        "live_view_interactive_view_notify_state "
        f"WHERE view_id = '{view_id}'",
    )
    if not rows:
        return {
            "last_notified_hash": None,
            "last_notified_at": None,
            "row_present": False,
        }
    row = rows[0]
    return {
        "last_notified_hash": row.get("last_notified_hash"),
        "last_notified_at": row.get("last_notified_at"),
        "row_present": True,
    }


def job_lock_ids(harness: Harness, view_id: str) -> set[str]:
    """Job ids THIS view's job_locks rows reference. MAIN's pool locks
    PRE-EXISTING jobs asynchronously: lock COUNTS race across a diff
    but MEMBERSHIP cannot — a lock names a job the queue already made."""
    prefix = f"qa-notify:{view_id}:%"
    rows = db_query(harness, "SELECT jl.job_id AS job_id FROM job_locks "
        "jl WHERE jl.job_id IN (SELECT job_id FROM job_queue_items WHERE "
        f"idempotency_key LIKE '{prefix}')")
    return {r["job_id"] for r in rows}


def observe_notify(
    harness: Harness, view_id: str, label: str, notify: dict[str, Any]
) -> dict[str, Any]:
    """RECORD one notify observation — status + redacted body + stamp.

    Called unconditionally by ``answer_and_notify`` for EVERY notify in
    EVERY scenario, BEFORE any scenario assertion: the evidence then
    carries exactly what the viewer saw — the HTTP status, the REDACTED
    body (``_redact``; no token/passcode ever enters a notify body, but
    the redaction runs anyway), and the persisted stamp state read AFTER
    the call. The gate report can quote this verbatim.
    """
    observation = {
        "label": label,
        "view_id": view_id,
        "status_code": notify.get("status_code"),
        "retry_after": notify.get("retry_after"),
        "body": _redact(notify.get("body"), secrets=harness._secret_values()),
        "persisted_stamp": notify_stamp_state(harness, view_id),
    }
    harness.record(f"notify-observation {label}", observation)
    # The stream is the AUDIT TRAIL: a cap-killed wave must leave the
    # body-level evidence (status + redacted body + the persisted stamp)
    # on disk, not only in the final evidence.json.
    harness.stream_write("notify-observations", observation)
    return observation


def _notify_body(notify: dict[str, Any]) -> dict[str, Any]:
    body = notify.get("body")
    return body if isinstance(body, dict) else {}


def assert_notify_queued_shape(
    harness: Harness,
    view_id: str,
    notify: dict[str, Any],
    *,
    label: str,
    with_stamp_db_check: bool = True,
) -> dict[str, Any]:
    """The fix-round-2 SUCCESS contract (``200 notified:true``).

    200 is answered ONLY after the signal state is provably good:
    ``creator_signal == "queued"`` (a dispatch Task exists — the ONLY
    success authority) AND the dedup stamp is PERSISTED and equals
    ``answer_set_hash``. The body's ``last_notified_hash`` is read back
    from the DB (never echoed from the commit payload), the creator's
    instance id never appears, and ``creator_instance_status`` is ``ok``.

    ``with_stamp_db_check=False`` skips the per-notify DB read (the scale
    loops use it; they re-check the stamp once after the batch).
    """
    code = notify.get("status_code")
    body = _notify_body(notify)
    if code != 200:
        raise HarnessError(f"{label}: expected 200, got {code}: {notify}")
    if body.get("notified") is not True:
        raise HarnessError(f"{label}: notified is not true: {body}")
    if body.get("committed") is not True:
        raise HarnessError(f"{label}: committed is not true: {body}")
    if body.get("creator_signal") != "queued":
        raise HarnessError(f"{label}: creator_signal != queued: {body}")
    if body.get("creator_instance_status") != "ok":
        raise HarnessError(
            f"{label}: creator_instance_status != ok: {body}"
        )
    answer_hash = body.get("answer_set_hash")
    if not isinstance(answer_hash, str) or not answer_hash:
        raise HarnessError(f"{label}: no answer_set_hash: {body}")
    if body.get("last_notified_hash") != answer_hash:
        raise HarnessError(
            f"{label}: last_notified_hash != answer_set_hash (the body must "
            f"echo the PERSISTED stamp, never the commit payload): {body}"
        )
    for key in ("committed_at", "job_id", "message_id", "notified_at"):
        if key not in body:
            raise HarnessError(f"{label}: 200 body missing {key!r}: {body}")
    if "creator_instance_id" in body:
        raise HarnessError(f"{label}: the 200 body leaked creator_instance_id")
    if with_stamp_db_check:
        stamp = notify_stamp_state(harness, view_id)
        if stamp.get("last_notified_hash") != answer_hash:
            raise HarnessError(
                f"{label}: the persisted stamp "
                f"({stamp.get('last_notified_hash')!r}) != the response "
                f"answer_set_hash ({answer_hash!r})"
            )
    return body


def assert_notify_refusal_shape(
    harness: Harness,
    view_id: str,
    notify: dict[str, Any],
    *,
    label: str,
    error_row: str,
    signal: str,
    status_detail: str,
) -> dict[str, Any]:
    """The fix-round-2 REFUSAL contract (503 — honest, stamp not burned).

    A refusal answers 503 with the closed taxonomy row in ``error``, the
    human detail in ``reason``, the additive ``creator_instance_status``,
    and ``creator_signal: refused:<row>`` AGREEING with ``error`` — and
    it NEVER claims delivery: no ``notified`` key, no hash echo, no
    ``notified_at``. The commit row IS durable (``committed_at`` present
    in the body) but the dedup stamp is NOT burned: ``mark_notified``
    never ran, so the view's stamp row is absent/NULL.
    """
    code = notify.get("status_code")
    body = _notify_body(notify)
    if code != 503:
        raise HarnessError(f"{label}: expected 503, got {code}: {notify}")
    if body.get("error") != error_row:
        raise HarnessError(f"{label}: error row != {error_row!r}: {body}")
    if body.get("creator_signal") != signal:
        raise HarnessError(f"{label}: creator_signal != {signal!r}: {body}")
    if body.get("creator_instance_status") != status_detail:
        raise HarnessError(
            f"{label}: creator_instance_status != {status_detail!r}: {body}"
        )
    reason = body.get("reason")
    if not isinstance(reason, str) or not reason:
        raise HarnessError(f"{label}: the 503 body carries no reason: {body}")
    refused_hash = body.get("answer_set_hash")
    if not isinstance(refused_hash, str) or not refused_hash:
        raise HarnessError(
            f"{label}: the 503 body carries no committed answer_set_hash: "
            f"{body}"
        )
    if "committed_at" not in body:
        raise HarnessError(
            f"{label}: the 503 body carries no committed_at (the commit row "
            f"is durable even on a refusal): {body}"
        )
    for forbidden in ("notified", "last_notified_hash", "notified_at"):
        if forbidden in body:
            raise HarnessError(
                f"{label}: the refusal body carries {forbidden!r} (a refusal "
                f"never claims delivery nor echoes a stamp): {body}"
            )
    if "creator_instance_id" in body:
        raise HarnessError(f"{label}: the 503 body leaked creator_instance_id")
    stamp = notify_stamp_state(harness, view_id)
    if stamp.get("last_notified_hash") is not None:
        raise HarnessError(
            f"{label}: the dedup stamp was BURNED by a refusal: {stamp}"
        )
    return body


def assert_notify_capped_shape(
    notify: dict[str, Any], *, label: str
) -> dict[str, Any]:
    """The CAP contract (429): honest body + Retry-After; no delivery claim.

    A capped notify writes NOTHING and claims NOTHING: the body carries
    ``error: notify_rate_limited`` + ``creator_signal: capped`` + the
    ``limit`` / ``window_seconds`` / ``count`` / ``retry_after_seconds``
    fields (count == limit), the ``Retry-After`` header mirrors
    ``retry_after_seconds``, and there is no ``notified`` key and no hash
    echo. The cap is checked AFTER the dedup short-circuit and BEFORE any
    write.
    """
    code = notify.get("status_code")
    body = _notify_body(notify)
    if code != 429:
        raise HarnessError(f"{label}: expected 429, got {code}: {notify}")
    if body.get("error") != "notify_rate_limited":
        raise HarnessError(f"{label}: error != notify_rate_limited: {body}")
    if body.get("creator_signal") != "capped":
        raise HarnessError(f"{label}: creator_signal != capped: {body}")
    limit = body.get("limit")
    count = body.get("count")
    window = body.get("window_seconds")
    retry_after = body.get("retry_after_seconds")
    for name, value in (
        ("limit", limit), ("count", count),
        ("window_seconds", window), ("retry_after_seconds", retry_after),
    ):
        if not isinstance(value, int) or isinstance(value, bool):
            raise HarnessError(f"{label}: 429 body {name} not an int: {body}")
    if count != limit:
        raise HarnessError(f"{label}: capped count {count} != limit {limit}")
    if retry_after <= 0:
        raise HarnessError(
            f"{label}: capped retry_after_seconds <= 0: {body}"
        )
    if window <= 0:
        raise HarnessError(f"{label}: capped window_seconds <= 0: {body}")
    header_retry = notify.get("retry_after")
    if str(retry_after) != str(header_retry):
        raise HarnessError(
            f"{label}: Retry-After header ({header_retry!r}) != body "
            f"retry_after_seconds ({retry_after!r})"
        )
    for forbidden in ("notified", "last_notified_hash"):
        if forbidden in body:
            raise HarnessError(
                f"{label}: the 429 body carries {forbidden!r}: {body}"
            )
    return body


def assert_notify_dedup_shape(
    harness: Harness,
    view_id: str,
    notify: dict[str, Any],
    *,
    label: str,
) -> dict[str, Any]:
    """The DEDUP short-circuit contract (``200 notified:false`` — UNCHANGED).

    A repeat with the SAME answer-set hash STILL answers 200 (the
    short-circuit predates the cap check and fix round 2 did NOT turn it
    into a refusal — the unit oracle
    ``test_a_dedup_repeat_does_not_burn_cap_budget`` pins it): ``notified:
    false`` + ``reason: no_changes_since_last_notify`` + ``creator_signal:
    queued`` + the hash pair agreeing, and the stamp (persisted by the
    earlier successful notify) equal to it. It enqueues nothing and
    commits nothing.
    """
    code = notify.get("status_code")
    body = _notify_body(notify)
    if code != 200:
        raise HarnessError(f"{label}: expected 200, got {code}: {notify}")
    if body.get("notified") is not False:
        raise HarnessError(f"{label}: dedup notified is not false: {body}")
    if body.get("reason") != "no_changes_since_last_notify":
        raise HarnessError(f"{label}: dedup reason mismatch: {body}")
    if body.get("creator_signal") != "queued":
        raise HarnessError(f"{label}: dedup creator_signal != queued: {body}")
    answer_hash = body.get("answer_set_hash")
    if not isinstance(answer_hash, str) or not answer_hash:
        raise HarnessError(f"{label}: dedup body has no answer_set_hash: {body}")
    if body.get("last_notified_hash") != answer_hash:
        raise HarnessError(f"{label}: dedup hash pair mismatch: {body}")
    if "last_notified_at" not in body:
        raise HarnessError(
            f"{label}: dedup body missing last_notified_at: {body}"
        )
    for forbidden in ("committed", "job_id", "message_id"):
        if forbidden in body:
            raise HarnessError(
                f"{label}: dedup short-circuit must not enqueue or commit "
                f"(body carries {forbidden!r}): {body}"
            )
    stamp = notify_stamp_state(harness, view_id)
    if stamp.get("last_notified_hash") != answer_hash:
        raise HarnessError(
            f"{label}: dedup stamp ({stamp.get('last_notified_hash')!r}) != "
            f"the repeated hash ({answer_hash!r})"
        )
    return body


# ─────────────────────────────────────────────────────────────────────
# Scenarios
# ─────────────────────────────────────────────────────────────────────


async def scenario_custom_agent(harness: Harness) -> dict[str, Any]:
    """Custom-agent creator arm — real sidecar door pre-validation.

    POSITIVE: a creator whose agent_id is a DB-defined custom agent
    (created before boot via the product's own repository + lifecycle
    service). Expect notify -> 200, creator_signal "queued", the PERSISTED
    stamp == the response's answer_set_hash, the row travels the shared
    lane, MAIN claims + finalizes, and the creator transcript carries the
    notify.

    NEGATIVE: a creator whose agent_id resolves on NEITHER process ->
    the 503 refusal (error enqueue_failed / creator_signal
    refused:enqueue_failed / creator_instance_status agent_not_found — an
    AGENT fact never masquerades as an instance fact), NO notified key,
    NO hash echo, the dedup stamp NOT burned, and ZERO lane rows
    (message_queue, job_queue_items, task unchanged, job_locks 0).
    """
    out: dict[str, Any] = {}
    api = MainApi(harness)

    # Sidecar-side resolution evidence (captured from the sidecar log).
    sidecar_log = (harness.root / "logs" / "sidecar.log").read_text(
        encoding="utf-8", errors="replace"
    ) if harness.root else ""
    discovery_lines = [
        ln for ln in sidecar_log.splitlines()
        if "custom-agent discovery" in ln
    ]
    out["sidecar_custom_agent_discovery"] = discovery_lines[:5]

    # ── POSITIVE arm ──
    pos: dict[str, Any] = {}
    project = api.create_project(f"{harness.tag_prefix}-custom-pos")
    harness.created["project_ids"].append(project["project_id"])
    pos["project_id"] = project["project_id"]
    agent_id = harness.custom_agent_id
    assert agent_id is not None, "custom agent was not created before boot"
    pos["agent_id"] = agent_id
    creator = api.spawn_instance(agent_id, project["project_id"])
    creator_id = creator["instance_id"]
    harness.created["instance_ids"].append(creator_id)
    pos["creator"] = {"instance_id": creator_id, "spawn_status": creator.get("status")}

    rel = f"qa/{harness.tag_prefix}-custom-pos.html"
    view = publish_interactive_view(
        harness,
        creator_instance_id=creator_id,
        creator_agent_id=agent_id,
        project_id=project["project_id"],
        title=f"{harness.tag_prefix} custom pos",
        questions=[{
            "text": "What should the custom-agent run check?",
            "type": "text",
            "required": True,
            "options": None,
            "recommended": None,
        }],
        rel_path=rel,
    )
    pos["view"] = {"view_id": view["view_id"], "page_bytes": view["page_bytes"]}
    viewer = Viewer("reports", rel, harness.sidecar_base)
    post = viewer.enter_passcode(view["passcode"])
    if not post.get("set_cookie_present"):
        raise HarnessError(f"passcode POST did not grant a cookie: {post}")
    shell = viewer.shell_page()
    token = (shell.pop("_bootstrap") or {}).get("token")
    if not token:
        raise HarnessError("the served page carried no bootstrap token")

    before = lane_counts(harness, view["view_id"])
    flow = answer_and_notify(
        harness, viewer,
        label="custom-agent positive",
        view_id=view["view_id"],
        write_token=token,
        question_id=view["question_ids"][0],
        answer_text="custom-agent positive answer",
        note="notify-e2e-custom-pos",
    )
    pos["flow"] = flow
    notify_body = assert_notify_queued_shape(
        harness, view["view_id"], flow["notify"],
        label="custom-agent positive",
    )
    job_id = notify_body.get("job_id")
    message_id = notify_body.get("message_id")
    after = lane_counts(harness, view["view_id"])
    pos["lane_counts"] = {"before": before, "after": after}

    delivery = poll_delivery(
        harness,
        instance_id=creator_id,
        view_id=view["view_id"],
        job_id=job_id,
        message_id=message_id,
        notify_needle="live-view interactive",
        timeout_s=240.0,
    )
    pos["delivery"] = delivery
    if not delivery["consumed"]:
        raise HarnessError(f"positive: notify never reached transcript: {delivery}")
    if not delivery["assistant_after"]:
        raise HarnessError(f"positive: no assistant turn followed: {delivery}")
    if not delivery["finalized"]:
        raise HarnessError(f"positive: lane rows never finalized: {delivery}")
    pos["final_state"] = delivery["final_state"]
    pos["final_lane_counts"] = lane_counts(harness, view["view_id"])

    transcript = _wait_for_transcript(
        harness, creator_id, needle="live-view interactive", timeout_s=60
    )
    pos["transcript"] = transcript
    if not transcript.get("found"):
        raise HarnessError("positive: notify not in creator transcript")
    out["positive"] = pos

    # ── NEGATIVE arm ──
    neg: dict[str, Any] = {}
    project2 = api.create_project(f"{harness.tag_prefix}-custom-neg")
    harness.created["project_ids"].append(project2["project_id"])
    neg["project_id"] = project2["project_id"]
    bad_agent = "custom:notify-e2e-nonexistent-" + str(int(time.time()))
    neg["agent_id"] = bad_agent
    # Spawn with a resolvable agent (the spawn endpoint validates
    # agent_id), then flip the instance row's agent_id to a
    # non-resolving value so the sidecar door's pre-validation refuses.
    creator2 = api.spawn_instance("worker", project2["project_id"])
    creator2_id = creator2["instance_id"]
    harness.created["instance_ids"].append(creator2_id)
    # Direct DB update (test scaffolding) — sets the instance's
    # agent_id to a value resolvable on NEITHER process.
    _upd = (
        "UPDATE instances SET agent_id = '" + bad_agent + "' "
        "WHERE instance_id = '" + creator2_id + "'"
    )
    _ = db_query  # keep reference
    # Use a write-capable helper.
    _env = {k: harness.env_values[k] for k in (
        "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
        "POSTGRES_USER", "POSTGRES_PASSWORD",
    )}
    _snippet = (
        "import os, psycopg\n"
        "conn = psycopg.connect(host=os.environ['POSTGRES_HOST'], "
        "port=os.environ['POSTGRES_PORT'], dbname=os.environ['POSTGRES_DB'], "
        "user=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'])\n"
        "conn.execute(" + repr(_upd) + ")\n"
        "conn.commit()\n"
        "conn.close()\n"
        "print('ok')\n"
    )
    import subprocess as _sp
    _r = _sp.run(
        [str(harness.venv_python()), "-c", _snippet],
        env={**_env, "PATH": os.environ.get("PATH", ""),
             "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True, text=True, timeout=120,
    )
    if _r.returncode != 0:
        raise HarnessError("agent_id update failed: " + _r.stderr.strip()[-800:])
    neg["creator"] = {"instance_id": creator2_id, "spawn_status": creator2.get("status"),
                      "agent_id_overridden_to": bad_agent}

    rel2 = f"qa/{harness.tag_prefix}-custom-neg.html"
    view2 = publish_interactive_view(
        harness,
        creator_instance_id=creator2_id,
        creator_agent_id=bad_agent,
        project_id=project2["project_id"],
        title=f"{harness.tag_prefix} custom neg",
        questions=[{
            "text": "What should the custom-agent run check?",
            "type": "text",
            "required": True,
            "options": None,
            "recommended": None,
        }],
        rel_path=rel2,
    )
    neg["view"] = {"view_id": view2["view_id"], "page_bytes": view2["page_bytes"]}
    viewer2 = Viewer("reports", rel2, harness.sidecar_base)
    post2 = viewer2.enter_passcode(view2["passcode"])
    if not post2.get("set_cookie_present"):
        raise HarnessError(f"passcode POST did not grant a cookie: {post2}")
    shell2 = viewer2.shell_page()
    token2 = (shell2.pop("_bootstrap") or {}).get("token")
    if not token2:
        raise HarnessError("the served page carried no bootstrap token")

    before2 = lane_counts(harness, view2["view_id"])
    flow2 = answer_and_notify(
        harness, viewer2,
        label="custom-agent negative",
        view_id=view2["view_id"],
        write_token=token2,
        question_id=view2["question_ids"][0],
        answer_text="custom-agent negative answer",
        note="notify-e2e-custom-neg",
    )
    neg["flow"] = flow2
    neg["notify_status_code"] = flow2["notify"]["status_code"]
    # The fix-round-2 refusal contract: 503 + error enqueue_failed (an
    # AGENT fact must not masquerade as an instance fact, so the closed
    # catch-all row carries it) + creator_signal refused:enqueue_failed +
    # creator_instance_status agent_not_found — no notified key, no hash
    # echo, and the dedup stamp NOT burned. Oracle: the MAJOR-1(a) unit
    # leg ``test_the_door_refuses_a_non_resolving_agent_with_zero_rows``.
    notify_body2 = assert_notify_refusal_shape(
        harness, view2["view_id"], flow2["notify"],
        label="custom-agent negative",
        error_row="enqueue_failed",
        signal="refused:enqueue_failed",
        status_detail="agent_not_found",
    )
    neg["notify_body"] = notify_body2
    after2 = lane_counts(harness, view2["view_id"])
    neg["lane_counts"] = {"before": before2, "after": after2}
    if before2 != after2:
        raise HarnessError(
            f"negative: lane rows changed: before={before2} after={after2}"
        )
    if after2.get("job_locks", 0) != 0:
        raise HarnessError(f"negative: job_locks != 0: {after2}")
    out["negative"] = neg

    return out

def _creator_style(harness: Harness) -> str:
    """The creator turn style: explicit flag > scenario default.

    The scale scenarios default to 'fast' (see the header); every other
    scenario stays 'realistic'. An explicit ``--creator-style`` wins.
    """
    explicit = getattr(harness.args, "creator_style", None)
    if explicit:
        return str(explicit)
    scenario = str(getattr(harness.args, "scenario", "") or "")
    return "fast" if scenario.startswith("scale") else "realistic"


def _creator_note(harness: Harness) -> str:
    """The viewer note for a notify.

    'fast' adds the brevity instruction INSIDE the fenced note (the only
    creator-visible text the harness controls on the notify path): a
    one-sentence reply with no tools keeps each wake turn ~5-15 s, so a
    scale leg measures the job/queue machinery rather than the model's
    verbosity (TTQA).
    """
    if _creator_style(harness) == "fast":
        return (
            "Reply with ONE short sentence. Do not call any tools. "
            "Do not run any command."
        )
    return "notify-e2e"


def _scale_n(harness: Harness, *, default: int) -> int:
    """The scale N: ``--scale-n`` when given, else the scenario default.

    MA-10: the CONTRACT is N >= 10 (the docstrings said 10 all along) —
    so the DEFAULT is 10 for both scale legs, and the docstrings now
    say the truth.  The fit is a BUDGET question, not an N question:
    the poll window is derived from the pack budget, the creator runs on
    a fast model, and a wave that cannot finalize inside the budget
    ends with a loud "budget exhausted" verdict (never a SIGTERM).
    """
    value = getattr(harness.args, "scale_n", None)
    return int(value) if value else default


async def scenario_scale_midturn(harness: Harness) -> dict[str, Any]:
    """Scale: N notifies while the creator is mid-turn (slow tool).

    THE REAL BUDGET (MA-10): the outer cap for this leg is 600 s (scale-*
    ONLY; gate-owner authorization 2026-12-18) and is NEVER raised by the
    harness.  Inside it, the wave's budget is
    ``NOTIFY_E2E_PACK_BUDGET_S`` when set, else the cap minus the reserve
    (560 s), and the poll window is
    ``deadline - now - reserve`` with a reserve of >= 40 s for the probe
    + the children-first teardown + the evidence write.  The boot itself
    is measured against the 120 s boot SLO.  N defaults to the
    CONTRACT's 10 at the measured ~30 s per notify; the fit is decided by
    the measured per-notify
    finalization latency (printed at the end) and a wave that cannot
    finalize inside the budget ends with a loud "budget exhausted:
    finalized k/N" FAIL — never a SIGTERM from the cap.
    """
    out: dict[str, Any] = {}
    api = MainApi(harness)
    project = api.create_project(f"{harness.tag_prefix}-scale-mid")
    harness.created["project_ids"].append(project["project_id"])
    out["project_id"] = project["project_id"]
    # THE CREATOR: the fast-model custom agent when the model probe
    # found one (TTQA), else the file-defined worker.
    creator_agent = harness.creator_agent_id or CREATOR_AGENT
    out["creator_agent"] = creator_agent
    out["creator_model"] = harness.creator_model
    out["creator_model_source"] = harness.creator_model_source
    creator = api.spawn_instance(creator_agent, project["project_id"])
    creator_id = creator["instance_id"]
    harness.created["instance_ids"].append(creator_id)
    out["creator_id"] = creator_id

    N = _scale_n(harness, default=10)
    out["n"] = N
    out["creator_style"] = _creator_style(harness)
    # Size the slow tool to N: 10 notifies at ~1-2 s each need the tool
    # in flight for the whole enqueue loop (sleep = 6*N seconds is the
    # margin: N=10 -> 60 s).
    sleep_s = max(45, 6 * N)
    out["sleep_s"] = sleep_s
    # Wake with a slow tool call so the creator is mid-turn at notify time.
    sent = api.send_message(
        creator_id,
        f"Run exactly one bash command: sleep {sleep_s} . Then summarize in "
        "one short sentence. Do not run any other command.",
    )
    out["wake_send"] = {"status_code": sent["status_code"]}
    in_flight = _wait_for_tool_call_in_flight(
        harness, creator_id,
        timeout_s=harness.remaining_budget(reserve_s=POLL_RESERVE_S),
    )
    out["tool_call_in_flight"] = {
        "in_flight": in_flight.get("in_flight"),
        "waited_s": in_flight.get("waited_s"),
    }
    if not in_flight.get("in_flight"):
        raise HarnessError(f"scale-midturn: no tool in flight: {in_flight}")

    rel = f"qa/{harness.tag_prefix}-scale-mid.html"
    view = publish_interactive_view(
        harness,
        creator_instance_id=creator_id,
        creator_agent_id=creator_agent,
        project_id=project["project_id"],
        title=f"{harness.tag_prefix} scale mid",
        questions=[{
            "text": "What should the scale run check?",
            "type": "text",
            "required": True,
            "options": None,
            "recommended": None,
        }],
        rel_path=rel,
    )
    out["view_id"] = view["view_id"]
    viewer = Viewer("reports", rel, harness.sidecar_base)
    post = viewer.enter_passcode(view["passcode"])
    if not post.get("set_cookie_present"):
        raise HarnessError(f"passcode POST did not grant a cookie: {post}")
    shell = viewer.shell_page()
    token = (shell.pop("_bootstrap") or {}).get("token")
    if not token:
        raise HarnessError("the served page carried no bootstrap token")

    jobs: list[dict[str, Any]] = []
    t0 = time.monotonic()
    for i in range(N):
        flow = answer_and_notify(
            harness, viewer,
            label=f"scale-midturn #{i + 1}/{N}",
            view_id=view["view_id"],
            write_token=token,
            question_id=view["question_ids"][0],
            answer_text=f"scale mid answer {i}",
            note=f"scale-mid-{i} {_creator_note(harness)}",
        )
        # The 200-queued path only (the cap is lifted for the scale
        # scenarios); the body-level stamp check runs per notify and the
        # DB stamp is re-checked ONCE after the loop (one DB round-trip
        # instead of N — the batch poll below owns the DB budget).
        notify_body = assert_notify_queued_shape(
            harness, view["view_id"], flow["notify"],
            label=f"scale-midturn #{i + 1}/{N}",
            with_stamp_db_check=False,
        )
        jobs.append({
            "i": i,
            "job_id": notify_body.get("job_id"),
            "message_id": notify_body.get("message_id"),
            "hash": notify_body.get("answer_set_hash"),
        })
        # RUNNING + in-flight at EACH notify (the mid-turn contract).
        _st = api.instance_info(creator_id).get("status")
        _inf = _tool_call_in_flight_now(harness, creator_id)
        if _st != "running" or not _inf:
            raise HarnessError(
                f"scale-midturn notify {i}: creator is {_st!r} "
                f"(in_flight={_inf}) at notify time"
            )
    # The DB stamp check for the WHOLE batch: every 200 stamped its own
    # hash, so the persisted stamp now equals the LAST notify's hash.
    stamp = notify_stamp_state(harness, view["view_id"])
    last_hash = jobs[-1]["hash"] if jobs else None
    if stamp.get("last_notified_hash") != last_hash:
        raise HarnessError(
            f"scale-midturn: the persisted stamp "
            f"({stamp.get('last_notified_hash')!r}) != the last notify's "
            f"answer_set_hash ({last_hash!r})"
        )
    out["stamp_hash_matches_last_notify"] = True
    out["enqueue_elapsed_s"] = round(time.monotonic() - t0, 1)
    out["n_enqueued"] = len(jobs)
    harness.phase("scale_midturn_enqueued", n=len(jobs), elapsed=out["enqueue_elapsed_s"])

    # THE PROBE GOES FIRST (2026-12-18): the parallel-queue-unblocked
    # proof is sent BEFORE the batch-finalization wait, so it is on the
    # wire (and in the evidence stream) even when the batch poll runs
    # out of budget.  Its 200 = the queue still ACCEPTS work while the
    # batch drains.
    probe = api.send_message(creator_id, "Probe: summarize in one short sentence.")
    out["probe"] = {
        "status_code": probe["status_code"],
        "sent_before_batch_poll": True,
    }
    harness.stream_write("probe-results", out["probe"])
    harness.phase("scale_midturn_probe_sent", status=probe["status_code"])

    # THE POLL WINDOW IS BUDGET-DERIVED (never a fixed 240 s): the wave's
    # deadline is (pack start + budget) and the reserve covers the probe +
    # the children-first teardown + the evidence write.
    poll_started_at = time.monotonic()
    poll_window = harness.remaining_budget(reserve_s=POLL_RESERVE_S)
    out["poll_window_s"] = round(poll_window, 1)
    out["poll_window_source"] = (
        f"budget {harness.budget_s}s - elapsed "
        f"{round(poll_started_at - harness.started_monotonic, 1)}s "
        f"- reserve {POLL_RESERVE_S}s"
    )
    # Poll the WHOLE batch in ONE loop (a snapshot covers every job).
    harness.phase("scale_midturn_batch_poll_start", n=len(jobs))
    batch = poll_delivery_batch(
        harness, view_id=view["view_id"], jobs=jobs, timeout_s=poll_window,
    )
    out["batch_poll"] = batch
    harness.phase(
        "scale_midturn_batch_poll_done",
        elapsed=batch["elapsed_s"],
        finalized=sorted(
            i for i, at in batch["per_job_finalized_at_s"].items()
            if at is not None
        ),
    )
    not_fin = [
        i for i, at in batch["per_job_finalized_at_s"].items() if at is None
    ]
    if not_fin:
        # MA-10: the verdict is decided INSIDE the budget — never by the
        # pack's SIGTERM.  The loud "budget exhausted" FAIL carries the
        # k/N count; the post-teardown DB truth is recorded separately as
        # an OBSERVATION (never the PASS basis).
        raise HarnessError(
            f"budget exhausted: finalized {len(jobs) - len(not_fin)}/{len(jobs)} "
            f"within {harness.budget_s}s (the poll window was "
            f"{round(poll_window, 1)}s; un-finalized: {not_fin})"
        )
    if batch["final_locks"] != 0:
        raise HarnessError(f"scale-midturn job_locks != 0: {batch['final_locks']}")

    # MA-3: TERMINAL SUCCESS — a PASS requires every job to be
    # admission_state "done" AND its task "completed".  The loose
    # terminal sets (failed / dead_letter / cancelled) are NOT success.
    not_success = []
    for i, state in (batch.get("per_job_last_state") or {}).items():
        admission = str(state.get("job_admission_state") or "")
        task = str(state.get("job_task_status") or "")
        if admission != "done" or task != "completed":
            not_success.append({
                "i": i, "admission_state": admission, "task_status": task,
            })
    if not_success:
        raise HarnessError(
            f"scale-midturn: {len(not_success)} job(s) are not "
            f"done/completed: {not_success}"
        )

    # MA-4: THE PROBE MUST REACH TERMINAL — the HTTP 200 is only
    # "the queue accepted the message"; the unblocked proof is the
    # probe's own message row reaching done/completed.
    probe_state = wait_probe_terminal(
        harness, creator_id,
        needle="Probe: summarize",
        timeout_s=min(30.0, harness.remaining_budget(reserve_s=POLL_RESERVE_S)),
    )
    out["probe_terminal"] = probe_state
    harness.stream_write("probe-results", {"probe_terminal": probe_state})
    if not probe_state.get("terminal"):
        raise HarnessError(
            f"scale-midturn: the probe never reached terminal: {probe_state}"
        )

    # MA-4: the explicit contract asserts — N DISTINCT hashes and N
    # "done" admissions.
    hashes = [j["hash"] for j in jobs]
    if len(set(hashes)) != len(jobs):
        raise HarnessError(
            f"scale-midturn: the answer-set hashes are not distinct: {hashes}"
        )
    out["distinct_hashes"] = True
    out["distinct_hash_count"] = len(set(hashes))
    admissions = [
        str(
            ((batch.get("per_job_last_state") or {}).get(i) or {}).get(
                "job_admission_state"
            ) or ""
        )
        for i in range(len(jobs))
    ]
    if admissions != ["done"] * len(jobs):
        raise HarnessError(
            f"scale-midturn: the admission states are not all done: {admissions}"
        )
    out["admission_states"] = sorted(set(admissions))

    # THE MEASURED FIT: the per-notify finalization latency + the N_max
    # that fits the pack budget at that rate (the lead's deliverable).
    out["fit"] = _scale_fit_report(
        harness,
        batch=batch,
        n_jobs=len(jobs),
        overhead_s=poll_started_at - harness.started_monotonic,
    )

    # The creator settles (no longer running) best-effort — a citation,
    # not the assertion (the pack cap is tight).  The probe itself was
    # sent BEFORE the batch poll.
    _deadline = time.monotonic() + 5
    while time.monotonic() < _deadline:
        info = api.instance_info(creator_id)
        if info.get("status") not in ("running", "processing"):
            break
        time.sleep(1.0)
    out["probe_final_status"] = api.instance_info(creator_id).get("status")

    out["final_lane_counts"] = lane_counts(harness, view["view_id"])
    # Job rows for evidence.
    jr = job_rows(harness, view["view_id"])
    out["job_row_count"] = len(jr)
    # The distinct-hash + admission-state ASSERTS ran above (MA-4); the
    # job rows' own view is kept here as the evidence.
    out["job_row_admission_states"] = sorted(
        {r.get("admission_state") for r in jr}
    )
    return out

async def scenario_scale_idle(harness: Harness) -> dict[str, Any]:
    """Scale: N notifies while the creator is idle.

    THE REAL BUDGET (MA-10): the outer cap for this leg is 600 s (scale-*
    ONLY; gate-owner authorization 2026-12-18) and is NEVER raised by the
    harness.  Inside it, the wave's budget is
    ``NOTIFY_E2E_PACK_BUDGET_S`` when set, else the cap minus the reserve
    (560 s), and the poll window is
    ``deadline - now - reserve`` with a reserve of >= 40 s for the probe
    + the children-first teardown + the evidence write.  The boot itself
    is measured against the 120 s boot SLO.  N defaults to the
    CONTRACT's 10 at the measured ~30 s per notify; the fit is decided by
    the measured per-notify
    finalization latency (printed at the end) and a wave that cannot
    finalize inside the budget ends with a loud "budget exhausted:
    finalized k/N" FAIL — never a SIGTERM from the cap.
    """
    out: dict[str, Any] = {}
    api = MainApi(harness)
    project = api.create_project(f"{harness.tag_prefix}-scale-idle")
    harness.created["project_ids"].append(project["project_id"])
    out["project_id"] = project["project_id"]
    # THE CREATOR: the fast-model custom agent when the model probe
    # found one (TTQA), else the file-defined worker.
    creator_agent = harness.creator_agent_id or CREATOR_AGENT
    out["creator_agent"] = creator_agent
    out["creator_model"] = harness.creator_model
    out["creator_model_source"] = harness.creator_model_source
    creator = api.spawn_instance(creator_agent, project["project_id"])
    creator_id = creator["instance_id"]
    harness.created["instance_ids"].append(creator_id)
    out["creator_id"] = creator_id

    rel = f"qa/{harness.tag_prefix}-scale-idle.html"
    view = publish_interactive_view(
        harness,
        creator_instance_id=creator_id,
        creator_agent_id=creator_agent,
        project_id=project["project_id"],
        title=f"{harness.tag_prefix} scale idle",
        questions=[{
            "text": "What should the scale run check?",
            "type": "text",
            "required": True,
            "options": None,
            "recommended": None,
        }],
        rel_path=rel,
    )
    out["view_id"] = view["view_id"]
    viewer = Viewer("reports", rel, harness.sidecar_base)
    post = viewer.enter_passcode(view["passcode"])
    if not post.get("set_cookie_present"):
        raise HarnessError(f"passcode POST did not grant a cookie: {post}")
    shell = viewer.shell_page()
    token = (shell.pop("_bootstrap") or {}).get("token")
    if not token:
        raise HarnessError("the served page carried no bootstrap token")

    # Ensure idle at notify time.
    info = api.instance_info(creator_id)
    out["status_at_notify"] = info.get("status")
    if info.get("status") != "idle":
        raise HarnessError(f"scale-idle: creator not idle: {info.get('status')}")

    N = _scale_n(harness, default=10)
    out["n"] = N
    jobs: list[dict[str, Any]] = []
    t0 = time.monotonic()
    for i in range(N):
        flow = answer_and_notify(
            harness, viewer,
            label=f"scale-idle #{i + 1}/{N}",
            view_id=view["view_id"],
            write_token=token,
            question_id=view["question_ids"][0],
            answer_text=f"scale idle answer {i}",
            note=f"scale-idle-{i} {_creator_note(harness)}",
        )
        # The 200-queued path only; body-level stamp check per notify,
        # the DB stamp re-checked ONCE after the loop.
        notify_body = assert_notify_queued_shape(
            harness, view["view_id"], flow["notify"],
            label=f"scale-idle #{i + 1}/{N}",
            with_stamp_db_check=False,
        )
        jobs.append({
            "i": i,
            "job_id": notify_body.get("job_id"),
            "message_id": notify_body.get("message_id"),
            "hash": notify_body.get("answer_set_hash"),
        })
    # The DB stamp check for the whole batch: the LAST notify's hash.
    stamp = notify_stamp_state(harness, view["view_id"])
    last_hash = jobs[-1]["hash"] if jobs else None
    if stamp.get("last_notified_hash") != last_hash:
        raise HarnessError(
            f"scale-idle: the persisted stamp "
            f"({stamp.get('last_notified_hash')!r}) != the last notify's "
            f"answer_set_hash ({last_hash!r})"
        )
    out["stamp_hash_matches_last_notify"] = True
    out["enqueue_elapsed_s"] = round(time.monotonic() - t0, 1)
    out["n_enqueued"] = len(jobs)
    out["creator_style"] = _creator_style(harness)
    harness.phase("scale_idle_enqueued", n=len(jobs), elapsed=out["enqueue_elapsed_s"])

    # THE PROBE GOES FIRST (2026-12-18): the parallel-queue-unblocked
    # proof is sent BEFORE the batch-finalization wait, so it is on the
    # wire (and in the evidence stream) even when the batch poll runs
    # out of budget.
    probe = api.send_message(creator_id, "Probe: summarize in one short sentence.")
    out["probe"] = {
        "status_code": probe["status_code"],
        "sent_before_batch_poll": True,
    }
    harness.stream_write("probe-results", out["probe"])
    harness.phase("scale_idle_probe_sent", status=probe["status_code"])

    # THE POLL WINDOW IS BUDGET-DERIVED (never a fixed 240 s).
    poll_started_at = time.monotonic()
    poll_window = harness.remaining_budget(reserve_s=POLL_RESERVE_S)
    out["poll_window_s"] = round(poll_window, 1)
    out["poll_window_source"] = (
        f"budget {harness.budget_s}s - elapsed "
        f"{round(poll_started_at - harness.started_monotonic, 1)}s "
        f"- reserve {POLL_RESERVE_S}s"
    )
    harness.phase("scale_idle_batch_poll_start", n=len(jobs))
    batch = poll_delivery_batch(
        harness, view_id=view["view_id"], jobs=jobs, timeout_s=poll_window,
    )
    out["batch_poll"] = batch
    harness.phase(
        "scale_idle_batch_poll_done",
        elapsed=batch["elapsed_s"],
        finalized=sorted(
            i for i, at in batch["per_job_finalized_at_s"].items()
            if at is not None
        ),
    )
    not_fin = [
        i for i, at in batch["per_job_finalized_at_s"].items() if at is None
    ]
    if not_fin:
        # MA-10: the verdict is decided INSIDE the budget — never by the
        # pack's SIGTERM.  The loud "budget exhausted" FAIL carries the
        # k/N count; the post-teardown DB truth is recorded separately as
        # an OBSERVATION (never the PASS basis).
        raise HarnessError(
            f"budget exhausted: finalized {len(jobs) - len(not_fin)}/{len(jobs)} "
            f"within {harness.budget_s}s (the poll window was "
            f"{round(poll_window, 1)}s; un-finalized: {not_fin})"
        )
    if batch["final_locks"] != 0:
        raise HarnessError(f"scale-idle job_locks != 0: {batch['final_locks']}")

    # MA-3: TERMINAL SUCCESS — a PASS requires every job to be
    # admission_state "done" AND its task "completed".
    not_success = []
    for i, state in (batch.get("per_job_last_state") or {}).items():
        admission = str(state.get("job_admission_state") or "")
        task = str(state.get("job_task_status") or "")
        if admission != "done" or task != "completed":
            not_success.append({
                "i": i, "admission_state": admission, "task_status": task,
            })
    if not_success:
        raise HarnessError(
            f"scale-idle: {len(not_success)} job(s) are not done/completed: "
            f"{not_success}"
        )

    # MA-4: THE PROBE MUST REACH TERMINAL — the HTTP 200 is only "the
    # queue accepted the message"; the unblocked proof is the probe's
    # own message row reaching done/completed.
    probe_state = wait_probe_terminal(
        harness, creator_id,
        needle="Probe: summarize",
        timeout_s=min(30.0, harness.remaining_budget(reserve_s=POLL_RESERVE_S)),
    )
    out["probe_terminal"] = probe_state
    harness.stream_write("probe-results", {"probe_terminal": probe_state})
    if not probe_state.get("terminal"):
        raise HarnessError(
            f"scale-idle: the probe never reached terminal: {probe_state}"
        )

    # MA-4: the explicit contract asserts — N DISTINCT hashes and N
    # "done" admissions.
    hashes = [j["hash"] for j in jobs]
    if len(set(hashes)) != len(jobs):
        raise HarnessError(
            f"scale-idle: the answer-set hashes are not distinct: {hashes}"
        )
    out["distinct_hashes"] = True
    out["distinct_hash_count"] = len(set(hashes))
    admissions = [
        str(
            ((batch.get("per_job_last_state") or {}).get(i) or {}).get(
                "job_admission_state"
            ) or ""
        )
        for i in range(len(jobs))
    ]
    if admissions != ["done"] * len(jobs):
        raise HarnessError(
            f"scale-idle: the admission states are not all done: {admissions}"
        )
    out["admission_states"] = sorted(set(admissions))

    # THE MEASURED FIT: the per-notify finalization latency + the N_max
    # that fits the pack budget at that rate.
    out["fit"] = _scale_fit_report(
        harness,
        batch=batch,
        n_jobs=len(jobs),
        overhead_s=poll_started_at - harness.started_monotonic,
    )

    # The creator settles (no longer running) best-effort — a citation,
    # not the assertion.  The probe itself was sent BEFORE the batch poll.
    _deadline = time.monotonic() + 5
    while time.monotonic() < _deadline:
        info = api.instance_info(creator_id)
        if info.get("status") not in ("running", "processing"):
            break
        time.sleep(1.0)
    out["probe_final_status"] = api.instance_info(creator_id).get("status")

    out["final_lane_counts"] = lane_counts(harness, view["view_id"])
    jr = job_rows(harness, view["view_id"])
    out["job_row_count"] = len(jr)
    # The distinct-hash + admission-state ASSERTS ran above (MA-4).
    out["job_row_admission_states"] = sorted(
        {r.get("admission_state") for r in jr}
    )
    return out

async def scenario_negatives_cap_dedup(harness: Harness) -> dict[str, Any]:
    """Negatives: default cap (5) + dedup short-circuit.

    The cap: 5 distinct notifies queue (200 notified:true, each stamping
    its own hash); the 6th is 429 (error notify_rate_limited +
    creator_signal capped + limit/window/count/retry_after fields +
    a matching Retry-After header), writes NOTHING and leaves the stamp
    untouched.

    The dedup repeat: re-answering with the 5th notify's text reproduces
    its answer-set hash, so the notify short-circuits — STILL ``200``
    (``notified: false`` + ``reason: no_changes_since_last_notify`` +
    ``creator_signal: queued``), NOT a 503 and NOT a 429: the short-circuit
    runs BEFORE the cap check, so the repeat costs nothing and writes no
    new row.
    """
    out: dict[str, Any] = {}
    api = MainApi(harness)
    project = api.create_project(f"{harness.tag_prefix}-negcap")
    harness.created["project_ids"].append(project["project_id"])
    out["project_id"] = project["project_id"]
    creator = api.spawn_instance(CREATOR_AGENT, project["project_id"])
    creator_id = creator["instance_id"]
    harness.created["instance_ids"].append(creator_id)
    out["creator_id"] = creator_id

    rel = f"qa/{harness.tag_prefix}-negcap.html"
    view = publish_interactive_view(
        harness,
        creator_instance_id=creator_id,
        creator_agent_id=CREATOR_AGENT,
        project_id=project["project_id"],
        title=f"{harness.tag_prefix} negcap",
        questions=[{
            "text": "What should the negcap run check?",
            "type": "text",
            "required": True,
            "options": None,
            "recommended": None,
        }],
        rel_path=rel,
    )
    out["view_id"] = view["view_id"]
    viewer = Viewer("reports", rel, harness.sidecar_base)
    post = viewer.enter_passcode(view["passcode"])
    if not post.get("set_cookie_present"):
        raise HarnessError(f"passcode POST did not grant a cookie: {post}")
    shell = viewer.shell_page()
    token = (shell.pop("_bootstrap") or {}).get("token")
    if not token:
        raise HarnessError("the served page carried no bootstrap token")

    # 5 distinct hashes -> 200 queued (each stamps its own hash).
    queued = []
    for i in range(5):
        flow = answer_and_notify(
            harness, viewer,
            label=f"negcap queued #{i + 1}/5",
            view_id=view["view_id"],
            write_token=token,
            question_id=view["question_ids"][0],
            answer_text=f"negcap answer {i}",
            note=f"negcap-{i}",
        )
        queued.append(
            assert_notify_queued_shape(
                harness, view["view_id"], flow["notify"],
                label=f"negcap queued #{i + 1}/5",
            )
        )
    out["queued_count"] = len(queued)
    out["queued_hashes"] = [q.get("answer_set_hash") for q in queued]

    # 6th -> 429 + Retry-After + capped, nothing written, stamp untouched.
    out["pre6_job_ids"] = sorted(r["job_id"] for r in job_rows(harness, view["view_id"]))
    before6 = lane_counts(harness, view["view_id"])
    stamp_before6 = notify_stamp_state(harness, view["view_id"])
    flow6 = answer_and_notify(
        harness, viewer,
        label="negcap sixth (capped)",
        view_id=view["view_id"],
        write_token=token,
        question_id=view["question_ids"][0],
        answer_text="negcap answer 5 (sixth)",
        note="negcap-5",
    )
    out["sixth_status_code"] = flow6["notify"]["status_code"]
    out["sixth_retry_after"] = flow6["notify"].get("retry_after")
    out["sixth_body"] = flow6["notify"].get("body")
    body6 = assert_notify_capped_shape(
        flow6["notify"], label="negcap sixth (capped)"
    )
    out["sixth_limit"] = body6.get("limit")
    out["sixth_count"] = body6.get("count")
    out["sixth_window_seconds"] = body6.get("window_seconds")
    after6 = lane_counts(harness, view["view_id"])
    out["lane_before_sixth"] = before6
    out["lane_after_sixth"] = after6
    lane_b6 = {k: v for k, v in before6.items() if k != "job_locks"}
    lane_a6 = {k: v for k, v in after6.items() if k != "job_locks"}
    if lane_a6 != lane_b6:
        raise HarnessError(f"negcap 6th wrote rows: before={before6} after={after6}")
    strays = job_lock_ids(harness, view["view_id"]) - set(out["pre6_job_ids"])
    if strays:
        raise HarnessError(f"negcap 6th locked a job it did not create: {sorted(strays)}")
    # The cap writes nothing — the dedup stamp of the 5th notify stands.
    stamp_after6 = notify_stamp_state(harness, view["view_id"])
    out["stamp_before_sixth"] = stamp_before6
    out["stamp_after_sixth"] = stamp_after6
    if stamp_after6.get("last_notified_hash") != stamp_before6.get(
        "last_notified_hash"
    ):
        raise HarnessError(
            f"negcap 6th moved the dedup stamp: {stamp_before6} -> "
            f"{stamp_after6}"
        )

    # Repeat the SAME committed hash -> no new row, dedup short-circuit.
    # Re-commit the last queued answer (same hash) by re-answering with
    # the same text, then notify.
    last_answer = "negcap answer 4"
    # Re-answer with the same text as the 5th queued (index 4).
    before_dedup = lane_counts(harness, view["view_id"])
    recommit_flow = answer_and_notify(
        harness, viewer,
        label="negcap dedup repeat",
        view_id=view["view_id"],
        write_token=token,
        question_id=view["question_ids"][0],
        answer_text="negcap answer 4",
        note="negcap-dedup",
    )
    out["dedup_status_code"] = recommit_flow["notify"]["status_code"]
    out["dedup_body"] = recommit_flow["notify"].get("body")
    # THE REPEAT IS STILL A 200 NO-CHANGE (fix round 2 did NOT turn the
    # dedup short-circuit into a refusal): the short-circuit runs BEFORE
    # the cap, costs nothing and writes nothing. Oracle: the unit leg
    # ``test_a_dedup_repeat_does_not_burn_cap_budget``.
    dedup_body = assert_notify_dedup_shape(
        harness, view["view_id"], recommit_flow["notify"],
        label="negcap dedup repeat",
    )
    out["dedup_notified"] = dedup_body.get("notified")
    out["dedup_reason"] = dedup_body.get("reason")
    after_dedup = lane_counts(harness, view["view_id"])
    out["lane_before_dedup"] = before_dedup
    out["lane_after_dedup"] = after_dedup
    if before_dedup != after_dedup:
        raise HarnessError(
            f"negcap dedup repeat wrote rows: before={before_dedup} "
            f"after={after_dedup}"
        )
    return out

async def scenario_negatives_creator(harness: Harness) -> dict[str, Any]:
    """Negatives: terminated + superseded creator.

    Two arms, TWO REFUSAL contracts. The TERMINATED arm is the
    2026-12-19 front-door ruling: a DELIBERATELY terminated creator is
    REFUSED at the public door — ``503`` with its OWN taxonomy row
    (``creator_instance_terminated``) in ``error``, the human detail in
    ``reason``, the additive ``creator_instance_status`` (``terminated``)
    and ``creator_signal: refused:creator_instance_terminated``
    agreeing with ``error``. ZERO lane rows are written and the creator
    NEVER wakes: its status stays ``terminated`` and no continuation
    turn is consumed (a termination is a deliberate act — its revival
    requires a human). The SUPERSEDED arm is the fix-round-2 REFUSAL
    contract: ``503`` with the closed taxonomy row in ``error``, the
    human detail in ``reason``, the additive ``creator_instance_status``
    (superseded) and ``creator_signal:
    refused:creator_instance_not_found`` agreeing with ``error``. The
    refusal arm carries no ``notified`` key and echoes no hash, burns no
    dedup stamp, writes no lane row, and does NOT revive the creator
    (the supersession row and the instance status stay unchanged).
    """
    out: dict[str, Any] = {}
    api = MainApi(harness)

    # ── TERMINAL arm ──
    term: dict[str, Any] = {}
    project = api.create_project(f"{harness.tag_prefix}-negterm")
    harness.created["project_ids"].append(project["project_id"])
    term["project_id"] = project["project_id"]
    creator = api.spawn_instance(CREATOR_AGENT, project["project_id"])
    creator_id = creator["instance_id"]
    harness.created["instance_ids"].append(creator_id)
    term["creator_id"] = creator_id

    rel = f"qa/{harness.tag_prefix}-negterm.html"
    view = publish_interactive_view(
        harness,
        creator_instance_id=creator_id,
        creator_agent_id=CREATOR_AGENT,
        project_id=project["project_id"],
        title=f"{harness.tag_prefix} negterm",
        questions=[{
            "text": "What should the negterm run check?",
            "type": "text",
            "required": True,
            "options": None,
            "recommended": None,
        }],
        rel_path=rel,
    )
    term["view_id"] = view["view_id"]
    viewer = Viewer("reports", rel, harness.sidecar_base)
    post = viewer.enter_passcode(view["passcode"])
    if not post.get("set_cookie_present"):
        raise HarnessError(f"passcode POST did not grant a cookie: {post}")
    shell = viewer.shell_page()
    token = (shell.pop("_bootstrap") or {}).get("token")
    if not token:
        raise HarnessError("the served page carried no bootstrap token")

    # Terminate the creator via MAIN's API.
    tr = api.terminate(creator_id)
    term["terminate"] = {"status_code": tr["status_code"]}
    info = api.instance_info(creator_id)
    term["status_after_terminate"] = info.get("status")

    before = lane_counts(harness, view["view_id"])
    flow = answer_and_notify(
        harness, viewer,
        label="negatives-creator terminal",
        view_id=view["view_id"],
        write_token=token,
        question_id=view["question_ids"][0],
        answer_text="negterm answer",
        note="negterm",
    )
    term["notify_status_code"] = flow["notify"]["status_code"]
    # THE TERMINATED REFUSAL (the 2026-12-19 front-door ruling): a
    # DELIBERATELY terminated creator is refused AT THE PUBLIC DOOR with
    # its OWN taxonomy row — the signal refused:creator_instance_terminated
    # agrees with the error row, the additive creator_instance_status is
    # "terminated", ZERO rows are written and the creator NEVER wakes.
    # Oracle: the unit leg
    # ``test_the_door_refuses_a_terminated_creator_with_zero_rows``.
    term["notify_body"] = assert_notify_refusal_shape(
        harness, view["view_id"], flow["notify"],
        label="negatives-creator terminal",
        error_row="creator_instance_terminated",
        signal="refused:creator_instance_terminated",
        status_detail="terminated",
    )

    after = lane_counts(harness, view["view_id"])
    term["lane_before"] = before
    term["lane_after"] = after
    if before != after:
        raise HarnessError(
            f"negterm wrote rows: before={before} after={after}"
        )

    # NEVER WOKE: the creator stays ``terminated`` — the door refused
    # BEFORE delegation, so no continuation turn was consumed and the
    # status never changed.
    status_after_notify = api.instance_info(creator_id).get("status")
    term["status_after_notify"] = status_after_notify
    if term["status_after_terminate"] != "terminated":
        raise HarnessError(
            f"negterm: the creator was not terminated "
            f"(status={term['status_after_terminate']!r}) — the arm needs a "
            f"truly terminated creator"
        )
    if status_after_notify != "terminated":
        raise HarnessError(
            f"negterm: the creator's status changed "
            f"({term['status_after_terminate']!r} -> {status_after_notify!r}) "
            f"— a refused notify must NOT revive a terminated creator"
        )
    out["terminal"] = term

    # ── SUPERSEDED arm ──
    sup: dict[str, Any] = {}
    project2 = api.create_project(f"{harness.tag_prefix}-negsup")
    harness.created["project_ids"].append(project2["project_id"])
    sup["project_id"] = project2["project_id"]
    creator2 = api.spawn_instance(CREATOR_AGENT, project2["project_id"])
    creator2_id = creator2["instance_id"]
    harness.created["instance_ids"].append(creator2_id)
    sup["creator_id"] = creator2_id

    rel2 = f"qa/{harness.tag_prefix}-negsup.html"
    view2 = publish_interactive_view(
        harness,
        creator_instance_id=creator2_id,
        creator_agent_id=CREATOR_AGENT,
        project_id=project2["project_id"],
        title=f"{harness.tag_prefix} negsup",
        questions=[{
            "text": "What should the negsup run check?",
            "type": "text",
            "required": True,
            "options": None,
            "recommended": None,
        }],
        rel_path=rel2,
    )
    sup["view_id"] = view2["view_id"]
    viewer2 = Viewer("reports", rel2, harness.sidecar_base)
    post2 = viewer2.enter_passcode(view2["passcode"])
    if not post2.get("set_cookie_present"):
        raise HarnessError(f"passcode POST did not grant a cookie: {post2}")
    shell2 = viewer2.shell_page()
    token2 = (shell2.pop("_bootstrap") or {}).get("token")
    if not token2:
        raise HarnessError("the served page carried no bootstrap token")

    # Write a supersession row directly (tagged direct row).
    import uuid as _uuid
    succ_id = str(_uuid.uuid4())
    _now = datetime.now(timezone.utc).isoformat()
    _upd = (
        "INSERT INTO instance_supersessions "
        "(id, created_at, predecessor_instance_id, successor_instance_id, "
        "binding_source_id, binding_external_user_id, status) VALUES ("
        "'" + str(_uuid.uuid4()) + "', "
        "'" + _now + "', "
        "'" + creator2_id + "', "
        "'" + succ_id + "', "
        "'notify-e2e-tag', 'notify-e2e-tag', 'pending')"
    )
    _env = {k: harness.env_values[k] for k in (
        "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
        "POSTGRES_USER", "POSTGRES_PASSWORD",
    )}
    _snippet = (
        "import os, psycopg\n"
        "conn = psycopg.connect(host=os.environ['POSTGRES_HOST'], "
        "port=os.environ['POSTGRES_PORT'], dbname=os.environ['POSTGRES_DB'], "
        "user=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'])\n"
        "conn.execute(" + repr(_upd) + ")\n"
        "conn.commit()\n"
        "conn.close()\n"
        "print('ok')\n"
    )
    import subprocess as _sp
    _r = _sp.run(
        [str(harness.venv_python()), "-c", _snippet],
        env={**_env, "PATH": os.environ.get("PATH", ""),
             "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True, text=True, timeout=120,
    )
    if _r.returncode != 0:
        raise HarnessError("supersession insert failed: " + _r.stderr.strip()[-800:])
    sup["supersession_inserted"] = True
    status_before = api.instance_info(creator2_id).get("status")
    sup["instance_status_before"] = status_before

    # Count supersession rows before notify.
    rows_before = db_query(
        harness,
        f"SELECT COUNT(*) AS c FROM instance_supersessions "
        f"WHERE predecessor_instance_id = '{creator2_id}'",
    )
    sup["supersession_rows_before"] = rows_before[0]["c"] if rows_before else 0

    before = lane_counts(harness, view2["view_id"])
    flow2 = answer_and_notify(
        harness, viewer2,
        label="negatives-creator superseded",
        view_id=view2["view_id"],
        write_token=token2,
        question_id=view2["question_ids"][0],
        answer_text="negsup answer",
        note="negsup",
    )
    sup["notify_status_code"] = flow2["notify"]["status_code"]
    # THE SUPERSESSION FENCE (fix round 2): the same 503 refusal shape —
    # error creator_instance_not_found + creator_signal
    # refused:creator_instance_not_found + creator_instance_status
    # superseded; no notified key, no hash echo, stamp not burned, the
    # creator NOT revived. Oracle: the unit leg
    # ``test_the_door_refuses_a_superseded_creator_without_reviving_it``.
    sup["notify_body"] = assert_notify_refusal_shape(
        harness, view2["view_id"], flow2["notify"],
        label="negatives-creator superseded",
        error_row="creator_instance_not_found",
        signal="refused:creator_instance_not_found",
        status_detail="superseded",
    )

    after = lane_counts(harness, view2["view_id"])
    sup["lane_before"] = before
    sup["lane_after"] = after
    if before != after:
        raise HarnessError(f"negsup wrote rows: before={before} after={after}")

    # Supersession row unchanged + instance status unchanged.
    rows_after = db_query(
        harness,
        f"SELECT COUNT(*) AS c FROM instance_supersessions "
        f"WHERE predecessor_instance_id = '{creator2_id}'",
    )
    sup["supersession_rows_after"] = rows_after[0]["c"] if rows_after else 0
    sup["instance_status_after"] = api.instance_info(creator2_id).get("status")
    if sup["supersession_rows_before"] != sup["supersession_rows_after"]:
        raise HarnessError("negsup supersession row count changed")
    if sup["instance_status_before"] != sup["instance_status_after"]:
        raise HarnessError("negsup instance status changed")
    out["superseded"] = sup

    return out

async def scenario_smoke(harness: Harness) -> dict[str, Any]:
    """Boot both, publish, ONE notify, prove the transcript carries it."""
    out: dict[str, Any] = {}
    main_api = MainApi(harness)

    project = main_api.create_project(f"{harness.tag_prefix}-smoke")
    harness.created["project_ids"].append(project["project_id"])
    out["project"] = {"project_id": project["project_id"], "name": project["name"]}

    creator = main_api.spawn_instance(CREATOR_AGENT, project["project_id"])
    creator_id = creator["instance_id"]
    harness.created["instance_ids"].append(creator_id)
    out["creator"] = {"instance_id": creator_id, "status": creator.get("status")}

    view = publish_interactive_view(
        harness,
        creator_instance_id=creator_id,
        creator_agent_id=CREATOR_AGENT,
        project_id=project["project_id"],
        title=f"{harness.tag_prefix} smoke",
        questions=[{
            "text": "What should the smoke run check?",
            "type": "text",
            "required": True,
            "options": None,
            "recommended": None,
        }],
        rel_path=f"qa/{harness.tag_prefix}-smoke.html",
    )
    out["view"] = {
        "view_id": view["view_id"],
        "question_ids": view["question_ids"],
        "passcode_fingerprint": sha8(view["passcode"]),
        "page_bytes": view["page_bytes"],
    }

    viewer = Viewer(
        "reports", f"qa/{harness.tag_prefix}-smoke.html", harness.sidecar_base
    )
    post = viewer.enter_passcode(view["passcode"])
    out["passcode_post"] = post
    if not post.get("set_cookie_present"):
        raise HarnessError(f"passcode POST did not grant a cookie: {post}")
    shell = viewer.shell_page()
    token = (shell.pop("_bootstrap") or {}).get("token")
    out["shell_page"] = shell
    if not token:
        raise HarnessError("the shell page carried no bootstrap token")

    before = lane_counts(harness, view["view_id"])
    started = time.monotonic()
    flow = answer_and_notify(
        harness, viewer,
        label="smoke #1",
        view_id=view["view_id"],
        write_token=token,
        question_id=view["question_ids"][0],
        answer_text="smoke answer 1",
    )
    out["notify_latency_s"] = round(time.monotonic() - started, 2)
    out["flow"] = flow
    # The fix-round-2 success contract: 200 notified:true, only because the
    # stamp is PERSISTED and equals the answer_set_hash (the body echoes
    # the persisted hash), and the creator's instance id never appears.
    notify_body = assert_notify_queued_shape(
        harness, view["view_id"], flow["notify"], label="smoke #1"
    )
    out["notify_body"] = notify_body

    after = lane_counts(harness, view["view_id"])
    out["lane_counts"] = {"before": before, "after": after}
    out["job_rows"] = _strip_keys(job_rows(harness, view["view_id"]))
    out["message_rows"] = _strip_keys(message_queue_rows(harness, view["view_id"]))

    # The transcript proof: the notify content reaches the creator.
    transcript = _wait_for_transcript(harness, creator_id, needle="live-view interactive", timeout_s=180)
    out["transcript"] = transcript
    # MA-2 (test review): the smoke may NOT claim delivery on a
    # timeout — a missing transcript is a FAIL, not a stored observation
    # (mirrors the mid-turn leg's assertion).
    if not transcript.get("found"):
        raise HarnessError(
            f"smoke: the notify never reached the creator transcript: "
            f"{transcript}"
        )
    return out


def _wait_for_transcript(
    harness: Harness, instance_id: str, *, needle: str, timeout_s: float
) -> dict[str, Any]:
    """Poll the MAIN's messages route for the notify content."""
    api = MainApi(harness)
    deadline = time.monotonic() + timeout_s
    started = time.monotonic()
    last: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        try:
            last = api.messages(instance_id)
        except HarnessError:
            last = []
        for msg in last:
            content = str(msg.get("content") or "")
            if needle in content:
                return {
                    "found": True,
                    "latency_s": round(time.monotonic() - started, 1),
                    "message_id": msg.get("message_id"),
                    "role": msg.get("type") or msg.get("role"),
                    # The excerpt is the redacted proof the Emperor reads.
                    "excerpt": _excerpt(content, needle),
                }
        time.sleep(2.0)
    return {
        "found": False,
        "latency_s": round(time.monotonic() - started, 1),
        "messages_seen": len(last),
    }


def _excerpt(content: str, needle: str) -> str:
    index = content.find(needle)
    start = max(0, index - 120)
    return content[start:index + 240]


def _strip_keys(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {k: v for k, v in row.items() if not _is_sensitive_key(k)}
        for row in rows
    ]


# ─────────────────────────────────────────────────────────────────────
# The delivery poll (the REQUIRED finalization/consumption witness)
# ─────────────────────────────────────────────────────────────────────

#: The terminal states of the three lane rows. The job row's terminal
#: vocabulary is ``daemon/repositories/job_queue/models.py``
#: (``AdmissionState``); the task + message rows use
#: ``TaskStatus`` / ``MessageStatus``.
JOB_TERMINAL_STATES = frozenset({"done", "failed", "dead_letter", "cancelled"})
TASK_TERMINAL_STATES = frozenset({"completed", "failed", "cancelled"})
MESSAGE_CONSUMED_STATES = frozenset({"completed"})


def _transcript_roles(messages: list[dict[str, Any]]) -> list[str]:
    """The transcript skeleton (role per message) — the ORDER evidence."""
    return [str(m.get("role") or m.get("type") or "?") for m in messages]


def _tool_call_entries(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every tool call in the transcript with its index + output state."""
    entries: list[dict[str, Any]] = []
    for index, message in enumerate(messages):
        for call in message.get("tool_calls") or []:
            entries.append({
                "index": index,
                "id": call.get("id"),
                "name": call.get("name"),
                "arguments": call.get("arguments"),
                "output_present": bool(call.get("output")),
                "output_head": str(call.get("output") or "")[:160],
            })
    return entries


def _notify_index(messages: list[dict[str, Any]], needle: str) -> int | None:
    for index, message in enumerate(messages):
        if needle in str(message.get("content") or ""):
            return index
    return None


def _next_assistant_index(
    messages: list[dict[str, Any]], after: int
) -> int | None:
    for index in range(after + 1, len(messages)):
        role = messages[index].get("role") or messages[index].get("type")
        if role in ("assistant", "ai"):
            return index
    return None


def poll_delivery(
    harness: Harness,
    *,
    instance_id: str,
    view_id: str,
    job_id: str,
    message_id: str,
    notify_needle: str,
    timeout_s: float,
    require_assistant_after: bool = True,
) -> dict[str, Any]:
    """POLL until the notify is CONSUMED **and** FINALIZED.

    A snapshot is NOT evidence of delivery: the job row may still be
    ``queued`` while the turn is running. This poll observes the whole
    lifecycle with a deadline and records the milestones:

    * ``consumed_at`` — the first observation where the notify message is
      in the creator's transcript (the message reached the creator);
    * ``assistant_after_at`` — the first observation where an assistant
      message FOLLOWS the notify (the creator ACTED on it);
    * ``finalized_at`` — the first observation where the job row is
      terminal AND the message row is consumed AND the task row is
      terminal AND ``job_locks`` is 0 (MAIN claimed AND finalized the
      row and released the slot).
    """
    api = MainApi(harness)
    started = time.monotonic()
    notify_at = started
    consumed_at: float | None = None
    assistant_after_at: float | None = None
    finalized_at: float | None = None
    order: dict[str, Any] = {}
    last_state: dict[str, Any] = {}
    polls = 0
    while time.monotonic() - started < timeout_s:
        polls += 1
        rows = job_rows(harness, view_id)
        job = next((r for r in rows if r.get("job_id") == job_id), {})
        mrows = message_queue_rows(harness, view_id)
        mrow = next((r for r in mrows if r.get("message_id") == message_id), {})
        locks = lane_counts(harness, view_id).get("job_locks", 0)
        last_state = {
            "job_admission_state": job.get("admission_state"),
            "job_task_work_id": job.get("work_id"),
            "job_task_status": job.get("task_status"),
            "message_status": mrow.get("status"),
            "message_task_status": mrow.get("task_status"),
            "job_locks": locks,
        }
        try:
            messages = api.messages(instance_id)
        except HarnessError:
            messages = []
        n_index = _notify_index(messages, notify_needle)
        if n_index is not None and consumed_at is None:
            consumed_at = time.monotonic()
            tools = _tool_call_entries(messages)
            order = {
                "notify_index": n_index,
                "tool_calls": tools,
                "roles": _transcript_roles(messages),
                "assistant_with_tool_call_index": next(
                    (t["index"] for t in tools), None
                ),
            }
        if n_index is not None:
            a_index = _next_assistant_index(messages, n_index)
            if a_index is not None:
                if assistant_after_at is None:
                    assistant_after_at = time.monotonic()
                order["next_assistant_index"] = a_index
        job_terminal = str(last_state.get("job_admission_state") or "") in (
            JOB_TERMINAL_STATES
        )
        task_terminal = str(last_state.get("job_task_status") or "") in (
            TASK_TERMINAL_STATES
        )
        msg_consumed = str(last_state.get("message_status") or "") in (
            MESSAGE_CONSUMED_STATES
        )
        if (
            job_terminal and task_terminal and msg_consumed
            and int(last_state.get("job_locks") or 0) == 0
        ):
            finalized_at = time.monotonic()
            break
        time.sleep(2.0)
    return {
        "polls": polls,
        "notify_to_consumption_s": (
            round(consumed_at - notify_at, 1) if consumed_at else None
        ),
        "notify_to_finalization_s": (
            round(finalized_at - notify_at, 1) if finalized_at else None
        ),
        "notify_to_assistant_after_s": (
            round(assistant_after_at - notify_at, 1) if assistant_after_at else None
        ),
        "consumed": consumed_at is not None,
        "assistant_after": assistant_after_at is not None,
        "finalized": finalized_at is not None,
        "final_state": last_state,
        "order": order,
    }


async def scenario_delivery_midturn(harness: Harness) -> dict[str, Any]:
    """THE CRITICAL LEG (1/2) — MID-TURN delivery, observed to FINALIZE.

    The creator is RUNNING with a slow tool call IN FLIGHT at notify time;
    the notify must reach the creator at its NEXT LLM call (the
    transcript ORDER is the proof) and the lane rows must reach their
    terminal states with ``job_locks`` back to 0.

    MEASURED SPLIT: the mid-turn + idle legs together exceeded the
    pack's 300 s cap (two boots + a 45 s tool call + two LLM turns), so
    they are TWO runnable groups.
    """
    out: dict[str, Any] = {}
    api = MainApi(harness)
    project = api.create_project(f"{harness.tag_prefix}-delivery-midturn")
    harness.created["project_ids"].append(project["project_id"])
    out["project"] = {"project_id": project["project_id"]}
    harness.phase("leg_start", leg="mid-turn")
    out["mid_turn"] = await _delivery_leg(
        harness, api, project["project_id"], "mid-turn"
    )
    harness.phase("leg_done", leg="mid-turn")
    return out


async def scenario_delivery_idle(harness: Harness) -> dict[str, Any]:
    """THE CRITICAL LEG (2/2) — IDLE delivery, observed to FINALIZE.

    The creator is non-terminal idle at notify time; the notify wakes a
    REAL turn (status RUNNING, an assistant turn follows) and the same
    finalization poll observes the terminal states.
    """
    out: dict[str, Any] = {}
    api = MainApi(harness)
    project = api.create_project(f"{harness.tag_prefix}-delivery-idle")
    harness.created["project_ids"].append(project["project_id"])
    out["project"] = {"project_id": project["project_id"]}
    harness.phase("leg_start", leg="idle")
    out["idle"] = await _delivery_leg(
        harness, api, project["project_id"], "idle"
    )
    harness.phase("leg_done", leg="idle")
    return out


async def _delivery_leg(
    harness: Harness, api: MainApi, project_id: str, state: str
) -> dict[str, Any]:
    """One delivery leg (mid-turn or idle)."""
    leg: dict[str, Any] = {"state": state}
    creator = api.spawn_instance(CREATOR_AGENT, project_id)
    creator_id = creator["instance_id"]
    harness.created["instance_ids"].append(creator_id)
    leg["creator"] = {"instance_id": creator_id, "spawn_status": creator.get("status")}

    if state == "mid-turn":
        # Wake the creator with a SLOW tool call so the notify lands
        # while the tool is in flight.
        sent = api.send_message(
            creator_id,
            "Run exactly one bash command: sleep 45 . Then summarize in "
            "one short sentence. Do not run any other command.",
        )
        leg["wake_send"] = {"status_code": sent["status_code"]}
        in_flight = _wait_for_tool_call_in_flight(
            harness, creator_id,
            timeout_s=harness.remaining_budget(reserve_s=POLL_RESERVE_S),
        )
        leg["tool_call_in_flight"] = in_flight
        if not in_flight.get("in_flight"):
            raise HarnessError(
                f"mid-turn: no tool call went in flight: {in_flight}"
            )
    else:
        # IDLE: the creator must be non-terminal and idle at notify time.
        info = api.instance_info(creator_id)
        leg["status_at_notify"] = info.get("status")
        if info.get("status") != "idle":
            raise HarnessError(
                f"idle leg: the creator is {info.get('status')!r}, not idle"
            )

    # publish + the viewer flow
    rel = f"qa/{harness.tag_prefix}-delivery-{state}.html"
    view = publish_interactive_view(
        harness,
        creator_instance_id=creator_id,
        creator_agent_id=CREATOR_AGENT,
        project_id=project_id,
        title=f"{harness.tag_prefix} delivery {state}",
        questions=[{
            "text": "What should the delivery run check?",
            "type": "text",
            "required": True,
            "options": None,
            "recommended": None,
        }],
        rel_path=rel,
    )
    leg["view"] = {"view_id": view["view_id"], "page_bytes": view["page_bytes"]}
    viewer = Viewer("reports", rel, harness.sidecar_base)
    post = viewer.enter_passcode(view["passcode"])
    if not post.get("set_cookie_present"):
        raise HarnessError(f"passcode POST did not grant a cookie: {post}")
    shell = viewer.shell_page()
    token = (shell.pop("_bootstrap") or {}).get("token")
    if not token:
        raise HarnessError("the served page carried no bootstrap token")

    if state == "mid-turn":
        info = api.instance_info(creator_id)
        leg["status_at_notify"] = info.get("status")
        if info.get("status") != "running":
            raise HarnessError(
                f"mid-turn: the creator is {info.get('status')!r} at notify "
                "time (the leg requires RUNNING with a tool call in flight)"
            )

    before = lane_counts(harness, view["view_id"])
    flow = answer_and_notify(
        harness, viewer,
        label=f"delivery {state}",
        view_id=view["view_id"],
        write_token=token,
        question_id=view["question_ids"][0],
        answer_text=f"delivery answer {state}",
        note=f"notify-e2e-{state}",
    )
    leg["flow"] = flow
    # The fix-round-2 success contract: 200 notified:true REQUIRES the
    # stamp to be persisted and equal to the answer_set_hash (DB-checked
    # here), and the body's last_notified_hash is that persisted stamp.
    notify_body = assert_notify_queued_shape(
        harness, view["view_id"], flow["notify"],
        label=f"delivery {state}",
    )
    leg["notify_stamp_hash"] = notify_body.get("last_notified_hash")
    job_id = notify_body.get("job_id")
    message_id = notify_body.get("message_id")

    after = lane_counts(harness, view["view_id"])
    leg["lane_counts"] = {"before": before, "after": after}

    # The delivery poll — the REQUIRED finalization witness.  Its window
    # is BUDGET-DERIVED (never a fixed 240 s): the wave's deadline is
    # (pack start + budget) and the reserve covers the teardown.
    delivery = poll_delivery(
        harness,
        instance_id=creator_id,
        view_id=view["view_id"],
        job_id=job_id,
        message_id=message_id,
        notify_needle="live-view interactive",
        timeout_s=harness.remaining_budget(reserve_s=POLL_RESERVE_S),
    )
    leg["delivery"] = delivery
    if not delivery["consumed"]:
        raise HarnessError(f"the notify never reached the transcript: {delivery}")
    if not delivery["assistant_after"]:
        raise HarnessError(
            f"no assistant turn followed the notify: {delivery}"
        )
    if not delivery["finalized"]:
        raise HarnessError(f"the lane rows never finalized: {delivery}")
    # MA-3: TERMINAL SUCCESS — the loose terminal sets (failed /
    # dead_letter / cancelled) are NOT a delivery success: the job must
    # be "done" AND its task "completed" (the message consumed).
    final_state = delivery.get("final_state") or {}
    _adm = str(final_state.get("job_admission_state") or "")
    _task = str(final_state.get("job_task_status") or "")
    _msg = str(final_state.get("message_status") or "")
    if _adm != "done" or _task != "completed" or _msg not in MESSAGE_CONSUMED_STATES:
        raise HarnessError(
            f"delivery {state}: the lane did not reach done/completed: "
            f"{final_state}"
        )
    order = delivery.get("order") or {}
    tool_index = order.get("assistant_with_tool_call_index")
    notify_index = order.get("notify_index")
    if state == "mid-turn":
        if tool_index is None or notify_index is None or notify_index <= tool_index:
            raise HarnessError(
                f"mid-turn ORDER broken: the notify did not land after the "
                f"in-flight tool call: {order}"
            )
        leg["order_proof"] = {
            "tool_call_assistant_index": tool_index,
            "notify_index": notify_index,
            "next_assistant_index": order.get("next_assistant_index"),
            "tool_result_present": any(
                t.get("output_present") for t in order.get("tool_calls") or []
            ),
            "roles": order.get("roles"),
        }
    else:
        # IDLE: the notify woke a REAL turn. The primary proof is the
        # assistant message that FOLLOWS the notify (poll_delivery's
        # ``assistant_after`` milestone, observed above); the status-RUNNING
        # witness is best-effort and is captured here with a SHORT window
        # so a turn that already finished does not burn the budget.
        turn = _wait_for_turn_start(harness, creator_id, timeout_s=5)
        leg["turn_start"] = turn
        leg["final_status"] = api.instance_info(creator_id).get("status")
        # The assistant_after milestone from poll_delivery is the durable
        # proof that a turn ran after the notify (it survives even when
        # the status window missed a fast turn).
        leg["assistant_after_at_s"] = delivery.get(
            "notify_to_assistant_after_s"
        )
    leg["final_lane_counts"] = lane_counts(harness, view["view_id"])
    return leg


def _scale_fit_report(
    harness: Harness,
    *,
    batch: dict[str, Any],
    n_jobs: int,
    overhead_s: float,
) -> dict[str, Any]:
    """The MEASURED per-notify finalization latency + the predicted fit.

    The finalizations are SERIALIZED on the creator's turn, so the cost
    of ONE notify is ``(the last finalization second) / (the jobs that
    finalized)`` — not the mean of the individual latencies (that would
    understate the serialized rate).  ``N_max`` is then how many notifies
    fit the pack budget at that rate, after the wave's fixed overhead
    (boot + publish + the enqueue loop).

    Printed at the end of every scale run (the lead reads the fit).
    """
    latencies = [
        float(v) for v in (batch.get("per_job_finalized_at_s") or {}).values()
        if v is not None
    ]
    serialized = (
        round(max(latencies) / len(latencies), 1) if latencies else None
    )
    usable = max(0.0, harness.budget_s - overhead_s)
    n_max = int(usable // serialized) if serialized else None
    report = {
        "measured_per_notify_finalization_s": serialized,
        "measured_per_notify_latencies_s": latencies,
        "fixed_overhead_s": round(overhead_s, 1),
        "usable_budget_s": round(usable, 1),
        "predicted_n_max": n_max,
        "n_requested": n_jobs,
        "n_finalized": len(latencies),
        "budget": harness.budget_report(),
    }
    print(
        f"[scale] per-notify finalization {serialized}s | fixed overhead "
        f"{report['fixed_overhead_s']}s | predicted N_max {n_max} "
        f"(budget {harness.budget_s}s, N requested {n_jobs}, "
        f"finalized {len(latencies)})",
        file=sys.stderr,
    )
    harness.stream_write("wave-events", {"event": "scale_fit", **report})
    return report


def probe_terminal_state(
    harness: Harness, instance_id: str, *, needle: str
) -> dict[str, Any]:
    """The PROBE's terminal state, read from the DB (MA-4).

    The "queue unblocked" proof is NOT the probe's HTTP 200 — it is the
    probe's own message row reaching TERMINAL SUCCESS (the message
    consumed AND its task completed).  The probe travels the MAIN's
    message lane (not the notify lane), so its row is found by the
    instance + the message CONTENT.
    """
    rows = db_query(
        harness,
        "SELECT mq.message_id, mq.status AS message_status, "
        "t.status AS task_status, t.work_id FROM message_queue mq "
        "LEFT JOIN task t ON t.message_id = mq.message_id "
        f"WHERE mq.instance_id = '{instance_id}' AND mq.content LIKE "
        f"'%{needle}%' ORDER BY mq.enqueued_at",
    )
    if not rows:
        return {"found": False, "terminal": False, "rows": []}
    row = rows[-1]
    terminal = (
        str(row.get("message_status") or "") in MESSAGE_CONSUMED_STATES
        and str(row.get("task_status") or "") == "completed"
    )
    return {"found": True, "terminal": terminal, "row": row, "rows": rows}


def wait_probe_terminal(
    harness: Harness, instance_id: str, *, needle: str, timeout_s: float
) -> dict[str, Any]:
    """Poll the probe's terminal state until it lands or the window ends."""
    started = time.monotonic()
    state: dict[str, Any] = {"found": False, "terminal": False, "rows": []}
    while time.monotonic() - started < timeout_s:
        state = probe_terminal_state(harness, instance_id, needle=needle)
        if state.get("terminal"):
            break
        time.sleep(1.0)
    state["waited_s"] = round(time.monotonic() - started, 1)
    return state


def batch_lane_snapshot(harness: Harness, view_id: str) -> list[dict[str, Any]]:
    """ONE query for the whole batch: job + task + message state per row.

    The per-iteration cost of the scale poll is the DB round-trip (the
    query runs in a subprocess), so the three separate reads (job rows,
    message rows, locks) collapse into ONE statement.
    """
    prefix = f"qa-notify:{view_id}:%"
    return db_query(
        harness,
        "SELECT j.job_id, j.admission_state, t.status AS task_status, "
        "t.message_id, mq.status AS message_status, "
        "(SELECT COUNT(*) FROM job_locks jl WHERE jl.job_id IN "
        "(SELECT job_id FROM job_queue_items WHERE idempotency_key LIKE "
        f"'{prefix}')) AS job_locks "
        "FROM job_queue_items j "
        "LEFT JOIN task t ON t.work_id = j.job_id "
        "LEFT JOIN message_queue mq ON mq.message_id = t.message_id "
        f"WHERE j.idempotency_key LIKE '{prefix}' ORDER BY j.created_at",
    )


def poll_delivery_batch(
    harness: Harness,
    *,
    view_id: str,
    jobs: list[dict[str, Any]],
    timeout_s: float,
) -> dict[str, Any]:
    """Poll a WHOLE batch in ONE loop (a snapshot covers every job).

    Per-job polling wastes the budget: each job's window would restart the
    same DB reads the batch needs once. This loop records, per job, the
    first elapsed second at which it was FINALIZED (job row terminal, its
    message consumed, its task terminal) and stops when every job is
    finalized or the deadline hits. ``job_locks`` is read once per
    iteration (the lane-wide slot count).
    """
    started = time.monotonic()
    finalized_at: dict[int, float | None] = {j["i"]: None for j in jobs}
    last_state: dict[int, dict[str, Any]] = {}
    iterations = 0
    while time.monotonic() - started < timeout_s:
        iterations += 1
        rows = batch_lane_snapshot(harness, view_id)
        by_job = {r.get("job_id"): r for r in rows}
        locks = next(
            (r.get("job_locks") for r in rows if r.get("job_locks") is not None),
            None,
        )
        for j in jobs:
            if finalized_at[j["i"]] is not None:
                continue
            row = by_job.get(j["job_id"], {})
            state = {
                "job_admission_state": row.get("admission_state"),
                "job_task_status": row.get("task_status"),
                "message_status": row.get("message_status"),
                "job_locks": locks,
            }
            last_state[j["i"]] = state
            if (
                str(state["job_admission_state"] or "") in JOB_TERMINAL_STATES
                and str(state["job_task_status"] or "") in TASK_TERMINAL_STATES
                and str(state["message_status"] or "") in MESSAGE_CONSUMED_STATES
            ):
                finalized_at[j["i"]] = round(time.monotonic() - started, 1)
        n_done = sum(1 for v in finalized_at.values() if v is not None)
        # THE SNAPSHOT STREAM: the per-job first-finalized latency (and
        # the states behind it) land on disk AS THEY ARE OBSERVED — a
        # cap-killed wave still shows how far the batch got.
        harness.stream_write(
            "batch-poll-snapshots",
            {
                "view_id": view_id,
                "iteration": iterations,
                "elapsed_s": round(time.monotonic() - started, 1),
                "n_jobs": len(jobs),
                "n_finalized": n_done,
                "per_job_first_finalized_at_s": dict(finalized_at),
                "job_locks": locks,
            },
        )
        if iterations % 10 == 0:
            harness.phase(
                "batch_poll_tick", iterations=iterations,
                elapsed=round(time.monotonic() - started, 1), finalized=n_done,
            )
        if all(v is not None for v in finalized_at.values()):
            break
        time.sleep(1.0)
    return {
        "iterations": iterations,
        "elapsed_s": round(time.monotonic() - started, 1),
        "per_job_finalized_at_s": finalized_at,
        "per_job_last_state": last_state,
        "final_locks": lane_counts(harness, view_id).get("job_locks", 0),
        "timeout_s": round(timeout_s, 1),
    }


def _recheck_finalized(
    harness: Harness, *, view_id: str, job_id: str, message_id: str
) -> dict[str, Any]:
    """The FINAL DB truth for one job (a poll window is not authoritative).

    A poll that timed out while the job was still queued says nothing
    about the job's eventual state: the finalization of a whole batch is
    serialized, so an EARLY job can finalize after its own window. This
    re-read is the evidence of record for the final assert.
    """
    job = next(
        (r for r in job_rows(harness, view_id) if r.get("job_id") == job_id), {}
    )
    mrow = next(
        (r for r in message_queue_rows(harness, view_id)
         if r.get("message_id") == message_id), {}
    )
    locks = lane_counts(harness, view_id).get("job_locks", 0)
    state = {
        "job_admission_state": job.get("admission_state"),
        "job_task_status": job.get("task_status"),
        "message_status": mrow.get("status"),
        "job_locks": locks,
    }
    state["finalized"] = (
        str(state["job_admission_state"] or "") in JOB_TERMINAL_STATES
        and str(state["job_task_status"] or "") in TASK_TERMINAL_STATES
        and str(state["message_status"] or "") in MESSAGE_CONSUMED_STATES
        and locks == 0
    )
    return state


def _tool_call_in_flight_now(harness: Harness, instance_id: str) -> bool:
    """ONE observation: is a tool call in flight right now?"""
    api = MainApi(harness)
    try:
        messages = api.messages(instance_id)
    except HarnessError:
        return False
    for message in messages:
        for call in message.get("tool_calls") or []:
            if not call.get("output"):
                return True
    return False


def _wait_for_tool_call_in_flight(
    harness: Harness, instance_id: str, *, timeout_s: float
) -> dict[str, Any]:
    """Wait until the creator is RUNNING with a tool call IN FLIGHT.

    "In flight" = the assistant message carries a tool call whose
    ``output`` is still None (the tool has not returned yet). The poll
    cites the observation (status + the tool call + the roles).
    """
    api = MainApi(harness)
    started = time.monotonic()
    last: dict[str, Any] = {}
    while time.monotonic() - started < timeout_s:
        try:
            info = api.instance_info(instance_id)
            messages = api.messages(instance_id)
        except HarnessError:
            time.sleep(1.0)
            continue
        tools = _tool_call_entries(messages)
        pending = [t for t in tools if not t.get("output_present")]
        last = {
            "status": info.get("status"),
            "tool_calls": tools,
            "roles": _transcript_roles(messages),
            "waited_s": round(time.monotonic() - started, 1),
        }
        if info.get("status") == "running" and pending:
            last["in_flight"] = True
            last["in_flight_tool"] = pending[-1]
            return last
        time.sleep(1.0)
    last["in_flight"] = False
    return last


def _wait_for_turn_start(
    harness: Harness, instance_id: str, *, timeout_s: float
) -> dict[str, Any]:
    """Wait until the creator starts a REAL turn (status RUNNING).

    The status is a best-effort witness: a short turn can start AND
    finish between two polls, so the transcript (an assistant message
    after the notify) is the primary proof and this is the citation.
    """
    api = MainApi(harness)
    started = time.monotonic()
    seen_running = False
    while time.monotonic() - started < timeout_s:
        try:
            info = api.instance_info(instance_id)
        except HarnessError:
            time.sleep(1.0)
            continue
        if info.get("status") == "running":
            seen_running = True
            return {
                "saw_running": True,
                "latency_s": round(time.monotonic() - started, 1),
                "status": info.get("status"),
            }
        time.sleep(1.0)
    return {
        "saw_running": seen_running,
        "latency_s": round(time.monotonic() - started, 1),
        "status": info.get("status") if "info" in dir() else None,
    }


SCENARIOS = {
    "smoke": scenario_smoke,
    "delivery-midturn": scenario_delivery_midturn,
    "delivery-idle": scenario_delivery_idle,
    "custom-agent": scenario_custom_agent,
    "scale-midturn": scenario_scale_midturn,
    "scale-idle": scenario_scale_idle,
    "negatives-cap-dedup": scenario_negatives_cap_dedup,
    "negatives-creator": scenario_negatives_creator,
}


# ─────────────────────────────────────────────────────────────────────
# Driver
# ─────────────────────────────────────────────────────────────────────


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "scenario", nargs="?", choices=sorted(SCENARIOS), default=None,
        help="the scenario group to run (optional ONLY with "
             "--sweep-evidence-older-than, which is a standalone hygiene "
             "action that runs no wave)",
    )
    parser.add_argument(
        "--code-sha", default=None,
        help="export this committed sha into ROOT/code and boot THAT tree "
             "(pristine; immune to concurrent edits)",
    )
    parser.add_argument(
        "--code-root", default=None,
        help="boot an explicit tree instead (wins over --code-sha)",
    )
    parser.add_argument(
        "--main-port", type=int, default=DEFAULT_MAIN_PORT,
        help=f"the MAIN's bind port (default {DEFAULT_MAIN_PORT}; the "
             "override lets a pack run beside another lane's run)",
    )
    parser.add_argument(
        "--sidecar-port", type=int, default=DEFAULT_SIDECAR_PORT,
        help=f"the sidecar's bind port (default {DEFAULT_SIDECAR_PORT})",
    )
    parser.add_argument(
        "--creator-style", choices=("fast", "realistic"), default=None,
        help="the creator's turn style (default realistic). 'fast' shapes "
             "the task prompt and the viewer note to forbid tool use and "
             "demand a ONE-SENTENCE reply, so each wake turn is ~5-15 s. "
             "WHY: TTQA — LLM turn latency is the bottleneck; the scale "
             "leg proves the job/queue machinery, not the creator's "
             "verbosity. The delivery legs stay realistic.",
    )
    parser.add_argument(
        "--scale-n", type=int, default=None,
        help="number of notifies for the scale scenarios (MA-10: the "
             "CONTRACT is N >= 10, so the DEFAULT is 10 for both scale "
             "legs). The finalization is SERIALIZED on the creator's "
             "turn, so the fit depends on the creator's model (the scale "
             "legs default to a fast one; see --creator-model) and on the "
             "pack budget (NOTIFY_E2E_PACK_BUDGET_S; unset = the applied "
             "cap minus the 40 s reserve: 560 s for scale-* under the "
             "600 s cap, 280 s otherwise): the "
             "run prints the MEASURED per-notify finalization latency and "
             "the predicted N_max at the end. A wave that cannot finalize "
             "inside the budget ends with a loud 'budget exhausted: "
             "finalized k/N' FAIL — never a SIGTERM. A larger N still runs "
             "— pass --scale-n.",
    )
    parser.add_argument(
        "--creator-model", default=None,
        help="the LLM model the creator instance runs on. The scale "
             "scenarios DEFAULT to a fast model: the harness probes the "
             "proxy's model list once (GET {OPENAI_BASE_URL}/models, ids "
             "only — never the key) and picks the fastest chat class it "
             "finds (mini/flash/haiku/...); if none exists it says so "
             "and keeps the daemon default. WHY: TTQA — the scale leg "
             "proves the JOB/QUEUE machinery, not the model's latency. "
             "The model rides the PRODUCT's own declared-model slot "
             "(a DB-defined custom agent's llm_model), and the instance "
             "is created by the product's own POST /api/instances.",
    )
    parser.add_argument(
        "--sweep-evidence-older-than", type=float, default=None,
        help="G7 hygiene: MOVE the evidence dirs older than N hours into "
             "the worktree's gitignored .pytest-scratch/notify-e2e-evidence/ "
             "(a move, never a delete). The wave dirs are removed by the "
             "run itself; the evidence dirs live OUTSIDE the wave root "
             "and would otherwise accumulate in /tmp. Not run by default.",
    )
    parser.add_argument(
        "--keep", action="store_true",
        help="keep the fence root (no rm) for inspection",
    )
    return parser.parse_args(argv)


def run(argv: list[str]) -> int:
    args = parse_args(argv)
    # G7: the evidence sweep is a STANDALONE hygiene action — it runs NO
    # wave (no boot, no scenario).  With a scenario it runs FIRST and
    # its result lands in the evidence.
    sweep_hours = getattr(args, "sweep_evidence_older_than", None)
    if sweep_hours is not None and args.scenario is None:
        result = sweep_old_evidence(hours=sweep_hours)
        print(json.dumps(result, indent=2, default=str))
        return 0
    if args.scenario is None:
        print(
            "a scenario is required (or --sweep-evidence-older-than for the "
            "standalone evidence sweep)",
            file=sys.stderr,
        )
        return 2
    harness = Harness(args)
    exit_code = 0
    final: dict[str, Any] = {}
    # MA-7: the printed summary IS the redacted dict (never the raw one).
    redacted_final: dict[str, Any] = {}
    lock = WaveLock()
    try:
        # 1) The disk backstop: never start a wave on a nearly-full volume.
        ok, detail = check_disk_backstop()
        if not ok:
            raise HarnessError(detail)
        final["disk_before"] = detail
        # 2) One live wave at a time (the flock holder refuses a second).
        acquired, why = lock.acquire()
        if not acquired:
            raise HarnessError(why, exit_code=2)
        # 3) The retention sweep: stale roots only (never live / fresh).
        final["stale_sweep"] = sweep_stale_wave_dirs(log=lambda m: print(m, file=sys.stderr))
        # G7 (when asked): the evidence dirs older than N hours move into
        # the worktree's gitignored scratch (a move, never a delete).
        if sweep_hours is not None:
            final["evidence_sweep"] = sweep_old_evidence(hours=sweep_hours)
        harness.make_fence()
        harness.load_env()
        harness.open_evidence()
        harness.prepare_code_root()
        resolved = harness.assert_import_resolves()
        # THE CREATOR'S MODEL (the scale legs' TTQA lever): probe the
        # proxy's model list ONCE (ids only) and pick the fastest chat
        # class, unless --creator-model pins one.  The model rides the
        # PRODUCT's own declared-model slot (a DB-defined custom agent's
        # llm_model) and the instance is created by the product's own
        # POST /api/instances — no product file is touched and no
        # metadata is hand-written.
        model_probe = probe_model_ids(harness)
        harness.model_list_ids = list(model_probe.get("model_ids") or [])
        requested_model = getattr(args, "creator_model", None)
        if requested_model:
            if requested_model in harness.model_list_ids:
                harness.creator_model = requested_model
                harness.creator_model_source = "flag"
            else:
                harness.creator_model = None
                harness.creator_model_source = (
                    "flag-not-in-proxy-model-list (kept the daemon default)"
                )
        elif harness.model_list_ids:
            picked, reason = pick_fast_model(
                harness.model_list_ids,
                default_model=str(harness.env_values.get("OPENAI_MODEL", "")),
            )
            harness.creator_model = picked
            harness.creator_model_source = (
                f"auto-pick ({reason})" if picked else
                f"no fast model available ({reason})"
            )
        else:
            harness.creator_model_source = (
                f"no model list (kept the daemon default): "
                f"{model_probe.get('error')}"
            )
        final["model_probe"] = {
            "base_host": model_probe.get("base_host"),
            "model_count": model_probe.get("model_count", 0),
            "model_ids": harness.model_list_ids,
            "error": model_probe.get("error"),
            "creator_model": harness.creator_model,
            "creator_model_source": harness.creator_model_source,
        }
        # The DB-defined custom agent: for the custom-agent scenario
        # (its own subject) and for the scale scenarios WHEN a fast
        # model was found (the creator runs on it).  It costs a DB
        # connect + create_all, so the other scenarios skip it (they are
        # on a tight 300 s budget): created BEFORE boot so both
        # processes discover it at startup (the sidecar lifespan mirrors
        # discover_custom_agents).
        wants_custom_agent = args.scenario == "custom-agent" or (
            str(args.scenario).startswith("scale") and harness.creator_model
        )
        if wants_custom_agent:
            harness.custom_agent_id = harness.create_custom_agent_row(
                harness.code_root,
                llm_model=(
                    harness.creator_model
                    if str(args.scenario).startswith("scale")
                    else None
                ),
                # The scale-midturn leg needs a bash tool call in flight.
                tools_allow=(
                    ["bash", "time", "filesystem"]
                    if str(args.scenario).startswith("scale")
                    else None
                ),
            )
            harness.created["custom_agents"].append(harness.custom_agent_id)
            if str(args.scenario).startswith("scale"):
                harness.creator_agent_id = harness.custom_agent_id
        for port, label in (
            (harness.main_port, "MAIN"), (harness.sidecar_port, "sidecar")
        ):
            if not port_free(port):
                holder = listener_pid(port)
                raise HarnessError(
                    f"port {port} ({label}) is OCCUPIED by pid={holder} — "
                    "refusing to boot (never kill a foreign listener)"
                )
        final["preflight"] = {
            "code_root": str(harness.code_root),
            "daemon_file": resolved,
            "wt_head": subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=str(WT),
                capture_output=True, text=True,
            ).stdout.strip(),
            "wt_product_dirty": subprocess.run(
                ["git", "status", "--porcelain", "--untracked-files=no",
                 "--", "daemon/", "frontend/", "agents/"],
                cwd=str(WT), capture_output=True, text=True,
            ).stdout.strip().splitlines(),
            "ports_free_at_start": {
                harness.main_port: True, harness.sidecar_port: True,
            },
            "ports": {
                "main": harness.main_port,
                "sidecar": harness.sidecar_port,
            },
        }
        final["main_boot"] = harness.boot_main()
        final["sidecar_boot"] = harness.boot_sidecar()
        # The DB-backend verification: both processes on ensemble_dev.
        final["db_backend"] = _verify_shared_db(harness)
        final["scenario"] = args.scenario
        final["scenario_result"] = asyncio.run(SCENARIOS[args.scenario](harness))
        final["outcome"] = "PASS"
    except HarnessError as exc:
        final["outcome"] = "FAIL"
        final["error"] = str(exc)
        exit_code = exc.exit_code
    except Exception as exc:  # noqa: BLE001
        final["outcome"] = "FAIL"
        final["error"] = f"{type(exc).__name__}: {exc}"
        final["traceback"] = traceback.format_exc()
        exit_code = 1
    finally:
        # THE EXIT ORDER (the contract): the CHILDREN die FIRST (they
        # are the only thing that can outlive the wave), THEN the logs
        # are copied, THEN the evidence is written, THEN the wave dir is
        # removed, THEN wave-teardown.json lands (it carries the
        # reclamation measurement).  A cap-killed wave (SIGTERM -> the
        # handler raises SystemExit -> this finally) therefore leaves
        # both the body-level streams AND the teardown audit on disk.
        try:
            final["teardown"] = harness.teardown()
        except Exception as exc:  # noqa: BLE001
            final["teardown"] = {"error": f"{type(exc).__name__}: {exc}"}
            exit_code = exit_code or 1
        final["created"] = harness.created
        final["residue"] = _describe_residue(harness)
        final["results"] = harness.results
        final["budget"] = harness.budget_report()
        # MA-10: the POST-TEARDOWN DB truth — an OBSERVATION (the jobs
        # that were still in flight when the budget ran out may have
        # finalized during the drain).  It NEVER turns the verdict above
        # into a PASS.
        final["post_teardown_db_truth"] = _post_teardown_db_truth(harness)
        # Logs first (the wave root still holds them), then the evidence
        # (before the removal), then the removal + its measurement.
        harness.copy_logs()
        final["logs_copied"] = harness.logs_copied
        redacted_final = harness.write_evidence(final)
        try:
            if harness.root is not None and not args.keep:
                final["wave_teardown"] = harness.cleanup_fence()
                final["fence"] = f"{harness.root} removed (escape guard ran)"
            elif harness.root is not None:
                harness.mark_kept()
                final["fence"] = f"{harness.root} KEPT (--keep)"
        except Exception as exc:  # noqa: BLE001
            final["wave_teardown"] = {"error": f"{type(exc).__name__}: {exc}"}
            exit_code = exit_code or 1
        final["disk_after"] = _human_bytes(free_bytes("/"))
        # The evidence is written AGAIN (the reclamation measurement is
        # only known after the removal) and the teardown audit lands.
        redacted_final = harness.write_evidence(final)
        harness.write_wave_teardown(final)
        harness.close_streams()
        lock.release()

    # The human summary (the Emperor reads THIS) — MA-7: the REDACTED
    # dict, exactly as it was written to the evidence.  The raw `final`
    # never reaches stdout.
    if not redacted_final:
        redacted_final = _redact(final, secrets=harness._secret_values())
    print(json.dumps(redacted_final, indent=2, default=str))
    if harness.evidence_dir is not None:
        print(f"evidence: {harness.evidence_dir}")
    return exit_code


def _post_teardown_db_truth(harness: Harness) -> dict[str, Any]:
    """The DB truth AFTER the children died — an OBSERVATION, never the
    PASS basis (MA-10).

    A wave that ran out of budget may have had jobs still in flight; the
    drain (the daemon's graceful SIGTERM shutdown) can finalize them
    AFTER the verdict was decided.  That truth is recorded here — in the
    evidence, clearly labelled — and never turns a FAIL into a PASS.
    """
    out: dict[str, Any] = {"role": "observation-not-verdict", "views": {}}
    for view_id in harness.created.get("view_ids") or []:
        try:
            rows = db_query(
                harness,
                "SELECT j.admission_state, t.status AS task_status "
                "FROM job_queue_items j "
                "LEFT JOIN task t ON t.work_id = j.job_id "
                f"WHERE j.idempotency_key LIKE 'qa-notify:{view_id}:%' "
                "ORDER BY j.created_at",
            )
            out["views"][view_id[:8]] = rows
        except Exception as exc:  # noqa: BLE001 — an observation only
            out["views"][view_id[:8]] = {
                "error": f"{type(exc).__name__}: {exc}"
            }
    return out


def _verify_shared_db(harness: Harness) -> dict[str, Any]:
    """Both processes on the SAME DB: whoami + a row crosses the two.

    The sidecar's startup manifest names its backend; the DB identity is
    read straight from the shared database. The cross-visibility proof is
    the smoke's own view row (published in-process against the MAIN's DB,
    then served by the sidecar's process).
    """
    assert harness.root is not None
    sidecar_log = (harness.root / "logs" / "sidecar.log").read_text(
        encoding="utf-8", errors="replace"
    )
    manifest = [
        line for line in sidecar_log.splitlines()
        if "[STARTUP-MANIFEST]" in line
    ]
    whoami = db_query(
        harness,
        "SELECT current_database() AS db, current_user AS usr, "
        "inet_server_addr()::text AS host, inet_server_port() AS port",
    )
    return {
        "fence_postgres_db": harness.env_values["POSTGRES_DB"],
        "whoami": whoami,
        "sidecar_startup_manifest": manifest[:1],
        "sidecar_backend_line": [
            line for line in sidecar_log.splitlines()
            if "postgres" in line.lower() and "standalone" in line.lower()
        ][:3],
    }


def _describe_residue(harness: Harness) -> dict[str, Any]:
    """The dev-DB residue this run left (tagged, deletable)."""
    residue: dict[str, Any] = {
        "tag_prefix": harness.tag_prefix,
        "created": harness.created,
    }
    try:
        if harness.created["instance_ids"]:
            ids = ",".join(f"'{i}'" for i in harness.created["instance_ids"])
            residue["instance_rows"] = db_query(
                harness,
                f"SELECT instance_id, status FROM instances WHERE instance_id IN ({ids})",
            )
        if harness.created["project_ids"]:
            ids = ",".join(f"'{i}'" for i in harness.created["project_ids"])
            residue["project_rows"] = db_query(
                harness,
                f"SELECT project_id, name FROM projects WHERE project_id IN ({ids})",
            )
    except Exception as exc:  # noqa: BLE001
        residue["error"] = f"{type(exc).__name__}: {exc}"
    return residue


def main() -> int:  # pragma: no cover - the CLI entry
    return run(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
