#!/usr/bin/env python3
# ============================================================================
# scripts/upgrade/journal_splice.py — atomic O(1) journal writer (P2 / WS-3)
# ============================================================================
# Protocol spec: architecture-recommendation.md §3 (P2 splice boundary).
# Decisions (a): opt B (stdlib-only python helper, no bash fallback on
# missing interpreter). Field-ownership matrix per decisions.md (a).
#
# # Invocation
#     python3 scripts/upgrade/journal_splice.py <journal_path> <op> [args…]
#
# # Ops (verbatim from arch §3 + C-2 correction; C-13 disambiguation) —
# # the 9 entries of `_OPS` below, ALL of them:
#     append-history    <event-kind> <detail-string> [extra-fields-json]
#                       (the optional 3rd arg is a RAW JSON OBJECT literal of
#                        ADDITIVE fields merged into the new entry — e.g. the
#                        stage headroom gate threads root_avail_bytes onto the
#                        `staged` row; ts/event/detail may NOT be overridden,
#                        and the reserved keys tag/version/release — the
#                        retirement census's version evidence — are refused)
#     set-field         <top-level-field> <raw-json-literal>
#     set-in-flight-field <nested-key>   <raw-json-literal>   # C-2: NESTED
#     unset-field       <top-level-field>
#     clear-in-flight
#     set-previous      <quoted-version | "null">
#     write             (candidate on STDIN — the durable whole-document
#                        writer lib.sh `journal_write` delegates to: the
#                        candidate is ROTATED (§3.4), VALIDATED (§3.3)
#                        and written with the full fsync discipline (§3.2))
#     fsync-file        (durability-only: fsync ONE file — the bash atomic
#                        path's pre-rename fsync(tmp); plan §3.2)
#     fsync-dir         (durability-only: fsync ONE directory — the bash
#                        atomic path's post-rename fsync(dir); plan §3.2)
#     The two fsync ops are the ONLY ops EXEMPT from the live-install fence
#     (see "Live-install refusal" below): a fsync mutates no journal
#     content, and the bash atomic path calls them on paths inside the live
#     install.
#
# # Never in helper (decision (a) fenced-out list):
#     - set-current         (bash `journal_set_current`, lib.sh:826)
#     - pending_op family   (python reconciler owns, sweep:1590 reads)
#     - counters / cooldown_until / quarantine / rollback_window_count
#       (library/component owners; never from helper)
#     - open-txn            (bash `journal_open_txn` at lib.sh:700 is the
#                            sole writer — C-13 explicitly fences out of P2)
#
# # Exit codes:
#     0   success
#     1   runtime error (logged; caller treats as halt)
#     78  refusal (interpreter missing/below floor, live install path,
#         torn journal, schema drift, malformed argv, CANDIDATE REFUSED
#         by validate-before-promote, or a FAILED rotation archive —
#         both leave the live journal byte-identical)
#     2   usage error (argv too short / unknown op)
#
# # Verdict gate (plan §3.1):
#     the READ half of this helper runs the SHARED verdict machinery
#     (scripts/upgrade/journal_read.py — a sibling file) and refuses
#     (exit 78, token `torn-journal`) unless the verdict is `ok`.
#     `ok-with-trailing-bytes` is NEVER a write target.
#
# # stderr shape (one greppable line, token-pinned):
#     splice: ERROR:  <op> <args>: <reason>
#     splice: REFUSED: <token>:  <detail>
#
# # Durable write (plan §3.2 — the v4 contract REPLACES the old
#     "NO fsync" shape this block used to describe):
#     tmp = <parent>/f"{name}.tmp.{pid}.{uuid4hex}.{msecs}"
#     write tmp; VERIFY the byte count; fsync(tmp); os.replace(tmp, jp);
#     fsync(dir)
#     on any failure BEFORE the rename: tmp unlinked, target byte-identical
#
# # Rotation (plan §3.4 — INSIDE the write path, archive-first):
#     the byte ceiling (65 536, PRIMARY) and the entry ceiling (400,
#     SECONDARY) are enforced by DROP-OLDEST rotation; the dropped rows
#     are ARCHIVED to releases/journal-history/<UTC-ts>.json (the SAME
#     durable discipline) BEFORE they leave the live document; the trim's
#     own audit row (event history_rotated) is INSIDE the kept set and is
#     written LAST.  If the archive write fails the trim is ABORTED and
#     the live document is left byte-identical.

#
# # Serialization (C-6 reframe; matches the bash writer's byte shape under
#     load→dump):
#     json.dumps(d, separators=(",", ":"), ensure_ascii=False)
#     + one trailing "\n"
#     Invariants: key order from input (3.7+ dict order); non-target field
#     values byte-identical after round-trip.
#
# # Live-install refusal (per ledger_check.py:46-55) with the C4 WAIVER:
#     The resolved journal path must NOT be under ~/agents-ensemble
#     (the literal live install root), checked after expanduser+resolve
#     with case-fold + samefile defense, BEFORE the journal is read.
#     The refusal is WAIVED (C4, council 2026-10-12) while the pipeline
#     lock for the journal's own install is HELD by a LIVE owner — the
#     splice then IS the promote/rollback pipeline writing to its own
#     journal. HELD is decided by `_pipeline_lock_held` (its docstring is
#     the contract): the lock DIRECTORY <install>/releases/rollback.lock.d
#     exists AND its `owner` file names a live pid (heartbeat age is
#     advisory). That is the ONE lock read this helper performs — it reads
#     the LOCK DIR, never the journal, before the fence verdict. Any other
#     caller (no lock dir, dead owner) is refused exactly as before:
#     fail-closed for out-of-pipeline writes.
# # Fence exemption:
#     `fsync-file` / `fsync-dir` run BEFORE the fence (a fsync is not a
#     mutation): the bash atomic write paths in lib.sh call them on paths
#     inside the live install, where a refusal would break the ceremony's
#     own durability.
# # Lock interplay:
#     The caller HOLDS the pipeline lock (every shell writer does —
#     promote.sh:165 lock_acquire → :177-2526 :2532 :4249 all under lock).
#     The helper itself never TAKES or releases the lock; its only lock
#     contact is the READ above (the C4 waiver). The orphan-helper case
#     (caller SIGKILLed mid-helper-write) is safe: `os.replace` is atomic
#     either way; the in-flight write's pre-state cannot be observed.
#
# # Stdlib only (no `pip install`, no venv): mirrors
#     `scripts/upgrade/ledger_check.py:18-26` discipline (explicit argv,
#     no env-sniffing). The promote.sh preflight `python3 -c ...` probe
#     (C-7) is the gate that catches missing interpreters BEFORE the
#     first helper call; this script does NOT re-probe (the caller's
#     job; keeps startup cheap).
# ============================================================================

from __future__ import annotations

import copy
import json
import logging
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any, NoReturn

# ── the shared verdict machinery (plan §3.1) ────────────────────────────────
#
# The write helper's READER adopts the SAME verdict vocabulary as the read
# helper (``journal_read.py`` — a SIBLING file; both ship together in the
# executor family payload, scripts/upgrade/executor_family.sh).  Only the
# ``ok`` verdict is ever a WRITE TARGET: ``ok-with-trailing-bytes`` is
# tolerated on READ but is NEVER a write target (plan §3.1), and every other
# token (``truncated`` / ``unbalanced`` / ``unavailable``) is a refusal.
#
# The import is resolved from THIS FILE's own directory (the helper runs
# from anywhere; the sibling is next to it) — never from the CWD, never from
# a repo-relative guess.
_SIBLING_DIR = str(Path(__file__).resolve().parent)
if _SIBLING_DIR not in sys.path:
    sys.path.insert(0, _SIBLING_DIR)
