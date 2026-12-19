"""Port occupancy: tri-state lookup, identity pre-check, and kill-by-port (D5).

The kill path is SAFE BY CONSTRUCTION (E12): the only socket ever touched is
the listener on MY declared port, identified by pid + starttime + inode, and
every signal is preceded by a fresh re-verification because the audit row →
signal span crosses a DB commit (W1a: PID reuse).

Three layers, each independently testable (injectable ``proc_root`` — no real
processes, no real signals; the ladder takes ``kill_fn``/``sleep_fn``/``clock``):

1. :func:`listener_inodes_for_port` — a THIN strict parser over
   ``<proc_root>/net/tcp`` + ``tcp6`` LISTEN rows (port_holder has none).
   TRI-STATE (W1b): if EITHER table is absent/unparseable the answer is
   ``unreadable`` — fail closed, NEVER "no inodes ⇒ the port is free".
   Address is deliberately NOT part of the match: a wildcard ``0.0.0.0:P``,
   a specific ``<bind>:P`` and a dual-stack ``:::P`` row are ALL occupants
   of MY port.
2. :func:`probe_occupants` — composes the tri-state lookup with the canonical
   keyword-form ``find_listener_holders(proc_root, port=..., exclude_pid=...)``
   and ``attribute_install_dir``, producing per-holder
   :class:`OccupantSnapshot` records. Inodes present + holders empty ⇒ an
   occupant we cannot resolve (foreign uid / EACCES on ``fd``) ⇒
   ``holders_unresolvable=True`` ⇒ REFUSE, never start into it.
3. :func:`terminate_by_port` — the ladder: guards (unreadable / unresolvable /
   foreign ⇒ REFUSE before any signal) → re-verify → SIGTERM → poll the port
   free for ``grace_s`` → re-verify → SIGKILL → poll ``verify_s``. Still held
   ⇒ ``port-still-occupied`` (the caller must NOT start).

Identity is decided by NORMALISED CONTAINMENT (E12): ``attribute_install_dir``
returns the RELEASE dir (``releases/<ver>/``) while the self identity is the
INSTALL root, so an attribution whose parent is ``releases`` is normalised to
the install root and OURS ⇔ it lies under the caller's self root.

No raw cmdline is ever retained: the audit surface gets a sha256 fingerprint
of the raw ``/proc/<pid>/cmdline`` bytes plus ``argv0`` (secrets risk — argv
is scrubbed by policy, D8).
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import signal
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Optional

from daemon.services.port_holder import (
    _read_fd_links,
    attribute_install_dir,
    find_listener_holders,
)
from daemon.services.port_ownership import _read_starttime_in

#: TCP LISTEN state token in /proc/net/tcp{,6}.
_TCP_LISTEN_STATE = "0A"

#: The table header's first token.
_TABLE_HEADER_TOKEN = "sl"

#: Attribution "<unreadable>" sentinel from port_holder.
_UNREADABLE = "<unreadable>"

#: ``/proc/<pid>/cgroup`` unified-hierarchy line prefix.
_CGROUP_UNIFIED_PREFIX = "0"

#: Default poll cadence for the ladder windows (Phase-0 measured teardown
#: is ≈0.16–0.27 s — a 0.25 s cadence is well inside both windows).
DEFAULT_POLL_INTERVAL_S = 0.25


# ---------------------------------------------------------------------------
# Tri-state inode lookup
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InodeLookup:
    """The tri-state answer for "does anything LISTEN on this port?".

    ``state="unreadable"`` ⇒ the tables could not be read/parsed — the
    caller REFUSES (never "empty ⇒ free"). ``state="ok"`` with an empty
    ``inodes`` set ⇒ the port genuinely has no listener.
    """

    state: str  # "ok" | "unreadable"
    inodes: frozenset[str]
    detail: str = ""


def _read_table_rows(path: Path) -> Optional[list[tuple[int, str, str]]]:
    """Parse one /proc/net table into (port_int, state, inode) rows.

    ``None`` ⇒ the table is absent, empty or structurally unparseable
    (fail-closed tri-state). A structurally unparseable table is one with
    no ``sl`` header line or a data line that cannot yield a hex local port
    — the kernel format is fixed, so this is a strong signal.
    """
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None
    if not text.strip():
        return None
    rows: list[tuple[int, str, str]] = []
    saw_header = False
    for line in text.splitlines():
        trimmed = line.strip()
        if not trimmed:
            continue
        parts = trimmed.split()
        if parts[0] == _TABLE_HEADER_TOKEN:
            saw_header = True
            continue
        if len(parts) < 10:
            return None
        local_address = parts[1]
        if ":" not in local_address:
            return None
        try:
            port_dec = int(local_address.rsplit(":", 1)[-1], 16)
        except ValueError:
            return None
        rows.append((port_dec, parts[3].upper(), parts[9]))
    if not saw_header:
        return None
    return rows


def listener_inodes_for_port(proc_root: str | Path = "/proc", port: int = 0) -> InodeLookup:
    """Return the LISTEN inodes on ``port`` — TRI-STATE (see the module docstring).

    NOTE (fail-closed trade-off, pinned by the plan §3/W1b): a host with no
    IPv6 support has no ``net/tcp6`` — this parser then reports
    ``unreadable`` and the ensure REFUSES. That is the intended posture:
    "cannot prove the port is free" must never degrade to "start into it".
    """
    try:
        port_int = int(port)
    except (TypeError, ValueError):
        return InodeLookup("unreadable", frozenset(), f"invalid port {port!r}")
    net_dir = Path(proc_root) / "net"
    inodes: set[str] = set()
    for name in ("tcp", "tcp6"):
        rows = _read_table_rows(net_dir / name)
        if rows is None:
            return InodeLookup(
                "unreadable",
                frozenset(),
                f"net/{name} absent or unparseable under {proc_root!s} (fail closed)",
            )
        for port_dec, state, inode in rows:
            if state != _TCP_LISTEN_STATE:
                continue
            if port_dec != port_int:
                continue
            if not inode or inode == "0":
                continue
            inodes.add(inode)
    return InodeLookup("ok", frozenset(inodes), f"{len(inodes)} LISTEN inode(s) on port {port_int}")


# ---------------------------------------------------------------------------
# Occupancy probe + identity classification
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OccupantSnapshot:
    """A resolved occupant — audit-shaped, secret-free (no raw cmdline)."""

    pid: int
    starttime: Optional[int] = None
    exe: Optional[str] = None
    cwd: Optional[str] = None
    ppid: Optional[int] = None
    ppid_cmdline_head: Optional[str] = None
    inode: Optional[str] = None
    attribution_raw: Optional[str] = None
    attribution_root_normalised: Optional[str] = None
    cgroup_leaf: Optional[str] = None
    cmdline_sha256: Optional[str] = None
    argv0: Optional[str] = None
    #: ALL LISTEN inodes this pid holds (dual-stack ⇒ two). ``inode`` is the
    #: first of these, kept for backward compatibility.
    inodes: tuple[str, ...] = ()


@dataclass(frozen=True)
class OccupancyResult:
    """The full occupancy answer for ONE port."""

    tables_state: str  # "ok" | "unreadable"
    inodes: frozenset[str]
    holders: tuple[OccupantSnapshot, ...]
    holders_unresolvable: bool
    detail: str = ""
    #: inode → pid for every LISTEN inode a holder pid was proven to own.
    inode_holders: dict[str, int] = field(default_factory=dict)
    #: LISTEN inodes no holder pid could be mapped to (foreign uid / EACCES).
    #: ANY entry ⇒ refuse: a kill would leave the invisible holder listening.
    unresolved_inodes: frozenset[str] = frozenset()


def normalise_attribution_root(raw: Any) -> Optional[str]:
    """Normalise a release-dir attribution to its install root (E12).

    ``attribute_install_dir`` returns the RELEASE dir (``releases/<ver>``);
    the self identity is the INSTALL root. An attribution whose parent
    directory is ``releases`` is therefore mapped to ``parent.parent``;
    anything else is returned as-is. Both sides are ``.resolve()``d so the
    containment check operates on real paths.
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text == _UNREADABLE:
        return None
    try:
        path = Path(text)
    except (TypeError, ValueError):
        return None
    try:
        path = path.resolve()
    except (OSError, RuntimeError):  # pragma: no cover - defensive
        pass
    if path.parent is not None and path.parent.name == "releases":
        try:
            path = path.parent.parent.resolve()
        except (OSError, RuntimeError):  # pragma: no cover - defensive
            path = path.parent.parent
    return str(path)


