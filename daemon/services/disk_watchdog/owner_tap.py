"""``disk_watchdog.owner_tap`` — the owner tap (R6 / v2.1 requirement A).

Who created the big temporary artefacts? The tap answers with EVIDENCE
ONLY — never a guess. Three legs, in order:

* **path (a) — a live holder.** A process whose ``cwd`` / ``root`` /
  ``exe`` / ``fd/*`` points inside the candidate entry; its cgroup
  names the RAM-guard unit, whose tracking id resolves to an instance
  through the durable spawn ledger.
* **path (b) — a recorded spawn path hint.** A spawn-ledger row whose
  recorded ``/tmp`` path hints name the candidate entry (one hint
  equals it, names a parent of it, or names something inside it),
  with the row created inside the entry's creation window.
* **path (c) — a recorded spawn cwd.** A spawn-ledger row whose
  recorded ``cwd`` lies under the entry (the entry itself or a path
  inside it), with the row created inside the same window.

Why the old ``spawn-cmdline`` leg was RETIRED (root cause): it matched
``path in command_sanitized``, but ``daemon/tools/bash.py``'s
``_sanitize_command_for_registry`` keeps ONLY argv[0] for string
commands (POK forensics-04) — the candidate path never survived into
``command_sanitized``, so the leg could never fire and finished
leftovers were unattributable BY CONSTRUCTION (live evidence: the
feature's first 24 h showed entries=14, notices_sent=0,
unattributed=14). The recorded hint extractor also covers list-form
argv, so the old leg is fully subsumed and removed.

UNATTRIBUTABLE BY DESIGN: an entry with no live holder AND no recorded
hint naming it (or a parent/child) AND no recorded cwd under it — e.g.
an entry created before this feature landed, by a process that is not
the bash tool, or by a command that never named the path.

Contract (binding for the service that calls this module):

* **Never raises.** Every public entry point swallows its failures.
* **Never deletes anything.** This module only READS the filesystem
  and only WRITES notice rows and board cards.
* **Never writes the alert row** — the service records the alert from
  the dict this module returns.
* **Never imports the service module** (a services → services import
  cycle would be import-hostile); the service is a duck-typed
  argument — ``engine`` / ``manager`` / ``config`` / ``fences``.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any

from daemon.services.ram_guard.platform.systemd_bus import unit_in_cgroup_path

from . import storage
from .alerts import derive_measurement_age

logger = logging.getLogger(__name__)

#: The scan cadence (seconds) — at most one tap per population per ten
#: minutes while the verdict stays at or above the cap.
SCAN_INTERVAL_S = 600.0

#: The notice kind (the durable ledger's service-owned vocabulary).
NOTICE_KIND = "owner_tap"

#: The durable rate limit (seconds) — one notice per owner per 6 h.
NOTICE_INTERVAL_S = 21600.0

#: The scan root (the first-level entries of the system temp dir).
TMP_ROOT = "/tmp"

#: The default entry age window (seconds) — 24 h.
MAX_ENTRY_AGE_S = 86400

#: The spawn-event window tail (seconds) — an entry may be created a
#: little AFTER its mtime stamp (the ledger write races the file).
SPAWN_WINDOW_TAIL_S = 3600.0

#: The walk budget for a directory (entries / seconds).
WALK_BUDGET_ENTRIES = 2000
WALK_BUDGET_S = 5.0

#: The board tag (the human-facing surface) and its system author id.
BOARD_TAG = "disk-owner-tap"
BOARD_AUTHOR = "system:disk-watchdog"

#: The RAM-guard unit name (the cgroup marker the holder path reads).
UNIT_MARKER = "ensemble-exec-"
UNIT_SUFFIX = ".service"

#: The terminal instance statuses — their owner is gone (no notice).
TERMINAL_STATUSES = frozenset(
    {"completed", "terminated", "error", "failed"}
)

#: The instance statuses that count as "busy" for the owner-tap
#: instance-status guard: a system-originated notice must NOT mint a
#: durable Task on an instance in one of these statuses. DEFER, never
#: drop — the finding is re-derived from the holder census on the next
#: tap tick, so the notice lands once the instance is idle.
INSTANCE_BUSY_STATUSES = frozenset(
    {"running", "waiting_children"}
)

#: Compatibility aliases for the busy status set (tests / callers may
#: use either spelling).
BUSY_STATUSES = INSTANCE_BUSY_STATUSES
BUSY_INSTANCE_STATUSES = INSTANCE_BUSY_STATUSES
OWNER_BUSY_STATUSES = INSTANCE_BUSY_STATUSES

#: The per-population last-scan stamps (in-memory; the tap is a
#: best-effort courtesy lane, not a durable ledger).
_LAST_SCAN_AT: dict[str, float] = {}


# ── small helpers ──────────────────────────────────────────────────────


def _now_epoch() -> float:
    """The wall-clock now (module level so a test can freeze it)."""
    return time.time()


def _parse_iso(value: Any) -> datetime | None:
    """Parse an ISO stamp into a naive-UTC datetime (None if unusable)."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _epoch_of(value: Any) -> float | None:
    """An ISO stamp as an epoch (None if unusable)."""
    parsed = _parse_iso(value)
    if parsed is None:
        return None
    return parsed.replace(tzinfo=timezone.utc).timestamp()


def _human_bytes(value: Any) -> str:
    """A byte count as a short human string."""
    try:
        size = float(value or 0)
    except (TypeError, ValueError):
        return "unknown"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(size) < 1024.0 or unit == "TiB":
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TiB"


def _reading_age_fragment(verdict: Any, *, cfg: Any = None) -> str:
    """The reading's AGE fragment — the age travels WITH the reading.

    A measurement's AGE IS PART OF THE FACT (the house rule): a bare
    ``93.0% used`` could be seconds old or hours old, so the reader
    must be told HOW OLD the reading is.  The age is derived AT RENDER
    TIME from the verdict's ABSOLUTE stamp (``sampled_at``) — never
    from a pre-computed age (an age is stale by definition).

    The fragment is the SHARED vocabulary (``.alerts`` — the module that
    owns the measurement language), so every surface says the SAME
    thing about the SAME reading:

    * ``(sampled 37s ago)`` — inside the staleness bound;
    * ``(STALE — sampled 4210s ago)`` — past the bound;
    * ``(STALE — sampled age unknown)`` — the age cannot be derived
      (no stamp / an unparseable stamp / a stamp from the future) or
      the bound itself is unknown — fail-closed: an unknown age NEVER
      reads as current.

    A verdict object that carries NO stamp FIELD at all is not a
    verdict this module can age (it predates the field — a foreign
    stub, never a verdict the evaluator minted): it renders the
    historical bytes.  Every REAL verdict carries the field, so every
    real reading is aged.
    """
    if not hasattr(verdict, "sampled_at"):
        return ""
    fragment, _stale = derive_measurement_age(
        getattr(verdict, "sampled_at", None),
        now_epoch=_now_epoch(),
        cfg=cfg,
    )
    return fragment


