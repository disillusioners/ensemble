"""Journal write-side + lock protocol + executor spawn (P2.2 Dispatch B, T4/T5).

Python twin of ``scripts/upgrade/lib.sh``'s journal and lock discipline. The
PROTOCOL — not shared code — is the contract (D-FA5.1): every function here
mirrors its lib.sh counterpart exactly:

* ``journal_read``            — torn-safe read (empty/unparseable → torn).
* ``journal_write``           — ATOMIC: temp file in the same dir + fsync +
                                ``os.replace`` (≡ lib.sh temp + ``mv -f``).
                                A ``kill -9`` mid-write leaves the temp file
                                and the journal intact.
* ``journal_init``            — idempotent empty-journal creation (P2.1
                                schema only; Dispatch-B extensions are added
                                lazily by :func:`ensure_extensions`).
* ``journal_update_field``    — set one top-level field (dict-level
                                read-modify-write of the WHOLE document —
                                see the ADR-034 note below).
* ``journal_history_append``  — newest-last history append.
* ``lock_acquire/release/heartbeat`` — the ``rollback.lock.d`` mkdir-lock:
                                mkdir IS the acquire; ``owner``/``run_id``/
                                ``heartbeat`` files; stale >300s + dead owner
                                → ``mv`` to ``rollback.lock.stale.<pid>`` →
                                re-acquire; owner-dead breaks a fresh
                                heartbeat dir too (lib.sh mirror, both
                                branches). Ownership-guarded heartbeat and
                                release.
* :class:`PendingOp`          — the D-FA1.1 journaled contract record.
* nonce mint/store/verify     — D-FA3.3 ``pending_actions`` keyed by run_id.

ADR-034 BINDING (splice escape discipline — do NOT tighten):
    lib.sh ``journal_update`` splices TEXTUALLY at the LAST occurrence of a
    field name and deliberately tolerates a field name occurring ≥2 times in
    the document (a divergence only synthesizable by hand-edit — e.g. a
    history ``detail`` string containing the word ``in_flight``). This
    module round-trips the document STRUCTURALLY (``json.loads`` → dict →
    mutate → ``json.dumps``): unknown extra fields are carried through, and
    duplicated keys normalize LAST-WINS under ``json.loads`` — the same
    field lib.sh's last-occurrence splice targets — so the tolerance is
    preserved by construction, and NO occurrence-counting assertion exists
    anywhere here. A single-occurrence assert is P2.3 hardening territory
    (ADR-034: ≥2 is the deliberate safety margin against false-positive
    torn writes) — it must NOT be added.

Extensions this module may add to ``releases/state.json`` (all additive,
all written with the same atomic discipline — lib.sh ``journal_update`` on
the P2.1 fields keeps working because its own fields are never removed):

* ``pending_op``      — null | D-FA1.1 record (ONE op at a time).
* ``pending_restart`` — null | "<run_id>" (phase2-plan D2 restart marker).
* ``pending_actions`` — {} | {"<run_id>": {nonce record}} (D-FA3.3).
* ``pending_wakes``   — {} | {"<run_id>": {wake record}} (ADR-039 post-restart arm-notify).
* ``restart_audits``  — {} | {"<run_id>": {audit record}} (agent-restart §6.2, capped 50).
* ``restart_window``  — {"events": [...]} (agent-restart sliding budget list).
* ``db_preflight``    — null | {lane, artifact, bytes, finished_at, fingerprint_sha256, last_checked_at, verdict} (promote-db-preflight-validation D3 — the REMEMBERED backup-artifact identity; ONE compact current-value object, never a history).

Terminal-class alert emission (P2.3 B3/T8a): a module-level sink registry
(:func:`register_alert_sink` — default no-op, last-wins; the daemon boots
the real SSE sink via :func:`broadcaster_alert_sink`) + emission hooks in
:func:`journal_history_append` for the 3 alert kinds (cap-halt / promote
refusal / auto-rollback). Best-effort, never-raises, terminal-class only —
see the ALERT EVENT SET note at the emission section for the full
contract (incl. why launcher burst-abort is deliberately NOT an SSE kind).

Executor spawn (D-FA1.3 / D4, Option D Stage-2.2a):
    :func:`spawn_executor` runs the payload inside a systemd TRANSIENT
    SERVICE unit on Linux+systemd hosts (``systemd-run --unit=ensemble-
    upgrade-<run_id> --wait --collect`` — the unit has neither the
    daemon's pgid lineage nor its cgroup, so it survives BOTH the
    bash-tool killpg sweep AND KillMode=mixed unit teardown;
    architecture-recommendation.md §5). On non-Linux / no-systemd hosts
    it falls back to ``subprocess.Popen(..., start_new_session=True)``
    (≡ double-fork + ``setsid`` — designed launchd-semantics behavior,
    not a fallback). On a unit-managed host where the transient start is
    unavailable it REFUSES LOUDLY (journal ``refusal`` event with
    ``reason=executor-systemd-unavailable`` + :class:`ExecutorSystemdUnavailable`)
    — never a silent setsid fallback. The spawned executor is deliberately
    NOT registered in ``BashProcessRegistry`` (or anywhere else): the
    tool harness's SIGTERM teardown must never reach it. stdio →
    ``<install_dir>/data/upgrade.log``; env is ALLOWLISTED (R-SR09 — no
    ``.env`` passthrough, no API keys), threaded into the unit via
    ``--setenv``.

L8 (tidier, P2.3 final batch): this module is deliberately large — the
module split (journal / lock / nonce / alert) is fenced to the post-P2.3
refactor pass (decisions.md "P2.3 Gate Rulings & Fences" item 2); do not
grow it further without pulling that fence.

Size rationale: ~4720 lines MEASURED 2026-11-11 (M13 re-baseline; was ~2017 at
this fence's mint — the D2a supervision surface, the reclaim/closer twins
and the builtin/allowlist families landed INSIDE the fence; flagged, not
quietly accepted) is the protocol twin of scripts/upgrade/lib.sh
supervision section + the journal/lock/nonce/alert/spawn tool surface —
the single journal protocol home. Splitting the protocol twin from the
tool surface would force every contract change to touch two modules.
"""

# Size rationale (~3760 lines, refreshed 2026-10-30 — was ~3433 at the
# promote-preflight-hang close, ~3050 at the P2 journal hardening):
# single-source-of-truth for the upgrade journal —
# schema (JOURNAL_EMPTY + PendingOp + PendingWake), atomic I/O,
# reconcile/expiry + the agent-restart additive surface (restart_audits /
# restart_window / close_stale_restart_arm / the terminal-event
# constants), F2 nonce state, owner-heartbeat accessor
# (journal_owner_heartbeat_fresh, the W4/C8 two-signal sweep input) and
# the R1 sweep-refusal rulings' journal-side state. The growth is the
# audit surface consolidating; splitting would spread the schema across
# importers. The L8 module-split fence stands — do NOT grow it further
# without pulling that fence; the restart lane rides the same protocol
# home by design (§6.1 decision A — one locked envelope). Do NOT split.

from __future__ import annotations

import asyncio
import copy
import fnmatch
import hashlib
import json
import logging
import math
import os
import re
import secrets
import shutil
import subprocess
import sys  # r-f82e cycle 0 detector bug fix: bare `sys.platform` reference
            # in the then-named _scope_detect_real (now _service_detect_real)
            # raised NameError on every call, silently
            # swallowed by the broad `except Exception:` in the detector —
            # the detector ALWAYS returned a fallback branch regardless of
            # host.
            # cycle 1 fixback: this import is REQUIRED for Item 1(a) — the
            # env= kwarg forwarded to subprocess.run is meaningless if the
            # probe never runs. (Pre-existing; cycle 0 reviewer caught this
            # only as a minor, but it blocked pin 6a outright.)
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, NamedTuple, NoReturn, Literal

from daemon.constants import is_reserved_source

#: The ONE bus + cgroup-leaf helper (user-bus migration, 2026-12-19).  The
#: executor unit is minted on the USER manager by default; the legacy
#: SYSTEM bus survives only as an explicit opt-in / loud auto-fallback
#: (the over-broad polkit grant that made system-bus minting possible is
#: being revoked).  The helper is the STDLIB-ONLY leaf inside the
#: ``ram_guard`` platform seam (the import freeze forbids
#: ``ram_guard → daemon``); the permitted direction ``tools/* → ram_guard``
#: carries it here.  ``daemon/systemd_transient.py`` is a re-export shim.
from daemon.services.ram_guard.platform import systemd_bus as _st

logger = logging.getLogger(__name__)

# ── Constants (mirror scripts/upgrade/lib.sh — single source is lib.sh; a
# drift here is a protocol violation, not a config knob) ────────────────────
ROLLBACK_CAP_24H = 12           # lib.sh ROLLBACK_CAP_24H
LOCK_HEARTBEAT_REFRESH_S = 30   # lib.sh LOCK_HEARTBEAT_S
LOCK_STALE_S = 300              # lib.sh LOCK_STALE_S
# Fix #6 (2026-11-14 incident §5.5): stale-broken lock siblings
# (rollback.lock.d.stale.<pid>) older than this are reaped at acquire
# time. 7d conservative default, env-overridable; mirrors the lib.sh
# launcher twins (ROLLBACK_LOCK_STALE_PRUNE_S). Garbage env values fall
# back to the default via _env_int (a garbage bound reading as 0 would
# reap FRESH siblings — the inverse failure).
ROLLBACK_LOCK_STALE_PRUNE_S_DEFAULT = 7 * 24 * 60 * 60
NONCE_TTL_S = 8 * 60 * 60       # §4.3 nonce TTL (480min = 8h; widened from 60min per Emperor directive 2026-12-20, dated amendment to ADR-036)
USER_ORIGIN_WINDOW_S = 60 * 60  # user-origin provenance window TTL (DF-4 60min hazard boundary; UNCHANGED at 60min — a SEPARATE control from the nonce TTL; consumed by manager.stamp_user_origin_window)
PENDING_OP_EXPIRE_RESTART_S = 30 * 60    # D-FA1.1 restart +30min
PENDING_OP_EXPIRE_PROMOTE_S = 10 * 60    # D-FA1.1 promote +10min outer window
RECONCILE_GRACE_S = 10 * 60     # grace past expires_at before a dead op is
                                # cleared as crashed-pre-open

# P2 (decision (b) / C-7 / D-P2.6): owner heartbeat freshness for the
# sweep's THREE-signal defense. The shell lane writes
# `in_flight.last_heartbeat` (epoch SECONDS — int) via the splice path
# (`_splice_journal set-in-flight-field last_heartbeat "$(_now_epoch)"`).
# The sweep reader here converts that epoch to an ISO-8601 form for
# comparison with `datetime.now()`; the field-type contrast with
# `PendingOp.owner_heartbeat_at` (ISO STRING) is intentional — the two
# fields are TYPES-pinned separately. `OWNER_HEARTBEAT_FRESH_S = 60`
# is the freshness window; `EXECUTOR_STALENESS_WINDOW_S` (sweep-side,
# 900s) remains the upper bound for evidence-age, the wider backstop.
OWNER_HEARTBEAT_FRESH_S: int = 60

JOURNAL_EMPTY: dict[str, Any] = {
    "current": None,
    "previous": None,
    "in_flight": None,
    "rollback_window_count": {"24h": 0, "window_start": None},
    "cooldown_until": None,
    "quarantined": [],
    "history": [],
}

# Nonce: CONFIRM- + 8 base32 chars (§4.3). The grouped rendering
# (CONFIRM-XXXX-XXXX, §2.1 example) is accepted as an equivalent echo —
# comparisons normalize internal dashes.
_NONCE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
NONCE_RE = re.compile(r"^CONFIRM-[A-Z2-7]{8}$")


def now_iso() -> str:
    """UTC ISO-8601 timestamp — journal fields are ISO (lib.sh ``_now_iso``)."""
    return datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso_utc(ts: Any) -> datetime | None:
    """Parse ``YYYY-MM-DDTHH:MM:SSZ``; ``None`` on garbage (fail-closed)."""
    if not isinstance(ts, str) or not ts:
        return None
    try:
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def iso_plus(ts: str, delta_s: int) -> str:
    """journal ISO + seconds → ISO (TTL/expiry arithmetic)."""
    base = parse_iso_utc(ts)
    if base is None:
        return now_iso()
    return (base + timedelta(seconds=delta_s)).strftime("%Y-%m-%dT%H:%M:%SZ")


def mint_run_id() -> str:
    """D-FA1.1 run id: ``r-<utcstamp>-<4hex>`` (cross-death join key)."""
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"r-{stamp}-{secrets.token_hex(2)}"


def mint_nonce() -> str:
    """§4.3 nonce: ``CONFIRM-`` + 8 base32 chars (secrets — unguessable)."""
    body = "".join(secrets.choice(_NONCE_ALPHABET) for _ in range(8))
    return f"CONFIRM-{body}"


def nonce_grouped(nonce: str) -> str:
    """The §2.1 grouped rendering ``CONFIRM-XXXX-XXXX`` (display parity)."""
    if NONCE_RE.match(nonce):
        return f"CONFIRM-{nonce[8:12]}-{nonce[12:16]}"
    return nonce


def nonce_normalize(value: str | None) -> str:
    """Normalize a nonce echo: uppercase, strip internal dashes/whitespace."""
    if not isinstance(value, str) or not value:
        return ""
    return re.sub(r"[-\s]", "", value.strip()).upper()


def nonce_equals(stored: str, echoed: str | None) -> bool:
    a = nonce_normalize(stored)
    b = nonce_normalize(echoed)
    return bool(a) and bool(b) and a == b


def nonce_in_content(stored_nonce: str, content: str | None) -> bool:
    """Does the triggering message content carry the nonce? Accepts the
    canonical ``CONFIRM-XXXXXXXX`` and the grouped ``CONFIRM-XXXX-XXXX``
    renderings (§2.1 example), dash- and whitespace-insensitively on both
    sides (a user's echo may drop or regroup the dashes)."""
    if not content or not stored_nonce:
        return False
    canonical = nonce_normalize(stored_nonce)
    grouped = nonce_grouped(stored_nonce)
    flat = re.sub(r"[-\s]+", "", content).upper()
    if canonical and canonical in flat:
        return True
    grouped_norm = nonce_normalize(grouped)
    if grouped_norm and grouped_norm in flat:
        return True
    return grouped.upper() in content.upper()


# ── Journal (torn-safe read / atomic write — lib.sh D4 discipline) ──────────


class JournalTorn(Exception):
    """``releases/state.json`` is empty/unparseable — mutations must refuse."""


class JournalCandidateRefused(JournalTorn):
    """A candidate journal document FAILED validation and was NOT promoted.

    DERIVES FROM ``JournalTorn`` ON PURPOSE (plan §3.3 C1): the serving-green
    closer catches ``except (uj.JournalTorn, OSError, KeyError)`` —
    ``daemon/services/upgrade_journal_sweep.py:2771`` and ``:2909`` — and a
    refusal raised as a bare ``Exception`` (or as an unrelated class) would
    ESCAPE both handlers ⇒ the ``journal_write_failed`` disposition and the
    M5 latch would be lost, and the closer would crash instead of deferring.
    The narrower class is therefore a ``JournalTorn`` SUBCLASS, and the
    closer's ``except`` lines stay untouched.
    """


class JournalArchiveFailed(JournalTorn):
    """The rotation ARCHIVE could not be written ⇒ the trim is ABORTED.

    Also a ``JournalTorn`` subclass (same reason as
    :class:`JournalCandidateRefused`): the closer's narrow handlers must
    catch it and DEFER, never crash.
    """


# ── the shared verdict vocabulary (plan §3.1) ───────────────────────────────
#
# MIRROR of ``scripts/upgrade/journal_read.py``'s verdict machinery.  The
# daemon lane may NOT import that helper (the frozen binary does not carry
# ``scripts/``), so the algorithm is written twice and the two copies are
# held together by the cross-family parity pin in
# ``tests/unit/tools/test_upgrade_journal.py`` (same bytes => same token).
# EVERY change to one copy MUST be mirrored in the other.
#
# FIVE tokens, identical in every family (the shell helper, this daemon lane,
# and the launcher lane's structural equivalent).  THE TOKEN — never an exit
# code — is the cross-family parity surface; the exit code stays a coarse
# transport (0 = ran + success, 1 = ran + content verdict, 2 = validator
# unavailable).
#
#   ok                      a complete document, no trailing bytes (write OK)
#   ok-with-trailing-bytes  a complete JSON value was parsed and trailing
#                            bytes follow -> TOLERATED with a LOUD warning,
#                            NEVER a write target
#   truncated               no complete JSON value could be parsed; the content
#                            ends mid-document (EOF inside a string literal is
#                            truncated BY RULE — the X1 case lives here)
#   unbalanced              structural imbalance detected by the string-aware
#                            counter
#   unavailable             the validator could not run -> the verdict is
#                            UNKNOWN; never reported as a content verdict
#
JOURNAL_VERDICT_OK = "ok"
JOURNAL_VERDICT_OK_TRAILING = "ok-with-trailing-bytes"
JOURNAL_VERDICT_TRUNCATED = "truncated"
JOURNAL_VERDICT_UNBALANCED = "unbalanced"
JOURNAL_VERDICT_UNAVAILABLE = "unavailable"

JOURNAL_VERDICT_TOKENS = (
    JOURNAL_VERDICT_OK,
    JOURNAL_VERDICT_OK_TRAILING,
    JOURNAL_VERDICT_TRUNCATED,
    JOURNAL_VERDICT_UNBALANCED,
    JOURNAL_VERDICT_UNAVAILABLE,
)

# JSON's insignificant whitespace (RFC 8259): space, tab, LF, CR.
_JOURNAL_JSON_WS = " \t\n\r"

# The verdict domain is the PROCESSED bytes (the bytes bash would hold after
# ``json="$(cat "$jp")"``): every NUL byte is DROPPED and every trailing
# newline is STRIPPED.  This is the domain the shell lane's scanner sees and
# it is pinned by corpus row G5 (``{"a":"x\<NUL>"}`` — the dropped NUL lets
# the backslash escape the closing quote, so the string never closes).  The
# daemon's strict ``journal_read`` keeps its OWN byte domain (unchanged) —
# only the VERDICT surface is aligned with the shell lane.
_JOURNAL_VERDICT_WS_BYTES = b" \t\n\v\f\r"


class JournalVerdict(NamedTuple):
    """One verdict: the token plus its machine-readable detail."""

    token: str
    detail: dict[str, Any]


def _journal_processed_bytes(raw: bytes) -> bytes:
    """The PROCESSED-bytes domain (NUL dropped, trailing newlines stripped)."""
    return raw.replace(b"\x00", b"").rstrip(b"\n")


def _journal_eof_in_string(data: bytes) -> bool:
    """True when the document ends WHILE INSIDE A string literal (P3).

    Escape/quote rules identical to the shell lane's scanner: a backslash
    inside a string consumes the next byte; a quote toggles the string state.
    """
    in_str = 0
    esc = 0
    for c in data:
        if esc:
            esc = 0
            continue
        if c == 0x5C:            # backslash
            if in_str:
                esc = 1
            continue
        if c == 0x22:            # quote
            in_str = 1 - in_str
            continue
    return bool(in_str)


def _journal_balance_scan(data: bytes) -> bool:
    """String-AWARE brace/bracket balance (the fallback classifier, P4).

    Mirrors the shell lane's ``_balance_scan``: a backslash inside a string
    consumes the next byte; a quote toggles the string state; braces and
    brackets are counted only OUTSIDE a string.  The document is balanced
    when the counts match AND the string state is closed at EOF.
    """
    ob = cb = os_ = cs = 0
    in_str = 0
    esc = 0
    for c in data:
        if esc:
            esc = 0
            continue
        if c == 0x5C:            # backslash
            if in_str:
                esc = 1
            continue
        if c == 0x22:            # quote
            in_str = 1 - in_str
            continue
        if in_str:
            continue
        if c == 0x7B:            # {
            ob += 1
        elif c == 0x7D:          # }
            cb += 1
        elif c == 0x5B:          # [
            os_ += 1
        elif c == 0x5D:          # ]
            cs += 1
    return ob == cb and os_ == cs and in_str == 0


def _journal_longest_valid_prefix(data: bytes) -> tuple[Any, int] | None:
    """Parse the LONGEST VALID PREFIX of ``data`` as a JSON value.

    Returns ``(value, end_offset_in_bytes)`` when a complete JSON value sits
    at the HEAD of the document, else ``None``.

    * BYTE-TOLERANT: the bytes are decoded with ``surrogateescape`` so an
      invalid-UTF-8 byte inside a string does not REFUSE the document (the
      bash scanner tolerates it — corpus row ``11-invalid-utf8``; a naive
      ``json.loads`` on the raw bytes would refuse it and break the
      cross-family parity on the plan's own corpus).
    * NO BACKWARDS SCAN: the value must START at the head of the document
      (a backwards scan would report a trailing-bytes verdict on the ``1`` of
      ``{"a":1,}`` — corpus row 13).
    """
    text = data.decode("utf-8", "surrogateescape")
    idx = 0
    n = len(text)
    while idx < n and text[idx] in _JOURNAL_JSON_WS:
        idx += 1
    if idx >= n:
        return None
    try:
        value, end = json.JSONDecoder().raw_decode(text, idx)
    except (ValueError, RecursionError):
        return None
    end_bytes = len(text[:end].encode("utf-8", "surrogateescape"))
    return value, end_bytes


def journal_verdict_for_bytes(raw: bytes) -> JournalVerdict:
    """The shared verdict for one document (plan §3.1's precedence).

    P1 AVAILABILITY — the validator could not run             -> unavailable
    P2 REAL JSON PARSE of the longest valid prefix             -> ok /
                                                                 ok-with-trailing-bytes
    P3 no complete parse AND EOF inside a string literal       -> truncated
    P4 no complete parse AND string-aware structural imbalance -> unbalanced
    P5 no complete parse, structurally balanced, not a document -> truncated

    The caller owns P1 (a caller that cannot obtain the bytes at all decides
    ``unavailable``); this function classifies the bytes it was handed.
    """
    data = _journal_processed_bytes(raw)
    parsed = _journal_longest_valid_prefix(data)
    if parsed is not None:
        _value, end = parsed
        trailing = data[end:]
        # Insignificant whitespace AFTER the value is not trailing bytes.
        trimmed = trailing.rstrip(_JOURNAL_VERDICT_WS_BYTES)
        if not trimmed:
            return JournalVerdict(JOURNAL_VERDICT_OK, {"valid_prefix_bytes": end})
        return JournalVerdict(
            JOURNAL_VERDICT_OK_TRAILING,
            {
                "valid_prefix_bytes": end,
                "trailing_bytes": len(trimmed),
                "trailing_first": trimmed[0],
                "trailing_last": trimmed[-1],
            },
        )
    if _journal_eof_in_string(data):
        return JournalVerdict(
            JOURNAL_VERDICT_TRUNCATED,
            {"reason": "eof-inside-string", "valid_prefix_bytes": 0},
        )
    if not _journal_balance_scan(data):
        return JournalVerdict(
            JOURNAL_VERDICT_UNBALANCED,
            {"reason": "structural-imbalance", "valid_prefix_bytes": 0},
        )
    return JournalVerdict(
        JOURNAL_VERDICT_TRUNCATED,
        {"reason": "no-complete-parse", "valid_prefix_bytes": 0},
    )


def journal_verdict(install_dir: Path) -> str:
    """The shared verdict TOKEN for the journal at ``install_dir``.

    Never raises for a content verdict.  An absent/unreadable journal is
    ``unavailable`` (the validator could not obtain a document => the verdict
    is UNKNOWN; there is no "absent" token in the shared vocabulary).
    """
    jp = journal_path(install_dir)
    try:
        raw = jp.read_bytes()
    except OSError:
        return JOURNAL_VERDICT_UNAVAILABLE
    return journal_verdict_for_bytes(raw).token


def journal_path(install_dir: Path) -> Path:
    return install_dir / "releases" / "state.json"


def journal_read(install_dir: Path) -> dict[str, Any]:
    """Torn-safe read. Raises :class:`JournalTorn` when the journal is
    empty/unparseable (lib.sh ``journal_read`` exit-1 analogue — callers
    treat torn as halt-for-human, never trust, never write over it).

    The refusal DECISION and the exception TYPE are unchanged (absent /
    unreadable / empty / unparseable -> ``JournalTorn``; a malformed
    UTF-8 stream still raises ``UnicodeDecodeError`` exactly as before), so
    no existing caller moves — including the closer's narrow
    ``except (uj.JournalTorn, OSError, KeyError)`` clauses in
    ``daemon/services/upgrade_journal_sweep.py``.

    What DID change is the MESSAGE: it now NAMES the shared verdict
    (plan §3.1) so an operator can see WHICH class the refusal is
    (``truncated`` / ``unbalanced`` / ``unavailable``) without re-running a
    scanner.  The verdict is computed on the PROCESSED bytes (NUL dropped,
    trailing newlines stripped) so it agrees with the shell lane token for
    token on the same file.
    """
    jp = journal_path(install_dir)
    try:
        raw = jp.read_bytes()
    except FileNotFoundError:
        raise JournalTorn(
            f"journal absent at {jp} (verdict: {JOURNAL_VERDICT_UNAVAILABLE})"
        )
    except OSError as exc:
        raise JournalTorn(
            f"journal unreadable at {jp}: {exc} "
            f"(verdict: {JOURNAL_VERDICT_UNAVAILABLE})"
        )
    verdict = journal_verdict_for_bytes(raw)
    token = verdict.token
    text = raw.decode("utf-8")
    if not text.strip():
        raise JournalTorn(f"journal at {jp} is EMPTY (torn write?) (verdict: {token})")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise JournalTorn(
            f"journal at {jp} is unparseable (torn write?) (verdict: {token})"
        )
    if not isinstance(data, dict):
        raise JournalTorn(f"journal at {jp} is not a JSON object (verdict: {token})")
    return data


def journal_owner_heartbeat_fresh(install_dir: Path) -> bool:
    """Three-signal defense #1 — heartbeat freshness (P2 / decisions (b) /
    D-P2.6 / C-2 + C-3 + C-7 / T2.5 / AC4).

    Re-reads the journal from disk and checks ``in_flight.last_heartbeat``.
    Returns True iff the stamp exists AND is within ``OWNER_HEARTBEAT_FRESH_S``
    (60s by default) of `datetime.now(tz=timezone.utc)`. Fail-closed: a
    missing field, an unparseable stamp, a torn journal, or a missing file
    ALL return False (the sweep falls through to ``os.kill`` + cgroup as the
    OTHER two signals; any single signal true ⇒ leave pending_op alone).

    The ``in_flight`` field is the shell-owned heartbeat (epoch int; the
    splice path writes it).  ``PendingOp.owner_heartbeat_at`` (ISO string)
    is NOT read by this accessor, nor by the sweep's
    ``_executor_alive_recent``: the field has zero writers by design and
    the once-documented ``owner_heartbeat_at or armed_at`` fallback is
    comment-only (round-2 B8, measured — with a stale hb the pid signal
    is the only remaining evidence).  This accessor is READ-ONLY — it
    never writes anything to the journal.
    accessor is READ-ONLY — it never writes anything to the journal.
    """
    try:
        data = journal_read(install_dir)
    except JournalTorn:
        return False
    except OSError:
        return False
    inf = data.get("in_flight") if isinstance(data, dict) else None
    if not isinstance(inf, dict):
        return False
    hb_raw = inf.get("last_heartbeat")
    if not isinstance(hb_raw, (int, float)):
        # The shell writer stamps epoch SECONDS as int (`_now_epoch`)
        # per D-P2.6 — float values would be a foreign-writer drift.
        # Anything else (string, None, bool) → not actionable; fall
        # through.
        return False
    try:
        stamp = datetime.fromtimestamp(int(hb_raw), tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return False
    age_s = (datetime.now(tz=timezone.utc) - stamp).total_seconds()
    return 0 <= age_s <= OWNER_HEARTBEAT_FRESH_S


# ── D1 (2026-11-11): the ONE stale-txn reclaim predicate ───────────────────
#
# THE STARVATION (observed 2026-11-11): THREE mechanisms disagreed on when a
# stale promote/restart txn stops blocking a new arm —
#   (1) the TOOL busy-check arms (upgrade_tools.py system_upgrade /
#       system_restart) refused FOREVER on a dead pre-flip txn;
#   (2) the DAEMON-side sweep never disposed it (reconcile_pending_op
#       returns None whenever ``in_flight`` is a dict — "promote.sh's txn is
#       live — the op tracks a real run");
#   (3) only the SHELL preflight cleared it (lib.sh adopt_stale_txn comp3
#       FAST PATH — "sweep — orphaned pre-flip promote txn cleared at
#       promote preflight", 03:33:48Z).
# The shell lane's rule is the REFERENCE (the brief: "match the shell lane's
# existing rule exactly, do not invent a third"); this module now OWNS it
# and BOTH python consumers call it — no divergent copies remain.
#
# MIRROR of scripts/upgrade/lib.sh (M14 tidier round 3: anchors re-measured
# 2026-11-11 — the old :2354/:2372/:7182 triple had drifted):
#   _txn_heartbeat_stale (lib.sh:2362) — ``in_flight.last_heartbeat`` (epoch
#       int); missing/garbage ⇒ STALE (a live txn is ALWAYS heartbeat-written
#       by journal_open_txn, so an absent value means a hand-edited or
#       legacy journal); stale ⇔ ``now - hb > HEARTBEAT_STALE_S`` (300s).
#   _txn_owner_dead (lib.sh:2380) — ``in_flight.owner_pid``; missing/garbage
#       ⇒ DEAD; ``kill -0`` ESRCH ⇒ DEAD; EPERM ⇒ ALIVE (a foreign-owned
#       owner is never presumed dead — breaking it would trample live work).
#   adopt_stale_txn (lib.sh:7642) comp3 FAST PATH (lib.sh:7680-7685) —
#       heartbeat-stale AND owner-dead ⇒ reclaim NOW (skip the SWEEP_STALE_S
#       =600s age wait); otherwise fall through to the age gate.
#
# The predicate keeps the shell's TWO independent conjuncts: a live owner OR
# a fresh heartbeat ⇒ NOT reclaimable ⇒ the arm is refused (fail-closed, no
# silent double-promote window). ONLY the dead-owner AND stale-heartbeat cell
# reclaims.
TXN_HEARTBEAT_STALE_S: int = 300   # lib.sh HEARTBEAT_STALE_S


def txn_heartbeat_stale(in_flight: Any, now_epoch: int | None = None) -> bool:
    """Is the txn's journal heartbeat stale? (mirror of lib.sh
    ``_txn_heartbeat_stale``)

    ``in_flight.last_heartbeat`` is the SHELL-owned epoch-SECONDS int (the
    same field ``journal_owner_heartbeat_fresh`` reads). Missing/garbage ⇒
    STALE (shell-identical: the liveness dimension owns the decision).
    """
    if not isinstance(in_flight, dict):
        return False
    hb = in_flight.get("last_heartbeat")
    if isinstance(hb, bool) or not isinstance(hb, int):
        # Missing/garbage ⇒ stale (lib.sh: a non-digit heartbeat is stale).
        return True
    now = int(time.time()) if now_epoch is None else int(now_epoch)
    return (now - int(hb)) > TXN_HEARTBEAT_STALE_S


def txn_owner_dead(in_flight: Any) -> bool:
    """Is the txn's owner process dead? (mirror of lib.sh
    ``_txn_owner_dead``)

    Missing/garbage owner_pid ⇒ DEAD (unverifiable); ``kill -0`` ESRCH ⇒
    DEAD; EPERM ⇒ ALIVE (foreign-user owner — never presumed dead). A probe
    error (any other OSError) ⇒ DEAD, mirroring both lib.sh's
    ``kill -0``-failure branch and the daemon closer's
    ``_closer_owner_dead``.
    """
    if not isinstance(in_flight, dict):
        return False
    owner = in_flight.get("owner_pid")
    try:
        pid = int(owner)
    except (TypeError, ValueError):
        return True  # missing/garbage owner pid = unverifiable ⇒ dead
    if pid <= 0:
        return True
    try:
        return not _pid_alive(pid)
    except OSError:
        # A probe error is NOT evidence of life (shell-identical).
        return True


def txn_is_reclaimable(
    in_flight: Any, now_epoch: int | None = None
) -> tuple[bool, str]:
    """THE shared predicate — the single source of truth for "may this stale
    txn be disposed so a new arm may proceed?".

    Returns ``(reclaimable, reason)``. ``reason`` is a stable machine-ish
    label (``no-in-flight`` / ``owner-alive`` / ``heartbeat-fresh`` /
    ``heartbeat-stale+owner-dead``) for the refusal text and the history row.

    RECLAIMABLE ⇔ heartbeat stale AND owner dead (the shell's comp3 FAST
    PATH). A live owner OR a fresh heartbeat ⇒ NOT reclaimable (fail-closed).

    PREDICATE-DIVERGENCE NOTE (tidier round 3, deliberate — do NOT "fix"):
    the LAUNCHER'S BOOT RECLAIM (launcher.sh:2889 "owner_dead ALONE is
    reclaimable" / :3345 the comp3-owner-dead bounded confirm) reclaims on
    DEAD-ALONE; this tool/sweep predicate requires STALE AND DEAD. The
    divergence is INTENTIONAL: at boot a dead owner is unambiguous (no
    process can be refreshing a dead pid's heartbeat, and the boot has
    already won the singleton race), while the TOOL/SWEEP lane competes
    with live promotes — a DEAD-ALONE rule there would reopen the
    double-promote window (a promote that just minted a txn and whose
    executor pid lookup glitched would be reclaim-able mid-flight). Keep
    both; "ONE mechanism" means one per lane, not byte-identical predicates.
    """
    if not isinstance(in_flight, dict):
        return False, "no-in-flight"
    if not txn_owner_dead(in_flight):
        return False, "owner-alive"
    if not txn_heartbeat_stale(in_flight, now_epoch):
        return False, "heartbeat-fresh"
    return True, "heartbeat-stale+owner-dead"


def txn_identity(in_flight: dict[str, Any]) -> str:
    """A stable identity for the txn record — the race-close key.

    THE shared derivation (A3, review round 1): it lived here as a private
    helper AND was triplicated in the daemon closer
    (``upgrade_journal_sweep._closer_txn_identity``) — the closer now
    DELEGATES here, exactly like ``_closer_owner_dead`` delegates to
    ``txn_owner_dead`` (D1, 2026-11-11), so the two can never drift.

    The RESTART lane stamps ``run_id`` into ``in_flight``; the PROMOTE lane
    does NOT (lib.sh ``journal_open_txn`` writes
    {kind,target,started_at,flipped,owner_pid,last_heartbeat,...}) ⇒ fall
    back to ``<target>@<started_at>`` (the same shape the shell twin
    ``launcher.sh``'s ``_js_serving_txn_identity`` derives: stable across
    ticks, distinct per txn).
    """
    run_id = str(in_flight.get("run_id") or "").strip()
    if run_id:
        return run_id
    started = str(in_flight.get("started_at") or "").strip()
    target = str(in_flight.get("target") or "").strip()
    if started:
        return f"{target}@{started}"
    return target


def _pending_op_bound_to_txn(op: PendingOp, in_flight: dict[str, Any]) -> bool:
    """Is this pending_op the SAME run as this txn? (the pending_op tie-in
    rule — a reclaim NEVER clears an op it cannot prove is the dead one)

    * the txn carries a run_id (the RESTART lane's shape) ⇒ the op's run_id
      must equal it;
    * the PROMOTE lane carries NO run_id (it lives in the pipeline lock) ⇒
      tie the op to the txn by KIND plus a PROVABLY DEAD executor stamp
      (``owner_kind == "executor"`` and its pid is dead — the same death the
      txn evidences). An op still stamped ``tool-arm`` (the executor never
      ran) is NOT cleared here: the txn's own clearance unblocks the
      existing expiry closure for that op instead.
    """
    txn_run = str(in_flight.get("run_id") or "").strip()
    if txn_run:
        return op.run_id == txn_run
    if op.kind != str(in_flight.get("kind") or ""):
        return False
    if op.owner_kind != "executor":
        return False
    try:
        return not _pid_alive(op.owner_pid)
    except OSError:
        return True


def reclaim_stale_txn(install_dir: Path, *, actor: str) -> str | None:
    """Dispose an ORPHANED txn (dead owner + stale heartbeat) so a new arm
    is not starved by it — the python twin of lib.sh ``adopt_stale_txn``'s
    comp3 FAST PATH (the flipped:false ⇒ clear branch).

    Claim-before-adopt (single winner), mirroring the shell's
    "runs UNDER the caller's lock" discipline:

      1. READ the journal; no ``in_flight`` ⇒ nothing to do;
      2. the SHARED predicate (``txn_is_reclaimable``) ⇒ not reclaimable ⇒
         leave it alone (the caller refuses — fail-closed);
      3. PRE-FLIP scope: a ``flipped`` txn is mid-ceremony — its recovery
         (rollback/quarantine, or the serving-green commit) belongs to the
         shell adopt ceremony and to the daemon's serving-green closer lane,
         NOT to a bare clear. Left untouched here (the reclaim implements the
         shell's ``flipped:false → clear`` branch only);
      4. CLAIM: acquire the pipeline lock (mkdir IS the claim). A dead
         owner's lock is broken by the existing stale-break branches; a LIVE
         owner's lock is NOT breakable ⇒ the claim fails ⇒ no reclaim (the
         arm refuses — fail-closed);
      5. RE-READ + RE-CHECK under the claim: the txn identity must be
         unchanged AND still reclaimable. A concurrent armer that already
         replaced the txn ⇒ its record differs ⇒ NOTHING is cleared (the
         claim is released and the arm's own lock-acquire decides);
      6. DISPOSE under the claim: clear ``in_flight``, clear the
         ``pending_op`` ONLY when it is provably the same run, journal a
         ``sweep`` history row (the shell's event name for this branch),
         release the claim.

    Returns a one-line note when a txn was reclaimed, ``None`` otherwise.

    M5 (tidier round 3) — failure contract, precisely: a torn/absent journal
    and every DISPOSAL write failure are caught and leave everything
    untouched (``None``). The CLAIM-ACQUIRE call (``lock_acquire``) sits
    OUTSIDE the disposal try-block by design — it is the pre-disposal claim,
    not a journal write; a filesystem error inside it (mkdir under a
    read-only ``releases/``) propagates to the caller rather than being
    swallowed. Callers on the boot path wrap this call; the tool path
    surfaces it as a tool error. "Never raises" therefore means "no journal
    I/O error escapes", NOT "no error of any kind".
    """
    try:
        data = journal_read(install_dir)
    except (JournalTorn, OSError) as exc:
        logger.warning(
            "upgrade_journal: reclaim_stale_txn journal read FAILED "
            "(txn left as-is): %s",
            exc,
        )
        return None
    in_flight = data.get("in_flight")
    if not isinstance(in_flight, dict):
        return None
    # WS9b (D2a pass-A follow-up, 2026-11-11) — the kind=restart CARVE-OUT,
    # mirrored from the shell (lib.sh adopt_stale_txn :7557 + launcher sweep
    # :3273). RESTART-kind txns are SELF-COMPLETING: the daemon boot sweep
    # owns them (D-FA4.3 / R-SR13), and a promote/arm lane must never dispose
    # of one out from under restart.sh. The reclaim here is the PRE-FLIP
    # promote-txn clear only; a dead-owner restart txn is left to restart.sh /
    # the boot sweep, exactly as the shell leaves it. (A live restart txn is
    # already protected by the reclaim predicate; this carve-out protects a
    # DEAD-owner one from a bare clear.)
    if str(in_flight.get("kind") or "") == "restart":
        logger.debug(
            "upgrade_journal: reclaim_stale_txn(%s) — kind=restart is "
            "self-completing (restart.sh / daemon boot sweep owns it) — "
            "left untouched",
            actor,
        )
        return None
    reclaimable, reason = txn_is_reclaimable(in_flight)
    if not reclaimable:
        logger.debug(
            "upgrade_journal: reclaim_stale_txn(%s) — txn NOT reclaimable (%s)",
            actor,
            reason,
        )
        return None
    # FLIPPED carve-out (WS9c, D2a pass-A follow-up, 2026-11-11): a
    # ``flipped: true`` txn is MID-CEREMONY — the flip already happened. Its
    # recovery (rollback/quarantine or the serving-green commit-close) is
    # owned by the SHELL adopt ceremony and the daemon's serving-green closer
    # lane, NOT by a bare in-lane clear. Reclaiming it here would roll a
    # live-ish ceremony's bookkeeping away and could let a later boot sweep
    # distrust a landed flip — so the tool/sweep reclaim lane NEVER disposes a
    # flipped txn (UNREACHABLE from this lane by construction, pinned by
    # test_reclaim_leaves_a_flipped_txn_untouched). The shell's adopt_stale_txn
    # flipped branch (lib.sh adopt_stale_txn) is the sole owner of that
    # disposition.
    if in_flight.get("flipped") is True:
        logger.info(
            "upgrade_journal: reclaim_stale_txn(%s) — txn kind=%s target=%s is "
            "FLIPPED (mid-ceremony) — left untouched (the adopt ceremony / "
            "the serving-green closer own the flipped branch)",
            actor,
            in_flight.get("kind", "?"),
            in_flight.get("target", "?"),
        )
        return None
    txn_key = txn_identity(in_flight)
    claim_run_id = f"reclaim-{mint_run_id()}"
    acquired, busy_run = lock_acquire(install_dir, claim_run_id)
    if not acquired:
        logger.info(
            "upgrade_journal: reclaim_stale_txn(%s) — pipeline lock held "
            "(run_id=%s) — not reclaiming",
            actor,
            busy_run,
        )
        return None
    try:
        try:
            fresh = journal_read(install_dir)
        except (JournalTorn, OSError) as exc:
            logger.warning(
                "upgrade_journal: reclaim_stale_txn re-read FAILED (txn "
                "left as-is): %s",
                exc,
            )
            return None
        fresh_inf = fresh.get("in_flight")
        if not isinstance(fresh_inf, dict):
            return None  # already disposed by someone else
        if txn_identity(fresh_inf) != txn_key:
            # A NEW txn replaced the one we judged — it is NOT ours to clear
            # (the concurrent armer's record wins; the arm's own lock
            # acquisition is the final arbiter).
            logger.info(
                "upgrade_journal: reclaim_stale_txn(%s) — txn identity changed "
                "(%s → %s) — nothing cleared",
                actor,
                txn_key,
                txn_identity(fresh_inf),
            )
            return None
        still_ok, still_reason = txn_is_reclaimable(fresh_inf)
        if not still_ok or fresh_inf.get("flipped") is True:
            logger.info(
                "upgrade_journal: reclaim_stale_txn(%s) — txn no longer "
                "reclaimable under the claim (%s) — nothing cleared",
                actor,
                still_reason,
            )
            return None
        op = PendingOp.from_json(fresh.get("pending_op"))
        op_run_id = ""
        try:
            ensure_extensions(install_dir)
            journal_update_field(install_dir, "in_flight", None)
            if op is not None and _pending_op_bound_to_txn(op, fresh_inf):
                op_run_id = op.run_id
                clear_pending_op(install_dir)
            journal_history_append(
                install_dir,
                "sweep",
                f"orphaned txn reclaimed by {actor} (kind="
                f"{fresh_inf.get('kind', '?')} target={fresh_inf.get('target', '?')} "
                f"identity={txn_key} reason=heartbeat-stale+owner-dead; "
                f"pending_op={op_run_id or 'none'})",
            )
        except (JournalTorn, OSError, KeyError) as exc:
            logger.warning(
                "upgrade_journal: reclaim_stale_txn disposal write FAILED "
                "(txn left as-is — operator inspects %s): %s",
                journal_path(install_dir),
                exc,
            )
            return None
        return (
            f"orphaned txn reclaimed by {actor} (kind={fresh_inf.get('kind', '?')} "
            f"target={fresh_inf.get('target', '?')} identity={txn_key})"
        )
    finally:
        # The claim is ours — release it (the pipeline is free again).
        try:
            lock_release(install_dir)
        except OSError as exc:  # pragma: no cover — file I/O only
            logger.warning(
                "upgrade_journal: reclaim_stale_txn lock release FAILED: %s", exc
            )


def journal_init(install_dir: Path) -> None:
    """Create the empty P2.1 journal if absent (idempotent — lib.sh twin)."""
    jp = journal_path(install_dir)
    if jp.is_file():
        return
    jp.parent.mkdir(parents=True, exist_ok=True)
    journal_write(install_dir, dict(JOURNAL_EMPTY))


# ── the bounded-history rotation (plan §3.4) ─────────────────────────────────
#
# THE TWO CEILINGS (the BYTE ceiling binds FIRST — §3.4.1):
#   JOURNAL_BYTE_CEILING_BYTES  65 536  PRIMARY   — the WHOLE document
#   JOURNAL_ENTRY_CEILING           400  SECONDARY — the history rows
#
# THE ROTATION (drop-oldest ONLY, ARCHIVE-FIRST):
#   1. the trim instant T is FIXED BEFORE the candidate is built (the audit
#      row must not be circular: it names the archive it wrote);
#   2. the CANDIDATE is the document as it will be written (append first,
#      then trim — one write, one candidate);
#   3. the audit row's SIZE BUDGET is reserved BEFORE the keep is computed
#      (the keep must not depend on the not-yet-known audit content);
#   4. the keep runs NEWEST-FIRST while the ceiling holds;
#   5. the AUDIT ROW is INSIDE the kept set (Ari's ruling on the plan) and
#      is written LAST ⇒ it is the file's newest entry;
#   6. the ARCHIVE (the rotated rows) is written and fsynced BEFORE any row
#      leaves the live document — if the archive write fails the trim is
#      ABORTED and the live document is left byte-identical (never remove
#      rows whose archive did not land);
#   7. the final document (kept rows + the audit row) is written ONCE and is
#      within BOTH ceilings in that ONE write.
#
# ROWS AN OPEN TXN STILL REFERENCES ARE NEVER DROPPED: every row with
# ``ts >= in_flight.started_at`` plus the newest JOURNAL_PROTECTED_NEWEST_ROWS
# rows are protected (plan §3.4's rotation rule).
#
# MIRROR: ``scripts/upgrade/journal_splice.py`` carries the SAME algorithm
# (the daemon lane may NOT import ``scripts/`` — the frozen binary does not
# carry it).  The two copies are held together by the cross-family parity
# pin in ``tests/unit/tools/test_upgrade_journal_write_hardening.py``.
JOURNAL_BYTE_CEILING_BYTES = 65_536
JOURNAL_ENTRY_CEILING = 400
JOURNAL_AUDIT_RESERVE_BYTES = 216
JOURNAL_PROTECTED_NEWEST_ROWS = 50
JOURNAL_ROTATED_EVENT = "history_rotated"
JOURNAL_ARCHIVE_DIRNAME = "journal-history"
# The archive SEQUENCE bound (review FIX 1): how many archives may share one
# second-resolution stamp before the rotation gives up.  Each rotation in
# the same second gets its own name (see ``_reserve_archive_path``).
JOURNAL_ARCHIVE_SEQ_MAX = 1000


def _reserve_archive_path(arch_dir: Path, ts: str) -> Path:
    """RESERVE a UNIQUE archive path for this rotation (review FIX 1).

    THE DEFECT THIS FIXES: the archive was named ``<UTC-ts>.json`` — a
    SECOND-resolution stamp.  Two rotations inside the same second
    resolved to the SAME path, and the archive write is temp + fsync +
    ``os.replace`` ⇒ the second rotation REPLACED the first one's
    archive.  The first rotation's rows were then in NO archive and no
    longer in the live document: SILENT DATA LOSS, with a 0 exit code and
    nothing logged.

    THE SHAPE: ``<UTC-ts>.<NNNNNN>.json`` — the second-resolution stamp
    (UNCHANGED) plus a fixed-width zero-padded sequence.  The three
    "newest by name" selectors are PURE LEXICAL SORTS, so a fixed-width
    suffix keeps them ordering the archives by rotation time.

    THE RESERVATION: the name is claimed with an EXCLUSIVE create
    (``O_CREAT | O_EXCL``), so two lanes rotating in the same second
    cannot claim the same name — the loser simply takes the next
    sequence number.  (A mere "does it exist?" probe would be a race:
    both lanes could see it absent and both write it.)

    Raises ``JournalArchiveFailed`` when no unique name is available.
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
            raise JournalArchiveFailed(
                f"journal rotation archive directory UNUSABLE at {arch_dir}: "
                f"{exc} — the trim is ABORTED and the live document is left "
                "byte-identical"
            ) from exc
        else:
            os.close(fd)
            return candidate
    raise JournalArchiveFailed(
        f"journal rotation could not claim a unique archive name under "
        f"{arch_dir} for {ts} (tried {JOURNAL_ARCHIVE_SEQ_MAX} sequences) — "
        "the trim is ABORTED and the live document is left byte-identical"
    )


def _compact_json(value: Any) -> str:
    """The house compact form (``separators=(",", ":")``) — the byte shape
    every journal write uses."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _compact_bytes(value: Any) -> int:
    """The BYTE length of the compact form (never a character count — the
    G14 lesson: a size threshold must be measured in the unit it is
    denominated in)."""
    return len(_compact_json(value).encode("utf-8"))


def _history_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The candidate's history rows (the dict rows only — a non-dict row is
    not a row the rotation can account for)."""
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
    """The trim's audit row — a journal history entry, event
    ``history_rotated`` (plan §3.4's N3 mechanism)."""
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
    """The keep/rotate split (the plan §3.4.2 arithmetic, DERIVED).

    ``overhead_bytes`` — the candidate document's bytes EXCLUDING the history
    value (everything else in the document, byte for byte).

    The keep rule (one write, one candidate)::

        keep e while doc_bytes([e] + kept) + 1 + audit_reserve <= 65536

    where ``doc_bytes`` is the whole document (the history value included)
    and ``+ 1 + audit_reserve`` is the separator plus the audit row that
    follows the kept set.  A row that an OPEN txn still references (or one
    of the newest ``JOURNAL_PROTECTED_NEWEST_ROWS``) is NEVER dropped —
    the ceiling may then be exceeded, which is VISIBLE (the audit row) but
    never blocking (plan §3.4: recovery is never blocked by hygiene).

    THE PROTECTION PREDICATE — exactly what it is (review, disclosure): a
    row is never dropped if (a) its ``ts`` is >= ``in_flight.started_at``
    (the open txn's TIMESTAMP FLOOR — a lexicographic compare over the
    house ISO-8601 UTC form), or (b) it is one of the newest
    ``JOURNAL_PROTECTED_NEWEST_ROWS`` (50) rows — a blanket, no ts test.
    PER-ENTRY IDENTITY (a ``run_id`` match against the txn) is NOT
    performed: a row carrying the txn's run_id but an OLDER ts than
    ``started_at`` is protected only by the newest-50 blanket.  Stated so
    no reader assumes txn-id-aware retention.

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
        # the history value's bytes with this row added:
        #   "[" + rows + "," * (rows - 1) + "]"      (compact separators)
        trial_bytes = overhead_bytes + 2 + kept_bytes + size + (trial_rows - 1)
        if (
            trial_bytes + 1 + audit_reserve <= JOURNAL_BYTE_CEILING_BYTES
            # the AUDIT ROW is reserved in the entry test (review W-3):
            # the settled document is kept+1 entries, so the trial must
            # leave room for the audit row it is about to append.  Without
            # the reservation the settled state lands at 401 entries and
            # EVERY later write re-runs the rotation (rotating one row
            # per write — the churn that is also the archive-name
            # collision mechanism).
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
    data is written but its DIRECTORY entry is not yet durable — it is
    reported to the caller, it does NOT un-write the file.
    """
    fd = os.open(str(directory), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_bytes_durably(path: Path, payload: bytes) -> None:
    """THE JOURNAL-GRADE WRITE (plan §3.2's rule, one place):

        write tmp → verify byte count → fsync(tmp) → rename → fsync(dir)

    On any failure BEFORE the rename: the tmp is unlinked and the target is
    left BYTE-IDENTICAL.  The function raises; the caller decides what a
    failure means (the journal write path refuses, the archive path aborts
    the trim).
    """
    tmp = path.with_name(
        f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}."
        f"{uuid.uuid4().hex[:8]}.{int(time.time() * 1000)}"
    )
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
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    try:
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    _fsync_dir(path.parent)


def _release_archive_reservation(
    rotation: dict[str, Any] | None,
) -> None:
    """Drop the archive this rotation reserved (or wrote) when the write
    did NOT land (review FIX 5).

    The rows are still LIVE in that case, so an archive claiming they
    were rotated would mislead the R-ARCH rung (a later reader would
    believe the rows were gone).  Best-effort: a failure to unlink is
    not fatal (the worst case is a stale, empty archive — the R-ARCH
    selector fails closed on an unparseable archive).
    """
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
    """Write the ROTATED rows to the archive (plan §3.4).

    The archive carries the SAME discipline as the journal (temp + fsync +
    rename + fsync(dir)) and is written BEFORE any row leaves the live
    document.  Returns the archive's byte size.

    NO trailing newline: the archive is the compact JSON array, byte for
    byte (the plan's pinned 109 062 B = rows + separators + brackets).
    """
    payload = _compact_json(rows).encode("utf-8")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise JournalArchiveFailed(
            f"journal rotation archive directory UNUSABLE at {path.parent}: "
            f"{exc} — the trim is ABORTED and the live document is left "
            "byte-identical"
        ) from exc
    try:
        _write_bytes_durably(path, payload)
    except OSError as exc:
        raise JournalArchiveFailed(
            f"journal rotation archive write FAILED at {path}: {exc} — the "
            "trim is ABORTED and the live document is left byte-identical"
        ) from exc
    return len(payload)


def _apply_rotation(
    install_dir: Path, data: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """THE TRIM STEP (plan §3.4) — archive-first, INSIDE the write path.

    Returns ``(data, info)`` where ``info`` is ``None`` when no rotation
    happened (the document is within both ceilings) — the caller uses that
    to decide whether the "candidate not shorter than the live" predicate
    applies (plan §3.3's C1 exemption: a rotation drop is exempt).
    """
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
    # the trim instant T — FIXED BEFORE the candidate is built (the audit
    # row names the archive, so a completion-time stamp would be circular)
    trim_ts = now_iso()
    # THE ARCHIVE NAME IS RESERVED (review FIX 1) — unique per rotation,
    # so two rotations in the same second never overwrite each other's
    # archive.  The name is part of the audit row, so it must be settled
    # BEFORE the candidate is built.
    arch_dir = journal_path(install_dir).parent / JOURNAL_ARCHIVE_DIRNAME
    try:
        arch_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise JournalArchiveFailed(
            f"journal rotation archive directory UNUSABLE at {arch_dir}: "
            f"{exc} — the trim is ABORTED and the live document is left "
            "byte-identical"
        ) from exc
    archive_path = _reserve_archive_path(arch_dir, trim_ts)
    archive_rel = (
        f"releases/{JOURNAL_ARCHIVE_DIRNAME}/{archive_path.name}"
    )
    in_flight = data.get("in_flight")
    protect_floor = None
    if isinstance(in_flight, dict):
        floor = str(in_flight.get("started_at") or "").strip()
        protect_floor = floor or None
    # the audit row's SIZE BUDGET is reserved BEFORE the keep is computed
    probe = _rotation_audit_row(
        ts=trim_ts,
        dropped=len(rows),
        oldest=str(rows[0].get("ts") or ""),
        newest=str(rows[-1].get("ts") or ""),
        archive_rel=archive_rel,
        reason="byte-ceiling(65536)",
    )
    audit_reserve = max(
        JOURNAL_AUDIT_RESERVE_BYTES, _compact_bytes(probe)
    )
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
    # they are still live.  The plan's invariant — "the archive is written
    # BEFORE any row leaves the live document" — is preserved: the write
    # still precedes the rename.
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

    The candidate is checked BEFORE it is promoted over the live journal; a
    candidate that fails leaves the previous good journal untouched and
    produces NO partial file in its place.  The refusal is a
    :class:`JournalCandidateRefused` (a ``JournalTorn`` subclass ⇒ the
    closer's narrow ``except`` clauses catch it).

    THE PREDICATES:
      1. the candidate parses as JSON (a parse that ENDS INSIDE A STRING
         literal fails here — ``json.loads`` refuses an unterminated
         string, which is plan §3.3's predicate 4);
      2. the candidate is not structurally worse than the live one: its
         top-level key set is a SUPERSET of the live journal's (a dropped
         field ⇒ a bad splice), and its history value is not SHORTER than
         the live journal's (a size collapse ⇒ a truncated extraction) —
         the ROTATION drop is EXEMPT (plan §3.3's C1: without the
         exemption every write after the first trim would be refused);
      3. the D0 signature: the history value is an ARRAY (a non-array
         history is never a write target).

    SCOPE NOTE (predicate 2's "not shorter"): the check is applied to the
    HISTORY VALUE, not to the whole document.  The whole-document form
    would refuse LEGITIMATE writes — the launcher and the daemon both CLEAR
    ``in_flight`` (``"in_flight": null``), which makes the document shorter
    — and a refusal there would break the ceremony.  The history value is
    the field the defective extractor damaged, so that is where the size
    collapse is detected.
    """
    try:
        candidate = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise JournalCandidateRefused(
            f"journal candidate REFUSED — it is not valid JSON ({exc}); the "
            "live journal is left byte-identical"
        ) from exc
    if not isinstance(candidate, dict):
        raise JournalCandidateRefused(
            f"journal candidate REFUSED — its root is a "
            f"{type(candidate).__name__}, not an object; the live journal is "
            "left byte-identical"
        )
    history = candidate.get("history")
    if history is not None and not isinstance(history, list):
        raise JournalCandidateRefused(
            "journal candidate REFUSED — its history is not an array; the "
            "live journal is left byte-identical"
        )
    if live is None:
        return
    missing = sorted(set(live.keys()) - set(candidate.keys()))
    if missing:
        raise JournalCandidateRefused(
            f"journal candidate REFUSED — it dropped the top-level key(s) "
            f"{missing} (a dropped field is a bad splice); the live journal "
            "is left byte-identical"
        )
    if rotation is not None:
        # the rotation drop is EXEMPT from the "not shorter" predicate
        return
    live_history = live.get("history")
    if isinstance(live_history, list) and isinstance(history, list):
        if _compact_bytes(history) < _compact_bytes(live_history):
            raise JournalCandidateRefused(
                "journal candidate REFUSED — its history is SHORTER than the "
                "live journal's (a size collapse ⇒ a truncated extraction); "
                "the live journal is left byte-identical"
            )


def journal_write(
    install_dir: Path,
    data: dict[str, Any],
    *,
    live: dict[str, Any] | None = None,
) -> None:
    """ATOMIC whole-document write: temp file in the same dir + fsync +
    ``os.replace`` (rename(2) semantics ≡ lib.sh temp + ``mv -f``). A crash
    mid-write leaves the temp and the previous journal intact.

    THE ORDER IS BINDING (plan §3.3's C1): **TRIM → VALIDATE → RENAME**,
    with the durable discipline of plan §3.2 (write tmp → verify the byte
    count → fsync(tmp) → rename → fsync(dir)).

    PREDICATE 2'S BASELINE: ``live`` may be passed by a caller that
    already holds the pre-mutation document; when it is not, the
    pre-mutation document is READ HERE (review D4) so the key-set and
    not-shorter legs apply on every write.  An unreadable/torn/absent
    baseline skips those legs with a warning (a repair write is never
    blocked by an unreadable baseline).

    ADR-034: the document round-trips STRUCTURALLY — every existing field
    (including unknown/hand-edited extras) is carried through; duplicated
    keys normalize last-wins under ``json.loads``, the same field lib.sh's
    last-occurrence splice targets. No schema filtering, no occurrence
    assertions.
    """
    jp = journal_path(install_dir)
    jp.parent.mkdir(parents=True, exist_ok=True)
    # ── REVIEW D4: predicate 2 must apply on EVERY write, not only where
    # the caller happened to thread ``live=`` (most call sites read the
    # document themselves and never re-passed it).  When ``live`` is None
    # and the target exists, journal_write READS the live document itself
    # and validates against it.  A TORN/unreadable/absent baseline is NOT a
    # refusal: the candidate still passes predicates 1/3/4 + the rotation,
    # and a repair write must never be blocked because the baseline cannot
    # be read — it skips predicate 2 with a loud warning instead.
    if live is None and jp.is_file():
        try:
            live = journal_read(install_dir)
        except JournalTorn as exc:
            logger.warning(
                "upgrade_journal: predicate 2 SKIPPED at %s — the live "
                "baseline is not trustworthy (%s); the candidate is still "
                "validated (predicates 1/3/4) and rotated, and the repair "
                "write proceeds",
                jp,
                exc,
            )
            live = None
    # ── THE SIDECAR HOOK (plan §3.5.1d (ii) + §3.5.1c (ii)/(iv)) ──
    # It runs BEFORE the rotation so the byte ceiling still accounts for
    # the row the closure reconcile may add, and it NEVER raises (a
    # SidecarTorn is a warning, never a failed write).
    sidecar_plan = _sidecar_hook_prepare(install_dir, data)
    # ── TRIM (§3.4) — archive-first, inside the write path ──
    data, rotation = _apply_rotation(install_dir, data)
    # ── VALIDATE (§3.3) — the candidate is checked BEFORE the rename ──
    try:
        payload = _compact_json(data)
        _validate_candidate(payload, live=live, rotation=rotation)
        # ── THE ARCHIVE (review FIX 5 / W-12) — AFTER the validation,
        # BEFORE the rename.  A refusal above never lands an archive (no
        # orphan archive whose rows are still live); an archive failure
        # here leaves the live document BYTE-IDENTICAL (the rename below
        # never runs).
        if rotation is not None:
            _write_archive(rotation["archive_path"], rotation["archive_rows"])
    except BaseException:
        _release_archive_reservation(rotation)
        raise
    payload_bytes = payload.encode("utf-8") + b"\n"
    # F-1 (P2.3 review cycle 2, MINOR — defense-in-depth): the tmp filename
    # is pid-based, so two threads in the SAME process collide. The seam is
    # currently unreachable (single-threaded callers today) but B6.5's sink
    # + future threaded callers make it live. Per-writer uniqueness via
    # threading.get_ident() + uuid.uuid4().hex[:8] — combined with the
    # existing pid + ms timestamp, a collision now requires four concurrent
    # writers all hitting the same millisecond with the same uuid prefix,
    # which is astronomically unlikely without the attacker controlling
    # both the clock and /dev/urandom. P2.3 caller discipline still
    # serializes journal writes externally; this is the inner ring.
    try:
        _write_bytes_durably(jp, payload_bytes)
    except BaseException:
        # the archive landed but the JOURNAL did not => those rows are
        # still live => the archive must not claim they were rotated.
        _release_archive_reservation(rotation)
        raise
    # ── THE SIDECAR HOOK, POST-WRITE ──
    # The journal now carries the truth: the sidecar's quarantined[] is
    # refreshed from it (a stale marker expires — G12) and an out-of-band
    # closure is reconciled into the journal and the sidecar cleared
    # (§3.5.1c (iv)).  Never raises.
    _sidecar_hook_commit(install_dir, data, sidecar_plan)


def fsync_journal_boot(install_dir: Path) -> str | None:
    """ONE fsyncing whole-document rewrite PER BOOT (plan §3.2 row 11).

    The launcher's own journal write is fsync-FREE on purpose (G9: launcher
    purity — no python, no ``sync``, no ``dd conv=fsync``), so the boot row
    it writes is only as durable as the filesystem's ordering allows.  The
    NEXT fsyncing writer makes it durable: this function re-writes the
    journal WHOLE-DOCUMENT with the file fsync AND the directory fsync, so
    the launcher's boot row (and everything else in the document) reaches
    the disk before the daemon serves traffic.

    BYTE FORM (review D6(a) — disclosure): the rewrite serialises COMPACTLY
    (``separators=(",", ":")``).  A hand-edited / externally-written
    non-compact journal therefore comes back in house compact form on the
    next boot: the CONTENT round-trips (every field and value preserved)
    but the byte FORM may change.  That is the same normalisation every
    python-lane write already applies.

    ARCHIVE DURABILITY (review D6(b) / the operator's Q3 ruling): the
    launcher's bounded-history rotation archives its dropped rows to
    ``releases/journal-history/<T>.json`` with an fsync-FREE tmp+mv (G9),
    while the journal it trimmed IS durable — a power loss after a trim
    could otherwise lose the audit trail while keeping the trimmed journal.
    So this pass ALSO fsyncs the NEWEST archive (newest by NAME — the name
    IS the UTC trim instant) and the archive DIRECTORY.  Absent dir/archive
    ⇒ skipped; a failure is reported, never raised.

    NEVER raises and NEVER aborts boot: a torn journal, an absent journal
    or an unwritable directory is reported and skipped (the journal is not
    ours to repair here — the sweep lane owns the repair).
    """
    jp = journal_path(install_dir)
    if not jp.is_file():
        return None
    try:
        data = journal_read(install_dir)
    except JournalTorn as exc:
        logger.warning(
            "upgrade_journal: boot fsync rewrite SKIPPED — the journal at %s "
            "is not trustworthy (%s); the boot path continues",
            jp,
            exc,
        )
        return None
    try:
        journal_write(install_dir, data, live=data)
    except (JournalTorn, OSError) as exc:
        logger.warning(
            "upgrade_journal: boot fsync rewrite FAILED at %s (%s) — the boot "
            "path continues (the journal keeps its previous durability)",
            jp,
            exc,
        )
        return None
    archive_note = _fsync_newest_archive(jp.parent)
    return f"boot fsync rewrite of {jp} completed{archive_note}"


def _fsync_newest_archive(journal_parent: Path) -> str:
    """Fsync the NEWEST rotation archive + the archive dir (review D6(b)).

    Never raises: an absent directory/archive is a silent skip (the boot
    path must not care), a failure is reported in the returned note.
    """
    arch_dir = journal_parent / JOURNAL_ARCHIVE_DIRNAME
    try:
        archives = sorted(arch_dir.glob("*.json"))
        if not archives:
            return ""
        newest = archives[-1]  # the name IS the UTC trim instant — lexical
        fd = os.open(str(newest), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        _fsync_dir(arch_dir)
    except OSError as exc:
        logger.warning(
            "upgrade_journal: boot archive fsync FAILED at %s (%s) — the "
            "boot path continues (the archive keeps its previous durability)",
            arch_dir,
            exc,
        )
        return f" (archive fsync FAILED: {type(exc).__name__})"
    return f" + newest archive fsynced ({newest.name})"


def journal_update_field(install_dir: Path, field_name: str, value: Any) -> dict[str, Any]:
    """Read-modify-write ONE top-level field (atomic). Raises JournalTorn if
    the current journal is torn (mutations refuse — never write over a torn
    journal), KeyError when the field does not exist (mirror of lib.sh
    ``journal_update``'s "schema drift?" refusal — new fields go through
    :func:`ensure_extensions`)."""
    data = journal_read(install_dir)
    if field_name not in data:
        raise KeyError(
            f"journal_update_field: '{field_name}' not found (schema drift?) — "
            "new fields must be introduced via ensure_extensions"
        )
    # the PRE-MUTATION document is the live document the candidate is
    # validated against (plan §3.3 predicate 2: the candidate must not drop
    # a top-level key nor shrink the history — a size collapse is a
    # truncated extraction)
    live = copy.deepcopy(data)
    data[field_name] = value
    journal_write(install_dir, data, live=live)
    return data


def journal_history_append(install_dir: Path, event: str, detail: str) -> None:
    """Append to ``history`` (newest last) — lib.sh ``journal_history_append``.

    P2.3 B3/T8a: a TERMINAL-CLASS event (see ``ALERT_KIND_BY_EVENT``)
    additionally emits a best-effort SSE alert AFTER the durable write —
    never-raises, sink absent = silent no-op (see the emission section
    below)."""
    data = journal_read(install_dir)
    live = copy.deepcopy(data)
    history = data.get("history")
    if not isinstance(history, list):
        history = []
    ts = now_iso()
    history.append({"ts": ts, "event": event, "detail": detail})
    data["history"] = history
    journal_write(install_dir, data, live=live)
    _emit_terminal_class_alert(data, event, detail, ts)


def ensure_extensions(install_dir: Path) -> dict[str, Any]:
    """Add the Dispatch-B additive fields when absent (idempotent).

    Only ADDS — never removes, never rewrites an existing value. Existing
    P2.1 fields are untouched, so every lib.sh ``journal_update`` keeps
    working against the extended document.

    Post-Restart Arm-Notify (ADR-039): also ensures the
    ``pending_wakes`` key (default ``{}``) is present. The wake record
    rides this same helper so every consumer (Phase 2 sweep, future
    forensic tools) sees a structurally stable top-level shape.

    agent-restart §6.2 (decision A — REUSE, no new table, no migration):
    also ensures ``restart_audits`` (dict keyed by ``run_id``, capped 50
    drop-oldest) and ``restart_window`` (``{"events": [...]}`` — the
    Python-only sliding budget list; deliberately NOT the fixed
    ``JOURNAL_EMPTY`` rollback bucket, whose counter must survive the
    restart it meters). New top-level keys are invisible to lib.sh's
    field-targeted splice (ADR-034), so the shell lane is unaffected.

    promote-db-preflight-validation (D3): also ensures ``db_preflight``
    (default ``None`` — the remembered backup-artifact identity).
    """
    data = journal_read(install_dir)
    changed = False
    if "pending_op" not in data:
        data["pending_op"] = None
        changed = True
    if "pending_restart" not in data:
        data["pending_restart"] = None
        changed = True
    if "pending_actions" not in data:
        data["pending_actions"] = {}
        changed = True
    if "pending_wakes" not in data:
        data["pending_wakes"] = {}
        changed = True
    if "restart_audits" not in data:
        data["restart_audits"] = {}
        changed = True
    if "restart_window" not in data:
        data["restart_window"] = {"events": []}
        changed = True
    if "empress_love_window" not in data:
        # The Empress_Love arm counter (2026-12-26, Part 3) — the SAME
        # additive-key family as ``restart_window``: a Python-only sliding
        # list of ``{"ts", "kind", "run_id"}`` entries, pruned to the 24h
        # horizon on every increment. New top-level keys are invisible to
        # lib.sh's field-targeted splice (ADR-034), so the shell lane is
        # unaffected — and the SHELL journal cannot name the basis (the
        # attestation note there is hardcoded), so the DAEMON-side journal
        # is the audit trail for an Empress arm.
        data["empress_love_window"] = {"events": []}
        changed = True
    if "db_preflight" not in data:
        # promote-db-preflight-validation (D3): the REMEMBERED backup-artifact
        # identity — the extension key. Seeded as the ``None``
        # placeholder (the ``pending_op``/``pending_restart`` shape), NOT the
        # ``pending_wakes`` ``{}`` shape: the written value is the ONE
        # compact object (:func:`record_db_preflight`).
        data["db_preflight"] = None
        changed = True
    if changed:
        journal_write(install_dir, data)
    return data


# ── promote-handback-halt Phase 2 — per-entry history readers ───────────────
#
# THE ONE reader contract (phase2-plan.md §D.3's contract box + AM-P2-14):
# a history row matches a (event, target[, run_id]) triple ONLY when all
# of its parts appear INSIDE ONE history entry. Two hazards are closed by
# that shape, and BOTH are live in the pre-existing whole-array readers:
#
#   (1) PREFIX COLLISION (R-15's class) — the substring ``target v0.28.5``
#       occurs inside ``target v0.28.55``. The DELIMITER ANCHOR closes
#       it: the match must be followed by a space or the end of the
#       detail string.
#   (2) CROSS-ENTRY FALSE POSITIVE (AM-P2-14) — a whole-array conjunction
#       matches "event kind in entry A" AND "target string in entry B".
#       PER-ENTRY matching closes it. A cross-entry false positive on
#       the REQUEST reader would execute a rollback of a serving-green
#       release; on the AUTHORIZATION reader it would make an
#       unauthenticated flip look authorized.
#
# The Python side parses the journal IN-PROCESS (the daemon already
# parses it — no launcher-side O(N^2) extraction cost), so the "one
# entry" boundary is structural here (a list element), not a text split.


def history_detail_names_target(detail: Any, target: str) -> bool:
    """Delimiter-anchored ``target <VER>`` matcher (R-15's prefix class).

    True iff ``detail`` contains ``target <target>`` followed by a
    space or the END of the string. ``target v0.28.5`` therefore does
    NOT match inside ``target v0.28.55``."""
    if not isinstance(detail, str) or not target:
        return False
    needle = f"target {target}"
    start = 0
    while True:
        idx = detail.find(needle, start)
        if idx < 0:
            return False
        end = idx + len(needle)
        if end == len(detail) or detail[end] == " ":
            return True
        start = idx + 1


def history_detail_names_run_id(detail: Any, run_id: str) -> bool:
    """Delimiter-anchored ``run_id <ID>`` matcher (same anchor shape)."""
    if not isinstance(detail, str) or not run_id:
        return False
    needle = f"run_id {run_id}"
    start = 0
    while True:
        idx = detail.find(needle, start)
        if idx < 0:
            return False
        end = idx + len(needle)
        if end == len(detail) or detail[end] == " ":
            return True
        start = idx + 1


def history_entry_matches(
    entry: Any,
    event: str,
    target: str,
    run_id: str | None = None,
) -> bool:
    """True iff ONE history entry carries the event kind AND names the
    target (AND, when supplied, the run_id) — per-entry matching."""
    if not isinstance(entry, dict):
        return False
    if str(entry.get("event", "")) != event:
        return False
    detail = entry.get("detail")
    if not history_detail_names_target(detail, target):
        return False
    if run_id is not None and not history_detail_names_run_id(detail, run_id):
        return False
    return True


def journal_history_has_event(
    install_dir: Path,
    event: str,
    target: str,
    run_id: str | None = None,
) -> bool:
    """True iff the journal history carries an ``event`` row naming
    ``target`` (and ``run_id`` when supplied) INSIDE ONE entry.

    The daemon-side counterpart of the shell readers
    (``_js_history_has_rollback_request`` in launcher.sh,
    ``journal_quarantine_cleared_serving_green`` /
    ``journal_history_has_intent_flip`` in scripts/upgrade/lib.sh) — all
    three implement the SAME per-entry, delimiter-anchored contract.

    PER-TARGET semantics (stated — the key is NOT per-txn): the promote
    lane emits ``intent_flip`` BEFORE ``journal_open_txn``
    (``promote.sh:515`` vs ``:522``) ⇒ the authorization row exists before
    the txn does ⇒ it cannot be keyed per txn. The ORDERING INVARIANT this
    depends on: ``intent_flip`` first, the txn second — re-keying the
    reader per txn would break authorization entirely.

    A torn journal ⇒ False (the degradation principle: absent / torn ⇒
    "no evidence", never a spurious authorization or a spurious request).
    """
    if not target:
        return False
    try:
        data = journal_read(install_dir)
    except (JournalTorn, OSError):
        return False
    history = data.get("history")
    if not isinstance(history, list):
        return False
    return any(
        history_entry_matches(entry, event, target, run_id)
        for entry in history
    )


def journal_quarantined_contains(data: dict[str, Any], version: str) -> bool:
    """True iff ``version`` is in the journal's ``quarantined[]`` array."""
    quarantined = data.get("quarantined")
    if not isinstance(quarantined, list):
        return False
    return version in quarantined


# ── THE ROLLBACK SIDECAR (plan §3.5.1b — the bounded, atomic facts file) ──
#
# FILE: ``$INSTALL_DIR/releases/rollback.facts.json``
#
# WHY IT EXISTS (plan §3.5.1b (B) CRITICAL 1): the artefact whose entire
# raison d'être is *"resolve and close the txn WITHOUT the journal parsing"*
# MUST be specified where it is USED — the daemon-side closer lives in
# ``daemon/services/upgrade_journal_sweep.py`` and imports THIS module, so
# the sidecar API lives HERE, next to the journal API it mirrors.
#
# CONTENT (the bounded, fixed schema — the rollback FACTS only, never a
# journal copy):
#
#   {"captured_previous": "<ver>"|null, "displaced_version": "<ver>"|null,
#    "target": "<ver>"|null, "run_id": "<str>"|null, "started_at": "<iso>"|null,
#    "quarantined": ["<ver>", ...] | null,
#    "closure": null | {"closed_at": "<iso>", "actor": "<module.function>",
#                       "verdict": "green"|"unhealthy"|"unobserved"|"unflipped",
#                       "resolved_target": "<ver>"|null,
#                       "requested": "rollback"|"none"}}
#
# ``closure`` is OPTIONAL (absent ≡ null).  ``quarantined`` is REQUIRED as
# a KEY but its value may be ``null``: null means the quarantine state is
# UNKNOWN (the shell publisher renders UNKNOWN as null), and a written
# document PRESERVES that null verbatim — coercing it to [] would launder
# UNKNOWN into "not quarantined", the fail-OPEN direction (Opt 11 /
# §3.5.1d).  Every reader treats a null exactly as an absent key ⇒
# "unknown" / halt ``sidecar_unknown``.  All the other keys are always
# present on a written document (a missing one is normalised to its null
# default by :func:`write_rollback_facts`).
#
# ATOMICITY (the plan's contract): the sidecar is ALWAYS a complete,
# parseable JSON document — temp file (same dir) → fsync(tmp) → rename →
# fsync(dir), the SAME discipline as :func:`_write_bytes_durably` (which
# this module reuses).  It is NEVER spliced in place and never partially
# written: a crash leaves the PREVIOUS sidecar intact.
#
# AGE WINDOW: 24 h from ``started_at``.  An older sidecar is DISCARDED —
# never a target source, never blocking (plan §3.5.1d (i): "no marker may
# persist as a permanent veto").

ROLLBACK_FACTS_NAME = "rollback.facts.json"
"""The sidecar's file name, inside ``$INSTALL_DIR/releases/``."""

ROLLBACK_FACTS_MAX_AGE_S = 24 * 60 * 60
"""The sidecar's age window (24 h) — plan §3.5.1d (i) AGE BOUND."""

ROLLBACK_FACTS_QUARANTINE_CAP = 64
"""The bounded ``quarantined[]`` list — cap 64, DROP-OLDEST on write."""

ROLLBACK_FACTS_VERDICTS = ("green", "unhealthy", "unobserved", "unflipped")
"""The closure verdicts the daemon closer may record."""

ROLLBACK_FACTS_REQUESTS = ("rollback", "none")
"""The closure's ``requested`` dispositions (the daemon NEVER repoints)."""

ROLLBACK_FACTS_CLOSURE_KEYS = frozenset(
    {"closed_at", "actor", "verdict", "resolved_target", "requested"}
)
"""The closure block's fixed key set (schema-STRICT on write)."""

ROLLBACK_FACTS_KEYS = frozenset(
    {
        "captured_previous",
        "displaced_version",
        "target",
        "run_id",
        "started_at",
        "quarantined",
        "closure",
    }
)
"""Every key a sidecar document may carry — an UNKNOWN key is refused."""

OUT_OF_BAND_CLOSE_EVENT = "out_of_band_close"
"""The history row the journal-write hook records for an out-of-band close."""


class SidecarTorn(JournalTorn):
    """``releases/rollback.facts.json`` is PRESENT but UNPARSEABLE.

    DERIVES FROM :class:`JournalTorn` ON PURPOSE (plan §3.5.1b (B) N2): the
    closer's narrow ``except (uj.JournalTorn, OSError, KeyError)`` clauses
    (``daemon/services/upgrade_journal_sweep.py`` — the commit-close and
    the unhealthy-verdict arms) CATCH IT, so a torn sidecar degrades to the
    same ``journal_write_failed`` disposition + the M5 latch instead of
    crashing the janitor.  A ``SidecarTorn`` raised OUTSIDE those two
    blocks is the plan's §3.5.1c case (iii): halt-for-human, loud and
    named.
    """


def rollback_facts_path(install_dir: Path) -> Path:
    """The sidecar's path — ``$INSTALL_DIR/releases/rollback.facts.json``."""
    return journal_path(install_dir).parent / ROLLBACK_FACTS_NAME


def read_rollback_facts(install_dir: Path) -> dict[str, Any] | None:
    """Read the sidecar.

    ``None`` when the file is ABSENT (absence is a STATE, not an error —
    this NEVER raises on absence).  :class:`SidecarTorn` when the file is
    present but unparseable (an empty file, a truncated write, a
    non-object root).

    The SCHEMA is NOT validated on read: a sidecar written by another lane
    (the shell lane's own publisher) may legitimately omit a null field,
    and every reader here treats a missing field as ABSENT.  The schema is
    enforced on WRITE (:func:`write_rollback_facts`) — that is where a
    malformed document must never be promoted.
    """
    path = rollback_facts_path(install_dir)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SidecarTorn(f"sidecar UNREADABLE at {path}: {exc}") from exc
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SidecarTorn(
            f"sidecar at {path} is UNPARSEABLE (torn write?): {exc}"
        ) from exc
    if not isinstance(data, dict):
        raise SidecarTorn(
            f"sidecar at {path} is not a JSON object (its root is a "
            f"{type(data).__name__})"
        )
    return data


def _validate_rollback_closure(closure: Any) -> dict[str, Any]:
    """Validate + normalise the closure block (the fixed shape)."""
    if not isinstance(closure, dict):
        raise ValueError(
            "rollback facts 'closure' must be an object or null — refused"
        )
    unknown = sorted(set(closure) - ROLLBACK_FACTS_CLOSURE_KEYS)
    if unknown:
        raise ValueError(
            f"rollback closure carries UNKNOWN key(s) {unknown} — refused"
        )
    closed_at = closure.get("closed_at")
    if closed_at is not None and not isinstance(closed_at, str):
        raise ValueError(
            "rollback closure 'closed_at' must be an ISO string or null"
        )
    actor = closure.get("actor")
    if actor is not None and not isinstance(actor, str):
        raise ValueError(
            "rollback closure 'actor' must be a '<module.function>' string"
        )
    verdict = closure.get("verdict")
    if verdict not in ROLLBACK_FACTS_VERDICTS:
        raise ValueError(
            f"rollback closure 'verdict' must be one of "
            f"{list(ROLLBACK_FACTS_VERDICTS)} — refused"
        )
    resolved_target = closure.get("resolved_target")
    if resolved_target is not None and not isinstance(resolved_target, str):
        raise ValueError(
            "rollback closure 'resolved_target' must be a version string or null"
        )
    requested = closure.get("requested")
    if requested not in ROLLBACK_FACTS_REQUESTS:
        raise ValueError(
            f"rollback closure 'requested' must be one of "
            f"{list(ROLLBACK_FACTS_REQUESTS)} — refused"
        )
    return {
        "closed_at": (closed_at.strip() or None) if closed_at else None,
        "actor": (actor.strip() or None) if actor else None,
        "verdict": verdict,
        "resolved_target": (
            (resolved_target.strip() or None) if resolved_target else None
        ),
        "requested": requested,
    }


def _validate_rollback_facts(facts: Any) -> dict[str, Any]:
    """Validate + normalise a facts document (schema-STRICT on write).

    REFUSED (ValueError): a non-object root, an UNKNOWN key, a version
    field that is neither a string nor null, a MISSING ``quarantined``
    key, a ``quarantined`` value that is neither a list of strings nor
    null, a malformed closure.

    NORMALISED (never refused): a missing OPTIONAL key (``closure``) and
    an empty string in the string fields (folded to null).  The
    strictness the plan asks for is on the UNKNOWN key and on the
    quarantine state: ``quarantined`` is REQUIRED, and a PRESENT null is
    PRESERVED as null — an UNKNOWN quarantine state must never be
    laundered into "not quarantined" (Opt 11 / §3.5.1d).
    """
    if not isinstance(facts, dict):
        raise ValueError(
            f"rollback facts must be a JSON object, not a "
            f"{type(facts).__name__} — refused"
        )
    unknown = sorted(set(facts) - ROLLBACK_FACTS_KEYS)
    if unknown:
        raise ValueError(
            f"rollback facts carry UNKNOWN key(s) {unknown} — refused "
            "(the schema is strict: an unknown key is a writer bug)"
        )
    out: dict[str, Any] = {}
    for key in ("captured_previous", "displaced_version", "target"):
        value = facts.get(key)
        if value is None:
            out[key] = None
            continue
        if not isinstance(value, str):
            raise ValueError(
                f"rollback facts '{key}' must be a version string or null — "
                f"refused (got a {type(value).__name__})"
            )
        out[key] = value.strip() or None
    for key in ("run_id", "started_at"):
        value = facts.get(key)
        if value is None:
            out[key] = None
            continue
        if not isinstance(value, str):
            raise ValueError(
                f"rollback facts '{key}' must be a string or null — refused"
            )
        out[key] = value.strip() or None
    if "quarantined" not in facts:
        # the quarantine set is a REQUIRED key: the key's ABSENCE means the
        # quarantine state is UNKNOWN (ruling C-1's fail closed), and a
        # writer that could omit it would author the unknown state by
        # accident.  A sidecar whose quarantine state is unknown can only
        # come from another lane's writer or a hand edit — and every
        # reader then HALTS (sidecar_unknown) rather than assuming "not
        # quarantined".
        raise ValueError(
            "rollback facts 'quarantined' is REQUIRED (its absence means the "
            "quarantine state is UNKNOWN — refused)"
        )
    quarantined = facts.get("quarantined")
    if quarantined is None:
        # PRESERVED as JSON null — NEVER coerced to [].  Null means the
        # quarantine state is UNKNOWN (plan Opt 11 / §3.5.1d: UNKNOWN ⇒
        # HALT, fail closed), and coercing it here would LAUNDER the
        # unknown state into "not quarantined" — the fail-OPEN direction.
        # The shell publisher renders UNKNOWN as null, so the two lanes
        # must agree on this byte form; every reader treats null exactly
        # as an absent key (⇒ "unknown" / halt sidecar_unknown).
        out["quarantined"] = None
    else:
        if not isinstance(quarantined, list):
            raise ValueError(
                "rollback facts 'quarantined' must be a list of version "
                "strings or null — refused"
            )
        clean_q: list[str] = []
        for item in quarantined:
            if not isinstance(item, str):
                raise ValueError(
                    "rollback facts 'quarantined' must contain only strings — "
                    "refused"
                )
            text = item.strip()
            if text:
                clean_q.append(text)
        # the bounded list: DROP-OLDEST (the newest entries survive)
        if len(clean_q) > ROLLBACK_FACTS_QUARANTINE_CAP:
            clean_q = clean_q[-ROLLBACK_FACTS_QUARANTINE_CAP:]
        out["quarantined"] = clean_q
    if "closure" in facts:
        closure = facts.get("closure")
        out["closure"] = (
            None if closure is None else _validate_rollback_closure(closure)
        )
    return out


def write_rollback_facts(install_dir: Path, facts: dict[str, Any]) -> None:
    """Publish the sidecar — temp + fsync + rename + fsync(dir).

    The schema is validated BEFORE the replace (a malformed document is
    never promoted); the durable write itself reuses
    :func:`_write_bytes_durably` — the same discipline the journal write
    uses (plan §3.2's one write path).

    Raises ``ValueError`` on a schema violation (the caller decides what a
    refusal means — the closer treats it as a halt-for-human).
    """
    clean = _validate_rollback_facts(facts)
    path = rollback_facts_path(install_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (_compact_json(clean) + "\n").encode("utf-8")
    _write_bytes_durably(path, payload)


def clear_rollback_facts(install_dir: Path) -> None:
    """Remove the sidecar (GC rule 1 — the txn closed).

    IDEMPOTENT: an absent sidecar is SUCCESS (no error, no log).  A real
    I/O failure is reported (warning) and NOT raised — a lingering sidecar
    is reconciled by the next successful journal write (the closure
    reconcile), so it must never break the writer that closed the txn.
    """
    path = rollback_facts_path(install_dir)
    try:
        path.unlink()
    except FileNotFoundError:
        return
    except OSError as exc:
        logger.warning(
            "upgrade_journal: sidecar clear FAILED at %s (%s) — the sidecar "
            "lingers; the next successful journal write reconciles it",
            path,
            exc,
        )
        return
    try:
        _fsync_dir(path.parent)
    except OSError as exc:
        logger.warning(
            "upgrade_journal: sidecar dir fsync FAILED at %s (%s) — the "
            "unlink landed, its durability is not guaranteed",
            path.parent,
            exc,
        )


def _sidecar_pointer_set(facts: dict[str, Any]) -> set[str]:
    """The three versions the sidecar claims the txn touched."""
    out: set[str] = set()
    for key in ("target", "captured_previous", "displaced_version"):
        value = facts.get(key)
        if isinstance(value, str) and value.strip():
            out.add(value.strip())
    return out


def _parse_sidecar_iso(ts: Any) -> datetime | None:
    """Parse the sidecar's ``started_at`` — LENIENT (None on garbage).

    The house journal stamp is ``%Y-%m-%dT%H:%M:%SZ`` (the strict
    :func:`parse_iso_utc`), but a sidecar is written by SEVERAL lanes —
    the shell lane's ``date -u`` stamp, a python lane's
    ``datetime.now(tz=utc).isoformat()`` (``2026-12-01T20:15:30.123456+00:00``)
    — so the age window must accept every ISO-8601 UTC form.  A stamp
    that cannot be parsed at all counts as EXPIRED (the caller decides).
    """
    if not isinstance(ts, str) or not ts.strip():
        return None
    text = ts.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def sidecar_staleness_reason(
    facts: dict[str, Any],
    *,
    now: datetime | None = None,
    live_target: str | None = None,
    journal_run_id: str | None = None,
) -> str | None:
    """WHY the sidecar is stale — ``"age"`` | ``"run_id"`` | ``"pointer"`` |
    ``None`` (fresh).

    The ORDER is the ORDER of the identity strength (plan §3.5.1d (i)):

    1. ``"age"`` — ``started_at`` is older than the 24 h window (or is
       absent/unparseable: an UNIDENTIFIABLE age is treated as EXPIRED —
       the age bound must never leave a marker alive forever).  An aged
       sidecar is DISCARDED (never a target source, never blocking).
    2. ``"pointer"`` — the ON-DISK pointer rule, the one that survives a
       TORN journal: the live pointer must be one of the versions the
       facts claim (``target`` / ``captured_previous`` /
       ``displaced_version``).  A live pointer OUTSIDE that set means the
       facts describe a DIFFERENT txn ⇒ the caller HALTS for a human
       (``sidecar_foreign``) rather than resolving a different target.

       WHY MEMBERSHIP and not ``live == facts.target``: a sidecar written
       BEFORE the flip points at the pre-flip ``current`` — that is the
       UNFLIPPED frame, and the plan treats it as describing THIS txn
       (the closer's out-of-band close resolves it as ``unflipped``).  A
       strict equality against ``target`` alone would reject it.
    3. ``"run_id"`` — the sidecar's ``run_id`` differs from the journal's
       (``journal_run_id``) — only decidable when BOTH are known.

       WHERE THIS RULE LIVES (and where it does NOT — the dispatcher
       ruling, 2026-12-02): THIS function is the ONLY owner of GC rule 3,
       because it is the only place that can compare two run ids of the
       SAME namespace (the sidecar's run id vs the JOURNAL's
       ``in_flight.run_id``).  It is decidable ONLY when a caller SUPPLIES
       ``journal_run_id`` — a caller that cannot (the journal does not
       parse ⇒ its run id is unknown) can never apply it, and the
       out-of-band closer is exactly that caller.

       THE RESOLVER DOES NOT APPLY IT (and never did, correctly): the
       rollback-target resolver (``daemon/services/rollback_target_chain.py``
       and its two shell twins) has NO run-id rule on either path.  Its
       identity order is the JOURNAL-INDEPENDENT one — AGE → POINTER —
       because the sidecar's run id (the pipeline LOCK's), the journal's
       ``in_flight.run_id`` (the TXN's own) and the archive's derived
       ``run_id`` (a history row's) are THREE different namespaces: a
       cross-namespace comparison discarded EVERY real sidecar and let the
       archive rung pre-empt the sidecar rung.  Do NOT reintroduce a
       run-id comparison in the resolver.

    The caller chooses what to DO with the reason (discard vs halt) —
    that is why the reason, not a bare bool, is the return value.
    """
    if not isinstance(facts, dict):
        # an unusable document can never be aged nor identified ⇒ EXPIRED
        return "age"
    # 1. AGE
    started_at = facts.get("started_at")
    started_dt = _parse_sidecar_iso(started_at)
    if started_dt is None:
        return "age"
    now_dt = now if now is not None else datetime.now(tz=timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    if (now_dt - started_dt).total_seconds() > ROLLBACK_FACTS_MAX_AGE_S:
        return "age"
    # 2. POINTER (journal-independent)
    if live_target:
        if str(live_target).strip() not in _sidecar_pointer_set(facts):
            return "pointer"
    # 3. RUN_ID (only when both are known)
    side_run = str(facts.get("run_id") or "").strip()
    journal_run = str(journal_run_id or "").strip()
    if side_run and journal_run and side_run != journal_run:
        return "run_id"
    return None


def sidecar_is_stale(
    facts: dict[str, Any],
    *,
    now: datetime | None = None,
    live_target: str | None = None,
    journal_run_id: str | None = None,
) -> bool:
    """True iff ANY identity rule fails (age / pointer / run_id).

    The thin bool wrapper over :func:`sidecar_staleness_reason` — the
    reason is what a caller needs to choose DISCARD vs HALT.
    """
    return (
        sidecar_staleness_reason(
            facts,
            now=now,
            live_target=live_target,
            journal_run_id=journal_run_id,
        )
        is not None
    )


def quarantine_state(install_dir: Path, version: str) -> str:
    """The three-state quarantine read — ``"quarantined"`` | ``"not"`` |
    ``"unknown"``.

    THE PRECEDENCE (plan §3.5.1d): a journal that PARSES is THE RECORD —
    its ``quarantined[]`` decides, and the sidecar is not consulted.  A
    journal that does NOT parse falls back to the sidecar's
    ``quarantined`` key.  If neither can answer — the sidecar is absent,
    torn, or carries NO ``quarantined`` key — the answer is ``"unknown"``
    and the caller MUST fail closed (ruling C-1: never roll back into a
    possibly-quarantined release).
    """
    try:
        data = journal_read(install_dir)
    except (JournalTorn, OSError):
        data = None
    if data is not None:
        quarantined = data.get("quarantined")
        if not isinstance(quarantined, list):
            return "unknown"
        return "quarantined" if version in quarantined else "not"
    try:
        facts = read_rollback_facts(install_dir)
    except SidecarTorn:
        return "unknown"
    if facts is None:
        return "unknown"
    quarantined = facts.get("quarantined")
    if not isinstance(quarantined, list):
        return "unknown"
    return "quarantined" if version in quarantined else "not"


# ── the ARCHIVE → facts derivation (plan §3.5.2 R-ARCH) ───────────────────
#
# WHAT THE ARCHIVE CARRIES (slice 2a's rotation, measured): the archive
# file (``releases/journal-history/<UTC-trim-instant>.json``) is a JSON
# ARRAY of HISTORY ROWS — the rows the live document dropped
# (``_apply_rotation`` → ``_write_archive(path, rotated)``).  It is NOT a
# journal document: the ``in_flight`` block is a TOP-LEVEL journal field
# and is NEVER rotated into the archive.
#
# ⇒ the archive can therefore supply the facts ONLY to the extent that a
# HISTORY ROW names them.  The derivation (newest row wins, the archive's
# rows are oldest-first):
#
#   target              ← the newest row naming ``target <ver>``
#                          (``intent_flip`` / ``rollback_requested`` /
#                          ``serving_unhealthy`` / ``serving_green_commit``
#                          all carry it);
#   run_id              ← the newest row naming ``run_id <id>``;
#   captured_previous   ← the newest ``rollback_requested`` row whose
#                          ``to_source`` is ``captured`` (the daemon's OWN
#                          resolution of the capture — the destination it
#                          already journaled), else the newest row naming
#                          ``captured_previous``;
#   displaced_version   ← the newest ``rollback_requested`` row whose
#                          ``to_source`` is ``displaced``, else the newest
#                          ``serving_green_commit`` row's ``prev <ver>``;
#   started_at          ← the newest row's ``ts`` — a PROXY for the txn's
#                          start (the real ``started_at`` lives in the
#                          ``in_flight`` block, which the archive never
#                          carries).  The age rule therefore bounds the
#                          archive by its newest activity, not by the
#                          txn's own start;
#   quarantined         ← UNDERIVABLE — the quarantine set is a TOP-LEVEL
#                          journal array, never a history row ⇒ ``None``
#                          (null = UNKNOWN, never "not quarantined").

#
# THE GRAMMAR IS THE SHELL'S.  lib.sh ``journal_archive_facts`` is the LIVE
# archive→facts derivation (rollback.sh feeds it into the resolver's arch=
# argument); ``_derive_archive_facts`` below is the REFERENCE ORACLE — it
# is on NO production path (``newest_archive_facts`` has no caller) and is
# NOT wired into the daemon's closer path.  Its purpose is to be an
# independent reading of the same rows: the ``# @derive-arch`` rows in
# tests/fixtures/rollback_target_chain_cases.tsv run BOTH derivations and
# require identical facts (the DERIVE-ARCH leg of
# tests/packs/rollback_target_chain_parity_test.sh, RDP_ONLY=derive).  That
# leg is what enforces the agreement — a "MUST agree" sentence enforces
# nothing.
#
# THE VERSION TOKEN is the shell's two-branch alternation: ``v``-prefixed
# (``vT`` / ``vOld`` / ``vA`` — the fixtures' synthetic shapes included) OR
# bare digits-and-dots.  ``+`` is NOT a token character (``v1.2.3+meta``
# yields ``v1.2.3``); a v-less ALPHABETIC token is not a version; a numeric
# token stops at its first non-digit-non-dot (``2026.12.02-rc1`` yields
# ``2026.12.02``).  NO punctuation is stripped — the shell strips none, so
# ``target v1.2.3.`` yields ``v1.2.3.`` (the dot is a token character).
#
# Each pattern below is the python spelling of the shell's grep -E pattern,
# field for field: POSIX ``[[:space:]]`` is spelled ``[ \t\n\r\f\v]``; the
# shell's ``run_id [^ ]+`` is ONE literal space then non-space; ``to`` and
# ``prev`` carry NO word-boundary (grep -oE is unanchored — ``into vD
# to_source captured`` matches the shell, so it matches here); ``to_source
# captured`` is the literal with NO trailing bound (the shell accepts
# ``captured_extra``); ``captured_previous`` tolerates ANY run of
# non-alphanumerics before the token.
_ARCHIVE_SPACE = r"[ \t\n\r\f\v]"
_ARCHIVE_VERSION_TOKEN = r"(?:v[0-9A-Za-z][0-9A-Za-z._-]*|[0-9][0-9.]*)"
_ARCHIVE_TARGET_RE = re.compile(
    rf"target{_ARCHIVE_SPACE}+({_ARCHIVE_VERSION_TOKEN})"
)
_ARCHIVE_RUN_ID_RE = re.compile(r"run_id ([^ ]+)")
_ARCHIVE_TO_CAPTURED_RE = re.compile(
    rf"to{_ARCHIVE_SPACE}+({_ARCHIVE_VERSION_TOKEN})"
    rf"{_ARCHIVE_SPACE}+to_source{_ARCHIVE_SPACE}+captured"
)
_ARCHIVE_TO_DISPLACED_RE = re.compile(
    rf"to{_ARCHIVE_SPACE}+({_ARCHIVE_VERSION_TOKEN})"
    rf"{_ARCHIVE_SPACE}+to_source{_ARCHIVE_SPACE}+displaced"
)
_ARCHIVE_PREV_RE = re.compile(
    rf"prev{_ARCHIVE_SPACE}+({_ARCHIVE_VERSION_TOKEN})"
)
_ARCHIVE_CAPTURED_RE = re.compile(
    rf"captured_previous[^A-Za-z0-9]*({_ARCHIVE_VERSION_TOKEN})"
)

_ARCHIVE_ROLLBACK_REQUESTED_EVENT = "rollback_requested"
_ARCHIVE_SERVING_GREEN_COMMIT_EVENT = "serving_green_commit"


def _derive_archive_facts(rows: list[Any]) -> dict[str, Any]:
    """Derive the facts schema from the archive's HISTORY ROWS — the REFERENCE ORACLE.

    The LIVE derivation is lib.sh's ``journal_archive_facts``; this twin is
    on no production path and is NOT wired into the daemon's closer path.
    Its grammar is the shell's, field for field (the section comment
    above), and the DERIVE-ARCH leg of the parity pack checks the two
    against each other on the ``# @derive-arch`` fixture rows.  See the
    section comment above for the per-field derivation and the underivable
    ones.  A field that no row names stays ``None``.
    """
    facts: dict[str, Any] = {
        "captured_previous": None,
        "displaced_version": None,
        "target": None,
        "run_id": None,
        "started_at": None,
        "quarantined": None,
    }
    newest_first = [row for row in reversed(rows) if isinstance(row, dict)]
    for row in newest_first:
        detail = row.get("detail")
        if not isinstance(detail, str):
            continue
        event = str(row.get("event") or "")
        if facts["target"] is None:
            match = _ARCHIVE_TARGET_RE.search(detail)
            if match:
                facts["target"] = match.group(1)
        if facts["run_id"] is None:
            match = _ARCHIVE_RUN_ID_RE.search(detail)
            if match:
                facts["run_id"] = match.group(1)
        if facts["captured_previous"] is None:
            if event == _ARCHIVE_ROLLBACK_REQUESTED_EVENT:
                match = _ARCHIVE_TO_CAPTURED_RE.search(detail)
                if match:
                    facts["captured_previous"] = match.group(1)
            if facts["captured_previous"] is None:
                match = _ARCHIVE_CAPTURED_RE.search(detail)
                if match:
                    facts["captured_previous"] = match.group(1)
        if facts["displaced_version"] is None:
            if event == _ARCHIVE_ROLLBACK_REQUESTED_EVENT:
                match = _ARCHIVE_TO_DISPLACED_RE.search(detail)
                if match:
                    facts["displaced_version"] = match.group(1)
            if facts["displaced_version"] is None and (
                event == _ARCHIVE_SERVING_GREEN_COMMIT_EVENT
            ):
                match = _ARCHIVE_PREV_RE.search(detail)
                if match:
                    facts["displaced_version"] = match.group(1)
    # started_at — the newest row's ts (the age proxy, see the comment)
    for row in newest_first:
        ts = row.get("ts")
        if isinstance(ts, str) and ts.strip():
            facts["started_at"] = ts.strip()
            break
    return facts


def newest_archive_facts(install_dir: Path) -> dict[str, Any] | None:
    """The facts derived from the NEWEST journal-history archive.

    ``None`` when there is no archive (or it cannot be read/parsed) — the
    caller then falls through to the next rung.  The derivation from the
    archive's rows is documented in the section comment above; a field no
    row names is ``None`` (underivable), never a guess.
    """
    arch_dir = journal_path(install_dir).parent / JOURNAL_ARCHIVE_DIRNAME
    try:
        names = sorted(p for p in arch_dir.glob("*.json") if p.is_file())
    except OSError as exc:
        logger.warning(
            "upgrade_journal: archive listing FAILED at %s (%s) — no archive "
            "facts",
            arch_dir,
            exc,
        )
        return None
    if not names:
        return None
    path = names[-1]  # the name IS the UTC trim instant — lexical order
    try:
        rows = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning(
            "upgrade_journal: archive %s is UNREADABLE/UNPARSEABLE (%s) — no "
            "archive facts (the rung falls through)",
            path,
            exc,
        )
        return None
    if not isinstance(rows, list):
        logger.warning(
            "upgrade_journal: archive %s is not a JSON array — no archive "
            "facts",
            path,
        )
        return None
    return _derive_archive_facts(rows)


# ── the journal-write hook (plan §3.5.1d (ii) + §3.5.1c (ii)/(iv)) ────────
#
# THE CHOKEPOINT: :func:`journal_write` is the daemon lane's ONLY whole-
# document writer, and the shell lane's writer (``journal_splice.py``)
# funnels through it — so a hook HERE covers BOTH lanes.
#
# TWO JOBS (both never able to fail a write that would otherwise succeed):
#
#   (A) THE REFRESH (plan §3.5.1d (ii)) — on EVERY successful journal
#       write, an EXISTING sidecar's ``quarantined[]`` is refreshed FROM
#       the journal's ``quarantined[]``.  Read-compare-write: the sidecar
#       is touched ONLY when the set differs.  The hook NEVER creates a
#       sidecar.  A stale quarantine marker therefore EXPIRES on the next
#       successful journal write (G12).
#
#   (B) THE CLOSURE RECONCILE (plan §3.5.1c (ii)/(iv)) — "the next
#       successful journal write reconciles": if the sidecar carries a
#       ``closure`` and the candidate document does NOT carry the same
#       open txn, ONE bounded history row (``out_of_band_close``,
#       write-once per run_id) is added to the candidate, and AFTER the
#       successful write the sidecar is CLEARED.  The out-of-band closure
#       thereby becomes part of the journal — the journal is the record.
#
# INVARIANT: NO OPEN TXN MAY DEPEND ON A JOURNAL THAT CANNOT BE PARSED.


def _candidate_history_has_event(
    candidate: dict[str, Any],
    event: str,
    target: str | None,
    run_id: str | None,
) -> bool:
    """Write-once check over the CANDIDATE's history rows.

    The SAME per-entry matcher :func:`journal_history_has_event` uses
    (:func:`history_entry_matches`) — but over the CANDIDATE's rows
    instead of the on-disk document: the candidate is a SUPERSET of the
    on-disk rows (it IS the on-disk document plus the caller's mutation),
    so the check is strictly stronger — and, unlike the on-disk read, it
    works when the on-disk journal is TORN (the read-side helper returns
    False there, which would make the row repeat on every write).
    """
    history = candidate.get("history")
    if not isinstance(history, list):
        return False
    for entry in history:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("event", "")) != event:
            continue
        detail = entry.get("detail")
        if target and not history_detail_names_target(detail, target):
            continue
        if run_id and not history_detail_names_run_id(detail, run_id):
            continue
        if not target and not run_id:
            continue
        return True
    return False


def _sidecar_hook_prepare(
    install_dir: Path, candidate: dict[str, Any]
) -> dict[str, Any] | None:
    """The PRE-write half of the journal-write hook.

    Returns the hook's plan (``{"facts":…, "reconcile": bool, …}``) or
    ``None`` when there is nothing to do.  It may AMEND the candidate
    (the ``out_of_band_close`` history row) — the amendment happens
    BEFORE the rotation so the byte ceiling still accounts for it.

    NEVER raises: a torn / unreadable sidecar is a WARNING, not a
    failure (the hook must never make a write fail that would otherwise
    succeed, and a ``SidecarTorn`` must never escape :func:`journal_write`).
    """
    try:
        facts = read_rollback_facts(install_dir)
    except SidecarTorn as exc:
        logger.warning(
            "upgrade_journal: sidecar hook SKIPPED — %s (the journal write "
            "proceeds; the sidecar is reconciled by a later write)",
            exc,
        )
        return None
    except OSError as exc:
        logger.warning(
            "upgrade_journal: sidecar hook SKIPPED — the sidecar read failed "
            "(%s) (the journal write proceeds)",
            exc,
        )
        return None
    if facts is None:
        return None  # no sidecar ⇒ never create one
    plan: dict[str, Any] = {"facts": facts, "reconcile": False}
    closure = facts.get("closure")
    if not isinstance(closure, dict):
        # no out-of-band closure stands ⇒ only the refresh may apply
        plan["refresh"] = True
        return plan
    # ── (B) THE CLOSURE RECONCILE ──
    in_flight = candidate.get("in_flight")
    same_txn = False
    if isinstance(in_flight, dict) and in_flight:
        cand_run = str(in_flight.get("run_id") or "").strip()
        side_run = str(facts.get("run_id") or "").strip()
        if cand_run and side_run:
            same_txn = cand_run == side_run
        elif not cand_run and side_run:
            # the PROMOTE lane's in_flight carries NO run_id; the daemon
            # closer writes the sidecar's run_id as the txn IDENTITY
            # (<target>@<started_at>) — so the identity comparison is the
            # only way to tell "the same txn" from "a different txn".
            same_txn = txn_identity(in_flight) == side_run
    if same_txn:
        # the txn is STILL OPEN ⇒ the closure is for the open txn; the
        # journal is not reconciled (the closer owns the journal close).
        plan["refresh"] = True
        return plan
    plan["reconcile"] = True
    plan["refresh"] = False
    run_id = str(facts.get("run_id") or "").strip() or None
    target = str(facts.get("target") or "").strip() or None
    if not _candidate_history_has_event(
        candidate, OUT_OF_BAND_CLOSE_EVENT, target, run_id
    ):
        history = candidate.get("history")
        if not isinstance(history, list):
            history = []
        detail = (
            f"target {target or 'none'} run_id {run_id or 'none'} — "
            "out-of-band close reconciled into the journal (the txn was "
            "closed WITHOUT the journal — the sidecar carried the facts); "
            "the sidecar is cleared by this write"
        )
        history.append(
            {
                "ts": now_iso(),
                "event": OUT_OF_BAND_CLOSE_EVENT,
                "detail": detail,
            }
        )
        candidate["history"] = history
    return plan


def _sidecar_hook_commit(
    install_dir: Path, candidate: dict[str, Any], plan: dict[str, Any] | None
) -> None:
    """The POST-write half of the journal-write hook.

    Runs ONLY after the journal write LANDED (the sidecar is never
    updated to a state the journal does not have).  Never raises.
    """
    if not plan:
        return
    facts = plan.get("facts")
    if not isinstance(facts, dict):
        return
    try:
        if plan.get("reconcile"):
            # the closure is now IN the journal ⇒ the sidecar's job is done
            clear_rollback_facts(install_dir)
            logger.info(
                "upgrade_journal: sidecar CLEARED at %s — the out-of-band "
                "close was reconciled into the journal",
                rollback_facts_path(install_dir),
            )
            return
        if not plan.get("refresh"):
            return
        quarantined = candidate.get("quarantined")
        if not isinstance(quarantined, list):
            return
        side_q = facts.get("quarantined")
        if isinstance(side_q, list) and sorted(str(v) for v in side_q) == sorted(
            str(v) for v in quarantined
        ):
            return  # the sets agree ⇒ nothing to write
        # A sidecar carrying quarantined:null (UNKNOWN) IS rewritten here:
        # the journal parse succeeded (this hook only runs on a landed
        # write), so the journal's quarantined[] IS the record and the
        # UNKNOWN state can be legitimately resolved to it.  What the hook
        # must never do is the reverse — write a null/absent quarantine
        # state over a known one.
        refreshed = dict(facts)
        refreshed["quarantined"] = [str(v) for v in quarantined]
        write_rollback_facts(install_dir, refreshed)
        logger.info(
            "upgrade_journal: sidecar quarantine REFRESHED at %s from the "
            "journal (a stale marker expires on the next successful write)",
            rollback_facts_path(install_dir),
        )
    except (SidecarTorn, ValueError, OSError) as exc:
        logger.warning(
            "upgrade_journal: sidecar hook POST-write step FAILED (%s: %s) — "
            "the journal write itself SUCCEEDED (the sidecar is reconciled by "
            "a later write)",
            type(exc).__name__,
            exc,
        )


# ── restart_audits + restart_window (agent-restart §6.2 — file-backed,
# additive-only; zero .sql migration ⇒ rollback_safe stays true) ────────────

RESTART_AUDITS_CAP: int = 50
"""Drop-oldest cap on the ``restart_audits`` dict (journal RMW growth,
§10 risk 10)."""


def _restart_window_s() -> int:
    """Sliding-budget window seconds (§4 rail c2 read side) — DELEGATED
    to the config SSOT accessors (hygiene fold H1, 2026-10-19): the
    journal-side helpers no longer carry their own env parser; the knob
    surface lives once in ``daemon/config.py``
    (``restart_budget_24h`` / ``restart_budget_window_s``). Function-local
    import — no import cycle (config does not import the tools package).
    NOTE: delegation widens this parser's effective catch tuple to
    config's ``except (TypeError, ValueError)`` (was ValueError-only);
    unreachable in practice (``os.environ`` values are always str) —
    hygiene-class edge-behavior change, disclosed."""
    from daemon import config as _cfg

    return _cfg.restart_budget_window_s()


def restart_budget_count(install_dir: Path) -> int:
    """Sliding-window count of restart events (§4 rail c2 read side).

    Reads ``restart_window.events`` (Python-only ISO list), drops entries
    older than the window, and returns the surviving count. Torn journal
    or malformed list → 0 (best-effort read; the arm path's increment
    side re-reads under the lock).
    """
    try:
        data = journal_read(install_dir)
    except (JournalTorn, OSError) as exc:
        # Log-parity fold: match the sibling WARN convention (the sweep's
        # readers log + degrade) — a torn/unreadable budget window reads
        # as 0 (fail-open count; the arm-side re-check re-reads under the
        # lock) but no longer SILENTLY.
        logger.warning(
            "upgrade_journal: restart_budget_count — journal unreadable "
            "(%s: %s); counting 0 (arm-side re-check re-reads under the lock)",
            type(exc).__name__, exc,
        )
        return 0
    return _count_window_events(data.get("restart_window"))


def _count_window_events(window: Any) -> int:
    window_s = _restart_window_s()
    now_dt = datetime.now(tz=timezone.utc)
    if not isinstance(window, dict):
        return 0
    events = window.get("events")
    if not isinstance(events, list):
        return 0
    kept = 0
    for ts in events:
        if not isinstance(ts, str):
            continue  # invalid entry — counts nowhere (aligned with the
            # increment-side prune, which DROPS non-str/unparseable)
        parsed = parse_iso_utc(ts)
        if parsed is not None and (now_dt - parsed).total_seconds() <= window_s:
            kept += 1
    return kept


def restart_budget_increment(install_dir: Path) -> int:
    """Increment-FIRST budget consume (V-1 budget envelope).

    MUST be called INSIDE the caller-acquired journal lock, as the FIRST
    journal mutation of the arm envelope (before ``in_flight`` /
    ``pending_op`` / wake writes) — crash-ordering safety: an arm that
    dies mid-envelope still consumed budget (over-count = safe; abandoned
    arms consume, no refund). Appends ``now`` to ``restart_window.events``
    and prunes entries older than the window. Returns the post-increment
    count. Raises JournalTorn/OSError on journal failure (the arm path
    unwinds — never arm with an unreadable budget).
    """
    data = journal_read(install_dir)
    window = data.get("restart_window")
    if not isinstance(window, dict):
        window = {"events": []}
    events = window.get("events")
    if not isinstance(events, list):
        events = []
    window_s = _restart_window_s()
    now = now_iso()
    now_dt = parse_iso_utc(now)
    events.append(now)
    # Prune out-of-window entries in the same write (bounded growth).
    if now_dt is not None:
        events = [
            ts for ts in events
            if isinstance(ts, str)
            and (
                (parsed := parse_iso_utc(ts)) is not None
                and (now_dt - parsed).total_seconds() <= window_s
            )
        ]
    data["restart_window"] = {"events": events}
    journal_write(install_dir, data)
    return len(events)


# ── the Empress_Love arm window (2026-12-26, Part 3) ──────────────────────
#
# The Empress promote/restart bounds are JOURNAL-DURABLE (council
# C1-cond-4): the count must survive a daemon death, so it lives in the
# journal document, not in an in-process counter. The shape mirrors
# ``restart_window`` — a Python-only sliding list, pruned on every
# increment — but each entry carries the KIND ("promote" | "restart") so
# the two budgets stay independent.


#: The prune horizon of the Empress window — 24h (the LONG window of both
#: the promote and the restart allowance). Entries older than this are
#: dropped on every increment, so the list cannot grow without bound.
EMPRESS_LOVELY_CARE_WINDOW_HORIZON_S = 24 * 60 * 60


def _count_empress_window_events(window: Any, kind: str, window_s: int) -> int:
    """Count the Empress-basis events of ONE kind inside a trailing window.

    Mirrors :func:`_count_window_events` (the restart_window reader) with
    the per-kind filter the two independent budgets need. A malformed
    entry counts nowhere (the increment-side prune DROPS the same
    entries), so a torn list can never inflate the count.
    """
    if not isinstance(window, dict):
        return 0
    events = window.get("events")
    if not isinstance(events, list):
        return 0
    now_dt = datetime.now(tz=timezone.utc)
    kept = 0
    for entry in events:
        if not isinstance(entry, dict):
            continue
        if entry.get("kind") != kind:
            continue
        ts = entry.get("ts")
        if not isinstance(ts, str):
            continue
        parsed = parse_iso_utc(ts)
        if parsed is not None and (now_dt - parsed).total_seconds() <= window_s:
            kept += 1
    return kept


def empress_lovely_care_budget_count(install_dir: Path, kind: str, window_s: int) -> int:
    """The journal-durable Empress-basis count over a trailing window.

    Reads ``empress_love_window.events`` (Python-only ISO list), keeps the
    entries of ONE ``kind`` inside the window, and returns the surviving
    count. A torn/absent journal reads as 0 (best-effort read, the same
    posture as :func:`restart_budget_count`) — but the ARM-SIDE re-check
    runs UNDER the journal lock, where a torn journal raises and the arm
    unwinds (fail-closed, never an unbounded arm).
    """
    try:
        data = journal_read(install_dir)
    except (JournalTorn, OSError) as exc:
        logger.warning(
            "upgrade_journal: empress_lovely_care_budget_count — journal unreadable "
            "(%s: %s); counting 0 (the arm-side re-check re-reads under the "
            "lock and unwinds on a torn journal)",
            type(exc).__name__, exc,
        )
        return 0
    return _count_empress_window_events(
        data.get("empress_love_window"), kind, window_s
    )


def empress_lovely_care_window_append(install_dir: Path, kind: str, run_id: str) -> int:
    """Append ONE Empress-basis event to the durable window.

    MUST be called INSIDE the caller-acquired journal lock (the same
    discipline as :func:`restart_budget_increment`) — the increment is the
    FIRST journal mutation of the arm envelope, so an arm that dies
    mid-envelope still CONSUMED the budget (over-count = safe; abandoned
    arms consume, no refund). The list is pruned to the 24h horizon in the
    SAME write (bounded growth). Returns the post-increment count.
    Raises JournalTorn/OSError on journal failure (the arm path unwinds).
    """
    data = journal_read(install_dir)
    window = data.get("empress_love_window")
    if not isinstance(window, dict):
        window = {"events": []}
    events = window.get("events")
    if not isinstance(events, list):
        events = []
    now = now_iso()
    now_dt = parse_iso_utc(now)
    events.append({"ts": now, "kind": kind, "run_id": run_id})
    if now_dt is not None:
        events = [
            entry
            for entry in events
            if isinstance(entry, dict)
            and isinstance(entry.get("ts"), str)
            and (parsed := parse_iso_utc(entry["ts"])) is not None
            and (now_dt - parsed).total_seconds() <= EMPRESS_LOVELY_CARE_WINDOW_HORIZON_S
        ]
    data["empress_love_window"] = {"events": events}
    journal_write(install_dir, data)
    return len(events)


def record_restart_audit(install_dir: Path, run_id: str, fields: dict[str, Any]) -> None:
    """Create/patch a ``restart_audits[run_id]`` row (§6.2).

    CREATE shape: the arm path writes the static fields + pending
    override set + ``outcome="pending"`` under the lock. PATCH shape:
    later writers (boot settle, refusal path) merge keys in place. The
    dict is capped at ``RESTART_AUDITS_CAP`` (drop-oldest by insertion
    order). Raises JournalTorn/OSError on failure (callers wrap per
    their never-wedge contract).
    """
    data = ensure_extensions(install_dir)
    audits = data.get("restart_audits")
    if not isinstance(audits, dict):
        audits = {}
    row = audits.get(run_id)
    if not isinstance(row, dict):
        row = {}
    row.update(fields)
    audits[run_id] = row
    while len(audits) > RESTART_AUDITS_CAP:
        oldest = next(iter(audits))
        audits.pop(oldest, None)
    data["restart_audits"] = audits
    journal_write(install_dir, data)


# ── Terminal-class alert emission (P2.3 B3 / T8a — D4 deterministic SSE) ────
#
# Alert EVENT SET (caller-ruled 2026-08-23 — exactly 3 SSE kinds):
#
#   ``upgrade_cap_halt``          journal ``halt`` history entry — the
#                                 halt-for-human record (rollback-cap
#                                 reached, gate-fail-with-no-rollback,
#                                 adopt halts …; the ledger checker's
#                                 violation class).
#   ``upgrade_promote_refusal``   journal ``refusal`` history entry —
#                                 entry-side refusals (cap/cooldown/lock/
#                                 quarantine/gate-refuse), reason token
#                                 parsed from the detail via the D-FA2.2
#                                 ``reason=<token>`` convention.
#   ``upgrade_auto_rollback``     journal ``rollback`` / ``sweep_rollback``
#                                 / ``quarantine`` history entries —
#                                 auto-rollback executed + its quarantine
#                                 stamp. promote.sh appends the rollback
#                                 entry BEFORE stamping quarantine, so
#                                 the quarantine-entry alert is the one
#                                 whose payload carries the COMPLETE
#                                 quarantine list.
#
# Deliberately NOT an SSE kind: launcher burst-abort. It is a
# daemon-down class — structurally undeliverable by SSE (the daemon is
# the thing that died). Covered instead by the B4 watchdog-watcher
# extension (ADR-025(b): file-watch of ``.launcher-state`` abort markers
# + journal halt/sweep events, readable without the daemon) + Ari's
# next-recovery relay from the journal.
#
# Emission contract:
#   * the hook fires in :func:`journal_history_append` AFTER the durable
#     write — the journal is PRIMARY, the alert best-effort;
#   * never-raises: the sink call is wrapped in ``except Exception``
#     (NEVER BaseException — the CancelledError project gotcha) with a
#     single log line; a failing/absent sink never breaks or delays a
#     journal write; sink absent (unit tests, scripts context) = silent
#     no-op;
#   * terminal-class ONLY (R3.4 anti-spam): ordinary entries (staged,
#     commit, restart, sweep, nonce_consumed, arm-class field writes,
#     idempotent re-stage, sweep-clear of non-rollback txns, adoption
#     without rollback) emit NOTHING; ONE alert per history EVENT (a
#     second refusal appends its own event → its own alert; never
#     duplicates within one event);
#   * payloads are derived FROM THE JOURNAL (promotion-ladder §3:
#     evidence-cited, not vibes) — counters, cooldown, quarantine list
#     and the in-flight run_id/txn handle are read from the
#     just-written document, and ``source_event`` names the journal
#     history event type;
#   * the SHELL-side journal writers (promote.sh / rollback.sh /
#     restart.sh via lib.sh) run daemonized OUTSIDE the daemon process —
#     their appends cannot hop this in-process sink; those surfaces are
#     covered by the same B4 watcher + relay channels. In-daemon
#     appends (this module and future Python writers) emit here.
#
# ADR-034: nothing below touches the splice's >=2-occurrence/escape
# discipline — emission is purely post-write observation.

ALERT_KIND_BY_EVENT: dict[str, str] = {
    "halt": "upgrade_cap_halt",
    "refusal": "upgrade_promote_refusal",
    "rollback": "upgrade_auto_rollback",
    "sweep_rollback": "upgrade_auto_rollback",
    "quarantine": "upgrade_auto_rollback",
    # ── promote-handback-halt Phase 2 (AM-P2-8 / AM-P2-19) ─────────────
    # The alert-kind SPLIT (AM-P2-19): a REQUEST must never page
    # "auto-rollback happened". ``serving_unhealthy`` (the daemon
    # closer's verdict) and ``rollback_requested`` (its T14 handoff
    # event) are REQUEST-stage events — the launcher re-probes and may
    # SUPERSEDE them (serving-green ⇒ commit-close). Paging
    # ``upgrade_auto_rollback`` for a possibly-superseded verdict is a
    # FALSE page (the operator would see a rollback alert for a release
    # that stayed up). Both therefore carry the NEW request-stage kind.
    "serving_unhealthy": "upgrade_serving_unhealthy_requested",
    "rollback_requested": "upgrade_serving_unhealthy_requested",
    # The clearance REVERSES a verdict the operator already saw
    # (``quarantine`` → ``upgrade_auto_rollback``): silence would leave
    # the operator believing the release is still condemned. NEW kind.
    "quarantine_cleared_serving_green": "upgrade_serving_green_restored",
    # ``serving_green_commit`` is SILENT — a good outcome emits nothing
    # (the house policy at upgrade_journal.py:590-596; the commit /
    # restart / sweep / nonce_consumed family is silent).
    #
    # ``promote`` (the rollback vehicle's FORWARD flip) is SILENT for the
    # SAME reason ``commit`` is: it carries NO alert kind — a good
    # outcome emits nothing. It must NEVER page "auto-rollback": a
    # forward flip PROMOTED the release, so an ``upgrade_auto_rollback``
    # page would tell the operator the exact opposite of what happened
    # (the request-stage split above — a REQUEST must not page
    # "auto-rollback"; a forward flip is not even a request).
}

# The registered sink (sync callable, receives the alert payload dict).
# Default: None = silent no-op. Plain module attribute (GIL-atomic
# last-wins assignment; the registry is deliberately single-slot).
_alert_sink: Callable[[dict[str, Any]], None] | None = None


def register_alert_sink(
    sink: Callable[[dict[str, Any]], None] | None,
) -> Callable[[dict[str, Any]], None] | None:
    """Register the terminal-class alert sink — LAST-WINS.

    The daemon registers the real sink once at boot (api lifespan, via
    :func:`broadcaster_alert_sink`); tests re-register freely and reset
    to the silent no-op default with ``register_alert_sink(None)``.
    Returns the PREVIOUS sink so callers can restore it. Idempotent:
    re-registering the same callable is a harmless self-replacement."""
    global _alert_sink
    previous = _alert_sink
    _alert_sink = sink
    return previous


def broadcaster_alert_sink(
    broadcaster: Any,
) -> Callable[[dict[str, Any]], None]:
    """Build the REAL daemon sink: publish alerts via the
    NotificationBroadcaster SSE service (daemon/services/
    notification_broadcaster.py — the module singleton wired in the api
    lifespan; registration lands there, ONE line at boot).

    MUST be built ON the running event loop (boot); the returned sync
    callable is then safe from ANY thread — loop thread (tool calls) and
    executor threads alike hop through ``loop.call_soon_threadsafe`` →
    ``asyncio.ensure_future(broadcaster.emit(...))``. A closed/shutdown
    loop drops the alert with one log line (best-effort — the journal
    write is already durable). Never raises into the journal caller."""
    loop = asyncio.get_running_loop()

    def sink(payload: dict[str, Any]) -> None:
        notification = {
            "event_type": str(payload.get("kind", "upgrade_alert")),
            "data": payload,
            "timestamp": payload.get("ts"),
        }

        def _dispatch() -> None:
            task = asyncio.ensure_future(broadcaster.emit(notification))
            task.add_done_callback(_log_emit_result)

        try:
            loop.call_soon_threadsafe(_dispatch)
        except RuntimeError:
            logger.warning(
                "upgrade_journal: alert loop closed — alert dropped "
                "(best-effort; journal already written): %s",
                payload.get("kind"),
            )

    return sink


def _log_emit_result(task: asyncio.Future[Any]) -> None:
    """Done-callback for the dispatched ``broadcaster.emit`` — a failed
    emit is ONE warning line (best-effort alert, journal unaffected)."""
    # M1 (tidier, P2.3 final batch): a CANCELLED task raises CancelledError
    # from task.exception() — inside a done-callback that escapes as loop
    # noise. Same family as the 2026-07-12 wait_for_result gotcha: check
    # cancelled FIRST (single warning), never consume the exception.
    if task.cancelled():
        logger.warning(
            "upgrade_journal: SSE alert emit CANCELLED (alert dropped; "
            "journal already written)"
        )
        return
    exc = task.exception()
    if exc is not None:
        logger.warning(
            "upgrade_journal: SSE alert emit FAILED (alert dropped; "
            "journal already written): %s",
            exc,
        )


_REASON_TOKEN_RE = re.compile(r"\breason=([a-z0-9][a-z0-9-]*)")


def _reason_token(detail: str) -> str | None:
    """Parse the D-FA2.2 ``reason=<token>`` from a history detail, if any."""
    match = _REASON_TOKEN_RE.search(detail or "")
    return match.group(1) if match else None


def _emit_terminal_class_alert(
    data: dict[str, Any], event: str, detail: str, ts: str
) -> None:
    """Best-effort alert for a terminal-class history append.

    Called from :func:`journal_history_append` AFTER the durable write
    with the just-written document in hand (payload fields are read from
    it — journal-derived evidence). NEVER raises: a failing sink is
    logged with a single line and dropped; the journal write — already
    complete — is unaffected. Sink absent or ordinary (non-terminal)
    event: silent no-op."""
    sink = _alert_sink
    if sink is None:
        return
    kind = ALERT_KIND_BY_EVENT.get(event)
    if kind is None:
        return  # ordinary write — terminal-class only (R3.4)
    in_flight = data.get("in_flight")
    quarantined = data.get("quarantined")
    # M6 (tidier): the run_id conditional hoisted out of the payload dict —
    # a named local reads as what it is (None unless in_flight is an object).
    run_id = (
        in_flight.get("run_id") if isinstance(in_flight, dict) else None
    )
    payload = {
        "kind": kind,
        "source_event": event,
        "reason": _reason_token(detail),
        "detail": detail,
        "version": data.get("current"),
        "counters": data.get("rollback_window_count"),
        "cooldown_until": data.get("cooldown_until"),
        "quarantined": quarantined if isinstance(quarantined, list) else [],
        "run_id": run_id,
        "ts": ts,
    }
    try:
        sink(payload)
    except Exception as exc:  # NEVER BaseException (CancelledError gotcha)
        logger.warning(
            "upgrade_journal: alert sink FAILED (alert dropped; journal "
            "write unaffected): %s",
            exc,
        )


# ── rollback.lock.d — mkdir lock, the D-FA5.1 protocol ──────────────────────


def lock_dir(install_dir: Path) -> Path:
    return install_dir / "releases" / "rollback.lock.d"


def _pid_alive(pid: Any) -> bool:
    try:
        p = int(pid)
    except (TypeError, ValueError):
        return False  # missing/garbage owner pid = unverifiable
    if p <= 0:
        return False
    try:
        os.kill(p, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        # EPERM → ALIVE — the process exists but belongs to another user;
        # never break a lock whose owner may be live; degrades to
        # pipeline-busy instead. lib.sh's _pid_alive now matches this
        # semantics (kill -0 EPERM → alive, P2.3 B3.5) — the former
        # deliberate divergence (EPERM → dead on the shell side) is
        # closed.
        return True  # exists but owned by another user


def _lock_read_file(lock: Path, name: str) -> str:
    try:
        return (lock / name).read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        # C2 (2026-12-22): a non-UTF-8 byte in a lock file must degrade to ""
        # (not held / not owned), never raise UnicodeDecodeError out of the
        # lock helpers — the callers branch on the string, not on a traceback.
        return ""


# ── Fix #6 (2026-11-14 incident §5.5): stale-sibling reap ──────────────────
# Every stale-break LEAVES its sibling behind by protocol (mv to
# rollback.lock.d.stale.<pid>, never rmdir — racy) and nothing removed
# them; `.stale.1099` / `.stale.92146` accumulated on the live install.
# The prune rides lock_acquire (all three twins: lib.sh, launcher.sh
# boot sweep, this module) — the pruner holds the lock, so reaps are
# serialized against concurrent pipelines.


def _rollback_lock_stale_prune_s() -> int:
    """The age bound for stale-sibling reaping (env-overridable)."""
    return _env_int("ROLLBACK_LOCK_STALE_PRUNE_S", ROLLBACK_LOCK_STALE_PRUNE_S_DEFAULT)


def _prune_stale_lock_siblings(install_dir: Path) -> int:
    """Age-bounded prune of ``rollback.lock.d.stale.<pid>`` siblings.

    Mirrors the lib.sh ``_lock_prune_stale_siblings`` twin. Rules:

    * ONLY siblings matching ``rollback.lock.d.stale.<digits>`` (the
      protocol's own mv target; suffix = the breaker's pid). Any other
      shape is left untouched — an unknown name may be operator evidence.
    * Reap only when mtime age is STRICTLY greater than
      ``ROLLBACK_LOCK_STALE_PRUNE_S`` (7d default): at/under the bound
      SURVIVES (a freshly-broken sibling is crash-forensics the operator
      may still want).
    * The LIVE lock is structurally out of reach: the suffix is required.
    * Best-effort: each failure logs a warning and never raises — a prune
      failure must never fail the acquisition it piggybacks on.

    Returns the number of siblings reaped (logged per reap).
    """
    releases_dir = lock_dir(install_dir).parent
    if not releases_dir.is_dir():
        return 0
    bound_s = _rollback_lock_stale_prune_s()
    now_epoch = int(time.time())
    reaped = 0
    for sibling in sorted(releases_dir.glob("rollback.lock.d.stale.*")):
        if not re.fullmatch(r"rollback\.lock\.d\.stale\.\d+", sibling.name):
            continue
        try:
            mtime = int(sibling.stat().st_mtime)
        except OSError:
            continue  # unmeasurable age ⇒ never prune (fail-closed)
        age = now_epoch - mtime
        if age <= bound_s:
            continue
        try:
            if sibling.is_dir() and not sibling.is_symlink():
                shutil.rmtree(sibling)
            else:
                # Protocol siblings are always dirs (mkdir-acquire + mv), but
                # a stray FILE in the sibling shape is still ancient garbage
                # in the same namespace — reap it too (rm -rf semantics, the
                # shell twins' behavior) instead of leaving it forever.
                sibling.unlink()
        except OSError as exc:
            logger.warning(
                "upgrade_journal: FAILED to reap stale-broken pipeline-lock "
                "sibling %s (age %ss) — leaving it (%s)",
                sibling.name, age, exc,
            )
            continue
        reaped += 1
        logger.info(
            "upgrade_journal: reaped stale-broken pipeline-lock sibling %s "
            "(age %ss > bound %ss) — fix #6, incident 2026-11-14 §5.5",
            sibling.name, age, bound_s,
        )
    return reaped


def lock_acquire(
    install_dir: Path,
    run_id: str,
    owner_pid: int | None = None,
    wait_s: float = 0.0,
) -> tuple[bool, str | None]:
    """Acquire the pipeline lock (mkdir IS the acquire). Returns
    ``(acquired, busy_run_id)`` — ``busy_run_id`` names the holder on a busy
    refusal (structured pipeline-busy, not a crash). Mirrors lib.sh
    ``lock_acquire`` including BOTH stale-break branches:

    * heartbeat older than LOCK_STALE_S **and** owner dead/unverifiable
      → ``mv`` the dir to ``rollback.lock.stale.<pid>`` → re-acquire (a
      LIVE owner's lock is NEVER broken on heartbeat age alone — the stop
      span is legitimately un-heartbeated up to 600s);
    * owner pid dead even with a fresh heartbeat (crash left a fresh dir)
      → break too.
    """
    owner_pid = os.getpid() if owner_pid is None else int(owner_pid)
    lock = lock_dir(install_dir)
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(0.0, wait_s)
    while True:
        try:
            # S1 (2026-12-23 cycle 3): the dir is created 0700 AT mkdir — there is
            # no default-mode window between the mkdir and the chmod below
            # (the lock's contents ARE the ceremony's identity). Mirrors
            # lib.sh's ``mkdir -m 700`` at the shell acquire.
            lock.mkdir(mode=0o700)
        except FileExistsError:
            pass
        else:
            # (h) 2026-12-22 satellites roll-repair: the lock ACQUIRE is
            # traced (INFO) so two readers of the same dir can never disagree
            # about who held it without a trace — the forensic that closed the
            # live .131 lock contradiction took four rounds for lack of
            # exactly this.
            try:
                # A re-assertion only (mkdir already created it 0700). Its
                # failure is LOUD: a silent wrong mode on the lock dir is a
                # ceremony-identity leak. The same-uid owner reads the dir
                # back regardless (the lock stays USABLE; the mode is hygiene).
                lock.chmod(0o700)
            except OSError as exc:
                logger.error(
                    "upgrade_journal: pipeline lock chmod(0o700) FAILED (dir=%s errno=%s) — "
                    "the dir was created 0700 at mkdir; the mode re-assertion is "
                    "best-effort and the lock stays usable by the same-uid owner",
                    lock,
                    getattr(exc, "errno", "?"),
                )
            (lock / "owner").write_text(f"{owner_pid}\n", encoding="utf-8")
            (lock / "run_id").write_text(f"{run_id}\n", encoding="utf-8")
            (lock / "heartbeat").write_text(f"{int(time.time())}\n", encoding="utf-8")
            logger.info(
                "upgrade_journal: pipeline lock acquired (dir=%s owner_pid=%s run_id=%s)",
                lock,
                owner_pid,
                run_id,
            )
            # Fix #6 (incident 2026-11-14 §5.5): housekeeping rides the
            # acquire — we hold the lock, so the prune is serialized
            # against concurrent pipelines. Best-effort, never raises.
            try:
                _prune_stale_lock_siblings(install_dir)
            except Exception:  # noqa: BLE001 — housekeeping must never block the acquire
                logger.debug(
                    "upgrade_journal: stale-sibling prune errored (non-fatal)",
                    exc_info=True,
                )
            return True, None

        hb = _lock_read_file(lock, "heartbeat")
        owner = _lock_read_file(lock, "owner")
        held_run = _lock_read_file(lock, "run_id") or None
        if hb.isdigit():
            age = int(time.time()) - int(hb)
            if age > LOCK_STALE_S and not _pid_alive(owner):
                stale = lock.with_name(f"{lock.name}.stale.{os.getpid()}")
                try:
                    shutil.move(str(lock), str(stale))
                    logger.info(
                        "upgrade_journal: pipeline lock stale (heartbeat %ss old, "
                        "owner pid %s dead/unverifiable, run %s) — breaking",
                        age, owner or "?", held_run or "?",
                    )
                    continue
                except OSError:
                    pass
        if owner and not _pid_alive(owner):
            stale = lock.with_name(f"{lock.name}.stale.{os.getpid()}")
            try:
                shutil.move(str(lock), str(stale))
                logger.info(
                    "upgrade_journal: pipeline lock owner pid %s is dead — breaking lock",
                    owner,
                )
                continue
            except OSError:
                pass
        if time.monotonic() >= deadline:
            return False, held_run
        time.sleep(1.0)


def lock_heartbeat(install_dir: Path, owner_pid: int | None = None) -> bool:
    """Refresh the heartbeat. OWNERSHIP-GUARDED (lib.sh B2b): a non-owner
    write would keep another process's lock alive — refuse instead."""
    owner_pid = os.getpid() if owner_pid is None else int(owner_pid)
    lock = lock_dir(install_dir)
    if not lock.is_dir():
        return False
    if _lock_read_file(lock, "owner") != str(owner_pid):
        return False
    try:
        (lock / "heartbeat").write_text(f"{int(time.time())}\n", encoding="utf-8")
        return True
    except OSError:
        return False


def lock_release(install_dir: Path, owner_pid: int | None = None) -> bool:
    """Remove the lock dir — only if we still own it (lib.sh ``lock_release``)."""
    owner_pid = os.getpid() if owner_pid is None else int(owner_pid)
    lock = lock_dir(install_dir)
    if not lock.is_dir():
        return True
    if _lock_read_file(lock, "owner") != str(owner_pid):
        logger.warning(
            "upgrade_journal: lock_release: lock owned by pid %s, not us — leaving it",
            _lock_read_file(lock, "owner") or "?",
        )
        return False
    logger.info(
        "upgrade_journal: pipeline lock released (dir=%s owner_pid=%s run_id=%s)",
        lock,
        owner_pid,
        _lock_read_file(lock, "run_id") or "?",
    )
    shutil.rmtree(lock, ignore_errors=True)
    return True


def lock_run_id(install_dir: Path | None) -> str | None:
    """The active lock's run_id, if held (read-only).

    None-hardened (P2.2 review cycle-3, MAJOR-1): dev/unresolved envs have
    no staged install dir — ``None`` means "no lock to read", mirroring the
    None-hardened read helpers in upgrade_tools.py. Hardening here also
    covers the journal-side actor call sites, not just upgrade_status."""
    if install_dir is None:
        return None
    return _lock_read_file(lock_dir(install_dir), "run_id") or None


def lock_release_run_id(install_dir: Path, run_id: str) -> bool:
    """Run_id-matched lock release — the boot-lane authority form
    (agent-restart §3.3 N5 + rev-5 lock release).

    ``lock_release`` is OWNERSHIP-guarded (current pid must match the
    lock's owner file) — correct for the arming daemon, useless at boot
    where the owner is dead by construction. This helper releases the
    lock when its ``run_id`` file matches (the stale arm's identity),
    which is the boot lane's equivalent proof of authority. A mismatch
    or missing lock is a no-op (never releases someone else's lock).

    Boot-lane PLUS ONE sanctioned live-lane exception: the
    observed-executor-exit closer ``close_restart_arm_executor_exit``
    (incident 2026-10-31, wi-6641579b) calls this from a live turn —
    but only AFTER the reaper observed the executor's exit, i.e. the
    actor that would legitimately hold the lock is DEAD by observation
    with no other closer (the exact livelock shape that fix closes:
    lock owner = the live arming daemon ⇒ stale-break can never fire).
    A live turn must NOT call this while its executor is genuinely in
    flight.
    """
    lock = lock_dir(install_dir)
    if not lock.is_dir():
        return True
    held = _lock_read_file(lock, "run_id")
    if held != run_id:
        logger.warning(
            "upgrade_journal: lock_release_run_id: lock run_id=%r ≠ %r — "
            "leaving it (never release another run's lock)",
            held or "?",
            run_id,
        )
        return False
    shutil.rmtree(lock, ignore_errors=True)
    return True


# ── pending_op (D-FA1.1 — the journaled contract) ───────────────────────────


@dataclass
class PendingOp:
    """The D-FA1.1 record — written BEFORE the tool returns, survives death."""

    run_id: str
    kind: str                    # "restart" | "promote"
    env: str
    target: str | None = None    # null for restart
    mode: str | None = None      # "graceful-now" (restart only)
    reason: str = ""
    armed_at: str = field(default_factory=now_iso)
    armed_by_instance: str = ""
    owner_pid: int = 0
    owner_kind: str = "tool-arm"  # tool-arm | executor
    # Field-type discipline (deferred from doc-only, P1 polish — N5):
    # `owner_heartbeat_at` is an ISO-8601 UTC timestamp STRING
    # (parseable via `uj.parse_iso_utc`) — NOT an epoch int, NOT a
    # None-as-stale marker, NOT a `last_heartbeat` alias. Today this
    # field has ZERO writers (P1, decision (b) — the python twin
    # owns `pending_op`; the helper MUST NOT touch it per D-P2.2);
    # The sweep's predicate `_executor_alive_recent` does NOT read it
    # (the once-documented `owner_heartbeat_at or armed_at` fallback is
    # comment-only — round-2 B8, measured). The shell
    # lane writes `in_flight.last_heartbeat` (epoch int, distinct
    # type) via the splice path — that is the LOAD-BEARING freshness
    # signal. Adding a writer for `owner_heartbeat_at` here is a
    # separate future op owned by the python reconciler (NOT P2, NOT
    # the splice helper). If you change the type, also update the
    # `parse_iso_utc` call site at upgrade_journal_sweep.py:1591.
    owner_heartbeat_at: str | None = None
    trigger: str = "post-turn-callback"  # post-turn-callback | manual
    nonce: str | None = None
    nonce_consumed: bool = False
    confirmed_by_human: bool = False
    confirmed_source: str | None = None
    flipped: bool = False
    expires_at: str = field(default_factory=now_iso)
    # ── D3-E3 (self-service-promote Wave 5, §2.4): the arm-lane UNIT
    # identity — persisted BEFORE the spawn seam returns so a daemon death
    # right after the fire leaves the durable record the reaper classifier
    # (and any post-reboot sweep) needs. The unit name is the PRIMARY
    # liveness surface: `systemctl show <unit> -p ActiveState -p SubState
    # -p Result -p ExecMainStatus` classifies a client waitpid into
    # client-exit-alive / payload-terminal / journal-fallback (the reaper
    # observation itself is in-memory only — a daemon death loses it).
    # `executor_unit` = the transient unit name (``ensemble-upgrade-<run_id>``
    # / ``ensemble-restart-<run_id>``); `executor_unit_bus` = "system" |
    # "user"; `executor_started_at` = ISO-8601 stamp at spawn. Empty strings
    # = the legacy/pre-Wave-5 shape (from_json drops unknown fields, so old
    # journals load unchanged).
    executor_unit: str = ""
    executor_unit_bus: str = ""
    executor_started_at: str = ""
    # `owner_pid_kind` disambiguates WHAT `owner_pid` names: "client" = the
    # systemd-run --wait CLIENT (a cgroup child of ensemble-main that dies
    # with the daemon — its exit code is NOT the payload's); "payload" = the
    # legacy setsid path where owner_pid IS the payload shell. The reaper
    # watches the client pid but classifies via the UNIT (§1.5 asymmetry).
    # `owner_payload_pid` mirrors `in_flight.owner_pid` (the payload's own
    # $$ stamp) for post-mortem readers once observed; 0 until then (the
    # shell lane MUST NOT write pending_op — D-P2.2).
    owner_pid_kind: str = ""
    owner_payload_pid: int = 0
    # promote-db-preflight-validation (C2): the D6 opt-in value as passed on
    # the tool call ("full-dump" | "validation-only" | None = absent ⇒
    # validation-only). BOUND INTO THE OP so the journal ties the mode to
    # the human's confirmation. It is a TOOL-CALL PARAMETER ONLY: it is NOT
    # in EXECUTOR_ENV_ALLOWLIST / EXECUTOR_ENV_PREFIXES, NOT an argv flag
    # and NOT in _verified_arm_extras — it never crosses the executor
    # boundary (promote.sh has no case arm for it and needs none).
    db_preflight: str | None = None
    # The AUTHORIZATION BASIS of the arm (additive, 2026-12-26 — the
    # Empress_Lovely_Care lane, Part 3). "nonce" = the 3-factor human ceremony
    # (the default, and what every pre-existing journal carries — old
    # records load with this default because ``from_json`` drops unknown
    # fields); "empress_lovely_care" = the operator-set flag basis (no nonce, no
    # human confirmation — the receipt says so truthfully); "empress_love" is
    # the HISTORICAL spelling of the same basis and is still READ as such for
    # persisted rows written before the rename (no DB/journal writes);
    # "provenance" = the restart lane's user-origin basis (no nonce either).
    # It is READ-ONLY for the executor's attestation decision: the
    # verified-arm predicate (``is_verified_arm``) stays byte-identical
    # and name-frozen, and the Empress basis rides its OWN predicate
    # (``is_empress_arm``) + its OWN extras helper
    # (``_attested_arm_extras``).
    authorization_basis: str = "nonce"

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: Any) -> PendingOp | None:
        if not isinstance(data, dict) or not data.get("run_id"):
            return None
        kwargs = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        try:
            return cls(**kwargs)
        except TypeError:
            return None


def write_pending_op(install_dir: Path, op: PendingOp) -> None:
    data = ensure_extensions(install_dir)
    data["pending_op"] = op.to_json()
    if op.kind == "restart":
        data["pending_restart"] = op.run_id
    journal_write(install_dir, data)


def read_pending_op(install_dir: Path) -> PendingOp | None:
    try:
        data = journal_read(install_dir)
    except JournalTorn:
        return None
    return PendingOp.from_json(data.get("pending_op"))


def clear_pending_op(install_dir: Path, *, clear_restart_marker: bool = True) -> None:
    data = ensure_extensions(install_dir)
    data["pending_op"] = None
    if clear_restart_marker:
        data["pending_restart"] = None
    journal_write(install_dir, data)


# ── pending_wakes (Post-Restart Arm-Notify — ADR-039) ─────────────────────────
#
# The wake record is the durable carrier of the post-restart arm-notify
# deliverable: at arm time we capture the routing context (source, message_id,
# agent_id, etc.) which is in-memory-only on the manager and wiped at boot;
# after a daemon restart the boot sweep reads pending_wakes + a terminal-class
# journal event and delivers a self-describing wake to the arming instance
# (Phase 2, ADR-040 + ADR-041 + ADR-042).
#
# Persistence home: a new top-level key ``pending_wakes`` on
# ``releases/state.json`` keyed by ``run_id``. Lives on the same atomic
# surface as ``pending_op`` and ``pending_restart`` — written by the SAME
# ``journal_write`` envelope UNDER the caller-acquired journal lock
# (``journal_write`` itself acquires no lock; serialization is the arm
# site's ``journal_lock_acquire`` at ``upgrade_tools.py:2287``/``:2848``).
# Crash-safety: arm + wake ride one ``journal_write`` so a crash between
# leaves EITHER the pre-arm state OR the post-arm state — never a half.
#
# Lifecycle state machine (ADR-039):
#     pending → delivering → delivered | abandoned
# * pending  : newly armed; the sweep gates on the wake-owned terminal reader
#              (Phase 2) and holds the record pending a terminal event.
# * delivering : CAS-set by ``mark_wake_delivering`` (lock-holders succeed,
#              losers return ``None``); the sweep is in flight.
# * delivered : unconditional; record is STRUCTURALLY REMOVED from the dict
#              (the structural removal is the idempotency key — invariant 7;
#              invariant 5 — no second surface to forget).
# * abandoned : unconditional; record is removed AND a ``wake_abandoned``
#              history event is journaled for forensics (D-FA5.2 +
#              ADR-042 grace-abandonment).
#
# ``from_json`` filter discipline (``upgrade_journal.py:738``): known
# fields preserved, unknown fields dropped silently. Missing required
# fields raise ``ValueError`` — same discipline as the other records.
#
# Live-outright-refusal inheritance (D-FA5.5 / ADR-044): the arm-side
# write is INSIDE the try block that follows the live-outright-refusal
# return (``upgrade_tools.py:2051-2058``). A live arm returns BEFORE
# any journal write; the wake write is unreachable on live.

# Lifecycle state constants (Phase 1 T1)
_WAKE_STATUS_PENDING = "pending"
_WAKE_STATUS_DELIVERING = "delivering"
_WAKE_STATUS_DELIVERED = "delivered"
_WAKE_STATUS_ABANDONED = "abandoned"

# Wake abandonment grace (PENDING_WAKE_GRACE_S, Phase 2 T14, ADR-042).
# Default-on, env-overridable; the sweep marks the wake ``abandoned`` with
# ``reason=kill_switch_off`` if the kill-switch is OFF when the sweep runs
# (one-time pass), or after ``expires_at + grace`` if the pipeline never
# journaled a terminal event.
PENDING_WAKE_GRACE_S: int = 600

# Coalesce cap (D-FA5.2 / ADR-043): the sweep coalesces by ``arming_instance_id``
# and caps each group at 16 — the dropper journals a ``wake_coalesce_overflow``
# history event and the user can query the rest interactively. 16 wakes ×
# ~80 chars per entry ≈ 1.3KB body, well under the 64KB MessageQueue cap.
PENDING_WAKE_COALESCE_MAX: int = 16

# ── kg1-journallock (2026-12-11): the wake-CAS lock wait, OFF the event loop ──
#
# The journal pipeline-lock wait budget for the wake CAS (``pending →
# delivering``). 30 s is the SAME budget the synchronous
# :func:`mark_wake_delivering` has used since review round F3 (the CAS MUST
# wait for a concurrent shell writer to release) — these constants are NOT a
# new timeout, only the off-loop twin's budget, kept in ONE place so the two
# twins cannot drift.
WAKE_CAS_LOCK_WAIT_S: float = 30.0
# Probe cadence between the non-blocking lock probes of the off-loop twin.
# Mirrors ``lock_acquire``'s internal retry cadence (``time.sleep(1.0)``), so
# the attempt timeline of the wait is unchanged.
WAKE_CAS_LOCK_POLL_S: float = 1.0

# ── kg1-fix2-lease-orphan (2026-12-12): the wake-delivery LEASE ────────────
#
# The LEASE stamp (``delivering_at``) on a ``delivering`` wake record: how
# long a record that is ``delivering`` may STAY ``delivering`` before the
# sweep's recovery leg may treat it as STRANDED and re-pend it (the
# re-delivery path).  The stamp is written by the SAME journal write that
# sets ``status = "delivering"`` and CLEARED by the same write that
# returns the record to ``pending`` — the lease is therefore never stale
# by construction.
#
# WHY 120 s: the lease MUST EXCEED the longest legitimate in-flight
# delivery window — the enqueue's DB commit PLUS the
# ``mark_wake_delivered_async`` lock wait (up to ``WAKE_CAS_LOCK_WAIT_S``
# = 30 s) — otherwise a LIVE delivery's lease could expire and the
# record would be re-pended UNDER it ⇒ a DUPLICATE wake.  120 s leaves
# ~4× the longest legitimate window as head-room for a slow DB commit.
#
# The value is PINNED (exactly 120.0): the consumer module reads it via
# ``getattr(uj, "WAKE_DELIVERING_LEASE_S", 120.0)``, so the two halves of
# the contract must agree on the number.
WAKE_DELIVERING_LEASE_S: float = 120.0


@dataclass
class PendingWake:
    """The Post-Restart Arm-Notify durable record (ADR-039).

    Captured at arm time from the manager's in-memory user-origin window
    (RAM-only; wiped at boot — see ADR-041). The wake sweep (Phase 2)
    re-stamps the window from this record for the wake turn.

    agent-restart C-2 (§2.4 arm-time capture): the record additionally
    carries the PROVENANCE CLASS (``direct | inherited | ""`` — empty =
    captured before the class existed / non-user-origin arm) and the root
    provenance fields (root source, root message id, depth,
    root_stamped_at). DISPLAY-ONLY: the wake turn itself delivers on the
    reserved lane (restart-kind) and never re-mints a window — these
    fields exist so the notify body can render the authorization age
    (§5.3) without consulting in-memory state that died at restart.
    """

    run_id: str
    kind: str                    # "restart" | "promote"
    env: str
    arming_instance_id: str = ""
    arming_agent_id: str | None = None
    source: str = ""             # "" sentinel = no user-origin at arm time
    message_id: str | None = None
    message_metadata: dict[str, Any] = field(default_factory=dict)
    target_version: str | None = None
    mode: str | None = None      # restart-only
    # agent-restart C-2 provenance capture (display-only on the wake lane)
    provenance_class: Literal["direct", "inherited", ""] = ""
    provenance_root_source: str | None = None
    provenance_root_message_id: str | None = None
    provenance_depth: int = 0
    provenance_stamped_at: str | None = None
    armed_at: str = field(default_factory=now_iso)
    expires_at: str = field(default_factory=now_iso)
    abandon_after: str = ""
    status: str = _WAKE_STATUS_PENDING
    # kg1-fix2-lease-orphan (2026-12-12): the LEASE stamp — WHEN this
    # record entered ``delivering``.  The sweep's recovery leg compares
    # it against ``WAKE_DELIVERING_LEASE_S`` to tell a LIVE in-flight
    # delivery from a STRANDED one (a stranded record is re-pended; a
    # live one must NOT be, or the wake would be delivered twice).
    # Stamped by the SAME journal write that sets ``status`` and CLEARED
    # by the same write that returns the record to ``pending``.
    delivering_at: str | None = None
    delivered_at: str | None = None
    delivered_message_id: str | None = None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: Any) -> PendingWake | None:
        if not isinstance(data, dict) or not data.get("run_id"):
            return None
        kwargs = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        # ``abandon_after`` defaults to ``expires_at + PENDING_WAKE_GRACE_S``;
        # callers may override. If a record predates the field (legacy
        # defensive case) we backfill from expires_at + grace at use time.
        if not kwargs.get("abandon_after"):
            exp = kwargs.get("expires_at")
            if exp:
                kwargs["abandon_after"] = iso_plus(exp, PENDING_WAKE_GRACE_S)
        try:
            return cls(**kwargs)
        except (TypeError, ValueError):
            return None


# Kill-switch name (shared Phase 1 + Phase 2). The arm-side and sweep-side
# both gate on the same env; default ON.
ARM_NOTIFY_KILL_SWITCH_ENV = "ENSEMBLE_POST_RESTART_ARM_NOTIFY"

# agent-restart C-2 (§2.5 row (i)): the reserved internal source restart-
# kind wakes deliver on. Reserved by the ``system:`` prefix family
# (daemon/constants.py RESERVED_SOURCE_PREFIXES) — the wake turn can never
# re-mint direct provenance (classify_user_origin fails reserved sources
# BEFORE the registry). The sweep's restart-kind enqueues (direct AND ari
# fall-back) use this literal; the kind-gated re-stamp deletion (A-2)
# complements it.
RESTART_WAKE_SOURCE = "system:post_restart_arm_notify"

# DF-4 (P1): the delivery source for a sweep wake that was armed with
# NO user origin (the ``""`` sentinel — ``PendingWake.source``). Reserved
# by the SAME ``system:`` prefix family (daemon/constants.py
# RESERVED_SOURCE_PREFIXES) — ``classify_user_origin`` fails it closed
# BEFORE the registry, so the dispatch funnel POPS the user-origin window
# instead of stamping one.
#
# This REPLACES the sweep's former bare-"api" fallback, which substituted
# the user-origin literal for a wake that carried NO user ancestor and
# therefore forged a DIRECT user-origin window (the delegated-forge root
# mint). A NON-EMPTY wake source still rides VERBATIM — this literal is the
# fallback arm ONLY.
SWEEP_NO_USER_ORIGIN_WAKE_SOURCE = "system:sweep_no_user_origin_wake"


def _arm_notify_enabled() -> bool:
    """Operator kill-switch: ``ENSEMBLE_POST_RESTART_ARM_NOTIFY=0`` disables.

    Default ON — the deliverable is zero-user-action; the kill-switch exists
    for operator opt-out, not default-off (ADR-044). Read per call (NOT
    cached) so an operator flip takes effect on the next arm / sweep.
    """
    return os.environ.get(ARM_NOTIFY_KILL_SWITCH_ENV, "1") != "0"


def arm_pending_wake(install_dir: Path, wake: PendingWake) -> None:
    """Write the ``pending_wakes`` record under the journal's existing
    atomic envelope (Phase 1 T2, ADR-039).

    Must be called INSIDE the caller-acquired journal lock at the arm
    sites (``upgrade_tools.py:2287``/``:2848``); ``journal_write``
    itself has no internal lock (architecture delta #3 — atomicity is
    BY the caller's lock, not the journal's). Per-arm semantics: a
    re-arm of the same ``run_id`` OVERWRITES — same record, same
    identity (the wake's identity is the run_id).

    The kill-switch check is the first line; when OFF the function is a
    no-op (no exception, no write — ADR-044 + D-FA6.2).
    """
    if not _arm_notify_enabled():
        return
    data = ensure_extensions(install_dir)
    pending = data.get("pending_wakes")
    if not isinstance(pending, dict):
        pending = {}
    # Backfill abandon_after if the caller left it empty (sentinel).
    payload = wake.to_json()
    if not payload.get("abandon_after") and payload.get("expires_at"):
        payload["abandon_after"] = iso_plus(
            payload["expires_at"], PENDING_WAKE_GRACE_S
        )
    pending[wake.run_id] = payload
    data["pending_wakes"] = pending
    journal_write(install_dir, data)


def record_db_preflight(install_dir: Path, record: dict[str, Any]) -> None:
    """Write the ``db_preflight`` record — the REMEMBERED backup-artifact
    identity (promote-db-preflight-validation, D3) — under the journal's
    existing atomic envelope, modelled on :func:`arm_pending_wake`.

    ONE compact object (a current-value slot, never a history) whose shape
    is::

        {"lane": "pgdumpall", "artifact": "<name>", "bytes": <int>,
         "finished_at": "<ISO-8601 Z>", "fingerprint_sha256": "<sha256>",
         "last_checked_at": "<ISO-8601 Z>", "verdict": "validated" | "skipped"}

    Must be called INSIDE the caller-acquired journal lock at the arm site
    (:func:`daemon.tools.upgrade_tools.system_upgrade`, the backup-artifact
    check); ``journal_write`` itself has no internal lock (architecture
    delta #3 — atomicity is BY the caller's lock, not the journal's).

    Written ONLY on a ``validated``/``skipped`` verdict — NEVER on a
    refusal: the shape has no ``refused`` verdict, and on a refusal the
    journal ``db_preflight_refused`` row is the truth.

    The helper itself refuses nothing and NEVER writes over a torn journal:
    a torn/absent/unparseable ``state.json`` raises :class:`JournalTorn`
    out of :func:`ensure_extensions` — the CALLER maps that to the
    ``db-preflight-journal-torn`` verdict (RACE-WINDOW-ONLY: an arm-entry
    torn journal is refused earlier, pre-lock, as ``journal-unavailable``).
    """
    data = ensure_extensions(install_dir)
    data["db_preflight"] = record
    journal_write(install_dir, data)


def mark_wake_pending(
    install_dir: Path, run_id: str
) -> PendingWake | None:
    """Reverse the ``delivering → pending`` transition (F1 review round).

    Sets ``status = "pending"`` on the record (does NOT touch the dict
    membership). Used by the sweep when ``enqueue_message`` either
    raises a transient exception or returns a result without a
    ``message_id`` — the wake MUST be made re-claimable on the next
    tick (otherwise it strands in ``delivering`` forever, since
    ``mark_wake_delivering``'s CAS gate at F1 review requires
    ``status == "pending"``).

    Atomicity-safety note (F1 review precondition): this helper is
    safe ONLY because ``enqueue_message`` (sweep's primary path) is
    atomic — verified at
    ``daemon/services/instance_messaging._prepare_enqueued_message``
    via the ``WriteGuardSession + session.commit()`` envelope: a
    raised exception rolls the entire transaction back (no
    MessageQueue row, no Task row written), and a returned
    ``message_id`` corresponds to a committed row. The rollback can
    therefore never cause a double-deliver — the wake either
    enqueued (and the next tick will see an empty dict via
    ``mark_wake_delivered``'s structural removal) or it didn't (and
    the rollback puts the record back in ``pending`` for the next
    tick to retry).

    Acquires the journal pipeline lock with ``wait_s=30.0`` (F4
    hardening — same envelope as the other ``mark_wake_*`` helpers).
    Returns the new ``PendingWake`` on success, ``None`` on
    lock-not-acquired or absent/already-pending record.

    The SWEEP calls the off-loop twin :func:`mark_wake_pending_async`
    (identical semantics — the lock wait yields instead of blocking the
    event loop); this synchronous twin stays the protocol's blocking
    reference.
    """
    acquired, _busy = lock_acquire(install_dir, run_id, wait_s=30.0)
    if not acquired:
        logger.warning(
            "upgrade_journal: mark_wake_pending lock NOT acquired "
            "run_id=%s — skip (record stays delivering; next tick retries)",
            run_id,
        )
        return None
    return _mark_wake_pending_locked(install_dir, run_id)


def _mark_wake_pending_locked(
    install_dir: Path, run_id: str
) -> PendingWake | None:
    """CAS body of ``mark_wake_pending`` — the caller HOLDS the journal
    lock; released in ``finally``.

    Shared by the synchronous twin (:func:`mark_wake_pending`) and the
    off-loop twin (:func:`mark_wake_pending_async`) so the journal
    CONTENT cannot drift between them.
    """
    try:
        data = ensure_extensions(install_dir)
        pending = data.get("pending_wakes")
        if not isinstance(pending, dict) or run_id not in pending:
            return None
        raw = pending[run_id]
        if not isinstance(raw, dict):
            return None
        if raw.get("status") == _WAKE_STATUS_PENDING:
            # Already pending — no-op (idempotent).
            return PendingWake.from_json(raw)
        if raw.get("status") != _WAKE_STATUS_DELIVERING:
            # Not in delivering state (abandoned, delivered, or other)
            # — leave it alone (the record is on a terminal path).
            return None
        raw["status"] = _WAKE_STATUS_PENDING
        # kg1-fix2-lease-orphan: the lease is RELEASED by the SAME write
        # that returns the record to ``pending`` (the delivery attempt is
        # over — the record is retryable again).
        raw["delivering_at"] = None
        pending[run_id] = raw
        data["pending_wakes"] = pending
        journal_write(install_dir, data)
        return PendingWake.from_json(raw)
    finally:
        lock_release(install_dir)


def mark_wake_delivering(
    install_dir: Path, run_id: str
) -> PendingWake | None:
    """CAS-style transition ``pending → delivering`` (Phase 1 T3, ADR-039,
    F3 hardened).

    Acquires the journal's per-env pipeline lock with ``wait_s=30.0``
    (review round F3): the CAS MUST wait for any concurrent shell
    writer to release, since shell writers (restart.sh:262 + promote.sh
    + rollback.sh) hold the lock across their ``journal_history_append``
    terminal-event writes and the sweep is the natural follow-up
    reader. The pre-F3 ``wait_s=0.0`` short-circuited the wait, leaving
    the CAS-loser path exposed to shell-writer clobber (F4's race). On
    successful acquire, sets ``status = "delivering"`` and persists via
    ``journal_write``. Returns the new ``PendingWake``. On
    lock-not-acquired-after-30s, returns ``None`` and logs a WARNING —
    the caller (Phase 2 T7) skips this tick (the next tick retries).

    The lock is the existing ``journal_lock_acquire`` (same primitive
    ``pending_op`` uses); on contention the caller waits until the
    holder releases (mirroring the other journal-protocol CAS sites).
    The SWEEP calls the off-loop twin :func:`mark_wake_delivering_async`
    (identical semantics — the wait yields instead of blocking the event
    loop); this synchronous twin stays the protocol's blocking reference.

    Incident 2026-10-31 (restart-arm livelock) hardening: BEFORE the
    30 s wait the lock is probed non-blocking (``wait_s=0.0``). When
    the probe loses to THIS run's own open ``in_flight`` txn
    (``run_id`` matches, ``flipped`` not true), the call returns
    ``None`` IMMEDIATELY as a retryable skip — that holder is the
    arming daemon's own dead-by-construction restart arm (the executor
    that would adopt/release the lock died without closing it), and
    burning the 30 s wait on the caller's event loop every sweep cycle
    is the livelock shape. Any OTHER holder (a foreign run, or this
    run with ``flipped=true`` — a mutation happened) keeps the original
    wait-then-skip semantics unchanged.
    """
    # Incident-2026-10-31 identity check BEFORE the 30 s wait: the
    # own-open-txn class must NOT enter the wait loop. The decision is
    # shared with the off-loop twin (:func:`mark_wake_delivering_async`)
    # via :func:`_wake_cas_prewait` — ONE source of truth for the probe +
    # identity semantics, so the twins cannot drift.
    #
    # NOTE: the SWEEP does NOT call this synchronous twin (it would block
    # the event loop for up to 30 s — the 2026-12-11 measured 20.92 s
    # stall); it calls the off-loop twin. This function stays as the
    # protocol's blocking reference + the sync call surface.
    state, busy = _wake_cas_prewait(install_dir, run_id)
    if state == "acquired":
        return _mark_wake_delivering_locked(install_dir, run_id)
    if state == "own_open":
        logger.warning(
            "upgrade_journal: mark_wake_delivering lock held by THIS "
            "run's own open in_flight txn (flipped=false — no mutation "
            "happened) run_id=%s — retryable skip (no 30s wait; the "
            "executor-exit closer releases the lock)",
            run_id,
        )
        return None
    acquired, busy = lock_acquire(install_dir, run_id, wait_s=30.0)
    if not acquired:
        logger.warning(
            "upgrade_journal: mark_wake_delivering lock NOT acquired "
            "run_id=%s busy=%s — skip",
            run_id, busy,
        )
        return None
    return _mark_wake_delivering_locked(install_dir, run_id)


def _wake_cas_prewait(
    install_dir: Path, run_id: str
) -> tuple[str, str | None]:
    """Shared PRE-WAIT decision for the wake CAS (``pending → delivering``).

    ONE source of truth for BOTH CAS twins — the synchronous
    :func:`mark_wake_delivering` and the off-loop
    :func:`mark_wake_delivering_async` — so the two can never drift on the
    probe / identity semantics.

    Returns a ``(state, busy_run_id)`` pair:

    * ``("acquired", None)`` — the NON-BLOCKING probe
      (``lock_acquire(..., wait_s=0.0)``) took the lock ⇒ the caller runs
      the CAS body (:func:`_mark_wake_delivering_locked`).
    * ``("own_open", busy)`` — the lock is held by THIS run's own OPEN
      (unflipped) ``in_flight`` txn ⇒ the retryable skip: NO wait at all
      (the incident-2026-10-31 livelock class).
    * ``("wait", busy)`` — a FOREIGN holder (or this run with
      ``flipped=true`` — a mutation happened) ⇒ the caller waits (bounded)
      and skips the group if the lock is still not acquired.
    """
    probe_acquired, busy = lock_acquire(install_dir, run_id, wait_s=0.0)
    if probe_acquired:
        return "acquired", None
    if busy == run_id and _in_flight_is_own_open_txn(install_dir, run_id):
        return "own_open", busy
    return "wait", busy


@dataclass
class _WakeLockHandle:
    """THE OWNERSHIP PROOF for ONE journal-lock operation (kg1-fix2,
    2026-12-12).

    The journal lock's owner file carries the owner PID — and a PID is
    NOT an ownership proof INSIDE ONE PROCESS: a DIFFERENT in-process
    operation holds the lock with OUR pid.  The old cancel-completion
    inferred "we acquired it" from that pid match and then ran the CAS
    body, whose ``finally`` RELEASED ANOTHER OPERATION'S LOCK.

    This handle is PER-OPERATION: it is set by the acquire itself
    (:func:`_wake_lock_acquire_async`, immediately after the
    non-blocking ``lock_acquire`` returned True — BEFORE any await, so
    it survives the acquire-return seam) and read by the cancellation
    paths.  It is never shared between two operations of one process.
    """

    acquired: bool = False


@dataclass
class _WakeOrphanAcquire:
    """An ORPHANED shielded acquire — a journal-lock acquire that
    OUTLIVED the cancellation that abandoned it (kg1-fix2, 2026-12-12).

    A SECOND cancellation inside :func:`_wake_cancel_complete` leaves
    the shielded acquire running in the background.  If it later
    ACQUIRES the lock, nobody releases it (only the CAS body's
    ``finally`` releases) — the lock then sits owned by a LIVE pid
    (ours), ``lock_acquire``'s stale-break can NEVER fire (it needs a
    DEAD owner) and the journal lock is WEDGED for the daemon's
    lifetime: every wake marking pays the 30 s wait per tick and the
    upgrade/pending_op path is blocked.

    This object is the done-callback that CLOSES that hole: when the
    orphan acquired the lock and no CAS body ran, it releases the lock
    (ownership-guarded) and logs the release.
    """

    install_dir: Path
    run_id: str
    handle: _WakeLockHandle
    body_ran: bool = False

    def release_if_orphaned(self, task: "asyncio.Future[Any]") -> None:
        """Release the journal lock iff the orphan ACQUIRED it and no CAS
        body ran.  Never raises (a done-callback must not break the
        loop)."""
        if self.body_ran:
            return
        if task.cancelled():
            return
        try:
            exc = task.exception()
        except Exception:  # noqa: BLE001 — a callback never raises out
            return
        if exc is not None:
            return
        try:
            result = task.result()
        except Exception:  # noqa: BLE001
            return
        acquired = bool(result[0]) if isinstance(result, tuple) else False
        if not acquired or not self.handle.acquired:
            return
        if not _wake_release_if_owned(self.install_dir, self.run_id):
            return
        logger.warning(
            "upgrade_journal: ORPHANED wake lock acquire RELEASED the "
            "journal lock run_id=%s — the acquire outlived the "
            "cancellation and no CAS body ran (an unreleased lock would "
            "stay owned by a LIVE pid and could never break: the "
            "stale-break needs a DEAD owner)",
            self.run_id,
        )


def _wake_release_if_owned(install_dir: Path, run_id: str) -> bool:
    """Release the journal lock ONLY when the lock is OURS: the owner
    file carries our pid AND the run_id file carries OUR run_id (the
    acquire's identity).

    The pid alone is not enough INSIDE one process (a different
    in-process operation holds the lock with our pid — kg1-fix2); the
    run_id makes the check OPERATION-specific.
    """
    lock = lock_dir(install_dir)
    try:
        if not lock.is_dir():
            return False
        if _lock_read_file(lock, "run_id") != run_id:
            return False
        return bool(lock_release(install_dir))
    except Exception:  # noqa: BLE001
        return False


async def _wake_cancel_complete(
    install_dir: Path,
    run_id: str,
    complete_locked: Callable[[], Any],
    *,
    handle: _WakeLockHandle | None = None,
    wait_s: float | None = None,
    poll_s: float | None = None,
) -> None:
    """Cancellation-time completion for an off-loop wake twin.

    Ensures the transition's locked body runs even when the caller is
    cancelled, so a cancellation during the lock wait cannot strand the
    record in ``delivering`` (the "no wake lost" contract).

    TWO branches — decided by the OWNERSHIP HANDLE, never by the lock's
    owner pid:

    * WE hold the lock (``handle.acquired``) ⇒ complete the locked body
      DIRECTLY — its ``finally`` releases the lock we hold; no wait.
    * we hold NOTHING (the twin's own acquire never completed) ⇒
      ACQUIRE the lock ourselves (the SAME bounded async wait) and then
      complete the locked body.  On timeout we log LOUDLY and leave the
      record as-is: the sweep's recovery leg re-pends it on a later
      tick.

    WHY NOT THE OWNER PID (kg1-fix2, 2026-12-12): the lock's owner file
    carries the owner PID, and a PID is not an ownership proof INSIDE
    ONE PROCESS — a DIFFERENT in-process operation holds the lock with
    OUR pid.  The old branch ("owner == our_pid ⇒ run the body") ran the
    CAS body, whose ``finally`` RELEASED ANOTHER OPERATION'S LOCK.  The
    handle is the per-operation proof.

    ORPHAN SAFETY (kg1-fix2, 2026-12-12): the acquire we start
    ourselves runs as an EXPLICIT task.  A SECOND cancellation does NOT
    drop it: a done-callback releases the journal lock when the orphan
    acquired it and no body ran — otherwise the lock would stay owned by
    a LIVE pid (ours), the stale-break could never fire (it needs a
    DEAD owner) and the journal lock would be WEDGED for the daemon's
    lifetime.

    Never raises — logs instead. The caller re-raises the original
    ``CancelledError`` (FM-11 — cancellation is never swallowed).
    """
    if handle is not None and handle.acquired:
        # Branch 1: WE hold the lock → the body's ``finally`` releases it.
        try:
            complete_locked()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "upgrade_journal: cancel-completion (owned lock) FAILED "
                "run_id=%s: %s", run_id, exc,
            )
        return

    # Branch 2: we hold NOTHING → acquire the lock ourselves (bounded
    # async wait) and then run the body.
    wait_budget = WAKE_CAS_LOCK_WAIT_S if wait_s is None else float(wait_s)
    poll = WAKE_CAS_LOCK_POLL_S if poll_s is None else float(poll_s)
    poll = max(0.001, poll)
    orphan = _WakeOrphanAcquire(
        install_dir=install_dir, run_id=run_id, handle=_WakeLockHandle(),
    )
    task = asyncio.ensure_future(
        _wake_lock_acquire_async(
            install_dir, run_id, wait_s=wait_budget, poll_s=poll,
            handle=orphan.handle,
        )
    )
    try:
        acquired, _busy = await asyncio.shield(task)
    except asyncio.CancelledError:
        # A second cancellation: the shielded acquire keeps running in
        # the background — ORPHANED.  The release callback is NOT
        # dropped: an orphan that acquires the lock must release it (see
        # :class:`_WakeOrphanAcquire`).
        task.add_done_callback(orphan.release_if_orphaned)
        logger.warning(
            "upgrade_journal: cancel-completion interrupted by a second "
            "cancellation run_id=%s — recovery leg re-pends next tick",
            run_id,
        )
        return
    except Exception as exc:  # noqa: BLE001
        task.add_done_callback(orphan.release_if_orphaned)
        logger.warning(
            "upgrade_journal: cancel-completion acquire FAILED run_id=%s: %s",
            run_id, exc,
        )
        return
    if not acquired:
        logger.warning(
            "upgrade_journal: cancel-completion lock NOT acquired within "
            "%ss run_id=%s — record stays in current state; recovery leg "
            "re-pends next tick", wait_budget, run_id,
        )
        return
    orphan.body_ran = True
    try:
        complete_locked()
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "upgrade_journal: cancel-completion body FAILED run_id=%s: %s",
            run_id, exc,
        )


def _wake_cancel_release_owned(
    install_dir: Path,
    run_id: str,
    handle: _WakeLockHandle | None = None,
) -> None:
    """Cancellation-time handling for the delivering CAS twin.

    The CAS never ran (the record stays ``pending`` — retryable next
    tick), so the only thing a cancellation can strand is the lock itself
    (the acquire-return seam).  Release it ONLY when THIS operation
    acquired it — the OWNERSHIP HANDLE says so.

    NEVER inferred from the lock's owner pid (kg1-fix2, 2026-12-12): a
    pid is not an ownership proof inside one process — a DIFFERENT
    in-process operation holds the lock with OUR pid, and releasing on
    that inference RELEASED ANOTHER OPERATION'S LOCK.
    """
    if handle is None or not handle.acquired:
        return
    _wake_release_if_owned(install_dir, run_id)

async def mark_wake_delivering_async(
    install_dir: Path,
    run_id: str,
    *,
    wait_s: float | None = None,
    poll_s: float | None = None,
) -> PendingWake | None:
    """OFF-EVENT-LOOP twin of :func:`mark_wake_delivering` (kg1-journallock,
    2026-12-11).

    THE SAME SEMANTICS, THE SAME ORDER, THE SAME DEADLINE — the ONLY
    difference is WHERE the wait happens. The synchronous twin blocks the
    CALLING thread (``lock_acquire``'s ``time.sleep(1.0)`` retry loop);
    on the sweep's event loop that stalled every task in the daemon for up
    to 30 s (measured 20.92 s — live capture 20261211T111104Z). This twin
    probes the SAME lock with the SAME non-blocking
    ``lock_acquire(..., wait_s=0.0)`` call and YIELDS (``asyncio.sleep``)
    between probes, so the event loop keeps running while the wake waits
    for the journal lock.

    Step-for-step twin of :func:`mark_wake_delivering`:

    1. the non-blocking probe (:func:`_wake_cas_prewait`) — a taken lock
       runs the CAS body immediately (the fast path);
    2. THIS run's own open (unflipped) ``in_flight`` txn ⇒ the retryable
       skip, WITHOUT any wait (the incident-2026-10-31 livelock class);
    3. a foreign holder ⇒ the bounded wait (30 s by default — the SAME
       budget the synchronous twin has used since review round F3),
       probing every ``poll_s`` (1.0 s — the SAME cadence ``lock_acquire``
       uses internally);
    4. the lock is still busy when the deadline passes ⇒ ``None`` — the
       caller skips the group and the NEXT tick retries (UNCHANGED).

    The CAS body itself runs on the CALLING thread (the event loop): it
    holds the journal lock for a few milliseconds and performs ONE atomic
    journal write. Moving it off-loop would add a cross-thread
    read-modify-write race against the loop's other (lock-free) journal
    writers for no benefit — the BLOCKING part is the wait, and that is
    what this twin moves.

    The WARNING texts are byte-identical to the synchronous twin's on
    purpose (the operator's log greps keep working).

    ``wait_s`` / ``poll_s`` default to the module constants
    (:data:`WAKE_CAS_LOCK_WAIT_S` / :data:`WAKE_CAS_LOCK_POLL_S`), resolved
    AT CALL TIME so a test can shorten the window without touching the
    protocol.

    kg1-fix2 (2026-12-12): the OWNERSHIP HANDLE (:data:`_WakeLockHandle`)
    is THIS operation's proof that it holds the journal lock — it is
    what the cancellation paths consult (never the lock's owner pid,
    which is not an ownership proof inside one process).

    TWO bounds end the wait, whichever fires FIRST:

    * the WALL-CLOCK deadline (``wait_s`` seconds from the first contended
      probe) — the same bound the synchronous twin's
      ``lock_acquire(wait_s=30.0)`` applies; and
    * the POLL budget (``ceil(wait_s / poll_s) + 2`` probes) — a safety
      valve for a FROZEN monotonic clock (the test suite's virtual-clock
      shim advances ``time.monotonic`` only on ``time.sleep``, which this
      twin never calls — without the valve such a test would spin
      forever). The valve is deliberately LOOSER than the wall-clock
      deadline under the real clock (32 probes vs. 30 s), so the
      wall-clock bound stays the binding one in production.
    """
    handle = _WakeLockHandle()
    try:
        state, _busy = _wake_cas_prewait(install_dir, run_id)
        if state == "acquired":
            handle.acquired = True
            return _mark_wake_delivering_locked(install_dir, run_id)
        if state == "own_open":
            logger.warning(
                "upgrade_journal: mark_wake_delivering lock held by THIS "
                "run's own open in_flight txn (flipped=false — no mutation "
                "happened) run_id=%s — retryable skip (no 30s wait; the "
                "executor-exit closer releases the lock)",
                run_id,
            )
            return None
        # Foreign holder — the bounded wait, OFF the event loop. The
        # deadline starts HERE (exactly where the synchronous twin's
        # ``lock_acquire(wait_s=30.0)`` starts its own deadline) and the
        # FIRST re-probe happens IMMEDIATELY (the synchronous twin's
        # ``lock_acquire`` makes its first attempt immediately too), then
        # one attempt per ``poll_s``.
        acquired, busy = await _wake_lock_acquire_async(
            install_dir, run_id, wait_s=wait_s, poll_s=poll_s,
            handle=handle,
        )
        if not acquired:
            logger.warning(
                "upgrade_journal: mark_wake_delivering lock NOT "
                "acquired run_id=%s busy=%s — skip",
                run_id, busy,
            )
            return None
        handle.acquired = True
        return _mark_wake_delivering_locked(install_dir, run_id)
    except asyncio.CancelledError:
        # Cancellation during the lock wait (FM-11 — never swallowed).
        # The CAS never ran: the record stays ``pending`` and is retryable
        # on the next tick. The only thing we may have stranded is the lock
        # itself (acquire-return seam) — release it ONLY when THIS
        # operation acquired it (the ownership handle — kg1-fix2; the
        # lock's owner pid is NOT an ownership proof inside one process).
        _wake_cancel_release_owned(install_dir, run_id, handle)
        raise
    except Exception as exc:  # noqa: BLE001
        # LOUD failure: NO partial CAS is possible (the CAS body is ONE
        # atomic journal write) and the caller treats the raised error as
        # "skip this group this tick" (the per-group handler counts it as
        # an error and moves on — the next tick retries).
        logger.warning(
            "upgrade_journal: mark_wake_delivering_async FAILED run_id=%s: "
            "%s — no CAS performed (group skipped this tick; next tick "
            "retries)",
            run_id, exc,
        )
        raise


async def _wake_lock_acquire_async(
    install_dir: Path,
    run_id: str,
    *,
    wait_s: float | None = None,
    poll_s: float | None = None,
    handle: _WakeLockHandle | None = None,
) -> tuple[bool, str | None]:
    """OFF-EVENT-LOOP twin of ``lock_acquire(..., wait_s=30.0)`` — the
    journal pipeline-lock acquire every wake-marking helper uses.

    Same lock, same protocol, same deadline, same retry cadence: the
    FIRST attempt happens IMMEDIATELY (exactly where the synchronous
    ``lock_acquire(wait_s=30.0)`` makes its first attempt), then one
    attempt per ``poll_s`` (1.0 s — the SAME cadence ``lock_acquire``
    sleeps with internally) until the ``wait_s`` deadline (30 s — the
    SAME budget the synchronous helpers have used since review rounds
    F3/F4). The ONLY difference is that the retry sleep is
    ``asyncio.sleep`` instead of ``time.sleep``: the event loop keeps
    running while the wake waits for the journal lock.

    Every attempt is the REAL ``lock_acquire(..., wait_s=0.0)`` — the
    mkdir acquire AND the stale-break legs (heartbeat age + dead owner)
    are NOT re-implemented here.

    TWO bounds end the wait, whichever fires FIRST:

    * the WALL-CLOCK deadline (``wait_s`` seconds) — the same bound the
      synchronous ``lock_acquire(wait_s=30.0)`` applies; and
    * the POLL budget (``ceil(wait_s / poll_s) + 2`` probes) — a safety
      valve for a FROZEN monotonic clock (the test suite's virtual-clock
      shim advances ``time.monotonic`` only on ``time.sleep``, which this
      twin never calls — without the valve such a test would spin
      forever). The valve is deliberately LOOSER than the wall-clock
      deadline under the real clock (32 probes vs. 30 s), so the
      wall-clock bound stays the binding one in production.

    Returns ``(acquired, busy_run_id)`` exactly like ``lock_acquire``.

    ``handle`` (kg1-fix2, 2026-12-12): the PER-OPERATION ownership
    proof.  It is set HERE — inside the acquire, immediately after the
    non-blocking ``lock_acquire`` returned True and BEFORE any await —
    so it stays accurate even across the acquire-return seam (a
    cancellation delivered between the acquire and the caller's resume
    would otherwise hide the fact that THIS operation holds the lock).
    """
    wait_budget = WAKE_CAS_LOCK_WAIT_S if wait_s is None else float(wait_s)
    poll = WAKE_CAS_LOCK_POLL_S if poll_s is None else float(poll_s)
    # A zero/negative cadence would hot-spin the loop — floor it.
    poll = max(0.001, poll)
    # The poll budget is the frozen-clock safety valve (see the docstring).
    max_polls = int(math.ceil(max(0.0, wait_budget) / poll)) + 2
    deadline = time.monotonic() + max(0.0, wait_budget)
    polls = 0
    while True:
        acquired, busy = lock_acquire(install_dir, run_id, wait_s=0.0)
        if acquired:
            if handle is not None:
                # THE OWNERSHIP PROOF — set before the first await.
                handle.acquired = True
            return True, None
        if time.monotonic() >= deadline or polls >= max_polls:
            return False, busy
        polls += 1
        await asyncio.sleep(poll)


async def mark_wake_pending_async(
    install_dir: Path,
    run_id: str,
    *,
    wait_s: float | None = None,
    poll_s: float | None = None,
) -> PendingWake | None:
    """OFF-EVENT-LOOP twin of :func:`mark_wake_pending` (kg1-journallock
    amendment #2, 2026-12-11) — the CLASS closure: the ``delivering →
    pending`` rollback the sweep runs when ``enqueue_message`` fails.

    Same lock, same deadline (30 s), same cadence (1 s), same journal
    content (the SAME locked body — :func:`_mark_wake_pending_locked` —
    so the two twins cannot drift) and the SAME outcomes: the new
    ``PendingWake`` on success, ``None`` on lock-not-acquired (the
    record stays ``delivering``; the next tick retries) or on an
    absent / non-``delivering`` record.

    The ONLY difference is that the lock wait YIELDS (the event loop
    keeps running) instead of blocking it with ``time.sleep``.
    """
    handle = _WakeLockHandle()
    try:
        acquired, _busy = await _wake_lock_acquire_async(
            install_dir, run_id, wait_s=wait_s, poll_s=poll_s,
            handle=handle,
        )
        if not acquired:
            logger.warning(
                "upgrade_journal: mark_wake_pending lock NOT acquired "
                "run_id=%s — skip (record stays delivering; next tick "
                "retries)",
                run_id,
            )
            return None
        handle.acquired = True
        return _mark_wake_pending_locked(install_dir, run_id)
    except asyncio.CancelledError:
        # Cancellation during the lock wait (FM-11 — never swallowed).
        # Complete the rollback SYNCHRONOUSLY (via the locked body) so the
        # record does not strand in ``delivering`` — the "no wake lost"
        # contract. The locked body releases the lock in its ``finally``.
        # The completion runs the body ONLY when THIS operation holds the
        # lock (the ownership handle); otherwise it ACQUIRES the lock
        # itself first (kg1-fix2 — the owner pid is not an ownership
        # proof inside one process).
        await _wake_cancel_complete(
            install_dir, run_id,
            lambda: _mark_wake_pending_locked(install_dir, run_id),
            handle=handle, wait_s=wait_s, poll_s=poll_s,
        )
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "upgrade_journal: mark_wake_pending_async FAILED run_id=%s: %s "
            "— no rollback performed (record stays delivering; next tick "
            "retries)",
            run_id, exc,
        )
        raise


async def mark_wake_delivered_async(
    install_dir: Path,
    run_id: str,
    message_id: str,
    *,
    wait_s: float | None = None,
    poll_s: float | None = None,
) -> None:
    """OFF-EVENT-LOOP twin of :func:`mark_wake_delivered` (kg1-journallock
    amendment #2, 2026-12-11) — the ``delivering → delivered`` structural
    removal the sweep runs after a successful enqueue.

    Same lock, same deadline (30 s), same cadence (1 s), same journal
    content (the SAME locked body — :func:`_mark_wake_delivered_locked`)
    and the SAME outcomes: the record is removed from ``pending_wakes``
    on success; on lock-not-acquired the record stays pending and the
    next tick retries (the identical WARNING as the synchronous twin).
    """
    handle = _WakeLockHandle()
    try:
        acquired, _busy = await _wake_lock_acquire_async(
            install_dir, run_id, wait_s=wait_s, poll_s=poll_s,
            handle=handle,
        )
        if not acquired:
            logger.warning(
                "upgrade_journal: mark_wake_delivered lock NOT acquired "
                "run_id=%s — skip (record stays pending; next tick retries)",
                run_id,
            )
            return
        handle.acquired = True
        _mark_wake_delivered_locked(install_dir, run_id, message_id)
    except asyncio.CancelledError:
        # Cancellation during the lock wait (FM-11 — never swallowed).
        # Complete the structural removal SYNCHRONOUSLY (via the locked
        # body) so the record does not strand in ``delivering`` — the
        # message was already enqueued, so removing the record prevents a
        # duplicate delivery. The locked body releases the lock in its
        # ``finally``. The completion runs the body ONLY when THIS
        # operation holds the lock (the ownership handle); otherwise it
        # ACQUIRES the lock itself first (kg1-fix2).
        await _wake_cancel_complete(
            install_dir, run_id,
            lambda: _mark_wake_delivered_locked(install_dir, run_id, message_id),
            handle=handle, wait_s=wait_s, poll_s=poll_s,
        )
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "upgrade_journal: mark_wake_delivered_async FAILED run_id=%s: %s "
            "— record stays delivering (next tick retries)",
            run_id, exc,
        )
        raise


async def mark_wake_abandoned_async(
    install_dir: Path,
    run_id: str,
    reason: str,
    *,
    wait_s: float | None = None,
    poll_s: float | None = None,
) -> None:
    """OFF-EVENT-LOOP twin of :func:`mark_wake_abandoned` (kg1-journallock
    amendment #2, 2026-12-11) — the terminal cleanup + ``wake_abandoned``
    history event the sweep runs on the grace pass, the kill-switch OFF
    pass and the ari fall-back.

    Same lock, same deadline (30 s), same cadence (1 s), same journal
    content (the SAME locked body — :func:`_mark_wake_abandoned_locked`:
    the dict-pop write AND the history append, both under the lock) and
    the SAME outcomes: on lock-not-acquired nothing is written and the
    next tick retries (the identical WARNING as the synchronous twin).
    """
    handle = _WakeLockHandle()
    try:
        acquired, _busy = await _wake_lock_acquire_async(
            install_dir, run_id, wait_s=wait_s, poll_s=poll_s,
            handle=handle,
        )
        if not acquired:
            logger.warning(
                "upgrade_journal: mark_wake_abandoned lock NOT acquired "
                "run_id=%s — skip dict-pop (history-append also deferred; "
                "next tick retries)",
                run_id,
            )
            return
        handle.acquired = True
        _mark_wake_abandoned_locked(install_dir, run_id, reason)
    except asyncio.CancelledError:
        # Cancellation during the lock wait (FM-11 — never swallowed).
        # Complete the terminal cleanup SYNCHRONOUSLY (via the locked
        # body) so the record does not strand in ``delivering``. The
        # locked body releases the lock in its ``finally``. The completion
        # runs the body ONLY when THIS operation holds the lock (the
        # ownership handle); otherwise it ACQUIRES the lock itself first
        # (kg1-fix2).
        await _wake_cancel_complete(
            install_dir, run_id,
            lambda: _mark_wake_abandoned_locked(install_dir, run_id, reason),
            handle=handle, wait_s=wait_s, poll_s=poll_s,
        )
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "upgrade_journal: mark_wake_abandoned_async FAILED run_id=%s: %s "
            "— record stays pending (next tick retries)",
            run_id, exc,
        )
        raise


def _in_flight_is_own_open_txn(install_dir: Path, run_id: str) -> bool:
    """True iff the journal's ``in_flight`` txn is THIS run's own open
    UNFLIPPED txn (``run_id`` matches AND ``flipped`` is not true).

    Deliberately KIND-AGNOSTIC — it matches a restart arm AND a promote
    arm alike (reviewer ruling, wi-6641579b fold: do NOT add a kind
    check; it would silently drop promote-lane loop protection). Any
    own open unflipped txn whose executor died pre-adoption leaves the
    journal lock held in the live daemon's own name, and the immediate
    retryable skip is behaviorally beneficial and safe for BOTH kinds:
    the lock's holder is this run's own dead-by-construction actor, the
    skip is retryable (next cycle re-checks), and no legitimate
    concurrent writer for THIS run is ever starved — a live holder
    keeps the record pending exactly as the old wait-then-skip did,
    minus the 30s event-loop burn.

    The ``flipped`` read is house-normalized (upgrade_tools.py:847 /
    :2522 style): the python mint writes JSON ``false`` (bool) while
    the shell splice path writes ``"true"``/``"false"`` strings — only
    a case-insensitive ``"true"`` counts as flipped. The lock-free read
    is safe: ``journal_write`` is atomic (temp + fsync + os.replace).
    """
    try:
        data = journal_read(install_dir)
    except (JournalTorn, OSError):
        return False  # unverifiable — never claim identity on a torn read
    inf = data.get("in_flight")
    if not isinstance(inf, dict) or inf.get("run_id") != run_id:
        return False
    return str(inf.get("flipped", "")).lower() != "true"


def _mark_wake_delivering_locked(
    install_dir: Path, run_id: str
) -> PendingWake | None:
    """CAS body of ``mark_wake_delivering`` — caller HOLDS the journal
    lock; released in ``finally``."""
    try:
        data = ensure_extensions(install_dir)
        pending = data.get("pending_wakes")
        if not isinstance(pending, dict) or run_id not in pending:
            return None
        raw = pending[run_id]
        if not isinstance(raw, dict):
            return None
        if raw.get("status") != _WAKE_STATUS_PENDING:
            return None  # not in pending state — CAS-loser or already done
        raw["status"] = _WAKE_STATUS_DELIVERING
        # kg1-fix2-lease-orphan: the LEASE stamp is written by the SAME
        # journal write that sets ``status = "delivering"`` — the lease
        # can never describe a state the record is not in.
        raw["delivering_at"] = now_iso()
        pending[run_id] = raw
        data["pending_wakes"] = pending
        journal_write(install_dir, data)
        return PendingWake.from_json(raw)
    finally:
        lock_release(install_dir)


def mark_wake_delivered(
    install_dir: Path, run_id: str, message_id: str
) -> None:
    """Unconditional ``delivering → delivered`` write + structural removal
    (Phase 1 T4, ADR-039, F4 hardened).

    Sets ``status = "delivered"``, ``delivered_at = now_iso()``,
    ``delivered_message_id = message_id`` then REMOVES the record from
    the ``pending_wakes`` dict. The structural removal is the
    idempotency key (invariant 7 — invariant 5 — no second surface to
    forget). The dict shrinks on every ``journal_write`` that follows.

    F4 lock hygiene (review round): the read-modify-write envelope
    acquires the journal pipeline lock with ``wait_s=30.0`` (same as
    the CAS at ``mark_wake_delivering``) so the sweep-side write
    cannot clobber a concurrent shell writer's terminal-event append
    (restart.sh:262 holds the lock across ``journal_history_append
    restart ...``; promote.sh/rollback.sh do the same). The pre-F4
    lock-free RMW was a real race at boot when a shell-writer had
    just journaled the terminal event that the wake needs to read on
    the next tick. UNCONDITIONAL: even if the record is absent we
    no-op silently — the structural removal makes this the common
    case (idempotency by construction). We do not log a WARNING —
    absence is normal.

    The SWEEP calls the off-loop twin :func:`mark_wake_delivered_async`
    (identical semantics — the lock wait yields instead of blocking the
    event loop); this synchronous twin stays the protocol's blocking
    reference.
    """
    acquired, _busy = lock_acquire(install_dir, run_id, wait_s=30.0)
    if not acquired:
        logger.warning(
            "upgrade_journal: mark_wake_delivered lock NOT acquired "
            "run_id=%s — skip (record stays pending; next tick retries)",
            run_id,
        )
        return
    _mark_wake_delivered_locked(install_dir, run_id, message_id)


def _mark_wake_delivered_locked(
    install_dir: Path, run_id: str, message_id: str
) -> None:
    """CAS body of ``mark_wake_delivered`` — the caller HOLDS the journal
    lock; released in ``finally``.

    Shared by the synchronous twin (:func:`mark_wake_delivered`) and the
    off-loop twin (:func:`mark_wake_delivered_async`) so the journal
    CONTENT cannot drift between them.
    """
    try:
        data = ensure_extensions(install_dir)
        pending = data.get("pending_wakes")
        if not isinstance(pending, dict):
            pending = {}
        if run_id in pending:
            pending.pop(run_id, None)
            data["pending_wakes"] = pending
            journal_write(install_dir, data)
        # Note: ``delivered_at`` and ``delivered_message_id`` are recorded
        # only on the row that *was* present at arm time; the wake record
        # lives in MessageQueue (audit on the message itself), not here.
    finally:
        lock_release(install_dir)


def mark_wake_abandoned(
    install_dir: Path, run_id: str, reason: str
) -> None:
    """Terminal-cleanup transition + ``wake_abandoned`` history event
    (Phase 1 T5, ADR-039 + ADR-042 grace-abandonment + ADR-044
    abandon-on-switch-off, F4 hardened).

    Sets ``status = "abandoned"``, removes from dict, then calls
    ``journal_history_append(install_dir, "wake_abandoned", ...)`` for
    forensics (the operator can grep the journal for the abandonment
    reason). Uses the same ``journal_history_append`` helper as the
    existing pipeline events.

    F4 lock hygiene (review round): the dict-pop write acquires the
    journal pipeline lock with ``wait_s=30.0`` so the abandonment
    cannot clobber a concurrent shell writer's terminal-event append
    (restart.sh:262 etc.). The history-event append also runs under
    the same lock for the same reason — the wake's history entry
    must NOT race the shell's terminal-event append. The
    history-append is best-effort (a torn journal surfaces the
    failure as a log line, never raises); the dict-pop write's
    lock-acquire-refusal path also returns silently (the dict may
    have been concurrently removed by a prior pass; idempotency by
    construction).

    UNCONDITIONAL on absence — the structural removal makes this the
    common case (idempotency by construction).

    The SWEEP calls the off-loop twin :func:`mark_wake_abandoned_async`
    (identical semantics — the lock wait yields instead of blocking the
    event loop); this synchronous twin stays the protocol's blocking
    reference.
    """
    acquired, _busy = lock_acquire(install_dir, run_id, wait_s=30.0)
    if not acquired:
        logger.warning(
            "upgrade_journal: mark_wake_abandoned lock NOT acquired "
            "run_id=%s — skip dict-pop (history-append also deferred; "
            "next tick retries)",
            run_id,
        )
        return
    _mark_wake_abandoned_locked(install_dir, run_id, reason)


def _mark_wake_abandoned_locked(
    install_dir: Path, run_id: str, reason: str
) -> None:
    """CAS body of ``mark_wake_abandoned`` — the caller HOLDS the journal
    lock; released in ``finally``.

    Shared by the synchronous twin (:func:`mark_wake_abandoned`) and the
    off-loop twin (:func:`mark_wake_abandoned_async`) so the journal
    CONTENT cannot drift between them.
    """
    try:
        data = ensure_extensions(install_dir)
        pending = data.get("pending_wakes")
        if isinstance(pending, dict) and run_id in pending:
            pending.pop(run_id, None)
            data["pending_wakes"] = pending
            journal_write(install_dir, data)
        journal_history_append(
            install_dir,
            "wake_abandoned",
            f"run_id={run_id} reason={reason}",
        )
    finally:
        lock_release(install_dir)


def list_pending_wakes(install_dir: Path) -> list[PendingWake]:
    """Defensive reader for the ``pending_wakes`` dict (Phase 1 T6, ADR-039).

    Returns ``[]`` on ``JournalTorn``. On any ``pending_wakes`` value
    that is not a dict (``null``, ``[]``, ``"<str>"``, ``123``) returns
    ``[]`` — the empty-list sentinel. Mirrors ``PendingOp.from_json``
    garbage tolerance (R-20). Each value validated via
    ``PendingWake.from_json`` (which itself drops unknown fields and
    returns ``None`` on missing required); malformed records are logged
    + skipped so a single bad row does NOT block the others.
    """
    try:
        data = journal_read(install_dir)
    except JournalTorn:
        return []
    pending = data.get("pending_wakes")
    if not isinstance(pending, dict):
        return []
    out: list[PendingWake] = []
    for run_id, raw in pending.items():
        if not isinstance(raw, dict):
            logger.warning(
                "upgrade_journal: pending_wakes[%r] not a dict (got %s); skipping",
                run_id, type(raw).__name__,
            )
            continue
        record = PendingWake.from_json(raw)
        if record is None:
            logger.warning(
                "upgrade_journal: pending_wakes[%r] from_json returned None "
                "(missing run_id or schema mismatch); skipping",
                run_id,
            )
            continue
        out.append(record)
    return out


def latest_matching_event(
    journal: dict[str, Any],
    run_id: str,
    armed_at: str,
    events: tuple[str, ...],
) -> str | None:
    """Parameterized history walker (Phase 1 T7, ADR-042).

    Reads the journal dict's ``history`` (FLAT ``{"ts": <iso>, "event":
    <name>, "detail": <prose>}`` records — NO ``run_id`` field at
    ``upgrade_journal.py:326`` and ``lib.sh:663,666``). Walks the
    history; returns the event name of the LATEST entry whose
    ``event`` field is a member of the passed ``events`` tuple AND
    whose ``ts`` is ``>= armed_at``.

    ``JournalTorn`` or malformed history → ``None`` (best-effort; the
    sweep's caller logs and continues).

    The ``run_id`` parameter is accepted (the walker's signature) but
    NOT used for the event-class match on the promote lane — promote
    terminal events carry NO ``run_id`` at all. Phase 2 wraps this
    walker with the wake-owned reader (mirroring
    ``_terminal_event_after`` ``upgrade_journal.py:986``) and applies
    the RESTART-lane detail-substring tie-break on the CALLER side
    (r5 fold N2).

    NOTE: returns the FIRST match whose ``ts >= armed_at`` (oldest
    matching entry); the original ``_terminal_event_after`` returns
    the NEWEST. We deliberately return the LATEST match here so the
    caller can rely on a stable ordering. Re-validating:
    ``_terminal_event_after`` walks history left-to-right and returns
    the LAST matching entry (newest by position). The wake sweep
    wants the FIRST event-class match in the ``armed_at`` window
    (newest by ts); in practice the journal appends are monotonic
    (newest last), so position-order == ts-order. We mirror
    ``_terminal_event_after``'s "return the latest" semantics — see
    the test assertion in T4.1.
    """
    history = journal.get("history")
    if not isinstance(history, list):
        return None
    armed = parse_iso_utc(armed_at)
    if armed is None:
        return None
    found: str | None = None
    for entry in history:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("event", "")) in events:
            ts = parse_iso_utc(entry.get("ts"))
            if ts is not None and ts >= armed:
                found = str(entry["event"])
    return found


# ── Verified-arm predicate + passthrough extras (v0.15.3 P1 Item 1) ─────────
#
# The 3-factor-verified live arm (user ratification 2026-09-26: the arm
# ceremony IS the F2-equivalent attestation for the TOOL LANE; ADR-017's
# tool-lane posture is superseded for VERIFIED ARMS ONLY) carries its
# attestation to promote.sh as the ``--f2-verified-closed`` argv flag plus
# the ``ENSEMBLE_UPGRADE_LIVE=1`` / ``F2_VERIFIED_NOTE`` env extras.
#
# EVERY verified-side expansion MUST route through the helpers below
# (name-frozen, truth-table-pinned) — no call site rebuilds the predicate
# inline. The F2 fence is intact for every UNVERIFIED path:
# EXECUTOR_ENV_ALLOWLIST is NOT widened; the extras ride the pre-existing
# ``executor_env`` explicit-extra merge (:1083-1084), which is per-call-site
# and never ambient — an unverified arm's child env still strips
# ENSEMBLE_UPGRADE_LIVE (poison tests pin that side). Option D (transient
# service executor) changes the TRANSPORT of the merged dict, not its
# CONTENT: the same executor_env result is threaded into the unit verbatim
# via ``--setenv=KEY=VALUE`` (ruling R3, build_service_argv), so the
# verified arm's ENSEMBLE_UPGRADE_LIVE crosses the systemd boundary and
# the unverified arm's stays absent — pinned end-to-end in
# tests/unit/tools/test_upgrade_executor_systemd_service.py.


def is_verified_arm(op: PendingOp | None) -> bool:
    """5-conjunct verified-arm predicate (M-11): the pending_op records a
    live promote whose 3-factor ceremony completed (nonce burned + human
    confirmed via a registered source).

    ``op.env == "live"`` is the safe-by-construction conjunct — the
    passthrough NEVER fires on demo/dev/sandbox even with nonce + source
    present (the truth-table test pins each falsifying row)."""
    return (
        op is not None
        and op.kind == "promote"
        and op.nonce_consumed
        and op.confirmed_by_human
        and bool(op.confirmed_source)
        and op.env == "live"  # M-11: safe-by-construction — env must be live
    )


def demo_arm_extras(target: str, install_dir: Path) -> dict[str, str]:
    """Demo-lane confirm forwarding for a DAEMON-ARMED promote.

    WHY (2026-11-10, BLOCKER-1): ``scripts/upgrade/lib.sh`` gained
    ``require_demo_guard`` — a DEMO upgrade now demands
    ``ENSEMBLE_INSTALL_DEMO=1`` (the Makefile guard's per-path DEMO var),
    the same shape as the LIVE lane's ``ENSEMBLE_UPGRADE_LIVE``. The daemon's
    executor strips confirm vars from the ambient environment
    (``EXECUTOR_ENV_ALLOWLIST`` + ``EXECUTOR_ENV_PREFIXES``), so a
    daemon-armed DEMO promote would ALWAYS exit 78 — the daemon's own demo
    lane would be dead. The LIVE lane already solves this the sanctioned
    way: the drain seam merges the arm's extras into the EXPLICIT-extra dict
    (``_verified_arm_extras`` → ``extra_env.update(env_ext)``), which is
    threaded into the transient unit verbatim via ``--setenv``. This helper is
    the DEMO counterpart of that merge.

    DISCIPLINE (mirrors the live lane exactly):
      * EXPLICIT-EXTRA ONLY — the var rides the per-call-site extra_env
        merge. It is NEVER added to ``EXECUTOR_ENV_ALLOWLIST`` and NEVER
        matched by ``EXECUTOR_ENV_PREFIXES``: the allowlist's own comments
        pin that confirm vars cross the systemd boundary through the
        explicit-extra merge only.
      * SCOPED, never blanket-exported — the var is minted ONLY when the
        arm's target is demo AND the arm's install dir PROVABLY resolves to
        the DEMO install (the candidates below). live / sandbox / dev /
        unknown / empty targets, and a demo target whose dir is not a demo
        candidate, are NOT forwarded (fail-closed) — the executor then hits
        the gate and refuses loudly, exactly as the unverified live path
        does.
      * RATIONALE — the gate's intent is catching an accidental HUMAN
        invocation (``make upgrade-stage`` with no intent, mutating the demo
        install). A daemon-armed demo promote is deliberate by construction
        (an arm is an explicit operator action), and pre-branch there was no
        gate there at all.

    CANDIDATES — the demo install dir, resolved the way
    ``scripts/upgrade/lib.sh`` resolves it (``_install_dir_candidates`` for
    the demo name, lib.sh:902-917): ``$HOME/agents-ensemble-demo`` and
    ``$HOME`` itself when HOME's basename IS ``agents-ensemble-demo`` (the
    Layer-1 service-user shape). Same pin-discipline as the shell-side
    mirrors (e.g. ``scripts/stop-ensemble.sh``'s ``_default_install_dir``):
    the shape is inlined HERE, minimal — the whole guard is NOT re-implemented
    in Python. Deliberately NARROWER than lib.sh's full candidate list: the
    Layer-1 sibling case is not forwarded (fail-closed).

    Returns ``{}`` for every non-matching shape — the caller merges the
    result into the executor's extra_env like any other explicit extra.
    """
    if target != "demo":
        return {}
    home = os.environ.get("HOME", "")
    if not home:
        return {}
    try:
        resolved = Path(install_dir).resolve()
    except OSError:  # pragma: no cover - defensive
        return {}
    candidates = [Path(home) / "agents-ensemble-demo"]
    if Path(home).name == "agents-ensemble-demo":
        candidates.append(Path(home))
    for cand in candidates:
        try:
            if cand.resolve() == resolved:
                return {"ENSEMBLE_INSTALL_DEMO": "1"}
        except OSError:  # pragma: no cover - defensive
            continue
    return {}


def _verified_arm_extras(op: PendingOp | None) -> tuple[list[str], dict[str, str]]:
    """Shared verified-arm expansion — ``(argv_extension, extra_env_extension)``.

    Returns ``([], {})`` for any unverified op: call sites gate on
    :func:`is_verified_arm` and skip extension entirely (the unverified
    path stays byte-identical; the helper returning empty is the belt to
    that suspenders). The note is ``<confirmed_source>:<run_id>`` — the
    operator's audit trail (a registration id + the arm id; secret-free by
    construction — research §6 "no secrets… safe to embed")."""
    if op is None or not is_verified_arm(op):
        return [], {}
    return (
        ["--f2-verified-closed"],
        {
            "ENSEMBLE_UPGRADE_LIVE": "1",
            "F2_VERIFIED_NOTE": f"{op.confirmed_source}:{op.run_id}",
        },
    )


# ── the Empress_Love attestation lane (2026-12-26, Part 3) ────────────────
#
# The 3-factor human ceremony is NOT the only honest way to arm a live
# promote: the operator-set ``Empress_Lovely_Care`` flag is a SECOND, attested
# lane — the script's own ``--operator-attested`` carrier (promote.sh:104-113)
# plus the SEPARATE, still-required ``ENSEMBLE_UPGRADE_LIVE=1`` factor
# (promote.sh:181).
#
# NEVER ``--f2-verified-closed`` on a nonce-less arm: that flag stamps
# ``f2_verified_closed:true`` into the journal (lib.sh:2708-2740), i.e. it
# would ASSERT that the F2 user-origin forge lane is verified CLOSED — a
# fabrication (promote.sh:46-52 "NEVER fabricate"). The attested lane
# stamps ``operator_attested:true`` + ``f2_verified_closed:false`` + a
# provenance block instead.
#
# The frozen verified-arm helpers stay BYTE-IDENTICAL (their truth-table
# and name-freeze pins are green) — the Empress basis rides its OWN
# predicate + its OWN extras helper below.


# The set of authorization_basis values that count as an Empress-basis
# arm. NEW rows are written as "empress_lovely_care" (the renamed value);
# "empress_love" is the HISTORICAL value carried by persisted PendingOp rows
# written before the rename. PendingOp rows cannot be rewritten (no DB /
# journal writes), so dropping the old value would leave historical pending
# ops UNRECOGNISED — a receipt-truthfulness bug. This is the ONE ruled
# asymmetry of the rename: WRITE new, READ both.
EMPRESS_AUTHORIZATION_BASES = ("empress_lovely_care", "empress_love")


def is_empress_arm(op: PendingOp | None) -> bool:
    """The Empress-basis arm predicate (the sibling of ``is_verified_arm``).

    True ONLY for a live promote whose authorization basis is the
    operator-set ``Empress_Lovely_Care`` flag: the basis field says so, the
    confirmed source says so, and the arm is a live promote. BOTH the new
    (``empress_lovely_care``) and the historical (``empress_love``) basis
    values are accepted — see :data:`EMPRESS_AUTHORIZATION_BASES`.

    The predicate deliberately does NOT read ``confirmed_by_human`` or
    ``nonce_consumed``: the Empress arm is NOT a human confirmation and
    consumes NO nonce, so those fields are false by construction — a
    record that claims otherwise is still an Empress arm (the executor's
    decision is driven by the BASIS, not by the lie).
    """
    return (
        op is not None
        and op.kind == "promote"
        and op.env == "live"
        and op.authorization_basis in EMPRESS_AUTHORIZATION_BASES
        and bool(op.confirmed_source)
        and any(
            op.confirmed_source.startswith(f"{basis}:")
            for basis in EMPRESS_AUTHORIZATION_BASES
        )
    )


def _attested_arm_extras(op: PendingOp | None) -> tuple[list[str], dict[str, str]]:
    """The Empress-basis expansion — ``(argv_extension, extra_env_extension)``.

    Returns ``([], {})`` for any op that is not an Empress arm (the belt
    to the suspenders: the call sites gate on :func:`is_empress_arm`).

    For an Empress arm: ``(["--operator-attested"], {"ENSEMBLE_UPGRADE_LIVE":
    "1"})`` — the script's EXISTING honest carrier plus the separate,
    still-required live factor. There is NO F2 note and NO f2-closure
    attestation here: the operator-attested lane does not read the F2 note,
    and the f2 flag would fabricate a ``f2_verified_closed:true`` stamp.

    (The f2 flag literal is deliberately ABSENT from this function's source
    — the source-level pin that proves the Empress path never names it.)

    ``ENSEMBLE_UPGRADE_LIVE`` rides the per-call-site explicit-extra merge
    (``executor_env``) and is NEVER ambient-visible: the executor's
    allowlist is not widened.
    """
    if op is None or not is_empress_arm(op):
        return [], {}
    return (
        ["--operator-attested"],
        {
            "ENSEMBLE_UPGRADE_LIVE": "1",
        },
    )


# ── Nonce store (D-FA3.3 — pending_actions keyed by run_id) ─────────────────


@dataclass
class PendingAction:
    """A live-confirmation nonce record (D-FA3.3). Disk-persisted in the
    journal (survives MessageQueue wipe + daemon death — R-SR10)."""

    run_id: str
    nonce: str
    kind: str                    # "upgrade"
    env: str
    target: str | None
    issued_at: str = field(default_factory=now_iso)
    ttl_expires_at: str = field(default_factory=lambda: iso_plus(now_iso(), NONCE_TTL_S))
    issued_to_instance: str = ""
    consumed_at: str | None = None
    consumed_by_message_id: str | None = None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: Any) -> PendingAction | None:
        if not isinstance(data, dict) or not data.get("nonce"):
            return None
        kwargs = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        try:
            return cls(**kwargs)
        except TypeError:
            return None


def _gc_pending_actions(
    data: dict[str, Any], keep_run_id: str | None = None
) -> dict[str, Any]:
    """Opportunistic GC of ``pending_actions`` (review nit #9): drop entries
    that are consumed or past TTL; keep everything unconsumed+unexpired
    (mintable). ``keep_run_id`` exempts one entry — consume_pending_action
    passes the just-consumed record so a nonce replay still gets the
    accurate ``nonce-already-used`` refusal (it is pruned on the NEXT
    pending_actions write instead).

    Pure in-memory dict pruning (``parse_iso_utc`` swallows garbage, all
    shapes are isinstance-guarded) — it CANNOT raise, so it can never fail
    the parent journal write. An unparseable/absent ttl_expires_at is KEPT:
    GC only deletes what it can prove is dead (an expired TTL is provable;
    an unparseable one is not — deleting is the destructive direction).
    """
    actions = data.get("pending_actions")
    if not isinstance(actions, dict) or not actions:
        return data
    now = datetime.now(tz=timezone.utc)
    kept: dict[str, Any] = {}
    for run_id, entry in actions.items():
        if run_id == keep_run_id or not isinstance(entry, dict):
            kept[run_id] = entry  # exempt / unknown shape — do not judge it
            continue
        if entry.get("consumed_at"):
            continue  # consumed → single-use spent; audit lives in history
        ttl = parse_iso_utc(entry.get("ttl_expires_at"))
        if ttl is not None and now > ttl:
            continue  # past TTL → un-mintable
        kept[run_id] = entry
    data["pending_actions"] = kept
    return data


def gc_pending_actions(install_dir: Path, keep_run_id: str | None = None) -> int:
    """Public GC entry (v0.15.3 P1 Item 4) — the scheduled-sweep face of
    :func:`_gc_pending_actions`.

    Read-modify-write: prunes consumed / past-TTL entries exactly like the
    write-triggered pruner, and returns the pruned count (0 → nothing
    pruned and NO journal write — the sweep ticks every ~90s and must not
    churn the journal: READ-FIRST discipline, same as reconcile).
    ``keep_run_id`` is the operator/in-progress exemption (the background
    sweep passes ``None`` — TTL + consumed-state logic IS the safety).
    Raises ``JournalTorn`` on a torn journal (callers in the sweep wrap
    everything; the never-raises contract lives there, not here)."""
    data = journal_read(install_dir)
    actions = data.get("pending_actions")
    if not isinstance(actions, dict) or not actions:
        return 0
    before = len(actions)
    _gc_pending_actions(data, keep_run_id=keep_run_id)
    kept = data.get("pending_actions")
    pruned = before - (len(kept) if isinstance(kept, dict) else 0)
    if pruned > 0:
        journal_write(install_dir, data)
    return pruned


def store_pending_action(install_dir: Path, action: PendingAction) -> None:
    data = ensure_extensions(install_dir)
    actions = data.get("pending_actions")
    if not isinstance(actions, dict):
        actions = {}
    actions[action.run_id] = action.to_json()
    data["pending_actions"] = actions
    _gc_pending_actions(data)  # opportunistic — cannot fail this write
    journal_write(install_dir, data)


def find_pending_action_by_nonce(install_dir: Path, nonce: str | None) -> PendingAction | None:
    """Locate a pending action by normalized nonce echo. Prefers an
    UNCONSUMED match; falls back to the consumed one (the caller then
    refuses ``nonce-already-used`` — single-use enforcement)."""
    needle = nonce_normalize(nonce)
    if not needle:
        return None
    try:
        data = journal_read(install_dir)
    except JournalTorn:
        return None
    actions = data.get("pending_actions")
    if not isinstance(actions, dict):
        return None
    matches = [
        PendingAction.from_json(v)
        for v in actions.values()
        if isinstance(v, dict) and nonce_normalize(str(v.get("nonce", ""))) == needle
    ]
    unconsumed = [m for m in matches if m and m.consumed_at is None]
    return unconsumed[0] if unconsumed else (matches[0] if matches else None)


def consume_pending_action(
    install_dir: Path, action: PendingAction, message_id: str | None
) -> None:
    """Mark consumed (single-use) + journal the audit event (D-FA3.3 — the
    audit trail survives the MessageQueue wipe)."""
    data = ensure_extensions(install_dir)
    actions = data.get("pending_actions")
    if isinstance(actions, dict) and action.run_id in actions:
        actions[action.run_id]["consumed_at"] = now_iso()
        actions[action.run_id]["consumed_by_message_id"] = message_id
        data["pending_actions"] = actions
        # GC with the just-consumed entry exempt (kept for nonce-already-
        # used on replay; pruned by a later pending_actions write).
        _gc_pending_actions(data, keep_run_id=action.run_id)
        journal_write(install_dir, data)
    journal_history_append(
        install_dir,
        "nonce_consumed",
        f"nonce for run_id={action.run_id} consumed by message "
        f"{message_id or '?'} (kind={action.kind} env={action.env} target={action.target})",
    )


# ── Lazy pending_op reconciliation (crash-tolerant closure) ─────────────────
#
# promote.sh does not know about pending_op — the tool-armed promote record
# is closed lazily when terminal evidence exists (the adopt-at-preflight
# pattern, promote.sh's own ``adopt_stale_txn``). kind=restart pending-ops
# are NEVER cleared here while their in_flight txn is open — the daemon
# boot sweep owns restart-kind convergence (D-FA4.3; P2.3 wires the boot
# sweep).

# Promote-reconcile terminal event set. Cause ① (upgrade-resilience,
# 2026-10-07): a tool-armed promote whose tool-side precondition was
# refused (``refusal`` event from ``upgrade_tools._refusal`` →
# ``_journal_refusal_event`` at ``upgrade_tools.py:1268``) and whose
# executor child exited cleanly (78) before mutating anything
# (``executor_exit`` event from the reaper at
# ``upgrade_journal_sweep.py:1776``) was a TERMINAL outcome — the
# pipeline is done, no txn will ever be opened — but the reconcile
# sweep fell through the no-terminal-event branch and labelled the
# closure "executor died pre-open", a mislabel. Both events are
# pure observability (no state mutation, no flip), so classifying
# them as terminal here is the same shape as ``commit``/``rollback``/
# ``halt``/``quarantine`` (also no-flip observability with no live
# evidence to clear); the pipeline clearly is over.
#
# Membership: ``commit``, ``rollback``, ``halt``, ``sweep_rollback``,
# ``sweep``, ``quarantine`` (the original 6 — promote-side terminal
# outcomes, pipeline-flips-applied) plus ``refusal`` (tool lane
# pre-mutation refusal — daemon-side journal write at
# ``upgrade_tools.py:1268``; live refusals journal via shell
# ``_refuse``, daemon-side carve-out at :1259-1258) and
# ``executor_exit`` (reaper's journal write at
# ``upgrade_journal_sweep.py:1776``; the paired pre-mutation exit
# that completes the cause ① picture), plus
# ``boot_sweep_commit_and_continue`` (boot sweep at
# ``launcher.sh:925-1042`` — a verified-flip txn closed-and-continued
# during boot; same shape as ``commit``: no live evidence, no in_flight,
# pipeline is over — dev2 d9d07bf0c).
#
# Informational kinds (deliberately NOT in this tuple):
# ``intent_flip`` (promote.sh:241-270 — flip-intent recorded, no
# closure yet) and ``subprocess_wait_timeout`` (lib.sh sites — bounded
# wait elapsed, no closure yet) are observability markers; they do
# NOT close a pending_op. They ARE label-rendered as known kinds in
# ``upgrade_tools._OUTCOME_LABELS`` so the consumer degrades them with
# a human string instead of "unknown-kind".
_TERMINAL_EVENTS: tuple[str, ...] = (
    "commit",
    "rollback",
    "halt",
    "sweep_rollback",
    "sweep",
    "quarantine",
    "refusal",
    "executor_exit",
    "boot_sweep_commit_and_continue",
    # promote-handback-halt Phase 2 (T12 / OQ-C-9 (a)): the serving-green
    # commit-close is TERMINAL for the PROMOTE reconcile — it closes a
    # pending_op exactly like ``commit`` (the txn is closed; the pipeline
    # is over; no live evidence, no in_flight). The precedent is
    # ``boot_sweep_commit_and_continue`` (the boot sweep's own
    # commit-close) — the SAME shape. NOT terminal:
    # ``sweep_deferred`` (a HOLD — it closes nothing; a deferral must
    # never close a pending_op) and ``quarantine_cleared_serving_green``
    # (an annotation on an already-terminal outcome).
    "serving_green_commit",
    # promote-rollback-accounting (2026-12-25): the ROLLBACK VEHICLE's
    # FORWARD flip. ``scripts/upgrade/rollback.sh`` journals a ``promote``
    # history row when it flips forward through that vehicle (a short
    # re-gate — NO soak, NO nonce; it is NOT the ``commit`` ceremony).
    # It is a TERMINAL outcome of a promote pipeline run exactly like
    # ``commit``: it closes a pending promote op (the
    # ``reconcile_pending_op`` terminal-evidence branch) and it fires a
    # promote-kind wake by the SAME run-id-blind rule ``commit`` already
    # follows (the wake reader is TS-scoped and run-id-blind — the
    # promote-lane terminal history rows carry no ``run_id`` field at
    # all). NOT the ``commit`` ceremony: no soak, no nonce, no F2
    # attestation — the vehicle's own short re-gate is the evidence.
    # NOT terminal: ``promote-start`` (promote.sh:380 — the flip-INTENT
    # marker; it closes nothing, exactly like ``intent_flip``).
    "promote",
)


# ── Wake terminal event-set + wake-owned reader (Phase 2 T13, ADR-042) ─────────
#
# The PROMOTE-only reconcile (``reconcile_pending_op``) depends on
# ``_TERMINAL_EVENTS`` (a restart event MUST NEVER close a promote
# pending_op — the intent-driven pipeline says so). The wake sweep's
# terminal reader, by contrast, MUST fire for intentional restarts
# (``restart.sh:262`` journals ``"restart"``); without ``"restart"``
# in the predicate the dominant wake case would never fire. Refusal
# and executor_exit DO flow into the wake set too (via the tuple
# concat) — a wake armed for an op that is then closed by a clean
# pre-mutation refusal+executor_exit pair is correctly notified
# (cause ① consistency).
#
# Architecture delta #1: SIBLING constant — NOT a mutation of the
# shared 8-member set. The reconcile's semantics at
# ``upgrade_journal.py:1571-1652`` (function ``reconcile_pending_op``)
# depend on the tuple; mutating it would silently change PROMOTE
# reconcile behavior. Phase 3 T4.8 (mutation guard) pins BOTH
# directions: ``"restart" in WAKE_TERMINAL_EVENTS`` AND
# ``"restart" not in _TERMINAL_EVENTS`` with the set intact (length
# pinned at the T4.8 site).
#
# Ride-along #2 (approve): single home — the constant is lifted into
# ``upgrade_journal.py`` (the journal-protocol home). The old
# ``upgrade_tools.py`` alias ``_TERMINAL_OUTCOME_EVENTS = _TERMINAL_EVENTS
# + ("restart",)`` is a DIFFERENT surface (status-view terminal
# vocabulary, P1 Item 5 — NOT the wake sweep's). Both surfaces derive
# from ``_TERMINAL_EVENTS`` by tuple concat; the wake constant is the
# authoritative one for the wake sweep.
#
# agent-restart (F-2 / C-3 / A-3, §3.3): the restart lane's OWN terminal
# events live in a NEW concatenated constant — ``_TERMINAL_EVENTS`` is
# NEVER mutated (the C-3 trap: adding these names there would let
# restart events close PROMOTE ops via ``reconcile_pending_op``).
# A-3 membership decision (build-start, recommended form adopted): the
# three terminal restart events — ``restart_gate`` (the health-gate
# classification/detail record written ALONGSIDE the existing terminal
# in both directions), ``restart_abandoned`` (boot-lane stale-arm
# closure), ``stop_forced_kill`` (NEW event written at the stop script's
# TERM→KILL escalation) — join the WAKE superset; ``live-restart-refused``
# does NOT (it is the restart.sh guard-trip journal event riding
# ``executor_exit`` for terminal classification — no terminal-set
# membership of its own). N6 asymmetry accepted: restart-kind wakes
# match the full superset (conservative direction only) while
# promote-kind wakes match only ``_TERMINAL_EVENTS + ("restart",)`` —
# see the kind-aware reader below.
RESTART_TERMINAL_EVENTS: tuple[str, ...] = (
    "restart_gate",
    "restart_abandoned",
    "stop_forced_kill",
)
# The promote-kind wake reader's event set, NAMED (hygiene fold): the
# kind-aware reader (``wake_terminal_event_after(kind=...)``) matches
# promote-kind wakes against exactly this tuple; the restart-kind full
# superset derives from it.
#
# promote-handback-halt Phase 2 (AM-P2-8, P-21) — the WAKE-EXCLUSION
# construction. ``serving_green_commit`` IS terminal for the PROMOTE
# reconcile (it closes a pending_op exactly like ``commit``) but it is
# EXCLUDED from the WAKE set by EXPLICIT construction. Why: the wake
# reader (``wake_terminal_event_after``) is TS-scoped and RUN-ID-BLIND —
# it matches any terminal-class event at/after the wake's ``armed_at``.
# A commit-close belonging to an UNRELATED txn would therefore complete
# a pending promote-wake that never actually finished (the instance
# resumes on a stranger's outcome; the genuine completion never
# delivers). AM-P2-8 named two admissible closures: (a) the closer's
# rows carry a run_id AND the promote-lane wake reader gains a
# run_id-scoped tie-break, or (b) the event is EXCLUDED from the wake
# set by explicit pinned construction. (a) is NOT constructible on the
# promote lane: promote-lane terminal history events carry NO ``run_id``
# FIELD (only the RESTART lane embeds one in its detail prose — see
# ``wake_terminal_event_after``'s docstring), so a reader-side tie-break
# has nothing to match on. (b) is the constructible closure and is
# therefore ADOPTED. The closer's rows DO carry the txn identity in
# their detail (``run_id <id>``) for forensic correlation — the
# exclusion is a DELIVERY decision, not an erasure of the evidence.
SERVING_GREEN_COMMIT_EVENT: str = "serving_green_commit"
"""The serving-green commit-close event name (single home — the closer,
the launcher and the shell writers all use this literal)."""

WAKE_EXCLUDED_EVENTS: tuple[str, ...] = (SERVING_GREEN_COMMIT_EVENT,)
"""Terminal-for-reconcile events EXCLUDED from the WAKE set (P-21).

Explicitly listed (never derived implicitly) so a reviewer can see the
exclusion instead of inferring it from a comprehension."""

PROMOTE_WAKE_TERMINAL_EVENTS: tuple[str, ...] = tuple(
    e for e in _TERMINAL_EVENTS if e not in WAKE_EXCLUDED_EVENTS
) + ("restart",)

WAKE_TERMINAL_EVENTS: tuple[str, ...] = (
    PROMOTE_WAKE_TERMINAL_EVENTS + RESTART_TERMINAL_EVENTS
)


def wake_terminal_event_after(
    journal: dict[str, Any], armed_at: str, kind: str = "promote"
) -> str | None:
    """Wake-owned terminal reader (Phase 2 T13, ADR-042 addendum r4 fold
    C1/r5 fold N2; agent-restart N3 — KIND-AWARE). Mirrors
    ``_terminal_event_after`` exactly: TS-scope (``entry.ts >= armed_at``)
    + event-class membership, NOTHING MORE — the reader has NO ``run_id``
    knowledge.

    Kind scoping (agent-restart §3.3 N3 — BOTH sweep call sites updated
    atomically: the deliver pass and the grace pass):

    * ``kind == "restart"`` → full superset ``WAKE_TERMINAL_EVENTS``
      (= ``_TERMINAL_EVENTS + ("restart",) + RESTART_TERMINAL_EVENTS``;
      N6 asymmetry, conservative direction only).
    * every other kind (promote, legacy records without a kind) →
      ``_TERMINAL_EVENTS + ("restart",)`` — a ``stop_forced_kill`` /
      ``restart_gate`` / ``restart_abandoned`` event must NEVER complete
      a promote wake (T0(b′): promote wake NOT completed by
      ``stop_forced_kill``).

    Returns the LATEST matching event name (or ``None``). The journal's
    history entries are FLAT ``{"ts": <iso>, "event": <name>, "detail":
    <prose>}`` records (``upgrade_journal.py:326`` and ``lib.sh:663,666``)
    — NO ``run_id`` field on history entries; promote-lane terminal
    events carry NO ``run_id`` at all (``promote.sh:366``;
    ``rollback.sh:203,209,211``); only the RESTART lane embeds a
    ``run_id=<id>`` substring inside the ``detail`` PROSE
    (``restart.sh:252,262``), used as an OPTIONAL tie-breaker on the
    RESTART lane only (applied caller-side in
    ``UpgradeJournalSweepService._resolve_wake_targets``, NOT here).

    The RESTART-lane tie-break NEVER blocks base event-class matching
    (r5 fold N3): a restart terminal whose detail prose mismatches (or
    omits) the run_id still fires the wake — the tie-break only
    disambiguates when MULTIPLE same-class candidates exist in scope.

    ``JournalTorn`` or malformed history → ``None`` (best-effort; the
    sweep's caller logs and continues).
    """
    events: tuple[str, ...]
    if kind == "restart":
        events = WAKE_TERMINAL_EVENTS
    else:
        events = PROMOTE_WAKE_TERMINAL_EVENTS
    return latest_matching_event(
        journal,
        run_id="<wake-reader-lane-agnostic>",  # accepted, NOT used
        armed_at=armed_at,
        events=events,
    )


def _terminal_event_after(journal: dict[str, Any], armed_at: str) -> tuple[str, dict[str, Any]] | None:
    armed = parse_iso_utc(armed_at)
    history = journal.get("history")
    if not isinstance(history, list) or armed is None:
        return None
    found: tuple[str, dict[str, Any]] | None = None
    for entry in history:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("event", "")) in _TERMINAL_EVENTS:
            ts = parse_iso_utc(entry.get("ts"))
            if ts is not None and ts >= armed:
                found = (str(entry["event"]), entry)
    return found  # newest terminal event at/after armed_at


def reconcile_pending_op(install_dir: Path) -> str | None:
    """Close a tool-armed promote pending_op when its evidence is terminal.
    Returns a one-line note when a closure happened (callers surface it),
    ``None`` otherwise. Never raises; a torn journal leaves everything
    untouched. Restart-kind ops are never touched (see note above).

    READ-FIRST discipline: no field is added and no byte is written unless
    a closure actually happens — dry-run preflights call this and must
    leave the journal byte-identical when nothing is pending."""
    try:
        data = journal_read(install_dir)
    except (JournalTorn, OSError):
        return None
    op = PendingOp.from_json(data.get("pending_op"))
    if op is None or op.kind == "restart":
        return None
    in_flight = data.get("in_flight")
    if isinstance(in_flight, dict):
        return None  # promote.sh's txn is live — the op tracks a real run
    terminal = _terminal_event_after(data, op.armed_at)
    if terminal is not None:
        event, entry = terminal
        # "Never raises" contract: the 3-call closure below is best-effort
        # (NIT-F, P2.3 B3.5: was "3-write" — ensure_extensions writes only
        # when a field is missing, so the steady-state closure performs 2
        # writes, not 3; a failed write is logged and left as-is — the
        # pending_op survives for the boot sweep / operator; this is a
        # janitor, never a gate).
        try:
            ensure_extensions(install_dir)
            clear_pending_op(install_dir, clear_restart_marker=False)
            journal_history_append(
                install_dir,
                "sweep",
                f"pending_op run_id={op.run_id} closed by reconcile: terminal event "
                f"'{event}' at {entry.get('ts', '?')} ({str(entry.get('detail', ''))[:120]})",
            )
        except (JournalTorn, OSError) as exc:
            logger.warning(
                "upgrade_journal: reconcile terminal-closure write FAILED "
                "(pending_op left as-is): %s",
                exc,
            )
            return None
        return (
            f"pending_op run_id={op.run_id} closed — terminal event "
            f"'{event}' at {entry.get('ts', '?')}"
        )
    # No txn, no terminal event: this is the GENUINE died-pre-open
    # case (the executor child produced no journal evidence at all —
    # no ``refusal``, no ``executor_exit``, no commit/rollback/etc).
    # Cause ① (upgrade-resilience 2026-10-07): a clean pre-mutation
    # exit-78 was previously mislabelled this way because ``refusal``
    # and ``executor_exit`` were not in ``_TERMINAL_EVENTS``; that
    # path now closes via the terminal branch above. What remains
    # here is a true orphan — the only way a tool-armed op reaches
    # this branch is if the daemon died between the tool's arm write
    # and the executor's first journal write (the reaper or the tool
    # never got to journal anything). Close as expired.
    expires = parse_iso_utc(op.expires_at)
    if expires is not None and datetime.now(tz=timezone.utc) > expires + timedelta(
        seconds=RECONCILE_GRACE_S
    ):
        try:  # same never-raises contract as the terminal closure above
            ensure_extensions(install_dir)
            clear_pending_op(install_dir, clear_restart_marker=False)
            journal_history_append(
                install_dir,
                "sweep",
                f"pending_op run_id={op.run_id} cleared by reconcile: no in_flight, no "
                f"terminal event, past expires_at {op.expires_at}+grace (genuine orphan: "
                f"executor produced zero journal evidence — neither refusal nor executor_exit)",
            )
        except (JournalTorn, OSError) as exc:
            logger.warning(
                "upgrade_journal: reconcile expiry-closure write FAILED "
                "(pending_op left as-is): %s",
                exc,
            )
            return None
        return f"pending_op run_id={op.run_id} cleared (expired, no executor evidence)"
    return None


def close_stale_restart_arm(install_dir: Path) -> str | None:
    """Boot-lane stale restart-arm closure (agent-restart §3.3 N5 + rev-5).

    An abandoned restart arm NEVER expires on its own — without this
    closure it wedges ``pipeline-busy`` indefinitely (and, since the arm
    holds ``rollback.lock.d``, wedges the PROMOTE pipeline too until a
    daemon restart). Called ONCE from the api lifespan boot reconcile
    (BEFORE the wake boot sweep, so the wake-abandonment notify rides the
    same boot pass — the ``restart_abandoned`` event is a WAKE-superset
    member for restart-kind wakes).

    Covers BOTH variants:
      (a) ``pending_op.kind == "restart"`` with NO ``in_flight``;
      (b) ``pending_op.kind == "restart"`` with ``in_flight`` still set
          AND no live executor (``owner_pid`` dead or 0 / owner_kind
          ``tool-arm`` — the executor never fired).

    Actions (one convergence): journal a ``restart_abandoned`` event
    (RESTART_TERMINAL_EVENTS member), clear ``pending_op`` +
    ``pending_restart`` (+ ``in_flight`` when set), AND FREE the arm's
    journal lock via the run_id-matched release — without the lock
    release a killed arm keeps the promote pipeline wedged. NEVER
    auto-executes a stale arm (F-3 invariant: daemon death between arm
    and drain ⇒ abandoned, never execution).

    Skip conditions (leave everything untouched): op is not
    restart-kind; the executor pid is ALIVE (``os.kill(pid, 0)`` OK —
    the run is genuinely in flight; periodic-tick skip preserved);
    journal torn. Returns a one-line note when a closure happened,
    ``None`` otherwise. Never raises.
    """
    try:
        data = journal_read(install_dir)
    except (JournalTorn, OSError) as exc:
        logger.warning(
            "upgrade_journal: close_stale_restart_arm journal read "
            "FAILED (leaving any stale arm untouched): %s",
            exc,
        )
        return None
    op = PendingOp.from_json(data.get("pending_op"))
    if op is None or op.kind != "restart":
        return None
    # Live-executor skip: pid alive ⇒ the run is in flight — boot pass
    # must not race a surviving executor (unit outlives daemon death).
    # NOTE: os.kill(pid, 0) raises EPERM (not ESRCH) when the pid EXISTS
    # but belongs to another uid — EPERM is therefore ALIVE evidence.
    if op.owner_pid and op.owner_pid > 0:
        try:
            os.kill(op.owner_pid, 0)
            logger.info(
                "upgrade_journal: close_stale_restart_arm skipped — "
                "executor pid=%s still alive for run_id=%s",
                op.owner_pid, op.run_id,
            )
            return None
        except PermissionError:
            # Exists but not probeable — treat as ALIVE (conservative).
            logger.info(
                "upgrade_journal: close_stale_restart_arm skipped — "
                "executor pid=%s not probeable (EPERM = alive) for "
                "run_id=%s",
                op.owner_pid, op.run_id,
            )
            return None
        except OSError:
            pass  # ESRCH — dead; fall through to closure
    in_flight = data.get("in_flight")
    variant = "b (in_flight set)" if isinstance(in_flight, dict) else "a (no in_flight)"
    try:
        ensure_extensions(install_dir)
        if isinstance(in_flight, dict):
            journal_update_field(install_dir, "in_flight", None)
        clear_pending_op(install_dir)
        journal_history_append(
            install_dir,
            "restart_abandoned",
            f"stale restart arm run_id={op.run_id} closed at boot "
            f"(variant {variant}; executor never observed — daemon died "
            f"between arm and drain; NEVER auto-executed; pipeline + "
            f"lock freed for the next arm)",
        )
    except (JournalTorn, OSError, KeyError) as exc:
        logger.warning(
            "upgrade_journal: close_stale_restart_arm closure write "
            "FAILED (arm left as-is — operator inspects %s): %s",
            journal_path(install_dir),
            exc,
        )
        return None
    # rev-5 lock release — run_id-matched; a mismatched/absent lock is a
    # logged no-op (never free another run's lock).
    try:
        lock_release_run_id(install_dir, op.run_id)
    except OSError as exc:  # narrowed (hygiene fold): the release path is
        # file I/O only (read run_id + rmtree ignore_errors) — OSError is
        # the real failure class; anything else SHOULD surface loudly.

        logger.warning(
            "upgrade_journal: close_stale_restart_arm lock release "
            "FAILED for run_id=%s: %s",
            op.run_id, exc,
        )
    return (
        f"stale restart arm run_id={op.run_id} closed at boot "
        f"(variant {variant}); lock freed"
    )


# ── D3-E1/E2 (self-service-promote Wave 5, §2.4): the executor-exit
# classifier — the reaper classifies via the UNIT, never the client pid ──────
#
# THE ASYMMETRY (design §1.5): the tool-lane executor is a systemd-run
# transient SERVICE (a system.slice sibling that survives the daemon unit's
# teardown by construction), while the ``--wait`` CLIENT is a cgroup child
# of ensemble-main that dies WITH it. The journal's in_flight.owner_pid is
# the PAYLOAD's shell; the reaper watches the CLIENT pid ⇒ a unit teardown
# journals a false ``executor_exit`` (128+SIGTERM) for a LIVE ceremony.
#
# THE INVARIANT (§2.4, load-bearing): ``executor_exit`` may only be emitted
# from (a) a payload-observed terminal state, (b) the legacy no-unit path,
# or (c) the NOT-FOUND fallback when the client's OWN exit was OBSERVED
# (rc >= 0) and the unit was GC'd with no heartbeat/terminal-row evidence
# (incident r-20261213-080911-41ac: the reaper observed rc=78 but discarded
# it, the ``--collect`` GC left the unit not-found, and the arm wedged until
# a boot closure). A client death with NO observed code (None / -1) can
# NEVER produce it. A probe failure is NEVER evidence of death — it
# classifies as outcome-unobserved.

EXECUTOR_CLIENT_EXIT_EVENT: str = "executor_client_exit"
"""D3-E1: the client died while the ceremony (the transient unit) is ALIVE.
NON-TERMINAL (deliberately not in ``_TERMINAL_EVENTS``): it closes nothing —
the op stays pending and the reaper re-arms (keeps observing)."""

EXECUTOR_LIVENESS_UNVERIFIABLE_EVENT: str = "executor_liveness_unverifiable"
"""D3-E2: the halt-for-human token when liveness is AMBIGUOUS (unit gone +
stale heartbeat + no terminal ceremony row + the client's own exit code was
never observed — ``None`` or < 0). NON-TERMINAL (deliberately not
in ``_TERMINAL_EVENTS``): a ``halt`` row would let ``reconcile_pending_op``
close the arm — the design forbids that (arm NOT closed, lock NOT released;
a human dispositions). Bounded by the unit's RuntimeMaxSec (~1320s)."""

# The unit-state probe budget (same class as SYSTEMCTL_PROBE_BUDGET_S on
# the shell side; the reaper runs post-exit, never on a ceremony's clock).
EXECUTOR_UNIT_PROBE_TIMEOUT_S = 5.0


def executor_unit_state_probe(
    unit: str,
    bus_kind: str,
    *,
    env: dict[str, str] | None = None,
    timeout_s: float = EXECUTOR_UNIT_PROBE_TIMEOUT_S,
) -> tuple[dict[str, str] | None, str]:
    """Bounded ``systemctl [--user] show <unit>`` liveness probe.

    Reads exactly the properties the classifier table needs (§2.4 E1/E2):
    ``LoadState`` (distinguishes a GC'd/unloaded unit — ``not-found`` —
    from a LOADED terminal unit; ``ActiveState`` alone CANNOT: a GC'd
    transient answers ``inactive`` too), ``ActiveState``, ``SubState``,
    ``Result`` and ``ExecMainStatus`` (the PAYLOAD's own exit status — the
    thing ``executor_exit`` must carry instead of the client's 143).

    Returns ``(props, "")`` on a clean read — ``props`` maps property
    names to string values. Returns ``(None, reason)`` when the probe
    could not produce a trustworthy observation (nonzero rc, timeout,
    OSError) — the caller MUST treat that as outcome-UNOBSERVED, never as
    evidence of death (RC8: on any read failure the classifier degrades
    to outcome-unobserved — never a death verdict).
    """
    argv = _st.systemctl_argv(
        bus_kind,
        "show", unit,
        "-p", "LoadState", "-p", "ActiveState", "-p", "SubState",
        "-p", "Result", "-p", "ExecMainStatus",
    )
    # User-bus discovery (2026-12-19): the daemon inherits no login session,
    # so a bare ``systemctl --user`` from the reaper cannot find the bus.
    # Fill the two non-secret discovery vars when the caller did not supply
    # an env (the system bus keeps the historical ``os.environ`` inherit).
    probe_env = env
    if probe_env is None:
        probe_env = _st.client_env(bus_kind) or os.environ
    try:
        r = subprocess.run(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_s,
            env=probe_env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, f"probe timeout after {timeout_s}s"
    except OSError as exc:
        return None, f"{type(exc).__name__}: {exc}"
    if r.returncode != 0:
        tail = (r.stderr or b"").decode("utf-8", errors="replace")[-160:]
        return None, f"systemctl show rc={r.returncode}: {tail.strip()}"
    props: dict[str, str] = {}
    for line in r.stdout.decode("utf-8", errors="replace").splitlines():
        key, sep, val = line.partition("=")
        if sep:
            props[key.strip()] = val.strip()
    if not props.get("ActiveState"):
        return None, "probe returned no ActiveState (unparseable output)"
    return props, ""


_EXIT_CODE_IN_DETAIL_RE = re.compile(r"\b(?:rc|exit_code)=(-?\d+)\b")


def _exit_code_from_detail(detail: Any) -> int | None:
    """Best-effort rc extraction from a history row's FLAT detail prose.

    D3 (incident r-20261213-080911-41ac review): a ``dead_terminal_row``
    classification cites a TERMINAL ceremony row — and that row may be a
    shell-written ``executor_exit`` (JX contract: ``run_id=… stage=…
    rc=<int> source=restart_sh`` — the row's own ``rc=`` sits directly
    after ``stage=``) or a reaper row (``… exit_code=<n> …``). The
    daemon's own ``executor_exit`` row must carry the CITED rc instead of
    a hard-coded 0, so this returns the **first-in-text**
    ``rc=<n>``/``exit_code=<n>`` match (the alternation is not a priority
    order: whichever token appears first in the prose wins; the JX
    placement puts the row's own ``rc=`` ahead of any later prose).

    Pure and never raises: a missing/unparseable detail returns ``None``
    (the classifier then falls back to the observed client rc, then the
    caller's 0). Journals nothing.
    """
    if not isinstance(detail, str):
        return None
    try:
        m = _EXIT_CODE_IN_DETAIL_RE.search(detail)
        return int(m.group(1)) if m else None
    except (TypeError, ValueError):
        return None


class ExecutorExitClassification(NamedTuple):
    """One row of the §2.4 classifier table.

    ``kind`` is a CLOSED vocabulary:

    * ``legacy_no_unit``    — the arm predates E3 (no unit identity); the
      caller keeps the legacy waitpid-code behavior byte-identically.
    * ``client_exit_alive`` — the unit is active/activating (or the unit
      is gone but the journal heartbeat is FRESH): the client died, the
      ceremony is ALIVE ⇒ ``executor_client_exit``; op stays pending;
      the reaper re-arms (keeps observing, bounded).
    * ``unit_terminal``     — a LOADED unit in ``inactive|failed``:
      payload-observed terminal state ⇒ ``executor_exit`` carrying the
      unit's ``ExecMainStatus`` (NOT the client's code).
    * ``dead_terminal_row`` — the unit is gone, the heartbeat is stale,
      and a TERMINAL ceremony row exists in the journal: DEAD, and the
      row says how ⇒ ``executor_exit`` citing the row. ``exit_code`` is
      the cited row's own rc (first-in-text ``rc=<n>``/``exit_code=<n>``
      in its detail) — a shell row carrying ``rc=78`` propagates 78, not
      a hard-coded 0; when the cited row carries no rc (a gate-fail
      ``halt``), the OBSERVED client rc is the fallback (the executor's
      own rc vocabulary), and only when neither exists is it ``None``
      (the caller then journals 0).
    * ``observed_client_exit`` — the unit is gone (``--collect`` GC'd /
      not-found), the heartbeat is stale, no terminal row, BUT the
      CLIENT's exit was itself OBSERVED (a non-negative waitpid/
      waitstatus code was threaded in): the observed client code is the
      only terminal evidence left ⇒ ``executor_exit`` carrying the
      CLIENT-observed rc (marked client-observed / unit-gone — NOT a
      unit ``ExecMainStatus``; incident r-20261213-080911-41ac).
    * ``ambiguous``         — the unit is gone, the heartbeat is stale,
      no terminal row, and the client's code was NOT observed
      (``client_exit_code is None``, or < 0 — the ``ChildProcessError``
      leg): liveness is UNVERIFIABLE ⇒ the halt-for-human token
      ``executor_liveness_unverifiable``; arm NOT closed, lock NOT
      released.
    * ``unobserved``        — the probe itself failed: NEVER a death
      verdict; the caller retries (bounded) and lands on
      ``executor_liveness_unverifiable`` if observation never succeeds.
    """

    kind: str
    exit_code: int | None = None
    unit_detail: str = ""
    terminal_event: str | None = None
    note: str = ""


def classify_executor_exit(
    install_dir: Path,
    run_id: str,
    unit_name: str,
    unit_bus: str = "",
    *,
    probe_fn=None,
    client_exit_code: int | None = None,
) -> ExecutorExitClassification:
    """Classify an observed CLIENT exit via the UNIT + the journal's own
    truth (§2.4 E1/E2). Pure decision function — journals NOTHING (the
    reaper worker owns the writes). Never raises.

    ``probe_fn`` is a test seam defaulting to
    :func:`executor_unit_state_probe` (same injection pattern as
    ``_service_detect_fn``).

    ``client_exit_code`` is the CLIENT's decoded exit code (the reaper's
    waitpid/waitstatus value; ``128+N`` for a signal kill, ``-1`` on the
    ``ChildProcessError`` leg, ``None`` when nothing was observed). It is
    threaded in ONLY to break the not-found + stale-heartbeat + no-terminal-
    row tie: when the transient was ``--collect`` GC'd the unit's own
    ``ExecMainStatus`` is LOST, and a genuinely observed client code is the
    only terminal evidence left (incident r-20261213-080911-41ac — the
    discarded rc=78 wedged the restart arm until a boot closure). A
    ``None``/negative code preserves the historical ``ambiguous`` halt.
    The default ``None`` preserves every pre-existing caller's behaviour.
    """
    if not unit_name:
        return ExecutorExitClassification(
            kind="legacy_no_unit",
            note="arm predates D3-E3 — no unit identity recorded",
        )
    probe = probe_fn or executor_unit_state_probe
    props, err = probe(unit_name, unit_bus or "system")
    if props is None:
        # A probe failure is NEVER evidence of death (§2.4 invariant).
        return ExecutorExitClassification(
            kind="unobserved",
            unit_detail=f"unit={unit_name} probe FAILED: {err}",
            note="probe failure classifies outcome-unobserved (never death)",
        )
    load = props.get("LoadState", "")
    active = props.get("ActiveState", "")
    sub = props.get("SubState", "")
    detail = (
        f"unit={unit_name} LoadState={load} ActiveState={active} "
        f"SubState={sub} Result={props.get('Result', '')} "
        f"ExecMainStatus={props.get('ExecMainStatus', '')}"
    )
    if load != "loaded":
        # ── B2 (review cycle 1): NOT a trusted terminal read ──
        # Terminal classification is gated on ``LoadState == "loaded"``,
        # INDEPENDENT of ``Result``.  Measured on this host (2026-12-19):
        # a ``--collect`` unit whose payload exited **7** reads back
        # ``LoadState=not-found Result=success ExecMainStatus=0`` — the
        # manager FABRICATES a success for a GC'd unit.  Any shape that is
        # not LOADED therefore routes to JOURNAL-TRUTH (heartbeat freshness,
        # the terminal ceremony row, the OBSERVED client exit code) for
        # every shape and every bus — never a phantom ``unit_terminal``
        # success row for a failed executor.
        try:
            if journal_owner_heartbeat_fresh(install_dir):
                return ExecutorExitClassification(
                    kind="client_exit_alive",
                    unit_detail=f"{detail} (unit gone; heartbeat FRESH)",
                    note="journal heartbeat fresh ⇒ payload alive",
                )
        except Exception:  # noqa: BLE001 — never raise from classification
            pass
        try:
            data = journal_read(install_dir)
        except (JournalTorn, OSError):
            data = None
        terminal = None
        if isinstance(data, dict):
            op = PendingOp.from_json(data.get("pending_op"))
            armed_at = op.armed_at if op is not None else ""
            terminal = _terminal_event_after(data, armed_at) if armed_at else None
        if terminal is not None:
            # D3 (review): the cited terminal row may be a SHELL-written
            # ``executor_exit`` carrying the real rc (``rc=78``) — parse it
            # so the caller's own ``executor_exit`` row carries the rc
            # instead of a hard-coded 0. M3: a gate-fail ``halt`` row may
            # carry NO rc in its prose at all — the executor's own rc
            # vocabulary ({0,1,78,129,130,143}; restart.sh hardcodes 1 on
            # the stop-failure arm) means the OBSERVED client code is the
            # fallback (propagated faithfully, negatives included). Only
            # when neither exists does the caller's 0 apply.
            row_rc = _exit_code_from_detail(terminal[1].get("detail"))
            if row_rc is not None:
                cited_rc: int | None = row_rc
                rc_src = f"rc={row_rc} parsed from the cited row"
            elif client_exit_code is not None:
                cited_rc = client_exit_code
                rc_src = (
                    "cited row carries no rc — fell back to the OBSERVED "
                    f"client rc={client_exit_code}"
                )
            else:
                cited_rc = None
                rc_src = "no rc from the cited row and no observed client rc"
            return ExecutorExitClassification(
                kind="dead_terminal_row",
                exit_code=cited_rc,
                unit_detail=detail,
                terminal_event=terminal[0],
                note=f"unit gone, heartbeat stale, terminal row "
                f"'{terminal[0]}' says how the ceremony ended ({rc_src})",
            )
        if client_exit_code is not None and client_exit_code >= 0:
            # Incident r-20261213-080911-41ac (the outage amplifier): the
            # reaper OBSERVED the client's exit, but ``--collect`` GC'd the
            # transient so the unit's own ExecMainStatus is LOST. The
            # observed client code is the only terminal evidence left —
            # classify it as such (client-observed, NOT a unit
            # ExecMainStatus) so the caller journals an ``executor_exit``
            # row carrying the rc and closes the arm. A ``None`` (never
            # observed) or negative (ChildProcessError, -1) code stays
            # ``ambiguous`` — the genuinely-unobserved halt-for-human.
            return ExecutorExitClassification(
                kind="observed_client_exit",
                exit_code=client_exit_code,
                unit_detail=detail,
                note="unit gone (--collect GC'd / not-found), heartbeat "
                "stale, NO terminal ceremony row — the OBSERVED CLIENT "
                f"exit code ({client_exit_code}) is the terminal evidence "
                "(client-observed; NOT a unit ExecMainStatus)",
            )
        return ExecutorExitClassification(
            kind="ambiguous",
            unit_detail=detail,
            note="unit gone, heartbeat stale, NO terminal ceremony row — "
            "liveness unverifiable (halt-for-human; bounded by the unit's "
            "RuntimeMaxSec)",
        )
    if active in ("active", "activating", "reloading", "deactivating"):
        # Transitional/live states: the client died, the ceremony ALIVE.
        # (``deactivating`` is deliberately ALIVE-side: a unit in teardown
        # has not produced a terminal state yet — never a death verdict on
        # a transitional word.)
        return ExecutorExitClassification(
            kind="client_exit_alive",
            unit_detail=detail,
            note="client exited while the unit is live — ceremony ALIVE",
        )
    if active in ("inactive", "failed"):
        try:
            status = int(props.get("ExecMainStatus", "") or 0)
        except ValueError:
            status = 0
        return ExecutorExitClassification(
            kind="unit_terminal",
            exit_code=status,
            unit_detail=detail,
            note=f"payload-observed terminal state (Result="
            f"{props.get('Result', '')}) — executor_exit carries the "
            f"unit's ExecMainStatus, not the client's code",
        )
    return ExecutorExitClassification(
        kind="unobserved",
        unit_detail=detail,
        note=f"unexpected ActiveState={active!r} — outcome-unobserved",
    )


def close_restart_arm_executor_exit(
    install_dir: Path,
    run_id: str,
    exit_code: int,
    pid: int | None = None,
) -> str | None:
    """Live-lane restart-arm closure on an OBSERVED executor exit
    (incident 2026-10-31 — restart-arm livelock).

    The reaper journals ``executor_exit`` for BOTH exit legs (normal
    waitpid and ChildProcessError ``exit_code=-1``) but closes nothing:
    an arm whose executor died WITHOUT flipping (``in_flight.flipped``
    false — no mutation happened) keeps ``in_flight`` + ``pending_op``
    + the journal lock, and the lock's owner pid is the LIVE arming
    daemon — so ``lock_acquire``'s stale-break can never fire, every
    wake-sweep cycle hits the run's own open txn, and the pipeline
    wedges until a human restarts the daemon (boot recovery's
    ``close_stale_restart_arm`` being the only existing closer).

    This is that closer for the live lane: the executor exit was just
    OBSERVED (stronger evidence than the boot lane's pid-deadness
    probe — no live-executor skip is needed or possible here), so the
    SAME action set as ``close_stale_restart_arm`` runs: clear
    ``in_flight`` (when set), ``clear_pending_op``, journal a
    ``restart_abandoned`` event (a RESTART_TERMINAL_EVENTS member —
    the same vocabulary the boot lane uses), and
    ``lock_release_run_id``.

    Guards (leave everything untouched, return ``None``):
      * ``pending_op`` missing, not restart-kind, or its ``run_id`` ≠
        the observed exit's ``run_id``;
      * ``in_flight`` set with ``run_id`` ≠ the observed exit's (never
        close another run's txn);
      * ``in_flight`` set with ``flipped=true`` — a mutation happened;
        the halt-for-human semantics stay (boot/manual owns it).
    A torn journal is a logged no-op. Never raises. Returns a one-line
    note when a closure happened.
    """
    try:
        data = journal_read(install_dir)
    except (JournalTorn, OSError) as exc:
        logger.warning(
            "upgrade_journal: close_restart_arm_executor_exit journal "
            "read FAILED (leaving any open arm untouched): %s",
            exc,
        )
        return None
    op = PendingOp.from_json(data.get("pending_op"))
    if op is None or op.kind != "restart" or op.run_id != run_id:
        return None
    in_flight = data.get("in_flight")
    if isinstance(in_flight, dict):
        if in_flight.get("run_id") != run_id:
            return None
        if str(in_flight.get("flipped", "")).lower() == "true":
            logger.info(
                "upgrade_journal: close_restart_arm_executor_exit "
                "skipped — in_flight flipped=true for run_id=%s "
                "(mutation happened; halt-for-human stays)",
                run_id,
            )
            return None
        variant = "b (in_flight set)"
    else:
        variant = "a (no in_flight)"
    try:
        ensure_extensions(install_dir)
        if isinstance(in_flight, dict):
            journal_update_field(install_dir, "in_flight", None)
        clear_pending_op(install_dir)
        journal_history_append(
            install_dir,
            "restart_abandoned",
            f"stale restart arm run_id={run_id} closed after executor "
            f"exit observed (variant {variant}; executor pid={pid} "
            f"exit_code={exit_code}; in_flight flipped=false — no "
            f"mutation happened; NEVER auto-executed; pipeline + "
            f"lock freed for the next arm)",
        )
    except (JournalTorn, OSError, KeyError) as exc:
        logger.warning(
            "upgrade_journal: close_restart_arm_executor_exit closure "
            "write FAILED (arm left as-is — operator inspects %s): %s",
            journal_path(install_dir),
            exc,
        )
        return None
    # run_id-matched lock release — a mismatched/absent lock is a
    # logged no-op (never free another run's lock). SAFE here despite
    # the boot-lane-only note on ``lock_release_run_id``: the executor
    # exit was just observed, so no live executor holds this lock.
    try:
        lock_release_run_id(install_dir, run_id)
    except OSError as exc:
        logger.warning(
            "upgrade_journal: close_restart_arm_executor_exit lock "
            "release FAILED for run_id=%s: %s",
            run_id, exc,
        )
    return (
        f"stale restart arm run_id={run_id} closed after executor exit "
        f"observed (variant {variant}); lock freed"
    )


# ── Daemonized executor spawn (D-FA1.3 / D4 / T5) ───────────────────────────

# R-SR09 env allowlist — the executor inherits the MINIMUM a pipeline
# script needs. NEVER the daemon's full environment (no .env passthrough,
# no API keys). PG* covers the sandbox drill harness's throwaway PG vars.
#
# Bus-discovery vars (r-f82e fix cycle 1): on session-env Linux hosts
# (dev/demo login-session daemons), ``systemd-run --user`` needs
# ``XDG_RUNTIME_DIR`` + ``DBUS_SESSION_BUS_ADDRESS`` to locate the user
# bus. They are non-secrets (only bus socket addresses, never keys) and
# the F2 fence is preserved — ``ENSEMBLE_UPGRADE_LIVE`` and other
# privileged/secret vars are NOT in this allowlist and stay stripped
# from the ambient/allowlist path. (Nuance, Option D era: a 3-factor-
# VERIFIED arm forwards ENSEMBLE_UPGRADE_LIVE via the explicit-extra
# merge below — never via this allowlist — and the merged dict is then
# threaded into the transient unit verbatim via ``--setenv``; the bus
# vars must stay IN the threaded set because the payload's own
# ``systemctl --user`` calls inside the pipeline need them.)
# Pin: tests/unit/tools/test_promote_cgroup_survivorship_python.py
# 6b + 6c (cycle-1 fixback).
EXECUTOR_ENV_ALLOWLIST: tuple[str, ...] = (
    "PATH", "HOME", "INSTALL_DIR", "PORT", "POSTGRES_DB", "TMPDIR",
    "XDG_RUNTIME_DIR",
    "DBUS_SESSION_BUS_ADDRESS",
    "DBUS_SYSTEM_BUS_ADDRESS",
    # T6.6/D6-5 (promote-preflight-hang phase 6): the mixed-generation
    # watchdog token. The promote drain seam (daemon/manager.py,
    # drain_pending_system_execution kind == "promote") sets it in the
    # explicit-extra merge for EVERY promote arm; this allowlist entry is
    # the belt that also carries an operator-ambient value across the
    # systemd boundary. promote.sh REFUSES (loud `refusal` row, exit 78)
    # when the token is present but the phase-2 watchdog machinery is not
    # armed in its scripts tree; scripts that predate the token ignore it
    # (the arm-time floor check catches those). Non-secret, non-privileged
    # — a bare presence flag.
    "ENSEMBLE_PROMOTE_WATCHDOG",
)
EXECUTOR_ENV_PREFIXES: tuple[str, ...] = ("PG",)


def executor_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env: dict[str, str] = {}
    for key in EXECUTOR_ENV_ALLOWLIST:
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    for key, val in os.environ.items():
        if any(key.startswith(p) for p in EXECUTOR_ENV_PREFIXES):
            env[key] = val
    for key, val in (extra or {}).items():
        env[key] = str(val)
    return env


# W-1 sentinel: "the probe could not run" — distinct from any git exit code
# (git uses 128 for its own fatal errors and 129 for usage; 255 is unused).
GIT_PROBE_ERROR_RC = 255


def bounded_git_probe(cwd: Path, *args: str) -> tuple[int, str, str]:
    """``(rc, stdout, stderr)`` from a bounded git invocation in ``cwd`` —
    promote-preflight-hang phase 6 arm-time guard support (D6-10/Q1):
    ``merge-base --is-ancestor`` / ``rev-parse`` / ``status`` probes against
    the pinned scripts dir. NO fetch, NO checkout and NO mutation of TREE
    CONTENT, 30 s bound. Lives HERE and not in upgrade_tools because the
    tools module carries a no-direct-process-spawn discipline
    (test_static_no_direct_process_spawn_in_tools_module, D2/D3) — the
    guard delegates rather than spawning.

    PURITY CAVEAT (A-2, verifier 2026-10-30): ``git status --porcelain`` is
    read-only with respect to tracked content, but it MAY opportunistically
    refresh the stat cache in ``.git/index`` and therefore create a
    transient ``index.lock``. The earlier "NO write" claim overstated the
    purity: the probe never writes the working tree, the objects or the
    refs, yet it is not filesystem-inert.

    NEVER RAISES (W-1, verifier 2026-10-30): a probe that cannot run at all
    — ``git`` absent (``FileNotFoundError``), a resource failure (``OSError``)
    or the 30 s bound (``subprocess.TimeoutExpired``) — returns the sentinel
    ``(GIT_PROBE_ERROR_RC, "", "<ExcType>: <message>")``. Callers judge a
    DIR and must degrade to a refuse/warn verdict; an exception escaping here
    would unwind the arm path's outer handler, which does NOT release the
    pipeline lock (the arm-time lock is released by the verdict's callers,
    never by the generic ``except``)."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            timeout=30,
            env={
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": os.environ.get("HOME", "/"),
                "GIT_CONFIG_NOSYSTEM": "1",
                # A3 (code council, 2026-10-30): never let a read-only probe
                # take `.git/index.lock` to refresh the stat cache — it makes
                # the purity caveat above INERT on the arm path (no lock
                # contention with a concurrent git user, no transient lock
                # file for a concurrent ceremony to trip over).
                "GIT_OPTIONAL_LOCKS": "0",
            },
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return GIT_PROBE_ERROR_RC, "", f"{type(exc).__name__}: {exc}"
    return proc.returncode, proc.stdout, proc.stderr


# ── D4-b (self-service-promote Wave 5, §2.6): the scripts-pin self-advance
# plumbing. The READ-side probes stay judge-only (bounded_git_probe, above);
# these are the ONE deliberately-MUTATING git op (the worktree-local HEAD
# move — ``git checkout --detach <T>``) plus the blob-hash reader the
# byte-parity gate needs. They live HERE (not in upgrade_tools) because the
# tools module carries a no-direct-process-spawn discipline
# (test_static_no_direct_process_spawn_in_tools_module) — the guard
# delegates rather than spawning, and so does the advance.
GIT_CHECKOUT_TIMEOUT_S = 30.0

# The canonical executor family list (scripts/upgrade/executor_family.sh
# `executor_family_paths` — 37 payload-relative paths). PYTHON MIRROR:
# the shell file is the single definition for STAGING; this tuple is the
# daemon-side copy the advance's coverage + parity gates consume. The
# mirror is pinned to the shell list by test_executor_family_payload.sh
# (byte-parity leg) — extend BOTH together, never one. (The pre-2026-12-20
# list was 35: the pre-cutover legacy public-views pair
# scripts/systemd/ensemble-views{,.service} was RETIRED from the payload by
# the satellites-cutover lane and stays in the repo as an archived reference.)
EXECUTOR_FAMILY_PATHS: tuple[str, ...] = (
    "scripts/upgrade/_build_frontend.sh",
    "scripts/upgrade/adopt-unit.sh",
    "scripts/upgrade/executor_family.sh",
    "scripts/upgrade/journal_read.py",
    "scripts/upgrade/journal_splice.py",
    "scripts/upgrade/ledger_check.py",
    "scripts/upgrade/lib.sh",
    "scripts/upgrade/promote.sh",
    "scripts/upgrade/restart.sh",
    "scripts/upgrade/rollback.sh",
    "scripts/upgrade/stage.sh",
    "scripts/upgrade/status.sh",
    "scripts/stop-ensemble.sh",
    "scripts/install-dir-guard.sh",
    "scripts/maintenance/disk_sweep_fence.sh",
    "scripts/maintenance/disk_sweep_host_facts",
    "scripts/maintenance/disk_inflight_detector.py",
    "scripts/maintenance/disk_class_budget.py",
    "scripts/maintenance/disk_reclaim_eligibility.py",
    "scripts/maintenance/disk_velocity.py",
    "scripts/maintenance/disk_class_ephemeral.py",
    "scripts/maintenance/disk_class_tmp_unattended.py",
    "scripts/maintenance/promote_outcome.py",
    "scripts/maintenance/one_time_tasks.py",
    "scripts/maintenance/evidence_receipt_lint.py",
    "scripts/maintenance/evidence_df_summary.py",
    "scripts/maintenance/run_disk_inflight_detector.sh",
    "scripts/maintenance/retire_stage_trees.sh",
    "scripts/maintenance/worktree_retire.py",
    "scripts/maintenance/skill_store_consolidate.py",
    "scripts/maintenance/rag_health_probe.py",
    "scripts/maintenance/stage_tree_retention.py",
    "scripts/maintenance/create_stage_tree.sh",
    "scripts/pytest_scratch.py",
    "daemon/plugin_subsystem/promote_staleness.py",
    "daemon/plugin_subsystem/config_compat_check.py",
    "daemon/plugin_subsystem/config_compat_contract.py",
)


def bounded_git_checkout_detach(
    cwd: Path, commit: str
) -> tuple[bool, str]:
    """``git -C <cwd> checkout --detach <commit>`` — the ONE mutating git
    op of the scripts-pin self-advance (D4-b): a WORKTREE-LOCAL HEAD move,
    bounded, and NEVER a fetch (the daemon has no SSH path in the systemd
    env — §2.6 option (b)). Returns ``(True, new_head)`` on success,
    ``(False, error)`` otherwise. Raises nothing."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(cwd), "checkout", "--detach", commit],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=GIT_CHECKOUT_TIMEOUT_S,
            check=False,
            env={
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": os.environ.get("HOME", "/"),
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    if proc.returncode != 0:
        tail = (proc.stderr or b"").decode("utf-8", errors="replace")[-240:]
        return False, f"git checkout rc={proc.returncode}: {tail.strip()}"
    rc, out, _err = bounded_git_probe(cwd, "rev-parse", "--verify", "HEAD")
    if rc != 0:
        return False, "checkout returned 0 but HEAD is unresolvable after"
    return True, out.strip()


def bounded_git_blob_sha256(
    cwd: Path, commit: str, rel_path: str
) -> str | None:
    """sha256 of the BLOB ``<commit>:<rel_path>`` (read-only,
    ``git show``), or ``None`` when the object does not exist / the probe
    failed. Used by the advance's byte-parity gate to compare the pinned
    tree AT the target commit against the payload manifest WITHOUT
    touching the working tree."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(cwd), "show", f"{commit}:{rel_path}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=GIT_CHECKOUT_TIMEOUT_S,
            check=False,
            env={
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": os.environ.get("HOME", "/"),
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return hashlib.sha256(proc.stdout).hexdigest()


def executor_log_path(install_dir: Path) -> Path:
    return install_dir / "data" / "upgrade.log"


# ── D3-12/D3-15 (promote-preflight-hang phase 3): the TWO-file per-run sink ──
#
# Every executor run gets a PAIR of files under an ENV-SCOPED directory:
#   <install>/data/upgrade/<env>/<run_id>.log          -- the shell's
#       timestamped, strictly-ordered NARRATIVE (direct writes; the shell
#       receives this path via ENSEMBLE_UPGRADE_LOG_FILE).
#   <install>/data/upgrade/<env>/<run_id>.payload.log  -- systemd's
#       StandardOutput/StandardError=append: target for the payload's RAW
#       stdout/stderr.
# Two files, not one: a child's stdout to a regular file is libc
# BLOCK-buffered, so the payload stream is durable but NOT real-time and
# its bytes can land AFTER later markers — in a single file that is an
# ORDERING ILLUSION that would mislead exactly the post-mortem this sink
# exists for.
#
# ENV SCOPE (D3-15): a sandbox ceremony resolves the LIVE install root via
# the frozen-binary path derivation, so an unscoped per-run file would
# write into (and retention would delete from) the live tree's audit
# domain. The scope is derived from the ceremony's own argv target token.
_UPGRADE_ENV_SCOPES = ("live", "demo", "sandbox")


def _ceremony_env_scope(argv: list[str] | None) -> str:
    """The ceremony's env scope from its argv (promote.sh's first positional
    is live|demo|sandbox; the script's own default is demo). An
    unresolvable argv degrades to ``demo`` -- the same default the shell
    would have applied, never ``live``."""
    for tok in (argv or []):
        if tok in _UPGRADE_ENV_SCOPES:
            return tok
    return "demo"


def executor_run_log_paths(
    install_dir: Path, run_id: str, env_scope: str
) -> tuple[Path, Path]:
    """(narrative_path, payload_path) for one run -- see the block above."""
    if env_scope not in _UPGRADE_ENV_SCOPES:
        env_scope = "demo"
    base = install_dir / "data" / "upgrade" / env_scope
    return base / f"{run_id}.log", base / f"{run_id}.payload.log"


_RUN_ID_RE = re.compile(r"[A-Za-z0-9._-]+")


def per_run_narrative_path(install_dir: Path, run_id: str | None) -> Path | None:
    """Resolve a run's per-run NARRATIVE file by ``run_id`` (M7, tidier
    2026-10-30): THE single resolver for the readers.

    Resolution is BY run_id, never "the last pointer line" (a stale pointer
    resolves to the wrong file after a newer run); the glob over the
    env-scoped ``data/upgrade/<env>/`` dirs is exact because run_ids are
    unique and file-name shaped. Returns None when the file is absent
    (evicted by retention, or a pre-D3 run) -- callers fall back to the
    aggregate ``data/upgrade.log``.

    WHY IT LIVES HERE: this module owns both the WRITER
    (``executor_run_log_paths``) and the env-scope table
    (``_UPGRADE_ENV_SCOPES``), so the naming rule has exactly one home. The
    two previous copies (``daemon/tools/upgrade_tools._resolve_per_run_log``
    and ``daemon/services/upgrade_journal_sweep._per_run_narrative_path``)
    had already DRIFTED -- the sweep copy had no run_id validation -- and a
    third reader tailing a different file than the tools' tail is a
    post-mortem trap. The run_id is validated here (it is interpolated into
    a path) so no caller can inject a separator or a glob.
    """
    if not run_id or not _RUN_ID_RE.fullmatch(run_id):
        return None
    base = install_dir / "data" / "upgrade"
    for env_dir in base.glob("*"):
        cand = env_dir / f"{run_id}.log"
        if cand.is_file():
            return cand
    return None


def per_run_payload_log_path(
    install_dir: Path, run_id: str | None
) -> Path | None:
    """Resolve a run's per-run PAYLOAD log by its ``run_id`` — the twin of
    :func:`per_run_narrative_path` (same directory, same naming family:
    ``executor_run_log_paths`` writes ``<run_id>.log`` and
    ``<run_id>.payload.log`` side by side).

    WHY A SECOND RESOLVER (and why the payload log is a DIFFERENT file):
    the payload log is the EXECUTOR UNIT's stdio
    (``StandardOutput/StandardError=append:<payload>`` —
    ``build_service_argv``); the narrative file is the shell's own
    ``ENSEMBLE_UPGRADE_LOG_FILE`` sink. The two are separate files, so the
    verify-phase narrative only reaches the payload log when the shell
    writes it to STDERR (F16 — both surviving runs ended at the verify
    budget line, the ONE verify-phase line emitted with an explicit
    ``printf >&2``). A reader that wants the executor's own view of a run
    must read BOTH (AC-OBS-2).

    Same run_id validation as the narrative resolver (the id is
    interpolated into a path); returns None when the file is absent
    (retention, or a pre-D3 run).
    """
    if not run_id or not _RUN_ID_RE.fullmatch(run_id):
        return None
    base = install_dir / "data" / "upgrade"
    for env_dir in base.glob("*"):
        cand = env_dir / f"{run_id}.payload.log"
        if cand.is_file():
            return cand
    return None


# ── arm-time journalctl capture (AC-OBS-1 / C-7, 2026-11-19) ───────────────
#
# WHY (C-7): the daemon app log rotates at 10 MB (~15-20 min, keep-6) and
# the AGENT lanes cannot reach journalctl or /var/log at all ⇒ the incident
# window (tonight's 04:00-08:00Z arc) is GONE by the time anybody reads
# it. The TOOL lane is the only surface that can reach the journal — so the
# capture happens HERE, at arm time, BEFORE the ceremony starts.
#
# WHAT: a bounded excerpt of the relevant units (the daemon unit the
# ceremony stops/starts + the host watchdog's service/timer — the incident
# class C-7 targets: kill signals and timer fires) written into the RUN
# NARRATIVE, plus a bounded system-wide tail (the unit names are HOST-MADE
# — lib.sh says so itself — so a per-unit-only capture would silently
# yield nothing on a host whose unit is named differently).
#
# SHAPE (binding): BEST-EFFORT with a JOURNALED VERDICT (captured /
# unavailable+reason) and NEVER ARM-BLOCKING — the journal-read privilege
# of the service user is UNVERIFIED (architecture-recommendation.md
# Appendix B #7), so a capture failure degrades to a journaled
# "unavailable" verdict and the arm proceeds. An OBSERVABILITY step, never
# a gate.
#
# HOME: this module owns the run-log paths (``executor_run_log_paths`` /
# ``per_run_narrative_path``) AND is the only module allowed to spawn —
# the tools module carries a static no-direct-spawn pin
# (tests/unit/tools/test_upgrade_tools.py::
# test_static_no_direct_process_spawn_in_tools_module).
_JOURNALCTL_CAPTURE_UNITS: tuple[str, ...] = (
    "ensemble-main.service",
    "ensemble-keepalive.service",
    "ensemble-keepalive.timer",
)
_JOURNALCTL_CAPTURE_UNIT_LINES = 60
_JOURNALCTL_CAPTURE_SYSTEM_LINES = 40
_JOURNALCTL_CAPTURE_TIMEOUT_S = 15.0


def _journalctl_excerpt(unit: str | None, lines: int) -> tuple[str, str] | None:
    """One bounded journalctl excerpt — ``(label, text)`` or None when
    journalctl is unavailable, fails, or the selection is empty. Never
    raises (the capture is best-effort by contract)."""
    exe = shutil.which("journalctl")
    if exe is None:
        return None
    argv = [exe, "--no-pager", "--output=short-iso", "-n", str(lines)]
    label = "system-wide tail"
    if unit:
        argv += ["-u", unit]
        label = f"unit {unit}"
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=_JOURNALCTL_CAPTURE_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    out = (proc.stdout or "").strip()
    if not out or out.startswith("-- No entries --"):
        return None
    return label, out


def arm_journalctl_capture(
    install_dir: Path | None, run_id: str, env_scope: str
) -> str:
    """AC-OBS-1 — the arm-time journalctl capture.

    Writes a bounded excerpt of the relevant units into the run narrative
    and returns the JOURNALED VERDICT (``captured ...`` /
    ``unavailable reason=...``). BEST-EFFORT: never raises, never blocks
    the arm (Appendix B #7 — the journal-read privilege of the service
    user is unverified).

    The narrative file is APPENDED to (``_log_tsl`` appends, and the
    executor's own narrative lines land after this excerpt) — the capture
    never truncates the executor's view.
    """
    if install_dir is None or not run_id:
        return "unavailable reason=no-install-dir-or-run-id"
    if shutil.which("journalctl") is None:
        return "unavailable reason=journalctl-not-found"
    try:
        sections: list[str] = []
        captured_units = 0
        for unit in _JOURNALCTL_CAPTURE_UNITS:
            got = _journalctl_excerpt(unit, _JOURNALCTL_CAPTURE_UNIT_LINES)
            if got is None:
                continue
            captured_units += 1
            sections.append(f"--- {got[0]} ---\n{got[1]}")
        got = _journalctl_excerpt(None, _JOURNALCTL_CAPTURE_SYSTEM_LINES)
        if got is not None:
            sections.append(f"--- {got[0]} ---\n{got[1]}")
        if not sections:
            return (
                "unavailable reason=no-journal-entries (journalctl present, "
                "nothing to show)"
            )
        narrative, _payload = executor_run_log_paths(install_dir, run_id, env_scope)
        narrative.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        body = (
            f"{stamp} arm-journal-capture: journalctl excerpt captured "
            f"(units={captured_units}) — appended to the run narrative\n"
            + "\n".join(sections)
            + "\n"
        )
        with narrative.open("a", encoding="utf-8", errors="replace") as fh:
            fh.write(body)
        return (
            f"captured units={captured_units} "
            f"lines={len(body.splitlines())} narrative={narrative}"
        )
    except (OSError, ValueError) as exc:
        return f"unavailable reason=capture-failed({type(exc).__name__})"


def _append_pointer_line(
    aggregate: Path, run_id: str, narrative: Path, payload: Path
) -> None:
    """D3-12/D3-5: one pointer line per run in the AGGREGATE data/upgrade.log
    naming BOTH per-run files. Append-only and race-free (unlike a symlink);
    best-effort (a pointer failure never blocks the spawn -- the journal's
    run_log row is the durable correlation record)."""
    try:
        aggregate.parent.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with aggregate.open("a", encoding="utf-8") as fh:
            fh.write(
                f"{ts} run_id={run_id} narrative={narrative} payload={payload}\n"
            )
    except OSError as exc:  # noqa: BLE001 -- best-effort observability only
        logger.warning(
            "upgrade_journal: pointer line append failed for run %s: %s",
            run_id, exc,
        )


# ── D2-9 (promote-preflight-hang phase 2): the L3 outer bound ────────────────
#
# RuntimeMaxSec on the promote transient unit is DERIVED at arm time, never
# a pinned constant: max(1200, PROMOTE_TOTAL_DEADLINE_S + SOAK_S + 120).
# At the house defaults (900 + 300 + 120) that is 1320 s. The derivation
# is the single source of truth (architect fold B2): the stale 1200
# literal fired MID-SOAK after the symlink flip whenever an operator
# raised ENSEMBLE_PROMOTE_SOAK_S above 300 — a kill that leaves the
# release flipped, the txn open and the daemon restarted. Derived, the
# bound is always strictly ABOVE the shell's own 900 s ceremony deadline,
# so systemd fires only when the shell's own deadline machinery has
# failed to (a wedged shell that cannot run its traps) — precisely a
# backstop's job. promote.sh additionally refuses SOAK_S>300 on the live
# lane (T2.17), so live arms derive 1320 unless the deadline itself was
# raised.
# Bound for the client-stderr tail read (D3-6; same scale as the
# daemon-side log-tail readers).
_CLIENT_ERR_TAIL_BYTES = 65536

RUNTIME_MAX_SEC_FLOOR = 1200
RUNTIME_MAX_SEC_TAIL_S = 120


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "")
    try:
        return int(raw) if raw.strip() else default
    except ValueError:
        return default


def derived_runtime_max_sec(
    soak_s: int | None = None, total_deadline_s: int | None = None
) -> int:
    """max(1200, PROMOTE_TOTAL_DEADLINE_S + SOAK_S + 120) — 1320 at the
    defaults. Reads the daemon-side env at arm time when the explicit
    parameters are omitted; ENSEMBLE_PROMOTE_SOAK_S is clamped to the same
    900 ceiling promote.sh applies (``[ "$SOAK_S" -gt 900 ] && SOAK_S=900``)."""
    if total_deadline_s is None:
        total_deadline_s = _env_int("PROMOTE_TOTAL_DEADLINE_S", 900)
    if soak_s is None:
        soak_s = _env_int("ENSEMBLE_PROMOTE_SOAK_S", 300)
    soak_s = max(0, min(soak_s, 900))
    return max(RUNTIME_MAX_SEC_FLOOR, total_deadline_s + soak_s + RUNTIME_MAX_SEC_TAIL_S)


# D3-D (self-service-promote Wave 5, §2.4 ``--collect`` caveat): a
# terminated transient unit is UNLOADED, so ``systemctl show`` returns
# not-found and the terminal status is LOST. The design's remedies are
# continuous polling (the D3-E1/E2 reaper re-arm loop + the journal-truth
# fallback — BOTH always on) and ``CollectMode=inactive`` (review fix M1,
# 2026-11-20: the RETAINING mode — a FAILED unit stays LOADED with its
# ExecMainStatus queryable until reset-failed; NOT ``inactive-or-failed``,
# which is exactly ``--collect``'s implied value per systemd.unit(5) and
# therefore flushes the status it was meant to preserve, leaving the
# unit_terminal classifier branch (:3146-3160, AC-D3-2) unreachable). The
# explicit ``--property=`` OVERRIDES ``--collect``'s implication — VERIFIED
# ON-HOST (systemd 255.4-1ubuntu8.18, 2026-11-20, bounded transient-unit
# probe A vs control B: explicit property ⇒ LoadState=loaded /
# ActiveState=failed / ExecMainStatus=7 retained; ``--collect`` alone ⇒
# LoadState=not-found / ExecMainStatus flushed to 0). Dropping ``--collect``
# was therefore NOT needed (the argv stays byte-stable). This probe gates
# the OPTIONAL CollectMode property: when the host's systemd is ≥252 the
# property is added to the promote unit; below 252 — or when the version is
# unreadable — the property is OMITTED (degrade safely: current behavior;
# the classifier never DEPENDS on catching the unit pre-GC). NEVER
# ``--scope`` (historically rejected — it shares the caller's
# pgroup/cgroup; see the Option D history above).
_COLLECT_MODE_MIN_SYSTEMD = 252
_systemd_version_cache: int | None = None


def systemd_version_cached() -> int | None:
    """Host systemd major version via ``systemctl --version`` (cached,
    best-effort — ``None`` on any failure: the caller omits the gated
    property)."""
    global _systemd_version_cache
    if _systemd_version_cache is not None:
        return _systemd_version_cache
    try:
        r = subprocess.run(
            ["systemctl", "--version"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=5.0, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.match(rb"systemd (\d+)", r.stdout.splitlines()[0] if r.stdout else b"")
    if not m:
        return None
    _systemd_version_cache = int(m.group(1))
    return _systemd_version_cache


def collect_mode_property_or_none() -> str | None:
    """The promote unit's optional ``CollectMode=inactive`` property when
    the host systemd supports it (≥252), else ``None`` (degrade safely —
    D3-D; review fix M1: ``inactive`` is the terminal-status-RETAINING
    mode — ``inactive-or-failed`` equals ``--collect``'s implied value and
    would flush ExecMainStatus, defeating the retention the property
    exists to provide)."""
    v = systemd_version_cached()
    if v is None or v < _COLLECT_MODE_MIN_SYSTEMD:
        return None
    return "CollectMode=inactive"


# ── systemd transient SERVICE executor (Option D, Stage-2.2a) ────────────────
#
# HISTORY: r-f82e (2026-09-28, ensemble-vm LIVE) wrapped the executor in a
# transient SCOPE unit (``systemd-run --scope``) after the setsid executor
# was SIGTERMed by ensemble-live.service's cgroup teardown. The scope fixed
# the cgroup escape but NOT the kill class: ``--scope`` shares the CALLER's
# session/pgroup, so a ceremony launched through an agent bash tool stayed
# registrable in BashProcessRegistry — the 2026-10-07 v0.18.0 chain killed
# the 09:28 ceremony exactly that way (the daemon's own graceful stop swept
# the ceremony's pgroup; §2.1-§2.2 of architecture-recommendation.md).
#
# OPTION D (ratified pattern, live-proven by the v0.18.0 service lane —
# survivor unit v0180-promote-survivor): the executor runs as its own
# systemd TRANSIENT SERVICE,
#
#     systemd-run [--user] --unit=ensemble-upgrade-<run_id> --wait --collect
#         --property=Restart=no --property=StandardOutput=append:<log>
#         --property=StandardError=append:<log>
#         --setenv=KEY=VALUE … -- <inner argv>
#
# The unit has NEITHER the daemon's pgid lineage NOR its cgroup: unreachable
# by BashProcessRegistry.cleanup_all (killpg is pgroup-scoped; the payload
# is a child of systemd, not of any tracked group) AND by KillMode=mixed
# straggler sweeps of the daemon's unit (sibling unit, own cgroup). The
# Popen child is only the ``systemd-run --wait`` CLIENT — an operator
# launching via an agent bash tool registers only that client, never the
# payload (doc §5.1.2 "misuse becomes safe"). THE UNIT CARRIES
# SURVIVABILITY, NOT AUTHORITY (doc :106): nonce / 3-factor LIVE arm / F2
# fencing / staleness / cycle ledger are still verified at arm time in the
# daemon, and the payload still hits require_live_guard fail-closed inside
# the pipeline (lib.sh:327-341 — dev2's file, read-only here).
#
# IMPLEMENTATION RULINGS (doc §5.3 :113-116 — pinned in the test pack,
# tests/unit/tools/test_upgrade_executor_systemd_service.py):
#   (R1) Restart=no is LOAD-BEARING (:114): a promote unit that re-runs
#        promote.sh after a non-78 crash would re-enter a partially
#        completed ceremony against live lock/txn state — exactly what
#        halt-for-human exists to prevent. RestartPreventExitStatus=78
#        alone is INSUFFICIENT (it fences only the refusal exit class).
#        build_service_argv appends Restart=no explicitly and REJECTS any
#        unit_properties override setting Restart to anything else — even
#        alongside RestartPreventExitStatus=78.
#   (R2) Unique unit name per run_id (``ensemble-upgrade-<run_id>``;
#        SCOPE_UNIT_PREFIX was the partial precedent) + a charset guard on
#        run_id (systemd unit-name safe subset — the string lands inside a
#        unit name).
#   (R3) --setenv threads the FULL executor_env set: a transient service
#        inherits the systemd MANAGER's environment, not the caller's, so
#        unthreaded vars would vanish from the payload. The allowlist dict
#        IS the intended payload env (R-SR09 holds — the dict is the
#        allowlist RESULT; no .env passthrough, no API keys), and the
#        verified-arm extras (ENSEMBLE_UPGRADE_LIVE + F2_VERIFIED_NOTE,
#        post-gate) ride it across the systemd boundary. The bus vars stay
#        in the set because the payload's own ``systemctl --user`` calls
#        inside the pipeline need them.
#   (R4) reset-failed hygiene: ``systemctl [--user] reset-failed <unit>``
#        runs BEFORE the start so a stale failed unit from a prior
#        same-name run cannot wedge the new start. Best-effort — the
#        systemd-run start itself is the loud authority on bus/auth
#        problems.
#   (R5) --wait keeps the client attached for the unit's lifetime and
#        propagates the unit's exit code, so the in-daemon reaper
#        (UNCONDITIONAL enqueue at the manager drain — kept for
#        unverified-arm observability) observes the UNIT exit, not a
#        meaningless instant client exit. The JOURNAL stays authoritative
#        either way (reaper executor_exit events + shell-lane terminal
#        events; reconcile_pending_op is journal-truth — Stage 1's
#        terminal set). Fast client exits (< window) are surfaced as
#        "outcome is journal-truth" mode notes.
#   (R6) FAILURE = LOUD REFUSAL, NEVER a silent setsid fallback: a
#        unit-managed host where the transient start is unavailable (no
#        systemd-run binary, bus down, polkit transient-unit minting
#        denied — runbook systemd-adoption.md :91, a Stage-2 GATE
#        deliberately excluded from this commission) journals a ``refusal``
#        history event carrying ``reason=executor-systemd-unavailable``
#        and RAISES :class:`ExecutorSystemdUnavailable`. A silent fallback
#        to the legacy cgroup-coupled setsid path here would let the kill
#        class survive silently on exactly the hosts that need the unit.
#        The legacy branch remains ONLY for genuinely non-systemd hosts
#        (non-Linux, no /run/systemd/system) — macOS/BSD launchd
#        portability, doc §5.1.5. This REVERSES the old scope detector's
#        "conservative (False, '') on ANY failure → byte-identical legacy"
#        posture for unit-managed hosts — deliberate (hard rule 4).
#
# UNIT NAME: ``ensemble-upgrade-<run_id>.service`` (the scope naming family
# kept for journal↔unit correlation; the ensemble-vm polkit rule's name
# regex for transient units is a runbook/Stage-2-gate concern, not code).

# Sentinel object the spawner uses to thread the run_id (and ONLY the
# run_id) into the unit name. Production code passes the run_id via the
# existing reaper-enqueue seam, NOT through argv mutation.
#
# agent-restart §3.3 (V-7 / A-5 named constants): the prefix is
# KIND-SCOPED. ``UNIT_NAME_PREFIX`` stays the promote default (byte-
# compatible with every existing reference/test); restart executors
# pass ``unit_prefix=UNIT_NAME_PREFIX_RESTART`` so their transient unit
# reads ``ensemble-restart-<run_id>``. All four unit-name sites below
# (:1900 constant, :2116 build_service_argv, :2197 _reset_failed_unit,
# :2362 spawn_executor note) consume the parameterized prefix.
UNIT_NAME_PREFIX = "ensemble-upgrade-"
UNIT_NAME_PREFIX_RESTART = "ensemble-restart-"

# LOUD-refusal journal token (ruling R6 / hard rule 4 of the commission).
# Journaled as a ``refusal`` history event detail suffix
# ``(reason=<token>)`` — the D-FA2.2 reason-token convention — so
# reconcile_pending_op closes the armed op immediately as refused (the
# executor will NEVER run; leaving the op open until expiry would read as
# a false in-flight promote) and the wake sweep notifies the arming
# instance. Deliberately NOT added to _TERMINAL_EVENTS as its own event
# class: the refusal CLASS is already terminal, and a new class would need
# a shell twin (P5 constraint).
EXECUTOR_SYSTEMD_UNAVAILABLE_TOKEN = "executor-systemd-unavailable"

# Bounded fast-fail window (seconds): a failed transient start (bus down,
# polkit denial, invalid property) makes the systemd-run client exit well
# under a second; a successful --wait client stays alive for the whole
# ceremony. Waiting this long distinguishes the two without unbounded
# blocking. Trade-off, documented: the drain seam runs on the event loop,
# so this window IS the worst-case event-loop block at arm time —
# promotes are operator-paced and rare; the legacy path keeps its 0s
# fire-and-forget behavior on its branch.
SERVICE_CLIENT_FAST_FAIL_S = 10.0

# systemd client failure signatures (case-insensitive substring match on
# the CLIENT's stderr). With --wait + StandardError=append: properties,
# the payload's output is unit-owned — only systemd-run's own diagnostics
# land on the client's stderr, so this is a small trusted surface. A fast
# non-zero client exit carrying one of these means NO unit ever started
# (the ruling-R6 loud-refusal class); any OTHER fast non-zero exit means
# the payload itself ran and failed fast (e.g. a preflight exit-78
# refusal) — journal-truth territory, not a systemd failure.
_SYSTEMD_RUN_FAILURE_SIGNATURES: tuple[bytes, ...] = (
    b"failed to start transient service",
    b"failed to connect to bus",
    b"failed to connect: ",
    b"failed to allocate manager object",
    b"access denied",
    b"interactive authentication required",
    b"connection refused",
    b"already exists",
)

# Branch outcomes for the detector seam (values are the seam's contract —
# pinned in the test pack):
#   "service"     Linux + systemd + reachable bus (bus_kind "user"|"system")
#   "legacy"      non-Linux OR no systemd PID1 — the setsid path is the
#                 DESIGNED behavior there (launchd semantics), not a fallback
#   "unavailable" systemd PID1 present but transient-unit minting is not
#                 available to this process → caller MUST refuse loudly (R6)
SERVICE_BRANCH_SERVICE = "service"
SERVICE_BRANCH_LEGACY = "legacy"
SERVICE_BRANCH_UNAVAILABLE = "unavailable"

#: Monotonic probe-unit discriminator (2026-12-19): pid+epoch can collide
#: for two calls in the same second; a process-local sequence makes the
#: transient probe name unique per call, no self-collision.  (A plain
#: module integer — NOT ``itertools.count``, which the ADR-034 AST pin
#: reads as occurrence-counting.)
_DETECT_PROBE_SEQ = 0


def _next_detect_probe_seq() -> int:
    """The next probe-unit discriminator (monotonic, per process)."""
    global _DETECT_PROBE_SEQ
    _DETECT_PROBE_SEQ += 1
    return _DETECT_PROBE_SEQ


def _service_detect_real(env: dict[str, str] | None = None) -> tuple[str, str, str]:
    """Real detector — returns ``(branch, bus_kind, reason)``.

    ``reason`` is "" on success and a short evidence tail otherwise (it
    feeds the loud-refusal journal detail on the unavailable branch).

    The ``env`` arg, when supplied, is the EXACT env the spawn inherits
    (executor_env shape). Detection probes with THIS env, not the daemon's
    ambient — on session-env Linux hosts (r-f82e fix cycle 1) the
    bus-discovery vars (XDG_RUNTIME_DIR, DBUS_SESSION_BUS_ADDRESS) can be
    ambient in the daemon process while the spawn env differs, so probing
    with ambient could falsely report "user bus available" while the spawn
    lacks the bus address and the unit never starts.  (The vars ARE in
    ``EXECUTOR_ENV_ALLOWLIST`` and ``spawn_executor`` fills them; the
    point is to probe with EXACTLY what the spawn will inherit.)
    ``env=None`` preserves the ambient probe for the never-raises pin that
    exercises a hostile PATH.

    Detection must NEVER raise: the catch-all returns ``unavailable``
    (loud-refusal class) — on a unit-managed host a swallowed exception
    must NOT silently downgrade to the cgroup-coupled setsid path (the
    old scope detector's "conservative legacy" posture is reversed
    deliberately, ruling R6 / hard rule 4).
    """
    try:
        if sys.platform != "linux":
            return (SERVICE_BRANCH_LEGACY, "", "non-Linux (launchd semantics)")
        # systemd's "I'm PID 1" mark — universal across distros.
        if not Path("/run/systemd/system").exists():
            return (SERVICE_BRANCH_LEGACY, "",
                    "no systemd PID1 (/run/systemd/system absent)")
        # systemd-run must be on PATH (NOT just present elsewhere).
        # shutil.which honors PATH and respects current env. A unit-managed
        # host WITHOUT the client binary is the unavailable class — the
        # legacy setsid path there would be cgroup-coupled (kill class).
        if shutil.which("systemd-run") is None:
            return (SERVICE_BRANCH_UNAVAILABLE, "",
                    "systemd PID1 present but systemd-run binary not on PATH")
        # Probe exactly what we will do — a transient SERVICE start (the
        # old scope probe tested --scope, a different unit class). Probe
        # name carries pid+epoch+MONOTONIC counter: unique per call, so a
        # same-second double call can never collide on the unit name
        # (fail-loud today; the counter makes it impossible).
        probe_unit = (
            f"ensemble-upgrade-detect-{os.getpid()}-{int(time.time())}"
            f"-{_next_detect_probe_seq()}"
        )
        err_tail = ""
        # Bus preference (2026-12-19): the preference → bus POLICY is the
        # ONE helper (``resolve_spawn_bus``); the legacy-system warning is
        # emitted by the SPAWN site (spawn_executor), not here — so it
        # fires from one place.  We ask the resolver for the primary bus
        # (warn=False) and still PROBE the actual mint below.
        preference = _st.configured_bus_preference()
        # Single-source the preference → bus POLICY (and keep the legacy
        # warning at the ONE spawn site): ``resolve_spawn_bus`` decides the
        # explicit case; auto still PROBES user-first then the legacy bus
        # (the probe is the authority on actual minting, on hosts where the
        # socket check and the mint disagree).
        primary_bus, _pref_reason = _st.resolve_spawn_bus(preference, warn=False)
        if preference == _st.BUS_AUTO:
            probe_buses = [_st.BUS_USER, _st.BUS_SYSTEM]
        else:
            probe_buses = [primary_bus]
        # (bus, argv) PAIRS: the bus is never re-derived from the argv's
        # shape (a ``--user`` substring test would silently mislabel any
        # future flag that happens to contain it).
        probe_pairs: list[tuple[str, list[str]]] = [
            (
                bus_name,
                _st.systemd_run_argv(
                    bus_name,
                    f"--unit={probe_unit}",
                    "--quiet",
                    "--collect",
                    "/bin/true",
                ),
            )
            for bus_name in probe_buses
        ]
        for bus, probe_argv in probe_pairs:
            try:
                r = subprocess.run(
                    probe_argv,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    timeout=5.0,
                    env=env,
                )
                if r.returncode == 0:
                    return (SERVICE_BRANCH_SERVICE, bus, "")
                err_tail = (r.stderr or b"").decode(
                    "utf-8", errors="replace")[-300:]
            except (OSError, subprocess.TimeoutExpired) as exc:
                err_tail = f"{type(exc).__name__}: {exc}"
        # Both buses failed on a unit-managed host → loud-refusal class.
        # The Stage-2 GATE (polkit transient-unit minting on remote VMs,
        # runbook :91) lives HERE in production; this commission fails
        # loud instead of gating.
        return (SERVICE_BRANCH_UNAVAILABLE, "",
                f"transient-unit probe failed on both buses: {err_tail}")
    except Exception as exc:  # noqa: BLE001 — detection must never raise
        # Unavailable (loud-refusal class), NOT legacy: a swallowed
        # exception on a unit-managed host must not silently reopen the
        # kill class (ruling R6). One WARNING so a detector regression
        # (e.g. a NameError a bare-except would hide for days — the
        # 3-commit silent NameError precedent) leaves a breadcrumb.
        logger.warning(
            "upgrade_journal: _service_detect_real swallowed exception — "
            "classifying host as systemd-unavailable (loud refusal): "
            "%s: %s",
            type(exc).__name__, exc,
        )
        return (SERVICE_BRANCH_UNAVAILABLE, "",
                f"detector exception: {type(exc).__name__}: {exc}")


_service_detect_fn: Callable[
    [dict[str, str] | None], tuple[str, str, str]
] = _service_detect_real


# run_id lands inside a systemd unit name — restrict to the unit-name
# safe subset (matching the historical polkit rule's charset: the
# ``ensemble-upgrade-`` prefix plus [A-Za-z0-9@._-]).
_UNIT_NAME_SAFE_RE = re.compile(r"^[A-Za-z0-9@._-]+$")
_RESTART_LOAD_BEARING = "no"  # ruling R1 (doc §5.3 :114)

# 2026-10-12: install dir deleted twice by agent-authored test code; immediate
# cause (test-script defect) fixed same day by user; this change is part of
# the Layer 1 ownership-separation backstop.
#
# Layer-1 install-dir basenames: when the daemon's OWN home is the install
# dir, the process is running as the dedicated post-Layer-1 service user
# (systemd ``User=<service user>`` + ``Environment=HOME=<install dir>``).
_LAYER1_INSTALL_DIR_BASENAMES: tuple[str, ...] = (
    "agents-ensemble", "agents-ensemble-demo",
)


def _layer1_service_shape() -> bool:
    """True when THIS process runs as a post-Layer-1 install-dir service.

    Runtime-context derivation ONLY — never a hardcoded username: the
    signal is HOME's own basename (the systemd unit carries
    ``Environment=HOME=<install dir>`` for the dedicated service user, per
    the 2026-10-12 protection plan Layer 1). FALSE on every pre-flip lane
    (root daemon with ``HOME=/root``, operator lane with
    ``HOME=/home/<user>``, dev checkouts) — which is what keeps the
    executor argv byte-identical until the host-side user flip actually
    happens. Never raises.
    """
    try:
        return Path.home().name in _LAYER1_INSTALL_DIR_BASENAMES
    except Exception:  # noqa: BLE001 — topology probe must never raise
        return False


def build_service_argv(
    inner_argv: list[str],
    run_id: str,
    bus_kind: str,
    env: dict[str, str],
    log_path: Path,
    unit_properties: list[str] | None = None,
    unit_prefix: str = UNIT_NAME_PREFIX,
) -> list[str]:
    """Build the systemd-run argv running ``inner_argv`` inside a transient
    SERVICE unit named ``ensemble-upgrade-<run_id>`` (rulings R1-R3).

    Layout: ``["systemd-run", ("--user")?, "--unit=<unit>", "--wait",
    "--collect", ("--uid=…" "--gid=…" — Layer-1 system-bus branch only,
    see the comment at the insertion site), "--property=Restart=no",
    "--property=…" …, "--setenv=K=V" …, "--", <inner_argv...>]``.

    ``unit_properties`` is the extension point for future callers; ANY
    attempt to override ``Restart`` to anything other than ``no`` raises
    ValueError (R1: Restart=no is load-bearing — a restarted promote unit
    would re-enter a partially-completed ceremony against live lock/txn
    state; RestartPreventExitStatus=78 alone fences only the refusal exit
    class and is NOT an acceptable substitute).

    Payload stdio rides ``StandardOutput/StandardError=append:<log_path>``
    (the payload's stdio is owned by systemd now — the Popen-side
    ``stdout=log_fh`` of the scope/legacy paths does NOT reach it), and
    the FULL ``env`` dict is threaded via ``--setenv=KEY=VALUE`` (R3: a
    transient service inherits the systemd manager's environment, not the
    caller's — the dict IS the allowlist result, verified-arm extras
    included when the arm is verified).

    Pure function (test-injectable); raises ValueError on an empty or
    unit-unsafe ``run_id`` (R2 charset guard — the string lands inside a
    unit name).
    """
    if not run_id or not _UNIT_NAME_SAFE_RE.match(run_id):
        raise ValueError(f"unsafe systemd unit run_id: {run_id!r}")
    unit = f"{unit_prefix}{run_id}"
    props: list[str] = [f"Restart={_RESTART_LOAD_BEARING}"]  # R1, always
    for prop in (unit_properties or []):
        key, _, val = prop.partition("=")
        if key.strip() == "Restart" and val.strip().lower() != _RESTART_LOAD_BEARING:
            raise ValueError(
                "Restart=no is load-bearing on the executor unit "
                "(architecture-recommendation.md §5.3 :114): a restarted "
                "promote unit would re-enter a partially-completed ceremony; "
                f"refusing override {prop!r} — RestartPreventExitStatus=78 "
                "alone is insufficient (it fences only the refusal exit class)"
            )
        props.append(prop)
    # The client shape is the ONE helper's (``_st.systemd_run_argv``):
    # ["systemd-run"] + (["--user"] on the user bus).  A hand-rolled append
    # would drift from the bus policy.
    head: list[str] = _st.systemd_run_argv(bus_kind)
    head.append(f"--unit={unit}")
    head.append("--wait")     # R5: client observes the UNIT to its exit
    head.append("--collect")  # GC the transient unit once it terminates
    # Layer-1 executor-user consistency (2026-10-12 protection plan): a
    # SYSTEM-bus transient service defaults to running as ROOT. When the
    # daemon itself is the post-Layer-1 unprivileged service user
    # (HOME topology — see _layer1_service_shape), pin the unit to OUR OWN
    # runtime uid/gid (os.geteuid()/os.getegid(), runtime context, no
    # hardcoded username) so the payload runs as the service user that owns
    # the install tree. Pre-flip lanes (root daemon, operator-user daemon,
    # dev, and the user-bus branch where user units already run as the
    # invoking user and reject User= overrides) append NOTHING — argv stays
    # byte-identical to the historical lane.
    if bus_kind == "system" and os.geteuid() != 0 and _layer1_service_shape():
        head.append(f"--uid={os.geteuid()}")
        head.append(f"--gid={os.getegid()}")
    for prop in props:
        head.append(f"--property={prop}")
    log_str = str(Path(log_path).absolute())
    head.append(f"--property=StandardOutput=append:{log_str}")
    head.append(f"--property=StandardError=append:{log_str}")
    # R3: thread the FULL env — sorted for a deterministic, pin-stable argv.
    for key in sorted(env):
        head.append(f"--setenv={key}={env[key]}")
    head.append("--")
    # The payload is the unit's ExecStart: systemd expands it before the
    # shell runs ($$ -> $, ${NAME} from the UNIT env).  The ONE shared
    # escape is applied HERE, exactly once; the --setenv/--property values
    # above are NOT ExecStart and stay untouched.
    return head + _st.escape_execstart_argv(inner_argv)


class ExecutorSystemdUnavailable(RuntimeError):
    """LOUD refusal (ruling R6 / hard rule 4): the host is unit-managed but
    a transient executor unit cannot be started (no systemd-run binary,
    bus down, polkit transient-unit minting denied — runbook :91).

    Deliberately NEVER caught to fall back to the legacy cgroup-coupled
    setsid path: a silent fallback here would let the kill class survive
    silently on exactly the hosts that need the unit. The ONLY production
    consumer (``InstanceManager.drain_pending_system_execution``) logs it
    loudly and leaves the journal pending_op to its durable fallbacks (the
    spawn seam has already journaled the ``refusal`` +
    ``reason=executor-systemd-unavailable`` event before raising).
    """


def _resolve_run_id(argv: list[str], run_id: str | None) -> str:
    """Prefer the explicit run_id kwarg (set by the manager drain seam —
    promotion callers always have it), then argv extraction (restart argv
    carries --run-id), then a pid+epoch sentinel as a last-resort unique
    unit name. The unit MUST be unique per promote — systemd refuses a
    second transient creation against an existing name (ruling R2)."""
    if run_id:
        return run_id
    for i, tok in enumerate(argv[:-1]):
        if tok == "--run-id" and i + 1 < len(argv):
            return argv[i + 1]
    return f"spawn-{os.getpid()}-{int(time.time())}"


#: The Python-side twin of scripts/upgrade/lib.sh ``sc_manage`` (2026-12-19,
#: B3): the SINGLE route for a Python-issued SYSTEM-unit ``systemctl`` manage
#: call from the de-privileged executor.  Allowlist: the ``reset-failed`` verb
#: on the executor's OWN transient-unit family.  ``sudo -n`` is prepended ONLY
#: when the manager is the SYSTEM bus, we are not root, and the spawn marked
#: the lane (``ENSEMBLE_SYSTEM_MANAGE_VIA_SUDO=1``) — never interactive, never
#: a broad pass-through.
_PY_MANAGE_VERBS: frozenset[str] = frozenset({"reset-failed"})
_PY_MANAGE_UNIT_FAMILIES: tuple[str, ...] = (
    UNIT_NAME_PREFIX,
    UNIT_NAME_PREFIX_RESTART,
)


def _python_system_manage_argv(
    bus_kind: str, verb: str, unit: str, env: dict[str, str] | None
) -> list[str]:
    """Build the allowlisted systemctl manage argv (with ``sudo -n`` when the
    de-privileged executor must control a SYSTEM unit)."""
    if verb not in _PY_MANAGE_VERBS:
        raise ValueError(f"python manage: verb {verb!r} is not allowlisted")
    # C2-W1 parity with the shell twins: ONE bare unit, family-checked.  No
    # path, no '..', no whitespace, and the EXACT executor-unit suffix —
    # never a timer/scope, never a composite argument.
    if not (
        isinstance(unit, str)
        and unit
        and any(unit.startswith(p) for p in _PY_MANAGE_UNIT_FAMILIES)
        and unit.endswith(".service")
        and "/" not in unit
        and ".." not in unit
        and not any(ch.isspace() for ch in unit)
    ):
        raise ValueError(
            f"python manage: unit {unit!r} is outside the executor-unit family"
        )
    argv = _st.systemctl_argv(bus_kind, verb, unit)
    if (
        bus_kind == _st.BUS_SYSTEM
        and os.geteuid() != 0
        and str((env or {}).get("ENSEMBLE_SYSTEM_MANAGE_VIA_SUDO", "")) == "1"
    ):
        argv = ["sudo", "-n"] + argv
    return argv


def _reset_failed_unit(
    run_id: str,
    bus_kind: str,
    env: dict[str, str] | None,
    unit_prefix: str = UNIT_NAME_PREFIX,
) -> None:
    """Ruling R4 hygiene — ``systemctl [--user] reset-failed <unit>``
    BEFORE the start, so a stale FAILED unit from a prior same-name run (a
    crash without --collect, or a prior daemon generation) cannot wedge
    the new transient start. Best-effort: any failure logs a warning and
    continues — the systemd-run start itself is the loud authority on
    bus/authorization problems.

    B3: the argv is built by the allowlisted :func:`_python_system_manage_argv`
    (``sudo -n`` on the SYSTEM bus from the de-privileged executor).
    """
    # The transient's REAL unit name carries the ``.service`` suffix (systemd
    # appends it to ``--unit=ensemble-upgrade-<run_id>``).  Passing the full
    # name keeps the manage route's allowlist EXACT — the same discipline the
    # shell twins enforce (C2-W1/W2 parity: one bare, suffixed, family-checked
    # unit).
    unit = f"{unit_prefix}{run_id}.service"
    try:
        argv = _python_system_manage_argv(bus_kind, "reset-failed", unit, env)
    except ValueError as exc:
        # A non-conforming run_id must not abort spawn_executor: this step
        # is best-effort hygiene (the systemd-run start is the loud
        # authority on bus/authorization problems).
        logger.warning(
            "upgrade_journal: reset-failed %s skipped (non-fatal): %s",
            unit, exc,
        )
        return
    try:
        r = subprocess.run(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=5.0,
            env=env,
            check=False,
        )
        if r.returncode != 0:
            logger.warning(
                "upgrade_journal: reset-failed %s rc=%s (non-fatal): %s",
                unit, r.returncode,
                (r.stderr or b"").decode("utf-8", errors="replace")[-200:],
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning(
            "upgrade_journal: reset-failed %s failed (non-fatal): %s",
            unit, exc,
        )


def _is_systemd_run_failure(client_stderr: bytes) -> bool:
    """True when the systemd-run CLIENT's stderr matches a transient-start
    failure signature — no unit ever started (the ruling-R6 loud-refusal
    class). Anything else on a fast non-zero exit is treated as a
    fast-failed PAYLOAD (journal-truth). The client's stderr is a small
    trusted surface: with --wait + StandardError=append: properties the
    payload's output is unit-owned, so only systemd-run's own diagnostics
    land here."""
    if not client_stderr:
        return False
    # bytes.lower() is ASCII-only case folding — exactly right for the
    # systemd client's ASCII diagnostics; keeps the whole match all-bytes.
    blob = client_stderr.lower()
    return any(sig in blob for sig in _SYSTEMD_RUN_FAILURE_SIGNATURES)


def _refuse_systemd_unavailable(install_dir: Path, reason: str) -> NoReturn:
    """LOUD refusal — journal ``refusal`` + raise (ruling R6). NEVER
    returns: there is no silent fallback path by construction.

    The journal append is best-effort (torn/absent journal → warning;
    the raise still happens — the LOUD half of the contract is the
    exception, the journal entry is the durable forensic record)."""
    detail = (
        "executor spawn refused: systemd transient unit unavailable on a "
        "unit-managed host — NO legacy setsid fallback (kill-class guard, "
        f"architecture-recommendation.md §5.3 :115); reason: {reason}"
    )
    try:
        journal_history_append(
            install_dir,
            "refusal",
            f"{detail} (reason={EXECUTOR_SYSTEMD_UNAVAILABLE_TOKEN})",
        )
    except (JournalTorn, OSError) as exc:
        logger.warning(
            "upgrade_journal: executor-systemd-unavailable refusal journal "
            "append FAILED (best-effort — the loud refusal still raises): %s",
            exc,
        )
    raise ExecutorSystemdUnavailable(detail)


def spawn_mode_note_is_service(note: str) -> bool:
    """Review-fix M2 (2026-11-20): does a :func:`spawn_executor` mode note
    describe the TRANSIENT-SERVICE branch?

    The note is the spawn seam's CONTRACTED branch report — ``service=
    <unit> (bus=…)`` for the systemd transient-service branch,
    ``(daemonized, start_new_session)`` for the legacy setsid branch —
    computed inside :func:`spawn_executor` from the SAME detection result
    that chose the branch. This predicate is the single point of truth for
    consumers that must branch on the ACTUAL spawn mode (the manager's
    reaper enqueue: a LEGACY spawn has NO unit — an empty ``unit_name``
    hands the sweep's classifier the legacy no-unit path so a non-systemd
    host still reaches a TERMINAL ``executor_exit``; a derived unit name
    on a legacy spawn would send the classifier probing a nonexistent unit
    forever — the 2026-10-31 restart-arm livelock class). String-matching
    the note's leading token lives HERE (pinned) so the coupling is not
    re-derived per call site."""
    return note.startswith("service=")


def spawn_executor(
    argv: list[str],
    install_dir: Path,
    extra_env: dict[str, str] | None = None,
    *,
    run_id: str | None = None,
    unit_prefix: str = UNIT_NAME_PREFIX,
    unit_properties: list[str] | None = None,
    identity_stamper: "Callable[[str, str], None] | None" = None,
) -> tuple[int, str]:
    """Daemonize the executor payload. THREE BRANCHES (Option D):

    1. Linux + systemd + reachable bus (``_service_detect_fn`` →
       ``"service"``): run the payload inside a transient SERVICE unit
       (``systemd-run [--user] --unit=ensemble-upgrade-<run_id> --wait
       --collect --property=Restart=no … --setenv=K=V …`` — argv built by
       :func:`build_service_argv`). The unit has neither the daemon's pgid
       lineage nor its cgroup — it survives BOTH tool-harness teardown AND
       daemon death BY CONSTRUCTION, and is unreachable by KillMode=mixed
       straggler sweeps of the daemon's unit. The ``Popen`` child is the
       ``systemd-run --wait`` CLIENT only; the payload is systemd's child
       inside its own unit (live-proven by the v0.18.0 service lane).
       Payload stdio → ``data/upgrade.log`` via append: unit properties;
       env via ``--setenv`` threading of the FULL allowlist dict (R3).
       A stale failed unit of the same name is reset first (R4). The
       client is observed through a bounded fast-fail window
       (:data:`SERVICE_CLIENT_FAST_FAIL_S`): still alive ⇒ the unit
       started and the ceremony is in flight (the reaper's waitpid on the
       client observes the UNIT exit, R5); exited 0 fast ⇒ unit completed
       within the window; exited non-zero fast ⇒ either a systemd-start
       failure (signature-matched → LOUD refusal, R6) or a fast-failed
       payload (journal-truth note — the shell lane journals its own
       terminal evidence).
    2. Non-Linux / no systemd PID1 (``"legacy"``): the
       ``start_new_session=True`` path BYTE-IDENTICALLY to pre-r-f82e —
       the DESIGNED launchd-semantics behavior, not a fallback
       (doc §5.1.5: no host regresses).
    3. Unit-managed host where the transient start is unavailable
       (``"unavailable"`` — no systemd-run binary, bus down, polkit
       transient-unit minting denied): LOUD refusal — best-effort
       ``refusal`` journal event with
       ``reason=executor-systemd-unavailable`` then RAISE
       :class:`ExecutorSystemdUnavailable`. NEVER a silent legacy
       fallback (R6 — the kill class must not survive silently).

    Returns ``(child_pid, mode_note)``. ``mode_note`` is derived from the
    SAME internal detection result (``service=ensemble-upgrade-<run_id> …``
    for the service branch, ``(daemonized, start_new_session)`` for the
    legacy branch) so the caller never has to re-detect.
    Deliberately NOT registered in ``BashProcessRegistry`` or any other
    teardown registry (D4/T5 static-assertion target): the executor must
    survive BOTH tool-harness teardown AND daemon death.

    ``run_id`` (kw-only): when supplied, the UNIT NAME carries it directly
    (``<unit_prefix><run_id>``), giving journal↔unit correlation and a
    stable per-promote unit identity even when argv lacks ``--run-id``.
    When ``None``, falls back to argv extraction (legacy behavior) and
    finally to a pid+epoch sentinel. The manager's drain path threads
    ``run_id`` explicitly so the unit name is reliable; tests and any
    future call site may omit it.

    ``unit_prefix`` (kw-only, A-5): the transient-unit name family —
    ``UNIT_NAME_PREFIX`` (``ensemble-upgrade-``, default/promote) or
    ``UNIT_NAME_PREFIX_RESTART`` (``ensemble-restart-``, agent-restart
    §3.3 V-7). Every unit-name site downstream (argv build, R4
    reset-failed, mode note) consumes the same parameter.

    ``unit_properties`` (kw-only, D2-8): extra unit properties threaded
    into :func:`build_service_argv` (e.g. the promote-only
    ``RuntimeMaxSec=<derived per D2-9>`` L3 backstop). The kind scoping
    is the CALLER's job (daemon/manager.py passes it for promote arms
    only — a shared property would bound the restart ceremony with the
    promote's budget).

    ``identity_stamper`` (kw-only, D3-E3 — self-service-promote Wave 5):
    optional ``(unit_name, bus_kind)`` callback invoked in the SERVICE
    branch immediately AFTER the client Popen succeeds and BEFORE the
    fast-fail window — i.e. strictly BEFORE this function returns. The
    caller (the manager drain seam) uses it to persist the arm-lane unit
    identity into the journal ``pending_op`` while the spawn is still in
    flight, closing the would-be gap where a daemon death during the
    fast-fail window loses the only durable record of WHICH unit is
    running the ceremony (the reaper queue is in-memory only). Best-effort
    by contract: an exception inside the stamper is logged and NEVER
    fails the spawn (the ceremony outranks the stamp; the fallback is the
    run_id+prefix derivation the sweep already knows).

    Raises:
        ExecutorSystemdUnavailable: branch 3 only (loud refusal).
        ValueError: (via build_service_argv) on an unsafe run_id.
    """
    log = executor_log_path(install_dir)
    log.parent.mkdir(parents=True, exist_ok=True)

    # r-f82e fix cycle 1 parity: build the env dict FIRST — detection must
    # probe with exactly the env the spawn inherits (executor_env shape).
    env = executor_env(extra_env)
    # User-bus migration (2026-12-19): the daemon runs under
    # ``ensemble-main.service`` and inherits NO login session, so the two
    # bus-discovery variables are absent even though the allowlist permits
    # them.  Fill them (only when missing — an operator override wins) so
    # BOTH the detection probe and the spawn reach the user manager.  An
    # explicit system-bus opt-in is left untouched.
    if _st.configured_bus_preference() != _st.BUS_SYSTEM:
        env = _st.ensure_user_bus_env(env)
    # B3 (2026-12-19): mark this payload as the DE-PRIVILEGED executor lane.
    # It controls the SYSTEM daemon unit / watchdog timers from the daemon's
    # uid, so the in-pipeline ``sc_manage`` helper routes those manage calls
    # through ``sudo -n`` (the existing passwordless sudo; the over-broad
    # polkit grant is being revoked).  Direct/root invocations keep the
    # historical direct semantics.
    env["ENSEMBLE_SYSTEM_MANAGE_VIA_SUDO"] = "1"
    branch, bus_kind, reason = _service_detect_fn(env)

    if branch == SERVICE_BRANCH_UNAVAILABLE:
        _refuse_systemd_unavailable(install_dir, reason)

    if branch == SERVICE_BRANCH_SERVICE and bus_kind == _st.BUS_SYSTEM:
        # The legacy path is NOT silent: it works only while the over-broad
        # polkit grant exists, and fails closed the moment it is revoked.
        logger.warning(
            "upgrade_journal: executor spawned on the %s",
            _st.LEGACY_SYSTEM_BUS_WARNING,
        )

    if branch == SERVICE_BRANCH_SERVICE and bus_kind == _st.BUS_USER:
        # B3 (2026-12-19): the de-privileged lane's effective uid and its
        # consequence, stated at spawn for BOTH lanes (promote + restart).
        logger.info(
            "upgrade_journal: executor payload runs as uid=%d on the USER "
            "bus (a user transient runs as the daemon uid, no --uid/--gid); "
            "controlling SYSTEM units (e.g. ensemble-main.service) or system "
            "timers requires the allowlisted `sudo -n` authz (sc_manage) "
            "once the polkit grant is revoked",
            os.geteuid(),
        )

    if branch == SERVICE_BRANCH_SERVICE:
        run_id = _resolve_run_id(argv, run_id)
        # D3-12/D3-15: the two per-run files. The unit's append: capture
        # owns the PAYLOAD file; the shell writes the NARRATIVE file
        # directly (path threaded below via ENSEMBLE_UPGRADE_LOG_FILE).
        env_scope = _ceremony_env_scope(argv)
        narrative_path, payload_path = executor_run_log_paths(
            install_dir, run_id, env_scope
        )
        payload_path.parent.mkdir(parents=True, exist_ok=True)
        # Env-carried narrative path (the allowlist is NOT widened: this is
        # the sanctioned explicit-extra merge, same as the verified-arm
        # extras -- per-call-site, never ambient).
        env["ENSEMBLE_UPGRADE_LOG_FILE"] = str(narrative_path)
        wrapped_argv = build_service_argv(
            argv, run_id, bus_kind, env, payload_path, unit_prefix=unit_prefix,
            unit_properties=unit_properties,
        )
        # The aggregate pointer (D3-12/D3-5) -- names BOTH files.
        _append_pointer_line(log, run_id, narrative_path, payload_path)
        # R4 hygiene BEFORE the start (best-effort; see helper).
        _reset_failed_unit(run_id, bus_kind, env, unit_prefix=unit_prefix)
        # D3-6/H1 (phase-3 fold R7 pin): the CLIENT's stderr goes to a
        # FILE, never a PIPE. A long-lived client could fill a 64 KiB pipe
        # that is only drained on the fast-fail path and BLOCK the client
        # (a daemon-side stall of the same family as the incident). A file
        # removes the drain obligation entirely -- AND keeps the fast-fail
        # signature triage alive: _is_systemd_run_failure reads the FILE's
        # tail below, so the systemd-unavailable refusal (the NEVER-returns
        # fail-closed path) is NOT silenced by this redirect (R7).
        # A2 (code council 2026-10-30): the client log is named
        # `<run_id>.client.log` — the THIRD name of the same per-run family
        # (`<run_id>.log` narrative / `<run_id>.payload.log` payload /
        # `<run_id>.client.log` client stderr). The previous
        # `payload_path.with_suffix(".client.log")` produced
        # `<run_id>.payload.client.log`, a FOURTH name that `_run_log_retention`
        # did not fence as the current run's file (it survived only via the
        # <6 h mtime fence — an off-by-one in the documented 5-fence model).
        client_err_path = payload_path.with_name(f"{run_id}.client.log")
        try:
            client_err_fh = client_err_path.open("ab")
        except OSError:  # diagnostics only -- degrade to DEVNULL, never fail
            client_err_fh = None
        proc = subprocess.Popen(
            wrapped_argv,
            stdin=subprocess.DEVNULL,
            # The CLIENT's stdio is not the payload's stdio (unit-owned via
            # append: properties). stdout is discarded; stderr lands in the
            # per-run .client.log for the signature triage below.
            stdout=subprocess.DEVNULL,
            stderr=(client_err_fh if client_err_fh is not None
                    else subprocess.DEVNULL),
            cwd=str(install_dir),
            env=env,
            # start_new_session stays False (same reasoning as the scope
            # path): the CLIENT may stay in our group — the PAYLOAD's
            # survivability comes from the UNIT, not from setsid.
            start_new_session=False,
            close_fds=True,
        )
        if client_err_fh is not None:
            try:
                client_err_fh.close()  # the child owns its own fd now
            except OSError:
                pass
        # D3-E3 (Wave 5 §2.4): stamp the arm-lane UNIT identity BEFORE the
        # fast-fail window (the window is up to SERVICE_CLIENT_FAST_FAIL_S
        # of in-spawn waiting — stamping only after the return would leave
        # that whole window without a durable unit record). Best-effort: a
        # stamper failure is logged and NEVER fails the spawn.
        if identity_stamper is not None:
            try:
                identity_stamper(f"{unit_prefix}{run_id}", bus_kind)
            except Exception as exc:  # noqa: BLE001 — advisory stamp only
                logger.warning(
                    "upgrade_journal: executor identity stamp FAILED for "
                    "unit=%s%s (best-effort — the spawn continues; "
                    "classification falls back to run_id+prefix): %s: %s",
                    unit_prefix, run_id, type(exc).__name__, exc,
                )
        note = f"service={unit_prefix}{run_id} (bus={bus_kind})"
        try:
            rc = proc.wait(timeout=SERVICE_CLIENT_FAST_FAIL_S)
        except subprocess.TimeoutExpired:
            # Client alive at the window ⇒ the unit STARTED; --wait keeps
            # the client attached so the reaper's waitpid observes the
            # UNIT exit (R5).
            return proc.pid, note + (
                " (unit in flight; reaper observes unit exit via --wait client)"
            )
        if rc == 0:
            # Unit started AND reached exit within the window (fast
            # payload/restart) — the journal is the outcome authority (R5,
            # second half of the ruling).
            return proc.pid, note + (
                " (client exited rc=0 fast — outcome is journal-truth)"
            )
        # R7 PIN: read the client's stderr from the FILE (never a pipe) —
        # the fail-closed systemd-unavailable refusal below MUST still fire
        # on a signature-bearing stderr.
        #
        # A7 (code council 2026-10-30): the fail-closed guarantee had a
        # SILENT hole — if the client log could not be OPENED for append
        # (`client_err_fh is None`, i.e. the payload dir is unwritable) AND
        # the tail read then failed too, `err_tail` stayed empty, the
        # signature test returned False, and the code fell through to the
        # "payload failed fast — journal is truth" downgrade: a blind triage
        # reporting a conclusion it could not observe (and if systemd-run
        # really had failed, NO shell ever runs, so the journal stays empty
        # and the operator sees a silent nothing). Both halves must fail for
        # the hole to open, which is why it is pinned explicitly.
        err_tail = b""
        err_tail_read = False
        try:
            with client_err_path.open("rb") as eh:
                eh.seek(0, os.SEEK_END)
                size = eh.tell()
                eh.seek(max(0, size - _CLIENT_ERR_TAIL_BYTES))
                err_tail = eh.read() or b""
            err_tail_read = True
        except OSError:
            err_tail_read = False
        if _is_systemd_run_failure(err_tail):
            _refuse_systemd_unavailable(
                install_dir,
                f"systemd-run client exited rc={rc}: "
                f"{err_tail.decode('utf-8', errors='replace')[-300:]}",
            )
        if not err_tail_read:
            # Deliberately the SAME fail-closed refusal family (no new
            # envelope token): the claim being refused is "a transient
            # executor unit was started and its payload ran" — and it is
            # UNVERIFIABLE here. The reason text names the sub-case so the
            # journal row is unambiguous.
            _refuse_systemd_unavailable(
                install_dir,
                f"systemd-run client exited rc={rc} but its stderr is "
                f"UNREADABLE (client-log-unavailable: {client_err_path}) — "
                "the systemd-failure signature cannot be triaged, so the "
                "unit start is UNVERIFIABLE (A7 fail-closed)",
            )
        # Fast non-zero WITHOUT a systemd failure signature ⇒ the payload
        # itself ran and failed fast (e.g. a preflight exit-78 refusal) —
        # the shell lane journals its own terminal evidence; journal is
        # truth. The reaper will see the already-reaped pid as
        # ChildProcessError → journals the gap loudly (pre-existing
        # contract for reaped children).
        return proc.pid, note + (
            f" (client exited rc={rc} fast, no systemd failure signature"
            " — outcome is journal-truth)"
        )

    # Legacy path — BYTE-IDENTICAL to pre-r-f82e behavior. Any host where
    # the detector returns "legacy" lands here (non-Linux / no systemd).
    with log.open("ab") as log_fh:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            cwd=str(install_dir),
            env=env,
            start_new_session=True,  # ≡ setsid: detaches the process group
            close_fds=True,
        )
    return proc.pid, "(daemonized, start_new_session)"


# ── Supervision classification (ownership-mode commission P1, 2026-09-29) ────
#
# DETECTION + CLASSIFIER ONLY — zero behavior change to existing paths.
# Consumers (stop-path P2, hand-back P3, unit adoption P4) land later; this
# section exposes the seam and the boot-time advisory only.
#
# §0 MANDATORY (architect 2026-09-29, leader-ratified): the cgroup BASENAME
# of the owning pid's cgroup leaf (/proc/<pid>/cgroup) is the PRIMARY
# signal. INVOCATION_ID is CORROBORATION/DIAGNOSTIC ONLY — it is set for
# transient scopes too (systemd-run --scope mints one for every promote
# executor) AND ``executor_env`` strips it from the allowlist, so an
# INVOCATION_ID-first gate would misclassify today's live survivor as
# SCRIPT. On disagreement: trust the cgroup, WARN-once.
#
#   leaf ends ``.service``                 → UNIT_MANAGED (yields unit name)
#   leaf matches ``ensemble-upgrade-*.scope`` → SCOPE_SURVIVOR
#   ``session-*`` / user-slice / init scope → SCRIPT_NOHUP
#
# TWINS CONTRACT: the classification ladder is implemented TWICE — this
# Python twin (daemon-side, boot advisory) and ``supervision_classify`` in
# scripts/upgrade/lib.sh (pipeline-side, preflight + stop site). The ~6-line
# cgroup-leaf parse below is DELIBERATELY duplicated across the twins
# (cross-language seam — twins-pinned); the P5 twins-agree drift-guard test
# enforces agreement. Do not "DRY" them into one side.
#
# This twin classifies the DAEMON'S OWN pid (it runs inside the daemon at
# boot); the shell twin discovers the install's owning pid via the anchored
# tiers (scripts/stop-ensemble.sh) and reads ITS cgroup. Both observe the
# same daemon, so the states agree wherever the daemon actually lives.
#
# ZERO-CHANGE GUARDS: NEVER raises (every failure path degrades to a
# classified state); NO disk writes (the boot advisory journal event is
# appended by the sweep-service startup hook, not the detector); non-Linux
# hosts take the script branch with ZERO /proc and /run reads (byte-safe on
# BSD/macOS arms).
#
# ── Named deployment topologies + declared×verified outcome map (A1) ────────
#
# TWO named topologies (Amendment #1, 2026-09-29):
#
#   SCRIPT MODE  — the operator runs the script; the launcher lineage
#                  self-respawns (crash backoff, ADR-011). Today's
#                  live/prod shape: direct start, no OS supervisor.
#   SERVICE MODE — an OS service owns monitoring/restart. systemd is THIS
#                  commission's substrate (ENSEMBLE_SUPERVISION=unit +
#                  ENSEMBLE_RESTART_UNIT); service×macOS = launchd =
#                  documented FUTURE scope.
#
# Deployment type is a FIRST-CLASS dimension alongside OS detection: the
# DECLARED mode (``ENSEMBLE_SUPERVISION``: unit|script|auto) and the
# classifier's VERIFIED state (UNIT_MANAGED / SCOPE_SURVIVOR /
# SCRIPT_NOHUP / DUAL_FIGHT) form one explicit matrix with NAMED outcome
# classes — ``conforming`` / ``degraded`` / ``fault`` (see
# ``supervision_outcome`` below). A1 is BEHAVIOR-PRESERVING: every
# conforming/degraded/fault PATH predates this mapping and is unchanged
# (exit-78 preflights, WARN-degradeds, DUAL_FIGHT halts); A1 adds only
# naming, documentation and the mapping surface.
#
#   declared        verified                 outcome     (existing behavior named)
#   ─────────────── ──────────────────────── ──────────  ──────────────────────
#   script          SCRIPT_NOHUP             conforming  SCRIPT MODE healthy
#   script          UNIT_MANAGED             degraded    decl-mismatch; latent two-masters (UNREACHABLE: explicit script never verifies the cgroup)
#   script          SCOPE_SURVIVOR           degraded    WARN-once + self-heals at next promote with a unit configured
#   unit            UNIT_MANAGED (name set)  conforming  SERVICE MODE healthy
#   unit            UNIT_MANAGED (no name)   fault       exit-78 at preflight — never silent-degrade
#   unit            anything else            fault       never silent-degrade (DUAL_FIGHT arm halts loud)
#   auto            SCRIPT_NOHUP             conforming  auto defers to verification
#   auto            UNIT_MANAGED             conforming  auto defers to verification (P4 adoption signal)
#   auto            SCOPE_SURVIVOR           degraded    WARN-once + self-heals at next promote with a unit configured
#   any             DUAL_FIGHT               fault       halt-loud (two masters must never meet a flip)
#   unknown         anything                 fault       fail-closed
#
# RESOLVED-MODE EQUIVALENCE: the detector resolves ``auto`` INTO
# ``unit``|``script`` before returning (``mode`` = the declaration
# POST-ladder), and the resolved-mode cells agree with the declared cells
# above row-for-row — runtime callers therefore pass ``detection.mode``
# and the twins agree cell-for-cell either way.
#
# OS×deployment matrix — canonical home: ``docs/runbooks/systemd-adoption.md``
# (lands in P4; the forward reference is INTENTIONAL). Rows: script×macOS
# = byte-identical no-systemd arm; script×ubuntu-no-systemd = same arm;
# script×ubuntu-systemd-present-not-adopted = TODAY's live topology;
# service×ubuntu = systemd substrate; service×macOS = FUTURE scope (launchd).
#
# Surfaced outcome name (additive only): the boot-advisory detail string
# gains ``outcome=<name>`` (upgrade_journal_sweep.py); the machine line
# ``ENSEMBLE_SUPERVISION_RESULT=<state>[:<unit>]`` grammar is FROZEN (P2
# consumes it) and is never extended here.

# Resolved supervision states (the machine-line vocabulary shared with the
# shell twin — twins-pinned).
SUPERVISION_STATE_SCRIPT = "SCRIPT_NOHUP"
SUPERVISION_STATE_UNIT = "UNIT_MANAGED"
SUPERVISION_STATE_SCOPE = "SCOPE_SURVIVOR"
# Option D note (Stage-2.2a): the executor lane no longer CREATES scope
# units (spawn_executor now mints transient SERVICE units), but this
# classified state STAYS — the shell twin (lib.sh _supervision_handback /
# scope_heal rungs) and historical journals still carry SCOPE_SURVIVOR,
# and the cross-language twin must move together (P5 constraint; lib.sh is
# another lane's file). Candidate for a coordinated twin retirement in a
# follow-up commission (architecture-recommendation.md §7 Tier 2).
# §6 DUAL_FIGHT is a supervision_dualfight_check VERDICT, not a classify
# state — but it is a first-class VERIFIED input to the outcome map below
# (twins-pinned vocabulary, shell twin literal "DUAL_FIGHT").
SUPERVISION_STATE_DUALFIGHT = "DUAL_FIGHT"
# D2a (promote-full-auto 2026-11-11) — launchd states. The shell twin
# (scripts/upgrade/lib.sh supervision_classify) resolves these on Darwin; the
# outcome-map launchd cells are D2b (NOT added here — the map stays host-blind,
# defaulting any launchd state to `fault`; the shell preflight deliberately
# OMITS the OUTCOME line for launchd so a verified flip never names a false
# fault). These states exist so the DETECTOR mirrors the shell's fail-closed
# Darwin semantics (never SCRIPT_NOHUP here) — the twin is advisory-only and
# carries the refusal-equivalent state + token in its note.
SUPERVISION_STATE_LAUNCHD = "LAUNCHD_MANAGED"
SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED = "LAUNCHD_NOT_VERIFIED"

# Opt-out vocabulary — matches ``daemon.config._PROACTIVE_FALSE_BOOLS`` /
# upgrade_tools ``_OPT_OUT_FALSES`` (same permissive bool parser the repo
# uses for kill-switch env knobs; lower-cased + trimmed at the compare site).
# Module-level (frozen constant) — mirrors the cross-module opt-out
# vocabulary placement convention.
_SUPERVISION_OPT_OUT_FALSES = frozenset({"0", "false", "no", "off"})

# Bound on ONE launchctl invocation from the daemon-side Darwin probe
# (mirrors lib.sh LAUNCHD_PROBE_BUDGET_S). Advisory-only; a wedged launchctl
# degrades the detection to LAUNCHD_NOT_VERIFIED.
_LAUNCHD_PROBE_BUDGET_S = 5


@dataclass(frozen=True)
class SupervisionDetection:
    """One supervision classification result.

    ``state``  — SCRIPT_NOHUP | UNIT_MANAGED | SCOPE_SURVIVOR |
                 LAUNCHD_MANAGED | LAUNCHD_NOT_VERIFIED
    ``unit``   — unit name when UNIT_MANAGED ("" when none resolved) /
                 launchd label when LAUNCHD_MANAGED
    ``mode``   — resolved mode AFTER the ladder: "unit" | "script" | "launchd"
    ``note``   — WARN-once diagnostic ("" when the ladder ran clean)
    """

    state: str
    unit: str = ""
    mode: str = "script"
    note: str = ""


def _supervision_read_cgroup_leaf(pid: int) -> str | None:
    """Basename of the owning pid's cgroup LEAF, or None on any failure.

    TWINS-PINNED parse (~6 lines, duplicated in lib.sh ``supervision_classify``
    — cross-language seam; see the section comment). cgroup v2 emits one
    ``0::/path`` line; hybrid v1 emits several — the LAST line's last path
    segment is the leaf on both.
    """
    try:
        raw = Path(f"/proc/{int(pid)}/cgroup").read_text(encoding="utf-8")
        line = raw.strip().splitlines()[-1]
        path = line.split(":", 2)[-1]
        leaf = path.rstrip("/").rsplit("/", 1)[-1]
        return leaf or None
    except (OSError, ValueError, IndexError):
        return None


def _supervision_classify_leaf(leaf: str) -> tuple[str, str]:
    """Leaf basename → (state, unit). §0 table; conservative default script."""
    if leaf.endswith(".service"):
        return SUPERVISION_STATE_UNIT, leaf
    if leaf.startswith("ensemble-upgrade-") and leaf.endswith(".scope"):
        return SUPERVISION_STATE_SCOPE, ""
    if leaf.startswith("session-") or leaf == "init.scope":
        return SUPERVISION_STATE_SCRIPT, ""
    if leaf.endswith(".slice") and ("user" in leaf or "machine" in leaf):
        # user-1000.slice / user.slice / machine.slice hierarchies — login
        # sessions and containers, not a service unit.
        return SUPERVISION_STATE_SCRIPT, ""
    # Unknown leaf shape (raw system.slice child, cgroupns oddity) —
    # fail toward script, no unit name.
    return SUPERVISION_STATE_SCRIPT, ""


# ── C4 satellite carve-out — PYTHON TWIN (promote-supervised-satellites,
#    2026-12-19; satellites plan decisions.md:114 "Supervision census (C4)",
#    plan.md:181 "Single carve point (G)"; NC12) ────────────────────────────
# TWINS MIRROR of the shell carve predicate (scripts/upgrade/lib.sh
# `_supervision_satellite_carve` — the leaf-level part:
# `_supervision_satellite_leaf_match` + `_supervision_satellite_qualifies` +
# `_supervision_unit_effective` + `_su_parse_file`). TEST / ADVISORY TWIN
# ONLY — it has NO production caller (nothing in the daemon invokes it; the
# gate lives in the shell preflight / stop). It exists so the shared fixture
# corpus (tests/test_supervision_twins.sh §B2) can prove the python mirror
# carries the SAME verdict + reason vocabulary as the shell gate,
# cell-for-cell. Do not wire it into a production path from here.
#   verdict "satellite" + reason "qualified" ⇒ the pid owning `leaf` is a
#       SUPERVISED SATELLITE — its cgroup leaf is in the satellite leaf set
#       (default only `ensemble-views.service`; ENSEMBLE_SUPERVISION_SATELLITE_
#       LEAVES overrides) AND its BASE unit file declares PartOf=<our unit>:
#       the shell carves it OUT of the owned set.
#   verdict "unknown" + <reason> ⇒ NOT carved (it stays owned): every
#       refusal — unit missing / masked / unreadable / unparsable / drop-in
#       relationship key / wrong target / leaf not in the set / non-Linux /
#       no core candidate — fails closed.
# <our unit> = $SUPERVISION_UNIT, else $ENSEMBLE_RESTART_UNIT, else AUTO =
# any of `core_leaves` (the cgroup leaves of OTHER owned candidates).
# NO guard rows (the ExecStart / .wants anchors are CUT — adjudication §6.4).
SUPERVISION_SATELLITE_VERDICT = "satellite"
SUPERVISION_SATELLITE_UNKNOWN = "unknown"
_SUPERVISION_SATELLITE_LEAVES_DEFAULT = "ensemble-views.service"
_SUPERVISION_UNIT_DIR_DEFAULT = "/etc/systemd/system"
_SUPERVISION_SYSTEM_UNIT_DIRS = (
    "/run/systemd/system",
    "/usr/local/lib/systemd/system",
    "/usr/lib/systemd/system",
)
# Drop-in keys that disqualify the unit outright: any one of them means site
# state would create or reset a relationship (or the launch line) — fail closed.
_SUPERVISION_DROPIN_REL_KEYS = frozenset(
    {"Wants", "Requires", "BindsTo", "Before", "After", "ExecStart"}
)


def _supervision_satellite_leaf_patterns(
    env: dict[str, str] | None = None,
) -> list[str]:
    """The satellite leaf set (exact names or globs) — the twins-pinned seam
    ``ENSEMBLE_SUPERVISION_SATELLITE_LEAVES``. Default: only the pre-cutover
    ``ensemble-views.service``. The post-cutover transient leaf
    ``ensemble-satellite-*@*.service`` is DEFERRED to the satellites Phase-1
    lane together with its ``--unit=`` guard (R6): it has no ``PartOf=`` by
    design (plan.md:99), so the ``PartOf=<unit>`` primary cannot apply and a
    pattern-only carve would be a self-grantable whitelist."""
    e = os.environ if env is None else env
    raw = e.get("ENSEMBLE_SUPERVISION_SATELLITE_LEAVES")
    if not raw:
        raw = _SUPERVISION_SATELLITE_LEAVES_DEFAULT
    return raw.split()


def _supervision_satellite_leaf_match(leaf: str, patterns: list[str]) -> bool:
    """Glob match of one cgroup leaf against the satellite leaf set (mirrors
    the shell ``case "$leaf" in $l)``; case-sensitive)."""
    if not leaf:
        return False
    for pat in patterns:
        if fnmatch.fnmatchcase(leaf, pat):
            return True
    return False


def _supervision_effective_unit_dirs(
    env: dict[str, str] | None = None,
) -> list[str]:
    """The satellite unit-file search dirs, canonical and deduped, in
    systemd's SYSTEM-unit precedence order — mirrors lib.sh
    ``_supervision_unit_dirs``: ENSEMBLE_SUPERVISION_UNIT_DIRS replaces the
    list; an explicitly set SUPERVISION_UNIT_DIR is the whole list (the Q1
    hermetic-override ruling); else the default dirs. /run/systemd/transient
    and the exotic drop-in dirs are absent — a transient unit can never
    resolve here."""
    e = os.environ if env is None else env
    raw = e.get("ENSEMBLE_SUPERVISION_UNIT_DIRS") or ""
    if raw:
        parts = raw.split()
    elif "SUPERVISION_UNIT_DIR" in e:
        parts = (e.get("SUPERVISION_UNIT_DIR") or "").split()
    else:
        parts = [_SUPERVISION_UNIT_DIR_DEFAULT, *_SUPERVISION_SYSTEM_UNIT_DIRS]
    out: list[str] = []
    seen: set[str] = set()
    for d in parts:
        real = os.path.realpath(d)
        if real in seen:
            continue
        seen.add(real)
        out.append(real)
    return out


def _supervision_parse_unit_text(
    text: str, is_dropin: bool
) -> tuple[list[str], str]:
    """Strict sub-grammar reader for ONE unit file — mirrors lib.sh
    ``_su_parse_file``. Returns ``(partof_tokens, reason)``; reason ``""`` is
    success. It never guesses systemd's quoting:

      * whole-line ``#`` / ``;`` comments are stripped; blank lines skipped;
      * a trailing ``\\`` continuation on ANY non-comment line ⇒ unparsable;
      * a quote character (``"`` / ``'``) or an inline ``#`` / ``;`` on a
        ``PartOf=`` line (the one value this reader consumes) ⇒ unparsable;
      * a non-comment, non-section line without ``=`` ⇒ unparsable;
      * a section header must be ``[A-Za-z0-9]+``; a key ``[A-Za-z0-9_]+``;
      * an EMPTY ``PartOf=`` RESETS the list (systemd semantics): the PartOf
        accumulator is CLEARED; a later non-empty assignment re-adds from
        empty (Obs-1 — a set-then-reset base file has an effective EMPTY
        PartOf);
      * in a DROP-IN, ``PartOf`` ⇒ ``partof-in-dropin`` and
        Wants/Requires/BindsTo/Before/After/ExecStart ⇒
        ``dropin-relationship-key`` (site state must never create or reset a
        satellite's supervision relationship).
    """
    partof: list[str] = []
    sec = ""
    for raw in text.split("\n"):
        line = raw[:-1] if raw.endswith("\r") else raw
        lt = line.lstrip()
        if not lt or lt[0] in "#;":
            continue
        if lt.endswith("\\"):
            return [], "unit-unparsable"
        if lt.startswith("[") and lt.endswith("]"):
            sec = lt[1:].split("]", 1)[0]
            if not re.fullmatch(r"[A-Za-z0-9]+", sec):
                return [], "unit-unparsable"
            continue
        if "=" not in lt:
            return [], "unit-unparsable"
        key, _, val = lt.partition("=")
        key = key.rstrip()
        if not re.fullmatch(r"[A-Za-z0-9_]+", key):
            return [], "unit-unparsable"
        val = val.lstrip()
        if is_dropin:
            if key == "PartOf":
                return [], "partof-in-dropin"
            if key in _SUPERVISION_DROPIN_REL_KEYS:
                return [], "dropin-relationship-key"
        if sec == "Unit" and key == "PartOf":
            if any(ch in val for ch in "\"'#;"):
                return [], "unit-unparsable"
            # Obs-1 (2026-12-19): an EMPTY assignment RESETS a list setting
            # under systemd — ``PartOf=`` clears everything accumulated so far
            # (a later non-empty assignment re-adds from empty). Honour it: a
            # set-then-RESET base file has an effective EMPTY PartOf ⇒ never a
            # supervised satellite (fail closed). Mirrors lib.sh
            # ``_su_parse_file``.
            if not val:
                partof.clear()
            else:
                partof.extend(val.split())
    return partof, ""


def _supervision_read_unit_file(
    path: str, is_dropin: bool
) -> tuple[list[str], str]:
    """Read + parse ONE unit file; a non-regular or unreadable file ⇒
    ``dropin-unreadable`` (drop-in) / ``unit-unreadable`` (base) — mirrors
    lib.sh ``_su_parse_file``'s preamble."""
    reason = "dropin-unreadable" if is_dropin else "unit-unreadable"
    try:
        if not os.path.isfile(path):
            return [], reason
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return [], reason
    return _supervision_parse_unit_text(text, is_dropin)


def _supervision_effective_unit(
    unit: str, dirs: list[str]
) -> tuple[list[str], str]:
    """Effective config of ``unit`` from DISK — mirrors lib.sh
    ``_supervision_unit_effective``. Returns ``(partof_tokens, reason)``:
    the BASE file's PartOf tokens on success, ``reason`` on any refusal.

    Base rules: first dir (precedence order) holding the unit wins; a symlink
    to /dev/null ⇒ ``unit-masked``; a canonical basename other than
    ``unit`` ⇒ ``exotic-alias``; not a regular readable file ⇒
    ``unit-unreadable``; absent ⇒ ``unit-missing``. Drop-in rules
    (systemd.unit(5), v255): a basename found in two dirs resolves to the
    HIGHEST-precedence dir (first wins); different basenames apply in
    lexicographic order regardless of dir — the order decides WHICH drop-ins
    are read, and any read drop-in carrying a relationship key refuses the
    unit. DROP-IN DIR SET (W3 — HANDLE, never a silent fleet-wide refuse):
    the unit's own ``<unit>.d``, EVERY dash-truncation (``a-b-c.service`` →
    ``a-b-.service.d``, ``a-.service.d``) and the type-level ``<type>.d``
    (e.g. ``service.d``) are all part of the effective config (systemd.unit(5))
    and all parsed under the same strict rule. Same-basename collisions: unit
    dir precedence (/etc > /run > /usr) is the OUTER key, dir specificity the
    INNER key (unit > truncated > type) — first wins. A non-dir drop-in path
    or a non-regular ``*.conf`` entry ⇒ ``exotic-dropin-dir``."""
    if not unit:
        return [], "unit-missing"
    base = ""
    for d in dirs:
        cand = os.path.join(d, unit)
        if os.path.islink(cand) or os.path.exists(cand):
            base = cand
            break
    if not base:
        return [], "unit-missing"
    if os.path.islink(base):
        try:
            tgt = os.readlink(base)
        except OSError:
            tgt = ""
        if tgt == "/dev/null" or tgt.endswith("/dev/null"):
            return [], "unit-masked"
    real = os.path.realpath(base)
    if os.path.basename(real) != unit:
        return [], "exotic-alias"
    partof, reason = _supervision_read_unit_file(real, False)
    if reason:
        return [], reason
    suffix = unit.rsplit(".", 1)[-1]
    ddirs = [unit + ".d"]
    t_name = unit
    while "-" in t_name:
        t_name = t_name.rsplit("-", 1)[0]
        ddirs.append(t_name + "-." + suffix + ".d")
    if suffix != unit:
        ddirs.append(suffix + ".d")
    seen: set[str] = set()
    entries: list[tuple[str, str]] = []
    for d in dirs:                      # OUTER: unit-dir precedence
        for ddn in ddirs:               # INNER: unit > truncated > type
            dd = os.path.join(d, ddn)
            if not (os.path.exists(dd) or os.path.islink(dd)):
                continue
            if os.path.islink(dd) or not os.path.isdir(dd):
                return [], "exotic-dropin-dir"
            try:
                listing = sorted(os.listdir(dd))
            except OSError:
                listing = []
            for nm in listing:
                if not nm.endswith(".conf"):
                    continue
                full = os.path.join(dd, nm)
                if not os.path.exists(full):
                    continue  # dangling symlink: `[ -e ]` false in the shell too
                if not os.path.isfile(full):
                    return [], "exotic-dropin-dir"
                if nm in seen:
                    continue  # same basename elsewhere: first wins
                seen.add(nm)
                entries.append((nm, full))
    for _nm, epath in sorted(entries):
        _p, reason = _supervision_read_unit_file(epath, True)
        if reason:
            return [], reason
    return partof, ""


# ── shape B: the user-bus transient satellite leaf (extension 2026-12-19) ──
# devops report 992dc578; build lane c339af7d. The satellite's start unit
# moves to the USER bus: a transient `ensemble-satellite-views@<self-env>
# .service` whose cgroup leaf is
#   user.slice/user-1000.slice/user@1000.service/app.slice/
#     ensemble-satellite-views@<self-env>.service
# — NOT a PartOf=ensemble-main.service unit in /system.slice. It has NO unit
# file and NO PartOf= by design (plan.md:99), so shape A's PartOf primary
# cannot apply: shape B is an ANCHORED leaf-name match against the RESOLVED
# self-env (env-scoped: `@<other-env>` never matches). Leaf segment only —
# never a path / prefix / substring / user.slice test (`user@1000.service`
# is a path COMPONENT, never the leaf; portals and other user units stay
# excluded).
_SUPERVISION_USERBUS_LEAF_FMT = "ensemble-satellite-views@{env}.service"
_SUPERVISION_SELF_ENV_VALID = ("dev", "demo", "live", "sandbox")
_SUPERVISION_SELF_ENV_OPT_OUT = frozenset({"0", "false", "no", "off"})
_SUPERVISION_CANONICAL_INSTALL_DBS = {
    "agents-ensemble": "ensemble_prod",
    "agents-ensemble-demo": "ensemble_demo",
}


def _supervision_dotenv_value(key: str, env: dict[str, str]) -> str | None:
    """Read one ``KEY=value`` from ``$INSTALL_DIR/.env`` — twins mirror of
    lib.sh ``_supervision_dotenv_value`` (the pipeline .env rung: deploy /
    Makefile invocations do not export the staged env). First matching line
    only; strips an optional ``export `` prefix and ONE layer of quotes ONLY
    when BOTH ends carry the same quote char (S2, twins-pinned with lib.sh
    ``_supervision_dotenv_value``): a MALFORMED (unbalanced) quote is left
    verbatim so the value can never equal a valid enum / expected DB — fail
    closed. Returns None when absent/unreadable/empty — never raises."""
    install = (env.get("INSTALL_DIR") or "").strip()
    if not install:
        return None
    try:
        with open(
            os.path.join(install, ".env"), "r", encoding="utf-8", errors="replace"
        ) as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    pat = re.compile(
        r"^[ \t]*(?:export[ \t]+)?" + re.escape(key) + r"[ \t]*=[ \t]*(.*)$"
    )
    for line in lines:
        m = pat.match(line.rstrip("\r"))
        if not m:
            continue
        v = m.group(1)
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        return v or None
    return None


def _supervision_self_env_raw(env: dict[str, str]) -> str | None:
    """The raw ENSEMBLE_SELF_ENV marker: env var first, then
    ``$INSTALL_DIR/.env`` (env var wins); whitespace-trimmed; None when
    absent/empty — mirrors lib.sh ``_supervision_self_env_raw``."""
    raw = env.get("ENSEMBLE_SELF_ENV")
    raw = raw.strip() if raw is not None else ""
    if not raw:
        raw = (_supervision_dotenv_value("ENSEMBLE_SELF_ENV", env) or "").strip()
    return raw or None


def _supervision_self_env_auto(env: dict[str, str]) -> str | None:
    """Auto-derive mirror for the pipeline (multi-signal, never a
    single-signal guess) — same ladder as lib.sh ``_supervision_self_env_auto``:
      1. sandbox  — ``INSTALL_DIR`` carries ``releases/`` and its basename
         is NOT a canonical install name (agents-ensemble /
         agents-ensemble-demo);
      2. live/demo — canonical basename + POSTGRES_DB cross-check (the env
         ``$POSTGRES_DB`` OR ``.env`` POSTGRES_DB equals the env's expected
         DB: ensemble_prod → live, ensemble_demo → demo);
      3. dev — ``$POSTGRES_DB == ensemble_dev``.
      else None (fail-closed)."""
    install = (env.get("INSTALL_DIR") or "").strip()
    base = os.path.basename(install) if install else ""
    if (
        install
        and os.path.isdir(os.path.join(install, "releases"))
        and base not in _SUPERVISION_CANONICAL_INSTALL_DBS
    ):
        return "sandbox"
    db_hint = "".join((env.get("POSTGRES_DB") or "").split()).lower()
    if base in _SUPERVISION_CANONICAL_INSTALL_DBS:
        want = _SUPERVISION_CANONICAL_INSTALL_DBS[base]
        env_db = "".join(
            (_supervision_dotenv_value("POSTGRES_DB", env) or "").split()
        ).lower()
        if env_db == want or db_hint == want:
            return "live" if want == "ensemble_prod" else "demo"
    if db_hint == "ensemble_dev":
        return "dev"
    return None


def _supervision_self_env(env: dict[str, str] | None = None) -> str | None:
    """Resolve ``<self-env>`` (dev|demo|live|sandbox) for the shape-B leaf
    name — mirror of lib.sh ``_supervision_self_env`` (which mirrors
    upgrade_tools ``_self_env_marker``: explicit valid marker WINS →
    opt-out 0|false|no|off ⇒ None (fail-closed) → garbage/absent ⇒
    auto-derive → None). Returns None when unresolved (shape B then does
    NOT match — fail closed)."""
    e = os.environ if env is None else env
    raw = _supervision_self_env_raw(e)
    if raw is None:
        return _supervision_self_env_auto(e)
    if raw in _SUPERVISION_SELF_ENV_VALID:
        return raw
    if raw.lower() in _SUPERVISION_SELF_ENV_OPT_OUT:
        return None
    return _supervision_self_env_auto(e)


def _supervision_satellite_userbus_leaf(
    leaf: str, env: dict[str, str] | None = None
) -> bool:
    """Shape B: the user-bus transient satellite leaf. ANCHORED full-leaf
    equality against ``ensemble-satellite-views@<resolved-self-env>.service``
    — leaf segment only; prefix/suffix variants, ``@<other-env>`` and
    ``@.service`` never match; no env resolution unless the leaf has the
    literal prefix+suffix shape (mirrors lib.sh
    ``_supervision_satellite_userbus_leaf``)."""
    if (
        not leaf
        or not leaf.startswith("ensemble-satellite-views@")
        or not leaf.endswith(".service")
    ):
        return False
    senv = _supervision_self_env(env)
    if not senv:
        return False
    return leaf == _SUPERVISION_USERBUS_LEAF_FMT.format(env=senv)


def _supervision_classify_satellite(
    leaf: str | None,
    *,
    core_leaves: Iterable[str] | str = (),
    target: str | None = None,
    env: dict[str, str] | None = None,
    unit_dirs: list[str] | None = None,
    is_linux: bool | None = None,
) -> tuple[str, str]:
    """C4 carve-out verdict for the pid whose cgroup leaf is ``leaf`` — the
    python TEST / ADVISORY twin of the shell ``_supervision_satellite_carve``
    (leaf-level, GATE 2: the caller has already admitted the pid through the
    census ownership tiers — GATE 1). NO production caller: the gate is the
    shell predicate; this mirror exists for the twins-agree corpus
    (tests/test_supervision_twins.sh §B2).

    Returns ``(verdict, reason)``: ``("satellite", "qualified")`` (shape A)
    or ``("satellite", "qualified-user-bus")`` (shape B) when the pid IS a
    supervised satellite (the shell carves it out of the owned set), else
    ``("unknown", <reason>)``. Never raises; every refusal fails closed to
    ``unknown``. TWO shapes, cgroup-leaf based, never path-based:

      shape B — user-bus transient: ``leaf == "ensemble-satellite-views@
        <resolved-self-env>.service"`` (anchored, env-scoped; no unit file,
        no PartOf=) → ("satellite", "qualified-user-bus").
      shape A — pre-cutover system-bus unit: leaf ∈ satellite leaf set +
        base-file PartOf=<our unit> → ("satellite", "qualified").

    The decision order mirrors the shell exactly:

      1. non-Linux                              → "non-linux" (no-op)
      2. falsy leaf                             → "cgroup-unreadable"
      3. shape B anchored user-bus leaf match   → "qualified-user-bus"
      4. empty shape-A satellite leaf set       → "no-satellite-leaves"
      5. leaf not in the shape-A leaf set       → "leaf-not-satellite"
      6. no explicit target AND no core leaves  → "no-core-leaves"
      7. unit-file refusals (unit-missing / unit-masked / exotic-alias /
         unit-unreadable / unit-unparsable / partof-in-dropin /
         dropin-relationship-key / dropin-unreadable / exotic-dropin-dir)
      8. explicit target: base PartOf must name it → else
         "partof-target-mismatch"
      9. AUTO: any base PartOf token must be a core leaf → else
         "no-core-partof"

    ``target`` (optional): explicit override; ``None`` resolves
    $SUPERVISION_UNIT then $ENSEMBLE_RESTART_UNIT from ``env`` (``os.environ``
    default). ``unit_dirs`` (optional): explicit dir list; else resolved from
    ``env`` via ``_supervision_effective_unit_dirs``. ``is_linux`` (optional):
    test seam; default ``sys.platform`` starts with "linux".
    """
    e = os.environ if env is None else env
    linux = sys.platform.startswith("linux") if is_linux is None else bool(is_linux)
    if not linux:
        return SUPERVISION_SATELLITE_UNKNOWN, "non-linux"
    if not leaf:
        return SUPERVISION_SATELLITE_UNKNOWN, "cgroup-unreadable"
    # shape B (user-bus transient) first: anchored name == name@<self-env>
    # .service — no unit file, no PartOf=, no core leaves needed.
    if _supervision_satellite_userbus_leaf(leaf, e):
        return SUPERVISION_SATELLITE_VERDICT, "qualified-user-bus"
    patterns = _supervision_satellite_leaf_patterns(e)
    if not patterns:
        return SUPERVISION_SATELLITE_UNKNOWN, "no-satellite-leaves"
    if not _supervision_satellite_leaf_match(leaf, patterns):
        return SUPERVISION_SATELLITE_UNKNOWN, "leaf-not-satellite"
    if target is None:
        target = e.get("SUPERVISION_UNIT") or e.get("ENSEMBLE_RESTART_UNIT") or ""
    if isinstance(core_leaves, str):
        core = core_leaves.split()
    else:
        core = [c for c in core_leaves if c]
    if not target and not core:
        return SUPERVISION_SATELLITE_UNKNOWN, "no-core-leaves"
    dirs = (
        list(unit_dirs)
        if unit_dirs is not None
        else _supervision_effective_unit_dirs(e)
    )
    partof, reason = _supervision_effective_unit(leaf, dirs)
    if reason:
        return SUPERVISION_SATELLITE_UNKNOWN, reason
    if target:
        if target in partof:
            return SUPERVISION_SATELLITE_VERDICT, "qualified"
        return SUPERVISION_SATELLITE_UNKNOWN, "partof-target-mismatch"
    for t in partof:
        if t in core:
            return SUPERVISION_SATELLITE_VERDICT, "qualified"
    return SUPERVISION_SATELLITE_UNKNOWN, "no-core-partof"


def _supervision_launchd_detect(
    install_dir: str, env: dict[str, str] | None = None
) -> tuple[str, str]:
    """Darwin launchd probe — TWINS MIRROR of the shell
    ``_supervision_launchd_detect`` (D2a, promote-full-auto 2026-11-11).

    Returns ``(state, label)``: ``(LAUNCHD_MANAGED, <label>)`` IFF EXACTLY ONE
    job in the gui domain has a ``launchctl print`` dump CONTAINING the
    ``<install>/launcher.sh`` path — a WHOLE-DUMP SUBSTRING match, not an
    argv[1]-realpath parse (F9, mirrored verbatim from the shell twin),
    excluding the watchdog label; otherwise ``(LAUNCHD_NOT_VERIFIED, "")``.
    Unique-match-or-refuse bounds the substring blast radius.

    Advisory-only (the daemon cannot refuse), never raises — every failure
    degrades to LAUNCHD_NOT_VERIFIED. ``LAUNCHCTL_BIN`` / ``ENSEMBLE_LAUNCHD_LABEL``
    / ``LAUNCHD_WATCHDOG_LABEL`` are read from ``env`` (os.environ default);
    the probe is bounded (``_LAUNCHD_PROBE_BUDGET_S``).
    """
    try:
        e = os.environ if env is None else env
        lc = (e.get("LAUNCHCTL_BIN") or "launchctl").strip() or "launchctl"
        if not install_dir:
            return SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED, ""
        if shutil.which(lc) is None:
            return SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED, ""
        try:
            install_real = str(Path(install_dir).resolve())
        except OSError:
            install_real = install_dir
        want = (e.get("ENSEMBLE_LAUNCHD_LABEL") or "").strip()
        watchdog = (e.get("LAUNCHD_WATCHDOG_LABEL") or "com.ensemble.watchdog").strip()
        domain = f"gui/{os.getuid()}"
        try:
            r = subprocess.run(
                [lc, "list"], capture_output=True, text=True,
                timeout=_LAUNCHD_PROBE_BUDGET_S,
            )
        except (OSError, subprocess.SubprocessError):
            return SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED, ""
        if want:
            labels = [want]
        else:
            labels = []
            for line in (r.stdout or "").splitlines():
                parts = line.split()
                if len(parts) >= 3:
                    labels.append(parts[2])
        matches: list[str] = []
        for lbl in labels:
            if not lbl or lbl == watchdog:
                continue
            try:
                rr = subprocess.run(
                    [lc, "print", f"{domain}/{lbl}"], capture_output=True,
                    text=True, timeout=_LAUNCHD_PROBE_BUDGET_S,
                )
            except (OSError, subprocess.SubprocessError):
                continue
            dump = rr.stdout or ""
            if (
                f"{install_real}/launcher.sh" in dump
                or f"{install_dir}/launcher.sh" in dump
            ):
                matches.append(lbl)
        if len(matches) == 1:
            return SUPERVISION_STATE_LAUNCHD, matches[0]
        return SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED, ""
    except Exception:  # noqa: BLE001 — detection must never raise
        return SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED, ""


def _supervision_detect_real(
    env: dict[str, str] | None = None,
) -> SupervisionDetection:
    """Real detector — NEVER raises; every failure path degrades to a
    classified state (fail-toward-script, mirroring ENSEMBLE_SELF_ENV's
    resolution shape at upgrade_tools:199-242).

    Resolution ladder (P1 §2):
      explicit ``ENSEMBLE_SUPERVISION=unit|script``  → wins
      ``0|false|no|off``                            → silent script opt-out
      any other garbage value                       → WARN-once → script
      ``auto`` / unset                              → auto-derive chain:
        non-Linux            → script  (ZERO /proc + /run reads)
        /run/systemd/system absent → script (ZERO /proc reads)
        own-pid cgroup leaf decisive → UNIT_MANAGED / SCOPE_SURVIVOR / script
        unreadable cgroup   → script + WARN-once
      INVOCATION_ID = corroboration ONLY: on disagreement with the cgroup
      state, trust the cgroup + carry a WARN-once note (§0 — it is set for
      transient scopes too, and executor_env strips it).

    Unit-name resolution (P1 §3, only when a unit name is needed):
      env ENSEMBLE_RESTART_UNIT > cgroup-derived (UNIT_MANAGED only).
      The python side NEVER refuses on an unresolved explicit-unit — the
      exit-78 refusal belongs to the shell preflight (scripts/upgrade);
      here the unresolved case is carried as (UNIT_MANAGED, unit="",
      note="unit-unresolved") for the advisory record.

    TWINS DIVERGENCE — no .env rung (M1, review cycle 1; pinned +
    documented, deliberately NOT implemented): the shell twin has a
    THIRD name rung (INSTALL_DIR/.env read directly, pipeline-side);
    this twin resolves env > cgroup ONLY. Rationale: the daemon is
    launcher-started and launcher.sh ``load_env_file`` EXPORTS every
    .env key into the daemon process env, so a .env-sourced
    ENSEMBLE_RESTART_UNIT already reaches the env rung transitively on
    every supported start; a daemon-side .env read would require the
    install-dir ladder (live/demo topology + frozen-binary sandbox)
    re-implemented here — a cyclic import away in upgrade_tools and an
    ambient read of the REAL live install from dev-context tests. A
    boot advisory on a non-launcher start may therefore note
    ``unit-unresolved`` where the shell preflight would resolve via
    .env — advisory-only, never a gate; the exit-78 semantics live in
    the shell preflight either way.
    """
    try:
        e = os.environ if env is None else env
        raw = (e.get("ENSEMBLE_SUPERVISION") or "").strip()
        darwin = sys.platform == "darwin"
        install_dir = (e.get("INSTALL_DIR") or "").strip()

        # ── explicit / opt-out / garbage parsing (ladder top) ─────────────
        if raw:
            low = raw.lower()
            if low in _SUPERVISION_OPT_OUT_FALSES:
                # D2a: opt-out / `script` on Darwin is NOT a legitimate
                # acknowledgement — the shell refuses; the twin carries the
                # refusal-equivalent state + token (never SCRIPT_NOHUP/conforming).
                if darwin:
                    return SupervisionDetection(
                        SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED,
                        mode="launchd",
                        note=(
                            "supervision-unsupervised-declaration-required: "
                            "opt-out/script on Darwin is not a legitimate "
                            "supervision acknowledgement — shell preflight "
                            "refuses (78); never silent-degrade to script"
                        ),
                    )
                return SupervisionDetection(SUPERVISION_STATE_SCRIPT)
            if low == "script":
                if darwin:
                    return SupervisionDetection(
                        SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED,
                        mode="launchd",
                        note=(
                            "supervision-unsupervised-declaration-required: "
                            "mode 'script' on Darwin is not a legitimate "
                            "supervision acknowledgement — shell preflight "
                            "refuses (78); never silent-degrade to script"
                        ),
                    )
                return SupervisionDetection(SUPERVISION_STATE_SCRIPT, mode="script")
            if low == "launchd":
                # D2a: declared launchd — probe on Darwin; on a non-Darwin
                # host the shell refuses (incapable) — carry the equivalent.
                if not darwin:
                    return SupervisionDetection(
                        SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED,
                        mode="launchd",
                        note=(
                            "supervision-launchd-incapable-host: mode 'launchd' "
                            "on a non-Darwin host — shell preflight refuses (78)"
                        ),
                    )
                state, label = _supervision_launchd_detect(install_dir, e)
                if state == SUPERVISION_STATE_LAUNCHD:
                    return SupervisionDetection(
                        SUPERVISION_STATE_LAUNCHD, unit=label, mode="launchd"
                    )
                return SupervisionDetection(
                    SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED,
                    mode="launchd",
                    note=(
                        "supervision-not-verified: no single launchd job "
                        "references the install's launcher.sh — shell "
                        "preflight refuses (78)"
                    ),
                )
            if low == "unit":
                # explicit unit: resolve the NAME (env > cgroup); the
                # daemon cannot refuse (boot advisory) — carry the note.
                unit = (e.get("ENSEMBLE_RESTART_UNIT") or "").strip()
                if not unit and sys.platform == "linux":
                    leaf = _supervision_read_cgroup_leaf(os.getpid())
                    if leaf and leaf.endswith(".service"):
                        unit = leaf
                if unit:
                    return SupervisionDetection(
                        SUPERVISION_STATE_UNIT, unit=unit, mode="unit"
                    )
                return SupervisionDetection(
                    SUPERVISION_STATE_UNIT,
                    unit="",
                    mode="unit",
                    note=(
                        "unit mode explicit but no unit name resolvable "
                        "(env ENSEMBLE_RESTART_UNIT unset; cgroup not "
                        "unit-managed) — shell preflight owns the exit-78 "
                        "refusal"
                    ),
                )
            if low != "auto":
                if darwin:
                    return SupervisionDetection(
                        SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED,
                        mode="launchd",
                        note=(
                            f"supervision-declaration-invalid: garbage "
                            f"ENSEMBLE_SUPERVISION='{raw}' on Darwin — shell "
                            "preflight refuses (78); never silent-degrade"
                        ),
                    )
                return SupervisionDetection(
                    SUPERVISION_STATE_SCRIPT,
                    note=f"garbage ENSEMBLE_SUPERVISION='{raw}' — WARN-once, failing toward script",
                )

        # ── auto-derive chain ─────────────────────────────────────────────
        # D2a: Darwin AUTO probes launchd (never SCRIPT_NOHUP — the incident
        # mechanism). The twin cannot refuse; it reports the refusal-equivalent
        # state + token.
        if darwin:
            state, label = _supervision_launchd_detect(install_dir, e)
            if state == SUPERVISION_STATE_LAUNCHD:
                return SupervisionDetection(
                    SUPERVISION_STATE_LAUNCHD, unit=label, mode="launchd"
                )
            return SupervisionDetection(
                SUPERVISION_STATE_LAUNCHD_NOT_VERIFIED,
                mode="launchd",
                note=(
                    "supervision-not-verified: auto on Darwin could not verify "
                    "a single launchd job for the install's launcher.sh — shell "
                    "preflight refuses (78); never falls through to nohup"
                ),
            )
        if sys.platform != "linux":
            return SupervisionDetection(SUPERVISION_STATE_SCRIPT)
        if not Path("/run/systemd/system").exists():
            return SupervisionDetection(SUPERVISION_STATE_SCRIPT)
        leaf = _supervision_read_cgroup_leaf(os.getpid())
        if not leaf:
            return SupervisionDetection(
                SUPERVISION_STATE_SCRIPT,
                note="cgroup unreadable for own pid — WARN-once, failing toward script",
            )
        state, unit = _supervision_classify_leaf(leaf)

        # ── INVOCATION_ID corroboration (diagnostic ONLY — §0) ───────────
        inv = (e.get("INVOCATION_ID") or "").strip()
        note = ""
        if inv and state != SUPERVISION_STATE_UNIT:
            note = (
                f"INVOCATION_ID present but cgroup leaf '{leaf}' classifies "
                f"{state} — trusting cgroup (§0: transient scopes mint "
                "INVOCATION_ID too)"
            )
        elif not inv and state == SUPERVISION_STATE_UNIT:
            note = (
                f"UNIT_MANAGED (leaf '{leaf}') without INVOCATION_ID in "
                "env — trusting cgroup (§0 corroboration only)"
            )
        mode = "unit" if state == SUPERVISION_STATE_UNIT else "script"
        return SupervisionDetection(state, unit=unit, mode=mode, note=note)
    except Exception as exc:  # noqa: BLE001 — detection must never raise
        logger.warning(
            "upgrade_journal: _supervision_detect_real swallowed exception — "
            "degrading to script: %s: %s",
            type(exc).__name__, exc,
        )
        return SupervisionDetection(SUPERVISION_STATE_SCRIPT)


# Test seam (mirrors ``_service_detect_fn``, the executor-unit detector):
# tests inject a stub returning a
# deterministic SupervisionDetection; production calls the real detector.
_supervision_detect_fn: Callable[
    [dict[str, str] | None], SupervisionDetection
] = _supervision_detect_real

# Compute-once-per-process memo. The ladder is pure observation (no disk
# writes) and the daemon's supervision state cannot change within a
# process lifetime (a unit↔nohup switch IS a process switch), so one
# classification per boot is correct. Tests bypass the memo by calling
# ``_supervision_detect_real`` / the seam directly (same pattern the scope
# pins use); ``_supervision_reset_memo()`` clears it for test hygiene.
_SUPERVISION_MEMO: SupervisionDetection | None = None


def supervision_detect(env: dict[str, str] | None = None) -> SupervisionDetection:
    """Memoized classification for in-daemon consumers (boot advisory).
    First call wins regardless of ``env`` — ``env`` is a seam/testing
    override; production callers pass nothing and read os.environ."""
    global _SUPERVISION_MEMO
    if _SUPERVISION_MEMO is None:
        _SUPERVISION_MEMO = _supervision_detect_fn(env)
    return _SUPERVISION_MEMO


def _supervision_reset_memo() -> None:
    """Test hygiene: clear the compute-once memo."""
    global _SUPERVISION_MEMO
    _SUPERVISION_MEMO = None


# ── Declared×verified outcome mapping (Amendment #1 delta A1, 2026-09-29) ────
#
# NAMED outcome classes for the declared-mode × verified-state matrix
# (section comment above holds the full table + named topologies). Pure
# function: no I/O, never raises, returns a fail-closed ``fault`` for any
# unknown input. TWINS-PINNED: ``supervision_map_outcome`` in
# scripts/upgrade/lib.sh implements the IDENTICAL cell-for-cell table
# (outcome names AND reason strings byte-identical) — the P5
# twins-agree drift-guard test pins this. Do not "DRY" them into one side.
#
# Behavior-preserving by construction: this function NAMES existing
# outcomes; it does not gate, refuse, warn, or journal anything. The
# runtime paths (exit-78 preflight refusal, WARN-once degradeds,
# DUAL_FIGHT halt) predate A1 and are untouched.

# Outcome vocabulary (twins-pinned with the shell twin's literals).
SUPERVISION_OUTCOME_CONFORMING = "conforming"
SUPERVISION_OUTCOME_DEGRADED = "degraded"
SUPERVISION_OUTCOME_FAULT = "fault"


class SupervisionOutcome(NamedTuple):
    """One declared×verified mapping verdict.

    ``outcome`` — conforming | degraded | fault
    ``reason``  — short human-readable cell reason (twins-pinned
                  byte-identical with the shell twin)
    """

    outcome: str
    reason: str


def supervision_outcome(
    declared: str, verified: str, unit: str = ""
) -> SupervisionOutcome:
    """Map (declared mode, verified state[, unit name]) → named outcome.

    ``declared`` — "unit" | "script" | "auto" (the ENSEMBLE_SUPERVISION
                   vocabulary; the detector's resolved ``mode`` may also be
                   passed — see RESOLVED-MODE EQUIVALENCE, section comment)
    ``verified`` — SCRIPT_NOHUP | UNIT_MANAGED | SCOPE_SURVIVOR |
                   DUAL_FIGHT (the classifier / dualfight vocabulary)
    ``unit``     — resolved unit name; ONLY consulted for
                   declared=unit × verified=UNIT_MANAGED, where an EMPTY
                   name is the reachable exit-78 arm (explicit unit,
                   nothing resolvable) and names the cell ``fault``.

    Cell-for-cell table (mirrors the section comment; the twins-pinned
    shell twin ``supervision_map_outcome`` agrees on every cell):

      script × SCRIPT_NOHUP  → conforming  (SCRIPT MODE healthy)
      script × UNIT_MANAGED  → degraded    (decl-mismatch; UNREACHABLE today)
      script × SCOPE_SURVIVOR→ degraded    (WARN + self-heal at next promote)
      unit   × UNIT_MANAGED  → conforming with a name, fault without
                               (exit-78 arm; never silent-degrade)
      unit   × else          → fault       (never silent-degrade)
      auto   × SCRIPT_NOHUP  → conforming  (verification deferred, confirmed)
      auto   × UNIT_MANAGED  → conforming  (P4 adoption signal)
      auto   × SCOPE_SURVIVOR→ degraded    (WARN + self-heal at next promote)
      any    × DUAL_FIGHT    → fault       (halt-loud)
      unknown × anything     → fault       (fail-closed)
    """
    dec = (declared or "").strip().lower()
    ver = (verified or "").strip()

    if ver == SUPERVISION_STATE_DUALFIGHT:
        return SupervisionOutcome(
            SUPERVISION_OUTCOME_FAULT,
            "two masters live (unit active/armed while owned pids or "
            "port-holder sit outside it) — halt-loud",
        )
    if dec == "script":
        if ver == SUPERVISION_STATE_SCRIPT:
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_CONFORMING,
                "script topology declared and verified (SCRIPT MODE — "
                "launcher lineage self-respawns)",
            )
        if ver == SUPERVISION_STATE_UNIT:
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_DEGRADED,
                "declaration mismatch: script declared but unit-managed "
                "reality — latent two-masters hazard (unreachable today: "
                "explicit script never verifies the cgroup)",
            )
        if ver == SUPERVISION_STATE_SCOPE:
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_DEGRADED,
                "scope survivor under script declaration: WARN-once + "
                "self-heals at next promote with a unit configured",
            )
        if ver == SUPERVISION_STATE_LAUNCHD:
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_DEGRADED,
                "declaration mismatch: script declared but launchd reality "
                "— latent two-masters hazard (unreachable today: Darwin's "
                "declared script mode refuses before verification)",
            )
    elif dec == "unit":
        if ver == SUPERVISION_STATE_UNIT:
            if unit:
                return SupervisionOutcome(
                    SUPERVISION_OUTCOME_CONFORMING,
                    "service topology declared and verified, unit name "
                    "resolved (SERVICE MODE)",
                )
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_FAULT,
                "unit declared but no unit name resolvable — preflight "
                "refuses (exit 78), never silent-degrade",
            )
        if ver == SUPERVISION_STATE_SCRIPT:
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_FAULT,
                "declaration mismatch: unit declared but script reality "
                "— never silent-degrade (unreachable today: explicit "
                "unit never verifies the cgroup)",
            )
        if ver == SUPERVISION_STATE_SCOPE:
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_FAULT,
                "declaration mismatch: unit declared but scope-survivor "
                "reality — never silent-degrade (unreachable today)",
            )
        if ver == SUPERVISION_STATE_LAUNCHD:
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_FAULT,
                "declaration mismatch: unit declared but launchd reality "
                "— never silent-degrade (unreachable today: Darwin "
                "verification is launchd-only)",
            )
    elif dec == "auto":
        if ver == SUPERVISION_STATE_SCRIPT:
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_CONFORMING,
                "auto defers to verification: script topology confirmed "
                "(today's nohup direct/live-prod shape)",
            )
        if ver == SUPERVISION_STATE_UNIT:
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_CONFORMING,
                "auto defers to verification: unit topology confirmed "
                "(P4 adoption signal)",
            )
        if ver == SUPERVISION_STATE_SCOPE:
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_DEGRADED,
                "scope survivor under auto declaration: WARN-once + "
                "self-heals at next promote with a unit configured",
            )
        if ver == SUPERVISION_STATE_LAUNCHD:
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_CONFORMING,
                "auto defers to verification: launchd topology confirmed "
                "(D2a supervised lane)",
            )
    elif dec == "launchd":
        # A2 (review round 1): the Darwin supervised lane resolves
        # SUPERVISION_MODE=launchd — a HEALTHY verified launchd install had
        # NO cell in either twin and therefore fell through to the
        # fail-closed "unknown declared mode" arm ⇒ the boot advisory
        # journalled outcome=fault for a HEALTHY supervisor. The launchd
        # cells below report the conforming-equivalent state (advisory-only
        # naming — no gate, no refusal).
        if ver == SUPERVISION_STATE_LAUNCHD:
            if unit:
                return SupervisionOutcome(
                    SUPERVISION_OUTCOME_CONFORMING,
                    "launchd topology declared and verified, job label "
                    "resolved (LAUNCHD MODE — the supervisor owns the "
                    "launcher)",
                )
            return SupervisionOutcome(
                SUPERVISION_OUTCOME_FAULT,
                "launchd declared but no job label resolvable — refusing "
                "the whole-domain bootout, never silent-degrade",
            )
        return SupervisionOutcome(
            SUPERVISION_OUTCOME_FAULT,
            "declaration mismatch: launchd declared but non-launchd "
            "reality — never silent-degrade (unreachable today: Darwin "
            "verification is launchd-only)",
        )
    # Unknown declared mode or verified state — fail-closed.
    return SupervisionOutcome(
        SUPERVISION_OUTCOME_FAULT,
        "unknown declared mode or verified state — fail-closed",
    )


# ── User-origin classification (assumption #1 closure — D-FA3.1; verdict §4) ──
# HISTORY: this was a STATIC whitelist (exact "api" + the
# telegram:/webhook:/whatsapp:/discord:/slack: id prefixes). The live-gate
# investigation (dead-lettered job f9309685 →
# .agents/shared/planning/deploy-ownership-fix/gate-bug-final-verdict.md,
# 2026-09-24) proved it DEAD for chat: sources registry.py:948 mints
# "<source_id>:<uid>[:<cid>]" where source_id is the OPERATOR-CHOSEN
# registration id (e.g. "my-discord-bot" — live deployment), so no chat
# source could ever match a platform prefix, every genuine chat nonce
# ceremony was structurally refused at the window factor, and the ONLY
# origin that could arm ("api") was precisely the F2-forgeable one.
#
# Classification is now REGISTRY-BACKED (verdict §4):
#
#   * exact FULL-STRING "api"      — routers/messages.py stamps the literal
#                                    "api" on the HTTP chat path. Full-string
#                                    equality only: a source REGISTERED under
#                                    id "api" mints "api:<uid>", which does
#                                    NOT take this path (it must clear the
#                                    registry like any other source).
#                                    F2 PRECISION (security review round 1):
#                                    vs the old whitelist, the STRING SET
#                                    that can arm via the unauth-loopback
#                                    body.source grows from {"api"} to
#                                    {"api"} ∪ {registered-chat-id
#                                    patterns} — but the CAPABILITY delta
#                                    is ZERO: an attacker able to forge
#                                    body.source could already send the
#                                    exact string "api", so chat-pattern
#                                    strings grant no new power. F2 forging
#                                    itself remains the separately-fenced
#                                    pre-existing exposure (executor env
#                                    allowlist + --f2-verified-closed
#                                    promote gate), not addressed here.
#   * registered chat source       — first segment of the source string
#                                    (source.split(":", 1)[0]; source_id is
#                                    colon-free per models/source.py:36)
#                                    resolves in the sources registry AND its
#                                    daemon-controlled source_type is a chat
#                                    type. source_type is write-once at
#                                    registration (SourceUpdate has no
#                                    source_type field; never
#                                    message-supplied) — the anti-forgery
#                                    invariant. Classification therefore
#                                    reads REGISTRY METADATA ONLY.
#   * everything else FAILS CLOSED — unregistered ids, deregistered sources,
#                                    registry unavailable/raising, and the
#                                    reserved internal lanes
#                                    (internal_agent:*, agent:*,
#                                    cascade_resume, scheduler, …) all clear
#                                    the window at the stamp site
#                                    (manager.stamp_user_origin_window).
#                                    Belt-and-suspenders: reserved ids are
#                                    rejected via constants.is_reserved_source
#                                    (single-home check) BEFORE the registry
#                                    lookup, so even a mis-registered id like
#                                    "agent" can never arm.
#                                    Cross-reference (restored — the old
#                                    static-whitelist comment named this):
#                                    the pre-existing else-branch HUMAN
#                                    mis-typing defect at
#                                    instance_messaging.py:1310-1319 is
#                                    DEFERRED, not fixed here; this
#                                    classification is its mitigation and
#                                    gates AT THE TOOL — the mitigation
#                                    still holds (reserved lanes clear the
#                                    window regardless of registry type).
#
# webhook is EXCLUDED from the chat-type set: no WebhookAdapter exists
# (_create_adapter_from_config has no webhook branch — verdict §1); add it
# only when an adapter lands.
#
# whatsapp is the mirror-image case: it IS in the accept set
# (USER_ORIGIN_CHAT_SOURCE_TYPES above) but NO whatsapp adapter exists in
# _create_adapter_from_config (daemon/sources/registry.py:445-537 has no
# whatsapp branch), so the registry lookup for any "whatsapp:*" id always
# misses → classification fails CLOSED ("unregistered"). Dead-but-harmless:
# membership is kept deliberately for FORWARD-COMPAT — a future whatsapp
# adapter arms the gate the moment it registers, with no gate-side edit.
#
# SINGLE SOURCE OF TRUTH: classify_user_origin() is the ONLY classification.
# The stamp site (manager.stamp_user_origin_window), the release_info
# user-origin drift probe (upgrade_tools.py), and the gate refusal token all
# consult it (or user_origin_sources_display()) — no divergent copies.
#
# NOT the same concept as constants.CHAT_SOURCE_PREFIXES ("telegram:",
# "slack:", "discord:" — the jobs_crud/task-repo chat-source WORKER-LANE
# routing set, no whatsapp): this gate set is matched against registry
# source_type VALUES (not id prefixes) and carries whatsapp per the verdict.
# Do NOT dedup the two — different members, different match semantics.
_USER_ORIGIN_EXACT: frozenset[str] = frozenset({"api"})

# The registry source_type values that count as a human chat channel for the
# live-upgrade gate (SourceType members, compared via .value).
USER_ORIGIN_CHAT_SOURCE_TYPES: frozenset[str] = frozenset(
    {"telegram", "slack", "discord", "whatsapp"}
)


def user_origin_sources_display() -> str:
    """Accurate one-line description of what arms the live gate — used in
    refusal reasons and docs. MUST track classify_user_origin; kept adjacent
    so drift is visible in review (the old prefix frozenset lied about what
    arms the gate — it described a dialect no chat source speaks)."""
    types = ", ".join(sorted(USER_ORIGIN_CHAT_SOURCE_TYPES))
    return (
        'exact source "api" (HTTP chat path) + any REGISTERED source whose '
        f"daemon-controlled source_type is one of: {types} "
        "(registry-backed; webhook has no adapter and never arms)"
    )


def classify_user_origin(
    source: str | None,
    registry_get: Callable[[str], Any] | None,
) -> tuple[bool, str]:
    """THE single source of truth for user-origin classification (verdict §4).

    ``registry_get`` is the sources registry lookup (``registry.get``);
    pass ``None`` when no registry exists — then only exact "api" can arm.

    Returns ``(is_user_origin, detail)``. ``detail`` is a short diagnostic
    token (no secrets) safe to embed in gate refusal reasons. Never raises:
    every failure mode fails CLOSED.
    """
    if not isinstance(source, str) or not source:
        return False, "no-source"
    if source in _USER_ORIGIN_EXACT:
        return True, "exact:api"
    # Reserved internal lanes NEVER arm — checked BEFORE the registry so a
    # mis-registered reserved id ("agent", "scheduler", …) cannot arm via
    # registry metadata either. is_reserved_source is the single-home check.
    if is_reserved_source(source):
        return False, "reserved-internal"
    segment = source.split(":", 1)[0]
    if not segment:
        return False, "empty-segment"
    if registry_get is None:
        return False, "registry-unavailable"
    try:
        adapter = registry_get(segment)
    except Exception as exc:  # noqa: BLE001 — fail-closed on any registry fault
        return False, f"registry-error:{type(exc).__name__}"
    if adapter is None:
        return False, "unregistered"
    st = getattr(adapter, "source_type", None)
    st_value = getattr(st, "value", st)  # SourceType enum → plain str
    if not isinstance(st_value, str) or st_value not in USER_ORIGIN_CHAT_SOURCE_TYPES:
        # Detail-token rendering is deliberately BOUNDED (security review
        # round 1, MINOR-1). The common case is a non-chat STRING — render
        # it repr-style, capped at 40 chars (keeps 'scheduler' / 'webhook'
        # refusal tokens distinguishable). Any NON-string value renders as
        # its TYPE NAME only: a bare {st_value!r} would leak enum class
        # names ("SourceType.discord") and, for default-repr pathological
        # objects, memory addresses into gate refusal reasons. The length
        # cap also bounds adversarially long values. Classification is
        # unaffected: this branch has already failed CLOSED.
        if isinstance(st_value, str):
            rendered = repr(st_value[:40])
        else:
            rendered = type(st_value).__name__[:40]
        return False, f"source-type-not-chat:{rendered}"
    return True, f"registered-chat:{st_value}"


def is_user_origin_source(
    source: str | None,
    registry_get: Callable[[str], Any] | None = None,
) -> bool:
    """Boolean convenience wrapper over :func:`classify_user_origin`.

    The stamp site (manager) passes its registry's ``get``; registry-less
    callers get exact-"api"-only semantics (fail-closed)."""
    ok, _ = classify_user_origin(source, registry_get)
    return ok
