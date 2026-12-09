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

* DEFAULT: ``<install_root>/.agents/shared/state/state.json`` — the
  SHARED OBSERVER CHANNEL's ``state.json`` member, in the channel's own
  directory (``.agents/shared/state/``).  ``<install_root>`` is the
  directory that CONTAINS ``releases/`` (resolved by walking up from the
  running module's file — no release layout is assumed).  Fallback: the
  configured data dir.

  **The channel (fix cluster F1, item 4e).**  The directory is the SHARED
  one owned by ``daemon.services.observer_channel`` — ONE directory, two
  members: ``state.json`` (this lane's snapshot — SINGLE-WRITER,
  last-write-wins) and ``events.jsonl`` (the event ledger, whose
  rotation the seam owns).  This lane is NOT a second writer of any
  other record.  The seam's writer is INJECTED at the composition root
  (the import freeze forbids the package importing ``daemon/``), and the
  publisher falls back to its own atomic write when no channel was
  injected (the degraded mode, and the unit tests' seam).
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

#: The state sub-directory under the install root / data dir — the
#: SHARED observer channel's directory (fix cluster F1, item 4e).
STATE_SUBDIR = Path(".agents") / "shared" / "state"

#: The channel's snapshot member — the seam's name for it.
SNAPSHOT_FILE_NAME = "state.json"

#: The directory name that must NEVER appear in a snapshot path.
FORBIDDEN_COMPONENT = "releases"

def _is_under(path: Path, parent: Path) -> bool:
    """Is ``path`` at or under ``parent``?"""
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


#: The INJECTED volatile-mount probe — "is this path on a RAM-backed
#: mount?".  The publisher is PORTABLE: it reads no platform file, so
#: the mount-table knowledge is injected by the composition root (the
#: platform's answer lives in ``platform/linux_paths.py``).  ``None``
#: ⇒ the probe is unavailable and only the ``/tmp`` + ``releases/``
#: rules apply.
VOLATILE_MOUNT_PROBE = None


def set_volatile_mount_probe(probe) -> None:
    """Install the platform's volatile-mount probe (the root's call)."""
    global VOLATILE_MOUNT_PROBE
    VOLATILE_MOUNT_PROBE = probe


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
    # ── fix cluster C2 ──
    # RESOLVE before the component test.  The test was LEXICAL: a symlink
    # pointing into /tmp (or onto a tmpfs) carried the NON-volatile name
    # in its path parts, so it passed the check and the snapshot landed
    # on volatile storage.  ``resolve()`` follows the symlink, so the
    # REAL target is what is judged.
    try:
        resolved = resolved.resolve()
    except (OSError, ValueError, RuntimeError):
        # An unresolvable path cannot be proven durable — it is refused
        # by the caller (the publisher counts the failure and says so).
        return "the path could not be resolved to a durable location"
    parts = resolved.parts
    if FORBIDDEN_COMPONENT in parts:
        return (
            "the path is under a %s/ directory — release retention deletes "
            "it (wi-1ca84e44)" % FORBIDDEN_COMPONENT
        )
    tmp_roots = [Path("/tmp"), Path(tempfile.gettempdir())]
    probe = VOLATILE_MOUNT_PROBE
    if probe is not None:
        try:
            if probe(resolved):
                return "the path is on a RAM-backed (tmpfs) mount"
        except Exception as probe_exc:  # noqa: BLE001 — never breaks the check
            # ── fix cluster C2 ──
            # "The probe is unavailable" is NOT a pass: an UNKNOWN
            # volatility answer must be a WARN, never a silent accept.
            logger.warning(
                "ram-guard: the volatile-mount probe FAILED (%s: %s) — the "
                "path's volatility is UNKNOWN; the /tmp + releases/ rules "
                "still apply",
                type(probe_exc).__name__,
                probe_exc,
            )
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
    2. ``<install_root>/.agents/shared/state/state.json``
       where ``<install_root>`` is the ancestor containing ``releases/``;
    3. ``<data_dir>/.agents/shared/state/state.json``;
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
        return install_root / STATE_SUBDIR / SNAPSHOT_FILE_NAME
    if data_dir:
        return Path(data_dir).expanduser() / STATE_SUBDIR / SNAPSHOT_FILE_NAME
    return None


def resolve_channel_dir(
    configured: Optional[str] = None,
    *,
    module_file: Optional[Path] = None,
    data_dir: Optional[str] = None,
) -> Optional[Path]:
    """The CHANNEL DIRECTORY — the seam's location for BOTH members.

    Fix cluster F1 (item 4e): the snapshot and the event ledger live in
    ONE directory (``.agents/shared/state/``), owned by the shared
    observer channel.  ``configured`` now names the **DIRECTORY** (the
    file name is the seam's), so the two members can never be split
    across two directories by an operator typo.
    """
    if configured:
        return Path(configured).expanduser()
    here = Path(module_file) if module_file else Path(__file__)
    install_root = _find_install_root(here)
    if install_root is None:
        try:
            install_root = _find_install_root(Path.cwd())
        except OSError:
            install_root = None
    if install_root is not None:
        return install_root / STATE_SUBDIR
    if data_dir:
        return Path(data_dir).expanduser() / STATE_SUBDIR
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
        channel: Any = None,
        boot_epoch: Optional[int] = None,
        instance_id: str = "",
        interval_seconds: float = 5.0,
        clock=time.time,
    ) -> None:
        self._path = Path(path) if path is not None else None
        #: The INJECTED shared-channel writer (the seam's
        #: ``ObserverChannel``).  ``None`` ⇒ the degraded mode: the
        #: publisher's own atomic write, with the SAME discipline.  The
        #: import freeze (arch §7) forbids the package importing
        #: ``daemon/``, so the seam arrives by injection at the
        #: composition root.
        self._channel = channel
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
        if self._channel is not None:
            # The SHARED CHANNEL's writer — its atomic replace, its
            # advisory lock and its metadata-only shape check.  Its
            # refusal is authoritative (a volatile path is refused by
            # the seam too).
            try:
                result = self._channel.write_snapshot(document)
            except Exception as exc:  # noqa: BLE001 — never raises into the guard
                self._publish_failures += 1
                logger.error(
                    "ram-guard: the budget snapshot could not be written "
                    "through the shared channel (%s) — the observer's "
                    "read-side is degraded",
                    type(exc).__name__,
                )
                return False
            if not bool(result):
                self._publish_failures += 1
                logger.error(
                    "ram-guard: the shared channel REFUSED the budget "
                    "snapshot (%s) — the observer's read-side is degraded; "
                    "the enforcement path is unaffected",
                    getattr(result, "reason", "unknown"),
                )
                return False
            self._published = True
            self._last_published_at = self._clock()
            return True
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
    "SNAPSHOT_FILE_NAME",
    "STATE_SUBDIR",
    "set_volatile_mount_probe",
    "resolve_channel_dir",
    "resolve_snapshot_path",
    "volatile_path_reason",
]
