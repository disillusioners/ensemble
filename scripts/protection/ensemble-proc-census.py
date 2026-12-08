#!/usr/bin/python3
# ── REPO SOURCE OF TRUTH — mirror of deployed host artifact ─────────────
# Host path: /usr/local/lib/ensemble/ensemble-proc-census.py
#            root:root 0755 (no group/other write) — NEVER under /tmp and
#            NEVER under a user-writable directory (a root-owned unit that
#            executes a daemon-user-writable script is a privilege-escalation
#            path, not a guard).  Pinned by the root-owned 0644 file
#            /usr/local/lib/ensemble/ensemble-proc-census.sha256, verified by
#            the unit's ExecStartPre BEFORE this script runs.  The verifier is
#            a python3 hashlib sha256 computation of the WHOLE installed file
#            against the pin — NOT a platform hash CLI (the house's hash
#            dialect is inverted: the ceremony uses macOS `shasum`, 15 code
#            sites use GNU `sha256sum`, macOS has no `sha256sum` and a minimal
#            Ubuntu may have no `shasum`; an external hash CLI is a FALLBACK
#            ONLY, never the verification path for a pinned artefact).  That
#            verifier FAILS CLOSED: a missing/unreadable script, an unreadable
#            or malformed pin, or a python error all exit non-zero with an
#            explicit "cannot verify the pin" message.  "Cannot verify the pin"
#            is NOT "the pin matched" — a verification path that can be skipped
#            is not a guard.  The digest covers the WHOLE script INCLUDING the
#            platform seam: the seam-selection logic is part of what is
#            pinned, not a Linux-only fragment.
# Commission: D2 privileged census helper — Emperor-approved narrow form
# (Discord 2026-12-08).  Edit HERE, then redeploy — see
# scripts/protection/README.md (deployment map) and
# docs/runbooks/ensemble-proc-census-install.md (handover runbook).
# ────────────────────────────────────────────────────────────────────────
"""ensemble-proc-census.py — the D2 PRIVILEGED CENSUS HELPER (observe-only).

WHAT IT IS.  ONE instrument, ONE capability set, ONE caller.  A root-owned
stdlib-only Python script executed by ONE oneshot systemd unit
(ensemble-proc-census.service, on demand, never boot-enabled) that carries
exactly two ambient capabilities — CAP_SYS_PTRACE and CAP_DAC_READ_SEARCH — so
the reclaim lane's OCCUPANCY census (the /proc leg: Close Gate S4 in
docs/runbooks/stage-tree-lifecycle.md; the held/unheld axis in
scripts/maintenance/retire_stage_trees.sh) can read the cwd / exe / fd links
of ROOT-owned processes that are UNREADABLE under the daemon's uid.

WHY IT EXISTS (measured, not believed).  Under the daemon's uid the census is
BLIND: the Close Gate read 240 of 270 /proc/<pid>/cwd links as unreadable, and an
independent census read 264 /proc dirs with 29 cwd resolvable and ~205 environ
denied — i.e. both measured ~89% blind.  A LATER unprivileged smoke (2026-12-08
06:58Z-07:31Z) reported only 55-63 unreadable cwd links: the two figures count
DIFFERENT things (a cwd LINK read vs a whole /proc dir's cwd resolution, over
different process mixes) and are NOT reconciled (design doc 11.5 records the open
item).  THEREFORE THE BLIND POPULATION IS A LIVE VARIABLE, NOT A CONSTANT: this
instrument does not carry a blind-population figure as a fact.  It RESOLVES whatever
is unreadable at run time and REFUSES if anything remains unreadable, and the receipt
NAMES the per-run unreadable/vanished counts (proc_census.unreadable_*,
proc_census.vanished_count).  The blind population is mostly root-owned system
services and the house's own privileged tooling — exactly the processes that could
be holding a path.
Under that blindness the gate REFUSES every non-keep tree, so the authorized
class (~40 GiB across 28 stage trees; a six-tree closable pool of
8,282,187,578 B apparent) is never retired.  POK stage-gate-03: "a privileged
scan or a documented uid-mismatch ruling is required" — this IS the privileged
scan.  POK stage-gate-02: the OWNERSHIP leg reads ENSEMBLE_WT_CENSUS; this
helper serves the OCCUPANCY leg and BINDS the ownership census by sha256.

WHAT IT DOES (two legs, both read-only):
  (a) the /proc census the unprivileged gate cannot complete — for every live
      pid: cmdline, cwd and exe (readlink), every fd/* target (readlink),
      environ READABILITY (never its content), start-time ticks (PID
      identity), uid, gid, ppid, state.  The scanner EXCLUDES itself and its
      descendants (POK stage-gate-04: a scanner that counts itself blocks its
      own verdict).
  (b) the LIVE holder/writer sampler DURING the window — two samples (t0, t1)
      --window seconds apart, because a post-hoc sampler cannot reconstruct a
      holder that has exited.  Holder claims are PATH-RESOLVED (a path, never
      an inode): socket / pipe / anon_inode targets are COUNTED, never claimed
      as a path.

OUTPUT: ONE structured JSON receipt — stdout (→ journal) AND a root-owned file
under the RuntimeDirectory (default /run/ensemble-proc-census/ — tmpfs, NOT the disk
volume: see ZERO SCRATCH below).  The receipt's FIRST keys are the completeness
assertion `complete(rows=N)` and the boolean — asserted BEFORE any verdict (the holder
list) is read.  The receipt carries: unit name; `census_source` + `source_fidelity`
(the platform seam — see below); the capability set as executed; this script's own
sha256 AND the pin verdict (sha-drift / pin-unverifiable); the ownership census
generated_at + sha256 of its content; the completeness assertion; path-resolved
holder claims; the df DELTA per filesystem (never a per-path du sum — shared inodes
double-count).

ZERO SCRATCH — THE CENSUS WRITES ZERO BYTES TO THE DISK VOLUME (REV-3).  The
volume this host runs on is tight and volatile (84-94% used across 2026-12-08), so a
census that wrote a receipt to /var/lib would be a write the operator might not be
able to afford.  The receipt store is therefore a RuntimeDirectory on tmpfs:
/run/ensemble-proc-census/ (systemd creates it root:ensemble-admins 0750 and removes
it when the unit stops; the durable copy of the same receipt is the journal's stdout
capture, and the receipt is re-derivable by re-running).  The instrument writes
NOTHING ELSE: no temp file, no staging, no scratch, no __pycache__ (the unit sets
PYTHONDONTWRITEBYTECODE=1 and the ExecStartPre verifier runs with -B).  The two files
the RECLAIM LANE writes (ownership census rows, candidate realpaths) are INPUTS, not
scratch — they live in the daemon user's own 0700 dir and are read-only here (see the
design doc §4 for why they do not move to /run).

UNKNOWN IS NOT NONE (REV-9).  "no holder found" is a VERDICT and only a COMPLETE,
BLOCKING-fidelity, non-stale census can produce one.  The receipt therefore carries
`occupancy_status` ("proven" | "unproven") and `holders_known` (true | false) beside
the holder list: a proven-empty census carries complete=true +
occupancy_status="proven" + holders_known=true + source_fidelity="blocking"; an
incomplete, advisory or stale one carries occupancy_status="unproven" +
holders_known=false, and its (possibly empty) holder list is an UNKNOWN wearing the
shape of a clean reading — the same house disease as the frozen-at-birth detector
blindness and the phantom blockers.

FAIL-CLOSED, AND THE REFUSAL IS STRUCTURED (REV-6).  If completeness cannot be
asserted — a required capability missing, a live pid whose cwd / exe / cmdline / fd
is unreadable, a vanished population beyond the declared tolerance, no ownership
census, no candidate list, a drifted or UNVERIFIABLE pin — the receipt says
complete=false, names the reason, and the process EXITS NON-ZERO (3).  It NEVER falls
back to "no holder found".  `refuse_reasons` is a LIST OF OBJECTS, not bare strings:
`[{"check": "<named check>", "detail": "<what was observed>"}]`.  A receipt that
says "refused" without the failing check NAME is a receipt the next operator has to
re-derive.  The check vocabulary is CLOSED and is the same vocabulary the reclaim
lane refuses with (design doc §8): helper-absent · unit-missing · trigger-denied ·
pin-unverifiable · sha-drift · capability-missing · boundary-degraded ·
census-incomplete · candidates-incomplete · source-unavailable ·
occupancy-unproven · proc-unreadable · proc-vanished · scan-aborted ·
census-stale · receipt-write-failed · unexpected-error.  The retire decision stays
with the retire gate; this helper only supplies evidence for it.  A census is
evidence for an allow-list, never a licence.

OBSERVE ONLY.  No writes outside its own receipt store (the receipt plus the
bounded retention of its own older receipts).  No deletions, no
modifications, no tree is ever touched: it reads /proc links, the two input
files, and statvfs on the candidate filesystems.  It never opens a file under
a candidate, never reads environ CONTENT, never reads an fd's content.

INTERPRETER — ABSOLUTE PATH (REV-2).  The shebang is `#!/usr/bin/python3`, NOT
`/usr/bin/env python3`: PATH-dependent behaviour in a privileged, root-owned
artefact is a needless variable (the unit's ExecStart= the script directly, so
the shebang is the interpreter contract).  The script is PROVEN TO PARSE under
that interpreter without writing anything — `python3 -m py_compile` is NOT used
(it writes __pycache__ onto a volume that is 84-94% used); the proof is
`/usr/bin/python3 -c "import ast,sys; ast.parse(open(p).read(), p)"`.  House
precedent for why this matters: `disk_sweep_fence.sh` declares `#!/bin/sh` while
carrying bashisms, and fails to parse on Ubuntu where /bin/sh is dash — a helper
that fails to parse under the privileged path fails OPEN at the worst possible
moment.

THREAT MODEL — THE SUDO POSTURE IS DISCLOSED, NOT ASSUMED (REV-10).  On THIS
host the daemon user `nea` holds `(ALL) NOPASSWD: ALL` (verified twice read-only
on 2026-12-08: `sudo -n -l` and `sudo -n -l -U nea`).  THEREFORE the premise
"a compromised daemon user cannot become root" is FALSE HERE.  The polkit
narrowing, the capability bounding set and the pin check are DEFENSE-IN-DEPTH
AGAINST A NON-SUDO-COMPROMISED DAEMON — not against a sudo-capable one: a
sudo-capable `nea` bypasses the trigger, the pin check and the bounding set
entirely.  Narrowing `nea`'s sudo is a SEPARATE, OPERATOR-LEVEL DECISION and is
outside this package.  What this package actually guarantees is the narrower
thing it really does: a census run THROUGH THE UNIT is observe-only, capped at
two capabilities, pinned, and sandboxed — whatever ran before it did.

PROTECTED PATHS.  The deny-list below (PROTECTED_PREFIXES / PROTECTED_NAMES /
PROTECTED_SUFFIXES) is the ONLY place those names appear in this instrument: a
candidate or holder claim under those prefixes is DROPPED and COUNTED, never
stat'ed, never written to the receipt.  Those paths are NOT this helper's
business and the retire decision never sees them.

PLATFORM SEAM — `CensusSource` (portability seam map class-D finding, job df2866c2).
  The source of the "held" signal sits behind ONE named interface that is IN THIS
  FILE (the sha256 pin covers the WHOLE script including the seam — a platform
  source added as a loose import or an env-selected file is exactly the drift the
  pin exists to refuse):  `CensusSource` (below) → `census_source_linux()` is the
  IMPLEMENTED, BLOCKING-fidelity source (`/proc` cwd/exe/fd readlink under
  CAP_SYS_PTRACE + CAP_DAC_READ_SEARCH); `census_source_macos()` is the DOCUMENTED,
  NOT-IMPLEMENTED seam — on darwin it reports `census_source=macos-unimplemented`,
  `source_fidelity="advisory"`, `source_available=false`, `source_error="…"`,
  `complete=false` and exits non-zero, never a silent empty holder list.  Why the
  split exists: the named-helper-unit closure solves LINUX ONLY, and the Emperor has
  ruled macOS a SUPPORTED PRODUCTION NEST at service level; a census that hard-codes
  /proc would make a macOS nest's retire lane PERMANENTLY a no-op (its volume a
  one-way ratchet) instead of temporarily blocked.  FIDELITY ASYMMETRY (decides
  safety): the house's macOS idiom `lsof -a -p PID -d cwd` / `ps`
  (scripts/stop-ensemble.sh:489,498) sees a process's CWD only — a process holding a
  file open NOT as its cwd is INVISIBLE to it, while the Linux /proc oracle sees any
  open fd pointing at the path.  A macOS oracle of that shape CAN miss a holder, and
  a missed holder means freeing something alive (the double-writer hazard).  LEADER
  RULING (binding): the macOS oracle is ADVISORY-ONLY-AND-ESCALATE — it may NEVER be
  the blocking axis for retire-by-rule; an advisory-fidelity census is "occupancy NOT
  proven" ⇒ refuse to retire + surface to the operator (the same fail-closed path as
  helper-absent / incomplete).  The receipt therefore carries `census_source` and
  `source_fidelity`; the reclaim lane asserts BOTH `complete(rows=N)` AND
  `source_fidelity == "blocking"` BEFORE reading any verdict.

  `source_fidelity` IS A CLOSED VOCABULARY (REV-5): EXACTLY "blocking" | "advisory".
  There is NO third value.  The value space being closed and small is what makes the
  lane's assertion `source_fidelity == "blocking"` a real fence.  UNAVAILABILITY IS
  NOT A THIRD FIDELITY: an absent/unimplemented source reports
  source_fidelity="advisory" + source_available=false + source_error="…"; the
  refusal then rides the source-unavailable / occupancy-unproven checks, not on an
  invented fidelity value.  FIDELITY_VALUES (below) is the single source of truth
  and a source declaring anything else is refused.

LANGUAGE: Python 3 stdlib — the repo's instrument convention
(scripts/maintenance/disk_reclaim_eligibility.py, disk_inflight_detector.py,
scripts/upgrade/journal_read.py "stdlib-only template").  No subprocess, no
network, no third-party import, so the unit's SystemCallFilter stays at
@default @basic-io @file-system @signal + ioctl.

Usage (the unit runs it with NO arguments):
  ensemble-proc-census.py [--census FILE] [--candidates FILE]
      [--state-dir DIR] [--window SECONDS] [--ttl SECONDS]
      [--max-vanished N] [--keep-days N] [--no-write]
Exit: 0 complete · 3 incomplete (fail-closed) · 2 usage · 1 unexpected error.
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import signal
import sys
import time
from datetime import datetime, timezone

SCHEMA = "ensemble-proc-census/v1"
#: 1.1.0 — REV-1/2/3/4/5/6/9/10/11 revision pass over 1.0.0.  The RECEIPT CONTRACT
#: CHANGED SHAPE in 1.1.0: `refuse_reasons` is now a list of OBJECTS
#: ({"check", "detail"}) instead of bare strings, and the receipt gained
#: `occupancy_status` / `holders_known` / `pin`.  v1 was never CONSUMED (the
#: lane-side code does not exist yet — design doc §5 is a specification), so the
#: contract was finalised in place rather than forked; consumers MUST read
#: refuse_reasons[i].check / refuse_reasons[i].detail.
INSTRUMENT_VERSION = "1.1.0"
#: EXACTLY TWO values (REV-5) — the value space is closed and small on purpose:
#: the lane's `source_fidelity == "blocking"` assertion is only a real fence if
#: there is no third, exotic value.  Unavailability is NOT a fidelity value.
FIDELITY_BLOCKING = "blocking"
FIDELITY_ADVISORY = "advisory"
FIDELITY_VALUES = (FIDELITY_BLOCKING, FIDELITY_ADVISORY)
#: The CLOSED refusal-check vocabulary (REV-6).  The reclaim lane refuses with
#: the SAME names, so a receipt reader and the lane speak one language.
REFUSE_CHECKS = (
    "helper-absent",        # the instrument is not installed / not invocable
    "unit-missing",         # the unit is not installed or not loaded
    "trigger-denied",       # polkit (or sudoers) refused the start
    "pin-unverifiable",     # the pin file is unreadable / malformed / no digest
    "sha-drift",            # the installed bytes differ from the pin
    "capability-missing",   # a required capability is not effective
    "boundary-degraded",    # not under the unit / NNP off / seccomp off / wider set
    "census-incomplete",    # the ownership census is absent/empty/unreadable
    "candidates-incomplete",  # the candidate list is absent/empty/unreadable
    "source-unavailable",   # this platform has no runnable census source
    "occupancy-unproven",   # the source's fidelity is advisory ⇒ occupancy NOT proven
    "proc-unreadable",      # live pids with unreadable cwd/exe/cmdline/fd
    "proc-vanished",        # vanished population beyond tolerance / pid reuse
    "scan-aborted",         # SIGTERM/SIGINT mid-scan (e.g. TimeoutStartSec)
    "census-stale",         # the ownership census is older than the TTL
    "receipt-write-failed",  # the receipt could not be persisted
    "unexpected-error",     # an unexpected exception
)
UNIT_NAME = "ensemble-proc-census.service"
HOST_PATH = "/usr/local/lib/ensemble/ensemble-proc-census.py"
PIN_PATH = "/usr/local/lib/ensemble/ensemble-proc-census.sha256"

#: EXACTLY the capabilities the reads below need — see read_by_read() in the
#: header of the unit file.  Nothing else is in the bounding set.
REQUIRED_CAPS = ("CAP_SYS_PTRACE", "CAP_DAC_READ_SEARCH")

DEFAULT_CENSUS = os.environ.get("ENSEMBLE_PROC_CENSUS", "")
DEFAULT_CANDIDATES = os.environ.get("ENSEMBLE_PROC_CENSUS_CANDIDATES", "")
DEFAULT_STATE_DIR = os.environ.get(
    "ENSEMBLE_PROC_CENSUS_STATE_DIR", "/run/ensemble-proc-census")
DEFAULT_WINDOW_S = 3.0
DEFAULT_TTL_S = 300
DEFAULT_MAX_VANISHED = 128
DEFAULT_KEEP_DAYS = 30
MAX_CMDLINE_CHARS = 400
MAX_VANISHED_LISTED = 64
PROC_ROOT = "/proc"
#: the class lives under /home on this host — always part of the df leg.
HOME_FS_PROBE = "/home"

# PROTECTED — the only place these names appear in this instrument.
PROTECTED_PREFIXES = ("/home/nea/reclaim-archive",)
PROTECTED_NAMES = ("system.img",)
PROTECTED_SUFFIXES = (".qcow2",)

EXIT_COMPLETE = 0
EXIT_UNEXPECTED = 1
EXIT_USAGE = 2
EXIT_INCOMPLETE = 3

CAP_NAMES = {
    0: "CAP_CHOWN", 1: "CAP_DAC_OVERRIDE", 2: "CAP_DAC_READ_SEARCH",
    3: "CAP_FOWNER", 4: "CAP_FSETID", 5: "CAP_KILL", 6: "CAP_SETGID",
    7: "CAP_SETUID", 8: "CAP_SETPCAP", 9: "CAP_LINUX_IMMUTABLE",
    10: "CAP_NET_BIND_SERVICE", 11: "CAP_NET_BROADCAST", 12: "CAP_NET_ADMIN",
    13: "CAP_NET_RAW", 14: "CAP_IPC_LOCK", 15: "CAP_IPC_OWNER",
    16: "CAP_SYS_MODULE", 17: "CAP_SYS_RAWIO", 18: "CAP_SYS_CHROOT",
    19: "CAP_SYS_PTRACE", 20: "CAP_SYS_PACCT", 21: "CAP_SYS_ADMIN",
    22: "CAP_SYS_BOOT", 23: "CAP_SYS_NICE", 24: "CAP_SYS_RESOURCE",
    25: "CAP_SYS_TIME", 26: "CAP_SYS_TTY_CONFIG", 27: "CAP_MKNOD",
    28: "CAP_LEASE", 29: "CAP_AUDIT_WRITE", 30: "CAP_AUDIT_CONTROL",
    31: "CAP_SETFCAP", 32: "CAP_MAC_OVERRIDE", 33: "CAP_MAC_ADMIN",
    34: "CAP_SYSLOG", 35: "CAP_WAKE_ALARM", 36: "CAP_BLOCK_SUSPEND",
    37: "CAP_AUDIT_READ", 38: "CAP_PERFMON", 39: "CAP_BPF",
    40: "CAP_CHECKPOINT_RESTORE",
}

PF_KTHREAD = 0x00200000  # /proc/<pid>/stat flags (field 9)

ABORT = {"signal": None}


class CensusAborted(Exception):
    """Raised from the signal handler so the finally-path can still write an
    incomplete receipt (a timeout is a fail-closed event, never a silent one)."""


class CensusSourceUnavailable(RuntimeError):
    """A platform source was asked to sample although it is not available.  Only
    the unimplemented / unsupported sources raise it — main() refuses BEFORE
    sampling, so this is a belt-and-braces guard against a silent empty table."""


# ─────────────────────────────────────────────────────────────────────────────
# THE PLATFORM SEAM — CensusSource (job df2866c2, class-D finding)
#
# The "held" signal has ONE named interface, defined IN THIS FILE so the sha256
# pin covers the seam together with the implementation (a platform source added
# as a loose import or an env-selected file is exactly the drift the pin refuses).
# Selection is by sys.platform inside select_census_source() — NEVER by an
# environment variable, NEVER by an external file.
#
#   fidelity = "blocking"        the oracle sees every open fd pointing at a
#                                candidate (cwd AND arbitrary fds): a complete
#                                census may BLOCK a retirement (the Linux /proc
#                                source).
#   fidelity = "advisory"        the oracle can MISS a holder (a file held open
#                                but not as cwd): may inform, NEVER block —
#                                the lane treats it as "occupancy NOT proven",
#                                refuses to retire and escalates (leader ruling).
#
# THAT IS THE WHOLE VOCABULARY (REV-5): exactly {blocking, advisory}.  There is
# NO third value — in particular there is no "unimplemented" fidelity.  A seam
# that exists but cannot run reports fidelity="advisory" TOGETHER WITH
# source_available=false and source_error="…"; unavailability stays visible
# through those two fields, not through an invented fidelity value.  A source
# declaring a fidelity outside FIDELITY_VALUES is REFUSED (select_census_source
# raises) — the value space is closed in code, not only in prose.
#
# The macOS seam is documented, NOT implemented (the D2 grant is Linux-scoped):
# see MacosCensusSource for exactly what an implementation would need.
# ─────────────────────────────────────────────────────────────────────────────


class CensusSource:
    """NAMED INTERFACE for the source of the occupancy ("held") signal."""

    #: receipt `census_source` — e.g. "linux-proc", "macos-unimplemented"
    name: str = "abstract"
    #: receipt `source_fidelity` — EXACTLY "blocking" | "advisory" (closed
    #: vocabulary, FIDELITY_VALUES).  The base default is "advisory": a source
    #: that has not declared itself blocking may never block a retirement.
    fidelity: str = FIDELITY_ADVISORY
    platform: str = "abstract"

    def available(self) -> tuple[bool, str | None]:
        """(is this source runnable HERE, why not)."""
        return False, "abstract-source"

    def identity(self) -> dict[str, object]:
        """The privileged boundary AS EXECUTED (platform-specific)."""
        raise CensusSourceUnavailable(self.name)

    def self_exclusion(self) -> dict[int, list[int]]:
        """Own pid + descendants, by the platform's parent graph (POK stage-gate-04)."""
        raise CensusSourceUnavailable(self.name)

    def sample(self, candidates: list[str], excluded: set[int], label: str,
               protected_dropped: dict[str, int]) -> dict[str, object]:
        """ONE sample of the whole process table.  Must never return an empty
        table silently for an unimplemented source — raise instead."""
        raise CensusSourceUnavailable(self.name)