def _verdict_measurement(verdict: Any) -> tuple[float | None, int | None]:
    """The verdict's MEASURED fields — carried through, NEVER laundered.

    ``used_ratio`` / ``avail_bytes`` are MEASUREMENTS. A verdict that
    carries none (the evaluator could not read the filesystem) keeps
    that ABSENCE: a 0.0/0 pair is the SHAPE of a clean reading, never
    a failed one — so ``None`` stays ``None`` and the board card says
    "NOT MEASURED" instead of "0.0% used".

    A value that is present but unparseable counts as ABSENT.
    """
    used_ratio = getattr(verdict, "used_ratio", None)
    if used_ratio is not None:
        try:
            used_ratio = float(used_ratio)
        except (TypeError, ValueError):
            used_ratio = None
    avail_bytes = getattr(verdict, "avail_bytes", None)
    if avail_bytes is not None:
        try:
            avail_bytes = int(avail_bytes)
        except (TypeError, ValueError):
            avail_bytes = None
    return used_ratio, avail_bytes


def _human_age(seconds: Any) -> str:
    """An age in seconds as a short human string."""
    try:
        age = max(0.0, float(seconds or 0.0))
    except (TypeError, ValueError):
        return "unknown age"
    if age < 3600.0:
        return f"{int(age // 60)} min old"
    if age < 86400.0:
        return f"{age / 3600.0:.1f} h old"
    return f"{age / 86400.0:.1f} d old"


def _owner_notice_enabled(service: Any) -> bool:
    """The single owner-notice knob read (shared by both tap paths)."""
    cfg = getattr(service, "config", None)
    return bool(getattr(cfg, "owner_notice_enabled", False))


def _population(service: Any) -> str:
    """The fenced population (``host:{mount}``)."""
    try:
        fences = getattr(service, "fences", None)
        if fences is not None:
            return str(fences.population())
    except Exception:  # noqa: BLE001 — the population is cosmetic here
        logger.warning(
            "[disk-watchdog] owner tap population read failed",
            exc_info=True,
        )
    return ""


# ── the scan ───────────────────────────────────────────────────────────


def _walk_size(
    path: str, *, budget_entries: int, budget_s: float
) -> tuple[int, bool]:
    """The bounded size of a directory — ``(bytes, size_exact)``.

    The walk never follows symlinks and never raises; a walk that runs
    out of budget returns what it measured with ``size_exact=False`` —
    the honest "at least" lower bound. That lower bound is still what
    the floor gate binds on: an entry whose truncated walk measured
    ``size`` bytes qualifies only if ``size >= floor_bytes``. A
    truncated walk below the floor does NOT qualify ("unknown, at
    least X" must not earn the right to interrupt an owner).
    """
    total = 0
    counted = 0
    started = time.monotonic()
    try:
        walker = os.walk(path, followlinks=False)
    except OSError:
        return 0, True
    try:
        for root, _dirs, files in walker:
            for name in files:
                counted += 1
                if counted > budget_entries:
                    return total, False
                if (time.monotonic() - started) > budget_s:
                    return total, False
                try:
                    stat = os.stat(
                        os.path.join(root, name), follow_symlinks=False
                    )
                except OSError:
                    continue
                total += int(getattr(stat, "st_size", 0) or 0)
    except OSError:
        return total, False
    return total, True


def _entry_record(
    item: Any,
    *,
    floor_bytes: int,
    now: float,
    max_age_s: int,
    walk_budget_entries: int,
    walk_budget_s: float,
) -> dict | None:
    """One scanned entry (or None when it does not qualify)."""
    try:
        if item.is_symlink():
            return None  # never follow symlinks
        stat = item.stat(follow_symlinks=False)
    except OSError:
        return None  # vanished mid-scan — never raise, never guess
    try:
        mtime = float(getattr(stat, "st_mtime", 0.0) or 0.0)
    except (TypeError, ValueError):
        return None
    if (now - mtime) > max_age_s:
        return None
    size_exact = True
    try:
        is_dir = item.is_dir(follow_symlinks=False)
    except OSError:
        return None
    if is_dir:
        size, size_exact = _walk_size(
            item.path,
            budget_entries=walk_budget_entries,
            budget_s=walk_budget_s,
        )
    else:
        size = int(getattr(stat, "st_size", 0) or 0)
    if size < floor_bytes:
        return None
    return {
        "path": str(item.path),
        "size_bytes": int(size),
        "mtime_epoch": mtime,
        "size_exact": bool(size_exact),
    }


def scan_tmp_entries(
    floor_bytes: int,
    *,
    tmp_root: str = TMP_ROOT,
    now_epoch: float | None = None,
    max_age_s: int = MAX_ENTRY_AGE_S,
    walk_budget_entries: int = WALK_BUDGET_ENTRIES,
    walk_budget_s: float = WALK_BUDGET_S,
) -> list[dict]:
    """The first-level temp entries at or above ``floor_bytes``.

    Only the FIRST level of ``tmp_root`` is scanned. A file's size is
    its ``st_size``; a directory's size is a BOUNDED walk (the entry
    count / time budget). A walk that exhausts its budget returns the
    honest "at least" lower bound with ``size_exact=False`` — and the
    floor binds on that lower bound: an entry qualifies only if the
    measured size clears ``floor_bytes``. A truncated walk below the
    floor does NOT qualify ("unknown, at least X" must not earn the
    right to interrupt an owner). ``st_mtime`` is the documented proxy
    for "created" (``ctime`` is metadata-change time).

    Each entry is ``{"path", "size_bytes", "mtime_epoch",
    "size_exact"}``. The function NEVER raises.
    """
    entries: list[dict] = []
    try:
        floor = int(floor_bytes or 0)
    except (TypeError, ValueError):
        floor = 0
    now = float(now_epoch) if now_epoch is not None else _now_epoch()
    root = str(tmp_root or TMP_ROOT)
    try:
        scanner = os.scandir(root)
    except OSError as exc:
        logger.warning(
            "[disk-watchdog] owner tap: %s is unreadable: %s", root, exc
        )
        return entries
    try:
        with scanner:
            for item in scanner:
                found = _entry_record(
                    item,
                    floor_bytes=floor,
                    now=now,
                    max_age_s=max_age_s,
                    walk_budget_entries=walk_budget_entries,
                    walk_budget_s=walk_budget_s,
                )
                if found is not None:
                    entries.append(found)
    except OSError as exc:
        logger.warning(
            "[disk-watchdog] owner tap: the %s scan ended early: %s",
            root,
            exc,
        )
    return entries


# ── the attribution (evidence only) ────────────────────────────────────