try:
    import journal_read as _journal_read_helper
except ImportError as _journal_read_import_error:  # pragma: no cover
    # The two files ship together; if the sibling is missing the verdict
    # machinery is unusable and every write must refuse (fail-closed).
    _journal_read_helper = None
else:
    _journal_read_import_error = None

# ── Constants (single-source-of-truth per arch §3) ─────────────────────────
LIVE_INSTALL_DIRNAME = "agents-ensemble"  # literal live install root: ~/agents-ensemble

# Helpers may write ONLY these top-level fields. Anything else (e.g.
# pending_op, current, counters, cooldown_until, quarantine,
# rollback_window_count) is FENCED OUT per decisions.md (a) field-ownership
# matrix. The set is the single source of truth; reject any field write
# that targets an unauthorized key.
ALLOWED_TOP_LEVEL_WRITES = frozenset({
    "history",        # via append-history op
    "in_flight",      # via set-in-flight-field, clear-in-flight
    "previous",       # via set-previous
})

# RESERVED ENTRY KEYS on the append-history additive door (round 2):
# ts/event/detail are the core entry shape; `tag`/`version`/`release` are
# read as VERSION EVIDENCE by the retirement census
# (scripts/maintenance/worktree_retire.py — the version blob is
# `event.get(key) for key in ("tag", "version", "release", "detail")`),
# so an extra field under those names could poison a future census. The
# append-history op refuses them LOUDLY (same argv-refusal shape as the
# core fields).
RESERVED_APPEND_HISTORY_ENTRY_KEYS = frozenset({
    "ts",
    "event",
    "detail",
    "tag",
    "version",
    "release",
})

ALLOWED_IN_FLIGHT_KEYS = frozenset({
    # The owner_process record's `last_heartbeat` is the LOAD-BEARING
    # signal for the sweep (decisions (b) / C-2). The shell lane writes
    # this on the 30s lock_heartbeat cadence via the splice path. The
    # python reconciler does NOT touch this (the sweep's accessor
    # reads in_flight.last_heartbeat only).
    "last_heartbeat",
    # Comp3 owner_pid is currently bash-written; we open the fence here
    # for future ops but it is NOT required for P2.
    # "owner_pid",
})


# ── stderr emit (token-pinned, greppable) ───────────────────────────────────


def _err(op: str, args: list[str], reason: str) -> None:
    args_part = " ".join(args)
    print(f"splice: ERROR: {op} {args_part}: {reason}", file=sys.stderr)


def _refused(token: str, detail: str) -> None:
    print(f"splice: REFUSED: {token}: {detail}", file=sys.stderr)


def _die_refused(token: str, detail: str) -> NoReturn:
    _refused(token, detail)
    sys.exit(78)


def _die_runtime(op: str, args: list[str], reason: str) -> NoReturn:
    _err(op, args, reason)
    sys.exit(1)


# ── live-install refusal (mirrors ledger_check.py:46-55) ────────────────────


def _live_install_root() -> Path:
    try:
        home = Path.home()
    except RuntimeError as exc:
        _die_refused("python3-floor", f"cannot determine home for live-install refusal: {exc}")
    return (home / LIVE_INSTALL_DIRNAME).resolve(strict=False)


def _pid_alive(pid: int) -> bool:
    """os.kill(pid, 0) liveness with the EPERM=ALIVE rule — mirrors the
    bash twin `_pid_alive` (lib.sh) and `upgrade_journal._pid_alive`
    (PermissionError → the process EXISTS under another user; killing
    a live foreign owner's lock would trample its txn)."""
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def _pipeline_lock_held(jp: Path) -> bool:
    """True when the promote/rollback pipeline lock for the install that
    OWNS this journal is held by a LIVE owner (C4 remediation, council
    2026-10-12).

    Protocol (mirrors lib.sh lock_acquire / the launcher _js_lock
    twin): the lock is the DIRECTORY
    ``<install>/releases/rollback.lock.d``; contents: ``owner`` (pid),
    ``run_id``, ``heartbeat`` (epoch, refreshed ~30s). HELD := the dir
    exists AND (the owner pid is alive OR the lock names THIS ceremony's
    run_id — the 2026-12-22 roll-repair rule). Heartbeat age is advisory — a
    live owner is trusted even mid-un-heartbeated long ops (the stop
    span runs un-heartbeated up to 600s; lib.sh never breaks a live
    owner's lock on heartbeat age alone). A crashed owner leaves a
    fresh-heartbeat dir with a dead pid → NOT held → the refusal
    stands (fail-closed) until the sweep adopts/breaks the stale dir.

    Why this shape: the live-install refusal (mirrored from
    ledger_check.py:46-55) fences the READ/inspect tool out of the
    live install — but the splice is the WRITE tool ON the promote
    pipeline itself, and promote.sh live DETERMINISTICALLY refused at
    its first splice call (the maiden ceremony was unusable as
    shipped; a live manual rollback diverged the journal after
    repoint). Waiving ONLY while the pipeline lock is genuinely held
    keeps OUT-of-pipeline writers fail-closed: any splice call against
    the live install while no pipeline action is running is refused
    exactly as before. Residual (documented, accepted): a writer that
    somehow runs while the SANCTIONED pipeline holds the lock passes
    the same check the lock itself grants — the lock is the trust
    anchor, not the caller's identity (mkdir-locks carry no
    inheritable fd to attest with).

    C4 pid-reuse residual (LANE-1 yellow, council 2026-10-12; accepted,
    NOT mitigated here): a lock-owner pid written to
    ``rollback.lock.d/owner`` can be recycled by an unrelated process
    after the original owner dies but before the sweep adopts/breaks
    the stale dir — i.e., the waiver could be granted to a non-owner.
    The harness of the residual is bounded by two mitigations working
    in concert: (i) the mkdir-lock EPERM liveness semantics — a
    recycled pid only "owns" the lock dir if it can also recreate it,
    which is gated by the OS directory-mode check; (ii) the waiver
    window is short — the live owner is the genuine pipeline
    (``promote.sh`` / ``rollback.sh``) which holds the dir for the
    duration of one ceremony (<≈600s on stop-spans), and any pid
    recycled inside that window would also have to land inside the
    same install. Neither mitigation closes the residual in the
    abstract; we accept it because the residual is bounded to the
    ceremony window AND because tightening it would require an
    inheritable fd across exec (a deep, cross-platform change) or a
    signed witness from the lock helper (a new artifact). The blast
    radius is bounded to a single ``append-history`` /
    ``set-in-flight-field`` / ``unset-field`` against the live journal
    during the brief window — equivalent in failure mode to the
    pre-C4 sanctioned pipeline writing the same op, which is the
    trust anchor by construction.

    THE WAIVER'S ACTUAL BEHAVIOUR (2026-12-22 roll-repair): HELD when the lock
    dir exists AND (its owner pid is alive OR its run_id equals the caller's
    exported ENSEMBLE_PIPELINE_RUN_ID). The ceremony rule exists because the
    pid-only rule LOST the satellites hand-back rows in the live .131 promote
    (the owning pid had exited while the ceremony's lock dir remained). The
    residual above is unchanged by it: the run id is a correlation id, not a
    token, and the bound is journal appends to the install's own state.json."""
    releases = jp.parent
    if releases.name != "releases":
        return False
    lock_dir = releases / "rollback.lock.d"
    if not lock_dir.is_dir():
        return False
    # The CEREMONY identity (2026-12-22 roll-repair): the lock dir carries the
    # run_id of the pipeline that owns it. "HELD" means EITHER a live owner pid
    # OR a lock dir that names THIS ceremony (the run_id the caller exported as
    # ENSEMBLE_PIPELINE_RUN_ID). The pid-only rule produced a self-contradicting
    # pair in the live .131 promote ("lock_release: lock owned by pid 4191394,
    # not us — leaving it" while the splice, milliseconds later, refused with
    # "not held"), and the satellites hand-back rows were lost to that refusal.
    # The ceremony rule removes the ambiguity: a lock THIS run took is HELD
    # even if the owning pid has already exited.
    #
    # RESIDUAL (disclosed, accepted): the run id is a CORRELATION id
    # (run-<ts>-<pid>), NOT a secret token. A stale exported
    # ENSEMBLE_PIPELINE_RUN_ID combined with an ORPHANED lock dir (its owner
    # pid dead, its directory left behind) therefore grants the waiver with no
    # live writer present.
    # BOUND: the waiver only permits JOURNAL APPENDS to the install's own
    # state.json; the lock dir is writable only by the install user, who can
    # edit that same file directly. This is a CONSISTENCY GUARD, NOT a
    # security boundary.
    # The promote's fallback (promote.sh: the run id is taken FROM the lock
    # dir when the caller exported none) ADOPTS whatever run id the lock dir
    # carries — in the orphan case the append lands with no concurrent
    # writer. Losing the row would be worse (the operator would read a
    # journal with no satellites verdict at all), so the row is appended and
    # the behaviour is recorded here.
    try:
        # C2: a non-UTF-8 byte in the lock files must degrade to "not held",
        # never raise UnicodeDecodeError (a ValueError) out of the fence — the
        # caller special-cases the 78 refusal, not a traceback.
        run_raw = (lock_dir / "run_id").read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        run_raw = ""
    try:
        import os as _os

        expected = (_os.environ.get("ENSEMBLE_PIPELINE_RUN_ID") or "").strip()
    except Exception:  # noqa: BLE001 — a missing env never grants the waiver
        expected = ""
    if expected and run_raw and run_raw == expected:
        return True
    try:
        owner_raw = (lock_dir / "owner").read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return False
    if not owner_raw.isdigit():
        return False
    return _pid_alive(int(owner_raw))


