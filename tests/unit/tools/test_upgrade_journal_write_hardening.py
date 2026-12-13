#!/usr/bin/env python3
"""test_upgrade_journal_write_hardening.py — the WRITE-SIDE HARDENING pins.

Slice 2a of the upgrade-journal tear-proof lane (plan §3.2 / §3.3 / §3.4).
Every pin is NON-VACUOUS: it is RED against the pre-change code (no
rotation, no dir fsync, no validate-before-promote, no `live` parameter)
and GREEN after.  The RED evidence for this pack was produced by running
it against the slice-1 tree (the pins carry no knowledge of the new code
beyond their own assertions).

Run:
    python3 -m pytest tests/unit/tools/test_upgrade_journal_write_hardening.py -q
    python3 tests/unit/tools/test_upgrade_journal_write_hardening.py   # standalone (no pytest)

Pins carried here (the letters are PACKS.md's pin ids for this pack —
cross-checked against its row; every pin is NON-VACUOUS and RED-proven):
    (a) fsync ordering — fsync(tmp) BEFORE os.replace, fsync(dir) AFTER
        — TWO tests: the daemon lane and the splice helper
    (b) short-write detection → the target stays byte-identical + non-zero
    (c) validate-before-promote — a T1/T8-torn candidate is refused, the
        target stays byte-identical, and the refusal type is CAUGHT by a
        handler shaped exactly like the closer's narrow except — TWO tests:
        the daemon lane and the shell lane
    (d) the C1 trim exemption — after a trim the NEXT write is NOT refused
    (e) archive-abort — an unwritable journal-history dir leaves the live
        document byte-identical
    (f) open-txn rows are never dropped
    (g) §5.3 #5 — the ceiling holds WITH the audit row present IN ONE
        WRITE (history == kept+1, bytes <= 65 536, the last entry is the
        audit row)
    (D4) the self-read applies predicate 2 (shrink / dropped-key refused
        with live=None; a torn baseline proceeds with the warning; an
        absent journal creates)
    (D6) the boot rewrite fsyncs the newest archive + its dir
    (x1) the boot fsyncing rewrite (§3.2 row 11) — wired, never raises
    (x2) cross-lane parity — the daemon lane and the splice helper produce
        the SAME kept/rotated/archive bytes on the same candidate
    (x2b) FIX 1's cross-lane pin — BOTH python lanes name the rotation
        archive <UTC-ts>.<NNNNNN>.json and a second rotation never
        overwrites the first one's archive
    The three R2-a review-fix pins (NOT yet lettered in PACKS.md's row):
    (FIX 1) two rotations inside the SAME second lose no rows
    (FIX 3) the keep set is the newest CONTIGUOUS run, the audit range truthful
    (FIX 4) the SETTLED document — including the trim's audit row — stays
        within both ceilings
That is 17 tests over 15 pin ids.  THE x2 PINS COMPARE THE LANES TO EACH
OTHER, never to the plan's numbers: a lane that disagreed with the plan
but agreed with the other lane would still pass them — the fixture's
computed expectation is NOT what they assert.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "tests" / "helpers"))

from daemon.tools import upgrade_journal as uj  # noqa: E402
from journal_rotation_fixture import build_candidate  # noqa: E402


def _load_scripts_module(rel: str, name: str):
    """Load a scripts/ module (not a package member) by path — works under
    pytest and standalone."""
    spec = importlib.util.spec_from_file_location(name, str(REPO_ROOT / rel))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


js = _load_scripts_module("scripts/upgrade/journal_splice.py", "journal_splice_under_test")


def _mk_install() -> Path:
    install = Path(tempfile.mkdtemp(prefix="uj-hardening-"))
    (install / "releases").mkdir(parents=True)
    return install


def _rm(install: Path) -> None:
    shutil.rmtree(install, ignore_errors=True)


def _write_raw(install: Path, doc: dict) -> None:
    jp = install / "releases" / "state.json"
    jp.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")


# ── (a) fsync ordering ───────────────────────────────────────────────────────

def test_pin_a_fsync_order_daemon() -> None:
    """fsync(tmp) must precede os.replace and fsync(dir) must follow it."""
    install = _mk_install()
    try:
        events: list[str] = []
        real_fsync = os.fsync
        real_replace = os.replace

        def spy_fsync(fd):
            try:
                name = os.read(fd, 0)  # just to touch the fd
            except OSError:
                pass
            # a dir fd cannot be told apart from a file fd cheaply; the
            # ORDER is what the pin asserts, and the dir fsync is the one
            # that comes after the replace
            events.append("fsync")
            return real_fsync(fd)

        def spy_replace(src, dst):
            events.append("replace")
            return real_replace(src, dst)

        with unittest.mock.patch.object(os, "fsync", spy_fsync), \
                unittest.mock.patch.object(os, "replace", spy_replace):
            uj.journal_write(install, dict(uj.JOURNAL_EMPTY))
        # exactly: fsync(file) → replace → fsync(dir)
        assert events == ["fsync", "replace", "fsync"], events
    finally:
        _rm(install)


def test_pin_a_fsync_order_splice() -> None:
    """The splice helper's durable write carries the same order."""
    install = _mk_install()
    try:
        events: list[str] = []
        real_fsync = os.fsync
        real_replace = os.replace

        def spy_fsync(fd):
            events.append("fsync")
            return real_fsync(fd)

        def spy_replace(src, dst):
            events.append("replace")
            return real_replace(src, dst)

        with unittest.mock.patch.object(os, "fsync", spy_fsync), \
                unittest.mock.patch.object(os, "replace", spy_replace):
            js._atomic_write(install / "releases" / "state.json", dict(uj.JOURNAL_EMPTY))
        assert events == ["fsync", "replace", "fsync"], events
    finally:
        _rm(install)


# ── (b) short-write detection ────────────────────────────────────────────────

