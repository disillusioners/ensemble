"""``publisher`` — the DURABLE ATOMIC PUBLISHER (addendum 4 + addendum 5).

The OBSERVATION role's read-side.  It publishes the guard's budget
state to a file an EXTERNAL watchdog can read **while the daemon is
down** — precisely when the daemon's own memory (and its in-memory
ledger) is unreadable.

**Precedents (addendum 5) — why the path rules are hard rules.**

* The tool-usage digest was written into ``releases/<v>/…`` and was
  **SILENTLY DELETED by retention** (wi-1ca84e44).  A snapshot that
  dies with the next release is not a snapshot.
* An instrument in ``/tmp`` is an instrument that dies with the
  evidence (house rule D10).
* The POINT of the file is that the observer reads it WHILE THE
  DAEMON IS DOWN.  The published state must therefore outlive the
  daemon AND the release.

**The path rules (fail closed, loudly).**

* DEFAULT: ``<install_root>/.agents/shared/state/ram_guard_budget.json``
  where ``<install_root>`` is the directory that CONTAINS ``releases/``
  (resolved by walking up from the running module's file — no release
  layout is assumed).  Fallback: the configured data dir.
* NEVER the current release directory, NEVER under ``releases/``,
  NEVER under ``/tmp`` (or any tmpfs).  A volatile path is REFUSED:
  the publisher logs an ERROR naming the resolved path, counts the
  failure and reports itself UNPUBLISHED.  **The enforcement path
  (admission, ceiling, containment, kill) is UNAFFECTED** — the
  observer's read-side degrades and says so; the guard's core must not
  break because a watchdog's data file could not be placed.

**The atomic write.**  A temp file in the SAME directory → ``fsync`` →
``os.replace`` onto the target (same filesystem ⇒ atomic rename) →
``fsync`` the directory.  A reader sees either the complete previous
snapshot or the complete new one — a half-written budget snapshot read
by a watchdog is WORSE than a missing one.

**Portability.**  Stdlib file I/O + ``os.replace`` only: no ``systemd``,
no ``/proc`` (the optional tmpfs probe reads a TEXT mount table when it
exists and is skipped when it does not), no signals.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

#: The state sub-directory under the install root / data dir.
STATE_SUBDIR = Path(".agents") / "shared" / "state"

#: The directory name that must NEVER appear in a snapshot path.
FORBIDDEN_COMPONENT = "releases"

#: The mount table probed for tmpfs mounts (absent ⇒ no tmpfs probe).
MOUNTS_FILE = Path("/proc/self/mounts")


def _is_under(path: Path, parent: Path) -> bool:
    """Is ``path`` at or under ``parent``?"""
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _tmpfs_mount_points() -> list:
    """The tmpfs mount points, read from the mount table when available.

    Returns an EMPTY list when the mount table is absent or unreadable
    (a non-Linux host): the probe is a best-effort refinement of the
    ``/tmp`` rule, never a dependency.
    """
    points = []
    try:
        text = MOUNTS_FILE.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return points
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        if parts[2] == "tmpfs":
            try:
                points.append(Path(parts[1]))
            except (OSError, ValueError):
                continue
    return points


def volatile_path_reason(path: Path) -> Optional[str]:
    """Why is this path VOLATILE (and therefore refused)?

    ``None`` ⇒ the path is acceptable.  A volatile path is one that the
    release retention, a reboot, or a tmpfs sweep can erase — the
    observer would read a half-truth.
    """
    resolved = Path(path)
    try:
        resolved = resolved.expanduser()
    except (OSError, ValueError):
        pass
    parts = resolved.parts
    if FORBIDDEN_COMPONENT in parts:
        return (
            "the path is under a %s/ directory — release retention deletes "
            "it (wi-1ca84e44)" % FORBIDDEN_COMPONENT
        )
    tmp_roots = [Path("/tmp"), Path(tempfile.gettempdir())]
    tmp_roots.extend(_tmpfs_mount_points())
    for root in tmp_roots:
        try:
            if _is_under(resolved, root):
                return "the path is under the volatile directory %s" % root
        except (OSError, ValueError):
            continue
    return None


def _find_install_root(start: Path) -> Optional[Path]:
    """The ancestor of ``start`` that CONTAINS a ``releases/`` directory.

    No release layout is assumed: the walk stops at the first ancestor
    that has a ``releases`` child, which is the install root by
    definition.  ``None`` ⇒ no install root is resolvable from here.
    """
    current = Path(start).resolve()
    for candidate in [current, *current.parents]:
        try:
            if (candidate / FORBIDDEN_COMPONENT).is_dir():
                return candidate
        except OSError:
            continue
    return None


def resolve_snapshot_path(
    configured: Optional[str] = None,
    *,
    module_file: Optional[Path] = None,
    data_dir: Optional[str] = None,
) -> Optional[Path]:
    """Resolve the snapshot's path — the install-root default first.

    Resolution order:

    1. ``configured`` (the operator's explicit choice);
    2. ``<install_root>/.agents/shared/state/ram_guard_budget.json``
       where ``<install_root>`` is the ancestor containing ``releases/``;
    3. ``<data_dir>/.agents/shared/state/ram_guard_budget.json``;
    4. ``None`` ⇒ no durable location is resolvable (the publisher stays
       unpublished and says so).
    """
    if configured:
        return Path(configured).expanduser()
    here = Path(module_file) if module_file else Path(__file__)
    install_root = _find_install_root(here)
    if install_root is None:
        # The RUNNING code path's other half: the working directory (a
        # systemd unit's WorkingDirectory is the install root).
        try:
            install_root = _find_install_root(Path.cwd())
        except OSError:
            install_root = None
    if install_root is not None:
        return install_root / STATE_SUBDIR / "ram_guard_budget.json"
    if data_dir:
        return Path(data_dir).expanduser() / STATE_SUBDIR / "ram_guard_budget.json"
    return None


class BudgetPublisher:
    """The durable publisher — atomic writes, a bounded refresh, no deletes.

    The publisher NEVER raises into the guard: a failure is counted and
    logged, and the enforcement path continues untouched.
    """

    def __init__(
        self,
        path: Optional[Path] = None,
        *,
        boot_epoch: Optional[int] = None,
        instance_id: str = "",
        interval_seconds: float = 5.0,
        clock=time.time,
    ) -> None:
        self._path = Path(path) if path is not None else None
        self._boot_epoch = boot_epoch
        self._instance_id = str(instance_id or "")
        self._interval_seconds = max(0.0, float(interval_seconds))
        self._clock = clock
        self._published = False
        self._publish_failures = 0
        self._last_published_at: Optional[float] = None
        self._volatile_reason: Optional[str] = None
        if self._path is not None:
            self._volatile_reason = volatile_path_reason(self._path)

    # ── The read surface ───────────────────────────────────────────────────

    @property
    def path(self) -> Optional[Path]:
        """The resolved path (``None`` ⇒ no durable location)."""
        return self._path

    @property
    def published(self) -> bool:
        """Has a snapshot been published successfully at least once?"""
        return self._published

    @property
    def publish_failures(self) -> int:
        """The number of refused/failed publishes."""
        return self._publish_failures

    @property
    def last_published_at(self) -> Optional[float]:
        """The epoch of the last successful publish."""
        return self._last_published_at

    def volatile_reason(self) -> Optional[str]:
        """Why the path is unusable (``None`` ⇒ usable)."""
        return self._volatile_reason

    def status(self) -> Dict[str, Any]:
        """The publisher's own status — for the boot line and the runbook."""
        return {
            "snapshot_published": bool(self._published),
            "snapshot_path": (None if self._path is None else str(self._path)),
            "snapshot_publish_failures": int(self._publish_failures),
            "snapshot_volatile_reason": self._volatile_reason,
        }

    # ── The write ──────────────────────────────────────────────────────────

    def publish(self, document: Dict[str, Any]) -> bool:
        """Publish ONE snapshot — atomically.  Never raises.

        A REFUSED (volatile) path, an unwritable directory or a failed
        rename ⇒ ``False`` + a counted failure + an ERROR log.  The
        guard's enforcement path is never affected.
        """
        if self._path is None:
            self._publish_failures += 1
            logger.error(
                "ram-guard: budget snapshot NOT published — no durable path "
                "could be resolved (the observer's read-side is degraded; "
                "the enforcement path is unaffected)"
            )
            return False
        if self._volatile_reason:
            self._publish_failures += 1
            logger.error(
                "ram-guard: budget snapshot REFUSED — the resolved path %s "
                "is VOLATILE (%s) — the observer's read-side is degraded; "
                "the enforcement path is unaffected",
                self._path,
                self._volatile_reason,
            )
            return False
        try:
            payload = json.dumps(document, sort_keys=True, default=str)
        except (TypeError, ValueError) as exc:
            self._publish_failures += 1
            logger.error(
                "ram-guard: budget snapshot NOT serialisable (%s) — the "
                "observer's read-side is degraded",
                type(exc).__name__,
            )
            return False
        tmp_path = None
        try:
            parent = self._path.parent
            parent.mkdir(parents=True, exist_ok=True)
            handle, tmp_name = tempfile.mkstemp(
                prefix=self._path.name + ".", suffix=".tmp", dir=str(parent)
            )
            tmp_path = Path(tmp_name)
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(str(tmp_path), str(self._path))
            tmp_path = None
            self._fsync_dir(parent)
        except OSError as exc:
            self._publish_failures += 1
            logger.error(
                "ram-guard: budget snapshot NOT published to %s (%s) — the "
                "observer's read-side is degraded; the enforcement path is "
                "unaffected",
                self._path,
                type(exc).__name__,
            )
            if tmp_path is not None:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            return False
        self._published = True
        self._last_published_at = float(self._clock())
        return True

    @staticmethod
    def _fsync_dir(parent: Path) -> None:
        """``fsync`` the directory so the rename is durable (best effort)."""
        try:
            fd = os.open(str(parent), os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            try:
                os.close(fd)
            except OSError:
                pass

    def close(self) -> None:
        """Close the publisher — the file is NEVER deleted.

        The snapshot MUST survive the daemon's death: an external
        supervisor needs the last known state to decide a restart and/or
        the cleanup of recorded orphaned executions.
        """
        return None


__all__ = [
    "BudgetPublisher",
    "FORBIDDEN_COMPONENT",
    "MOUNTS_FILE",
    "STATE_SUBDIR",
    "resolve_snapshot_path",
    "volatile_path_reason",
]