def _is_under_live(resolved: Path) -> bool:
    live = _live_install_root()
    # String compare first (fast; sufficient on POSIX where the live path
    # has no symbolic aliases the user controls). samefile() second for
    # any existing component of the input path so symlink spellings can't
    # smuggle a live path in.
    if resolved == live or live in resolved.parents:
        return True
    try:
        resolved_folded = os.path.normcase(str(resolved)).casefold()
        live_folded = os.path.normcase(str(live)).casefold()
        if resolved_folded == live_folded or resolved_folded.startswith(live_folded + os.sep):
            return True
    except Exception as exc:  # noqa: BLE001 — defensive fold, never gate-relevant
        # M2 (Batch-2 tidier): the fold is a defense-in-depth alias check
        # BEHIND the exact-path compare above; a fold failure must NOT
        # change the refusal path (samefile walk + final False still
        # decide). The catch stays deliberately broad (Path.__str__ /
        # normcase oddities are the hazard being defended against), but
        # the swallow is now VISIBLE at DEBUG instead of silent.
        logging.getLogger(__name__).debug(
            "journal_splice._is_under_live: case-fold alias check skipped "
            "(resolved=%r live=%r): %s: %s",
            resolved, live, type(exc).__name__, exc,
        )
    if live.exists():
        probe = resolved if resolved.exists() else None
        cursor: Path | None = resolved
        while cursor is not None and str(cursor) != cursor.anchor:
            try:
                if cursor.exists() and os.path.samefile(cursor, live):
                    return True
            except OSError:
                pass
            cursor = cursor.parent
    return False


# ── journal I/O (atomic, parse-then-write) ──────────────────────────────────


