#!/usr/bin/env python3
"""journal_read.py — O(N) read-side twin for the upgrade journal.

Read-only helper for ``scripts/upgrade/lib.sh``. It replaces the three
per-character bash scans that made the 2026-10-28 promote preflight spin for
37 minutes on a 455,783-byte journal (``journal_read`` =
O(N^2) balance scan, ``journal_update`` = O(N^2) value scanner,
``_json_sub`` = O(N^2) bracket counter).

Why this file exists and why it is separate from ``journal_splice.py``
----------------------------------------------------------------------
``journal_splice.py`` is the *write* helper; it refuses any path under the
live install unless the pipeline lock is held (``:549-:560``) and refuses a
missing journal (``:564-:568``).  The read path has no such policy: three of
its callers run with no lock at all (``status.sh``) or BEFORE the lock is
acquired (``rollback.sh``, ``restart.sh``).  Routing reads through the write
helper would re-open a mutation-verified refusal surface for zero incident
value, so the read path gets its own file, its own policy and its own thin
path resolver (the shell passes the path in; nothing is derived here).

Three algorithms, four verbs
----------------------------
The three bash constructs this file replaces are NOT the same state machine
and must not be unified (plan phase1 D1-12 / A16 / R-N3):

``verify``  string-AWARE brace/bracket/quote balance scan (``journal_read``)
``sub``     string-NAIVE first-occurrence bracket counter (``_json_sub``)
``subq``    string/depth-AWARE anchored bracket counter (``_json_sub_quoted``)
``update``  string-NAIVE first-match value consumer + 2-byte escape skip
            (``journal_update``)

Sharing the string-aware machine across them CHANGES the extraction set
(e.g. ``_json_sub`` today *is* redirected by a bracket that sits inside a
string value -- that is BASE behaviour).

``subq`` is the ANCHORED SIBLING of ``sub`` (the ``_json_field_quoted``
precedent in lib.sh): the key matches ONLY as a direct member key of the
ROOT object -- depth 1, outside any string literal -- so a key token
embedded in a history detail string is NEVER a match.  The VALUE
extraction is string-AWARE (a brace/bracket inside a string value does
not move the depth; ``sub``'s naive walk truncates/over-extracts there and
stays byte-identical -- ``subq`` has no BASE contract).  The live
2026-12-13 incident (r-20261213-080911-41ac) is the why: the first
``pending_op`` token in the journal sat inside a history detail string
ahead of the real top-level key, the naive anchor landed there, the
executor read "nothing armed" and refused (exit 78) with a valid restart
armed.

``verdict`` is NEW (plan §3.1, the shared cross-family verdict vocabulary).
It is not a fourth algorithm: it runs the REAL JSON parse of the longest
valid prefix (byte-tolerant) and classifies the document into ONE of the
five shared tokens.  ``verify`` now derives its exit code from that same
verdict, so the two verbs can never disagree about the same bytes.

The stdout contract: bash command-substitution emulation
--------------------------------------------------------
``journal_read``'s stdout is not the raw file.  It is the bytes bash holds
after ``json="$(cat "$jp")"``:

* every NUL byte is DROPPED (bash cannot store NUL in a string; it prints
  ``warning: command substitution: ignored null byte in input``), and
* ALL trailing newlines are stripped.

Every real journal ends in exactly one newline (``journal_write``'s
``printf '%s\\n'``), so a raw-dump helper fails stdout parity on every real
journal.  ``verify`` therefore prints the PROCESSED bytes and computes its
verdict over those same bytes -- which is also why the NUL-adjacent-to-
backslash case (``{"a":"x\\<NUL>"}``) is REFUSED here exactly as BASE
refuses it, while a raw-byte scan would accept it (corpus row G5).

Exit codes
----------
``0``  ok (stdout carries the answer)
``1``  authoritative refusal (absent / unreadable / empty / malformed /
       not-found) -- the shell's ``journal_read`` maps this to its own rc 1
``2``  helper UNUSABLE (unexpected internal error, unsupported interpreter)
       -- the shell falls back to the legacy bash walk (never a refusal)
``3``  ``update``: the field is absent (BASE's "field not found" warn)
``4``  ``update``: the splice produced nothing (BASE's "splice failed" warn)

``verdict`` (plan §3.1): stdout carries EXACTLY one token + "\n" -- ``ok``,
``ok-with-trailing-bytes``, ``truncated``, ``unbalanced`` or ``unavailable``.
Its rc is 0 for every CONTENT verdict and 2 for ``unavailable`` (the
validator could not run => the verdict is UNKNOWN).  ``verify`` maps the
same verdict onto its own rc vocabulary: 0 for {ok, ok-with-trailing-bytes}
(the trailing class also emits a LOUD stderr warning), 1 for {truncated,
unbalanced} and for an absent/empty/unreadable journal, 2 when the helper
itself is unusable.  THE TOKEN -- not the rc -- is the cross-family parity
surface.

Python 3.7+ stdlib only, no imports outside the stdlib: the same floor as
``journal_splice.py`` (``_splice_python_floor_probe``).  The file is
deliberately byte-oriented: every character that is semantically significant
to any of the three algorithms is ASCII, and a UTF-8 continuation byte is
always >= 0x80, so a byte scan is equivalent to bash's character scan on
valid multibyte input; on invalid input bash treats each invalid byte as one
character, which is what a byte scan does too.  The one char-vs-byte cell
(``journal_update``'s 2-character escape skip) is behaviourally identical
for the same reason: the skipped bytes can only be continuation bytes, which
can never be a quote.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, NamedTuple, Optional, Tuple

__version__ = "1.1.0"

# The bash warning class for a dropped NUL byte (matched on class/prefix --
# bash's own wording varies by version; this host emits
# "...ignored null byte in input").
NUL_WARNING = "warning: command substitution: ignored null byte in input"

# bash's [[:space:]] class (the leading-whitespace trim in journal_update /
# _json_sub).  bash's definition is fixed: space, \t, \n, \v, \f, \r.
WHITESPACE = b" \t\n\v\f\r"

CH_LBRACE = 0x7B
CH_RBRACE = 0x7D
CH_LBRACK = 0x5B
CH_RBRACK = 0x5D
CH_QUOTE = 0x22
CH_BACKSLASH = 0x5C
CH_COLON = 0x3A


def _warn_prefix() -> str:
    """Reproduce lib.sh's ``_warn`` prefix byte-for-byte.

    ``_warn`` is: printf '%s[%s]: WARN: %s\\n' "$LOG_TAG" "${UP_TARGET:-lib}" "$*"
    so a warning emitted here is indistinguishable from one emitted by the
    shell function (which is what the parity corpus asserts).
    """
    tag = os.environ.get("LOG_TAG") or ""
    target = os.environ.get("UP_TARGET") or "lib"
    return "%s[%s]: WARN: " % (tag, target)


def _warn(msg: str) -> None:
    sys.stderr.write(_warn_prefix() + msg + "\n")
    sys.stderr.flush()


class _Unusable(Exception):
    """The helper cannot answer authoritatively -> the shell falls back."""


# ── shared I/O helpers (no algorithm lives here) ──────────────────────────────


def _read_processed(path: str) -> bytes | None:
    """Read the journal ONCE and return the bytes bash would hold.

    Single read by construction (plan D1-16): a second read could straddle
    the writer's atomic temp+rename replace and yield an inconsistent pair.
    Returns ``None`` when the file cannot be read (BASE: ``cat`` failed ->
    silent rc 1).
    """
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return None
    if b"\x00" in raw:
        sys.stderr.write(NUL_WARNING + "\n")
        sys.stderr.flush()
        raw = raw.replace(b"\x00", b"")
    # $(cat) strips every trailing newline, not just one.
    return raw.rstrip(b"\n")


def _strip_leading_ws(buf: bytes) -> bytes:
    i = 0
    n = len(buf)
    while i < n and buf[i] in WHITESPACE:
        i += 1
    return buf[i:]


# ── verb 1: verify — string-AWARE balance scan (journal_read) ────────────────


def _balance_scan(data: bytes) -> bool:
    """Byte-level port of lib.sh's journal_read state machine.

    The algorithm is reproduced term for term (``ob/cb/os/cs/in_str/esc``):
    a leading backslash consumes the NEXT character while inside a string; a
    quote toggles string state; braces/brackets are counted only outside a
    string.  Returns True when the journal is balanced.
    """
    ob = cb = os_ = cs = 0
    in_str = 0
    esc = 0
    for c in data:
        if esc:
            esc = 0
            continue
        if c == CH_BACKSLASH:
            if in_str:
                esc = 1
            continue
        if c == CH_QUOTE:
            in_str = 1 - in_str
            continue
        if in_str:
            continue
        if c == CH_LBRACE:
            ob += 1
        elif c == CH_RBRACE:
            cb += 1
        elif c == CH_LBRACK:
            os_ += 1
        elif c == CH_RBRACK:
            cs += 1
    return ob == cb and os_ == cs and in_str == 0


# ── the shared verdict vocabulary (plan §3.1) ───────────────────────────────
#
# FIVE tokens, identical in every family (this helper, the daemon lane, and
# the launcher lane's structural equivalent).  THE TOKEN — never the exit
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
VERDICT_OK = "ok"
VERDICT_OK_TRAILING = "ok-with-trailing-bytes"
VERDICT_TRUNCATED = "truncated"
VERDICT_UNBALANCED = "unbalanced"
VERDICT_UNAVAILABLE = "unavailable"

VERDICT_TOKENS = (
    VERDICT_OK,
    VERDICT_OK_TRAILING,
    VERDICT_TRUNCATED,
    VERDICT_UNBALANCED,
    VERDICT_UNAVAILABLE,
)

# JSON's insignificant whitespace (RFC 8259): space, tab, LF, CR.  The
# whitespace BEFORE a value is skipped by the parse; the whitespace AFTER a
# value is insignificant too (see ``verdict_for_bytes``).
_JSON_WS = " \t\n\r"


class VerdictResult(NamedTuple):
    """One verdict: the token plus its machine-readable detail."""

    token: str
    detail: Dict[str, Any]


def _eof_in_string(data: bytes) -> bool:
    """True when the document ends WHILE INSIDE A string literal (plan §3.1 P3).

    The escape/quote rules are the SAME ones ``_balance_scan`` implements (a
    backslash inside a string consumes the next byte; a quote toggles the
    string state).  This scanner answers only the string-state question, so
    the brace counting stays in ONE place (``_balance_scan``).  The two loops
    are deliberately NOT merged: ``_balance_scan``'s body is a pinned
    construct (the anchor index and the mutation matrix reference it
    verbatim) and must not be refactored into another state machine.
    """
    in_str = 0
    esc = 0
    for c in data:
        if esc:
            esc = 0
        elif c == CH_BACKSLASH and in_str:
            esc = 1
        elif c == CH_QUOTE:
            in_str = 1 - in_str
    return bool(in_str)


def _longest_valid_prefix(data: bytes) -> Optional[Tuple[Any, int]]:
    """Parse the LONGEST VALID PREFIX of ``data`` as a JSON value.

    Returns ``(value, end_offset_in_bytes)`` when a complete JSON value sits
    at the HEAD of the document, else ``None``.

    * BYTE-TOLERANT: the bytes are decoded with ``surrogateescape`` so an
      invalid-UTF-8 byte inside a string does not REFUSE the document.  The
      bash scanner tolerates it (corpus row ``11-invalid-utf8``); a naive
      ``json.loads`` on the raw bytes would refuse it and break the
      cross-family parity on the plan's own corpus (plan §5.2 C2/C3).
    * NO BACKWARDS SCAN: the value must START at the head of the document.
      Scanning backwards for a nested value would report a trailing-bytes
      verdict on the ``1`` of ``{"a":1,}`` (corpus row 13) — a torn document
      would masquerade as a complete one.
    * A single trailing newline is NOT trailing bytes: the processed-bytes
      domain already strips trailing newlines (corpus row G5 pins that the
      verdict domain is the PROCESSED bytes).
    """
    text = data.decode("utf-8", "surrogateescape")
    idx = 0
    n = len(text)
    while idx < n and text[idx] in _JSON_WS:
        idx += 1
    if idx >= n:
        return None
    try:
        value, end = json.JSONDecoder().raw_decode(text, idx)
    except (ValueError, RecursionError):
        # ValueError == json.JSONDecodeError (the document is not a complete
        # value); RecursionError == a pathologically nested document (treat
        # it as "no complete parse" instead of unwinding the caller).
        return None
    # Translate the character offset back to a byte offset: the
    # surrogateescape round-trip is exact, so the two agree byte for byte.
    end_bytes = len(text[:end].encode("utf-8", "surrogateescape"))
    return value, end_bytes


def verdict_for_bytes(data: bytes) -> VerdictResult:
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
    parsed = _longest_valid_prefix(data)
    if parsed is not None:
        _value, end = parsed
        trailing = data[end:]
        # Insignificant whitespace AFTER the value is not trailing bytes
        # (JSON allows it; the processed-bytes domain already removed the
        # trailing newlines).
        trimmed = trailing.rstrip(WHITESPACE)
        if not trimmed:
            return VerdictResult(VERDICT_OK, {"valid_prefix_bytes": end})
        return VerdictResult(
            VERDICT_OK_TRAILING,
            {
                "valid_prefix_bytes": end,
                "trailing_bytes": len(trimmed),
                "trailing_first": trimmed[0],
                "trailing_last": trimmed[-1],
            },
        )
    if _eof_in_string(data):
        return VerdictResult(
            VERDICT_TRUNCATED,
            {"reason": "eof-inside-string", "valid_prefix_bytes": 0},
        )
    if not _balance_scan(data):
        return VerdictResult(
            VERDICT_UNBALANCED,
            {"reason": "structural-imbalance", "valid_prefix_bytes": 0},
        )
    return VerdictResult(
        VERDICT_TRUNCATED,
        {"reason": "no-complete-parse", "valid_prefix_bytes": 0},
    )


def verdict_for_path(path: str) -> VerdictResult:
    """The shared verdict for a journal FILE (P1 is decided here).

    An absent/unreadable file => ``unavailable`` (the validator could not
    obtain a document => the verdict is UNKNOWN, never a content verdict).
    """
    data = _read_processed(path)
    if data is None:
        return VerdictResult(VERDICT_UNAVAILABLE, {"reason": "unreadable"})
    return verdict_for_bytes(data)


def _trailing_report(path: str, detail: Dict[str, Any]) -> str:
    """The LOUD trailing-bytes report (count + first/last trailing bytes)."""
    count = int(detail.get("trailing_bytes", 0))
    first = int(detail.get("trailing_first", 0))
    last = int(detail.get("trailing_last", 0))
    prefix = int(detail.get("valid_prefix_bytes", 0))
    return (
        "journal at %s has TRAILING BYTES after a complete JSON value "
        "(%d byte(s); first=0x%02x last=0x%02x; valid prefix=%d byte(s)) — "
        "the journal is TORN (F1 class): tolerated on READ, NEVER a write target"
        % (path, count, first, last, prefix)
    )


def cmd_verify(path: str) -> int:
    data = _read_processed(path)
    if data is None:
        return 1
    if not data:
        _warn("journal at %s is EMPTY (torn write?) — refusing to trust it" % path)
        return 1
    verdict = verdict_for_bytes(data)
    if verdict.token == VERDICT_OK:
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
        return 0
    if verdict.token == VERDICT_OK_TRAILING:
        # TOLERATED on read, LOUDLY: the valid prefix parsed, but bytes
        # follow it.  The stdout contract is unchanged (the PROCESSED bytes,
        # byte for byte) so the shell's ``$(journal_read)`` keeps seeing
        # exactly what is on disk — the tear is reported on stderr.
        _warn(_trailing_report(path, verdict.detail))
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
        return 0
    _warn(
        "journal at %s is MALFORMED (torn write: unbalanced json) — refusing to trust it"
        % path
    )
    return 1


def cmd_verdict(path: str) -> int:
    """``verdict <journal_path>`` — the shared verdict TOKEN surface.

    stdout: EXACTLY one token + "\\n" (nothing else).  rc 0 for any content
    verdict, rc 2 when the validator could not run (``unavailable``).
    Diagnostics go to stderr only.
    """
    verdict = verdict_for_path(path)
    if verdict.token == VERDICT_OK_TRAILING:
        _warn(_trailing_report(path, verdict.detail))
    elif verdict.token == VERDICT_UNAVAILABLE:
        _warn(
            "journal at %s could not be READ — the verdict is UNKNOWN "
            "(unavailable; never reported as a content verdict)" % path
        )
    sys.stdout.write(verdict.token + "\n")
    sys.stdout.flush()
    return 0 if verdict.token != VERDICT_UNAVAILABLE else 2


# ── verb 2: sub — string-NAIVE bracket counter (_json_sub) ───────────────────


def _json_sub(data: bytes, key: str) -> bytes | None:
    """Port of lib.sh's ``_json_sub``: string-NAIVE, first occurrence.

    A ``}``/``]`` inside a string value still decrements the depth -- that is
    BASE behaviour and is pinned (plan D1-12).  Returns the raw ``{...}`` /
    ``[...]`` slice or ``None``.
    """
    needle = key.encode("utf-8", "surrogateescape")
    at = data.find(needle)
    if at < 0:
        return None
    rest = data[at + len(needle):]
    colon = rest.find(b":")
    if colon < 0:
        # `${rest#*:}` leaves the string untouched when there is no colon.
        pass
    else:
        rest = rest[colon + 1:]
    rest = _strip_leading_ws(rest)
    if not rest or rest[0] not in (CH_LBRACE, CH_LBRACK):
        return None
    depth = 0
    out = bytearray()
    for c in rest:
        if c == CH_LBRACE or c == CH_LBRACK:
            depth += 1
        elif c == CH_RBRACE or c == CH_RBRACK:
            depth -= 1
            out.append(c)
            if depth == 0:
                return bytes(out)
            continue
        out.append(c)
    return None


def cmd_sub(key: str) -> int:
    data = sys.stdin.buffer.read()
    got = _json_sub(data, key)
    if got is None:
        return 1
    sys.stdout.buffer.write(got)
    sys.stdout.buffer.flush()
    return 0


# ── verb 2b: subq — string/depth-AWARE ANCHORED bracket counter ─────────────
#
# The anchored sibling of ``sub`` (lib.sh ``_json_sub_quoted``; the
# ``_json_field_quoted`` precedent).  Two differences from ``sub``, and
# ONLY two:
#
#   ANCHOR   the key matches ONLY as a direct member key of the ROOT
#            object: the candidate must start at a quote that sits OUTSIDE
#            any string literal at depth 1.  A key token inside a string
#            value (a history detail) or nested at depth > 1 is NEVER a
#            match -- that is the whole point of the verb (the 2026-12-13
#            poison-row incident).
#   ARGV     the caller passes the FULL quoted key form INCLUDING the
#            colon (e.g. ``"pending_op":``), so the token is matched
#            literally and the value starts right after it.
#
# The VALUE extraction is string-AWARE (house gate M4): a brace/bracket
# INSIDE a string value does not move the depth and a backslash inside a
# string escapes the next byte, so the value is extracted BALANCED with no
# dependency on the writer's field order.  (``sub``'s naive walk truncates
# at an in-string ``}``/``]`` and over-extracts at an in-string ``{``/``[``;
# that BASE behaviour is untouched -- ``_json_sub``'s body is a pinned BASE
# construct.)  Absent at the top level => ``None`` (the shell sees rc 1, the
# SAME absent/null answer ``sub`` yields for a missing key).  A top-level key
# whose value is not a container (``null`` / a scalar) => ``None`` as well
# (again ``sub``'s answer).  DUPLICATE top-level keys: the FIRST depth-1
# occurrence decides (M5).


def _split_qkey(qkey: str) -> bytes | None:
    """The quoted key NAME of the caller's ``"key":`` form (bytes), or None.

    The qkey is normalized the way JSON whitespace allows: trailing
    whitespace after the colon and whitespace between the closing quote and
    the colon are both tolerated, so ``"key":``, ``"key" :`` and
    ``"key"  :`` all yield the same key name.  The naive ``sub`` verb is NOT
    affected (it takes the bare key, unchanged).
    """
    qk = qkey.rstrip(" \t\n\r")
    if not qk.endswith(":"):
        return None
    qk = qk[:-1].rstrip(" \t\n\r")
    if len(qk) < 2 or not qk.startswith('"') or not qk.endswith('"'):
        return None
    return qk.encode("utf-8", "surrogateescape")


def _json_sub_quoted(data: bytes, qkey: str) -> bytes | None:
    """Anchored ``sub``: direct member key of the ROOT object only.

    ``qkey`` is the full quoted key form with its colon (``"key":``; a
    ``"key" :`` spelling is tolerated — JSON whitespace before the colon).
    The anchor scan tracks in-string state (backslash escapes) and ``{``/``[``
    nesting depth; the key is only considered at depth 1 outside a string.
    Returns the raw ``{...}`` / ``[...]`` slice or ``None``.
    """
    qname = _split_qkey(qkey)
    if not qname:
        return None
    in_str = 0
    esc = 0
    depth = 0
    i = 0
    n = len(data)
    while i < n:
        c = data[i]
        if esc:
            esc = 0
            i += 1
            continue
        if c == CH_BACKSLASH:
            if in_str:
                esc = 1
            i += 1
            continue
        if c == CH_QUOTE:
            if not in_str and depth == 1 and data.startswith(qname, i):
                j = i + len(qname)
                while j < n and data[j] in WHITESPACE:
                    j += 1
                if j < n and data[j] == CH_COLON:
                    rest = _strip_leading_ws(data[j + 1:])
                    if not rest or rest[0] not in (CH_LBRACE, CH_LBRACK):
                        return None
                    # the VALUE extraction — string-AWARE (house gate M4):
                    # a brace/bracket INSIDE a string value must not move the
                    # depth. The naive `sub` walk truncates at an in-string
                    # `}`/`]` and over-extracts (=> absent) at an in-string
                    # `{`/`[`; that BASE behaviour stays byte-identical in
                    # `sub` / `_json_sub_legacy`. This NEW verb has no BASE
                    # contract, so it extracts the BALANCED value honestly —
                    # no dependency on PendingOp.to_json() field order.
                    out = bytearray()
                    sub_depth = 0
                    in_val_str = 0
                    val_esc = 0
                    for vc in rest:
                        out.append(vc)
                        if val_esc:
                            val_esc = 0
                            continue
                        if in_val_str and vc == CH_BACKSLASH:
                            val_esc = 1
                            continue
                        if vc == CH_QUOTE:
                            in_val_str = 1 - in_val_str
                            continue
                        if in_val_str:
                            continue
                        if vc == CH_LBRACE or vc == CH_LBRACK:
                            sub_depth += 1
                        elif vc == CH_RBRACE or vc == CH_RBRACK:
                            sub_depth -= 1
                            if sub_depth == 0:
                                return bytes(out)
                    return None
            in_str = 1 - in_str
            i += 1
            continue
        if in_str:
            i += 1
            continue
        if c == CH_LBRACE or c == CH_LBRACK:
            depth += 1
        elif c == CH_RBRACE or c == CH_RBRACK:
            depth -= 1
        i += 1
    return None


def cmd_subq(qkey: str) -> int:
    # ARGV SHAPE: the full quoted key form including the trailing colon.
    # A malformed qkey is an argv bug, not a content answer -> rc 2 (the
    # shell's helper-unusable lane; its own legacy fallback validates the
    # same shape and refuses too).
    if _split_qkey(qkey) is None:
        sys.stderr.write(
            "journal_read.py: subq: qkey must be the full quoted key form "
            "with its colon (e.g. '\"pending_op\":'); got %r\n" % (qkey,)
        )
        return 2
    data = sys.stdin.buffer.read()
    got = _json_sub_quoted(data, qkey)
    if got is None:
        return 1
    sys.stdout.buffer.write(got)
    sys.stdout.buffer.flush()
    return 0


# ── verb 3: update — string-NAIVE value consumer (journal_update) ────────────


def _splice_value(data: bytes, field: str, raw: str) -> bytes:
    """Port of lib.sh's ``journal_update`` splice.

    ``head`` is the prefix up to AND INCLUDING the LAST ``"field"``
    occurrence (``${rest%*"field"*}"field"``); ``rest`` resumes after the
    FIRST occurrence (``${rest#*"field"}``), then after the first ``:``.
    The value is consumed by a string-naive scan: a quoted value is skipped
    with a 2-byte escape skip; anything else is bracket-depth consumed, and a
    top-level ``,`` ends it.

    The duplicate-key asymmetry (head at the LAST occurrence, value scan at
    the FIRST) is BASE behaviour and is pinned as BASE-BUG-PRESERVING:
    ``{"x":10,"b":2,"x":20}`` + ``update x 99`` ->
    ``{"x":10,"b":2,"x":99,"b":2,"x":20}``.  A "fix" would be a behaviour
    change on the read-modify-write path of a safety-critical script.
    """
    needle = b'"' + field.encode("utf-8", "surrogateescape") + b'"'
    first = data.find(needle)
    if first < 0:
        return None
    last = data.rfind(needle)
    head = data[:last] + needle
    rest = data[first + len(needle):]
    colon = rest.find(b":")
    if colon >= 0:
        rest = rest[colon + 1:]
    rest = _strip_leading_ws(rest)

    if rest[:1] == b'"':
        rest = rest[1:]
        i = 0
        n = len(rest)
        while i < n:
            c = rest[i]
            if c == CH_BACKSLASH:
                i += 2          # ${rest:2} -- 2 characters, all ASCII-skippable
                continue
            if c == CH_QUOTE:
                i += 1
                break
            i += 1
        rest = rest[i:]
    else:
        depth = 0
        i = 0
        n = len(rest)
        while i < n:
            c = rest[i]
            if c == CH_LBRACE or c == CH_LBRACK:
                depth += 1
            elif c == CH_RBRACE or c == CH_RBRACK:
                if depth == 0:
                    break
                depth -= 1
            elif c == 0x2C:      # ','
                if depth == 0:
                    break
            i += 1
        rest = rest[i:]

    return head + b":" + raw.encode("utf-8", "surrogateescape") + rest


def cmd_update(field: str, raw: str) -> int:
    data = sys.stdin.buffer.read()
    out = _splice_value(data, field, raw)
    if out is None:
        return 3
    if not out:
        return 4
    sys.stdout.buffer.write(out)
    sys.stdout.buffer.write(b"\x1f")     # sentinel: survives $( ) newline strip
    sys.stdout.buffer.flush()
    return 0


# ── CLI ──────────────────────────────────────────────────────────────────────

_USAGE = (
    "usage: journal_read.py verify <journal_path>\n"
    "       journal_read.py verdict <journal_path>\n"
    "       journal_read.py sub <key>            < json\n"
    "       journal_read.py subq <\"key\":>       < json\n"
    "       journal_read.py update <field> <raw> < json\n"
    "       journal_read.py --probe\n"
)


def main(argv: list[str]) -> int:
    if not argv:
        sys.stderr.write(_USAGE)
        return 2
    op = argv[0]
    if op == "--probe":
        sys.stdout.write("journal_read.py %s python %s\n" % (__version__, sys.version.split()[0]))
        return 0
    if op == "verify":
        if len(argv) != 2:
            sys.stderr.write(_USAGE)
            return 2
        return cmd_verify(argv[1])
    if op == "verdict":
        if len(argv) != 2:
            sys.stderr.write(_USAGE)
            return 2
        return cmd_verdict(argv[1])
    if op == "sub":
        if len(argv) != 2:
            sys.stderr.write(_USAGE)
            return 2
        return cmd_sub(argv[1])
    if op == "subq":
        if len(argv) != 2:
            sys.stderr.write(_USAGE)
            return 2
        return cmd_subq(argv[1])
    if op == "update":
        if len(argv) != 3:
            sys.stderr.write(_USAGE)
            return 2
        return cmd_update(argv[1], argv[2])
    sys.stderr.write(_USAGE)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except _Unusable as exc:                     # pragma: no cover - defensive
        sys.stderr.write("journal_read.py: unusable: %s\n" % exc)
        sys.exit(2)
    except BrokenPipeError:                       # pragma: no cover
        sys.exit(0)
    except Exception as exc:                      # pragma: no cover - defensive
        # An unexpected internal failure must NEVER masquerade as a
        # refusal: the shell falls back to the legacy walk on rc 2.
        sys.stderr.write("journal_read.py: internal error: %r\n" % (exc,))
        sys.exit(2)
