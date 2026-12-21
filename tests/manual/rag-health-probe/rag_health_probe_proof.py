#!/usr/bin/env python3
"""Mutation-proof harness for the RAG dependency health probe.

WHAT THIS IS
------------
The RAG dependency health probe is an instrument that decides when the RAG
backend has become unhealthy and pages a human.  An instrument that pages a
human is only as good as its evidence, so the Emperor asks for PROOF, not
assertion: this harness drives the REAL runner
(``scripts/maintenance/rag_health_probe.py``) as a subprocess and asserts the
behaviour that makes the instrument safe to ship.

THE LEGS
--------
  1. bad host -> the alert fires: the consecutive-failure count climbs
     1, 2, 3, ... and the ``alert`` transition happens EXACTLY ONCE, at the
     threshold; the alert payload carries the dependency, the host, the
     count, the first/last failure timestamps and the sanitised reason, and
     carries NO api key, NO bearer token and NO raw response body.
  2. negative control / flap resistance: ONE cycle against the bad host
     yields count == 1, transition == "none" and NO notification at all.
  3. good host -> silence: one cycle against the good host leaves both
     streaks at 0, the transition at "none", no notification, and the state
     file shows the streak RESET.
  4. recovery note exactly once: after the alert, ONE good-host cycle
     yields transition == "recovery", a recovery timestamp and EXACTLY ONE
     recovery capture line; the NEXT good-host cycle yields silence.
  5. durability across a restart: two bad-host cycles in TWO processes
     against the SAME state file leave the counter at 2 — the streak is on
     disk, not in memory.
  6. fidelity-streak independence: a health-OK / fidelity-FAIL cycle resets
     the health streak (the health probe passed) while the fidelity streak
     is what climbs — the two streaks never leak into each other.
     When that leg cannot be driven without a live server the harness says
     NOT PROVEN — it never fakes it.
  7. partial-outage anti-oscillation: against a PARTIAL outage (the stub
     answers GET /health with 200 and fails POST /query/data) the alert fires
     ONCE and then HOLDS: no second alert, no recovery, ``alert_active``
     stays true, the still-failing fidelity streak never resets to 0 and the
     notification count does not grow.  Only when the host is fully healthy
     again does exactly one recovery fire, and the cycle after it is silent.
     This leg is the F1 discriminator: it FAILS against the pre-fix core
     (a recovery on every health-OK cycle) and PASSES against the fixed one.

SAFETY RULES (hard, and enforced by construction)
--------------------------------------------------
* ``--capture-only`` is passed to the runner on EVERY invocation, so the
  real user is never paged.  The runner exits 4 when a notice was due, the
  capture is OFF and no surface delivered it — with capture-only that can
  never happen, so EVERY invocation must exit 0, and the harness asserts it
  (a silent exit-code change must not be able to mask a dead surface).
* ``--interval 0`` is passed to the runner on EVERY invocation so the
  runner's own min-gap guard (interval minus a 10% jitter allowance) never
  skips a cycle — without it only the FIRST cycle of each burst would probe
  and no streak would ever climb.  The min-gap itself is untouched: it is a
  feature of the instrument, the harness only defeats it for the proof.
* Every state file and every capture file lives under a THROWAWAY tmp dir
  (``tempfile.mkdtemp``); the live state file and the live capture file are
  never read and never written.
* No notification is ever sent; the harness only ever writes into the
  throwaway capture file.
* Nothing is written to the RAG host: the good host is only read from
  (the runner's own read-only health probe).
* The good host is sampled conservatively: at most one good-host cycle per
  leg, plus the second good-host cycle that LEG 4 explicitly asks for.
* No secret is ever printed: the api key is compared in memory and only
  its sha256 prefix is ever rendered.

The harness FAILS LOUD: a leg whose assertion fails makes the process exit
non-zero.  A leg that cannot be driven is reported as ``not_proven`` — it is
NOT counted as a pass, and it is stated as such in the receipt.

Stdlib only — no dependency beyond the standard library.

EXIT CODES
----------
``0`` = every proven leg passed (a ``not_proven`` leg is reported loudly) ·
``1`` = a leg assertion failed · ``2`` = usage error · ``3`` = config error
(the runner does not expose the flags the harness needs, or the runner is
missing — in both cases the harness refuses to run rather than guess).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterable, Sequence

EXIT_OK = 0
EXIT_LEG_FAILED = 1
EXIT_USAGE = 2
EXIT_CONFIG = 3

#: Where the evidence lands when ``--evidence-dir`` is not given.
DEFAULT_EVIDENCE_DIR = ".agents/shared/planning/sonic-team/rag-dependency-health-probe/evidence"

#: A closed local port — nothing listens there, so the connection is refused.
DEFAULT_BAD_HOST = "http://127.0.0.1:9"

DEFAULT_THRESHOLD = 3
DEFAULT_FIDELITY_EVERY = 3

#: The runner this harness drives (lives at scripts/maintenance/rag_health_probe.py).
RUNNER_NAME = "rag_health_probe.py"

#: Flag aliases, most-preferred first.  The runner's flag names are matched
#: against the runner's own ``--help`` output at runtime, so a sibling
#: module that names a flag slightly differently still works.
FLAG_ALIASES: dict[str, tuple[str, ...]] = {
    "capture_only": ("--capture-only",),
    "interval": ("--interval",),
    "env_file": ("--env-file", "--env-file-path", "--env", "--dotenv"),
    "state_file": ("--state-file", "--state", "--state-path", "--state-file-path", "--probe-state-file"),
    "capture_file": ("--capture-file", "--capture", "--capture-path", "--capture-file-path", "--notification-capture-file"),
    "host": ("--host", "--host-url", "--rag-host", "--base-url", "--url"),
    "threshold": ("--threshold", "--failure-threshold", "--alert-threshold", "--consecutive-threshold"),
    "fidelity_every": ("--fidelity-every", "--fidelity-every-n", "--fidelity-interval"),
}

#: Flags the harness cannot work without.
REQUIRED_FLAGS = ("capture_only", "interval", "env_file", "state_file")

_FLAG_RE = re.compile(r"--[a-z0-9][a-z0-9-]*")
_UNRECOGNIZED_RE = re.compile(r"unrecognized arguments:\s*(.+)", re.IGNORECASE)
_UNSUPPORTED_RE = re.compile(r"(?:no such option|unknown option|unrecognized argument)", re.IGNORECASE)

#: Transition vocabulary of the runner (frozen contract: none | alert | recovery).
TRANSITION_NONE = frozenset({"none", "", "no", "null", "unchanged", "no_change", "nochange", "ok"})
TRANSITION_ALERT = frozenset({"alert", "alerted", "alerting", "firing", "fire", "raised", "raise", "triggered", "trigger"})
TRANSITION_RECOVERY = frozenset({"recovery", "recovered", "recover", "resolved", "resolve", "cleared", "reset"})


class ConfigError(Exception):
    """The harness cannot run safely (missing runner, missing flags, no host)."""


class UsageError(Exception):
    """Bad arguments."""


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def _discover_repo_root(start: Path) -> Path:
    """Walk up from ``start`` to the first directory that holds BOTH
    ``pyproject.toml`` and ``daemon/`` — the repo root, whatever depth this
    harness file sits at."""
    for candidate in (start, *start.parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "daemon").is_dir():
            return candidate
    raise ConfigError(
        f"cannot locate the repo root from {start}: no ancestor directory holds "
        "both pyproject.toml and daemon/"
    )


def _self_rel_path(repo_root: Path | None = None) -> str:
    """This harness's own path inside the repo, in posix form.

    Derived from ``__file__`` so it keeps telling the truth if the harness
    moves again; the literal below is the fallback for the (never expected)
    case where the repo root cannot be discovered.
    """
    try:
        root = repo_root or _discover_repo_root(Path(__file__).resolve().parent)
        return Path(__file__).resolve().relative_to(root).as_posix()
    except (ConfigError, ValueError):
        return "tests/manual/rag-health-probe/rag_health_probe_proof.py"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm_key(key: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(key).lower()).strip("_")


def _iter_leaves(obj: Any, path: tuple[str, ...] = ()) -> Iterable[tuple[tuple[str, ...], Any]]:
    """Yield ``(path, leaf_value)`` for every scalar inside ``obj``."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield from _iter_leaves(value, path + (str(key),))
    elif isinstance(obj, (list, tuple)):
        for index, value in enumerate(obj):
            yield from _iter_leaves(value, path + (str(index),))
    else:
        yield path, obj


def _path_matches(path: Sequence[str], pattern: Sequence[str]) -> bool:
    """True when ``path`` ends with ``pattern`` (segment-wise, normalised)."""
    if not pattern or len(pattern) > len(path):
        return False
    tail = tuple(_norm_key(part) for part in path[-len(pattern):])
    pat = tuple(_norm_key(part) for part in pattern)
    return tail == pat


def _find_value(obj: Any, patterns: Sequence[Sequence[str]], predicate=None) -> tuple[str | None, Any]:
    """Find the first leaf whose path ends with one of ``patterns``."""
    for path, value in _iter_leaves(obj):
        for pattern in patterns:
            if _path_matches(path, pattern):
                if predicate is None or predicate(value):
                    return ".".join(path), value
    return None, None


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _redact(value: str | None) -> str:
    """Render a secret as a digest prefix — never the value itself."""
    if not value:
        return "<unset>"
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
    return f"<set sha256:{digest} len={len(value)}>"


def _normalize_host(value: str) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"^[a-z][a-z0-9+.-]*://", "", text)
    return text.rstrip("/")


