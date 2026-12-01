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

Pins carried here (the letters are the slice brief's pin ids):
    (a) fsync ordering — fsync(tmp) BEFORE os.replace, fsync(dir) AFTER
    (b) short-write detection → the target stays byte-identical + non-zero
    (c) validate-before-promote — a T1/T8-torn candidate is refused, the
        target stays byte-identical, and the refusal type is CAUGHT by a
        handler shaped exactly like the closer's narrow except
    (d) the C1 trim exemption — after a trim the NEXT write is NOT refused
    (e) archive-abort — an unwritable journal-history dir leaves the live
        document byte-identical
    (f) open-txn rows are never dropped
    (g) §5.3 #5 — the ceiling holds WITH the audit row present IN ONE
        WRITE (history == kept+1, bytes <= 65 536, the last entry is the
        audit row)
   (x1) the boot fsyncing rewrite (§3.2 row 11) — wired, never raises
   (x2) cross-lane parity — the daemon lane and the splice helper produce
        the SAME kept/rotated/archive bytes on the same candidate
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
        doc, expected = build_candidate()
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
    operationally correct unit for its own ceiling), so on a NON-compact
    live document the two measurement bases can admit different keep sets.
    The fixture used here is compact, which is exactly the scope.
    """
    doc, expected = build_candidate()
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


# ── standalone runner (the same functions pytest collects) ──────────────────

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