def is_ours(normalised_root: Optional[str], self_install_root: Any) -> bool:
    """Containment test: does ``normalised_root`` lie under OUR install root?"""
    if normalised_root is None or self_install_root is None:
        return False
    try:
        root = Path(str(normalised_root)).resolve()
        own = Path(str(self_install_root)).resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    try:
        return root.is_relative_to(own)
    except AttributeError:  # pragma: no cover - Python < 3.9 fallback
        try:
            root.relative_to(own)
            return True
        except ValueError:
            return False


def classify_occupant(snapshot: OccupantSnapshot, self_install_root: Any) -> str:
    """Classify an occupant: ``"ours"`` | ``"foreign"`` | ``"unattributable"``.

    Design (D5 table): attribution ``None`` ⇒ ``unattributable`` (killable
    under E8(d), audited ``unattributable``); attributed under OUR root ⇒
    ``ours`` (kill); attributed elsewhere ⇒ ``foreign`` (REFUSE + report —
    the stricter E12 reading, the recommended default).

    An UNRESOLVED self root makes every attributed holder ``foreign`` —
    fail-closed: without our own identity we can never prove ownership, so
    the caller must refuse rather than risk another deployment's satellite.
    """
    root = snapshot.attribution_root_normalised
    if root is None:
        return "unattributable"
    if is_ours(root, self_install_root):
        return "ours"
    return "foreign"