def _unit_name(tracking_id: str) -> str:
    """The RAM-guard unit name for a tracking id (the platform's own
    builder, so the name never drifts from the enforcer's)."""
    try:
        from daemon.services.ram_guard.platform import linux_cgroup

        return str(linux_cgroup.build_unit_name(tracking_id))
    except Exception:  # noqa: BLE001 — the local shape mirrors the platform
        logger.warning(
            "[disk-watchdog] owner tap: the unit-name builder is "
            "unavailable — using the built-in shape",
            exc_info=True,
        )
        return f"{UNIT_MARKER}{tracking_id}{UNIT_SUFFIX}"


def _read_proc_cgroup(pid_dir: str) -> str:
    """The cgroup path of one process — read INLINE.

    The boot sweep's own helper is not importable from here: that
    module's NAME carries a token the package's static pin forbids in
    this package's code. The read is three lines (read the file, take
    the last non-empty line, take its third colon-field).
    """
    try:
        with open(os.path.join(pid_dir, "cgroup"), "rb") as handle:
            raw = handle.read()
    except OSError:
        return ""
    text = raw.decode("utf-8", "replace")
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    parts = lines[-1].split(":", 2)
    if len(parts) < 3:
        return ""
    return parts[2]


def _unit_from_cgroup(cgroup: str) -> str:
    """The RAM-guard unit name inside a cgroup path ("" when absent).

    Delegates the LEAF parse to the ONE shared helper
    (``ram_guard.platform.systemd_bus.unit_in_cgroup_path``): the unit's
    cgroup leaf basename IS the unit file name on BOTH managers
    (``…/app.slice/ensemble-exec-<id>.service`` on the user manager,
    ``/system.slice/ensemble-exec-<id>.service`` on the legacy system
    manager) — one matcher, no per-bus branch here.
    """
    if not cgroup:
        return ""
    # No local fallback: the helper scans DEEPEST-first (a nested child
    # cgroup belongs to the unit ABOVE it), and a hand-rolled first-match
    # loop silently answered a DIFFERENT segment.  The import is a plain
    # stdlib-only leaf module, so it is safe to do it at module top.
    return unit_in_cgroup_path(cgroup, (UNIT_MARKER,))


def _readlink(path: str) -> str | None:
    """A symlink target (None when unreadable)."""
    try:
        target = os.readlink(path)
    except OSError:
        return None
    if not target:
        return None
    if target.endswith(" (deleted)"):
        target = target[: -len(" (deleted)")]
    return target


def _inside(target: str, candidate: str) -> bool:
    """Is ``target`` the candidate path or inside it?"""
    if not target or not candidate:
        return False
    root = candidate.rstrip("/")
    return target == root or target.startswith(root + "/")


def _holder_links(pid_dir: str):
    """The link targets of one process (cwd, root, exe, fd/*)."""
    for link in ("cwd", "root", "exe"):
        target = _readlink(os.path.join(pid_dir, link))
        if target:
            yield target
    fd_dir = os.path.join(pid_dir, "fd")
    try:
        names = os.listdir(fd_dir)
    except OSError:
        return
    for name in names:
        target = _readlink(os.path.join(fd_dir, name))
        if target:
            yield target


def _bash_spawn_rows(engine: Any, manager: Any = None) -> list[Any]:
    """The durable spawn-ledger rows.

    The manager holds no spawn repository in production, so the ledger
    is read from the daemon's OWN engine (the same in-process posture
    the rest of the package uses). A manager-provided repository (a
    test double, a future wiring) wins when it exposes one.
    """
    rows = _rows_from_manager(manager)
    if rows:
        return rows
    return _rows_from_engine(engine)


def _rows_from_manager(manager: Any) -> list[Any]:
    """The ledger rows from a manager-provided repository (if any)."""
    if manager is None:
        return []
    repo = None
    for attribute in ("_bash_spawn_repository", "bash_spawn_repository"):
        repo = getattr(manager, attribute, None)
        if repo is not None:
            break
    if repo is None:
        return []
    for method in ("list_all", "list_rows", "list_open_all"):
        func = getattr(repo, method, None)
        if not callable(func):
            continue
        try:
            rows = list(func() or [])
        except Exception as exc:  # noqa: BLE001 — the engine is the fallback
            logger.warning(
                "[disk-watchdog] owner tap: the spawn-ledger repository "
                "read failed: %s: %s",
                type(exc).__name__,
                exc,
            )
            continue
        if rows:
            return rows
    return []