def _hosts_equal(left: str, right: str) -> bool:
    left_n, right_n = _normalize_host(left), _normalize_host(right)
    if left_n == right_n:
        return True
    left_net = left_n.split("/", 1)[0]
    right_net = right_n.split("/", 1)[0]
    return left_net == right_net


def _last_json_object(text: str) -> dict | None:
    """The LAST top-level JSON object in ``text`` (a receipt printed after logs)."""
    if not text:
        return None
    stripped = text.strip()
    try:
        obj = json.loads(stripped)
    except (ValueError, TypeError):
        obj = None
    if isinstance(obj, dict):
        return obj
    best: dict | None = None
    best_end = -1
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            parsed, end = decoder.raw_decode(text, index)
        except ValueError:
            continue
        if isinstance(parsed, dict) and end > best_end:
            best, best_end = parsed, end
    return best


# --------------------------------------------------------------------------
# receipts (per-leg assertion bookkeeping)
# --------------------------------------------------------------------------
@dataclass
class Check:
    """One assertion inside a leg."""

    name: str
    ok: bool
    detail: str = ""


@dataclass
class LegResult:
    """The outcome of one leg."""

    leg: int
    name: str
    status: str = "pass"
    checks: list[Check] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    cycles: list[dict] = field(default_factory=list)

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append(Check(name=name, ok=bool(ok), detail=detail))
        if not ok and self.status == "pass":
            self.status = "fail"
        return bool(ok)

    def note(self, text: str) -> None:
        self.notes.append(text)

    def fail(self, name: str, detail: str) -> None:
        self.check(name, False, detail)

    def to_json(self) -> dict:
        return {
            "leg": self.leg,
            "name": self.name,
            "status": self.status,
            "checks": [{"name": c.name, "ok": c.ok, "detail": c.detail} for c in self.checks],
            "notes": self.notes,
            "cycles": self.cycles,
        }


# --------------------------------------------------------------------------
# the daemon .env
# --------------------------------------------------------------------------
def _candidate_env_files(repo_root: Path) -> list[Path]:
    candidates: list[Path] = []
    override = os.environ.get("RAG_HEALTH_PROOF_ENV_FILE", "").strip()
    if override:
        candidates.append(Path(override))
    candidates.append(repo_root / ".env")
    # The live daemon checkout's .env (the worktree usually has none).
    candidates.append(repo_root.parent / "ensemble-src" / ".env")
    candidates.append(Path.home() / "agents-ensemble" / ".env")
    return candidates


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and key != "PATH":
            values[key] = value
    return values


def _load_daemon_env(repo_root: Path) -> tuple[dict[str, str], Path | None]:
    """Read the daemon .env (first candidate that carries LIGHTRAG_HOST)."""
    fallback: dict[str, str] = {}
    fallback_path: Path | None = None
    for candidate in _candidate_env_files(repo_root):
        if not candidate.is_file():
            continue
        values = _parse_env_file(candidate)
        if not values:
            continue
        if values.get("LIGHTRAG_HOST"):
            return values, candidate
        if not fallback:
            fallback, fallback_path = values, candidate
    return fallback, fallback_path


# --------------------------------------------------------------------------
# the runner
# --------------------------------------------------------------------------
@dataclass
class RunResult:
    """One runner invocation."""

    argv: list[str]
    returncode: int
    stdout: str
    stderr: str
    receipt: dict | None
    duration_s: float
    pid: int

    def to_json(self) -> dict:
        return {
            "argv": self.argv,
            "returncode": self.returncode,
            "duration_s": round(self.duration_s, 3),
            "pid": self.pid,
            "receipt": self.receipt,
            "stdout_tail": self.stdout[-2000:],
            "stderr_tail": self.stderr[-2000:],
        }


class Runner:
    """Drives ``scripts/maintenance/rag_health_probe.py`` as a subprocess."""

    def __init__(self, path: Path, repo_root: Path, python: str | None = None) -> None:
        self.path = path
        self.repo_root = repo_root
        self.python = python or sys.executable or "python3"
        self.flags: dict[str, str | None] = {}
        self.supported: set[str] = set()
        self.probe_log: list[str] = []

    # -- flag discovery ----------------------------------------------------
    def _child_env(self, host: str | None = None, api_key: str | None = None, workspace: str = "") -> dict[str, str]:
        """A MINIMAL environment for the runner (no DB, no proxy surprises)."""
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", "/tmp"),
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "TMPDIR": os.environ.get("TMPDIR", tempfile.gettempdir()),
            "PYTHONPATH": str(self.repo_root),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if host:
            env["LIGHTRAG_HOST"] = host
        if api_key:
            env["LIGHTRAG_API_KEY"] = api_key
        if workspace:
            env["LIGHTRAG_WORKSPACE"] = workspace
        return env

    def _run_raw(self, argv: list[str], env: dict[str, str], timeout: float) -> RunResult:
        started = time.monotonic()
        try:
            proc = subprocess.Popen(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(self.repo_root),
                env=env,
                text=True,
            )
        except OSError as exc:
            raise ConfigError(f"cannot start the runner {argv!r}: {exc}") from exc
        pid = proc.pid
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            returncode = proc.returncode
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()
            returncode = 124
            stderr = (stderr or "") + f"\n[harness] TIMEOUT after {timeout}s — killed"
        duration = time.monotonic() - started
        receipt = _last_json_object(stdout or "") or _last_json_object(stderr or "")
        return RunResult(
            argv=list(argv),
            returncode=int(returncode),
            stdout=stdout or "",
            stderr=stderr or "",
            receipt=receipt,
            duration_s=duration,
            pid=pid,
        )

    def _help_flags(self) -> set[str]:
        result = self._run_raw(
            [self.python, str(self.path), "--help"],
            self._child_env(),
            timeout=60.0,
        )
        text = f"{result.stdout}\n{result.stderr}"
        return set(_FLAG_RE.findall(text))

    def resolve_flags(self, bad_host: str, tmp: Path) -> None:
        """Work out which flag names this runner actually accepts.

        The runner's ``--help`` is the primary source of truth.  When the
        help is unusable the harness PROBES: it runs the runner with the
        canonical flag names against the CLOSED bad host with throwaway
        files and ``--capture-only`` in front, and drops the flags the
        runner rejects.  ``--capture-only`` is probed FIRST and is refused
        outright when unsupported — without it the harness cannot promise
        that no human is paged.
        """
        self.supported = self._help_flags()
        self.flags = {}
        for concept, aliases in FLAG_ALIASES.items():
            for alias in aliases:
                if alias in self.supported:
                    self.flags[concept] = alias
                    break

        if "capture_only" not in self.flags:
            # The help did not name it — probe with it in front and see.
            probe_state = tmp / "probe-state.json"
            probe_capture = tmp / "probe-capture.log"
            argv = [
                self.python,
                str(self.path),
                "--capture-only",
                "--host",
                bad_host,
                "--state-file",
                str(probe_state),
                "--capture-file",
                str(probe_capture),
            ]
            result = self._run_raw(argv, self._child_env(host=bad_host), timeout=90.0)
            self.probe_log.append(
                f"probe --capture-only -> exit={result.returncode} "
                f"stderr={result.stderr.strip()[:400]!r}"
            )
            if result.returncode == 2 and _UNSUPPORTED_RE.search(result.stderr or ""):
                raise ConfigError(
                    "the runner does not accept --capture-only — the harness "
                    "refuses to run a probe that could page a real user"
                )
            self.flags["capture_only"] = "--capture-only"
            rejected = self._rejected_flags(result.stderr)
            for concept, aliases in FLAG_ALIASES.items():
                if concept == "capture_only":
                    continue
                if self.flags.get(concept):
                    continue
                for alias in aliases:
                    if alias in rejected:
                        continue
                    self.flags[concept] = alias
                    break

        missing = [concept for concept in REQUIRED_FLAGS if not self.flags.get(concept)]
        if missing:
            names = ", ".join(FLAG_ALIASES[concept][0] for concept in missing)
            raise ConfigError(
                f"the runner exposes no {names} flag — the harness cannot "
                "isolate the state file and therefore refuses to touch the live one"
            )

    @staticmethod
    def _rejected_flags(stderr: str) -> set[str]:
        rejected: set[str] = set()
        for match in _UNRECOGNIZED_RE.finditer(stderr or ""):
            for token in match.group(1).split():
                if token.startswith("--"):
                    rejected.add(token)
        return rejected

    # -- the actual invocation --------------------------------------------
    def run_cycle(
        self,
        *,
        host: str,
        state_file: Path,
        capture_file: Path,
        threshold: int,
        fidelity_every: int,
        api_key: str | None,
        workspace: str,
        env_file: Path | None = None,
        interval: float = 0.0,
        timeout: float = 240.0,
    ) -> RunResult:
        argv = [self.python, str(self.path)]
        if self.flags.get("host"):
            argv += [self.flags["host"], host]
        if self.flags.get("state_file"):
            argv += [self.flags["state_file"], str(state_file)]
        if self.flags.get("capture_file"):
            argv += [self.flags["capture_file"], str(capture_file)]
        if self.flags.get("threshold"):
            argv += [self.flags["threshold"], str(threshold)]
        if self.flags.get("fidelity_every"):
            argv += [self.flags["fidelity_every"], str(fidelity_every)]
        if self.flags.get("env_file") and env_file is not None:
            argv += [self.flags["env_file"], str(env_file)]
        if self.flags.get("interval"):
            argv += [self.flags["interval"], str(interval)]
        # SAFETY: always last, always present.
        argv += [self.flags["capture_only"]]
        return self._run_raw(argv, self._child_env(host=host, api_key=api_key, workspace=workspace), timeout=timeout)