def select_census_source(platform: str | None = None) -> CensusSource:
    """THE dispatch — by platform NAME, in-file, no env, no external file."""
    plat = platform or sys.platform
    src: CensusSource
    if plat.startswith("linux"):
        src = LinuxProcCensusSource()
    elif plat == "darwin":
        src = MacosCensusSource()
    else:
        src = UnsupportedPlatformCensusSource(plat)
    if src.fidelity not in FIDELITY_VALUES:
        # the value space is closed IN CODE (REV-5): a source that declares a
        # third fidelity is REFUSED, never silently downgraded to "advisory"
        # (a silent downgrade would hide the defect) and never accepted
        raise CensusSourceUnavailable(
            f"{src.name}: illegal source_fidelity {src.fidelity!r} — the closed "
            f"vocabulary is {', '.join(FIDELITY_VALUES)}")
    return src


def census_source_linux() -> "LinuxProcCensusSource":
    """The IMPLEMENTED source (kept as a named function per the seam map)."""
    return LinuxProcCensusSource()


def census_source_macos() -> "MacosCensusSource":
    """The DOCUMENTED, NOT-IMPLEMENTED seam (kept as a named function per the
    seam map).  Returns the refusing stub — never an advisory sampler."""
    return MacosCensusSource()


# ─────────────────────────────────────────────────────────────────────────────
# small helpers
# ─────────────────────────────────────────────────────────────────────────────


