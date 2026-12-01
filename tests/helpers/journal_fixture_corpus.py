#!/usr/bin/env python3
"""journal_fixture_corpus.py — deterministic generator for the parity corpus.

Writes the promote-preflight-hang journal fixtures under
``tests/fixtures/journal/``.  Every fixture is generated from the byte
literals in this file, so the corpus is reproducible, reviewable and
byte-exact (NUL bytes, invalid UTF-8 and multibyte payloads included -- the
kinds of bytes a hand-edited fixture would destroy).

Phase 0 T0.2 / T0.9 / AC2 / AC9: **24 corpus cases + G1-G5 = 29 fixtures**
(22 pre-existing cases + the two F2 defect-class rows 23/24).  The parity
pack (``tests/packs/preflight_journal_parity_test.sh``) consumes **25
byte-level rows** of that corpus -- the 24 corpus cases + G5; G1-G4 belong to
the size-guard pack.
The expected verdicts are NOT authored here -- they are CAPTURED LIVE from a
verbatim BASE-body oracle on every run of the differential harness
(``tests/packs/preflight_journal_parity_test.sh``: ``pf_base_oracle`` +
``cmp_verify``, the BASE function bodies extracted with ``git show
<b1183a637>:scripts/upgrade/lib.sh``). There is deliberately NO frozen
expectation file (M2, tidier 2026-10-30: earlier revisions of this docstring
named an ``EXPECTED.json`` that never existed -- and freezing verdicts would
turn the differential into a SELF-FULFILLING golden, i.e. it would weaken the
pin to a copy of the helper's own behaviour). A disagreement between BASE and
the helper is a defect in the helper, never a "correction" of the fixture.

F2 — the DEFECT CLASS (plan §3.1 F2, §3.3b FIX 7, §5.4 pin 14)
---------------------------------------------------------------
Cases ``23-f2-unclosed-bracket-in-string`` and ``24-f2-eof-inside-string``
carry the class the incident needs: a history row persisted TRUNCATED
MID-STRING, leaving an UNCLOSED ``[`` inside a quoted string (F2-a), and the
same shape with the string's CLOSING QUOTE removed so the literal runs to EOF
(F2-b).  A "braces inside string values" fixture is NOT a substitute: a
BALANCED in-string bracket leaves the blind depth balanced, so that shape is
GREEN against the broken writer -- VACUOUS for this class.  Case
``09-braces-inside-string`` stays as the SEPARATE, NON-SUBSTITUTE regression
for string-literal awareness.  Both F2 fixtures are synthetic (the run id is
deliberately synthetic; no real journal content, path or run id appears).

THE TEAR-CLASS GENERATOR (plan §5.2, T1-T8)
--------------------------------------------
``tear_class_bytes(cls, doc, offset)`` builds ONE tear variant of a class;
``tear_class_variants(cls, doc)`` builds the whole VARIANT LIST of a class
(every class is generated at MULTIPLE offsets, never one).  The classes are
exactly the plan's table:

    T1 truncated            cut the document at byte N
    T2 balanced trailing fragment   append ``, {row}]`` after the root close
    T3 unbalanced trailing fragment append ``}`` (or ``]``) only
    T4 head-of-newer         append the first M bytes of a NEWER document
    T5 NUL byte              inject a NUL at byte N
    T6 split UTF-8           cut inside a multi-byte sequence
    T7 valid                 a complete document + a trailing newline
    T8 EOF-inside-a-string   a string whose CLOSING QUOTE is removed

The default base document is ``TEAR_BASE_DOC`` -- a valid, journal-shaped
SYNTHETIC document that carries multibyte UTF-8 (a 3-byte U+2192 and a 2-byte
U+00E9), because T6 is impossible without a multi-byte sequence (the
corpus's own ``02-live-shaped-journal`` holds none).

Usage:
    python3 tests/helpers/journal_fixture_corpus.py [--out DIR]
    python3 tests/helpers/journal_fixture_corpus.py --list-classes
    python3 tests/helpers/journal_fixture_corpus.py --verify-pins
    python3 tests/helpers/journal_fixture_corpus.py --emit-class T1 --offset 123
    python3 tests/helpers/journal_fixture_corpus.py --emit-class T1 --all

CLI CONTRACT (the shell packs consume this -- keep it stable):

    --out DIR           regenerate the corpus (the .json fixtures + CORPUS.md)
                        into DIR.  Unchanged behaviour; the default is
                        ``tests/fixtures/journal``.
    --list-classes      print the T1-T8 table (class, construction) to stdout.
    --verify-pins       verify the pinned sha256 of the corpus fixtures and
                        print one ``<name> OK`` / ``<name> FAIL`` line each;
                        rc 1 on any mismatch.
    --emit-class CLASS  emit tear bytes for CLASS.
        --offset N      ONE variant: the raw bytes go to STDOUT (binary, no
                        framing) -- N is the class's own knob (the cut byte
                        for T1/T5/T6, the appended-newer length for T4, the
                        variant index for T2/T8, the stray-closer selector
                        for T3; ignored for T7).
        --all           EVERY variant of the class, one per line, as
                        ``name<TAB>sha256<TAB>bytes`` (TSV: the variant name,
                        the FULL sha256 hex digest, the byte length).  The
                        name grammar is ``<CLASS>-<variant>[-<offset>]``.
    --base PATH         use the bytes of PATH as the base document instead of
                        ``TEAR_BASE_DOC``.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
DEFAULT_OUT = os.path.join(REPO_ROOT, "tests", "fixtures", "journal")

# ── the 24 corpus cases (22 pre-existing + the two F2 defect-class rows) ────
# (name, bytes, note)  -- the note lands in CORPUS.md

LIVE_SHAPED = (
    b'{"current":"v0.27.11","previous":"v0.27.8","in_flight":null,'
    b'"rollback_window_count":{"24h":1,"window_start":"2026-10-26T00:00:00Z"},'
    b'"cooldown_until":null,"quarantined":[],"history":['
    b'{"ts":"2026-10-28T17:44:05Z","event":"manual_release","detail":"operator manual release v0.27.11"},'
    b'{"ts":"2026-10-28T17:43:19Z","event":"sweep","detail":"pending_op closed by reconcile"},'
    b'{"ts":"2026-10-28T17:42:44Z","event":"halt","detail":"killed by SIGTERM at phase promote:preflight"},'
    b'{"ts":"2026-10-28T17:04:21Z","event":"nonce_consumed","detail":"CONFIRM-UMY2-WJTH"}]}'
)

# ── the F2 defect-class fixtures (plan §3.1 F2, §3.3b FIX 7) ───────────────
#
# SYNTHETIC content only (G6): no real journal content, no real detail
# string, no real path, no real run id -- the run id below is deliberately
# synthetic.  The bytes are PINNED by sha256 (other lanes build them by
# hand; a mismatch would silently fork the corpus):
#
#   23-f2-unclosed-bracket-in-string  429 B  sha256 605da85bedd1adffd7271e10d18dcb89bdae362dcab1a3d0d2de3920ad62363c
#   24-f2-eof-inside-string            428 B  sha256 247e3e0910d9f0d5d834b13d85c48d3592ba84d203bab4e070f0b3f12d4c2dbc
#
# F2-b is F2-a with the detail string's CLOSING QUOTE removed (one byte):
# the string literal then runs to EOF (the X1(b) class).

F2_A = b'{"current":"v1","previous":null,"in_flight":null,"quarantined":[],"history":[{"ts":"2026-11-20T16:29:03Z","event":"sweep","detail":"pending_op run_id=r-00000000-0000-0000-0000-000000000000 closed by reconcile: terminal event \'executor_exit\' at 2026-11-20T16:29:03Z (run_id=r-00000000-0000-0000-0000-000000000000 pid=0 exit_code=-1 argv=[\'bash\', \'/synthetic/scripts/upgra)"}],"rollback_window_count":{"24h":0,"window_start":null}}'

F2_B = b'{"current":"v1","previous":null,"in_flight":null,"quarantined":[],"history":[{"ts":"2026-11-20T16:29:03Z","event":"sweep","detail":"pending_op run_id=r-00000000-0000-0000-0000-000000000000 closed by reconcile: terminal event \'executor_exit\' at 2026-11-20T16:29:03Z (run_id=r-00000000-0000-0000-0000-000000000000 pid=0 exit_code=-1 argv=[\'bash\', \'/synthetic/scripts/upgra)}],"rollback_window_count":{"24h":0,"window_start":null}}'

CASES = [
    # 1
    ("01-canonical-empty-journal",
     b'{"current":null,"previous":null,"in_flight":null,'
     b'"rollback_window_count":{"24h":0,"window_start":null},'
     b'"cooldown_until":null,"quarantined":[],"history":[]}',
     "the initialisation shape journal_init writes; ACCEPT"),
    # 2
    ("02-live-shaped-journal", LIVE_SHAPED,
     "a realistic populated journal; ACCEPT"),
    # 3
    ("03-empty-file", b"",
     "0 bytes -> the EMPTY pre-check (lib.sh:969-972); REFUSE"),
    # 4
    ("04-truncated-mid-object", b'{"current":null,"prev',
     "unbalanced `{` + unterminated string; REFUSE (torn write)"),
    # 5
    ("05-truncated-mid-array", b'{"quarantined":["v0.26.1',
     "unbalanced `[` + unterminated string; REFUSE"),
    # 6
    ("06-unterminated-string", b'{"a":"x',
     "in_str=1 at EOF; REFUSE"),
    # 7
    ("07-escaped-quote-in-string", b'{"a":"x\\"y"}',
     'an escaped quote inside a value; the `esc` state machine; ACCEPT'),
    # 8
    ("08-trailing-backslash-outside-string", b'{"a":1}\\',
     "a standalone trailing backslash OUTSIDE any string: esc is never set, "
     "the counts stay balanced -> ACCEPT (BASE). The SAME backslash inside a "
     "string REFUSES (case 6 semantics) -- the fixture pins the position. "
     "Encode BASE, not the 'correct' behaviour."),
    # 9
    ("09-braces-inside-string", b'{"a":"{}[]"}',
     "string-awareness: braces/brackets inside a value are not counted; ACCEPT"),
    # 10
    ("10-multibyte-utf8", b'{"a":"h\xc3\xa9llo \xe2\x86\x92 \xe2\x9c\x93"}',
     "valid multibyte UTF-8 payload; byte-scan == char-scan; ACCEPT"),
    # 11
    ("11-invalid-utf8", b'{"a":"\xff\xfe"}',
     "invalid UTF-8 bytes: bash tolerates them, a json.loads helper would "
     "refuse -- this row is the D1-1 decision boundary; ACCEPT"),
    # 12
    ("12-single-quoted-pseudo-json", b"{'a':1}",
     "not JSON at all; proves the scanner is a STRUCTURAL check, not a "
     "parser; ACCEPT"),
    # 13
    ("13-trailing-comma", b'{"a":1,}',
     "trailing comma; a strict parser refuses, the scanner accepts; ACCEPT"),
    # 14
    ("14-top-level-array", b"[]",
     "top-level array; the scanner counts brackets too; ACCEPT"),
    # 15
    ("15-binary-garbage-no-braces", b"\x00\x01binary garbage\x02",
     "no braces at all (ob=0 cb=0) -> balanced -> ACCEPT. Also exercises the "
     "NUL-drop: the stdout digest is the NUL-dropped echo. The most "
     "counter-intuitive row; the parity test's value is highest here."),
    # 16
    ("16-whitespace-only", b"   ",
     "whitespace-only: non-empty after `$(cat)`, balanced -> ACCEPT"),
    # 17
    ("17-newline-only", b"\n\n\n",
     "newline-only: `$(cat)` strips ALL trailing newlines -> EMPTY -> REFUSE"),
    # 18
    ("18-trailing-garbage-bracefree", b'{"a":1}garbage',
     "valid JSON + brace-free trailing garbage: the scanner scans the whole "
     "string and only counts braces; ACCEPT"),
    # 19
    ("19-trailing-garbage-with-brace", b'{"a":1}}',
     "valid JSON + an extra `}`: ob=1, cb=2 -> REFUSE"),
    # 20
    ("20-nul-inside-string", b'{"a":"x\x00y"}',
     "NUL inside a string: `$(cat)` DROPS it (stdout digest is the dropped "
     "echo, stderr carries the warning class); ACCEPT"),
    # 21
    ("21-duplicate-key", b'{"x":10,"b":2,"x":20}',
     "duplicate key: read ACCEPT; `sub x` = FIRST occurrence (10); "
     "`update x 99` = the exact corrupt bytes "
     '{"x":10,"b":2,"x":99,"b":2,"x":20} (BASE-BUG-PRESERVING)'),
    # 22
    ("22-escape-then-multibyte",
     b'{"a":"x\\\xc3\xa9y","b":2}',
     "escape then multibyte (backslash + U+00E9) inside a value: the "
     "journal_update value scan's 2-character escape skip. MEASURED: the "
     "verdict is locale-invariant (C / C.UTF-8 / en_US.UTF-8 byte-identical) "
     "and the 2-char skip is behaviourally identical to a 2-byte skip "
     "(skipped bytes can only be continuation bytes, never a quote)."),
    # 23 -- F2-a: THE DEFECT CLASS (plan §3.1 F2-a / §3.3b FIX 7 / §5.4 p14)
    ("23-f2-unclosed-bracket-in-string", F2_A,
     "F2-a -- the DEFECT CLASS, and explicitly NOT a 'braces inside string "
     "values' case: the history row's `detail` is TRUNCATED MID-STRING and "
     "leaves an UNCLOSED `[` inside a quoted string (exactly ONE `[` and "
     "ZERO `]` in the detail). MEASURED: the document IS valid JSON (the "
     "unclosed bracket lives inside a string literal); the STRING-AWARE "
     "extent of the `history` value is 298 B (the array's real `]`); the "
     "STRING-BLIND extent is 353 B -- the walk runs past the array's real "
     "`]` to EOF and swallows the whole remainder of the document, which IS "
     "the corruption. A BALANCED in-string bracket would leave the blind "
     "depth balanced and be GREEN against the broken writer -- VACUOUS for "
     "this class. Synthetic content only (the run id is deliberately "
     "synthetic)."),
    # 24 -- F2-b: the SAME class with the closing quote removed (X1(b))
    ("24-f2-eof-inside-string", F2_B,
     "F2-b -- the SAME class as F2-a, and again NOT a 'braces inside string "
     "values' case: the detail's CLOSING QUOTE is removed, so the string "
     "literal runs to EOF (the X1(b) class). MEASURED: NOT valid JSON (EOF "
     "inside a string literal); the string-blind extent is again the whole "
     "remainder of the document (352 B). Synthetic content only."),
]

# The pinned digests of the two F2 fixtures.  Other lanes build these bytes
# BY HAND; a mismatch would silently fork the corpus, so the digests are
# asserted here (and checkable from the CLI with `--verify-pins`).
PINNED_SHA256 = {
    "23-f2-unclosed-bracket-in-string":
        "605da85bedd1adffd7271e10d18dcb89bdae362dcab1a3d0d2de3920ad62363c",
    "24-f2-eof-inside-string":
        "247e3e0910d9f0d5d834b13d85c48d3592ba84d203bab4e070f0b3f12d4c2dbc",
}

# ── G1-G5 (guard boundary + the processed-bytes pin) ─────────────────────────

GUARD_BYTES = 98304  # JOURNAL_SIZE_GUARD_BYTES default (phase1 D1-17 / W1)


def _pad_to(size: int, seed: bytes =b'{"current":null,"previous":null,"in_flight":null,'
                        b'"rollback_window_count":{"24h":0,"window_start":null},'
                        b'"cooldown_until":null,"quarantined":[],"history":['
                        b'{"ts":"2026-01-01T00:00:00Z","event":"pad","detail":"'):
    """A valid journal padded to EXACTLY `size` bytes."""
    tail = b'"}]}'
    filler_len = size - len(seed) - len(tail)
    if filler_len < 0:
        raise SystemExit("pad target %d smaller than the seed" % size)
    return seed + b"x" * filler_len + tail


def guard_fixtures() -> list[tuple[str, bytes, str]]:
    return [
        ("G1-guard-threshold-minus-1", _pad_to(GUARD_BYTES - 1),
         "JOURNAL_SIZE_GUARD_BYTES-1 on the LEGACY class (helper absent) -> "
         "ALLOWED (the legacy walk is inside the 120 s step budget)"),
        ("G2-guard-threshold-exact", _pad_to(GUARD_BYTES),
         "exactly JOURNAL_SIZE_GUARD_BYTES on the LEGACY class -> REFUSE "
         "loudly (size-named row + non-zero rc)"),
        ("G3-guard-threshold-plus-1", _pad_to(GUARD_BYTES + 1),
         "JOURNAL_SIZE_GUARD_BYTES+1 on the LEGACY class -> REFUSE loudly"),
        ("G4-guard-on-fast-path", _pad_to(GUARD_BYTES + 1),
         "threshold+1 WITH the python helper present -> NO refusal (the guard "
         "is not consulted on the O(N) path: the next ceremony, which reads a "
         "455 KB+ live journal, must never be blocked)"),
        ("G5-processed-bytes-divergence", b'{"a":"x\\\x00"}',
         "backslash + NUL before the closing quote: `$(cat)` DROPS the NUL, so "
         "the backslash escapes the quote, the string never closes -> REFUSED "
         "by the bash walk; a RAW-byte scan lets the NUL consume the escape "
         "flag and ACCEPTS. This row pins that the verdict domain is the "
         "PROCESSED bytes. Mutation-meaningful: a raw-byte helper turns RED."),
    ]


# ── the tear-class GENERATOR (plan §5.2, T1-T8) ────────────────────────────
#
# The tear classes are GENERATED, never replayed from observed bytes: the
# test must CREATE each class (plan §5.2).  Every class is produced at
# MULTIPLE offsets, never at one.

TEAR_CLASSES = ("T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8")

TEAR_CLASS_TABLE = {
    "T1": "truncated -- cut the document at byte N",
    "T2": "balanced trailing fragment -- append `, {row}]` after the root close",
    "T3": "unbalanced trailing fragment -- append `}` (or `]`) only",
    "T4": "head-of-newer -- append the first M bytes of a NEWER document",
    "T5": "NUL byte -- inject a NUL at byte N",
    "T6": "split UTF-8 -- cut inside a multi-byte sequence",
    "T7": "valid -- a complete document + a trailing newline",
    "T8": "EOF-inside-a-string -- a string whose CLOSING QUOTE is removed",
}

# The base document.  The corpus's own `02-live-shaped-journal` bytes are the
# DEFAULT shape, but that document holds NO multibyte UTF-8 and T6 (a cut
# INSIDE a multi-byte sequence) is impossible without one -- so the generator
# carries its own synthetic base: a valid, journal-shaped document whose
# `detail` values hold a 3-byte (U+2192) and a 2-byte (U+00E9) sequence.
TEAR_BASE_DOC = (
    b'{"current":"v0.32.0","previous":"v0.31.68","in_flight":null,'
    b'"rollback_window_count":{"24h":1,"window_start":"2026-12-01T00:00:00Z"},'
    b'"cooldown_until":null,"quarantined":[],"history":['
    b'{"ts":"2026-12-01T03:16:17Z","event":"sweep_deferred",'
    b'"detail":"pending_op closed by reconcile \xe2\x86\x92 \xc3\xa9 stable"},'
    b'{"ts":"2026-12-01T03:16:15Z","event":"halt",'
    b'"detail":"guard declined the rollback: journal is 173562B"}]}'
)

# The T2 trailing fragments (appended AFTER the root close): the real torn
# shape, a variant whose detail holds a BALANCED in-string bracket, and a
# longer variant of the same class.
_T2_ROWS = (
    b', {"ts":"2026-12-01T04:00:00Z","event":"sweep_deferred",'
    b'"detail":"synthetic trailing fragment"}]',
    b', {"ts":"2026-12-01T04:00:00Z","event":"sweep_deferred",'
    b'"detail":"synthetic trailing fragment [balanced in-string bracket]"}]',
    b', {"ts":"2026-12-01T04:00:00Z","event":"sweep_deferred",'
    b'"detail":"synthetic trailing fragment -- second shape of the same class"}]',
)


def _string_mask(doc: bytes) -> list[bool]:
    """Per byte: True when the byte lies INSIDE a JSON string literal.

    The escape state machine mirrors the launcher's balance validator: a
    backslash inside a string consumes the NEXT byte, so an escaped quote
    does not close the literal.  The quote byte itself is reported as
    OUTSIDE.
    """
    mask = [False] * len(doc)
    in_str = False
    esc = False
    for i, c in enumerate(doc):
        if in_str:
            mask[i] = True
        if esc:
            esc = False
            continue
        if c == 0x5C:          # backslash
            if in_str:
                esc = True
            continue
        if c == 0x22:          # quote
            in_str = not in_str
    return mask


def _string_close_quotes(doc: bytes) -> list[int]:
    """Byte offsets of the quotes that CLOSE a string literal."""
    out: list[int] = []
    in_str = False
    esc = False
    for i, c in enumerate(doc):
        if esc:
            esc = False
            continue
        if c == 0x5C:
            if in_str:
                esc = True
            continue
        if c == 0x22:
            if in_str:
                out.append(i)
            in_str = not in_str
    return out


def _multibyte_sequences(doc: bytes) -> list[tuple[int, int]]:
    """(start, length) of every UTF-8 multi-byte sequence in `doc`."""
    seqs: list[tuple[int, int]] = []
    i = 0
    n = len(doc)
    while i < n:
        c = doc[i]
        if c < 0x80:
            i += 1
            continue
        j = i + 1
        while j < n and 0x80 <= doc[j] <= 0xBF:
            j += 1
        seqs.append((i, j - i))
        i = j
    return seqs


def _newer_doc(doc: bytes) -> bytes:
    """A NEWER document of the same length: the `current` version's last
    digit is bumped, so both documents share their byte offsets."""
    marker = b'"current":"'
    i = doc.find(marker)
    if i < 0:
        return doc + b" "
    start = i + len(marker)
    j = doc.find(b'"', start)
    if j < 0:
        return doc + b" "
    val = doc[start:j]
    digits = [k for k, ch in enumerate(val) if 0x30 <= ch <= 0x39]
    if not digits:
        return doc + b" "
    k = digits[-1]
    while k >= 0:
        if val[k] == 0x39:                     # '9' carries into the previous
            val = val[:k] + b"0" + val[k + 1:]
            k -= 1
            continue
        val = val[:k] + bytes([val[k] + 1]) + val[k + 1:]
        break
    else:
        return doc + b" "
    return doc[:start] + val + doc[j:]


def tear_class_bytes(cls: str, doc: bytes, offset: int) -> bytes:
    """Build ONE tear variant of `cls` from `doc`.

    `offset` is the class's own knob:
      T1  the byte at which the document is cut
      T2  the index of the trailing-fragment variant
      T3  0 -> a stray `}`, 1 -> a stray `]`
      T4  how many bytes of the NEWER document are appended
      T5  the byte at which the NUL is injected
      T6  the byte at which the document is cut (INSIDE a multi-byte sequence)
      T7  ignored (the class IS the document plus a trailing newline)
      T8  the index of the string literal whose closing quote is removed
    """
    doc = bytes(doc)
    if cls == "T1":
        return doc[:offset]
    if cls == "T2":
        return doc + _T2_ROWS[offset % len(_T2_ROWS)]
    if cls == "T3":
        return doc + (b"}" if offset % 2 == 0 else b"]")
    if cls == "T4":
        return doc + _newer_doc(doc)[:offset]
    if cls == "T5":
        return doc[:offset] + b"\x00" + doc[offset:]
    if cls == "T6":
        return doc[:offset]
    if cls == "T7":
        return doc + b"\n"
    if cls == "T8":
        quotes = _string_close_quotes(doc)
        if not quotes:
            raise ValueError("T8 needs a document carrying a string literal")
        q = quotes[offset % len(quotes)]
        return doc[:q] + doc[q + 1:]
    raise ValueError("unknown tear class: %r" % (cls,))


def _t1_offsets(doc: bytes) -> list[tuple[str, int]]:
    """The T1 cut offsets: inside a string, outside a string, at a bracket,
    at a quote -- plus three interior positions.  Deterministic."""
    mask = _string_mask(doc)
    n = len(doc)
    out: list[tuple[str, int]] = []

    def first(pred, start=1):
        for i in range(start, n):
            if pred(i):
                return i
        return None

    at_bracket = first(lambda i: doc[i] in (0x7B, 0x7D, 0x5B, 0x5D))
    # the CLOSING quote of the first string value: a cut there leaves the
    # literal unterminated (a truncated-mid-string cut)
    closes = _string_close_quotes(doc)
    at_quote = closes[0] if closes else None
    in_string = first(lambda i: mask[i] and mask[i - 1])
    out_of_string = first(lambda i: not mask[i] and doc[i] == 0x2C)   # a comma
    if at_bracket is not None:
        out.append(("at-bracket", at_bracket))
    if at_quote is not None:
        out.append(("at-quote", at_quote))
    if in_string is not None:
        out.append(("in-string", in_string))
    if out_of_string is not None:
        out.append(("out-of-string", out_of_string))
    out.append(("at-quarter", n // 4))
    out.append(("at-half", n // 2))
    out.append(("at-three-quarters", (3 * n) // 4))
    return out


def tear_class_named_variants(cls: str, doc: bytes | None = None) -> list[tuple[str, bytes]]:
    """Every variant of `cls`, as (name, bytes).  The names are stable and
    are what the `--all` TSV stream carries."""
    doc = TEAR_BASE_DOC if doc is None else bytes(doc)
    out: list[tuple[str, bytes]] = []
    if cls == "T1":
        for label, off in _t1_offsets(doc):
            out.append(("T1-%s-%06d" % (label, off),
                        tear_class_bytes("T1", doc, off)))
        return out
    if cls == "T2":
        for i in range(len(_T2_ROWS)):
            out.append(("T2-fragment-%d" % i, tear_class_bytes("T2", doc, i)))
        return out
    if cls == "T3":
        for i, closer in enumerate((b"}", b"]")):
            out.append(("T3-stray-%s" % ("brace" if closer == b"}" else "bracket"),
                        tear_class_bytes("T3", doc, i)))
        return out
    if cls == "T4":
        newer = _newer_doc(doc)
        for m in (1, 16, 64, len(newer) // 2):
            m = max(1, min(m, len(newer)))
            out.append(("T4-head-of-newer-%06d" % m,
                        tear_class_bytes("T4", doc, m)))
        return out
    if cls == "T5":
        n = len(doc)
        mask = _string_mask(doc)
        offs = [("at-start", 0), ("at-quarter", n // 4), ("at-half", n // 2),
                ("at-three-quarters", (3 * n) // 4), ("at-last-byte", n - 1)]
        in_string = next((i for i in range(1, n) if mask[i] and mask[i - 1]), None)
        if in_string is not None:
            offs.append(("in-string", in_string))
        for label, off in offs:
            out.append(("T5-nul-%s-%06d" % (label, off),
                        tear_class_bytes("T5", doc, off)))
        return out
    if cls == "T6":
        for start, length in _multibyte_sequences(doc):
            if length < 2:
                continue
            for k in range(1, length):
                off = start + k
                out.append(("T6-split-utf8-%06d" % off,
                            tear_class_bytes("T6", doc, off)))
        return out
    if cls == "T7":
        out.append(("T7-valid", tear_class_bytes("T7", doc, 0)))
        out.append(("T7-valid-newer", _newer_doc(doc) + b"\n"))
        return out
    if cls == "T8":
        quotes = _string_close_quotes(doc)
        picks: list[int] = []
        for idx in (0, 1, len(quotes) - 1):
            if 0 <= idx < len(quotes) and idx not in picks:
                picks.append(idx)
        det = doc.find(b'"detail":"')
        if det >= 0:
            for pos, q in enumerate(quotes):
                if q > det:
                    if pos not in picks:
                        picks.append(pos)
                    break
        for idx in picks:
            out.append(("T8-eof-in-string-%06d" % quotes[idx],
                        tear_class_bytes("T8", doc, idx)))
        return out
    raise ValueError("unknown tear class: %r" % (cls,))


def tear_class_variants(cls: str, doc: bytes | None = None) -> list[bytes]:
    """Every variant of `cls` (the plan's "MULTIPLE offsets, not one")."""
    return [data for _name, data in tear_class_named_variants(cls, doc)]


def write_all(out_dir: str | Path) -> list[str]:
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for name, data, _note in CASES + guard_fixtures():
        path = os.path.join(out_dir, name + ".json")
        with open(path, "wb") as fh:
            fh.write(data)
        written.append(path)
    with open(os.path.join(out_dir, "CORPUS.md"), "w", encoding="utf-8") as fh:
        fh.write("# Journal read-path parity corpus\n\n")
        fh.write(
            "Generated by `tests/helpers/journal_fixture_corpus.py` — do not "
            "hand-edit the fixture files (NUL bytes, invalid UTF-8 and "
            "multibyte payloads do not survive an editor).\n\n"
            "Expected verdicts are CAPTURED **live** from a verbatim BASE-body\n"
            "oracle on every run of `tests/packs/preflight_journal_parity_test.sh`\n"
            "(`pf_base_oracle` + `cmp_verify`, BASE bodies extracted with\n"
            "`git show <rev>:scripts/upgrade/lib.sh`). There is deliberately NO\n"
            "frozen expectation file — a freeze would turn the differential into a\n"
            "self-fulfilling golden and weaken the pin; a BASE/helper disagreement\n"
            "is a helper defect, never a correction of the fixture.\n\n"
            "| fixture | what it pins |\n|---|---|\n"
        )
        for name, data, note in CASES:
            fh.write("| `%s` | %s |\n" % (name, note))
        fh.write(
            "\n## The F2 defect class (and why `09` is NOT a substitute)\n\n"
            "The two rows `23-f2-unclosed-bracket-in-string` and\n"
            "`24-f2-eof-inside-string` carry the class the incident needs: a\n"
            "history row persisted **truncated mid-string**, leaving an\n"
            "**unclosed `[` inside a quoted string** (F2-a), and the same shape\n"
            "with the string's **closing quote removed** so the literal runs to\n"
            "EOF (F2-b).  Both rows are SYNTHETIC — no real journal content, no\n"
            "real detail string, no real path, no real run id (the run id is\n"
            "deliberately synthetic).\n\n"
            "**They are NOT \"braces inside string values\" cases.**  A *balanced*\n"
            "in-string bracket leaves the blind depth balanced, so the blind\n"
            "counter continues and the extracted document comes out VALID:\n"
            "such a fixture is GREEN against the broken writer and therefore\n"
            "**VACUOUS for this defect class**.  `09-braces-inside-string` is\n"
            "retained **only** as a SEPARATE, NON-SUBSTITUTE regression for\n"
            "string-literal awareness (a bracket inside a string must not change\n"
            "the depth) — labelled as such here, and NOT a substitute for rows\n"
            "23/24.\n\n"
            "## The tear-class generator (plan §5.2, T1–T8)\n\n"
            "`tests/helpers/journal_fixture_corpus.py` also GENERATES the tear\n"
            "classes — the test must CREATE each class, never replay observed\n"
            "bytes.  Every class is produced at MULTIPLE offsets, not one.\n\n"
            "| class | construction |\n|---|---|\n"
        )
        for cls in TEAR_CLASSES:
            fh.write("| `%s` | %s |\n" % (cls, TEAR_CLASS_TABLE[cls]))
        fh.write(
            "\nThe default base document is `TEAR_BASE_DOC` — a valid,\n"
            "journal-shaped SYNTHETIC document that carries multibyte UTF-8 (a\n"
            "3-byte U+2192 and a 2-byte U+00E9), because T6 is impossible without\n"
            "a multi-byte sequence (the corpus's own `02-live-shaped-journal`\n"
            "holds none).\n\n"
            "CLI (machine-parsable; stable):\n\n"
            "```\n"
            "python3 tests/helpers/journal_fixture_corpus.py --emit-class T1 --offset 123\n"
            "    # ONE variant: the raw bytes on STDOUT (binary, no framing)\n"
            "python3 tests/helpers/journal_fixture_corpus.py --emit-class T1 --all\n"
            "    # EVERY variant: one per line, `name<TAB>sha256<TAB>bytes` (TSV)\n"
            "python3 tests/helpers/journal_fixture_corpus.py --list-classes\n"
            "    # the T1–T8 table\n"
            "python3 tests/helpers/journal_fixture_corpus.py --verify-pins\n"
            "    # the pinned sha256 of the corpus fixtures; rc 1 on a mismatch\n"
            "python3 tests/helpers/journal_fixture_corpus.py --out DIR\n"
            "    # regenerate the corpus (the .json fixtures + this file)\n"
            "```\n\n"
            "`--base PATH` replaces the default base document with the bytes of\n"
            "PATH.\n\n"
        )
        fh.write("\n## Guard boundary + processed-bytes pin (G1–G5)\n\n")
        fh.write("| fixture | what it pins |\n|---|---|\n")
        for name, data, note in guard_fixtures():
            fh.write("| `%s` | %s |\n" % (name, note))
        fh.write(
            "\nG1–G4 are consumed by `tests/packs/preflight_size_guard_test.sh`\n"
            "(shell-level guard behaviour); G5 is consumed by the parity\n"
            "harness (byte-level verdict). Together: 24 + 5 = 29 fixtures (the\n"
            "parity pack consumes 25 byte-level rows: the 24 corpus cases + G5).\n"
        )
    return written


def verify_pins() -> int:
    """Verify the pinned sha256 of the corpus fixtures.  rc 0 = every pin OK."""
    ok = True
    for name, data, _note in CASES + guard_fixtures():
        want = PINNED_SHA256.get(name)
        if want is None:
            continue
        got = hashlib.sha256(data).hexdigest()
        if got != want:
            ok = False
            sys.stdout.write("%s FAIL want=%s got=%s\n" % (name, want, got))
        else:
            sys.stdout.write("%s OK %s\n" % (name, got))
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="generate the journal read-path parity corpus")
    ap.add_argument("--out", default=DEFAULT_OUT,
                    help="regenerate the corpus into DIR")
    ap.add_argument("--emit-class", choices=TEAR_CLASSES, default=None,
                    help="emit tear bytes for one class (T1-T8)")
    ap.add_argument("--offset", type=int, default=0,
                    help="the class knob: the cut/injection byte, the appended "
                         "newer length, or the variant index")
    ap.add_argument("--all", action="store_true",
                    help="emit EVERY variant of --emit-class as TSV "
                         "(name<TAB>sha256<TAB>bytes)")
    ap.add_argument("--list-classes", action="store_true",
                    help="print the T1-T8 table")
    ap.add_argument("--verify-pins", action="store_true",
                    help="verify the pinned sha256 of the corpus fixtures")
    ap.add_argument("--base", default=None,
                    help="use the bytes of PATH as the base document")
    args = ap.parse_args(argv)

    base = TEAR_BASE_DOC
    if args.base:
        with open(args.base, "rb") as fh:
            base = fh.read()

    if args.list_classes:
        for cls in TEAR_CLASSES:
            sys.stdout.write("%s\t%s\n" % (cls, TEAR_CLASS_TABLE[cls]))
        return 0
    if args.verify_pins:
        return verify_pins()
    if args.emit_class:
        if args.all:
            for name, data in tear_class_named_variants(args.emit_class, base):
                sys.stdout.write("%s\t%s\t%d\n"
                                 % (name, hashlib.sha256(data).hexdigest(),
                                    len(data)))
            return 0
        sys.stdout.buffer.write(
            tear_class_bytes(args.emit_class, base, args.offset))
        sys.stdout.buffer.flush()
        return 0
    written = write_all(args.out)
    sys.stdout.write("wrote %d fixtures under %s\n" % (len(written), args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