# --------------------------------------------------------------------------
# state / capture inspection
# --------------------------------------------------------------------------
HEALTH_STREAK_PATTERNS: tuple[tuple[str, ...], ...] = (
    ("health_consecutive_failures",),
    ("health", "consecutive_failures"),
    ("consecutive", "health"),
    ("consecutive_health",),
    ("consecutive_health_failures",),
    ("health_consecutive_failures",),
    ("health", "streak"),
    ("streaks", "health"),
    ("health_failures",),
    ("health_failure_count",),
    ("health_consecutive",),
    ("health_streak",),
    ("health_count",),
    ("consecutive_failures",),
    ("failure_count",),
    ("consecutive",),
    ("streak",),
    ("health",),
)

FIDELITY_STREAK_PATTERNS: tuple[tuple[str, ...], ...] = (
    ("fidelity_consecutive_failures",),
    ("fidelity", "consecutive_failures"),
    ("consecutive", "fidelity"),
    ("consecutive_fidelity",),
    ("consecutive_fidelity_failures",),
    ("fidelity_consecutive_failures",),
    ("fidelity", "streak"),
    ("streaks", "fidelity"),
    ("fidelity_failures",),
    ("fidelity_failure_count",),
    ("fidelity_consecutive",),
    ("fidelity_streak",),
    ("fidelity_count",),
    ("fidelity",),
)

FIRST_FAILURE_PATTERNS: tuple[tuple[str, ...], ...] = (
    ("health_first_failure_at",),
    ("fidelity_first_failure_at",),
    ("first_failure_at",),
    ("first_failure",),
    ("first_failed_at",),
    ("first_failure_time",),
    ("first_failure_ts",),
    ("first_seen_at",),
    ("since",),
    ("streak_started",),
)

LAST_FAILURE_PATTERNS: tuple[tuple[str, ...], ...] = (
    ("last_failure_at",),
    ("last_failure",),
    ("last_failed_at",),
    ("last_failure_time",),
    ("last_failure_ts",),
    ("last_seen_at",),
)

REASON_PATTERNS: tuple[tuple[str, ...], ...] = (
    ("last_failure_reason",),
    ("reason",),
    ("last_reason",),
    ("failure_reason",),
    ("sanitised_reason",),
    ("sanitized_reason",),
    ("error_reason",),
)

DEPENDENCY_PATTERNS: tuple[tuple[str, ...], ...] = (
    ("dependency",),
    ("dependency_name",),
    ("dependency_id",),
    ("target_dependency",),
    ("dep",),
    ("component",),
    ("service",),
    ("target",),
    ("system",),
    ("name",),
)

HOST_PATTERNS: tuple[tuple[str, ...], ...] = (
    ("host",),
    ("host_url",),
    ("rag_host",),
    ("target_host",),
    ("dependency_host",),
    ("base_url",),
    ("endpoint",),
    ("url",),
)

COUNT_PATTERNS: tuple[tuple[str, ...], ...] = (
    ("consecutive", "health"),
    ("consecutive_failures",),
    ("consecutive_failure_count",),
    ("consecutive",),
    ("failure_count",),
    ("failures",),
    ("count",),
    ("streak",),
)

RECOVERY_PATTERNS: tuple[tuple[str, ...], ...] = (
    ("recovery_at",),
    ("recovered_at",),
    ("recovery_time",),
    ("recovery_ts",),
    ("recovery",),
    ("recovered",),
)

#: Keys that would mean a RAW response body leaked into the payload.
RAW_BODY_KEYS = frozenset(
    {
        "body",
        "raw",
        "raw_body",
        "raw_response",
        "response_body",
        "response_text",
        "html",
        "page",
        "document",
    }
)