def utc_iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if ts is None else ts,
                                  tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def sha256_file(path: str) -> tuple[str | None, str | None]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 16), b""):
                h.update(chunk)
        return h.hexdigest(), None
    except OSError as exc:
        return None, f"{type(exc).__name__}:{exc.errno}:{exc.strerror}"


def verify_pin(self_sha: str | None) -> tuple[str | None, str, str | None]:
    """THE PIN VERDICT, as RECEIPT EVIDENCE (REV-1/REV-6).

    NOT THE ENFORCEMENT.  The enforcement is the unit's `ExecStartPre=`, an
    EXTERNAL verifier (python3 + hashlib) that runs BEFORE this script starts —
    a drifted script checking itself proves nothing.  This helper exists so the
    RECEIPT can SHOW the verdict (sha-drift / pin-unverifiable) and the lane
    does not have to re-derive it.

    THE INVARIANT: "cannot verify the pin" is NOT "the pin matched".  A missing
    file, an unreadable file, a malformed digest or an unreadable instrument all
    yield status="unverifiable" (or "drift") — NEVER "match".  The digest covers
    the WHOLE script INCLUDING the platform seam: the seam-selection logic is
    part of what is pinned, not a Linux-only fragment.

    Returns (expected_sha256 | None, status, error) with status in
    {"match", "drift", "unverifiable"}.
    """
    try:
        with open(PIN_PATH, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except OSError as exc:
        return None, "unverifiable", f"{type(exc).__name__}:{exc.errno}:{exc.strerror}"
    fields = raw.split()
    if not fields:
        return None, "unverifiable", "pin file is empty"
    expected = fields[0].strip().lower()
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        return None, "unverifiable", f"malformed pin digest: {expected[:80]!r}"
    if len(fields) > 1 and fields[1].lstrip("*") != HOST_PATH:
        # the pin must name THIS artefact — a pin pointing elsewhere is not a
        # pin for this file
        return expected, "unverifiable", f"pin names {fields[1]!r}, expected {HOST_PATH!r}"
    if self_sha is None:
        return expected, "unverifiable", "instrument digest could not be computed"
    if expected != self_sha.strip().lower():
        return expected, "drift", f"expected {expected}, observed {self_sha}"
    return expected, "match", None


def eprint(*a) -> None:
    print(*a, file=sys.stderr)


def is_protected(path: str) -> bool:
    """The deny-list: a path under a protected prefix, or carrying a protected
    basename/suffix.  Such a path is DROPPED and COUNTED — never stat'ed."""
    p = path.rstrip("/")
    for prefix in PROTECTED_PREFIXES:
        if p == prefix.rstrip("/") or p.startswith(prefix.rstrip("/") + "/"):
            return True
    base = os.path.basename(p)
    if base in PROTECTED_NAMES:
        return True
    return base.endswith(PROTECTED_SUFFIXES)


def path_within(child: str, parent: str) -> bool:
    """Boundary-anchored (a sibling sharing the prefix is NOT a hit)."""
    c = child.rstrip("/") or "/"
    p = parent.rstrip("/") or "/"
    return c == p or c.startswith(p + "/")


# ─────────────────────────────────────────────────────────────────────────────
# redaction — the receipt is readable by the daemon user; cmdlines can carry
# secrets on argv.  Redact by construction, not by trust.
# ─────────────────────────────────────────────────────────────────────────────

_SECRET_KEY = re.compile(
    r"(?i)(?:^|[^a-z0-9])(pass(?:word|wd)?|pwd|secret|token|api[-_]?key|apikey|"
    r"access[-_]?key|private[-_]?key|client[-_]?secret|credential|creds?|"
    r"auth(?:orization)?|bearer|session[-_]?id|cookie|signature|sig|key|salt|"
    r"otp|pin)(?:$|[^a-z0-9])"
)
_SECRET_FLAG = re.compile(
    r"(?i)^--?[a-z0-9_-]*(pass(?:word|wd)?|pwd|secret|token|api[-_]?key|apikey|"
    r"access[-_]?key|private[-_]?key|client[-_]?secret|credential|creds?|"
    r"auth(?:orization)?|bearer|session[-_]?id|cookie|signature|key|salt|otp|pin)$"
)
_SHORT_SECRET_FLAG = re.compile(r"^-[pP]\S+$")  # mysql-style `-p<value>` — identity is not lost (exe/cwd carry it)
_KEY_VALUE = re.compile(r"^([^=:\s]{1,64})[=:](.+)$", re.S)
_OPAQUE = re.compile(r"^[A-Za-z0-9_\-\+/=]{32,}$")
_PROVIDER_KEY = re.compile(r"^sk-[A-Za-z0-9_-]{16,}$")
_JWT = re.compile(r"^eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*$")
_URL_USERINFO = re.compile(r"(://)[^/@\s]+:[^/@\s]+@")


def _looks_secret_key(key: str) -> bool:
    return bool(_SECRET_KEY.search(key)) or bool(_SECRET_FLAG.match(key))


def redact_token(tok: str) -> str:
    if not tok:
        return tok
    for prefix in PROTECTED_PREFIXES:
        if prefix.rstrip("/") in tok:
            tok = tok.replace(prefix.rstrip("/"), "<protected-path>")
    for name in PROTECTED_NAMES:
        tok = tok.replace(name, "<protected-name>")
    m = _KEY_VALUE.match(tok)
    if m and _looks_secret_key(m.group(1)):
        return f"{m.group(1)}=<redacted>"
    if _URL_USERINFO.search(tok):
        return _URL_USERINFO.sub(r"\1<redacted>@", tok)
    if _SHORT_SECRET_FLAG.match(tok):
        return "-p<redacted>"
    if _PROVIDER_KEY.match(tok):
        return "<redacted-key>"
    if _OPAQUE.match(tok) and re.search(r"[0-9]", tok) and re.search(r"[A-Za-z]", tok):
        return "<redacted-opaque>"
    if _JWT.match(tok):
        return "<redacted-jwt>"
    return tok


def redact_cmdline(raw: bytes) -> str:
    parts = [p.decode("utf-8", "replace") for p in raw.split(b"\x00") if p]
    out: list[str] = []
    skip_next = False
    for i, tok in enumerate(parts):
        if skip_next:
            skip_next = False
            out.append("<redacted>" if not tok.startswith("-") else redact_token(tok))
            continue
        if _SECRET_FLAG.match(tok) and i + 1 < len(parts) and not parts[i + 1].startswith("-"):
            out.append(tok)
            skip_next = True
            continue
        out.append(redact_token(tok))
    text = " ".join(out)
    if len(text) > MAX_CMDLINE_CHARS:
        text = text[:MAX_CMDLINE_CHARS] + f" [...truncated,{len(text)}chars]"
    return text


# ─────────────────────────────────────────────────────────────────────────────
# /proc readers
# ─────────────────────────────────────────────────────────────────────────────


def read_status(pid_dir: str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        with open(os.path.join(pid_dir, "status"), "rb") as fh:
            data = fh.read().decode("utf-8", "replace")
    except OSError:
        return out
    for line in data.splitlines():
        if ":" not in line:
            continue
        k, _, v = line.partition(":")
        out.setdefault(k.strip(), v.strip())
    return out


def parse_stat(pid_dir: str) -> dict[str, object] | None:
    """ppid / state / flags / start ticks from /proc/<pid>/stat (the same
    parse the decision core's _read_process_start_time uses: field 22 is the
    start time, which makes a PID an IDENTITY)."""
    try:
        with open(os.path.join(pid_dir, "stat"), "rb") as fh:
            raw = fh.read().decode("utf-8", "replace")
    except (OSError, ValueError):
        return None
    close = raw.rfind(")")
    if close == -1:
        return None
    head = raw[:close].split("(", 1)
    fields = raw[close + 2:].split()
    if len(fields) < 20:
        return None
    try:
        ppid = int(fields[1])
        flags = int(fields[6], 16)
        start = float(fields[19])
    except ValueError:
        return None
    return {"pid": int(head[0].strip()) if head[0].strip().isdigit() else None,
            "comm": head[1] if len(head) > 1 else "",
            "state": fields[0], "ppid": ppid, "flags": flags,
            "start_ticks": start,
            "kthread": bool(flags & PF_KTHREAD)}


def readlink_classified(link: str) -> tuple[str | None, str | None, bool]:
    """readlink() → (target, outcome, deleted).  outcome ∈ None | vanished |
    unreadable | nodata (kernel thread: no cwd/exe at all)."""
    try:
        target = os.readlink(link)
    except FileNotFoundError:
        return None, "vanished", False
    except ProcessLookupError:
        return None, "vanished", False
    except PermissionError:
        return None, "unreadable", False
    except OSError as exc:
        if exc.errno in (errno.ESRCH, errno.ENOENT):
            return None, "vanished", False
        if exc.errno == errno.EACCES:
            return None, "unreadable", False
        return None, "unreadable", False
    deleted = target.endswith(" (deleted)")
    if deleted:
        target = target[: -len(" (deleted)")]
    return target, None, deleted


def environ_readable(pid_dir: str) -> bool | None:
    """A readability PROBE — open() only, the content is never read."""
    try:
        fd = os.open(os.path.join(pid_dir, "environ"), os.O_RDONLY)
    except FileNotFoundError:
        return None
    except ProcessLookupError:
        return None
    except OSError:
        return False
    os.close(fd)
    return True


SPECIAL_TARGET = re.compile(r"^[a-z_]+:\[\d+\]$")


def list_fds(pid_dir: str) -> dict[str, object]:
    out: dict[str, object] = {"fd_count": 0, "fd_unreadable": 0, "fd_vanished": 0,
                              "fd_special": 0, "fd_other": 0,
                              "file_paths": [],  # [(fd_no, path, deleted)]
                              "fd_dir_unreadable": False, "fd_link_errors": 0}
    fd_dir = os.path.join(pid_dir, "fd")
    try:
        entries = os.listdir(fd_dir)
    except (FileNotFoundError, ProcessLookupError):
        out["fd_vanished"] = -1  # the process exited mid-scan
        return out
    except PermissionError:
        out["fd_dir_unreadable"] = True
        return out
    except OSError as exc:
        if exc.errno == errno.EACCES:
            out["fd_dir_unreadable"] = True
        else:
            out["fd_link_errors"] += 1
        return out
    file_paths: list[tuple[int, str, bool]] = []
    for entry in entries:
        if not entry.isdigit():
            continue
        out["fd_count"] += 1
        try:
            target = os.readlink(os.path.join(fd_dir, entry))
        except (FileNotFoundError, ProcessLookupError):
            out["fd_vanished"] += 1  # fd closed between listdir and readlink — a race
            continue
        except PermissionError:
            out["fd_unreadable"] += 1
            continue
        except OSError:
            out["fd_link_errors"] += 1
            continue
        if target.startswith("/"):
            deleted = target.endswith(" (deleted)")
            file_paths.append((int(entry),
                               target[: -len(" (deleted)")] if deleted else target,
                               deleted))
        elif SPECIAL_TARGET.match(target):
            out["fd_special"] += 1  # socket / pipe / anon_inode / eventfd … — never a path claim
        else:
            out["fd_other"] += 1
    out["file_paths"] = file_paths
    return out


def list_pids() -> list[int]:
    try:
        return sorted(int(e) for e in os.listdir(PROC_ROOT) if e.isdigit())
    except OSError as exc:
        raise RuntimeError(f"proc-listdir-failed:{type(exc).__name__}:{exc.errno}") from exc


def self_and_descendants() -> dict[int, list[int]]:
    """Own pid + every descendant, by the ppid graph (POK stage-gate-04: the
    scanner must not count itself or its own children)."""
    me = os.getpid()
    parents: dict[int, int] = {}
    for pid in list_pids():
        st = parse_stat(os.path.join(PROC_ROOT, str(pid)))
        if st is not None and st.get("ppid") is not None:
            parents[pid] = int(st["ppid"])  # type: ignore[arg-type]
    excluded = {me}
    changed = True
    while changed:
        changed = False
        for pid, ppid in parents.items():
            if ppid in excluded and pid not in excluded:
                excluded.add(pid)
                changed = True
    tree: dict[int, list[int]] = {}
    for pid in excluded:
        ppid = parents.get(pid, -1)
        tree.setdefault(ppid, []).append(pid)
    return tree


def sample(candidates: list[str], excluded: set[int], label: str,
           protected_dropped: dict[str, int]) -> dict[str, object]:
    """ONE sample of the whole /proc table (the census the gate cannot read)."""
    t_start = time.time()
    rows: dict[int, dict[str, object]] = {}
    unreadable = {"cwd": [], "exe": [], "cmdline": [], "fd": []}
    environ_denied = 0
    environ_absent = 0
    vanished: list[int] = []
    holders: list[dict[str, object]] = []
    special_total = 0
    present = 0
    for pid in list_pids():
        if pid in excluded:
            continue
        present += 1
        pid_dir = os.path.join(PROC_ROOT, str(pid))
        st = parse_stat(pid_dir)
        status = read_status(pid_dir)
        if st is None and not status:
            # nothing at all could be read — the process is gone (or the pid
            # dir vanished between listdir and the reads)
            vanished.append(pid)
            continue
        state = (st or {}).get("state") or (status.get("State", "?")[:1])
        ppid = int((st or {}).get("ppid") or status.get("PPid") or 0)
        kthread = bool((st or {}).get("kthread"))
        start_ticks = (st or {}).get("start_ticks")
        uid_s = status.get("Uid", "").split()
        gid_s = status.get("Gid", "").split()
        uid = int(uid_s[0]) if uid_s and uid_s[0].isdigit() else -1
        gid = int(gid_s[0]) if gid_s and gid_s[0].isdigit() else -1
        kind = "kernel-thread" if kthread else ("zombie" if state == "Z" else "process")

        # cmdline
        cmdline = ""
        try:
            with open(os.path.join(pid_dir, "cmdline"), "rb") as fh:
                cmdline = redact_cmdline(fh.read())
        except FileNotFoundError:
            pass  # kernel threads / zombies have no cmdline
        except ProcessLookupError:
            vanished.append(pid)
            continue
        except PermissionError:
            unreadable["cmdline"].append(pid)
        except OSError as exc:
            if exc.errno == errno.EACCES:
                unreadable["cmdline"].append(pid)
            elif exc.errno == errno.ESRCH:
                vanished.append(pid)
                continue
            else:
                unreadable["cmdline"].append(pid)

        # cwd / exe
        cwd, cwd_err, cwd_deleted = readlink_classified(os.path.join(pid_dir, "cwd"))
        exe, exe_err, exe_deleted = readlink_classified(os.path.join(pid_dir, "exe"))
        if cwd_err == "vanished" or exe_err == "vanished":
            if kind == "process":
                # a live process always has a cwd; a vanished link means the
                # process exited mid-scan
                vanished.append(pid)
                continue
        if cwd_err == "unreadable" and kind == "process":
            unreadable["cwd"].append(pid)
        if exe_err == "unreadable" and kind == "process":
            unreadable["exe"].append(pid)
        root, root_err, _ = readlink_classified(os.path.join(pid_dir, "root"))
        namespaced = bool(root) and root != "/"

        # environ — a readability probe only
        er = environ_readable(pid_dir)
        if er is False:
            environ_denied += 1
        elif er is None:
            environ_absent += 1

        # fds
        fds = list_fds(pid_dir)
        if fds["fd_dir_unreadable"] and kind == "process":
            unreadable["fd"].append(pid)
        special_total += int(fds["fd_special"])

        # holder claims — PATH-RESOLVED against the candidate set (a path,
        # never an inode: socket/pipe/anon targets were counted above, never
        # claimed)
        fd_targets: list[tuple[int, str, bool]] = fds["file_paths"]  # type: ignore[assignment]

        def consider(kindc: str, target: str | None, deleted: bool,
                     fd_no: int | None) -> None:
            if not target:
                return
            if is_protected(target):
                protected_dropped["holder_claims"] += 1
                return
            for cand in candidates:
                if path_within(target, cand):
                    holders.append({
                        "pid": pid, "ppid": ppid, "uid": uid, "kind": kindc,
                        "path": target, "candidate": cand, "fd": fd_no,
                        "deleted": deleted, "sample": label,
                        "resolved_from": f"readlink:/proc/{pid}/{kindc}"
                        + (f"/{fd_no}" if fd_no is not None else ""),
                        "exe": exe, "cmdline": cmdline,
                        "start_ticks": start_ticks, "namespaced": namespaced,
                    })
                    return

        consider("cwd", cwd, cwd_deleted, None)
        consider("exe", exe, exe_deleted, None)
        for fd_no, fpath, deleted in fd_targets:
            consider("fd", fpath, deleted, fd_no)
        rows[pid] = {
            "pid": pid, "ppid": ppid, "uid": uid, "gid": gid, "state": state,
            "kind": kind, "start_ticks": start_ticks, "cmdline": cmdline,
            "cwd": cwd, "exe": exe, "exe_deleted": exe_deleted,
            "cwd_deleted": cwd_deleted, "environ_readable": er,
            "fd_count": fds["fd_count"], "fd_unreadable": fds["fd_unreadable"],
            "fd_vanished": fds["fd_vanished"], "fd_special": fds["fd_special"],
            "fd_other": fds["fd_other"], "fd_dir_unreadable": fds["fd_dir_unreadable"],
            "open_file_count": len(fd_targets),
            "open_paths": [p for _, p, _ in fd_targets if any(
                path_within(p, c) for c in candidates)],
            "namespaced": namespaced, "samples": label,
        }
    return {
        "label": label, "t": utc_iso(t_start), "rows": rows, "present": present,
        "unreadable": unreadable, "environ_denied": environ_denied,
        "environ_absent": environ_absent, "vanished": sorted(set(vanished)),
        "holders": holders, "fd_special_total": special_total,
    }


# ─────────────────────────────────────────────────────────────────────────────
# self identity (the privileged boundary AS EXECUTED — recorded, not assumed)
# ─────────────────────────────────────────────────────────────────────────────


def cap_mask_to_names(mask: int) -> list[str]:
    return [CAP_NAMES[b] for b in sorted(CAP_NAMES) if mask & (1 << b)]


def self_identity() -> dict[str, object]:
    status = read_status(os.path.join(PROC_ROOT, "self"))
    eff = int(status.get("CapEff", "0"), 16)
    prm = int(status.get("CapPrm", "0"), 16)
    bnd = int(status.get("CapBnd", "0"), 16)
    # Which systemd unit is THIS process running under?  Read from the cgroup,
    # never from the environment (INVOCATION_ID is inherited by any child of a
    # unit and is therefore spoofable context; the cgroup is kernel truth).
    cgroup_unit = None
    try:
        with open(os.path.join(PROC_ROOT, "self", "cgroup"), "rb") as fh:
            for line in fh.read().decode("utf-8", "replace").splitlines():
                if line.startswith("0::"):
                    cgroup_unit = line[3:].strip().lstrip("/")
    except OSError:
        cgroup_unit = None
    under_unit = bool(cgroup_unit) and cgroup_unit.endswith("/" + UNIT_NAME)
    return {
        "uid": os.getuid(), "gid": os.getgid(), "euid": os.geteuid(),
        "pid": os.getpid(), "invocation_id": os.environ.get("INVOCATION_ID"),
        "cgroup_unit": cgroup_unit, "under_unit": under_unit,
        "unit_expected": UNIT_NAME,
        "no_new_privs": status.get("NoNewPrivs", "?"),
        "seccomp": status.get("Seccomp", "?"),
        "seccomp_modes": {"0": "disabled", "1": "strict", "2": "filter"}.get(
            status.get("Seccomp", ""), "unknown"),
        "capabilities": {
            "required": list(REQUIRED_CAPS),
            "effective": cap_mask_to_names(eff),
            "permitted": cap_mask_to_names(prm),
            "bounding": cap_mask_to_names(bnd),
            "missing": [c for c in REQUIRED_CAPS
                        if c not in cap_mask_to_names(eff)],
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# CensusSource implementations (the seam's two sides)
# ─────────────────────────────────────────────────────────────────────────────


class LinuxProcCensusSource(CensusSource):
    """THE IMPLEMENTED, BLOCKING-FIDELITY SOURCE: /proc under
    CAP_SYS_PTRACE + CAP_DAC_READ_SEARCH.

    Sees, for every live pid: cwd, exe and EVERY open fd pointing at a path —
    so a process holding a candidate file open from ANY cwd is a holder.  That
    is why this source's complete census may BLOCK a retirement.
    """

    name = "linux-proc"
    fidelity = FIDELITY_BLOCKING
    platform = "linux"

    def available(self) -> tuple[bool, str | None]:
        if not sys.platform.startswith("linux"):
            return False, f"not-linux(sys.platform={sys.platform})"
        try:
            os.listdir(PROC_ROOT)
        except OSError as exc:
            return False, f"proc-unreadable:{type(exc).__name__}:{exc.errno}"
        return True, None

    def identity(self) -> dict[str, object]:
        return self_identity()

    def self_exclusion(self) -> dict[int, list[int]]:
        return self_and_descendants()

    def sample(self, candidates: list[str], excluded: set[int], label: str,
               protected_dropped: dict[str, int]) -> dict[str, object]:
        return sample(candidates, excluded, label, protected_dropped)


class MacosCensusSource(CensusSource):
    """THE DOCUMENTED, NOT-IMPLEMENTED SEAM — refuses, never samples.

    WHY IT EXISTS: the portability seam map (class-D finding, job df2866c2)
    measured that the named-helper-unit closure solves LINUX ONLY while macOS
    is a ruled SUPPORTED PRODUCTION NEST.  A census that hard-codes /proc would
    make a macOS nest's retire lane PERMANENTLY a no-op — its volume a one-way
    ratchet — instead of temporarily blocked.  So the interface exists from day
    one; the implementation is the portability lane's.

    WHAT A macOS IMPLEMENTATION WOULD NEED (not delivered here — the D2 grant
    is Linux-scoped):
      * PRIVILEGE MODEL — there is no CAP_SYS_PTRACE on darwin.  Reading other
        users' process details needs root (uid 0) or an entitled helper; the
        boundary is a launchd LAUNCHDAEMON (the house's com.ensemble.* plist
        shape under scripts/), not a systemd unit, and its "ExecStartPre" is a
        sha check inside the plist's ProgramArguments (the pin must keep
        covering the WHOLE script including this seam).
      * THE HOUSE IDIOM — `lsof -a -p PID -d cwd` and `ps -axo pid=,comm=,args=`
        (scripts/stop-ensemble.sh:489,498) resolve a process's CWD.  That is
        ADVISORY fidelity: a process holding a file open NOT as its cwd is
        INVISIBLE, while the Linux oracle sees any open fd pointing at the path.
      * A BLOCKING macOS oracle would need fd enumeration — `lsof -p PID` for
        all fds (slow; lsof can stall on network mounts) or a compiled helper on
        proc_pidinfo(PROC_PIDLISTFDS) + proc_pidfdinfo(PROC_PIDFDVNODEPATHINFO)
        + proc_pidinfo(PROC_PIDVNODEPATHINFO) (the darwin analog of
        readlink /proc/<pid>/fd/N and /proc/<pid>/cwd), as root.
      * THE LEADER RULING until then: a macOS oracle is ADVISORY-ONLY-AND-
        ESCALATE — it may NEVER be the blocking axis for retire-by-rule.  An
        advisory census is "occupancy NOT proven" ⇒ the reclaim lane refuses to
        retire and surfaces to the operator (the same fail-closed path as
        helper-absent / incomplete).  Reclaim/retire does not exist on macOS
        until a blocking source lands; that is stated plainly, not hidden.

    THIS STUB: on darwin the receipt says census_source=macos-unimplemented,
    source_fidelity="advisory" (the closed vocabulary has NO third value),
    source_available=false, source_error="<why>", complete=false and the process
    exits non-zero — never a silent empty holder list.
    """

    name = "macos-unimplemented"
    fidelity = FIDELITY_ADVISORY
    platform = "darwin"

    def available(self) -> tuple[bool, str | None]:
        return False, ("macos seam documented, NOT implemented (D2 grant is "
                       "Linux-scoped; portability lane owns it) — see MacosCensusSource")

    def identity(self) -> dict[str, object]:
        # shape-compatible with the Linux block, semantically EMPTY: there is no
        # capability model here and nothing was executed under privilege
        return {"uid": os.getuid(), "gid": os.getgid(), "euid": os.geteuid(),
                "pid": os.getpid(), "invocation_id": os.environ.get("INVOCATION_ID"),
                "cgroup_unit": None, "under_unit": False, "unit_expected": UNIT_NAME,
                "no_new_privs": None, "seccomp": None, "seccomp_modes": "n/a",
                "capabilities": {"required": [], "effective": [], "permitted": [],
                                 "bounding": [], "missing": []}}

    def self_exclusion(self) -> dict[int, list[int]]:
        return {}

    def sample(self, candidates: list[str], excluded: set[int], label: str,
               protected_dropped: dict[str, int]) -> dict[str, object]:
        raise CensusSourceUnavailable(
            f"{self.name}: refusing to sample — a macOS census is not implemented "
            "and an empty table would read as 'no holder found'")


class UnsupportedPlatformCensusSource(CensusSource):
    """Any other platform: the seam holds, the run is incomplete."""

    platform = "unknown"

    def __init__(self, platform: str) -> None:
        self.platform = platform
        self.name = f"unsupported-platform({platform})"

    fidelity = FIDELITY_ADVISORY

    def available(self) -> tuple[bool, str | None]:
        return False, f"no-census-source-for-platform:{self.platform}"

    def identity(self) -> dict[str, object]:
        return MacosCensusSource().identity()

    def self_exclusion(self) -> dict[int, list[int]]:
        return {}

    def sample(self, candidates: list[str], excluded: set[int], label: str,
               protected_dropped: dict[str, int]) -> dict[str, object]:
        raise CensusSourceUnavailable(self.name)


# ─────────────────────────────────────────────────────────────────────────────
# inputs: the ownership census (bound by sha256) and the candidate list
# ─────────────────────────────────────────────────────────────────────────────


def load_census(path: str) -> dict[str, object]:
    """ENSEMBLE_WT_CENSUS rows — the OWNERSHIP leg's input (POK stage-gate-02:
    completeness is COVERAGE, `census_read_is_complete = bool(rows)`), here
    only READ, HASHED and COUNTED; the retire gate interprets the verdicts."""
    out: dict[str, object] = {"path": path or None, "generated_at": None,
                              "sha256": None, "bytes": None, "rows": None,
                              "mtime_epoch": None,
                              "assertion": None, "complete": False, "error": None}
    if not path:
        out["error"] = "no-census-source"
        out["assertion"] = "incomplete(rows=0,reason=no-census-source)"
        return out
    try:
        st = os.stat(path)
        with open(path, "rb") as fh:
            raw = fh.read()
        loaded = json.loads(raw.decode("utf-8"))
    except OSError as exc:
        out["error"] = f"census-unreadable:{type(exc).__name__}:{exc.errno}"
        out["assertion"] = f"incomplete(rows=0,reason={out['error']})"
        return out
    except (ValueError, UnicodeDecodeError) as exc:
        out["error"] = f"census-not-json:{type(exc).__name__}"
        out["assertion"] = f"incomplete(rows=0,reason={out['error']})"
        return out
    if not isinstance(loaded, dict):
        out["error"] = "census-not-a-json-object"
        out["assertion"] = "incomplete(rows=0,reason=census-not-a-json-object)"
        return out
    rows = len(loaded)
    out.update({
        "generated_at": utc_iso(st.st_mtime), "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw), "rows": rows, "complete": rows > 0,
        "mtime_epoch": st.st_mtime,
        "assertion": (f"complete(rows={rows})" if rows > 0
                      else "incomplete(rows=0,reason=empty-read)"),
        "paths": sorted({str(v.get("path")) for v in loaded.values()
                         if isinstance(v, dict) and v.get("path")}),
    })
    return out


def load_candidates(path: str) -> dict[str, object]:
    """One realpath per line — the trees the retire gate is about to judge,
    written by the lane from `git worktree list --porcelain`.  The gate asserts
    set-equality against its own enumeration, so a short list is REFUSED
    there, never trusted here."""
    out: dict[str, object] = {"path": path or None, "sha256": None, "rows": None,
                              "complete": False, "paths": [], "dropped_protected": [],
                              "error": None}
    if not path:
        out["error"] = "no-candidate-list"
        return out
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        out["error"] = f"candidates-unreadable:{type(exc).__name__}:{exc.errno}"
        return out
    out["sha256"] = hashlib.sha256(raw).hexdigest()
    paths: list[str] = []
    dropped: list[str] = []
    for line in raw.decode("utf-8", "replace").splitlines():
        p = line.strip()
        if not p or p.startswith("#"):
            continue
        if is_protected(p):
            dropped.append(p)  # never stat'ed — recorded only by its protected prefix
            continue
        paths.append(p)
    out["paths"] = sorted(set(paths))
    out["rows"] = len(out["paths"])
    out["dropped_protected"] = [("<protected>" + os.path.basename(p)) for p in dropped]
    out["complete"] = bool(paths)
    return out


# ─────────────────────────────────────────────────────────────────────────────
# the df leg — statvfs per FILESYSTEM (device), before/after across the window
# ─────────────────────────────────────────────────────────────────────────────


def mount_table() -> dict[str, tuple[str, str]]:
    """major:minor → (source, target) from THIS process's mountinfo."""
    table: dict[str, tuple[str, str]] = {}
    try:
        with open(os.path.join(PROC_ROOT, "self", "mountinfo"), "rb") as fh:
            data = fh.read().decode("utf-8", "replace")
    except OSError:
        return table
    for line in data.splitlines():
        try:
            left, right = line.split(" - ", 1)
            fields = left.split()
            src = right.split()
        except ValueError:
            continue
        if len(fields) < 5 or len(src) < 2:
            continue
        table.setdefault(fields[2], (src[1], fields[4]))
    return table


def fs_snapshot(probe_paths: list[str]) -> dict[str, object]:
    """df snapshots for the relevant filesystems — deduplicated by device.
    NEVER a per-path du sum: shared inodes double-count (POK disk-du-01).

    THE REPORTING DUTY (front door, 2026-12-08): the numbers that matter are
    VOLUME-LEVEL — free bytes before/after and the TRUE used/size ratio.  df's
    Use% is NOT reported as the ratio because df rounds it UP (and its
    denominator is used+avail, not size); the exact ratio is carried here as a
    float plus a 2-dp rendering that does not round up.  Any APPARENT size
    quoted anywhere is an UPPER BOUND inflated by shared inodes — the house
    precedent: 826 MB of the pnpm node_modules was shared with the store, so a
    1.60 GB apparent figure freed only 759 MB."""
    mounts = mount_table()
    out: dict[str, object] = {"at": utc_iso(), "filesystems": [], "errors": []}
    seen: dict[str, dict[str, object]] = {}
    for p in probe_paths:
        if not p or is_protected(p):
            continue
        try:
            st = os.stat(p)
            sv = os.statvfs(p)
        except OSError as exc:
            out["errors"].append({"path": p, "error": f"{type(exc).__name__}:{exc.errno}"})
            continue
        key = f"{os.major(st.st_dev)}:{os.minor(st.st_dev)}"
        if key in seen:
            seen[key]["probes"].append(p)  # type: ignore[union-attr]
            continue
        frsize = sv.f_frsize or sv.f_bsize
        # ── statvfs field provenance (REV-4) ────────────────────────────────────
        #   f_blocks  — total blocks in the filesystem
        #   f_bfree   — free blocks, INCLUDING the root reserve
        #   f_bavail  — free blocks AVAILABLE TO UNPRIVILEGED processes; this is
        #               the number the reclaim lane can actually spend
        # EXCLUSIVE BLOCKS = f_blocks - f_bfree: the blocks this filesystem's
        # CONTENTS consume, counted ONCE.  It is deliberately NOT a per-path sum:
        # a per-path `du` double-counts shared inodes (house precedent: 826 MB of
        # the pnpm node_modules was shared with the store — a 1.60 GB apparent
        # figure freed only 759 MB), so the exclusive-block count is the only
        # honest volume-level figure and the only one the lane may credit.
        total_blocks = sv.f_blocks
        free_blocks = sv.f_bfree
        avail_blocks = sv.f_bavail
        exclusive_blocks = total_blocks - free_blocks
        total = frsize * total_blocks
        free = frsize * free_blocks
        avail = frsize * avail_blocks
        used = frsize * exclusive_blocks
        reserve = frsize * max(0, free_blocks - avail_blocks)
        ratio = (used / total) if total else 0.0
        source, target = mounts.get(key, ("", ""))
        seen[key] = {
            "device": key, "source": source, "target": target,
            "probes": [p],
            "block_size_bytes": frsize,
            "total_blocks": total_blocks, "free_blocks": free_blocks,
            "avail_blocks": avail_blocks, "exclusive_blocks": exclusive_blocks,
            "root_reserve_bytes": reserve,
            "statvfs_fields_used": ["f_blocks", "f_bfree", "f_bavail",
                                     "f_frsize", "f_bsize"],
            "total_bytes": total, "free_bytes": free,
            "used_bytes": used, "avail_bytes": avail,
            "used_ratio": round(ratio, 6),
            "used_ratio_pct_exact": f"{ratio * 100:.2f}%",
            "used_ratio_pct_df_base_no_roundup": (
                f"{(used / (used + avail) * 100) if (used + avail) else 0.0:.2f}%"),
            "files_total": sv.f_files, "files_free": sv.f_ffree,
        }
    out["filesystems"] = list(seen.values())
    return out


def fs_delta(before: dict[str, object], after: dict[str, object]) -> list[dict[str, object]]:
    """The VOLUME-LEVEL delta: free bytes before/after, the AVAIL bytes
    (f_bavail — what the UNPRIVILEGED reclaim lane can actually spend) and the
    true used/size ratio before/after.  `free_delta_bytes` > 0 means bytes were
    actually freed on that volume.  No per-path du sum appears here — a per-path
    sum double-counts shared inodes and would over-credit the reclaim.  The
    block-level figures (exclusive_blocks = f_blocks - f_bfree) are the same
    accounting in blocks, which is the unit the kernel actually accounts in."""
    b = {f["device"]: f for f in before["filesystems"]}  # type: ignore[index,union-attr]
    a = {f["device"]: f for f in after["filesystems"]}   # type: ignore[index,union-attr]
    delta: list[dict[str, object]] = []
    for dev in sorted(set(b) | set(a)):
        fb, fa = b.get(dev), a.get(dev)
        ref = fa or fb
        delta.append({
            "device": dev, "target": (ref or {}).get("target"),
            "source": (ref or {}).get("source"),
            "free_before_bytes": fb["free_bytes"] if fb else None,  # type: ignore[index]
            "free_after_bytes": fa["free_bytes"] if fa else None,  # type: ignore[index]
            "free_delta_bytes": (fa["free_bytes"] - fb["free_bytes"])  # type: ignore[index]
            if (fb and fa) else None,
            "avail_before_bytes": fb["avail_bytes"] if fb else None,  # type: ignore[index]
            "avail_after_bytes": fa["avail_bytes"] if fa else None,  # type: ignore[index]
            "avail_delta_bytes": (fa["avail_bytes"] - fb["avail_bytes"])  # type: ignore[index]
            if (fb and fa) else None,
            "used_before_bytes": fb["used_bytes"] if fb else None,  # type: ignore[index]
            "used_after_bytes": fa["used_bytes"] if fa else None,  # type: ignore[index]
            "used_delta_bytes": (fa["used_bytes"] - fb["used_bytes"])  # type: ignore[index]
            if (fb and fa) else None,
            "exclusive_blocks_before": fb["exclusive_blocks"] if fb else None,  # type: ignore[index]
            "exclusive_blocks_after": fa["exclusive_blocks"] if fa else None,  # type: ignore[index]
            "exclusive_blocks_delta": (fa["exclusive_blocks"] - fb["exclusive_blocks"])  # type: ignore[index]
            if (fb and fa) else None,
            "root_reserve_bytes": (ref or {}).get("root_reserve_bytes"),
            "used_ratio_before": fb["used_ratio"] if fb else None,  # type: ignore[index]
            "used_ratio_after": fa["used_ratio"] if fa else None,  # type: ignore[index]
            "used_ratio_pct_exact_before": fb["used_ratio_pct_exact"] if fb else None,  # type: ignore[index]
            "used_ratio_pct_exact_after": fa["used_ratio_pct_exact"] if fa else None,  # type: ignore[index]
            "total_bytes": (ref or {}).get("total_bytes"),
        })
    return delta


# ─────────────────────────────────────────────────────────────────────────────
# receipt store — root-owned, group-readable by ensemble-admins, bounded
# ─────────────────────────────────────────────────────────────────────────────


def write_receipt(receipt: dict[str, object], state_dir: str, keep_days: int,
                  invocation: str | None) -> dict[str, object]:
    out: dict[str, object] = {"dir": state_dir, "file": None, "latest": None, "error": None,
                              "pruned": 0}
    try:
        os.makedirs(state_dir, mode=0o750, exist_ok=True)
        os.chmod(state_dir, 0o750)  # UMask=0077 masks makedirs mode to 0700
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        inv = (invocation or "noinvocation")[:8]
        final = os.path.join(state_dir, f"receipt-{stamp}-{inv}.json")
        payload = json.dumps(receipt, indent=1, sort_keys=False) + "\n"
        for name in (final, os.path.join(state_dir, "latest.json")):
            tmp = f"{name}.tmp-{os.getpid()}"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.chmod(tmp, 0o640)
            os.replace(tmp, name)
        out["file"] = final
        out["latest"] = os.path.join(state_dir, "latest.json")
        if keep_days > 0:
            cutoff = time.time() - keep_days * 86400
            for entry in os.listdir(state_dir):
                if not (entry.startswith("receipt-") and entry.endswith(".json")):
                    continue
                fp = os.path.join(state_dir, entry)
                try:
                    if os.stat(fp).st_mtime < cutoff:
                        os.unlink(fp)
                        out["pruned"] += 1
                except OSError:
                    pass
    except OSError as exc:
        out["error"] = f"receipt-write-failed:{type(exc).__name__}:{exc.errno}:{exc.strerror}"
    return out


# ─────────────────────────────────────────────────────────────────────────────
# main
# ─────────────────────────────────────────────────────────────────────────────


def parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="ensemble-proc-census.py",
                                 description="D2 privileged census helper (observe-only).")
    ap.add_argument("--census", default=DEFAULT_CENSUS,
                    help="ownership census JSON (ENSEMBLE_WT_CENSUS rows) — bound by sha256")
    ap.add_argument("--candidates", default=DEFAULT_CANDIDATES,
                    help="newline-separated candidate realpaths the gate will judge")
    ap.add_argument("--state-dir", default=DEFAULT_STATE_DIR)
    ap.add_argument("--window", type=float, default=DEFAULT_WINDOW_S,
                    help="seconds between the two holder samples (default 3.0)")
    ap.add_argument("--ttl", type=int, default=DEFAULT_TTL_S,
                    help="receipt validity after t1, seconds (default 300)")
    ap.add_argument("--max-vanished", type=int, default=DEFAULT_MAX_VANISHED,
                    help="declared tolerance for processes that exited mid-scan (default 128)")
    ap.add_argument("--keep-days", type=int, default=DEFAULT_KEEP_DAYS,
                    help="retention of own receipts, days (0 = never prune; default 30)")
    ap.add_argument("--no-write", action="store_true", help="stdout only — write nothing")
    return ap.parse_args(argv)


def _on_signal(signum, _frame):  # noqa: ANN001
    ABORT["signal"] = signum
    raise CensusAborted(f"signal:{signum}")


def merge_holders(a: list[dict[str, object]], b: list[dict[str, object]]) -> list[dict[str, object]]:
    """One claim per (pid, start_ticks, kind, path, fd) seen in EITHER sample,
    stamped with the samples it appeared in — a holder seen at t0 only is still
    a holder that existed during the window (never dropped because it exited)."""
    merged: dict[tuple[object, ...], dict[str, object]] = {}
    for h in a + b:
        key = (h["pid"], h["start_ticks"], h["kind"], h["path"], h["fd"], h["candidate"])
        prev = merged.get(key)
        if prev is None:
            row = dict(h)
            row.pop("sample", None)
            row["samples"] = str(h["sample"])
            merged[key] = row
        else:
            prev["samples"] = "".join(sorted(set(str(prev["samples"]) + str(h["sample"]))))
    return sorted(merged.values(),
                  key=lambda h: (str(h["candidate"]), int(h["pid"]), str(h["kind"]),  # type: ignore[index]
                                 h["fd"] if h["fd"] is not None else -1,  # type: ignore[index]
                                 str(h["path"])))


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    t0_wall = time.time()
    self_sha, self_sha_err = sha256_file(os.path.realpath(__file__))

    # THE PLATFORM SEAM — selected by platform NAME, in-file (no env, no file).
    source = select_census_source()
    source_available, source_error = source.available()
    # Only a runnable source may read the privileged boundary / the process
    # table; an unimplemented seam reports its EMPTY identity and samples nothing.
    identity = source.identity()
    census = load_census(args.census)
    candidates_in = load_candidates(args.candidates)
    census_age_s = None
    if census.get("mtime_epoch"):
        census_age_s = max(0.0, t0_wall - float(census["mtime_epoch"]))  # type: ignore[arg-type]
    candidates = list(candidates_in["paths"])  # type: ignore[arg-type]
    excluded_tree: dict[int, list[int]] = source.self_exclusion() if source_available else {}
    excluded = {pid for kids in excluded_tree.values() for pid in kids} | {os.getpid()}
    protected_dropped = {"holder_claims": 0}
    sampled = bool(source_available and source.fidelity == "blocking")

    reasons: list[dict[str, str]] = []

    def refuse(check: str, detail: str) -> None:
        """Record ONE named refusal (REV-6).  The check name comes from the
        CLOSED vocabulary REFUSE_CHECKS — a receipt that says "refused" without
        the failing check NAME is a receipt the next operator has to re-derive.
        `detail` says what was OBSERVED."""
        if check not in REFUSE_CHECKS:
            raise ValueError(f"illegal refuse check {check!r}")
        reasons.append({"check": check, "detail": detail})

    # the assertion is assembled FIRST — nothing below reads a verdict before it
    if not source_available:
        refuse("source-unavailable",
               f"{source.name}: fidelity={source.fidelity}: {source_error}")
    elif source.fidelity != FIDELITY_BLOCKING:
        # advisory fidelity can MISS a holder ⇒ "occupancy NOT proven" (leader
        # ruling: advisory-only-and-escalate, never the blocking axis)
        refuse("occupancy-unproven",
               f"{source.name}: fidelity={source.fidelity} — an advisory oracle can "
               "MISS a holder (cwd-only), so occupancy is NOT proven")
    missing_caps = identity["capabilities"]["missing"]  # type: ignore[index]
    if sampled and missing_caps:
        refuse("capability-missing", "missing:" + ",".join(missing_caps))
    pin_expected: str | None = None
    pin_status = "unverifiable"
    pin_error: str | None = None
    if self_sha is None:
        pin_error = f"instrument sha256 unreadable: {self_sha_err}"
        refuse("sha-drift", pin_error)
    else:
        # THE PIN VERDICT, as EVIDENCE in the receipt.  The ENFORCEMENT is the
        # unit's ExecStartPre — an EXTERNAL python3/hashlib verifier that runs
        # BEFORE this script starts (a drifted script checking itself proves
        # nothing).  This helper only lets the receipt SHOW the verdict, so the
        # lane does not have to re-derive it: "cannot verify the pin" is NOT
        # "the pin matched".
        pin_expected, pin_status, pin_error = verify_pin(self_sha)
        if pin_status == "drift":
            refuse("sha-drift",
                   f"installed bytes != pin: expected {pin_expected}, observed {self_sha}")
        elif pin_status == "unverifiable":
            refuse("pin-unverifiable", f"{PIN_PATH}: {pin_error}")
    if sampled and not identity["under_unit"]:  # type: ignore[index]
        refuse("boundary-degraded",
               f"not-under-unit({identity['cgroup_unit'] or 'no-cgroup'})")
    if not census["complete"]:
        refuse("census-incomplete", str(census["error"] or "incomplete"))
    elif census_age_s is not None and census_age_s > args.ttl:
        # a STALE ownership census is an UNPROVEN one: the rows describe a
        # world that may no longer hold (the TTL is the same one that bounds
        # the receipt's own validity).
        refuse("census-stale",
               f"ownership census is {int(census_age_s)}s old (ttl {args.ttl}s)")
    if not candidates_in["complete"]:
        refuse("candidates-incomplete", str(candidates_in["error"] or "empty"))

    # the df leg probes the CANDIDATE filesystems only — the receipt store is a
    # tmpfs RuntimeDirectory and is NOT a reclaim target; including it would
    # attribute the receipt's own bytes to the volume's free delta.
    df_before = fs_snapshot(candidates + [HOME_FS_PROBE])

    def _empty_sample(label: str) -> dict[str, object]:
        return {"label": label, "t": utc_iso(), "rows": {}, "present": 0,
                "unreadable": {"cwd": [], "exe": [], "cmdline": [], "fd": []},
                "environ_denied": 0, "environ_absent": 0, "vanished": [],
                "holders": [], "fd_special_total": 0, "aborted": True}

    a: dict[str, object] = _empty_sample("A")
    b: dict[str, object] = _empty_sample("B")
    try:
        if sampled:
            a = source.sample(candidates, excluded, "A", protected_dropped)
            time.sleep(max(0.0, min(args.window, 60.0)))
            b = source.sample(candidates, excluded, "B", protected_dropped)
    except CensusAborted as exc:
        # SIGTERM from TimeoutStartSec (or an operator stop): write the
        # incomplete receipt on the way out — a timeout is fail-closed, never
        # silent.  Whatever sample(s) completed are kept as evidence.
        eprint(f"ensemble-proc-census: aborted mid-scan ({exc})")
    df_after = fs_snapshot(candidates + [HOME_FS_PROBE])
    t1_wall = time.time()

    # merge the two samples into one table (B wins for a pid seen twice)
    merged: dict[int, dict[str, object]] = dict(a["rows"])  # type: ignore[arg-type]
    recycled: list[int] = []
    for pid, row in b["rows"].items():  # type: ignore[union-attr]
        prev = merged.get(pid)
        if prev is not None and prev.get("start_ticks") != row.get("start_ticks"):
            recycled.append(pid)
        samples = "AB" if prev is not None else "B"
        row = dict(row)
        row["samples"] = samples
        merged[pid] = row
    for pid, row in merged.items():
        if pid in a["rows"] and pid not in b["rows"]:  # type: ignore[operator,union-attr]
            row["samples"] = "A"  # present at t0, gone at t1 — explained, not a blind spot

    unreadable = {k: sorted(set(a["unreadable"][k]) | set(b["unreadable"][k]))  # type: ignore[index]
                  for k in ("cwd", "exe", "cmdline", "fd")}
    vanished = sorted(set(a["vanished"]) | set(b["vanished"]))  # type: ignore[arg-type]
    # vanished pids: explained ONLY when the pid dir is really gone now
    still_there = [p for p in vanished if os.path.exists(os.path.join(PROC_ROOT, str(p)))]
    beyond = len(vanished) > args.max_vanished
    if still_there:
        refuse("proc-vanished",
               "pid-reused-mid-scan:" + ",".join(map(str, still_there[:16])))
    if beyond:
        refuse("proc-vanished",
               f"vanished-beyond-tolerance({len(vanished)}>{args.max_vanished})")
    for k, pids in unreadable.items():
        if pids:
            refuse("proc-unreadable",
                   f"{k}:{len(pids)} live pid(s) with an unreadable {k} link")
    proc_refusals = {"proc-unreadable", "proc-vanished"}
    proc_complete = sampled and not any(r["check"] in proc_refusals for r in reasons)
    complete = not reasons
    rows = len(merged)
    assertion = (f"complete(rows={rows})" if complete
                 else f"incomplete(rows={rows},reason={reasons[0]['check']})")
    holders = merge_holders(a["holders"], b["holders"])  # type: ignore[arg-type]
    df_delta = fs_delta(df_before, df_after)

    # UNKNOWN IS NOT NONE (REV-9).  Occupancy is PROVEN only when the census is
    # COMPLETE (every named check passed).  Any refusal at all ⇒ the holder
    # list below is UNKNOWN, not empty — an absence wearing the shape of a clean
    # reading is exactly the house disease this whole instrument exists to avoid.
    occupancy_status = "proven" if complete else "unproven"
    holders_known = bool(complete)
    unproven_checks = sorted({r["check"] for r in reasons})

    receipt: dict[str, object] = {
        "assertion": assertion,
        "complete": complete,
        "verdict_disclaimer": (
            "an INCOMPLETE read yields NO holder verdict — 'no holder found' from an "
            "incomplete read is not a finding, it is a blind spot wearing a verdict's "
            "clothes. The blind population is a LIVE VARIABLE (the receipt names the "
            "per-run unreadable_cwd/exe/cmdline/fd and vanished counts); an absent, "
            "unreadable, stale, drifted or incomplete receipt means UNKNOWN-HELD for "
            "every non-keep tree — refuse to retire."),
        "occupancy_status": occupancy_status,
        "holders_known": holders_known,
        "occupancy": {
            "status": occupancy_status,
            "holders_known": holders_known,
            "basis": ("complete blocking-fidelity census over the sampled window"
                      if occupancy_status == "proven"
                      else "NOT PROVEN — the holder list is UNKNOWN, not empty"),
            "unproven_checks": unproven_checks,
        },
        "refuse_reasons": reasons,
        "refuse_check_vocabulary": list(REFUSE_CHECKS),
        "schema": SCHEMA,
        "unit": UNIT_NAME,
        "census_source": source.name,
        "source_fidelity": source.fidelity,
        "source_fidelity_vocabulary": list(FIDELITY_VALUES),
        "platform": sys.platform,
        "source_available": source_available,
        "source_error": source_error,
        "invocation_id": identity["invocation_id"],
        "generated_at": utc_iso(t1_wall),
        "window": {"t0": a["t"], "t1": b["t"], "seconds": round(t1_wall - t0_wall, 3),
                   "samples": 2, "ttl_seconds": args.ttl,
                   "valid_until": utc_iso(t1_wall + args.ttl)},
        "instrument": {"path": HOST_PATH, "version": INSTRUMENT_VERSION,
                       "sha256": self_sha, "pin": PIN_PATH,
                       "mode_required": "root:root 0755"},
        "pin": {
            "path": PIN_PATH, "algorithm": "sha256",
            "expected_sha256": pin_expected, "observed_sha256": self_sha,
            "status": pin_status, "error": pin_error,
            "covers": "the WHOLE installed file, INCLUDING the platform seam "
                      "(the seam-selection logic is part of what is pinned)",
            "verifier": "python3 hashlib in the unit's ExecStartPre — an external "
                        "hash CLI is a FALLBACK ONLY, never the verification path "
                        "for a pinned artefact",
            "invariant": "'cannot verify the pin' is NOT 'the pin matched'",
        },
        "threat_model": {
            "sudo_posture": "the daemon user holds (ALL) NOPASSWD: ALL on this host "
                            "(verified read-only, twice, 2026-12-08)",
            "assumption": "the polkit narrowing, the capability bounding set and the "
                          "pin check are DEFENSE-IN-DEPTH AGAINST A NON-SUDO-"
                          "COMPROMISED daemon — NOT against a sudo-capable one, which "
                          "bypasses the trigger, the pin check and the bounding set "
                          "entirely",
            "operator_decision_outside_this_package":
                "narrowing the daemon user's sudo is a separate operator-level decision",
        },
        "identity": identity,
        "census": {k: v for k, v in census.items() if k != "paths"},
        "candidates": {"path": candidates_in["path"], "sha256": candidates_in["sha256"],
                       "rows": candidates_in["rows"], "paths": candidates,
                       "complete": candidates_in["complete"], "error": candidates_in["error"],
                       "dropped_protected": candidates_in["dropped_protected"]},
        "proc_census": {
            "assertion": f"complete(rows={rows})" if proc_complete
            else f"incomplete(rows={rows})",
            "complete": proc_complete, "rows": rows,
            "census_source": source.name, "source_fidelity": source.fidelity,
            "sampled": sampled,
            "present_a": a["present"], "present_b": b["present"],
            "excluded_self": {"pid": os.getpid(), "tree": excluded_tree},
            "unreadable_cwd": unreadable["cwd"], "unreadable_exe": unreadable["exe"],
            "unreadable_cmdline": unreadable["cmdline"], "unreadable_fd": unreadable["fd"],
            "environ_denied": {"a": a["environ_denied"], "b": b["environ_denied"]},  # type: ignore[dict-item]
            "environ_absent": {"a": a["environ_absent"], "b": b["environ_absent"]},  # type: ignore[dict-item]
            "vanished": vanished[:MAX_VANISHED_LISTED],
            "vanished_count": len(vanished), "vanished_still_present": still_there,
            "vanished_max_tolerance": args.max_vanished,
            "pid_recycled_in_window": recycled,
            "fd_special_total": a["fd_special_total"] + b["fd_special_total"],  # type: ignore[operator]
            "protected_holder_claims_dropped": protected_dropped["holder_claims"],
        },
        "holders": holders,
        "df": {"before": df_before, "after": df_after, "delta": df_delta,
               "note": ("VOLUME-LEVEL accounting only, from statvfs: f_blocks (total "
                        "blocks), f_bfree (free blocks, INCLUDING the root reserve), "
                        "f_bavail (free blocks AVAILABLE TO UNPRIVILEGED processes — "
                        "the number the reclaim lane can actually spend) and f_frsize "
                        "(block size). EXCLUSIVE blocks = f_blocks - f_bfree: the blocks "
                        "this filesystem's CONTENTS consume, counted ONCE — the only "
                        "honest volume-level figure. NEVER a per-path du sum: shared "
                        "inodes double-count, so a per-path sum OVER-CREDITS the "
                        "reclaim (house precedent: 826 MB of the pnpm node_modules was "
                        "shared with the store — a 1.60 GB APPARENT figure freed only "
                        "759 MB ≈ 47%). df's Use% is NOT reported: it rounds UP and its "
                        "denominator is used+avail, not size. Reclaim credit comes ONLY "
                        "from free_delta_bytes / avail_delta_bytes on the volume; any "
                        "apparent-size figure quoted anywhere is an UPPER BOUND "
                        "inflated by shared inodes, never a promise.")},
        "processes": [merged[p] for p in sorted(merged)],
    }
    if ABORT["signal"] is not None:
        refuse("scan-aborted", f"signal:{ABORT['signal']}")
        receipt["assertion"] = f"incomplete(rows={rows},reason=scan-aborted)"
        receipt["complete"] = False
        receipt["refuse_reasons"] = reasons
        receipt["occupancy_status"] = "unproven"
        receipt["holders_known"] = False
        receipt["occupancy"] = {"status": "unproven", "holders_known": False,
                                "basis": "NOT PROVEN — the scan was aborted mid-flight",
                                "unproven_checks": sorted({r["check"] for r in reasons})}
        complete = False
    if not args.no_write:
        written = write_receipt(receipt, args.state_dir, args.keep_days,
                                str(identity["invocation_id"]))
        receipt["receipt_store"] = written
        if written["error"]:
            # the receipt could not be persisted — the evidence does not exist
            # for the lane, so this run is incomplete regardless of the census
            refuse("receipt-write-failed", str(written["error"]))
            receipt["refuse_reasons"] = reasons
            receipt["assertion"] = f"incomplete(rows={rows},reason=receipt-write-failed)"
            receipt["complete"] = False
            receipt["occupancy_status"] = "unproven"
            receipt["holders_known"] = False
            receipt["occupancy"] = {"status": "unproven", "holders_known": False,
                                    "basis": "NOT PROVEN — the receipt could not be persisted",
                                    "unproven_checks": sorted({r["check"] for r in reasons})}
            complete = False
    print(json.dumps(receipt, indent=1))
    return EXIT_COMPLETE if complete else EXIT_INCOMPLETE


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except CensusAborted as exc:
        eprint(f"ensemble-proc-census: aborted ({exc})")
        sys.exit(EXIT_INCOMPLETE)
    except Exception as exc:  # noqa: BLE001 — an unexpected error is fail-closed too
        eprint(f"ensemble-proc-census: unexpected error: {type(exc).__name__}: {exc}")
        sys.exit(EXIT_UNEXPECTED)