def _str_or_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    try:
        text = str(value)
    except Exception:  # pragma: no cover - defensive
        return None
    return None if text == _UNREADABLE else text


def _cmdline_fingerprint(pid: int, proc_root: str) -> tuple[Optional[str], Optional[str]]:
    """``(sha256(raw cmdline), argv0)`` — NEVER the raw argv itself."""
    try:
        with open(os.path.join(proc_root, str(pid), "cmdline"), "rb") as fh:
            raw = fh.read()
    except (OSError, IOError):
        return None, None
    if not raw:
        return None, None
    argv0_raw = raw.split(b"\0", 1)[0]
    argv0 = argv0_raw.decode("utf-8", errors="replace") or None
    return hashlib.sha256(raw).hexdigest(), argv0


def _cgroup_leaf(pid: int, proc_root: str) -> Optional[str]:
    """The occupant's cgroup path (full leaf path, e.g. the user-bus
    ``.../user.slice/user-1000.slice/user@1000.service/app.slice/<unit>.service``)."""
    try:
        with open(os.path.join(proc_root, str(pid), "cgroup"), "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except (OSError, IOError):
        return None
    fallback: Optional[str] = None
    for line in text.splitlines():
        trimmed = line.strip()
        if not trimmed:
            continue
        parts = trimmed.split(":", 2)
        if len(parts) != 3:
            continue
        path = parts[2].strip()
        if parts[0] == _CGROUP_UNIFIED_PREFIX:
            return path or None
        fallback = path or fallback
    return fallback


def _snapshot_from_holder(holder: Any, proc_root: str) -> OccupantSnapshot:
    attribution_raw = _str_or_none(attribute_install_dir(holder, proc_root))
    cmdline_sha256, argv0 = _cmdline_fingerprint(holder.pid, proc_root)
    inode = getattr(holder, "inode", None)
    return OccupantSnapshot(
        pid=int(holder.pid),
        starttime=holder.starttime,
        exe=_str_or_none(getattr(holder, "exe", None)),
        cwd=_str_or_none(getattr(holder, "cwd", None)),
        ppid=getattr(holder, "ppid", None),
        ppid_cmdline_head=getattr(holder, "ppid_cmdline_head", None),
        inode=inode,
        attribution_raw=attribution_raw,
        attribution_root_normalised=normalise_attribution_root(attribution_raw),
        cgroup_leaf=_cgroup_leaf(holder.pid, proc_root),
        cmdline_sha256=cmdline_sha256,
        argv0=argv0,
        inodes=(inode,) if inode else (),
    )


def _map_inode_holders(
    proc_root: str,
    listen_inodes: frozenset[str],
    holder_pids: Any,
) -> tuple[dict[str, int], frozenset[str]]:
    """``(inode → pid, unresolved inodes)`` by re-reading each holder's fds.

    ``find_listener_holders`` stops at the FIRST matching inode per pid, so a
    dual-stack process (one pid, two LISTEN inodes) is reported with ONE.
    Re-reading the fd links per holder pid recovers EVERY inode it owns; a
    LISTEN inode no pid owns is left unresolved (invisible holder ⇒ refuse).
    """
    mapping: dict[str, int] = {}
    for pid in holder_pids:
        try:
            fd_links = _read_fd_links(pid, proc_root)
        except (OSError, IOError):
            continue
        owned = set()
        for link in fd_links:
            text = str(link)
            if not (text.startswith("socket:[") and text.endswith("]")):
                continue
            owned.add(text[len("socket:[") : -1])
        for inode in sorted(owned & listen_inodes):
            mapping.setdefault(inode, pid)
    unresolved = frozenset(i for i in listen_inodes if i not in mapping)
    return mapping, unresolved


def _with_all_inodes(
    snapshot: OccupantSnapshot, inode_holders: dict[str, int]
) -> OccupantSnapshot:
    """Attach EVERY inode this pid owns to the snapshot (``inode`` first)."""
    owned = sorted(inode for inode, pid in inode_holders.items() if pid == snapshot.pid)
    if snapshot.inode and snapshot.inode in owned:
        owned.remove(snapshot.inode)
        owned.insert(0, snapshot.inode)
    return replace(snapshot, inodes=tuple(owned))


def probe_occupants(
    proc_root: str | Path = "/proc",
    port: int = 0,
    exclude_pid: Optional[int] = None,
) -> OccupancyResult:
    """Probe MY port: tri-state inodes + resolved holders (see module docstring).

    Uses the canonical KEYWORD call form of ``find_listener_holders`` — the
    positional form would bind the port to ``proc_root`` and leave
    ``port=0`` (silently empty on every call).
    """
    try:
        port_int = int(port)
    except (TypeError, ValueError):
        return OccupancyResult("unreadable", frozenset(), (), False, f"invalid port {port!r}")
    proc_root_s = str(proc_root)
    lookup = listener_inodes_for_port(proc_root_s, port=port_int)
    if lookup.state != "ok":
        return OccupancyResult("unreadable", frozenset(), (), False, lookup.detail)

    holder_refs = find_listener_holders(proc_root_s, port=port_int, exclude_pid=exclude_pid)
    listen_inodes = frozenset(lookup.inodes)
    raw_snapshots = sorted(
        (_snapshot_from_holder(ref, proc_root_s) for ref in holder_refs),
        key=lambda h: h.pid,
    )
    inode_holders, unresolved_inodes = _map_inode_holders(
        proc_root_s, listen_inodes, [s.pid for s in raw_snapshots]
    )
    snapshots = tuple(_with_all_inodes(s, inode_holders) for s in raw_snapshots)
    # Per-inode accounting (W1): ANY LISTEN inode without a resolved holder
    # means a kill would leave an invisible holder listening ⇒ refuse.
    unresolvable = bool(listen_inodes) and bool(unresolved_inodes)
    if not listen_inodes:
        detail = f"port {port_int} has no LISTEN inodes"
    elif unresolvable:
        detail = (
            f"{len(unresolved_inodes)} of {len(listen_inodes)} LISTEN inode(s) on port "
            f"{port_int} unresolved: {sorted(unresolved_inodes)} "
            "(foreign uid / unreadable fd) — refuse"
        )
    else:
        detail = f"{len(snapshots)} holder(s) resolved on port {port_int}"
    return OccupancyResult(
        "ok",
        listen_inodes,
        snapshots,
        unresolvable,
        detail,
        inode_holders=inode_holders,
        unresolved_inodes=unresolved_inodes,
    )


def reverify_occupant(
    snapshot: OccupantSnapshot,
    *,
    proc_root: str | Path = "/proc",
    port: int = 0,
) -> bool:
    """Re-verify ``(pid alive, starttime equal, inode still held)`` (W1a).

    Called immediately before EVERY signal — the audit commit in between
    makes PID reuse possible, so a changed identity must STOP the ladder
    with no further signal.
    """
    proc_root_s = str(proc_root)
    if snapshot.inode is None:
        return False  # nothing to anchor on — fail safe
    fresh_starttime = _read_starttime_in(proc_root_s, snapshot.pid)
    if fresh_starttime is None:
        return False  # pid gone (or unreadable — cannot prove liveness)
    if snapshot.starttime is not None and fresh_starttime != snapshot.starttime:
        return False  # pid reuse
    try:
        port_int = int(port)
    except (TypeError, ValueError):
        return False
    for holder in find_listener_holders(proc_root_s, port=port_int):
        if holder.pid != snapshot.pid:
            continue
        if holder.inode != snapshot.inode:
            continue
        if snapshot.starttime is not None and holder.starttime != snapshot.starttime:
            continue
        return True
    return False


# ---------------------------------------------------------------------------
# The ladder (SIGTERM → grace → SIGKILL → verify) — injectable, no real signals
# ---------------------------------------------------------------------------


@dataclass
class TerminationResult:
    """The outcome of one ladder run.

    ``outcome`` vocabulary (this module): ``killed`` | ``no-occupant`` |
    ``refused-occupant`` | ``reverify-failed`` | ``signal-failed`` |
    ``port-still-occupied``. The caller maps it to the audit vocabulary.
    """

    outcome: str
    detail: str = ""
    signal_log: list[dict] = field(default_factory=list)


async def _poll_until_free(
    proc_root: str,
    port: int,
    budget_s: float,
    clock: Callable[[], float],
    sleep_fn: Callable[[float], Any],
    poll_interval_s: float,
    signal_log: list[dict],
) -> bool:
    """Poll the port's LISTEN inodes until free or the budget is spent."""
    started = clock()
    while True:
        lookup = listener_inodes_for_port(proc_root, port=port)
        if lookup.state == "ok" and not lookup.inodes:
            signal_log.append({"step": "poll", "result": "free", "elapsed_s": round(clock() - started, 3)})
            return True
        if clock() - started >= budget_s:
            signal_log.append(
                {
                    "step": "poll",
                    "result": "still-held",
                    "elapsed_s": round(clock() - started, 3),
                    "tables_state": lookup.state,
                    "inodes": sorted(lookup.inodes),
                }
            )
            return False
        await sleep_fn(poll_interval_s)


async def terminate_by_port(
    occupancy: OccupancyResult,
    *,
    port: int,
    proc_root: str | Path = "/proc",
    grace_s: float = 10.0,
    verify_s: float = 5.0,
    kill_fn: Optional[Callable[[int, int], Any]] = None,
    sleep_fn: Callable[[float], Any] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
    self_install_root: Any = None,
    poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
) -> TerminationResult:
    """Terminate the occupant(s) of MY port, safe by construction.

    Guards run BEFORE any signal: unreadable tables, unresolvable holders
    (inodes present, no pid) and FOREIGN occupants all return
    ``refused-occupant`` with an empty signal log. Unattributable
    occupants are killed (E8d) — the caller audits ``unattributable``.

    ``self_install_root`` is used to classify holders (ours vs foreign).
    When it is ``None`` every attributed holder classifies ``foreign``
    (fail-closed — pass the resolved self root). Multiple holders are
    handled in deterministic pid order.
    """
    kill = kill_fn if kill_fn is not None else os.kill
    signal_log: list[dict] = []
    proc_root_s = str(proc_root)
    # M8: mirror the siblings' typed-refusal posture — an un-coercible port
    # is a refusal BEFORE any signal, never a raw exception.
    try:
        port_int = int(port)
    except (TypeError, ValueError):
        signal_log.append({"step": "guard", "result": "port-invalid"})
        return TerminationResult(
            "refused-occupant",
            f"port={port!r} is not an integer port — refuse, no signal",
            signal_log,
        )

    if not isinstance(occupancy, OccupancyResult):
        return TerminationResult("refused-occupant", "occupancy is not an OccupancyResult", signal_log)
    if occupancy.tables_state != "ok":
        signal_log.append({"step": "guard", "result": "tables-unreadable"})
        return TerminationResult("refused-occupant", f"proc tables unreadable: {occupancy.detail}", signal_log)
    if occupancy.unresolved_inodes:
        # Per-inode guard (W1): killing only the resolvable holders would
        # leave the invisible holder listening ⇒ port-still-occupied while
        # our satellite stays down. Refuse BEFORE any signal.
        return TerminationResult(
            "refused-occupant",
            "LISTEN inode(s) without a resolvable holder pid: "
            f"{sorted(occupancy.unresolved_inodes)} — refuse, no signal",
            signal_log,
        )
    if occupancy.holders_unresolvable:
        signal_log.append({"step": "guard", "result": "holders-unresolvable"})
        return TerminationResult(
            "refused-occupant",
            "LISTEN inodes present with no resolvable holder pid — refuse, never start into it",
            signal_log,
        )
    if not occupancy.inodes:
        signal_log.append({"step": "guard", "result": "no-occupant"})
        return TerminationResult("no-occupant", f"port {port_int} has no LISTEN inodes", signal_log)
    if not occupancy.holders:
        # Defensive: inodes non-empty and holders empty should have been
        # flagged unresolvable by the probe — refuse anyway.
        signal_log.append({"step": "guard", "result": "holders-missing"})
        return TerminationResult("refused-occupant", "inodes present but holder list empty", signal_log)

    # Identity guard — FOREIGN refuses BEFORE any signal (stricter E12).
    for holder in occupancy.holders:
        klass = classify_occupant(holder, self_install_root)
        signal_log.append({"step": "classify", "pid": holder.pid, "class": klass})
        if klass == "foreign":
            return TerminationResult(
                "refused-occupant",
                f"foreign occupant pid={holder.pid} attribution={holder.attribution_root_normalised!r} "
                "— refuse, no signal (stricter E12 reading)",
                signal_log,
            )

    holders = sorted(occupancy.holders, key=lambda h: h.pid)

    # SIGTERM each holder, re-verifying immediately before its signal.
    for holder in holders:
        if not reverify_occupant(holder, proc_root=proc_root_s, port=port_int):
            signal_log.append({"step": "reverify-before-term", "pid": holder.pid, "ok": False})
            return TerminationResult(
                "reverify-failed",
                f"holder pid={holder.pid} changed before SIGTERM — no signal",
                signal_log,
            )
        signal_log.append({"step": "reverify-before-term", "pid": holder.pid, "ok": True})
        try:
            kill(holder.pid, signal.SIGTERM)
            signal_log.append({"step": "SIGTERM", "pid": holder.pid, "ok": True})
        except ProcessLookupError:
            signal_log.append({"step": "SIGTERM", "pid": holder.pid, "ok": False, "error": "pid-gone"})
        except OSError as exc:
            signal_log.append({"step": "SIGTERM", "pid": holder.pid, "ok": False, "error": str(exc)})
            return TerminationResult("signal-failed", f"SIGTERM to pid={holder.pid} failed: {exc}", signal_log)

    if await _poll_until_free(proc_root_s, port_int, grace_s, clock, sleep_fn, poll_interval_s, signal_log):
        return TerminationResult("killed", f"port {port_int} free within the SIGTERM grace", signal_log)

    # Still held after the grace: re-verify each holder, then SIGKILL the
    # ones whose identity is unchanged (W1a again — the grace itself is a
    # long span).
    survivors = [
        holder
        for holder in holders
        if reverify_occupant(holder, proc_root=proc_root_s, port=port_int)
    ]
    if not survivors:
        signal_log.append({"step": "reverify-before-kill", "result": "none-survive"})
        return TerminationResult(
            "reverify-failed",
            "port still held but no holder could be re-verified before SIGKILL — no signal",
            signal_log,
        )

    killed_any = False
    for holder in survivors:
        if not reverify_occupant(holder, proc_root=proc_root_s, port=port_int):
            signal_log.append({"step": "reverify-before-kill", "pid": holder.pid, "ok": False})
            continue
        signal_log.append({"step": "reverify-before-kill", "pid": holder.pid, "ok": True})
        try:
            kill(holder.pid, signal.SIGKILL)
            killed_any = True
            signal_log.append({"step": "SIGKILL", "pid": holder.pid, "ok": True})
        except ProcessLookupError:
            signal_log.append({"step": "SIGKILL", "pid": holder.pid, "ok": False, "error": "pid-gone"})
        except OSError as exc:
            signal_log.append({"step": "SIGKILL", "pid": holder.pid, "ok": False, "error": str(exc)})
            return TerminationResult("signal-failed", f"SIGKILL to pid={holder.pid} failed: {exc}", signal_log)
    if not killed_any:
        return TerminationResult(
            "reverify-failed",
            "no re-verified holder remained before SIGKILL — no signal",
            signal_log,
        )

    if await _poll_until_free(proc_root_s, port_int, verify_s, clock, sleep_fn, poll_interval_s, signal_log):
        return TerminationResult("killed", f"port {port_int} free after SIGKILL", signal_log)
    return TerminationResult(
        "port-still-occupied",
        f"port {port_int} still held after SIGKILL + {verify_s}s verify window",
        signal_log,
    )


__all__ = [
    "DEFAULT_POLL_INTERVAL_S",
    "InodeLookup",
    "OccupancyResult",
    "OccupantSnapshot",
    "TerminationResult",
    "classify_occupant",
    "is_ours",
    "listener_inodes_for_port",
    "normalise_attribution_root",
    "probe_occupants",
    "reverify_occupant",
    "terminate_by_port",
]