def _read_journal(jp: Path) -> dict[str, Any]:
    """Parse the entire journal, through the SHARED verdict (plan §3.1).

    The verdict gate is the READ half of "validate-before-promote" for this
    writer: only the ``ok`` verdict is ever a write target.

    * ``ok``                          -> the document is written back.
    * ``ok-with-trailing-bytes``      -> REFUSED: a complete JSON value
      parsed but bytes follow it — tolerated on READ, NEVER a write target
      (the valid prefix is not silently promoted over the live journal).
    * ``truncated`` / ``unbalanced``  -> REFUSED (the journal is torn).
    * ``unavailable``                 -> REFUSED (the validator could not
      run; the verdict is UNKNOWN).

    The refusal keeps the ``torn-journal`` token (the token the shell
    wrapper and the test suite grep for) and the exit code 78.

    File missing -> the caller treats it as fresh-init (writes the
    journal_init payload) — an absent journal is NOT a torn journal and
    stays on the pre-existing path.

    BYTE-DOMAIN TENSION (resolved explicitly): the VERDICT surface is
    byte-TOLERANT (an invalid-UTF-8 byte inside a string still parses, so
    the verdict can be ``ok``), but the WRITE path additionally requires the
    bytes to be strict UTF-8, because it must be able to round-trip the
    document through ``json.dumps`` + ``ensure_ascii=False``.  A journal the
    verdict calls ``ok`` but that is not valid UTF-8 is therefore still
    REFUSED here (``torn-journal``) — the verdict answers "is this a
    complete document?", the write path answers "can I serialise it
    byte-exactly?", and BOTH must be yes.
    """
    if _journal_read_helper is None:  # pragma: no cover - the sibling ships with us
        _die_refused(
            "python3-floor",
            "the shared verdict helper (journal_read.py) is unavailable next to "
            f"journal_splice.py: {_journal_read_import_error}",
        )
    try:
        if not jp.exists():
            # Treat absent as a fresh-init shape. Caller's `journal_init`
            # would normally write the empty payload; the splice helper,
            # if it runs first (e.g. on a brand-new state.json), must
            # not panic. This matches the bash journal_init semantics:
            # idempotent "create empty if absent."
            return {
                "current": None,
                "previous": None,
                "in_flight": None,
                "rollback_window_count": {"24h": 0, "window_start": None},
                "cooldown_until": None,
                "quarantined": [],
                "history": [],
            }
        raw = jp.read_bytes()
    except OSError as exc:
        _die_runtime("<read>", [str(jp)], f"cannot read journal: {exc}")
    verdict = _journal_read_helper.verdict_for_bytes(raw)
    if verdict.token != _journal_read_helper.VERDICT_OK:
        _die_refused(
            "torn-journal",
            f"journal at {jp} is not a write target (verdict: {verdict.token}; "
            f"{_verdict_detail(verdict)}): refusing to splice a torn journal",
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        _die_refused("torn-journal", f"journal at {jp} is not valid UTF-8 (binary garbage?): {exc}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        _die_refused("torn-journal", f"journal at {jp} is not valid JSON: {exc}")
    if not isinstance(data, dict):
        _die_refused("schema", f"journal root at {jp} is not a JSON object (got {type(data).__name__})")
    return data


def _verdict_detail(verdict: Any) -> str:
    """The one-line detail of a verdict (used in the refusal message)."""
    detail = getattr(verdict, "detail", {}) or {}
    if not detail:
        return "no further detail"
    if detail.get("reason"):
        return f"reason: {detail['reason']}"
    trailing = int(detail.get("trailing_bytes", 0))
    first = int(detail.get("trailing_first", 0))
    last = int(detail.get("trailing_last", 0))
    prefix = int(detail.get("valid_prefix_bytes", 0))
    return (
        f"{trailing} trailing byte(s) after a {prefix}-byte valid prefix "
        f"(first=0x{first:02x} last=0x{last:02x})"
    )


def _ensure_required_top_level(data: dict[str, Any], keys: list[str]) -> None:
    """Refuse if any required top-level key is missing — the helper
    enforces the D4 schema so a partial write can't silently drift it."""
    for k in keys:
        if k not in data:
            # Auto-fill schema-missing optional slots with their init values
            # is NOT the helper's job (schema drift would mask a real bug);
            # bail loudly.
            _die_refused("schema-drift", f"required top-level key '{k}' missing from journal")


# ── the bounded-history rotation (plan §3.4) ─────────────────────────────────
#
# MIRROR of ``daemon/tools/upgrade_journal.py``'s rotation block.  The two
# lanes may NOT share one implementation (the daemon lane may not import
# ``scripts/`` — the frozen binary does not carry it), so the algorithm is
# written twice and the two copies are held together by the cross-family
# parity pin in ``tests/unit/tools/test_upgrade_journal_write_hardening.py``.
#
# THE MIRROR SCOPE IS WIDER THAN THE ROTATION BLOCK: the helpers and the
# constants that sit next to it are duplicated in the daemon lane too —
# _compact_json, _compact_bytes, _history_rows, _fsync_dir,
# _write_bytes_durably, _write_archive, and the constants
# JOURNAL_BYTE_CEILING_BYTES, JOURNAL_ENTRY_CEILING,
# JOURNAL_AUDIT_RESERVE_BYTES, JOURNAL_PROTECTED_NEWEST_ROWS,
# JOURNAL_ROTATED_EVENT, JOURNAL_ARCHIVE_DIRNAME, JOURNAL_ARCHIVE_SEQ_MAX.
#
# WHAT THE x2 PARITY PIN COVERS (measured, not assumed): the KEPT SET, the
# AUDIT ROW (its event, its detail modulo the T-bearing archive field and
# its ts[:10]) and the ARCHIVED ROWS (byte-identical).  WHAT IT DOES NOT
# COVER: the duplicated CONSTANTS are never compared with each other — the
# other tests in that file assert the DAEMON lane's copies only
# (uj.JOURNAL_BYTE_CEILING_BYTES and friends), so a drift between the two
# lanes' constant VALUES would be caught only INDIRECTLY, through the kept
# set on that one fixture.  (The audit row's event string IS compared across
# the lanes — as a literal, not as the two constants.)
#
# THE TWO CEILINGS (the BYTE ceiling binds FIRST — §3.4.1):
#   JOURNAL_BYTE_CEILING_BYTES  65 536  PRIMARY   — the WHOLE document
#   JOURNAL_ENTRY_CEILING           400  SECONDARY — the history rows
#
# THE ROTATION (drop-oldest ONLY, ARCHIVE-FIRST):
#   1. the trim instant T is FIXED BEFORE the candidate is built;
#   2. the CANDIDATE is the document as it will be written;
#   3. the audit row's SIZE BUDGET is reserved BEFORE the keep is computed;
#   4. the keep runs NEWEST-FIRST while the ceiling holds;
#   5. the AUDIT ROW is INSIDE the kept set and is written LAST;
#   6. the ARCHIVE is written and fsynced BEFORE any row leaves the live
#      document — if the archive write fails the trim is ABORTED and the
#      live document is left byte-identical;
#   7. the final document (kept rows + the audit row) is written ONCE.
#
# ROWS AN OPEN TXN STILL REFERENCES ARE NEVER DROPPED (every row with
# ``ts >= in_flight.started_at`` plus the newest 50 rows).
JOURNAL_BYTE_CEILING_BYTES = 65_536
JOURNAL_ENTRY_CEILING = 400
JOURNAL_AUDIT_RESERVE_BYTES = 216
JOURNAL_PROTECTED_NEWEST_ROWS = 50
JOURNAL_ROTATED_EVENT = "history_rotated"
JOURNAL_ARCHIVE_DIRNAME = "journal-history"
# The archive SEQUENCE bound (review FIX 1) — the daemon lane's twin.
JOURNAL_ARCHIVE_SEQ_MAX = 1000


def _reserve_archive_path(arch_dir: Path, ts: str) -> Path:
    """RESERVE a UNIQUE archive path for this rotation (review FIX 1).

    THE DEFECT THIS FIXES: the archive was named ``<UTC-ts>.json`` — a
    SECOND-resolution stamp.  Two rotations inside the same second
    resolved to the SAME path, and the archive write is temp + fsync +
    ``os.replace`` ⇒ the second rotation REPLACED the first one's
    archive (silent data loss: those rows were in no archive and no
    longer in the live document).

    THE SHAPE: ``<UTC-ts>.<NNNNNN>.json`` — the second-resolution stamp
    (UNCHANGED) plus a fixed-width zero-padded sequence, so the
    "newest by name" selectors (pure lexical sorts) keep ordering the
    archives by rotation time.

    THE RESERVATION: the name is claimed with an EXCLUSIVE create
    (``O_CREAT | O_EXCL``) — two lanes rotating in the same second
    cannot claim the same name; the loser takes the next sequence.
    """
    for seq in range(JOURNAL_ARCHIVE_SEQ_MAX):
        candidate = arch_dir / f"{ts}.{seq:06d}.json"
        try:
            fd = os.open(
                str(candidate), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            )
        except FileExistsError:
            continue
        except OSError as exc:
            raise _ArchiveFailed(
                f"journal rotation archive directory UNUSABLE at {arch_dir}: "
                f"{exc} — the trim is ABORTED and the live document is left "
                "byte-identical"
            ) from exc
        else:
            os.close(fd)
            return candidate
    raise _ArchiveFailed(
        f"journal rotation could not claim a unique archive name under "
        f"{arch_dir} for {ts} (tried {JOURNAL_ARCHIVE_SEQ_MAX} sequences) — "
        "the trim is ABORTED and the live document is left byte-identical"
    )


def _now_iso() -> str:
    """UTC ISO-8601 seconds — the house stamp (the daemon lane's
    ``now_iso`` twin)."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _compact_json(value: Any) -> str:
    """The house compact form (``separators=(",", ":")``)."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _compact_bytes(value: Any) -> int:
    """The BYTE length of the compact form (never a character count — the
    G14 lesson)."""
    return len(_compact_json(value).encode("utf-8"))


def _history_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    history = data.get("history")
    if not isinstance(history, list):
        return []
    return [row for row in history if isinstance(row, dict)]


def _rotation_audit_row(
    *,
    ts: str,
    dropped: int,
    oldest: str,
    newest: str,
    archive_rel: str,
    reason: str,
) -> dict[str, Any]:
    """The trim's audit row — event ``history_rotated``."""
    return {
        "ts": ts,
        "event": JOURNAL_ROTATED_EVENT,
        "detail": (
            f"dropped={dropped}; range={oldest}..{newest}; "
            f"archive={archive_rel}; reason={reason}"
        ),
    }


def _plan_rotation(
    rows: list[dict[str, Any]],
    *,
    overhead_bytes: int,
    audit_reserve: int,
    protect_floor_ts: str | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """The keep/rotate split — the plan §3.4.2 arithmetic, DERIVED.

    The keep rule::

        keep e while doc_bytes([e] + kept) + 1 + audit_reserve <= 65536

    THE PROTECTION PREDICATE — exactly what it is (review, disclosure): a
    row is never dropped if (a) its ``ts`` is >= ``in_flight.started_at``
    (the open txn's TIMESTAMP FLOOR — a lexicographic compare over the
    house ISO-8601 UTC form), or (b) it is one of the newest
    ``JOURNAL_PROTECTED_NEWEST_ROWS`` (50) rows — a blanket, no ts test.
    PER-ENTRY IDENTITY (a ``run_id`` match against the txn) is NOT
    performed.  Stated so no reader assumes txn-id-aware retention.

    Returns ``(kept, rotated, reason)`` — both lists oldest-first.
    """
    total = len(rows)
    kept: list[dict[str, Any]] = []
    kept_bytes = 0
    rotated: list[dict[str, Any]] = []
    reason = ""
    # THE ROTATING FLAG (review W-1) — once set, every OLDER row is
    # rotated (the keep set stays the newest contiguous run).
    rotating = False
    for idx in range(total - 1, -1, -1):
        row = rows[idx]
        size = _compact_bytes(row)
        row_ts = str(row.get("ts") or "")
        protected = idx >= total - JOURNAL_PROTECTED_NEWEST_ROWS or (
            protect_floor_ts is not None and row_ts >= protect_floor_ts
        )
        if protected:
            kept.append(row)
            kept_bytes += size
            continue
        if rotating:
            # THE ROTATING FLAG (review W-1): once a row is rotated, EVERY
            # older row is rotated too.  The keep set is therefore the
            # newest CONTIGUOUS run that fits — "drop-oldest only" holds,
            # the rotated set is contiguous, and the audit row's
            # range=oldest..newest is TRUE.
            rotated.append(row)
            continue
        trial_rows = len(kept) + 1
        trial_bytes = overhead_bytes + 2 + kept_bytes + size + (trial_rows - 1)
        if (
            trial_bytes + 1 + audit_reserve <= JOURNAL_BYTE_CEILING_BYTES
            # the AUDIT ROW is reserved in the entry test (review W-3):
            # the settled document is kept+1 entries, so the trial must
            # leave room for the audit row it is about to append.  Without
            # the reservation the settled state lands at 401 entries and
            # EVERY later write re-runs the rotation (rotating one row per
            # write — the churn that is also the archive-name collision
            # mechanism).
            and trial_rows + 1 <= JOURNAL_ENTRY_CEILING
        ):
            kept.append(row)
            kept_bytes += size
            continue
        rotated.append(row)
        rotating = True
        if not reason:
            reason = (
                "byte-ceiling(65536)"
                if trial_bytes + 1 + audit_reserve > JOURNAL_BYTE_CEILING_BYTES
                else "entry-ceiling(400)"
            )
    kept.reverse()
    rotated.reverse()
    return kept, rotated, reason


def _fsync_dir(directory: Path) -> None:
    """fsync a DIRECTORY so a rename into it is durable (plan §3.2 row 7).

    The rename has ALREADY happened when this runs: a failure here means the
    data is written but its DIRECTORY entry is not yet durable.
    """
    fd = os.open(str(directory), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_bytes_durably(path: Path, payload: bytes) -> None:
    """THE JOURNAL-GRADE WRITE (plan §3.2's rule, one place)::

        write tmp → verify byte count → fsync(tmp) → rename → fsync(dir)

    On any failure BEFORE the rename the tmp is unlinked and the target is
    left BYTE-IDENTICAL.
    """
    name = path.name
    parent = path.parent
    pid = os.getpid()
    uuid4hex = uuid.uuid4().hex[:8]
    msecs = int(time.time() * 1000)
    tmp = parent / f"{name}.tmp.{pid}.{uuid4hex}.{msecs}"
    try:
        with open(tmp, "wb") as fh:
            fh.write(payload)
            fh.flush()
            written = fh.tell()
            if written != len(payload):
                raise OSError(
                    f"short write: {written} of {len(payload)} bytes landed "
                    f"in {tmp}"
                )
            os.fsync(fh.fileno())
    except OSError as exc:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        _die_runtime("<write>", [str(path)], f"cannot write tmp {tmp}: {exc}")
    try:
        os.replace(tmp, path)
    except OSError as exc:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        _die_runtime("<write>", [str(path)], f"os.replace failed: {exc}")
    try:
        _fsync_dir(parent)
    except OSError as exc:
        _die_runtime(
            "<write>",
            [str(path)],
            f"the rename landed but the directory fsync failed ({exc}) — the "
            "document is written but its directory entry is not yet durable",
        )


class _ArchiveFailed(RuntimeError):
    """The rotation archive could not be written ⇒ the trim is ABORTED
    and the live document is left byte-identical (the daemon lane's twin
    is ``JournalArchiveFailed``)."""


def _release_archive_reservation(rotation: dict[str, Any] | None) -> None:
    """Drop the archive this rotation reserved (or wrote) when the write
    did NOT land (review FIX 5) — the rows are still live, so an archive
    claiming they were rotated would mislead the R-ARCH rung."""
    if not rotation:
        return
    path = rotation.get("archive_path")
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _write_archive(path: Path, rows: list[dict[str, Any]]) -> int:
    """Write the ROTATED rows to the archive (plan §3.4) — the SAME
    discipline as the journal, and BEFORE any row leaves the live document.

    NO trailing newline: the archive is the compact JSON array, byte for
    byte (the plan's pinned 109 062 B = rows + separators + brackets).
    """
    payload = _compact_json(rows).encode("utf-8")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _die_refused(
            "archive-unusable",
            f"the journal rotation archive directory is UNUSABLE at "
            f"{path.parent}: {exc} — the trim is ABORTED and the live "
            "document is left byte-identical",
        )
    try:
        _write_bytes_durably(path, payload)
    except SystemExit:
        raise
    except OSError as exc:  # pragma: no cover — _write_bytes_durably exits
        _die_refused(
            "archive-unusable",
            f"the journal rotation archive write FAILED at {path}: {exc} — "
            "the trim is ABORTED and the live document is left byte-identical",
        )
    return len(payload)


def _apply_rotation(
    jp: Path, data: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """THE TRIM STEP (plan §3.4) — archive-first, INSIDE the write path."""
    rows = _history_rows(data)
    if not rows:
        return data, None
    doc_bytes = _compact_bytes(data)
    hist_bytes = _compact_bytes(data.get("history"))
    overhead = doc_bytes - hist_bytes
    if (
        doc_bytes <= JOURNAL_BYTE_CEILING_BYTES
        and len(rows) <= JOURNAL_ENTRY_CEILING
    ):
        return data, None
    trim_ts = _now_iso()
    # THE ARCHIVE NAME IS RESERVED (review FIX 1) — unique per rotation,
    # so two rotations in the same second never overwrite each other's
    # archive.  The name is part of the audit row, so it must be settled
    # BEFORE the candidate is built.
    arch_dir = jp.parent / JOURNAL_ARCHIVE_DIRNAME
    try:
        arch_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise _ArchiveFailed(
            f"journal rotation archive directory UNUSABLE at {arch_dir}: "
            f"{exc} — the trim is ABORTED and the live document is left "
            "byte-identical"
        ) from exc
    archive_path = _reserve_archive_path(arch_dir, trim_ts)
    archive_rel = f"releases/{JOURNAL_ARCHIVE_DIRNAME}/{archive_path.name}"
    in_flight = data.get("in_flight")
    protect_floor = None
    if isinstance(in_flight, dict):
        floor = str(in_flight.get("started_at") or "").strip()
        protect_floor = floor or None
    probe = _rotation_audit_row(
        ts=trim_ts,
        dropped=len(rows),
        oldest=str(rows[0].get("ts") or ""),
        newest=str(rows[-1].get("ts") or ""),
        archive_rel=archive_rel,
        reason="byte-ceiling(65536)",
    )
    audit_reserve = max(JOURNAL_AUDIT_RESERVE_BYTES, _compact_bytes(probe))
    kept, rotated, reason = _plan_rotation(
        rows,
        overhead_bytes=overhead,
        audit_reserve=audit_reserve,
        protect_floor_ts=protect_floor,
    )
    if not rotated:
        # Nothing rotates (EVERY row is protected — e.g. a wide-but-short
        # document: over the byte ceiling, at or under the 50-row protection
        # floor) — but the archive NAME was reserved as a 0-byte file BEFORE
        # the plan.  RELEASE it (round-4 N-1): a leaked 0-byte archive is
        # NEWEST BY NAME, so newest_archive_facts would select it, fail to
        # parse it and return None — every older REAL archive masked, the
        # R-ARCH rung silently defeated.  The launcher twin already removes
        # both paths on its no-rotation path; this mirrors it.
        _release_archive_reservation({"archive_path": archive_path})
        return data, None
    oldest_rotated = str(rotated[0].get("ts") or "")
    newest_rotated = str(rotated[-1].get("ts") or "")
    audit_row = _rotation_audit_row(
        ts=trim_ts,
        dropped=len(rotated),
        oldest=oldest_rotated,
        newest=newest_rotated,
        archive_rel=archive_rel,
        reason=reason or "byte-ceiling(65536)",
    )
    # THE ARCHIVE IS WRITTEN LATER — by the caller, AFTER the candidate is
    # VALIDATED and BEFORE the rename (review FIX 5 / W-12).  Writing it
    # here would leave an ORPHAN archive whenever the candidate is
    # refused: a later reader would believe those rows were rotated while
    # they are still live.
    new_data = dict(data)
    new_data["history"] = kept + [audit_row]
    info = {
        "rotated": len(rotated),
        "kept": len(kept),
        "archive": archive_rel,
        "archive_bytes": None,
        "archive_path": archive_path,
        "archive_rows": rotated,
        "reason": reason or "byte-ceiling(65536)",
        "oldest_rotated": oldest_rotated,
        "newest_rotated": newest_rotated,
        "audit": audit_row,
        "trim_ts": trim_ts,
    }
    return new_data, info


def _validate_candidate(
    payload: str,
    *,
    live: dict[str, Any] | None,
    rotation: dict[str, Any] | None,
) -> None:
    """VALIDATE-BEFORE-PROMOTE (plan §3.3), the write half.

    A candidate that fails leaves the previous good journal untouched and
    produces NO partial file in its place; the refusal is LOUD and
    greppable (the ``splice: REFUSED:`` token line).

    THE PREDICATES:
      1. the candidate parses as JSON (a parse that ENDS INSIDE A STRING
         literal fails here — plan §3.3's predicate 4);
      2. the candidate is not structurally worse than the live one: its
         top-level key set is a SUPERSET of the live journal's, and its
         history value is not SHORTER than the live journal's — the
         ROTATION drop is EXEMPT (plan §3.3's C1);
      3. the D0 signature: the history value is an ARRAY.
    """
    try:
        candidate = json.loads(payload)
    except json.JSONDecodeError as exc:
        _die_refused(
            "candidate-refused",
            f"the journal candidate is not valid JSON ({exc}) — the live "
            "journal is left byte-identical",
        )
    if not isinstance(candidate, dict):
        _die_refused(
            "candidate-refused",
            f"the journal candidate's root is a "
            f"{type(candidate).__name__}, not an object — the live journal "
            "is left byte-identical",
        )
    history = candidate.get("history")
    if history is not None and not isinstance(history, list):
        _die_refused(
            "candidate-refused",
            "the journal candidate's history is not an array — the live "
            "journal is left byte-identical",
        )
    if live is None:
        return
    missing = sorted(set(live.keys()) - set(candidate.keys()))
    if missing:
        _die_refused(
            "candidate-refused",
            f"the journal candidate dropped the top-level key(s) {missing} "
            "(a dropped field is a bad splice) — the live journal is left "
            "byte-identical",
        )
    if rotation is not None:
        # the rotation drop is EXEMPT from the "not shorter" predicate
        return
    live_history = live.get("history")
    if isinstance(live_history, list) and isinstance(history, list):
        if _compact_bytes(history) < _compact_bytes(live_history):
            _die_refused(
                "candidate-refused",
                "the journal candidate's history is SHORTER than the live "
                "journal's (a size collapse ⇒ a truncated extraction) — the "
                "live journal is left byte-identical",
            )
def _atomic_write(jp: Path, payload: dict[str, Any], *, live: dict[str, Any] | None = None) -> None:
    """TRIM → VALIDATE → RENAME, with the durable discipline (plan §3.2/§3.3).

    The candidate is checked BEFORE it is promoted over the live journal; a
    candidate that fails leaves the previous good journal untouched and
    produces NO partial file in its place.  The refusal is LOUD and greppable
    (the ``splice: REFUSED:`` token line).

    When ``live`` is ``None`` the predicate-2 comparison (the candidate must
    not drop a top-level key nor shrink the history) is skipped — the
    rotation's archive-first step and the parse gate still apply.
    """
    jp.parent.mkdir(parents=True, exist_ok=True)
    # ── TRIM (§3.4) — archive-first, inside the write path ──
    payload, rotation = _apply_rotation(jp, payload)
    try:
        # ── VALIDATE (§3.3) — the candidate is checked BEFORE the rename ──
        serialized = _compact_json(payload) + "\n"
        _validate_candidate(serialized, live=live, rotation=rotation)
        # ── THE ARCHIVE (review FIX 5 / W-12) — AFTER the validation,
        # BEFORE the rename.  A refusal above never lands an archive (no
        # orphan archive whose rows are still live); an archive failure
        # here leaves the live document BYTE-IDENTICAL.
        if rotation is not None:
            _write_archive(rotation["archive_path"], rotation["archive_rows"])
    except BaseException:
        _release_archive_reservation(rotation)
        raise
    payload_bytes = serialized.encode("utf-8")
    # ── RENAME (§3.2) — tmp → byte-count → fsync(tmp) → rename → fsync(dir) ──
    try:
        _write_bytes_durably(jp, payload_bytes)
    except BaseException:
        # the archive landed but the JOURNAL did not ⇒ those rows are
        # still live ⇒ the archive must not claim they were rotated.
        _release_archive_reservation(rotation)
        raise


# ── Op handlers (single point of truth per op) ──────────────────────────────


def _op_append_history(jp: Path, args: list[str]) -> int:
    if len(args) < 2:
        _die_refused("argv", f"append-history needs 2 args (event detail); got {len(args)}")
    if len(args) > 3:
        _die_refused("argv", f"append-history takes 2 or 3 args (event detail [extra-fields-json]); got {len(args)}")
    event, detail = args[0], args[1]
    if not isinstance(event, str) or not event:
        _die_refused("argv", "append-history: event must be non-empty string")
    extra_fields: dict[str, Any] | None = None
    if len(args) == 3:
        # Optional ADDITIVE extra fields (2026-12-15 stage headroom lane):
        # a raw JSON OBJECT literal merged into the new entry — e.g.
        # root_avail_bytes on the `staged` row. STRICTLY additive: the
        # core fields (ts/event/detail) may NOT be overridden, the payload
        # must be an object, and unknown keys ride along as-is (additive,
        # no schema break for existing readers).
        try:
            parsed_extra = json.loads(args[2])
        except json.JSONDecodeError as exc:
            _die_refused("argv", f"append-history: extra-fields not valid JSON ({exc})")
        if not isinstance(parsed_extra, dict):
            _die_refused("argv", "append-history: extra-fields must be a JSON object")
        if any(k in RESERVED_APPEND_HISTORY_ENTRY_KEYS for k in parsed_extra):
            _die_refused(
                "argv",
                "append-history: extra-fields may not set the reserved "
                "keys ts/event/detail/tag/version/release (additive "
                "contract; tag/version/release are the retirement census's "
                "version evidence)",
            )
        extra_fields = parsed_extra
    data = _read_journal(jp)
    _ensure_required_top_level(data, ["history"])
    history = data.get("history")
    if not isinstance(history, list):
        _die_refused("schema-drift", f"history field is not a list (got {type(history).__name__})")
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    # The bash writer escapes embedded " in detail via its _json_escape;
    # we build a structured object so the helper doesn't need to worry
    # about escape correctness for arbitrary detail strings (the bash
    # writer's escape table is conservative — the helper takes the
    # structured path, which is strictly more robust).
    new_entry = {"ts": now_iso, "event": event, "detail": detail}
    if extra_fields:
        new_entry.update(extra_fields)
    live = copy.deepcopy(data)
    history.append(new_entry)
    data["history"] = history
    _atomic_write(jp, data, live=live)
    return 0


def _op_set_field(jp: Path, args: list[str]) -> int:
    if len(args) != 2:
        _die_refused("argv", f"set-field needs 2 args (field raw-json); got {len(args)}")
    field, raw = args[0], args[1]
    if field not in ALLOWED_TOP_LEVEL_WRITES:
        _die_refused(
            "field-ownership",
            f"set-field: target '{field}' is fenced out of helper (per decisions (a) "
            f"matrix); allowed: {sorted(ALLOWED_TOP_LEVEL_WRITES)}",
        )
    if field == "in_flight":
        # The 19 promote.sh call sites use `append-history`, not set-field
        # on in_flight, but `set-field in_flight` is technically possible
        # if a future caller wanted a whole-object write. We refuse here
        # in P2 to keep the splice fenced to its declared surface — use
        # `set-in-flight-field` for per-key writes (the C-2-correct path).
        _die_refused(
            "field-ownership",
            "set-field in_flight is fenced — use set-in-flight-field <key> <json> "
            "for the nested write path (decisions (b) / C-2)",
        )
    if field == "history":
        # W5 (council 2026-10-12): the history key is APPEND-ONLY —
        # set-field (whole-object replace) on it could silently erase
        # the audit trail (the only evidence surface promote/rollback
        # debugging has). The sole writer is the append-history op;
        # anything else refuses.
        _die_refused(
            "field-ownership",
            "set-field history is APPEND-ONLY — history may only be written "
            "via the append-history op (W5: a whole-object replace would "
            "erase the audit trail)",
        )
    # Parse the raw literal; on failure this is an argv-shape bug, refuse.
    try:
        parsed_raw = json.loads(raw)
    except json.JSONDecodeError as exc:
        _die_refused("argv", f"set-field: raw-json-literal not valid JSON ({exc})")
    data = _read_journal(jp)
    _ensure_required_top_level(data, [field])
    live = copy.deepcopy(data)
    data[field] = parsed_raw
    _atomic_write(jp, data, live=live)
    return 0


def _op_set_in_flight_field(jp: Path, args: list[str]) -> int:
    if len(args) != 2:
        _die_refused("argv", f"set-in-flight-field needs 2 args (nested-key raw-json); got {len(args)}")
    key, raw = args[0], args[1]
    if key not in ALLOWED_IN_FLIGHT_KEYS:
        _die_refused(
            "field-ownership",
            f"set-in-flight-field: nested-key '{key}' is not in the allow-list "
            f"{sorted(ALLOWED_IN_FLIGHT_KEYS)} (decisions (b) — the helper fences "
            f"`pending_op`; this op is for the in_flight fingerprint only)",
        )
    try:
        parsed_raw = json.loads(raw)
    except json.JSONDecodeError as exc:
        _die_refused("argv", f"set-in-flight-field: raw-json-literal not valid JSON ({exc})")
    data = _read_journal(jp)
    _ensure_required_top_level(data, ["in_flight"])
    inf = data.get("in_flight")
    if inf is None:
        # Create {} per the spec — first-time owner setup; the bash
        # `journal_open_txn` would normally have written the full
        # object, but the splice helper accepts a fresh shell write
        # (e.g. if the heartbeat loop races an aborted txn).
        inf = {}
    elif not isinstance(inf, dict):
        _die_refused("schema-drift", f"in_flight is not a JSON object (got {type(inf).__name__})")
    inf[key] = parsed_raw
    live = copy.deepcopy(data)
    data["in_flight"] = inf
    _atomic_write(jp, data, live=live)
    return 0


def _op_unset_field(jp: Path, args: list[str]) -> int:
    if len(args) != 1:
        _die_refused("argv", f"unset-field needs 1 arg (field); got {len(args)}")
    field = args[0]
    if field not in ALLOWED_TOP_LEVEL_WRITES:
        _die_refused(
            "field-ownership",
            f"unset-field: target '{field}' is fenced out of helper",
        )
    if field == "history":
        # W5 (council 2026-10-12): history is APPEND-ONLY — unsetting it
        # would erase the audit trail wholesale. The only writer for the
        # history key is the append-history op.
        _die_refused(
            "field-ownership",
            "unset-field history is APPEND-ONLY — history may only be written "
            "via the append-history op (W5)",
        )
    data = _read_journal(jp)
    _ensure_required_top_level(data, [field])
    live = copy.deepcopy(data)
    data[field] = None
    _atomic_write(jp, data, live=live)
    return 0


def _op_clear_in_flight(jp: Path, args: list[str]) -> int:
    if len(args) != 0:
        _die_refused("argv", f"clear-in-flight takes no args; got {len(args)}")
    data = _read_journal(jp)
    _ensure_required_top_level(data, ["in_flight"])
    live = copy.deepcopy(data)
    data["in_flight"] = None
    _atomic_write(jp, data, live=live)
    return 0


def _op_set_previous(jp: Path, args: list[str]) -> int:
    if len(args) != 1:
        _die_refused("argv", f"set-previous needs 1 arg (version-string | 'null'); got {len(args)}")
    raw = args[0]
    if raw == "null":
        parsed = None
    else:
        # The set-previous argv gets a quoted version string from the
        # shell wrapper; strip outer quotes if present (the bash writer
        # passes `"v0.20.1"` — actual double-quoted). The python side
        # accepts ANY non-null string after de-quoting.
        if len(raw) >= 2 and raw[0] == raw[-1] == '"':
            raw = raw[1:-1]
        parsed = raw
    data = _read_journal(jp)
    _ensure_required_top_level(data, ["previous"])
    live = copy.deepcopy(data)
    data["previous"] = parsed
    _atomic_write(jp, data, live=live)
    return 0


def _op_write(jp: Path, args: list[str]) -> int:
    """`write` — the durable WHOLE-DOCUMENT writer (the shell lane's
    ``journal_write`` delegates here).

    The candidate arrives on STDIN as one JSON document.  The order is
    BINDING (plan §3.3's C1): the candidate PARSES (predicate 1 — the trim
    operates on the parsed candidate, so the parse gate is necessarily
    first) → TRIM (§3.4, archive-first) → VALIDATE (§3.3, the remaining
    predicates on the FINAL document) → RENAME (§3.2's durable write).

    Unlike the splice ops, an ABSENT journal is legal here: the first
    write creates it (``journal_init``).
    """
    if args:
        _die_refused("argv", f"write takes no args (the candidate is on STDIN); got {len(args)}")
    raw = sys.stdin.read()
    if not raw.strip():
        _die_refused("argv", "write: the candidate on STDIN is empty — refusing")
    try:
        candidate = json.loads(raw)
    except json.JSONDecodeError as exc:
        _die_refused(
            "candidate-refused",
            f"the journal candidate is not valid JSON ({exc}) — the live "
            "journal is left byte-identical",
        )
    if not isinstance(candidate, dict):
        _die_refused(
            "candidate-refused",
            f"the journal candidate's root is a {type(candidate).__name__}, "
            "not an object — the live journal is left byte-identical",
        )
    live: dict[str, Any] | None = None
    if jp.exists():
        try:
            live = _read_journal(jp)
        except SystemExit:
            # a TORN live journal is never a write target: the refusal is
            # already loud (the `torn-journal` token line) — re-raise it.
            #
            # DELIBERATE DIVERGENCE from the daemon lane's review-D4
            # self-read (which WARNS and proceeds): this helper's whole
            # contract is "a torn input must refuse the write — keep"
            # (plan §3.3's site table), and its callers are the ceremony's
            # own write path, not repair paths.  A repair caller uses the
            # daemon lane.
            raise
    _atomic_write(jp, candidate, live=live)
    return 0


def _op_fsync_file(jp: Path, args: list[str]) -> int:
    """`fsync-file <path>` — the DURABILITY-ONLY op (plan §3.2): fsync one
    FILE.  The bash atomic fallback path (``lib.sh journal_write``'s
    pre-lock ceremony init) uses it after its own rename.  Touches no
    journal content ⇒ it is NOT a journal mutation."""
    if args:
        _die_refused("argv", "fsync-file takes no args")
    try:
        fd = os.open(str(jp), os.O_RDONLY)
    except OSError as exc:
        _die_runtime("<fsync-file>", [str(jp)], f"cannot open for fsync: {exc}")
    try:
        os.fsync(fd)
    except OSError as exc:
        _die_runtime("<fsync-file>", [str(jp)], f"fsync failed: {exc}")
    finally:
        os.close(fd)
    return 0


def _op_fsync_dir(jp: Path, args: list[str]) -> int:
    """`fsync-dir <dir>` — the DURABILITY-ONLY op (plan §3.2 row 1): fsync
    a DIRECTORY so a rename into it is durable."""
    if args:
        _die_refused("argv", "fsync-dir takes no args")
    try:
        _fsync_dir(jp)
    except OSError as exc:
        _die_runtime("<fsync-dir>", [str(jp)], f"dir fsync failed: {exc}")
    return 0


# ── Op dispatch (parser stable; arch §3 grammar) ────────────────────────────


_OPS = {
    "append-history": _op_append_history,
    "set-field": _op_set_field,
    "set-in-flight-field": _op_set_in_flight_field,
    "unset-field": _op_unset_field,
    "clear-in-flight": _op_clear_in_flight,
    "set-previous": _op_set_previous,
    "write": _op_write,
    "fsync-file": _op_fsync_file,
    "fsync-dir": _op_fsync_dir,
}


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(
            f"splice: ERROR: argv too short; need <journal_path> <op> [args…]; "
            f"got {len(argv)} ({argv!r})",
            file=sys.stderr,
        )
        return 2
    raw_jp = argv[1]
    op = argv[2]
    op_args = argv[3:]
    if op not in _OPS:
        print(
            f"splice: ERROR: unknown op '{op}'; known: {sorted(_OPS)}",
            file=sys.stderr,
        )
        return 2

    # Live-install refusal (mirrors ledger_check.py:46-55 — same file we
    # mirrored the discipline from). C4 (council 2026-10-12): the
    # refusal now carries ONE waiver — while the pipeline lock
    # (rollback.lock.d) for the journal's own install is HELD by a
    # live owner, the splice IS the promote/rollback pipeline writing
    # to its own journal and is allowed through. Any other caller (or
    # a crashed-owner stale lock dir) is refused exactly as before —
    # fail-closed for out-of-pipeline writes.
    # DURABILITY-ONLY ops (fsync-file / fsync-dir) touch no journal
    # content, so they run BEFORE the live-install fence: the bash atomic
    # fallback path (lib.sh journal_write's pre-lock ceremony init) uses
    # them on paths inside the live install.  A fsync is not a mutation.
    if op in ("fsync-file", "fsync-dir"):
        try:
            target = Path(raw_jp).expanduser().resolve(strict=False)
        except RuntimeError as exc:
            _die_refused("argv", f"cannot expand path '{raw_jp}': {exc}")
        return _OPS[op](target, argv[3:])
    try:
        jp = Path(raw_jp).expanduser().resolve(strict=False)
    except RuntimeError as exc:
        _die_refused("argv", f"cannot expand journal path '{raw_jp}': {exc}")
    if _is_under_live(jp) and not _pipeline_lock_held(jp):
        _die_refused(
            "live-install",
            f"journal path '{jp}' resolves under the live install root and the "
            f"pipeline lock (rollback.lock.d) is NOT held by a live owner — "
            f"refusing (live environment is out of bounds for this writer "
            f"unless the promote/rollback pipeline holds the lock)",
        )
    # Path must exist for the writer to have something to splice on top
    # of (the bash journal_init creates it; we expect the caller's
    # journal_init to have run before any splice call).  EXCEPTION: the
    # `write` op is the first-write-capable durable writer (it creates the
    # journal) — an absent journal is legal there.
    if not jp.exists() and op != "write":
        _die_refused(
            "missing-journal",
            f"journal at {jp} does not exist; caller must run journal_init first",
        )

    return _OPS[op](jp, op_args)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