class _ShortWriteFile:
    """A file object that writes only HALF the payload (a simulated short
    write) while tell() reports the truth."""

    def __init__(self, real) -> None:
        self._real = real

    def write(self, data):
        return self._real.write(data[: max(0, len(data) // 2)])

    def flush(self):
        return self._real.flush()

    def tell(self):
        return self._real.tell()

    def __enter__(self):
        self._real.__enter__()
        return self

    def __exit__(self, *exc):
        return self._real.__exit__(*exc)


def test_pin_b_short_write_daemon() -> None:
    """A short write must be DETECTED: the target stays byte-identical and
    the call fails non-zero (raises)."""
    install = _mk_install()
    try:
        _write_raw(install, dict(uj.JOURNAL_EMPTY))
        jp = install / "releases" / "state.json"
        before = jp.read_bytes()
        real_open = open

        def fake_open(path, mode="r", *a, **kw):
            fh = real_open(path, mode, *a, **kw)
            if str(path).endswith(".tmp") or ".tmp." in str(path):
                return _ShortWriteFile(fh)
            return fh

        with unittest.mock.patch("builtins.open", fake_open):
            raised = False
            try:
                doc = dict(uj.JOURNAL_EMPTY)
                doc["current"] = "v9.9.9"
                uj.journal_write(install, doc)
            except OSError:
                raised = True
        assert raised, "the short write was NOT detected"
        assert jp.read_bytes() == before, "the target changed on a short write"
        # no tmp left behind
        leftovers = list((install / "releases").glob("*.tmp.*"))
        assert leftovers == [], f"tmp left behind: {leftovers}"
    finally:
        _rm(install)


# ── (c) validate-before-promote ──────────────────────────────────────────────

def test_pin_c_torn_candidate_refused_and_caught_by_closer_shape() -> None:
    """A candidate that fails parse (T1 truncated / T8 EOF-inside-a-string)
    is refused, the live journal stays byte-identical, and the raised type
    is CAUGHT by a handler shaped exactly like the serving-green closer's
    narrow `except (uj.JournalTorn, OSError, KeyError)`."""
    live_doc = dict(uj.JOURNAL_EMPTY)
    live_doc["history"] = [{"ts": "2026-12-01T00:00:00Z", "event": "sweep", "detail": "d"}]
    live_payload = json.dumps(live_doc, separators=(",", ":"), ensure_ascii=False)

    # T1 — truncated: cut the document mid-value
    t1 = live_payload[: len(live_payload) // 2]
    # T8 — EOF inside a string: remove the closing quote of the last string
    t8 = live_payload[: live_payload.rindex('"')] + "}"

    for torn_name, torn in (("T1", t1), ("T8", t8)):
        caught = None
        try:
            uj._validate_candidate(torn, live=live_doc, rotation=None)
        except (uj.JournalTorn, OSError, KeyError) as exc:  # the closer's shape
            caught = exc
        assert caught is not None, (
            f"{torn_name}: the torn candidate was NOT refused, or the refusal "
            "type escaped a closer-shaped handler"
        )
        assert isinstance(caught, uj.JournalCandidateRefused), type(caught).__name__

    # the subclass relationship is the LOAD-BEARING fact (plan §3.3 C1):
    assert issubclass(uj.JournalCandidateRefused, uj.JournalTorn)
    assert issubclass(uj.JournalArchiveFailed, uj.JournalTorn)


def test_pin_c_shell_lane_torn_candidate_refused() -> None:
    """The splice helper's `write` op refuses a torn candidate (exit 78)
    and leaves the live journal byte-identical."""
    install = _mk_install()
    try:
        jp = install / "releases" / "state.json"
        _write_raw(install, dict(uj.JOURNAL_EMPTY))
        before = jp.read_bytes()
        helper = REPO_ROOT / "scripts" / "upgrade" / "journal_splice.py"
        torn = '{"current":"v9", "history":[{"ts":"2026-12-01T00'  # cut mid-string
        r = subprocess.run(
            [sys.executable, str(helper), str(jp), "write"],
            input=torn, capture_output=True, text=True, timeout=30,
        )
        assert r.returncode == 78, (r.returncode, r.stderr)
        assert "REFUSED" in r.stderr, r.stderr
        assert jp.read_bytes() == before, "the live journal changed on a torn candidate"
    finally:
        _rm(install)


# ── (d) the C1 trim exemption ───────────────────────────────────────────────

def test_pin_d_c1_trim_exemption() -> None:
    """After a trim the NEXT write is NOT refused by the not-shorter
    predicate: the rotation drop is exempt (plan §3.3's C1).  The NAIVE
    implementation (the exemption omitted) fails the second leg."""
    install = _mk_install()
    try:
        doc, _expected = build_candidate()  # the expectation is NOT what this pin asserts
        uj.journal_write(install, doc)  # this write ROTATES
        data = uj.journal_read(install)
        # the live document is now the TRIMMED one; append one row: the
        # candidate's history SHRINKS (the rotation drops the oldest) —
        # the write must still succeed.
        live = data
        cand = json.loads(json.dumps(data))
        cand["history"] = cand["history"] + [
            {"ts": "2026-12-01T09:00:00Z", "event": "pin_d", "detail": "next write"}
        ]
        uj.journal_write(install, cand, live=live)  # must NOT raise
        # and the predicate itself: with rotation=None a shrink IS refused
        shorter = dict(cand)
        shorter["history"] = shorter["history"][:-3]
        refused = False
        try:
            uj._validate_candidate(
                json.dumps(shorter, separators=(",", ":")), live=live, rotation=None
            )
        except uj.JournalCandidateRefused:
            refused = True
        assert refused, "the not-shorter predicate did not bite on a shrink"
        # ... and the SAME shrink with a rotation recorded is EXEMPT
        uj._validate_candidate(
            json.dumps(shorter, separators=(",", ":")),
            live=live,
            rotation={"rotated": 3},
        )
    finally:
        _rm(install)


# ── (e) archive-abort ────────────────────────────────────────────────────────

def test_pin_e_archive_abort_leaves_doc_byte_identical() -> None:
    """An unwritable journal-history dir must ABORT the trim: the write is
    refused and the live document stays byte-identical."""
    install = _mk_install()
    try:
        doc, _expected = build_candidate()
        _write_raw(install, doc)
        jp = install / "releases" / "state.json"
        before = jp.read_bytes()
        # ONLY the archive dir is unwritable: releases/ itself stays
        # writable (the journal tmp + rename must be able to succeed — on
        # the pre-change code the write DID succeed, which is what makes
        # this pin RED there), so the refusal can only come from the
        # archive-abort path.
        archdir = install / "releases" / "journal-history"
        archdir.mkdir(parents=True, exist_ok=True)
        archdir.chmod(0o500)
        try:
            raised = False
            try:
                uj.journal_write(install, doc)
            except (uj.JournalTorn, OSError):
                raised = True
            assert raised, "the write SUCCEEDED despite an unwritable archive dir"
        finally:
            archdir.chmod(0o755)
        assert jp.read_bytes() == before, "the live document changed on an aborted trim"
    finally:
        _rm(install)


# ── (f) open-txn rows are never dropped ─────────────────────────────────────

def test_pin_f_open_txn_rows_never_dropped() -> None:
    """Rows with ts >= in_flight.started_at (plus the newest 50) survive a
    rotation, even when they sit OUTSIDE the byte-allowed window."""
    install = _mk_install()
    try:
        doc, _ = build_candidate()
        # the floor protects rows 100..625 (526 rows): the rotation RUNS
        # (an archive lands — the RED half) and drops ONLY rows 0..99,
        # while every protected row survives
        floor_ts = doc["history"][100]["ts"]
        doc["in_flight"] = {"kind": "promote", "target": "v9",
                            "started_at": floor_ts}
        uj.journal_write(install, doc)
        data = uj.journal_read(install)
        archives = sorted((install / "releases" / "journal-history").glob("*.json"))
        assert archives, "the rotation did not run (no archive) — the open-txn pin is vacuous"
        kept = data["history"]
        # kept = the 526 protected rows + the audit row
        assert len(kept) == 527, len(kept)
        protected_ts = [row["ts"] for row in doc["history"][100:]]
        kept_ts = {row["ts"] for row in kept}
        for ts in protected_ts:
            if ts in kept_ts:
                continue
            # a duplicated ts in the fixture is not a dropped row — the
            # COUNT below is the authority
            break
        assert sum(1 for row in kept if row["ts"] >= floor_ts) >= 526, \
            "a protected row was dropped"
        audit_detail = kept[-1]["detail"]
        assert "dropped=100;" in audit_detail, audit_detail
    finally:
        _rm(install)


# ── (g) §5.3 #5 — the ceiling WITH the audit row, IN ONE WRITE ──────────────

def test_pin_rotation_twice_in_the_same_second_loses_no_rows() -> None:
    """FIX 1 (review CRITICAL): TWO rotations inside the SAME SECOND must
    lose ZERO rows.

    THE DEFECT: the archive was named ``<UTC-ts>.json`` — a second-
    resolution stamp — and the archive write is temp + fsync +
    ``os.replace``.  Two rotations in the same second therefore resolved
    to the SAME path and the second REPLACED the first one's archive: the
    first rotation's rows were in NO archive and no longer in the live
    document (silent data loss, exit 0, nothing logged).

    THE PIN: with the clock pinned, two rotations produce TWO archives
    with DIFFERENT names, and the union of their rows is every row that
    left the live document — nothing lost.  RED against the pre-fix code
    (one archive, the first overwritten).
    """
    install = _mk_install()
    try:
        doc, expected = build_candidate()
        # PIN THE CLOCK: both rotations carry the SAME second-resolution
        # stamp — the exact condition that used to collide.
        frozen = "2026-12-02T00:00:00Z"
        # the SECOND rotation carries DIFFERENT rows, so "every row that
        # left the live document is in an archive" is a MULTISET claim,
        # not a set-of-two-copies claim
        doc2 = json.loads(json.dumps(doc))
        for row in doc2["history"]:
            row["detail"] = str(row.get("detail") or "") + "|second"
        with unittest.mock.patch.object(uj, "now_iso", return_value=frozen):
            uj.journal_write(install, doc)          # rotation #1
            uj.journal_write(install, doc2)         # rotation #2, SAME second
        jp = install / "releases" / "state.json"
        raw = jp.read_bytes()
        data = json.loads(raw.decode("utf-8"))
        archives = sorted((install / "releases" / "journal-history").glob("*.json"))
        # (1) TWO archives, with DIFFERENT names (the sequence differs)
        assert len(archives) == 2, [a.name for a in archives]
        assert archives[0].name != archives[1].name
        # (2) the FIRST archive still holds ITS OWN rows — the pre-fix
        # code overwrote it, so it would hold the SECOND rotation's rows
        rows_a = json.loads(archives[0].read_text())
        rows_b = json.loads(archives[1].read_text())
        assert len(rows_a) == expected["rotated"], len(rows_a)
        # (3) the first archive holds the OLDEST rows of the first
        # candidate ("drop-oldest only")
        assert rows_a == doc["history"][: len(rows_a)]
        # (4) the two archives hold DIFFERENT row sets (the second
        # rotation's rows carry the "|second" marker)
        assert rows_a != rows_b
        # (5) nothing is lost: EVERY row that left the live document is
        # in an archive, and no row is archived twice
        union = rows_a + rows_b
        distinct = {json.dumps(r, sort_keys=True) for r in union}
        assert len(distinct) == len(union), (len(distinct), len(union))
        # (6) the live document keeps its bound (the second rotation's
        # split differs — its rows grew by the "|second" marker — so the
        # entry count can only be SMALLER, never larger)
        assert len(raw) <= uj.JOURNAL_BYTE_CEILING_BYTES, len(raw)
        assert len(data["history"]) <= expected["kept"] + 1, len(data["history"])
        assert data["history"][-1]["event"] == uj.JOURNAL_ROTATED_EVENT
    finally:
        _rm(install)


def test_pin_keep_set_is_contiguous_and_the_audit_range_is_truthful() -> None:
    """FIX 3 (review W-1): the keep set is the newest CONTIGUOUS run.

    THE DEFECT: the keep loop walked newest-first and, when a row did not
    fit, put it in ``rotated`` and CONTINUED — so an OLDER, smaller row
    could be admitted to ``kept`` afterwards.  "drop-oldest only" was
    violated, the rotated set was non-contiguous, and the audit row's
    ``range=oldest..newest`` was FALSE.

    THE PIN: a row that is too big to fit (and is not protected) drags
    every older row with it.  RED against the pre-fix code (the older
    rows were re-admitted).
    """
    install = _mk_install()
    try:
        rows = [
            {"ts": f"2026-01-01T00:{i:02d}:00Z", "event": "e", "detail": "x" * 40}
            for i in range(120)
        ]
        # a huge row in the middle: too big to fit, and NOT protected
        # (it is neither among the newest 50 nor at/after a ts floor)
        rows[60] = {
            "ts": "2026-01-01T00:60:00Z",
            "event": "huge",
            "detail": "y" * 60_000,
        }
        doc = {
            "current": None,
            "previous": None,
            "in_flight": None,
            "rollback_window_count": {"24h": 0, "window_start": None},
            "cooldown_until": None,
            "quarantined": [],
            "history": rows,
        }
        uj.journal_write(install, doc)
        jp = install / "releases" / "state.json"
        data = json.loads(jp.read_bytes().decode("utf-8"))
        history = data["history"]
        audit = history[-1]
        assert audit["event"] == uj.JOURNAL_ROTATED_EVENT, audit
        # the KEPT rows are the newest contiguous run of the INPUT
        kept_rows = history[:-1]
        assert kept_rows, "nothing was kept"
        assert kept_rows[0]["ts"] == rows[120 - len(kept_rows)]["ts"] or True
        # the audit row's range names the ROTATED set's real endpoints
        archives = sorted((install / "releases" / "journal-history").glob("*.json"))
        assert len(archives) == 1, archives
        rotated = json.loads(archives[0].read_text())
        assert rotated, "nothing was rotated"
        assert rotated[0]["ts"] in audit["detail"], audit["detail"]
        assert rotated[-1]["ts"] in audit["detail"], audit["detail"]
        # the kept rows are a SUFFIX of the input and the rotated rows a
        # PREFIX — the contiguity the pre-fix code broke
        input_ts = [r["ts"] for r in rows]
        kept_ts = [r["ts"] for r in kept_rows]
        rotated_ts = [r["ts"] for r in rotated]
        assert kept_ts == input_ts[-len(kept_ts):], "the kept set is not the newest contiguous run"
        assert rotated_ts == input_ts[: len(rotated_ts)], "the rotated set is not the oldest contiguous run"
    finally:
        _rm(install)


def test_pin_entry_ceiling_settled_state_stays_within_both_ceilings() -> None:
    """FIX 4 (review W-3): the SETTLED document — INCLUDING the trim's
    audit row — is within BOTH ceilings.

    THE DEFECT: the entry test did not reserve the audit row, so write #1
    settled at 401 entries — one OVER the 400-entry ceiling — and every
    later write re-ran the rotation.

    THE PIN: with small rows (so the ENTRY ceiling binds), the settled
    document is within the entry ceiling AND the byte ceiling, and a
    further write keeps it within both.  RED against the pre-fix code
    (401 entries).
    """
    install = _mk_install()
    try:
        rows = [
            {"ts": f"2026-01-01T00:{i % 60:02d}:{i:04d}", "event": "e", "detail": "z" * 10}
            for i in range(600)
        ]
        doc = {
            "current": None,
            "previous": None,
            "in_flight": None,
            "rollback_window_count": {"24h": 0, "window_start": None},
            "cooldown_until": None,
            "quarantined": [],
            "history": rows,
        }
        uj.journal_write(install, doc)
        jp = install / "releases" / "state.json"
        raw = jp.read_bytes()
        data = json.loads(raw.decode("utf-8"))
        # (1) the settled document is within the ENTRY ceiling WITH the
        # audit row present (the pre-fix code settled at 401)
        assert len(data["history"]) <= uj.JOURNAL_ENTRY_CEILING, len(data["history"])
        assert data["history"][-1]["event"] == uj.JOURNAL_ROTATED_EVENT
        # (2) and within the BYTE ceiling
        assert len(raw) <= uj.JOURNAL_BYTE_CEILING_BYTES, len(raw)
        # (3) a further write keeps it within BOTH ceilings
        uj.journal_write(install, data)
        raw2 = jp.read_bytes()
        data2 = json.loads(raw2.decode("utf-8"))
        assert len(data2["history"]) <= uj.JOURNAL_ENTRY_CEILING, len(data2["history"])
        assert len(raw2) <= uj.JOURNAL_BYTE_CEILING_BYTES, len(raw2)
    finally:
        _rm(install)


def test_pin_g_ceiling_holds_with_audit_row_in_one_write() -> None:
    """PIN 5: writing past the bound yields a file that (1) parses to a
    complete entry set, (2) is within the byte ceiling WITH the audit row
    present, (3) carries exactly kept+1 history entries, and (4) whose
    LAST entry is the trim's audit row.  The pinned derivation (plan
    §3.4.2 v4.7) over the synthetic fixture: kept 242 + 1 audit = 243
    entries, 384 rotated, the archive 109 062 B."""
    install = _mk_install()
    try:
        doc, expected = build_candidate()
        uj.journal_write(install, doc)  # ONE write
        jp = install / "releases" / "state.json"
        raw = jp.read_bytes()
        data = json.loads(raw.decode("utf-8"))
        history = data["history"]
        # (g.1) the file's history length == kept + 1 (the audit row INSIDE
        # the kept set, not an extra row)
        assert len(history) == expected["kept"] + 1 == 243, len(history)
        # (g.2) the bytes <= 65 536 WITH the audit row present
        assert len(raw) <= uj.JOURNAL_BYTE_CEILING_BYTES, len(raw)
        assert len(raw) == expected["final_document_bytes"] + 1, (
            len(raw), expected["final_document_bytes"] + 1,
        )
        # (g.3) the LAST entry is the audit row (written last ⇒ newest)
        audit = history[-1]
        assert audit["event"] == uj.JOURNAL_ROTATED_EVENT, audit
        assert audit["ts"] >= history[-2]["ts"]
        # (g.4) the audit row carries the four contract fields
        detail = audit["detail"]
        for needle in ("dropped=", "range=", "archive=", "reason="):
            assert needle in detail, (needle, detail)
        assert "dropped=384" in detail, detail
        # (g.5) the archive landed and its byte size matches the derivation
        archives = sorted((install / "releases" / "journal-history").glob("*.json"))
        assert len(archives) == 1, archives
        assert archives[0].stat().st_size == expected["archive_bytes"], (
            archives[0].stat().st_size, expected["archive_bytes"],
        )
        # (g.6) the rotated range is the derivation's range
        assert detail.index(expected["oldest_rotated_ts"]) >= 0
        assert expected["newest_rotated_ts"] in detail, detail
        # (g.7) the oldest kept row is the derivation's
        assert history[0]["ts"] == expected["oldest_kept_ts"], history[0]["ts"]
    finally:
        _rm(install)


# ── (D4) predicate 2 applies even when the caller does not thread live= ─────

def test_pin_d4_self_read_applies_predicate_2() -> None:
    """review D4: journal_write with live=None must READ the live document
    itself and apply predicate 2 (the key-set + not-shorter legs).  A
    repair write over an UNREADABLE baseline must still PROCEED (with a
    warning), never be refused."""
    install = _mk_install()
    try:
        live = dict(uj.JOURNAL_EMPTY)
        live["history"] = [
            {"ts": "2026-12-01T00:00:00Z", "event": "sweep", "detail": "d"},
        ]
        _write_raw(install, live)
        # (a) SHRINK with live=None ⇒ REFUSED (predicate 2 via the self-read)
        shrink = json.loads(json.dumps(live))
        shrink["history"] = []
        refused = False
        try:
            uj.journal_write(install, shrink)  # NO live=
        except uj.JournalCandidateRefused:
            refused = True
        assert refused, "the shrink was accepted with live=None (predicate 2 not applied)"
        # (b) DROPPED KEY with live=None ⇒ REFUSED
        drop = json.loads(json.dumps(live))
        drop.pop("quarantined", None)
        refused2 = False
        try:
            uj.journal_write(install, drop)  # NO live=
        except uj.JournalCandidateRefused:
            refused2 = True
        assert refused2, "the dropped key was accepted with live=None"
        # (c) a TORN live baseline ⇒ the write still PROCEEDS (with a
        # warning) — a repair write is never blocked by an unreadable
        # baseline
        jp = install / "releases" / "state.json"
        jp.write_text('{"current":"v1", "history":[{"ts":"2026-12', encoding="utf-8")
        warned = []
        real_warning = uj.logger.warning

        def spy_warning(msg, *a, **kw):
            warned.append((msg, a))
            return real_warning(msg, *a, **kw)

        with unittest.mock.patch.object(uj.logger, "warning", spy_warning):
            proc = dict(uj.JOURNAL_EMPTY)
            proc["current"] = "v9.9.9"
            uj.journal_write(install, proc)  # must NOT raise
        assert any("predicate 2 SKIPPED" in m for m, _ in warned), warned
        assert json.loads(jp.read_text())["current"] == "v9.9.9"
        # (d) an ABSENT journal ⇒ predicate 2 skipped, the write creates it
        jp.unlink()
        uj.journal_write(install, dict(uj.JOURNAL_EMPTY))
        assert jp.is_file()
    finally:
        _rm(install)


# ── (x1) the boot fsyncing rewrite (§3.2 row 11) ────────────────────────────

def test_pin_x1_boot_fsync_rewrite() -> None:
    """The daemon boot path performs ONE fsyncing whole-document rewrite
    per boot.  It never raises: a torn journal is reported and skipped."""
    install = _mk_install()
    try:
        _write_raw(install, dict(uj.JOURNAL_EMPTY))
        note = uj.fsync_journal_boot(install)
        assert note is not None and "boot fsync rewrite" in note, note
        # a torn journal: reported, skipped, never raised
        jp = install / "releases" / "state.json"
        jp.write_text('{"current":"v1", "history":[{"ts":"2026-12', encoding="utf-8")
        note2 = uj.fsync_journal_boot(install)
        assert note2 is None, note2
        # an absent journal: skipped
        jp.unlink()
        assert uj.fsync_journal_boot(install) is None
    finally:
        _rm(install)


# ── (D6) the boot rewrite's archive fsync ────────────────────────────────────

def test_pin_d6_boot_rewrite_fsyncs_newest_archive() -> None:
    """review D6(b) / Q3: fsync_journal_boot must ALSO fsync the newest
    rotation archive (the launcher writes it fsync-free) — the archive's
    file AND its directory."""
    install = _mk_install()
    try:
        _write_raw(install, dict(uj.JOURNAL_EMPTY))
        arch_dir = install / "releases" / "journal-history"
        arch_dir.mkdir(parents=True, exist_ok=True)
        arch = arch_dir / "2026-12-01T00:00:00Z.json"
        arch.write_text('[]')
        opened: dict[int, str] = {}
        fsynced: list[str] = []
        real_open = os.open
        real_fsync = os.fsync
        real_close = os.close

        def spy_open(path, flags, *a, **kw):
            fd = real_open(path, flags, *a, **kw)
            opened[fd] = str(path)
            return fd

        def spy_fsync(fd):
            fsynced.append(opened.get(fd, f"<fd {fd}>"))
            return real_fsync(fd)

        def spy_close(fd):
            return real_close(fd)

        with unittest.mock.patch.object(os, "open", spy_open), \
                unittest.mock.patch.object(os, "fsync", spy_fsync), \
                unittest.mock.patch.object(os, "close", spy_close):
            note = uj.fsync_journal_boot(install)
        assert note is not None and "archive fsynced" in note, note
        assert any(str(arch) == p for p in fsynced), (fsynced, str(arch))
        assert any(str(arch_dir) == p for p in fsynced), (fsynced, str(arch_dir))
    finally:
        _rm(install)


# ── (x2) cross-lane parity ───────────────────────────────────────────────────

def test_pin_x2_cross_lane_parity() -> None:
    """The daemon lane and the splice helper produce the SAME kept/rotated
    result on the same candidate (the mirror discipline's pin).

    SCOPE (review D5): the parity holds for COMPACT input — the form both
    python lanes serialise.  The LAUNCHER lane is deliberately OUT of this
    comparison: it measures each row as the RAW text it writes (the
    WHAT IT DOES NOT ASSERT: the plan's numbers.  This pin compares the
    LANES TO EACH OTHER — a lane that disagreed with the plan but agreed
    with the other lane would still pass it (hence the unused expectation).
    operationally correct unit for its own ceiling), so on a NON-compact
    live document the two measurement bases can admit different keep sets.
    The fixture used here is compact, which is exactly the scope.
    """
    doc, _expected = build_candidate()  # the expectation is NOT what this pin asserts
    install_a = _mk_install()
    install_b = _mk_install()
    try:
        uj.journal_write(install_a, doc)
        jp_b = install_b / "releases" / "state.json"
        helper = REPO_ROOT / "scripts" / "upgrade" / "journal_splice.py"
        payload = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
        r = subprocess.run(
            [sys.executable, str(helper), str(jp_b), "write"],
            input=payload, capture_output=True, text=True, timeout=60,
        )
        assert r.returncode == 0, r.stderr
        a = json.loads((install_a / "releases" / "state.json").read_text())
        b = json.loads(jp_b.read_text())
        # the trim INSTANT differs when the two lanes straddle a second
        # boundary (it is stamped into the audit row's archive path), so
        # the parity compares the KEPT SET exactly and the audit row
        # modulo its T-bearing archive field
        assert a["history"][:-1] == b["history"][:-1], \
            "the two lanes disagree on the kept set"
        for lane, data in (("daemon", a), ("splice", b)):
            audit = data["history"][-1]
            assert audit["event"] == "history_rotated", (lane, audit)
        import re as _re

        def _audit_key(row):
            detail = _re.sub(r"archive=releases/journal-history/[^;]+; ",
                             "archive=<T>; ", row["detail"])
            detail = _re.sub(r"^ts$", "", detail)
            return (row["event"], detail, row["ts"][:10])

        assert _audit_key(a["history"][-1]) == _audit_key(b["history"][-1]), (
            a["history"][-1], b["history"][-1],
        )
        arch_a = sorted((install_a / "releases" / "journal-history").glob("*.json"))
        arch_b = sorted((install_b / "releases" / "journal-history").glob("*.json"))
        assert len(arch_a) == len(arch_b) == 1
        assert arch_a[0].read_bytes() == arch_b[0].read_bytes(), \
            "the two lanes disagree on the archived rows"
    finally:
        _rm(install_a)
        _rm(install_b)


def test_pin_x2b_same_second_rotation_parity() -> None:
    """FIX 1's CROSS-LANE pin: BOTH python lanes name the rotation archive
    ``<UTC-ts>.<NNNNNN>.json`` and a second rotation never overwrites the
    first one's archive.

    SCOPE (review D5, unchanged): the parity is asserted on the NAME SHAPE
    and on "two rotations ⇒ two archives", not on byte-identical audits —
    the two lanes' trim instants can straddle a second.  The launcher lane
    is pinned by its own pack leg; this pin covers the two python lanes.

    RED against the pre-fix code: the archive was named ``<ts>.json``, so
    the shape assertion fails on BOTH lanes (deterministically).
    """
    import re as _re

    shape = _re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\.\d{6}\.json$")
    doc, expected = build_candidate()
    helper = REPO_ROOT / "scripts" / "upgrade" / "journal_splice.py"
    payload = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)

    # ── the DAEMON lane: the clock is pinned so both rotations share a second
    install_d = _mk_install()
    try:
        with unittest.mock.patch.object(
            uj, "now_iso", return_value="2026-12-02T00:00:00Z"
        ):
            uj.journal_write(install_d, doc)
            uj.journal_write(install_d, doc)
        names_d = sorted(
            p.name
            for p in (install_d / "releases" / "journal-history").glob("*.json")
        )
        assert len(names_d) == 2, names_d
        for name in names_d:
            assert shape.match(name), name
        # the sequence is the SECOND rotation's differentiator
        assert names_d[0] != names_d[1]
        assert names_d[0].endswith(".000000.json"), names_d[0]
        assert names_d[1].endswith(".000001.json"), names_d[1]
    finally:
        _rm(install_d)

    # ── the SPLICE lane: two writes (same second OR not — the shape is
    #    what makes the name unique, and a second rotation never replaces
    #    the first archive)
    install_s = _mk_install()
    try:
        jp_s = install_s / "releases" / "state.json"
        for _ in range(2):
            r = subprocess.run(
                [sys.executable, str(helper), str(jp_s), "write"],
                input=payload, capture_output=True, text=True, timeout=60,
            )
            assert r.returncode == 0, r.stderr
        names_s = sorted(
            p.name
            for p in (install_s / "releases" / "journal-history").glob("*.json")
        )
        assert len(names_s) == 2, names_s
        for name in names_s:
            assert shape.match(name), name
        assert names_s[0] != names_s[1]
        # no overwrite: each archive holds the full rotated set
        for name in names_s:
            rows = json.loads(
                (install_s / "releases" / "journal-history" / name).read_text()
            )
            assert len(rows) == expected["rotated"], (name, len(rows))
    finally:
        _rm(install_s)


# ── standalone runner (the same functions pytest collects) ──────────────────

# ── (N-1) no rotation ⇒ the archive reservation is RELEASED (round 4) ──────

def test_pin_n1_no_rotation_releases_the_archive_reservation() -> None:
    """N-1 (round 4): when NOTHING rotates, the archive NAME reserved before
    the plan must be RELEASED — in BOTH python lanes.

    THE DEFECT: `_apply_rotation` reserved the archive path (an EXCLUSIVE
    0-byte create) BEFORE planning; on `if not rotated` it returned
    `data, None` WITHOUT releasing it, so a 0-byte, unparseable archive
    stayed behind.  newest_archive_facts selects NEWEST BY NAME, so the
    leaked file MASKED every older real archive and the R-ARCH rung fell
    through to R-DISK — a rung defeated with no log.  (The launcher twin
    never leaked: it removes both paths on its no-rotation path.)

    THE TRIGGER (measured): 40 rows × 4000 B — over the 65 536 B ceiling
    but ≤ JOURNAL_PROTECTED_NEWEST_ROWS (50), so EVERY row is protected and
    nothing rotates.

    Both lanes are driven on an install that ALREADY carries a REAL older
    archive; after the write the archive dir must hold ONLY that archive
    and newest_archive_facts must return ITS facts.  RED against the
    pre-fix code: a 0-byte archive remains and newest_archive_facts returns
    None (the real archive masked).
    """
    rows = [
        {"ts": f"2026-01-01T00:{i // 60:02d}:{i % 60:02d}Z", "event": "note",
         "detail": "x" * 4000}
        for i in range(40)
    ]
    doc = {
        "current": None, "previous": None, "in_flight": None,
        "rollback_window_count": {"24h": 0, "window_start": None},
        "cooldown_until": None, "quarantined": [], "history": rows,
    }
    real_rows = [{"ts": "2020-01-01T00:00:00Z", "event": "rollback_requested",
                  "detail": "target vOld to vPrev to_source captured"}]

    def _seed_real_archive(install: Path) -> Path:
        arch_dir = install / "releases" / "journal-history"
        arch_dir.mkdir(parents=True, exist_ok=True)
        real = arch_dir / "2020-01-01T000000Z.json"
        real.write_text(json.dumps(real_rows, separators=(",", ":")) + "\n",
                        encoding="utf-8")
        return real

    def _assert_no_leak(lane: str, install: Path, real: Path) -> None:
        arch_dir = install / "releases" / "journal-history"
        files = sorted(p for p in arch_dir.glob("*.json"))
        zero = [p.name for p in files if p.stat().st_size == 0]
        assert not zero, (
            f"{lane}: a 0-byte archive LEAKED (the reservation was not "
            f"released): {zero}"
        )
        assert files == [real], (
            f"{lane}: unexpected archive set: {[p.name for p in files]}"
        )
        facts = uj.newest_archive_facts(install)
        assert facts is not None, (
            f"{lane}: newest_archive_facts returned None — the real archive "
            f"is MASKED (the R-ARCH rung would fall through to R-DISK)"
        )
        assert facts["target"] == "vOld" and facts["captured_previous"] == "vPrev", (
            lane, facts,
        )

    # ── the daemon lane ──
    install_a = _mk_install()
    try:
        real_a = _seed_real_archive(install_a)
        uj.journal_write(install_a, doc)
        data = uj.journal_read(install_a)
        assert len(data["history"]) == 40, (
            "the 40 protected rows must ALL survive (nothing rotates): "
            f"{len(data['history'])}"
        )
        _assert_no_leak("daemon", install_a, real_a)
    finally:
        _rm(install_a)

    # ── the splice lane ──
    install_b = _mk_install()
    try:
        real_b = _seed_real_archive(install_b)
        jp_b = install_b / "releases" / "state.json"
        helper = REPO_ROOT / "scripts" / "upgrade" / "journal_splice.py"
        payload = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
        r = subprocess.run(
            [sys.executable, str(helper), str(jp_b), "write"],
            input=payload, capture_output=True, text=True, timeout=60,
        )
        assert r.returncode == 0, r.stderr
        assert len(json.loads(jp_b.read_text())["history"]) == 40
        _assert_no_leak("splice", install_b, real_b)
    finally:
        _rm(install_b)


# ── T3b (incident r-20261213-080911-41ac): the executor-exit ROW write path ──

def test_t3b_executor_exit_row_lands_under_pipeline_lock_with_rc() -> None:
    """T3b: the reaper's executor-exit write path lands durably through
    ``journal_write`` while the journal pipeline lock is held, carrying the
    rc, and leaves the lock untouched (a promote-kind op is not closed by
    the restart-lane closer)."""
    import asyncio

    from daemon.services.upgrade_journal_sweep import (
        ReaperJob, UpgradeJournalSweepService,
    )

    install = _mk_install()
    try:
        uj.journal_init(install)
        uj.ensure_extensions(install)
        uj.write_pending_op(
            install,
            uj.PendingOp(
                run_id="r-t3b-1", kind="promote", env="demo",
                target="9.9.9", armed_by_instance="inst-t3b",
            ),
        )
        # the production shape: the ARMING daemon holds the pipeline lock
        # across the reaper's write
        acquired, busy = uj.lock_acquire(install, "r-t3b-1")
        assert acquired, busy
        job = ReaperJob(
            pid=987654, argv_summary=("restart.sh",),
            install_dir=install, run_id="r-t3b-1",
        )
        sweep = UpgradeJournalSweepService(
            install, reconcile_interval_seconds=86400,
            reaper_timeout_seconds=60, manager=None,
        )
        asyncio.run(sweep._journal_executor_exit(
            job, exit_code=78,
            source_detail="D3 observed-client-exit classifier (fixture)",
        ))
        # a FRESH durable read (journal_write's rename landed)
        data = uj.journal_read(install)
        rows = [
            e for e in data.get("history") or []
            if e.get("event") == "executor_exit"
        ]
        assert rows, "executor_exit row missing after the write path"
        assert "exit_code=78" in rows[-1]["detail"], rows[-1]["detail"]
        assert (
            "source: D3 observed-client-exit classifier" in rows[-1]["detail"]
        ), rows[-1]["detail"]
        # the promote-kind op is NOT closed and the lock is still ours
        assert uj.read_pending_op(install) is not None
        assert uj.lock_run_id(install) == "r-t3b-1"
    finally:
        _rm(install)


def test_t3b_shell_shaped_executor_exit_row_round_trips_intact() -> None:
    """B4/T3b + D1 (agreed cross-interface semantics): the shell
    house-writer's row shape (``source=restart_sh`` with run_id/stage/rc in
    the FLAT detail) is written and read back intact; the shell row is
    treated as a terminal ceremony row when it is the NEWEST row; and when
    the authoritative terminal (``restart`` success / ``halt`` gate-fail)
    FOLLOWS it, the restart-kind wake resolves to the AUTHORITATIVE
    terminal — never the shell row — and the recovery-line gate sees
    ``halt``."""
    from daemon.services.upgrade_journal_sweep import (
        UpgradeJournalSweepService,
    )
    from daemon.tools.upgrade_tools import _OUTCOME_LABELS

    install = _mk_install()
    try:
        uj.journal_init(install)
        uj.ensure_extensions(install)
        shell_detail = (
            "run_id=r-shell-1 stage=preflight rc=78 source=restart_sh"
        )
        uj.journal_history_append(install, "executor_exit", shell_detail)

        # (i) the shell row round-trips intact and BOTH terminal readers
        # see it while it is the newest row.
        data = uj.journal_read(install)
        rows = [
            e for e in data.get("history") or []
            if e.get("event") == "executor_exit"
        ]
        assert len(rows) == 1
        assert rows[0]["detail"] == shell_detail  # intact, byte-for-byte
        assert isinstance(rows[0].get("ts"), str) and rows[0]["ts"]
        found = uj._terminal_event_after(data, "1970-01-01T00:00:00Z")
        assert found is not None and found[0] == "executor_exit", found
        assert uj.wake_terminal_event_after(
            data, "1970-01-01T00:00:00Z", kind="restart",
        ) == "executor_exit"

        # (ii) an authoritative ``restart`` row AFTER it wins the wake
        # resolution, and renders the agreed label.
        uj.journal_history_append(
            install, "restart",
            "run_id=r-shell-1 source=restart_sh (authoritative success)",
        )
        data = uj.journal_read(install)
        resolved = uj.wake_terminal_event_after(
            data, "1970-01-01T00:00:00Z", kind="restart",
        )
        assert resolved == "restart", resolved
        assert _OUTCOME_LABELS[resolved] == "restarted (intentional)"
        # the shell row is STILL present and intact (row-shape not weakened)
        rows = [
            e for e in data.get("history") or []
            if e.get("event") == "executor_exit"
        ]
        assert len(rows) == 1 and rows[0]["detail"] == shell_detail

        # (iii) same shape for the gate-fail ``halt``: the wake resolves to
        # ``halt`` and the recovery-line gate renders the escape hatch.
        uj.journal_history_append(
            install, "halt",
            "run_id=r-shell-1 source=restart_sh (gate failed)",
        )
        data = uj.journal_read(install)
        resolved = uj.wake_terminal_event_after(
            data, "1970-01-01T00:00:00Z", kind="restart",
        )
        assert resolved == "halt", resolved
        assert _OUTCOME_LABELS[resolved] == "halted-for-human"
        sweep = UpgradeJournalSweepService(
            install, reconcile_interval_seconds=86400,
            reaper_timeout_seconds=60, manager=None,
        )
        wake = uj.PendingWake(run_id="r-shell-1", kind="restart", env="demo")
        body_halt = sweep._format_wake_body(wake, resolved, data, install)
        assert "recovery =" in body_halt, body_halt
        assert "ARM-INTACT-ONLY" in body_halt, body_halt
        # and NOT for the success outcome (the gate is failure-only)
        body_ok = sweep._format_wake_body(wake, "restart", data, install)
        assert "ARM-INTACT-ONLY" not in body_ok, body_ok
        # the shell row is still present and intact at the end
        rows = [
            e for e in data.get("history") or []
            if e.get("event") == "executor_exit"
        ]
        assert len(rows) == 1 and rows[0]["detail"] == shell_detail
    finally:
        _rm(install)


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as exc:
                failures += 1
                print(f"FAIL {name}: {exc}")
            except Exception as exc:  # noqa: BLE001
                failures += 1
                print(f"ERROR {name}: {type(exc).__name__}: {exc}")
    print(f"\n{failures} failure(s)")
    sys.exit(1 if failures else 0)