def _rows_from_engine(engine: Any) -> list[Any]:
    """The ledger rows from the daemon's own engine."""
    if engine is None:
        return []
    try:
        from sqlmodel import Session, select

        from daemon.repositories.bash_spawn.models import BashSpawnRecord

        with Session(engine) as session:
            # created_at is an AWARE-UTC ISO Text column (now_utc_iso(),
            # `+00:00` suffix), so lexicographic order == chronological order.
            rows = session.exec(
                select(BashSpawnRecord)
                .order_by(BashSpawnRecord.created_at.desc())
                .limit(500)
            ).all()
        return list(rows)
    except Exception as exc:  # noqa: BLE001 — no ledger, no attribution
        logger.warning(
            "[disk-watchdog] owner tap: the spawn-ledger read failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return []


def _instance_from_cgroup(pid_dir: str, rows: list[Any]) -> str | None:
    """The instance owning a holding process (via its cgroup's unit)."""
    unit = _unit_from_cgroup(_read_proc_cgroup(pid_dir))
    if not unit:
        return None
    for row in rows:
        tracking = str(getattr(row, "tracking_id", "") or "")
        if not tracking:
            continue
        if _unit_name(tracking) != unit:
            continue
        instance = str(getattr(row, "instance_id", "") or "")
        if instance:
            return instance
    return None


def _holder_instance(
    path: str, rows: list[Any], *, proc_root: str
) -> str | None:
    """The instance of a LIVE HOLDER of the candidate path (or None)."""
    try:
        names = os.listdir(proc_root)
    except OSError:
        return None
    for name in names:
        # Only the numeric pid directories — the "self" / "thread-self"
        # links are never holders.
        if not name.isdigit():
            continue
        pid_dir = os.path.join(proc_root, name)
        for target in _holder_links(pid_dir):
            if not _inside(target, path):
                continue
            instance = _instance_from_cgroup(pid_dir, rows)
            if instance:
                return instance
    return None


def _spawn_window(entry: dict) -> tuple[float, float]:
    """The entry's creation window: ``mtime - MAX_ENTRY_AGE_S`` to
    ``mtime + SPAWN_WINDOW_TAIL_S`` (shared by both recorded legs)."""
    try:
        mtime = float((entry or {}).get("mtime_epoch", 0.0) or 0.0)
    except (TypeError, ValueError):
        mtime = 0.0
    return mtime - MAX_ENTRY_AGE_S, mtime + SPAWN_WINDOW_TAIL_S


def _hint_rows(engine: Any, manager: Any = None) -> list[Any]:
    """The recorded spawn-hint rows (the path-hint ledger read).

    Delegates to ``daemon.repositories.bash_spawn.path_hints.
    load_recent_hints(engine, manager)`` (a lazy import — the module is
    authored alongside this leg and may be absent on an older tree); a
    missing module or a failed read yields ``[]`` + one warning, never
    an exception. Rows are expected newest-first (``created_at`` desc).
    """
    try:
        from daemon.repositories.bash_spawn.path_hints import (
            load_recent_hints,
        )

        return list(load_recent_hints(engine, manager) or [])
    except Exception as exc:  # noqa: BLE001 — the ledger is best-effort
        logger.warning(
            "[disk-watchdog] owner tap: the spawn-hint read failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return []


def _hint_matches(path: str, token: Any) -> bool:
    """Does one recorded path hint name the entry, a parent, or a child?

    * ``token == path`` — the hint names the entry itself;
    * ``path.startswith(token + "/")`` — the hint names a parent;
    * ``token.startswith(path + "/")`` — the hint names something inside.
    """
    hint = str(token or "").rstrip("/")
    if not hint:
        return False
    root = path.rstrip("/")
    if not root:
        return False
    return (
        hint == root
        or root.startswith(hint + "/")
        or hint.startswith(root + "/")
    )


def _hint_instance(
    path: str, rows: list[Any], entry: dict
) -> str | None:
    """Leg (b): the spawn whose recorded path hints name the entry."""
    window_start, window_end = _spawn_window(entry)
    for row in rows:
        tokens = getattr(row, "path_hints", None) or ()
        try:
            tokens = list(tokens)
        except TypeError:
            continue
        if not any(_hint_matches(path, token) for token in tokens):
            continue
        created = _epoch_of(getattr(row, "created_at", ""))
        if created is None:
            continue
        if not (window_start <= created <= window_end):
            continue
        instance = str(getattr(row, "instance_id", "") or "")
        if instance:
            return instance
    return None


def _spawn_cwd_instance(
    path: str, rows: list[Any], entry: dict
) -> str | None:
    """Leg (c): the spawn whose recorded cwd lies under the entry."""
    window_start, window_end = _spawn_window(entry)
    for row in rows:
        cwd = str(getattr(row, "cwd", "") or "")
        if not cwd or not _inside(cwd, path):
            continue
        created = _epoch_of(getattr(row, "created_at", ""))
        if created is None:
            continue
        if not (window_start <= created <= window_end):
            continue
        instance = str(getattr(row, "instance_id", "") or "")
        if instance:
            return instance
    return None


def _scan_ledgers(
    engine: Any, manager: Any = None
) -> tuple[list[Any], list[Any]]:
    """The scan-invariant ledger reads — ONE read per scan.

    The spawn ledger (the holder leg) and the path-hint ledger (the
    recorded legs) do not change during a scan, so they are read once
    and reused for every entry. The owner-dead / rate-limit / notice
    reads stay per-entry and fresh.

    Returns ``(spawn_rows, hint_rows)``.
    """
    return _bash_spawn_rows(engine, manager), _hint_rows(engine, manager)


def attribute(
    entry: dict,
    engine: Any,
    manager: Any,
    *,
    proc_root: str = "/proc",
    now_epoch: float | None = None,
    spawn_rows: list[Any] | None = None,
    hint_rows: list[Any] | None = None,
) -> dict:
    """The owning instance of one candidate entry — EVIDENCE ONLY.

    Precedence: ``holder-cgroup`` → ``spawn-path-hint`` → ``spawn-cwd``
    → ``""``. Returns ``{"instance_id": str | None, "evidence":
    "holder-cgroup" | "spawn-path-hint" | "spawn-cwd" | ""}``. Never
    guesses, never raises.

    ``spawn_rows`` / ``hint_rows`` are the SCAN-INVARIANT ledger reads
    (one read per scan, handed in by ``run_owner_tap``). ``None`` keeps
    the lazy per-call read — the direct-call seam reads the ledgers
    itself, the hint ledger only when the holder leg did not fire.
    """
    result: dict[str, Any] = {"instance_id": None, "evidence": ""}
    try:
        path = str((entry or {}).get("path", "") or "")
        if not path:
            return result
        rows = (
            _bash_spawn_rows(engine, manager)
            if spawn_rows is None
            else spawn_rows
        )
        holder = _holder_instance(path, rows, proc_root=proc_root)
        if holder:
            result["instance_id"] = holder
            result["evidence"] = "holder-cgroup"
            return result
        hints = (
            _hint_rows(engine, manager) if hint_rows is None else hint_rows
        )
        hinted = _hint_instance(path, hints, entry or {})
        if hinted:
            result["instance_id"] = hinted
            result["evidence"] = "spawn-path-hint"
            return result
        cwd_owner = _spawn_cwd_instance(path, hints, entry or {})
        if cwd_owner:
            result["instance_id"] = cwd_owner
            result["evidence"] = "spawn-cwd"
        return result
    except Exception as exc:  # noqa: BLE001 — never raise out of a read
        logger.warning(
            "[disk-watchdog] owner tap attribution failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return result


# ── the notice + the board card ────────────────────────────────────────


def _owner_is_dead(manager: Any, instance_id: str) -> bool:
    """Is the owner gone (terminal status, or no row at all)?"""
    try:
        repo = getattr(manager, "_instance_repository", None)
        if repo is None:
            return False
        row = repo.get(instance_id)
    except Exception:  # noqa: BLE001 — an unreadable owner is not dead
        logger.warning(
            "[disk-watchdog] owner tap: the owner row read failed",
            exc_info=True,
        )
        return False
    if row is None:
        return True
    status = getattr(row, "status", "")
    value = getattr(status, "value", status)
    return str(value or "").lower() in TERMINAL_STATUSES


def _owner_instance_status(manager: Any, instance_id: str) -> str:
    """Return the normalized (lower-case) status string of an instance.

    Reads the instance the house way (``manager._instance_repository.get``),
    mirroring ``_owner_is_dead``. Returns "" when the row is missing or
    the read fails — the caller treats that as "not busy" (fail-open).
    """
    if not instance_id:
        return ""
    try:
        repo = getattr(manager, "_instance_repository", None)
        if repo is None:
            return ""
        row = repo.get(instance_id)
    except Exception:  # noqa: BLE001 — an unreadable owner is not busy
        logger.warning(
            "[disk-watchdog] owner tap: the owner status read failed",
            exc_info=True,
        )
        return ""
    if row is None:
        return ""
    status = getattr(row, "status", "")
    value = getattr(status, "value", status)
    return str(value or "").lower()


def _owner_is_instance_busy(manager: Any, instance_id: str) -> bool:
    """Is the owner instance currently busy (status running/waiting_children)?

    A SECOND, INDEPENDENT predicate from ``_owner_is_mid_cycle``: it is
    keyed on the TARGET INSTANCE'S STATUS, not on a task row. DEFER,
    never DROP: a deferred finding is not written to the 6 h notice
    ledger and is re-derived from the holder census on the next tap tick.
    FAIL-OPEN on a read error (an unreadable owner is not busy).
    """
    if not instance_id:
        return False
    try:
        return _owner_instance_status(manager, instance_id) in INSTANCE_BUSY_STATUSES
    except Exception:  # noqa: BLE001 — fail-open
        logger.warning(
            "[disk-watchdog] owner tap: instance-busy check failed",
            exc_info=True,
        )
        return False


# Compatibility aliases (tests / callers may use either spelling).
_owner_is_busy = _owner_is_instance_busy
_instance_is_busy = _owner_is_instance_busy
_owner_busy = _owner_is_instance_busy
_is_instance_busy = _owner_is_instance_busy
_owner_status = _owner_instance_status
_get_instance_status = _owner_instance_status
_instance_status = _owner_instance_status
_read_instance_status = _owner_instance_status

def _rate_limited(engine: Any, instance_id: str, now_epoch: float) -> bool:
    """Was this owner notified within the last six hours?"""
    try:
        latest = storage.latest_notice(
            engine, kind=NOTICE_KIND, subject=instance_id
        )
    except Exception as exc:  # noqa: BLE001 — an unreadable ledger is open
        logger.warning(
            "[disk-watchdog] owner tap: the notice read failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return False
    if latest is None:
        return False
    notified = _parse_iso(getattr(latest, "notified_at", ""))
    if notified is None:
        return False
    notified_epoch = notified.replace(tzinfo=timezone.utc).timestamp()
    return (now_epoch - notified_epoch) < NOTICE_INTERVAL_S


def _owner_is_mid_cycle(engine: Any, owner_id: str) -> bool:
    """Is the owner instance mid-cycle (a graph turn in flight)?

    "Mid-cycle" means the owner has EITHER:

    * a ``task`` row with ``status='running'`` (a graph turn is
      currently executing), OR
    * an admission-active ``JobItem`` (``admission_state='active'``,
      ``deleted_at IS NULL``, ``instance_id = owner``) whose backing
      task (``task.work_id = job_id``) is ``running`` or ``paused``
      (genuine in-flight work, including a paused turn).

    Plain SQL on the injected engine, SQLite + PostgreSQL portable.
    FAIL-OPEN on any query error: a transient DB error must not silence
    an operator-safety signal, so we log and treat the owner as NOT
    mid-cycle (the notice is delivered). ``None`` engine => not
    mid-cycle.

    DEFER, never DROP: a deferred finding is NOT written to the 6 h
    notice ledger, and the finding is re-derived from the holder census
    on the next tap tick, so it is delivered once the instance is idle.
    If the holder condition clears before the instance goes idle the
    notice becomes moot (no harm done -- the artefact is gone).
    """
    if engine is None or not owner_id:
        return False
    try:
        from sqlalchemy import text
        from sqlmodel import Session

        with Session(engine) as session:
            row = session.execute(
                text(
                    "SELECT 1 FROM task "
                    "WHERE instance_id = :oid AND status = 'running' "
                    "LIMIT 1"
                ),
                {"oid": owner_id},
            ).first()
            if row is not None:
                return True
            row = session.execute(
                text(
                    "SELECT 1 FROM job_queue_items j "
                    "WHERE j.instance_id = :oid "
                    "AND j.admission_state = 'active' "
                    "AND j.deleted_at IS NULL "
                    "AND EXISTS ("
                    "  SELECT 1 FROM task t "
                    "  WHERE t.work_id = j.job_id "
                    "  AND t.status IN ('running', 'paused')"
                    ") "
                    "LIMIT 1"
                ),
                {"oid": owner_id},
            ).first()
            if row is not None:
                return True
        return False
    except Exception as exc:  # noqa: BLE001 -- fail-open
        logger.warning(
            "[disk-watchdog] owner tap: mid-cycle check failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return False


def _notice_message(finding: dict) -> str:
    """The owner-facing notice text."""
    return (
        f"your process created {finding.get('path', '')} "
        f"({_human_bytes(finding.get('size_bytes', 0))}, "
        f"{_human_age(finding.get('age_s', 0))}); "
        "remove it when the step ends; one sandbox per runner / "
        "review in place"
    )


def _insert_notice(
    engine: Any,
    population: str,
    instance_id: str,
    finding: dict,
    notified_at: str,
) -> None:
    """The durable notice row (the six-hour per-owner rate limit)."""
    try:
        from daemon.models.disk_watchdog import DiskWatchdogNotice

        row = DiskWatchdogNotice(
            kind=NOTICE_KIND,
            population=population,
            subject=instance_id,
            path=str(finding.get("path", "") or ""),
            size_bytes=int(finding.get("size_bytes", 0) or 0),
            notified_at=notified_at,
            outcome="sent",
            payload={
                "path": str(finding.get("path", "") or ""),
                "size_bytes": int(finding.get("size_bytes", 0) or 0),
                "evidence": str(finding.get("evidence", "") or ""),
                "age_s": float(finding.get("age_s", 0.0) or 0.0),
            },
        )
        storage.insert_notice(engine, row)
    except Exception as exc:  # noqa: BLE001 — the ledger write is best-effort
        logger.warning(
            "[disk-watchdog] owner tap notice write failed: %s: %s",
            type(exc).__name__,
            exc,
        )


def _board_service(manager: Any) -> Any:
    """The manager's board service (or None — a degraded board)."""
    if manager is None:
        return None
    for attribute in ("_board_service", "board_service"):
        board = getattr(manager, attribute, None)
        if board is not None:
            return board
    return None


def _board_body(
    result: dict, verdict: Any = None, *, cfg: Any = None
) -> str:
    """The board card body (the attribution findings)."""
    used_ratio, _avail_bytes = _verdict_measurement(verdict)
    level = str(getattr(verdict, "level", "") or "")
    if used_ratio is None:
        # NO MEASUREMENT: the verdict carries no reading (the evaluator
        # could not read the filesystem). It NEVER prints "0.0% used" —
        # a 0.0/0 pair is the SHAPE of a clean reading, never a failed
        # one.
        measurement = (
            "NOT MEASURED (the evaluator could not read the filesystem)"
        )
    else:
        # THE AGE RIDES THE READING: a measured line says HOW OLD the
        # reading is (derived at render time from the verdict's ABSOLUTE
        # stamp) — a bare number could be seconds old or hours old.  A
        # verdict with NO stamp renders the loud unknown-age wording
        # (never a bare number, never "current").
        age_fragment = _reading_age_fragment(verdict, cfg=cfg)
        measurement = f"{used_ratio * 100:.1f}% used"
        if age_fragment:
            measurement = f"{measurement} {age_fragment}"
    lines = [
        "disk owner tap — temporary artefacts at or above the size floor.",
        f"verdict: {level or 'unknown'} — {measurement}.",
        "",
    ]
    notices = result.get("notices_sent") or []
    if notices:
        lines.append("attributed (owner notified):")
        for item in notices:
            lines.append(
                f"- {item.get('path', '')} "
                f"({_human_bytes(item.get('size_bytes', 0))}) — "
                f"owner {item.get('instance_id', '')} "
                f"[{item.get('evidence', '')}]"
            )
        lines.append("")
    dead = result.get("owner_dead") or []
    if dead:
        lines.append("attributed (owner gone — no notice):")
        for item in dead:
            lines.append(
                f"- {item.get('path', '')} "
                f"({_human_bytes(item.get('size_bytes', 0))}) — "
                f"owner {item.get('instance_id', '')} is terminal"
            )
        lines.append("")
    unattributed = result.get("unattributed") or []
    if unattributed:
        lines.append("unattributed (no evidence — never guessed):")
        for item in unattributed:
            lines.append(
                f"- {item.get('path', '')} "
                f"({_human_bytes(item.get('size_bytes', 0))})"
            )
        lines.append("")
    deferred = int(result.get("deferred_mid_cycle", 0) or 0)
    if deferred:
        lines.append(
            "deferred (owner mid-cycle, retried on next tap): "
            f"{deferred}"
        )
        lines.append("")
    deleted = result.get("deleted_open") or {}
    deleted_lines = _deleted_open_body(deleted)
    if deleted_lines:
        lines.extend(deleted_lines)
    return "\n".join(lines).rstrip()


def _deleted_open_body(scan: dict) -> list[str]:
    """The deleted-but-open section of the board card (R10 item 5).

    The estimate line plus the holders split into attributed (the owner
    instance is named) and unattributed (listed for the human, never
    guessed). An unavailable scan says so in the same card. Empty when
    no scan has run.
    """
    if not isinstance(scan, dict) or not scan:
        return []
    lines = ["deleted-but-open holders (unlinked files still open):"]
    if not scan.get("available"):
        lines.append(
            f"- estimate UNAVAILABLE: {scan.get('error') or 'unknown error'}"
        )
        return lines
    total = scan.get("deleted_open_bytes")
    if total is None:
        lines.append("- estimate UNAVAILABLE: no byte estimate")
        return lines
    sized = int(scan.get("sized_entries", 0) or 0)
    count_only = int(scan.get("count_only_entries", 0) or 0)
    prefix = "at least " if scan.get("lower_bound") else ""
    lines.append(
        f"- estimate: {prefix}{_human_bytes(total)} across "
        f"{sized + count_only} entries ({sized} sized / "
        f"{count_only} count-only)"
    )
    holders = list(scan.get("top_holders") or [])
    attributed = [h for h in holders if h.get("instance_id")]
    unattributed_holders = [h for h in holders if not h.get("instance_id")]
    if attributed:
        lines.append("attributed:")
        for holder in attributed:
            lines.append(
                f"- pid {holder.get('pid', '?')} "
                f"({holder.get('comm', '?')}, "
                f"{holder.get('unit', '')}) "
                f"{_holder_size(holder)} {holder.get('path', '')} — "
                f"owner {holder.get('instance_id', '')}"
            )
    if unattributed_holders:
        lines.append("unattributed:")
        for holder in unattributed_holders:
            lines.append(
                f"- pid {holder.get('pid', '?')} "
                f"({holder.get('comm', '?')}, "
                f"{holder.get('unit', '')}) "
                f"{_holder_size(holder)} {holder.get('path', '')}"
            )
    return lines


def _holder_size(holder: dict) -> str:
    """One holder's size (the honest unknown when it was not sizeable)."""
    if holder.get("size_exact"):
        return _human_bytes(holder.get("bytes", 0))
    return "size unknown"


def _post_board(service: Any, result: dict, verdict: Any = None) -> dict | None:
    """The board card (deduped against OPEN items carrying the tag)."""
    board = _board_service(getattr(service, "manager", None))
    if board is None:
        return None
    # The staleness BOUND for the reading's age (the house's
    # ``STALE_GAP_FACTOR × sample_interval_s``) — the service's own
    # config.  With NO config the freshness cannot be certified and the
    # reading renders STALE (fail-closed, never "current").
    board_cfg = getattr(service, "config", None)
    try:
        existing = board.list_items(status="open", tag=BOARD_TAG, limit=50)
    except Exception as exc:  # noqa: BLE001 — the card is best-effort
        logger.warning(
            "[disk-watchdog] owner tap board read failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        existing = None
    items: list[Any] = []
    if isinstance(existing, dict):
        items = list(existing.get("items") or [])
    elif isinstance(existing, list):
        items = list(existing)
    if items:
        first = items[0]
        item_id = str(first.get("id", "") if isinstance(first, dict) else "")
        # A new deleted-open scan refreshes the OPEN card's body IN PLACE
        # (the board API supports body_md updates) so a 600 s scan does
        # not spam a card per scan. No scan -> no write (the card holds).
        if (result.get("deleted_open") or {}).get("top_holders"):
            try:
                board.update_item(
                    item_id=item_id,
                    body_md=_board_body(result, verdict, cfg=board_cfg),
                    author_instance=BOARD_AUTHOR,
                )
                return {
                    "item_id": item_id,
                    "created": False,
                    "detail": "the open card's body was refreshed in place",
                }
            except Exception as exc:  # noqa: BLE001 — the card is best-effort
                logger.warning(
                    "[disk-watchdog] owner tap board refresh failed: %s: %s",
                    type(exc).__name__,
                    exc,
                )
        return {
            "item_id": item_id,
            "created": False,
            "detail": "an open card already carries the tag",
        }
    try:
        created = board.create_item(
            title="disk owner tap — temporary artefacts to review",
            body_md=_board_body(result, verdict, cfg=board_cfg),
            tags=[BOARD_TAG],
            created_by_instance=BOARD_AUTHOR,
        )
    except Exception as exc:  # noqa: BLE001 — the card is best-effort
        logger.warning(
            "[disk-watchdog] owner tap board write failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return {
            "item_id": "",
            "created": False,
            "detail": f"the board write failed: {type(exc).__name__}",
        }
    item_id = created.get("id", "") if isinstance(created, dict) else ""
    return {
        "item_id": str(item_id or ""),
        "created": True,
        "detail": "card created",
    }


def post_deleted_open_board(
    service: Any, scan: dict, verdict: Any = None
) -> dict | None:
    """The board card for one deleted-open scan (R10 item 5).

    Reuses the deduped ``disk-owner-tap`` card: an OPEN card is
    refreshed in place with the holders; otherwise one is created.
    Best-effort (a degraded board returns None). NEVER raises.
    """
    try:
        return _post_board(
            service,
            {"deleted_open": scan, "entries": [], "notices_sent": [],
             "owner_dead": [], "unattributed": []},
            verdict,
        )
    except Exception as exc:  # noqa: BLE001 — the card is best-effort
        logger.warning(
            "[disk-watchdog] deleted-open board card failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return None


# ── the public entry point ─────────────────────────────────────────────


async def run_owner_tap(
    service: Any,
    verdict: Any,
    *,
    tmp_root: str | None = None,
    proc_root: str = "/proc",
) -> dict:
    """Run the owner tap (at most once per ten minutes per population).

    Returns ``{"enabled", "scanned", "skipped_reason", "entries",
    "notices_sent", "unattributed", "owner_dead", "board_item",
    "legs"}``. ``legs`` counts EVERY scanned entry by its attribution
    evidence (``holder-cgroup`` / ``spawn-path-hint`` / ``spawn-cwd``;
    an empty evidence counts as ``unattributed``).

    ``skipped_reason`` is the caller's "nothing to report" signal:
    ``"disabled"`` (the knob is off), ``"scan-interval"`` (the scan ran
    less than ten minutes ago) or ``"no-entries"`` (the scan ran and
    found nothing at or above the size floor) — in each case
    ``entries`` is empty and the caller records no alert row. The three
    finding lists carry the per-entry findings
    (``path`` / ``size_bytes`` / ``age_s`` / ``instance_id`` /
    ``evidence`` / ``outcome``) so the alert row's payload holds the
    attribution evidence.

    The function NEVER raises and NEVER deletes anything.

    The tap never blocks the event loop: the filesystem walk, the ledger
    reads, the per-entry attribution and every notice write run on a
    worker thread (``asyncio.to_thread``); the enqueue stays on the
    loop. The per-entry order is strictly sequential — entry k+1's
    reads happen AFTER entry k's notice write — so the first
    "notified" / second "rate-limited" pair for one owner is preserved.
    """
    result: dict[str, Any] = {
        "enabled": False,
        "scanned": False,
        "skipped_reason": "",
        "entries": [],
        "notices_sent": [],
        "unattributed": [],
        "owner_dead": [],
        "deferred_mid_cycle": 0,
        "deferred_instance_busy": 0,
        "board_item": None,
        "legs": {
            "holder-cgroup": 0,
            "spawn-path-hint": 0,
            "spawn-cwd": 0,
            "unattributed": 0,
        },
    }
    try:
        cfg = getattr(service, "config", None)
        enabled = _owner_notice_enabled(service)
        result["enabled"] = enabled
        if not enabled:
            result["skipped_reason"] = "disabled"
            return result

        population = _population(service)
        now = _now_epoch()
        last = _LAST_SCAN_AT.get(population)
        if last is not None and (now - last) < SCAN_INTERVAL_S:
            result["skipped_reason"] = "scan-interval"
            return result

        try:
            floor = int(getattr(cfg, "owner_size_floor_bytes", 0) or 0)
        except (TypeError, ValueError):
            floor = 0
        entries = await asyncio.to_thread(
            scan_tmp_entries,
            floor,
            tmp_root=str(tmp_root or TMP_ROOT),
            now_epoch=now,
        )
        _LAST_SCAN_AT[population] = now
        result["scanned"] = True
        if not entries:
            # The scan RAN and found nothing. The reason says so (the
            # caller records an alert row only when there is something
            # to report — a finding-less scan is not a finding).
            result["skipped_reason"] = "no-entries"

        engine = getattr(service, "engine", None)
        manager = getattr(service, "manager", None)
        # The scan-invariant ledger reads: ONE read per scan (the spawn
        # ledger for the holder leg, the hint ledger for the recorded
        # legs), both off the loop.
        spawn_rows, hint_rows = await asyncio.to_thread(
            _scan_ledgers, engine, manager
        )
        for entry in entries:
            finding: dict[str, Any] = {
                "path": str(entry.get("path", "") or ""),
                "size_bytes": int(entry.get("size_bytes", 0) or 0),
                "age_s": max(
                    0.0, now - float(entry.get("mtime_epoch", now) or now)
                ),
                "instance_id": None,
                "evidence": "",
                "outcome": "unattributed",
            }
            attribution = await asyncio.to_thread(
                attribute,
                entry,
                engine,
                manager,
                proc_root=proc_root,
                now_epoch=now,
                spawn_rows=spawn_rows,
                hint_rows=hint_rows,
            )
            finding["instance_id"] = attribution.get("instance_id")
            finding["evidence"] = str(attribution.get("evidence", "") or "")
            legs = result["legs"]
            leg = finding["evidence"]
            if leg in ("holder-cgroup", "spawn-path-hint", "spawn-cwd"):
                legs[leg] += 1
            else:
                legs["unattributed"] += 1
            owner_id = finding["instance_id"]
            if not owner_id:
                finding["outcome"] = "unattributed"
                result["unattributed"].append(finding)
                result["entries"].append(finding)
                continue
            if await asyncio.to_thread(_owner_is_dead, manager, owner_id):
                finding["outcome"] = "owner-dead"
                result["owner_dead"].append(finding)
                result["entries"].append(finding)
                continue
            if await asyncio.to_thread(
                _rate_limited, engine, owner_id, now
            ):
                finding["outcome"] = "rate-limited"
                result["entries"].append(finding)
                continue
            # D8: DEFER, never DROP -- an owner mid-cycle must not be
            # interrupted by a tap notice (the notice is the payload that
            # arms the completion trap). The finding is re-derived from
            # the holder census on the next tap tick, so it lands once
            # the instance is idle; if the holder clears first it is moot.
            if await asyncio.to_thread(
                _owner_is_mid_cycle, engine, owner_id
            ):
                finding["outcome"] = "deferred-mid-cycle"
                finding["skipped_reason"] = "instance-busy"
                result["deferred_mid_cycle"] = (
                    int(result.get("deferred_mid_cycle", 0) or 0) + 1
                )
                result["entries"].append(finding)
                continue
            # D8: INSTANCE-STATUS guard (independent of the mid-cycle
            # leg above). A system-originated notice must never mint a
            # durable Task on a busy target instance (status running or
            # waiting_children). DEFER, never DROP.
            if await asyncio.to_thread(
                _owner_is_instance_busy, manager, owner_id
            ):
                finding["outcome"] = "deferred-instance-busy"
                finding["skipped_reason"] = "instance-busy"
                result["deferred_instance_busy"] = (
                    int(result.get("deferred_instance_busy", 0) or 0) + 1
                )
                result["entries"].append(finding)
                continue
            try:
                await manager.enqueue_message_job(
                    owner_id,
                    _notice_message(finding),
                    source="system:disk_watchdog_owner_tap",
                )
            except Exception as exc:  # noqa: BLE001 — one owner, one failure
                finding["outcome"] = f"enqueue-failed: {type(exc).__name__}"
                logger.warning(
                    "[disk-watchdog] owner tap notice to %s failed: %s: %s",
                    owner_id,
                    type(exc).__name__,
                    exc,
                )
                result["entries"].append(finding)
                continue
            notified_at = storage.now_iso()
            finding["outcome"] = "notified"
            finding["notified_at"] = notified_at
            await asyncio.to_thread(
                _insert_notice,
                engine,
                population,
                owner_id,
                finding,
                notified_at,
            )
            result["notices_sent"].append(finding)
            result["entries"].append(finding)

        # Surface a "nothing to report" reason when every attributed
        # candidate was busy (no notice delivered). Mirrors the disabled /
        # scan-interval / no-entries siblings.
        attributed = [
            e for e in (result.get("entries") or []) if e.get("instance_id")
        ]
        if (
            not (result.get("notices_sent") or [])
            and (result.get("deferred_instance_busy", 0) or 0) > 0
            and (result.get("deferred_instance_busy", 0) or 0)
            == len(attributed)
        ):
            result["skipped_reason"] = "instance-busy"

        if entries:
            result["board_item"] = await asyncio.to_thread(
                _post_board, service, result, verdict
            )
        return result
    except Exception as exc:  # noqa: BLE001 — never raise out of the lane
        logger.warning(
            "[disk-watchdog] owner tap failed: %s: %s",
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        result["skipped_reason"] = f"error: {type(exc).__name__}: {exc}"
        return result


# ── the deleted-open holder notices (R10, additive) ────────────────────


def _deleted_open_message(holder: dict) -> str:
    """The owner-facing notice text for one deleted-open holder."""
    if holder.get("size_exact"):
        what = f"a deleted {_human_bytes(holder.get('bytes', 0))} file"
    else:
        what = "a deleted file of unknown size"
    return (
        f"your process holds {what} ({holder.get('path', '')}); "
        "close/reopen it to free"
    )


def _insert_deleted_open_notice(
    engine: Any,
    population: str,
    instance_id: str,
    holder: dict,
    notified_at: str,
) -> None:
    """The durable notice row for one deleted-open holder notice.

    Uses the owner tap's kind and the SAME six-hour per-owner ledger as
    the /tmp notices; the payload names what the notice was about
    (``{"kind": "deleted-open", "pid": ...}``).
    """
    try:
        from daemon.models.disk_watchdog import DiskWatchdogNotice

        row = DiskWatchdogNotice(
            kind=NOTICE_KIND,
            population=population,
            subject=instance_id,
            path=str(holder.get("path", "") or ""),
            size_bytes=int(holder.get("bytes", 0) or 0),
            notified_at=notified_at,
            outcome="sent",
            payload={"kind": "deleted-open", "pid": holder.get("pid")},
        )
        storage.insert_notice(engine, row)
    except Exception as exc:  # noqa: BLE001 — the ledger write is best-effort
        logger.warning(
            "[disk-watchdog] deleted-open notice write failed: %s: %s",
            type(exc).__name__,
            exc,
        )


async def notify_deleted_open_holders(
    service: Any, scan: dict
) -> list[dict]:
    """Notify the owners of the top deleted-but-open holders (R10).

    For each holder WITH an ``instance_id`` (evidence only): the owner
    must be alive (the same ``_owner_is_dead`` read) and not
    rate-limited (the SAME 6 h ``owner_tap`` notice ledger). One notice
    per holder path per owner: the holder list is already one entry per
    open fd, so duplicate ``(instance_id, path)`` pairs inside one scan
    are collapsed first.

    NOTIFY ONLY: this never kills, signals, closes an fd, or deletes
    anything. Holders with no attributed owner stay in the scan's
    ``unattributed`` list so the caller lists them for the human (the
    alert payload and the board card), exactly like an unattributed
    /tmp entry. NEVER raises.

    The holder reads and the notice writes run on a worker thread
    (``asyncio.to_thread``) so the event loop never blocks; the enqueue
    stays on the loop. The per-holder order is sequential.
    """
    sent: list[dict] = []
    try:
        if not _owner_notice_enabled(service):
            return sent
        holders = list((scan or {}).get("top_holders") or [])
        if not holders:
            return sent
        engine = getattr(service, "engine", None)
        manager = getattr(service, "manager", None)
        population = _population(service)
        now = _now_epoch()
        seen: set[tuple[str, str]] = set()
        for holder in holders:
            owner_id = holder.get("instance_id")
            if not owner_id:
                continue  # the human list owns it (never guessed)
            path = str(holder.get("path", "") or "")
            pair = (str(owner_id), path)
            if pair in seen:
                continue  # one notice per holder path per owner
            seen.add(pair)
            finding: dict[str, Any] = {
                "path": path,
                "size_bytes": int(holder.get("bytes", 0) or 0),
                "size_exact": bool(holder.get("size_exact")),
                "pid": holder.get("pid"),
                "instance_id": owner_id,
                "evidence": str(holder.get("evidence", "") or ""),
                "outcome": "unattributed",
            }
            if await asyncio.to_thread(_owner_is_dead, manager, owner_id):
                finding["outcome"] = "owner-dead"
                continue
            if await asyncio.to_thread(
                _rate_limited, engine, owner_id, now
            ):
                finding["outcome"] = "rate-limited"
                continue
            # D8: DEFER, never DROP -- see _owner_is_mid_cycle. The
            # finding is re-derived from the holder census on the next
            # tap tick; no ledger write is consumed by a deferral.
            if await asyncio.to_thread(
                _owner_is_mid_cycle, engine, owner_id
            ):
                finding["outcome"] = "deferred-mid-cycle"
                finding["skipped_reason"] = "instance-busy"
                continue
            # D8: INSTANCE-STATUS guard (independent). DEFER, never DROP.
            if await asyncio.to_thread(
                _owner_is_instance_busy, manager, owner_id
            ):
                finding["outcome"] = "deferred-instance-busy"
                finding["skipped_reason"] = "instance-busy"
                continue
            try:
                await manager.enqueue_message_job(
                    owner_id,
                    _deleted_open_message(holder),
                    source="system:disk_watchdog_owner_tap",
                )
            except Exception as exc:  # noqa: BLE001 — one owner, one failure
                finding["outcome"] = f"enqueue-failed: {type(exc).__name__}"
                logger.warning(
                    "[disk-watchdog] deleted-open notice to %s failed: "
                    "%s: %s",
                    owner_id,
                    type(exc).__name__,
                    exc,
                )
                continue
            notified_at = storage.now_iso()
            finding["outcome"] = "notified"
            finding["notified_at"] = notified_at
            await asyncio.to_thread(
                _insert_deleted_open_notice,
                engine,
                population,
                owner_id,
                holder,
                notified_at,
            )
            sent.append(finding)
        return sent
    except Exception as exc:  # noqa: BLE001 — never raise out of the lane
        logger.warning(
            "[disk-watchdog] deleted-open owner notices failed: %s: %s",
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        return sent