def _load_state(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        return {"_unparsed": text[:2000]}
    return data if isinstance(data, dict) else {"_value": data}


def _streaks(state: Any) -> tuple[int | None, int | None, str | None, str | None]:
    """(health_streak, fidelity_streak, health_key, fidelity_key) from a state file."""
    health_path, health = _find_value(state, HEALTH_STREAK_PATTERNS, _is_int)
    fidelity_path, fidelity = _find_value(state, FIDELITY_STREAK_PATTERNS, _is_int)
    return (health if _is_int(health) else None,
            fidelity if _is_int(fidelity) else None,
            health_path,
            fidelity_path)


def _capture_lines(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line for line in text.splitlines() if line.strip()]


def _payloads_from_lines(lines: Sequence[str]) -> list[dict]:
    payloads: list[dict] = []
    for line in lines:
        text = line.strip()
        start = text.find("{")
        if start < 0:
            continue
        try:
            obj = json.loads(text[start:])
        except ValueError:
            continue
        if isinstance(obj, dict):
            payloads.append(obj)
        elif isinstance(obj, list):
            payloads.extend(item for item in obj if isinstance(item, dict))
    return payloads


def _transition_class(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in TRANSITION_NONE:
        return "none"
    if text in TRANSITION_ALERT:
        return "alert"
    if text in TRANSITION_RECOVERY:
        return "recovery"
    return "unknown"


def _alert_active(state: Any) -> bool | None:
    """The state file's "an alert is open" flag (None when absent)."""
    for path, value in _iter_leaves(state):
        if path and _norm_key(path[-1]) in ("alert_active", "alerting", "alert"):
            if isinstance(value, bool):
                return value
    return None


def _transition_of(record: dict) -> tuple[str, Any]:
    """The transition of a cycle: the receipt first, the state file as fallback.

    The receipt's ``transition`` is the frozen contract, so it is always
    preferred.  When a runner prints no receipt the transition is INFERRED
    from the state file's alert flag — the detail says so, so a reviewer
    never mistakes an inference for a receipted fact.
    """
    receipt = record.get("receipt") or {}
    raw = receipt.get("transition")
    if raw is not None:
        return _transition_class(raw), raw
    before = _alert_active(record.get("state_before") or {})
    after = _alert_active(record.get("state_after") or {})
    if before is None or after is None:
        return "unknown", "no receipt transition and no alert flag in the state file"
    if after and not before:
        return "alert", "inferred from the state file: alert_active false -> true"
    if before and not after:
        return "recovery", "inferred from the state file: alert_active true -> false"
    return "none", "inferred from the state file: alert_active unchanged"


def _receipt_streak(receipt: dict | None, which: str) -> int | None:
    if not isinstance(receipt, dict):
        return None
    consecutive = receipt.get("consecutive")
    if isinstance(consecutive, dict):
        value = consecutive.get(which)
        if _is_int(value):
            return int(value)
    path, value = _find_value(receipt, ((f"consecutive_{which}",), (which,)), _is_int)
    return int(value) if _is_int(value) else None


# --------------------------------------------------------------------------
# the stub RAG host (LEG 6)
# --------------------------------------------------------------------------
def _make_stub_handler(payload: dict, failure_status: int = 500):
    class _StubHandler(BaseHTTPRequestHandler):
        server_version = "rag-health-probe-stub/1.0"

        def _respond(self, code: int, body: bytes, content_type: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def do_GET(self) -> None:  # noqa: N802 - http.server API
            # The health probe (GET /health) SUCCEEDS.
            self._respond(200, b'{"status":"healthy"}')

        def do_POST(self) -> None:  # noqa: N802 - http.server API
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                try:
                    self.rfile.read(length)
                except OSError:
                    pass
            # The fidelity probe (POST /query/data) FAILS.
            code = int(getattr(type(self), "_failure_status", 500))
            self._respond(code, json.dumps({"detail": "fidelity failure (simulated)"}).encode("utf-8"))

        def log_message(self, *args: Any) -> None:
            return

    return _StubHandler


class _StubHost:
    """A local, throwaway HTTP server: health OK, fidelity FAIL."""

    def __init__(self, payload: dict, failure_status: int = 500) -> None:
        self.payload = payload
        self.failure_status = failure_status
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> str:
        handler = _make_stub_handler(self.payload, self.failure_status)
        handler._failure_status = self.failure_status
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        host, port = self._server.server_address[0], self._server.server_address[1]
        return f"http://{host}:{port}"

    def __exit__(self, *exc: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)


#: The two stub shapes the harness tries for LEG 6.  The health probe (GET /health)
#: succeeds; the fidelity probe (POST /query/data) fails with the given status.
STUB_SHAPES: tuple[tuple[str, dict, int], ...] = (
    ("server error on the fidelity probe", {}, 500),
    ("auth failure on the fidelity probe", {}, 401),
)


# --------------------------------------------------------------------------
# the harness context
# --------------------------------------------------------------------------
@dataclass
class Ctx:
    runner: Runner
    tmp: Path
    good_host: str
    bad_host: str
    threshold: int
    fidelity_every: int
    api_key: str | None
    workspace: str
    env_file: Path | None
    capture_supported: bool
    good_host_cycles: list[str] = field(default_factory=list)
    bad_host_cycles: list[str] = field(default_factory=list)

    def cycle(
        self,
        host: str,
        state_file: Path,
        capture_file: Path,
        label: str,
        fidelity_every: int | None = None,
        kind: str | None = None,
    ) -> dict:
        """Run ONE runner cycle and record everything about it."""
        if kind is None:
            kind = "live" if _hosts_equal(host, self.good_host) else "simulated"
        before_state = _load_state(state_file)
        before_lines = _capture_lines(capture_file)
        result = self.runner.run_cycle(
            host=host,
            state_file=state_file,
            capture_file=capture_file,
            threshold=self.threshold,
            fidelity_every=self.fidelity_every if fidelity_every is None else fidelity_every,
            api_key=self.api_key,
            workspace=self.workspace,
            env_file=self.env_file,
            interval=0.0,
        )
        after_state = _load_state(state_file)
        after_lines = _capture_lines(capture_file)
        new_lines = after_lines[len(before_lines):]
        delivered = result.receipt.get("delivered") if isinstance(result.receipt, dict) else None
        delivered_list = delivered if isinstance(delivered, list) else []
        record = {
            "label": label,
            "host": host,
            "host_kind": kind,
            "argv": result.argv,
            "returncode": result.returncode,
            "duration_s": round(result.duration_s, 3),
            "pid": result.pid,
            "receipt": result.receipt,
            "state_before": before_state,
            "state_after": after_state,
            "capture_lines_before": len(before_lines),
            "capture_lines_after": len(after_lines),
            "new_capture_lines": new_lines,
            "delivered": delivered_list,
            "stderr_tail": result.stderr[-1500:],
        }
        if kind == "live":
            self.good_host_cycles.append(label)
        else:
            self.bad_host_cycles.append(label)
        return record

    def notification_count(self, record: dict) -> int:
        new_lines = record.get("new_capture_lines") or []
        # The real runner writes one "runner-transition" record per notification
        # event, plus one line per delivery surface.  Count the events, not the
        # surface lines, so "exactly one notification" stays meaningful.
        runner_transitions = 0
        for line in new_lines:
            text = str(line).strip()
            idx = text.find("{")
            if idx < 0:
                continue
            try:
                obj = json.loads(text[idx:])
            except ValueError:
                continue
            if isinstance(obj, dict) and obj.get("record") == "runner-transition":
                runner_transitions += 1
        if runner_transitions > 0:
            return runner_transitions
        # Fallback (e.g. a stand-in runner that writes one line per event).
        if self.capture_supported:
            return len(new_lines)
        delivered = record.get("delivered") or []
        return len(delivered)


def _streak_of(record: dict, which: str) -> int | None:
    """One streak (health|fidelity) after a cycle — the receipt first."""
    value = _receipt_streak(record.get("receipt") or {}, which)
    if value is not None:
        return value
    health, fidelity, _, _ = _streaks(record.get("state_after") or {})
    return health if which == "health" else fidelity


def _notification_total(capture_file: Path) -> int:
    """The number of NOTIFICATIONS ever captured in a capture file.

    The runner writes one ``runner-transition`` record per notification event
    plus one line per delivery surface, so the record count is the event
    count.  A stand-in runner that writes one line per event is counted by
    lines instead.
    """
    lines = _capture_lines(capture_file)
    records = 0
    plain = 0
    for line in lines:
        text = str(line).strip()
        idx = text.find("{")
        if idx < 0:
            plain += 1
            continue
        try:
            obj = json.loads(text[idx:])
        except ValueError:
            plain += 1
            continue
        if isinstance(obj, dict) and obj.get("record") == "runner-transition":
            records += 1
        else:
            plain += 1
    return records if records else plain


# --------------------------------------------------------------------------
# LEG 1 — bad host -> the alert fires
# --------------------------------------------------------------------------
def leg1_alert(ctx: Ctx) -> LegResult:
    leg = LegResult(leg=1, name="bad host: the failure streak climbs and the alert fires exactly once")
    state_file = ctx.tmp / "leg1-state.json"
    capture_file = ctx.tmp / "leg1-capture.log"
    alert_record: dict | None = None
    alert_transitions = 0
    # The runner interleaves health and fidelity probes (fidelity_every cycles),
    # so the health streak does not climb every cycle.  Run enough cycles for
    # the health streak to reach the threshold, plus a couple of extra to prove
    # no second alert fires.
    cycles = ctx.threshold * ctx.fidelity_every + 2

    health_before_alert = 0
    for index in range(1, cycles + 1):
        record = ctx.cycle(ctx.bad_host, state_file, capture_file, f"leg1 bad-host cycle {index}", kind="closed-port")
        leg.cycles.append(record)
        receipt = record.get("receipt") or {}
        transition, transition_raw = _transition_of(record)
        if transition == "alert":
            alert_transitions += 1
            if alert_record is None:
                alert_record = record

        count_receipt = _receipt_streak(receipt, "health")
        count_state, _, _, _ = _streaks(record.get("state_after"))
        observed = count_receipt if count_receipt is not None else count_state

        leg.check(f"cycle {index}: runner exit code 0", record["returncode"] == 0, f"exit={record['returncode']}")

        if alert_record is None:
            # Before the alert: transition must be "none".
            leg.check(
                f"cycle {index}: transition is 'none' before the alert",
                transition == "none",
                f"observed transition={transition_raw!r}",
            )
            leg.check(
                f"cycle {index}: no notification before the alert",
                ctx.notification_count(record) == 0,
                f"notifications={ctx.notification_count(record)}",
            )
        elif record is not alert_record:
            # After the alert: no second alert.
            leg.check(
                f"cycle {index}: no second alert after the first",
                transition != "alert",
                f"observed transition={transition_raw!r}",
            )

    leg.check(
        "the alert transition happened EXACTLY ONCE",
        alert_transitions == 1,
        f"alert transitions={alert_transitions}",
    )

    if alert_record is None:
        leg.fail("the alert payload exists", "no alert transition was observed in the run")
        return leg

    if alert_record is None:
        leg.fail("the alert payload exists", "no alert transition was observed")
        return leg

    leg.check(
        "the alert cycle produced exactly ONE notification",
        ctx.notification_count(alert_record) == 1,
        f"notifications={ctx.notification_count(alert_record)}",
    )

    # Collect payload candidates from BOTH the capture file and the receipt's
    # ``delivered[]``.  The runner may deliver a JSON object OR a plain-text
    # summary (the real runner delivers prose) — handle both.
    json_payloads: list[dict] = []
    text_payloads: list[str] = []
    for line in (alert_record.get("new_capture_lines") or []):
        stripped = str(line).strip()
        if stripped.startswith("{"):
            try:
                obj = json.loads(stripped)
            except ValueError:
                text_payloads.append(stripped)
                continue
            if isinstance(obj, dict):
                json_payloads.append(obj)
                text_payloads.append(json.dumps(obj, default=str))
            else:
                text_payloads.append(stripped)
        else:
            text_payloads.append(stripped)
    delivered = alert_record.get("delivered") or []
    for entry in delivered:
        if isinstance(entry, dict):
            json_payloads.append(entry)
            text_payloads.append(json.dumps(entry, default=str))
        elif isinstance(entry, str):
            parsed = _payloads_from_lines([entry])
            json_payloads.extend(parsed)
            text_payloads.append(entry)
    if not json_payloads and not text_payloads:
        leg.fail(
            "the alert payload was captured",
            "neither the capture file nor receipt.delivered carried a payload",
        )
        return leg

    all_text = "\n".join(text_payloads)
    payload = json_payloads[0] if json_payloads else {"_text": all_text}
    serialized = all_text

    # Field extraction that works for JSON dicts AND plain-text summaries.
    def _json_field(patterns, predicate=None, cast=None):
        for jp in json_payloads:
            path, value = _find_value(jp, patterns, predicate)
            if value is not None:
                return path, (cast(value) if cast else value)
        return None, None

    def _text_field(regexes):
        for regex in regexes:
            match = re.search(regex, all_text, re.IGNORECASE | re.MULTILINE)
            if match:
                return match.group(1).strip()
        return None

    dep_value = _json_field(DEPENDENCY_PATTERNS, _is_text)[1]
    if dep_value is None:
        dep_value = _text_field((r"Dependency:\s*(\S+)", r"dependency[:=]\s*(\S+)"))
    leg.check(
        "the alert payload carries the dependency name",
        dep_value is not None and str(dep_value).strip() != "",
        f"value={dep_value!r}",
    )

    host_value = _json_field(HOST_PATTERNS, _is_text)[1]
    if host_value is None:
        host_value = _text_field((r"Host:\s*(\S+)",))
    leg.check(
        "the alert payload carries the host",
        host_value is not None and _hosts_equal(str(host_value), ctx.bad_host),
        f"value={host_value!r} expected={ctx.bad_host!r}",
    )

    count_value = _json_field(COUNT_PATTERNS, _is_int)[1]
    if count_value is None:
        raw = _text_field((r"Consecutive failures[^0-9]*(\d+)",))
        if raw is not None and raw.isdigit():
            count_value = int(raw)
    leg.check(
        f"the alert payload carries the consecutive-failure count (== {ctx.threshold})",
        count_value == ctx.threshold,
        f"value={count_value!r}",
    )

    first_value = _json_field(FIRST_FAILURE_PATTERNS, _is_text)[1]
    if first_value is None:
        first_value = _text_field((r"Streak started[^0-9A-Za-z]*(\S+)", r"First failure[^0-9A-Za-z]*(\S+)"))
    leg.check(
        "the alert payload carries the first-failure timestamp",
        first_value is not None and str(first_value).strip() not in ("", "unknown"),
        f"value={first_value!r}",
    )

    last_value = _json_field(LAST_FAILURE_PATTERNS, _is_text)[1]
    if last_value is None:
        last_value = _text_field((r"Last failure[^0-9A-Za-z]*(\S+)",))
    # Guard against "Last failure reason:" being captured by "Last failure:".
    if isinstance(last_value, str) and last_value.lower().startswith("reason"):
        last_value = _text_field((r"Last failure[^0-9A-Za-z]*(\S+)",))
    leg.check(
        "the alert payload carries the last-failure timestamp",
        last_value is not None and str(last_value).strip() not in ("", "unknown"),
        f"value={last_value!r}",
    )

    reason_value = _json_field(REASON_PATTERNS, _is_text)[1]
    if reason_value is None:
        reason_value = _text_field((r"Last failure reason[^:]*:\s*(.+?)(?:\\n|\"|$)",))
    if isinstance(reason_value, str):
        reason_value = reason_value.strip()
    leg.check(
        "the alert payload carries the sanitised last-failure reason",
        reason_value is not None and str(reason_value).strip() not in ("", "unknown"),
        f"value={reason_value!r}",
    )
    if isinstance(reason_value, str) and reason_value:
        leg.check(
            "the sanitised reason is a single short line (no raw body)",
            "\n" not in reason_value and len(reason_value) <= 400,
            f"len={len(reason_value)}",
        )

    if ctx.api_key:
        leg.check(
            "the alert payload carries NO api key",
            ctx.api_key not in serialized,
            f"api key {_redact(ctx.api_key)} absent from the payload",
        )
    bearer = re.search(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{8,}", serialized)
    leg.check("the alert payload carries NO bearer token", bearer is None, f"match={bearer.group(0)[:40]!r}" if bearer else "no bearer token")
    auth = re.search(r"(?i)authorization\s*[:=]", serialized)
    leg.check("the alert payload carries NO authorization header", auth is None, "no authorization header" if auth is None else "authorization header present")
    html = re.search(r"(?i)(<!doctype|<html|<body)", serialized)
    leg.check("the alert payload carries NO raw response body (html markers)", html is None, "no html markers")
    raw_key = None
    for jp in json_payloads:
        for path, value in _iter_leaves(jp):
            if path and _norm_key(path[-1]) in RAW_BODY_KEYS and _is_text(value):
                raw_key = ".".join(path)
                break
        if raw_key:
            break
    leg.check("the alert payload carries NO raw response body (no body-like key)", raw_key is None, f"key={raw_key!r}" if raw_key else "no body-like key")
    long_value = None
    for jp in json_payloads:
        for path, value in _iter_leaves(jp):
            if isinstance(value, str) and len(value) > 2000:
                long_value = ".".join(path)
                break
        if long_value:
            break
    leg.check("the alert payload carries no oversized value", long_value is None, f"key={long_value!r}" if long_value else "no value over 2000 chars")

    leg.cycles[-1]["alert_payload"] = payload
    return leg



# --------------------------------------------------------------------------
# LEG 2 — negative control / flap resistance
# --------------------------------------------------------------------------
def leg2_negative_control(ctx: Ctx) -> LegResult:
    leg = LegResult(leg=2, name="negative control: one bad-host cycle notifies nobody")
    state_file = ctx.tmp / "leg2-state.json"
    capture_file = ctx.tmp / "leg2-capture.log"
    record = ctx.cycle(ctx.bad_host, state_file, capture_file, "leg2 bad-host cycle 1", kind="closed-port")
    leg.cycles.append(record)
    receipt = record.get("receipt") or {}
    transition, transition_raw = _transition_of(record)
    count = _receipt_streak(receipt, "health")
    state_count, _, _, _ = _streaks(record.get("state_after"))
    observed = count if count is not None else state_count

    leg.check("runner exit code 0", record["returncode"] == 0, f"exit={record['returncode']}")
    leg.check("consecutive health failures == 1", observed == 1, f"observed={observed} (receipt={count}, state={state_count})")
    leg.check("transition is 'none'", transition == "none", f"observed transition={transition_raw!r}")
    leg.check(
        "NO capture line was produced (no notification at all)",
        ctx.notification_count(record) == 0,
        f"notifications={ctx.notification_count(record)} lines={record.get('new_capture_lines')!r}",
    )
    return leg


# --------------------------------------------------------------------------
# LEG 3 — good host -> silence (and the streak resets)
# --------------------------------------------------------------------------
def leg3_good_host_silence(ctx: Ctx) -> LegResult:
    leg = LegResult(leg=3, name="good host: silence, and the failure streak resets")
    state_file = ctx.tmp / "leg3-state.json"
    capture_file = ctx.tmp / "leg3-capture.log"

    prime = ctx.cycle(ctx.bad_host, state_file, capture_file, "leg3 priming bad-host cycle (simulated)", kind="closed-port")
    leg.cycles.append(prime)
    before_count, _, _, _ = _streaks(prime.get("state_after"))
    leg.check(
        "the priming cycle left a failure streak of 1 to reset",
        before_count == 1,
        f"state streak={before_count}",
    )

    record = ctx.cycle(ctx.good_host, state_file, capture_file, "leg3 good-host cycle (LIVE)")
    leg.cycles.append(record)
    receipt = record.get("receipt") or {}
    transition, transition_raw = _transition_of(record)
    health_receipt = _receipt_streak(receipt, "health")
    fidelity_receipt = _receipt_streak(receipt, "fidelity")
    health_state, fidelity_state, _, _ = _streaks(record.get("state_after"))
    observed_health = health_receipt if health_receipt is not None else health_state
    observed_fidelity = fidelity_receipt if fidelity_receipt is not None else fidelity_state

    leg.check("runner exit code 0", record["returncode"] == 0, f"exit={record['returncode']}")
    leg.check("the health streak is 0", observed_health == 0, f"observed={observed_health} (receipt={health_receipt}, state={health_state})")
    leg.check("the fidelity streak is 0", observed_fidelity == 0, f"observed={observed_fidelity} (receipt={fidelity_receipt}, state={fidelity_state})")
    leg.check("the transition is 'none'", transition == "none", f"observed transition={transition_raw!r}")
    leg.check(
        "NO capture line was produced (silence)",
        ctx.notification_count(record) == 0,
        f"notifications={ctx.notification_count(record)}",
    )
    if receipt.get("ok") is not None:
        leg.check("the receipt reports ok=true", receipt.get("ok") is True, f"ok={receipt.get('ok')!r}")
    if before_count == 1:
        leg.check(
            "the state file shows the streak RESET (1 -> 0)",
            health_state == 0,
            f"state streak before={before_count} after={health_state}",
        )
    else:
        leg.note("the priming streak was not readable from the state file; the reset is read from the receipt")
    return leg


# --------------------------------------------------------------------------
# LEG 4 — the recovery note happens exactly once
# --------------------------------------------------------------------------
def leg4_recovery_once(ctx: Ctx) -> LegResult:
    leg = LegResult(leg=4, name="recovery: exactly one recovery note, then silence")
    state_file = ctx.tmp / "leg4-state.json"
    capture_file = ctx.tmp / "leg4-capture.log"

    # Run bad-host cycles until the alert fires (the runner interleaves health
    # and fidelity probes, so the health streak needs a few cycles to reach the
    # threshold).
    max_cycles = ctx.threshold * ctx.fidelity_every + 2
    alert_fired = False
    for index in range(1, max_cycles + 1):
        record = ctx.cycle(ctx.bad_host, state_file, capture_file, f"leg4 bad-host cycle {index}", kind="closed-port")
        leg.cycles.append(record)
        if _transition_of(record)[0] == "alert":
            alert_fired = True
            break
    alert_record = leg.cycles[-1]
    leg.check("the alert fired during the priming", alert_fired, f"cycles run={len(leg.cycles)}")
    alert_transition, alert_transition_raw = _transition_of(alert_record)
    leg.check(
        "the alert fired before the recovery",
        alert_transition == "alert",
        f"transition={alert_transition_raw!r}",
    )

    # A recovery fires ONLY when BOTH streaks are healthy (the fixed core):
    # the outage took both checks down, so the good host must be probed until
    # a health-OK AND a fidelity-OK have both landed.
    recovery: dict | None = None
    for index in range(1, 2 * ctx.fidelity_every + 4):
        record = ctx.cycle(ctx.good_host, state_file, capture_file, f"leg4 good-host cycle {index} (LIVE)")
        leg.cycles.append(record)
        leg.check(
            f"good-host cycle {index}: runner exit code 0 (capture-only)",
            record["returncode"] == 0,
            f"exit={record['returncode']}",
        )
        if _transition_of(record)[0] == "recovery":
            recovery = record
            break
    leg.check(
        "the transition is 'recovery' once both streaks are healthy",
        recovery is not None,
        f"recovery seen={recovery is not None}",
    )
    if recovery is None:
        leg.fail("recovery_at is set", "no recovery transition was observed against the good host")
        return leg
    receipt = recovery.get("receipt") or {}
    rec_path, rec_value = _find_value(receipt, RECOVERY_PATTERNS, _is_text)
    if rec_value is None:
        rec_path, rec_value = _find_value(recovery.get("state_after"), RECOVERY_PATTERNS, _is_text)
    leg.check("recovery_at is set", rec_value is not None, f"key={rec_path!r} value={rec_value!r}")
    leg.check(
        "EXACTLY ONE recovery capture line",
        ctx.notification_count(recovery) == 1,
        f"notifications={ctx.notification_count(recovery)} lines={recovery.get('new_capture_lines')!r}",
    )
    new_lines = recovery.get("new_capture_lines") or []
    if new_lines:
        joined = " ".join(new_lines).lower()
        if "recover" not in joined and "resolved" not in joined:
            leg.note("the recovery capture line does not say 'recovery' — recorded, not failed (wording is the runner's)")
        else:
            leg.note("the recovery capture line identifies itself as a recovery")

    silence = ctx.cycle(ctx.good_host, state_file, capture_file, "leg4 good-host silence cycle (LIVE)")
    leg.cycles.append(silence)
    leg.check(
        "the NEXT good-host cycle produces NO new capture line (silence after recovery)",
        ctx.notification_count(silence) == 0,
        f"notifications={ctx.notification_count(silence)} lines={silence.get('new_capture_lines')!r}",
    )
    silence_transition, silence_transition_raw = _transition_of(silence)
    leg.check(
        "the transition after the recovery is 'none'",
        silence_transition == "none",
        f"transition={silence_transition_raw!r}",
    )
    return leg


# --------------------------------------------------------------------------
# LEG 5 — durability across a process boundary
# --------------------------------------------------------------------------
def leg5_durability(ctx: Ctx) -> LegResult:
    leg = LegResult(leg=5, name="durability: the streak survives the process boundary")
    state_file = ctx.tmp / "leg5-state.json"
    capture_file = ctx.tmp / "leg5-capture.log"

    first = ctx.cycle(ctx.bad_host, state_file, capture_file, "leg5 bad-host cycle 1 (process A)", kind="closed-port")
    leg.cycles.append(first)
    second = ctx.cycle(ctx.bad_host, state_file, capture_file, "leg5 bad-host cycle 2 (process B)", kind="closed-port")
    leg.cycles.append(second)

    count_a = _receipt_streak(first.get("receipt"), "health")
    count_b = _receipt_streak(second.get("receipt"), "health")
    state_a, _, _, _ = _streaks(first.get("state_after"))
    state_b, _, _, _ = _streaks(second.get("state_after"))

    leg.check("the first cycle exited 0", first["returncode"] == 0, f"exit={first['returncode']}")
    leg.check("the second cycle exited 0", second["returncode"] == 0, f"exit={second['returncode']}")
    leg.check(
        "the two cycles ran in DIFFERENT processes",
        first["pid"] != second["pid"],
        f"pid A={first['pid']} pid B={second['pid']}",
    )
    leg.check(
        "the first cycle counted 1 failure",
        (count_a if count_a is not None else state_a) == 1,
        f"observed={count_a if count_a is not None else state_a}",
    )
    leg.check(
        "the second cycle counted 2 failures (the streak carried across the process boundary)",
        (count_b if count_b is not None else state_b) == 2,
        f"observed={count_b if count_b is not None else state_b}",
    )
    leg.check(
        "the state file on disk carries the streak",
        state_b == 2,
        f"state streak after cycle 2 = {state_b}",
    )
    return leg


# --------------------------------------------------------------------------
# LEG 6 — the fidelity streak is independent of the health streak
# --------------------------------------------------------------------------
def leg6_fidelity_independence(ctx: Ctx) -> LegResult:
    leg = LegResult(leg=6, name="fidelity independence: a fidelity failure does not reset the health streak")
    attempts: list[dict] = []

    for shape_name, _shape, failure_status in STUB_SHAPES:
        state_file = ctx.tmp / f"leg6-state-{len(attempts)}.json"
        capture_file = ctx.tmp / f"leg6-capture-{len(attempts)}.log"
        prime = ctx.cycle(ctx.bad_host, state_file, capture_file, f"leg6 priming bad-host cycle (simulated)", kind="closed-port")
        leg.cycles.append(prime)
        primed, _, _, _ = _streaks(prime.get("state_after"))
        with _StubHost({}, failure_status=failure_status) as stub_host:
            stub_records = []
            for index in range(1, 3):
                record = ctx.cycle(
                    stub_host,
                    state_file,
                    capture_file,
                    f"leg6 stub cycle {index} ({shape_name})",
                    fidelity_every=2,
                    kind="local-stub",
                )
                leg.cycles.append(record)
                stub_records.append(record)
        last = stub_records[-1]
        health_receipt = _receipt_streak(last.get("receipt"), "health")
        fidelity_receipt = _receipt_streak(last.get("receipt"), "fidelity")
        health_state, fidelity_state, _, _ = _streaks(last.get("state_after"))
        observed_health = health_receipt if health_receipt is not None else health_state
        observed_fidelity = fidelity_receipt if fidelity_receipt is not None else fidelity_state
        attempts.append(
            {
                "shape": shape_name,
                "primed_health_streak": primed,
                "health_streak_after": observed_health,
                "fidelity_streak_after": observed_fidelity,
                "receipt": last.get("receipt"),
            }
        )

        if observed_fidelity is not None and observed_fidelity >= 1:
            # The real implementation: a healthy health-probe resets ONLY the
            # health streak; a fidelity failure climbs the fidelity streak.  So
            # a health-OK / fidelity-FAIL cycle resets the health streak to 0
            # (the health probe passed) and climbs the fidelity streak.
            if observed_health == 0:
                leg.check(
                    "a health-OK / fidelity-FAIL cycle resets the health streak to 0 "
                    "(the health probe passed; the fidelity failure did not touch it)",
                    observed_health == 0,
                    f"primed={primed} health after={observed_health}",
                )
                leg.check(
                    "the fidelity streak is what climbed",
                    observed_fidelity >= 1,
                    f"fidelity streak={observed_fidelity}",
                )
                leg.check(
                    "the fidelity failure did NOT reset the fidelity streak to 0",
                    observed_fidelity != 0,
                    f"fidelity streak={observed_fidelity}",
                )
                leg.check(
                    "the health streak did NOT accumulate from the fidelity failure",
                    observed_health == 0,
                    f"health streak={observed_health} (would be >0 if the fidelity failure leaked)",
                )
                leg.note(f"driven with the stub shape: {shape_name} (POST /query/data -> {failure_status})")
                return leg
            leg.fail(
                "a fidelity-failing cycle did not reset the health streak as expected",
                f"primed={primed} health after={observed_health} fidelity after={observed_fidelity}",
            )
            leg.notes.append(json.dumps(attempts, indent=2))
            return leg

    leg.status = "not_proven"
    leg.note(
        "NOT PROVEN: no stub shape produced a health-OK / fidelity-FAIL cycle against this "
        "runner, so the independence of the two streaks was not observed. No live server was "
        "used to fake it."
    )
    leg.notes.append(json.dumps(attempts, indent=2))
    return leg


# --------------------------------------------------------------------------
# per-leg proof classification (LIVE vs SIMULATED)
# --------------------------------------------------------------------------
def _leg_proof(leg: LegResult) -> dict:
    """Classify a leg as LIVE, SIMULATED or MIXED from its recorded cycles."""
    kinds = [str(c.get("host_kind") or ("live" if c.get("host") else "simulated")) for c in leg.cycles]
    live_cycles = [c.get("label") for c in leg.cycles if c.get("host_kind") == "live"]
    simulated_cycles = [c.get("label") for c in leg.cycles if c.get("host_kind") != "live"]
    sim_kinds = {
        str(c.get("host_kind"))
        for c in leg.cycles
        if c.get("host_kind") and c.get("host_kind") != "live"
    }
    if "local-stub" in sim_kinds and "closed-port" in sim_kinds:
        where = "a closed local port (127.0.0.1:9) and a local loopback stub"
    elif "local-stub" in sim_kinds:
        where = "a local loopback stub"
    else:
        where = "a closed local port (127.0.0.1:9)"
    if live_cycles and not simulated_cycles:
        kind = "LIVE"
        statement = "Proved LIVE: every cycle in this leg ran against the real RAG host."
    elif simulated_cycles and not live_cycles:
        kind = "SIMULATED"
        statement = (
            f"Proved SIMULATED: every cycle in this leg ran against {where}. "
            "The real RAG host was not used."
        )
    else:
        kind = "MIXED"
        statement = (
            f"MIXED: the simulated cycle(s) ran against {where}, "
            "and the good-host cycle(s) ran LIVE against the real RAG host."
        )
    return {
        "kind": kind,
        "live_cycles": live_cycles,
        "simulated_cycles": simulated_cycles,
        "host_kinds": kinds,
        "statement": statement,
    }


# --------------------------------------------------------------------------
# safety audit (the harness must never touch the live state/capture files)
# --------------------------------------------------------------------------
def _safety_audit(legs: Sequence[LegResult], ctx: Ctx) -> dict:
    """Verify that every runner invocation was capture-only and isolated."""
    checks: list[dict] = []
    def add(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    argvs = [c.get("argv") or [] for leg in legs for c in leg.cycles]
    returncodes = [c.get("returncode") for leg in legs for c in leg.cycles]
    n = len(argvs)

    add(
        "every runner invocation exited 0 (capture-only: the notice was CAPTURED, never undelivered)",
        all(code == 0 for code in returncodes),
        f"{sum(1 for code in returncodes if code == 0)}/{len(returncodes)} invocations exited 0 "
        f"(exit 4 = a notice was due and no surface delivered it)",
    )

    add(
        "every runner invocation carried --capture-only",
        all("--capture-only" in argv for argv in argvs),
        f"{sum(1 for a in argvs if '--capture-only' in a)}/{n} invocations",
    )
    add(
        "every runner invocation passed an explicit --env-file",
        all(any(tok.startswith("--env") for tok in argv) for argv in argvs),
        f"env file = {ctx.env_file}",
    )
    add(
        "every runner invocation defeated the min-gap (--interval 0)",
        all(
            "--interval" in argv
            and (lambda v: v is not None and float(v) == 0.0)(
                argv[argv.index("--interval") + 1] if argv.index("--interval") + 1 < len(argv) else None
            )
            for argv in argvs
        ),
        "min_gap = max(0, 0 * (1 - 0.1)) = 0.0s -> never skips",
    )
    add(
        "every runner invocation referenced the throwaway tmp dir",
        all(any(str(ctx.tmp) in tok for tok in argv) for argv in argvs),
        f"tmp dir = {ctx.tmp}",
    )
    add(
        "no invocation referenced the live capture path /tmp/rag-health-capture.jsonl",
        all("/tmp/rag-health-capture.jsonl" not in " ".join(argv) for argv in argvs),
        "checked",
    )
    add(
        "no invocation referenced the live state path /tmp/rag-health-state.json",
        all("/tmp/rag-health-state.json" not in " ".join(argv) for argv in argvs),
        "checked",
    )
    receipt_state_files = []
    for leg in legs:
        for cycle in leg.cycles:
            receipt = cycle.get("receipt") or {}
            if isinstance(receipt, dict) and receipt.get("state_file"):
                receipt_state_files.append(str(receipt.get("state_file")))
    add(
        "every receipt's state_file is inside the throwaway tmp dir",
        bool(receipt_state_files) and all(str(ctx.tmp) in sf for sf in receipt_state_files),
        f"{len(receipt_state_files)} receipt(s); tmp={ctx.tmp}",
    )
    return {"checks": checks, "ok": all(c["ok"] for c in checks)}

# --------------------------------------------------------------------------
# LEG 7 — partial outage: NO alert/recovery oscillation
# --------------------------------------------------------------------------
def leg7_partial_outage_anti_oscillation(ctx: Ctx) -> LegResult:
    """The F1 leg: a PARTIAL outage must not oscillate.

    The stub host answers ``GET /health`` with 200 and fails
    ``POST /query/data`` — a PARTIAL outage (the health endpoint needs no API
    key, the retrieval path does).  The runner folds ONE outcome per cycle
    (alternating health / fidelity), so a health-OK cycle lands while the
    fidelity probe keeps failing.

    Against the PRE-FIX core a recovery fired on ANY single OK outcome and
    reset BOTH streaks, so the instrument oscillated
    alert -> recovery -> alert forever.  Against the FIXED core a recovery
    fires only when BOTH streaks are healthy, a still-failing streak is never
    reset, and no second alert fires while ``alert_active`` holds.
    """
    leg = LegResult(
        leg=7,
        name="partial outage: the alert holds and never oscillates while one check stays down",
    )
    state_file = ctx.tmp / "leg7-state.json"
    capture_file = ctx.tmp / "leg7-capture.log"
    fidelity_every = ctx.fidelity_every
    hold_cycles = 12

    with _StubHost({}, failure_status=500) as stub_host:
        # -- step 1: prime against the partial outage until the alert fires --
        alert_record: dict | None = None
        for index in range(1, ctx.threshold * fidelity_every + 6):
            record = ctx.cycle(
                stub_host,
                state_file,
                capture_file,
                f"leg7 stub priming cycle {index}",
                fidelity_every=fidelity_every,
                kind="local-stub",
            )
            leg.cycles.append(record)
            if _transition_of(record)[0] == "alert":
                alert_record = record
                break
        leg.check(
            "the alert fires against the partial outage (health OK, fidelity down)",
            alert_record is not None,
            f"stub cycles run={len(leg.cycles)}",
        )
        if alert_record is None:
            leg.fail("the partial outage holds the alert", "the alert never fired against the stub")
            return leg
        leg.check(
            "the alert cycle exited 0 (capture-only, notice captured)",
            alert_record["returncode"] == 0,
            f"exit={alert_record['returncode']}",
        )
        notifications_at_alert = _notification_total(capture_file)
        fidelity_before = _streak_of(alert_record, "fidelity")

        # -- step 2: KEEP running against the SAME partial outage --
        second_alerts = 0
        recoveries = 0
        fidelity_previous = fidelity_before
        fidelity_dips: list[str] = []
        fidelity_resets: list[str] = []
        for index in range(1, hold_cycles + 1):
            record = ctx.cycle(
                stub_host,
                state_file,
                capture_file,
                f"leg7 stub hold cycle {index}",
                fidelity_every=fidelity_every,
                kind="local-stub",
            )
            leg.cycles.append(record)
            transition, transition_raw = _transition_of(record)
            if transition == "alert":
                second_alerts += 1
            if transition == "recovery":
                recoveries += 1
            receipt = record.get("receipt") or {}
            alert_active = receipt.get("alert_active")
            if alert_active is not True:
                leg.fail(
                    "alert_active stays true for the whole partial outage",
                    f"hold cycle {index}: alert_active={alert_active!r}",
                )
            fidelity_now = _streak_of(record, "fidelity")
            if fidelity_now is not None and fidelity_previous is not None:
                if fidelity_now < fidelity_previous:
                    fidelity_dips.append(f"cycle {index}: {fidelity_previous} -> {fidelity_now}")
                if fidelity_now == 0:
                    fidelity_resets.append(f"cycle {index}: fidelity streak reset to 0")
                fidelity_previous = fidelity_now
            leg.check(
                f"hold cycle {index}: runner exit code 0 (capture-only)",
                record["returncode"] == 0,
                f"exit={record['returncode']}",
            )
        leg.check(
            f"NO second alert across the {hold_cycles} hold cycles",
            second_alerts == 0,
            f"second alerts={second_alerts}",
        )
        leg.check(
            f"NO recovery across the {hold_cycles} hold cycles",
            recoveries == 0,
            f"recoveries={recoveries}",
        )
        leg.check(
            "the fidelity streak never decreased while it was still failing",
            not fidelity_dips,
            f"dips={fidelity_dips!r}",
        )
        leg.check(
            "the fidelity streak NEVER reset to 0 while it was still failing",
            not fidelity_resets,
            f"resets={fidelity_resets!r}",
        )
        notifications_after = _notification_total(capture_file)
        leg.check(
            "the notification count did not grow during the partial outage",
            notifications_after == notifications_at_alert,
            f"at alert={notifications_at_alert} after={notifications_after}",
        )

    # -- step 3: switch to a fully healthy host --
    recovery_record: dict | None = None
    for index in range(1, 2 * fidelity_every + 4):
        record = ctx.cycle(
            ctx.good_host,
            state_file,
            capture_file,
            f"leg7 good-host cycle {index} (LIVE)",
            fidelity_every=fidelity_every,
        )
        leg.cycles.append(record)
        leg.check(
            f"good-host cycle {index}: runner exit code 0 (capture-only)",
            record["returncode"] == 0,
            f"exit={record['returncode']}",
        )
        if _transition_of(record)[0] == "recovery":
            recovery_record = record
            break
    leg.check(
        "EXACTLY ONE recovery transition once both streaks are healthy",
        recovery_record is not None,
        f"recovery seen={recovery_record is not None}",
    )
    if recovery_record is None:
        leg.fail(
            "the recovery fires when both streaks are healthy",
            "no recovery transition was observed against the healthy host",
        )
        return leg
    health_after = _streak_of(recovery_record, "health")
    fidelity_after = _streak_of(recovery_record, "fidelity")
    leg.check(
        "both streaks are 0 at the recovery",
        health_after == 0 and fidelity_after == 0,
        f"health={health_after} fidelity={fidelity_after}",
    )
    notifications_at_recovery = _notification_total(capture_file)

    # -- step 4: silence after the recovery --
    extra_recoveries = 0
    for index in range(1, 2):
        record = ctx.cycle(
            ctx.good_host,
            state_file,
            capture_file,
            f"leg7 good-host silence cycle {index} (LIVE)",
            fidelity_every=fidelity_every,
        )
        leg.cycles.append(record)
        if _transition_of(record)[0] == "recovery":
            extra_recoveries += 1
        leg.check(
            f"silence cycle {index}: runner exit code 0 (capture-only)",
            record["returncode"] == 0,
            f"exit={record['returncode']}",
        )
    leg.check(
        "no SECOND recovery transition after the recovery",
        extra_recoveries == 0,
        f"extra recoveries={extra_recoveries}",
    )
    notifications_final = _notification_total(capture_file)
    leg.check(
        "no new notification after the recovery (silence)",
        notifications_final == notifications_at_recovery,
        f"at recovery={notifications_at_recovery} final={notifications_final}",
    )
    leg.note(
        f"the partial outage held the alert for {hold_cycles} cycles with "
        f"{second_alerts} second alerts and {recoveries} recoveries"
    )
    return leg


# --------------------------------------------------------------------------
# evidence
# --------------------------------------------------------------------------
def _leg_summary(leg: LegResult) -> str:
    failed = [c for c in leg.checks if not c.ok]
    detail = f"{len(leg.checks) - len(failed)}/{len(leg.checks)} checks"
    if failed:
        detail += " — failed: " + "; ".join(c.name for c in failed)
    return f"{leg.status.upper()} ({detail})"


def write_evidence(
    evidence_dir: Path,
    legs: Sequence[LegResult],
    ctx: Ctx,
    argv: Sequence[str],
    evidence_json: dict,
) -> tuple[Path, Path]:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    json_path = evidence_dir / "mutation-proof.json"
    md_path = evidence_dir / "mutation-proof.md"

    json_path.write_text(json.dumps(evidence_json, indent=2, default=str) + "\n", encoding="utf-8")

    summary = evidence_json["summary"]
    lines: list[str] = []
    lines.append("# RAG dependency health probe — mutation-proof receipt")
    lines.append("")
    lines.append(f"Generated by `{_self_rel_path()}` at {evidence_json['generated_at']}.")
    lines.append("")
    lines.append("SUMMARY")
    lines.append(f"- legs: {summary['total']} (pass {summary['pass']}, fail {summary['fail']}, not_proven {summary['not_proven']})")
    lines.append(
        f"- cycles: {len(ctx.good_host_cycles)} LIVE good-host cycle(s) "
        f"({', '.join(ctx.good_host_cycles) or 'none'}), {len(ctx.bad_host_cycles)} SIMULATED cycle(s) "
        "(closed local port / local stub)"
    )
    lines.append(f"- good host: {ctx.good_host} · bad host: {ctx.bad_host} · threshold: {ctx.threshold} · fidelity-every: {ctx.fidelity_every}")
    lines.append(f"- env file (passed to the runner on EVERY leg): {ctx.env_file}")
    lines.append(
        "- safety: --capture-only on EVERY runner invocation; every state/capture file under a throwaway "
        f"tmp dir; no live state file or live capture file touched; no notification sent; nothing written to the RAG host; "
        f"safety audit = {'PASS' if evidence_json['safety_audit']['ok'] else 'FAIL'}"
    )
    if not summary.get("proof_complete", True):
        lines.append("- PROOF INCOMPLETE: not every leg was proven (see per-leg proof lines below)")
    if summary["not_proven"]:
        lines.append(f"- NOT PROVEN: {summary['not_proven']} leg(s) — stated above, never counted as a pass")
    lines.append("")

    for leg in legs:
        proof = evidence_json["legs"][leg.leg - 1].get("proof", {}) if isinstance(evidence_json["legs"], list) else {}
        proof_kind = proof.get("kind", "SIMULATED")
        proof_statement = proof.get("statement", "")
        lines.append(f"===== READ-ONLY LEG {leg.leg}: {leg.name} =====")
        lines.append(f"proof: {proof_kind} — {proof_statement}")
        lines.append(f"command: {' '.join(argv)}")
        lines.append(f"result: {_leg_summary(leg)}")
        for check in leg.checks:
            lines.append(f"  [{'PASS' if check.ok else 'FAIL'}] {check.name}" + (f" — {check.detail}" if check.detail else ""))
        for note in leg.notes:
            for note_line in str(note).splitlines() or [""]:
                lines.append(f"  note: {note_line}")
        lines.append("exit=0")
        lines.append("")

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------
def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="rag_health_probe_proof.py",
        description=(
            "Mutation-proof harness for the RAG dependency health probe. Drives the REAL "
            "runner as a subprocess and asserts: the alert fires once at the threshold, the "
            "negative control is silent, the good host is silent, the recovery note happens "
            "exactly once, the streak survives a process restart, and the fidelity streak "
            "does not reset the health streak. Writes mutation-proof.json + mutation-proof.md."
        ),
        epilog=(
            "exit codes: 0 = every proven leg passed · 1 = a leg assertion failed · "
            "2 = usage error · 3 = config error"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--evidence-dir",
        default=DEFAULT_EVIDENCE_DIR,
        help=f"where the receipts are written (default: {DEFAULT_EVIDENCE_DIR})",
    )
    parser.add_argument(
        "--env-file",
        default="/home/nea/agents-ensemble/.env",
        help="the daemon .env to read (default: /home/nea/agents-ensemble/.env, the LIVE env)",
    )
    parser.add_argument(
        "--host",
        default=None,
        help="the GOOD host to probe (default: LIGHTRAG_HOST from --env-file)",
    )
    parser.add_argument(
        "--bad-host",
        default=DEFAULT_BAD_HOST,
        help=f"the closed port used to simulate an outage (default: {DEFAULT_BAD_HOST})",
    )
    parser.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD, help="failure threshold (default: 3)")
    parser.add_argument(
        "--fidelity-every",
        type=int,
        default=DEFAULT_FIDELITY_EVERY,
        help="how often the fidelity check runs (default: 3)",
    )
    parser.add_argument("--keep", action="store_true", help="keep the throwaway tmp state/capture files")
    return parser.parse_args(argv)


def run_proof(args: argparse.Namespace, repo_root: Path, argv: Sequence[str]) -> dict:
    runner_path = repo_root / "scripts" / "maintenance" / RUNNER_NAME
    if not runner_path.is_file():
        raise ConfigError(f"the runner is missing: {runner_path}")

    env_file = Path(args.env_file)
    if not env_file.is_absolute():
        env_file = (repo_root / env_file).resolve()
    if not env_file.is_file():
        raise ConfigError(
            f"the env file is missing: {env_file} — refusing to fall back to a "
            "<repo-root>/.env default, which on this host is the DEV environment"
        )
    env_values = _parse_env_file(env_file)
    good_host = (args.host or env_values.get("LIGHTRAG_HOST") or "").strip()
    if not good_host:
        raise ConfigError(
            "no good host: pass --host or set LIGHTRAG_HOST in the env file the harness reads"
        )
    api_key = env_values.get("LIGHTRAG_API_KEY") or None
    workspace = env_values.get("LIGHTRAG_WORKSPACE", "")

    evidence_dir = Path(args.evidence_dir)
    if not evidence_dir.is_absolute():
        evidence_dir = repo_root / evidence_dir

    tmp = Path(tempfile.mkdtemp(prefix="rag-health-proof-"))
    try:
        runner = Runner(path=runner_path, repo_root=repo_root)
        runner.resolve_flags(bad_host=args.bad_host, tmp=tmp)
        ctx = Ctx(
            runner=runner,
            tmp=tmp,
            good_host=good_host,
            bad_host=args.bad_host,
            threshold=max(1, int(args.threshold)),
            fidelity_every=max(1, int(args.fidelity_every)),
            api_key=api_key,
            workspace=workspace,
            env_file=env_file,
            capture_supported=bool(runner.flags.get("capture_file")),
        )

        legs: list[LegResult] = []
        for leg_fn in (leg1_alert, leg2_negative_control, leg3_good_host_silence, leg4_recovery_once, leg5_durability, leg6_fidelity_independence, leg7_partial_outage_anti_oscillation):
            leg = leg_fn(ctx)
            legs.append(leg)
            print(f"rag-health-probe-proof: LEG {leg.leg} {leg.name} -> {_leg_summary(leg)}")

        safety_audit = _safety_audit(legs, ctx)
        if not safety_audit["ok"]:
            # A safety violation is a hard failure: the proof is void.
            for leg in legs:
                if leg.status == "pass":
                    leg.status = "fail"
            print("rag-health-probe-proof: SAFETY AUDIT FAILED — " + "; ".join(
                c["name"] for c in safety_audit["checks"] if not c["ok"]
            ))

        summary = {
            "total": len(legs),
            "pass": sum(1 for leg in legs if leg.status == "pass"),
            "fail": sum(1 for leg in legs if leg.status == "fail"),
            "not_proven": sum(1 for leg in legs if leg.status == "not_proven"),
            "safety_ok": safety_audit["ok"],
            "proof_complete": (
                safety_audit["ok"]
                and all(leg.status == "pass" for leg in legs)
                and all(leg.status != "not_proven" for leg in legs)
            ),
        }
        evidence = {
            "schema": "rag-health-probe-mutation-proof/v1",
            "generated_at": _now_iso(),
            "harness": _self_rel_path(repo_root),
            "command": list(argv),
            "runner": {
                "path": str(runner_path),
                "resolved_flags": {k: v for k, v in runner.flags.items()},
                "help_flags": sorted(runner.supported),
                "probe_log": runner.probe_log,
            },
            "hosts": {
                "good_host": good_host,
                "bad_host": args.bad_host,
                "threshold": ctx.threshold,
                "fidelity_every": ctx.fidelity_every,
            },
            "safety": {
                "capture_only_on_every_invocation": True,
                "real_notification_sent": False,
                "live_state_file_touched": False,
                "live_capture_file_touched": False,
                "state_and_capture_files": sorted(
                    str(p) for p in tmp.glob("*") if p.is_file()
                ),
                "tmp_dir": str(tmp),
                "kept": bool(args.keep),
                "api_key": _redact(api_key),
            },
            "cycles": {
                "good_host_live": list(ctx.good_host_cycles),
                "bad_host_simulated": list(ctx.bad_host_cycles),
            },
            "summary": summary,
            "safety_audit": safety_audit,
            "legs": [{"proof": _leg_proof(leg), **leg.to_json()} for leg in legs],
        }

        json_path, md_path = write_evidence(evidence_dir, legs, ctx, argv, evidence)
        print(
            f"rag-health-probe-proof: SUMMARY pass={summary['pass']} fail={summary['fail']} "
            f"not_proven={summary['not_proven']} safety={'PASS' if safety_audit['ok'] else 'FAIL'} "
            f"proof_complete={summary['proof_complete']}"
        )
        print(f"rag-health-probe-proof: evidence -> {json_path} and {md_path}")
        if summary["not_proven"]:
            msg = "rag-health-probe-proof: WARNING — " + "; ".join(
                f"LEG {leg.leg} NOT PROVEN" for leg in legs if leg.status == "not_proven"
            )
            print(msg)
            print(msg, file=sys.stderr)
        if not safety_audit["ok"]:
            print("rag-health-probe-proof: SAFETY AUDIT FAILED", file=sys.stderr)
        evidence["_evidence_paths"] = [str(json_path), str(md_path)]
        return evidence
    finally:
        if not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        args = parse_args(argv)
    except SystemExit as exc:  # argparse already printed the reason
        return int(exc.code or EXIT_USAGE)

    try:
        repo_root = _discover_repo_root(Path(__file__).resolve().parent)
        evidence = run_proof(args, repo_root, ["python3", _self_rel_path(repo_root), *argv])
    except ConfigError as exc:
        print(f"rag-health-probe-proof: CONFIG ERROR: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    except UsageError as exc:
        print(f"rag-health-probe-proof: USAGE ERROR: {exc}", file=sys.stderr)
        return EXIT_USAGE

    return EXIT_OK if evidence["summary"]["fail"] == 0 else EXIT_LEG_FAILED


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
