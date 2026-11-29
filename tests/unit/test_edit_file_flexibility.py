"""Phase A+B tests for edit_file flexibility + reliability (new call shape).

Covers the two-engine dispatch, the three-level `replace` cascade, `apply_patch`,
and the line-addressed operations (replace_lines/insert/delete), plus the
shared engine (line model, EOL/BOM, bytes atomic writer, lock, CAS,
verification/restore, JSON envelope, legacy isolation). The module is a
single cohesive pure-transformation engine with zero I/O. New file only; no
existing test file is modified.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from pathlib import Path

import pytest

from daemon.tools.filesystem import edit_file


def _invoke(path, **kw):
    return edit_file.invoke({"path": str(path), **kw})


def _json(res):
    return json.loads(res)


# ---------------------------------------------------------------------------
# Legacy isolation (D1)
# ---------------------------------------------------------------------------


class TestLegacyIsolation:
    def test_legacy_exact_strings_unchanged(self, tmp_path):
        target = tmp_path / "legacy.txt"
        target.write_text("hello world\n", encoding="utf-8")
        res = _invoke(target, old_string="hello", new_string="hi")
        assert res == f"SUCCESS: Replaced 1 occurrence in {target}"

    def test_legacy_crlf_fold_untouched_become_lf(self, tmp_path):
        target = tmp_path / "crlf.txt"
        target.write_bytes(b"alpha=1\r\nbeta=2\r\n")
        res = _invoke(target, old_string="alpha=1\n", new_string="ALPHA=1\n")
        assert res.startswith("SUCCESS")
        assert target.read_bytes() == b"ALPHA=1\nbeta=2\n"

    def test_explicit_operation_replace_returns_json(self, tmp_path):
        target = tmp_path / "j.txt"
        target.write_text("hello world\n", encoding="utf-8")
        res = _invoke(target, old_string="hello", new_string="hi", operation="replace")
        data = _json(res)
        assert data["success"] is True
        assert data["strategy_used"] == "exact"
        assert data["operation"] == "replace"

    def test_legacy_empty_old_string_error_no_write(self, tmp_path):
        target = tmp_path / "e.txt"
        target.write_bytes(b"unchanged")
        res = _invoke(target, old_string="", new_string="x")
        assert res == "ERROR: old_string must not be empty"
        assert target.read_bytes() == b"unchanged"

    def test_new_shape_empty_old_string_invalid_params(self, tmp_path):
        target = tmp_path / "e2.txt"
        target.write_bytes(b"unchanged")
        res = _invoke(target, old_string="", new_string="x", operation="replace")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"
        assert target.read_bytes() == b"unchanged"

    def test_legacy_ambiguous_rejected(self, tmp_path):
        target = tmp_path / "amb.txt"
        target.write_text("x\nx\n", encoding="utf-8")
        res = _invoke(target, old_string="x", new_string="y")
        assert res.startswith("ERROR: String found 2 times")


# ---------------------------------------------------------------------------
# exact (D3)
# ---------------------------------------------------------------------------


class TestExact:
    def test_unique(self, tmp_path):
        target = tmp_path / "u.txt"
        target.write_text("foo bar\n", encoding="utf-8")
        res = _invoke(target, old_string="foo", new_string="baz", operation="replace")
        data = _json(res)
        assert data["success"] is True
        assert data["strategy_used"] == "exact"
        assert data["replacements"] == 1
        assert target.read_text() == "baz bar\n"

    def test_not_found(self, tmp_path):
        target = tmp_path / "nf.txt"
        target.write_text("foo bar\n", encoding="utf-8")
        orig = target.read_bytes()
        res = _invoke(target, old_string="zzz", new_string="y", operation="replace")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "OLD_STRING_NOT_FOUND"
        assert "suggested_actions" in data
        assert target.read_bytes() == orig

    def test_ambiguous(self, tmp_path):
        target = tmp_path / "am.txt"
        target.write_text("x\nx\n", encoding="utf-8")
        res = _invoke(target, old_string="x", new_string="y", operation="replace")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "AMBIGUOUS_MATCH"
        assert data["match_count"] == 2
        assert len(data["candidates"]) == 2

    def test_replace_all(self, tmp_path):
        target = tmp_path / "ra.txt"
        target.write_text("x\nx\nx\n", encoding="utf-8")
        res = _invoke(
            target, old_string="x", new_string="y", operation="replace", replace_all=True
        )
        data = _json(res)
        assert data["success"] is True
        assert data["replacements"] == 3
        assert target.read_text() == "y\ny\ny\n"

    def test_exact_replace_all_multiline_affected_ranges(self, tmp_path):
        # exact + replace_all multi-window: pos_in_orig sign must map each
        # window to its own original line range (regression for the sign bug).
        target = tmp_path / "ra2.txt"
        target.write_text("a\nb\na\nb\na\nb\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="a\nb",
            new_string="z",
            operation="replace",
            match_mode="exact",
            replace_all=True,
        )
        data = _json(res)
        assert data["success"] is True
        assert data["replacements"] == 3
        assert data["affected_ranges"] == [
            {"start_line": 1, "end_line": 1},
            {"start_line": 2, "end_line": 2},
            {"start_line": 3, "end_line": 3},
        ]
        assert target.read_bytes() == b"z\nz\nz\n"


# ---------------------------------------------------------------------------
# normalized (D3/D4)
# ---------------------------------------------------------------------------


class TestNormalized:
    def test_indent_drift_2_vs_4(self, tmp_path):
        target = tmp_path / "ind.txt"
        target.write_text("class A:\n        self.x = 1\n        self.y = 2\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="self.x = 1\nself.y = 2",
            new_string="self.x = 9\nself.y = 10",
            operation="replace",
            match_mode="normalized",
        )
        data = _json(res)
        assert data["success"] is True
        assert data["strategy_used"] == "normalized"
        assert data["indentation_adjusted"] is True
        assert target.read_text() == "class A:\n        self.x = 9\n        self.y = 10\n"

    def test_tabs_vs_spaces(self, tmp_path):
        target = tmp_path / "tabs.txt"
        target.write_text("\tdef f():\n\t    return 1\n\t    return 2\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="return 1\nreturn 2",
            new_string="return 9\nreturn 10",
            operation="replace",
            match_mode="normalized",
        )
        data = _json(res)
        assert data["success"] is True
        assert target.read_text() == "\tdef f():\n\t    return 9\n\t    return 10\n"

    def test_intra_line_whitespace(self, tmp_path):
        target = tmp_path / "ws.txt"
        target.write_text("a   b\nc\td\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="a b\nc d",
            new_string="A B\nC D",
            operation="replace",
            match_mode="normalized",
        )
        data = _json(res)
        assert data["success"] is True
        assert target.read_text() == "A B\nC D\n"

    def test_two_identical_blocks_ambiguous(self, tmp_path):
        target = tmp_path / "two.txt"
        target.write_text("x = 1\ny = 2\nx = 1\ny = 2\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="x = 1\ny = 2",
            new_string="X",
            operation="replace",
            match_mode="normalized",
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "AMBIGUOUS_MATCH"

    def test_indentation_adjusted_false(self, tmp_path):
        target = tmp_path / "same.txt"
        target.write_text("    a = 1\n    b = 2\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="    a  =  1\n    b  =  2",
            new_string="    a = 9\n    b = 10",
            operation="replace",
            match_mode="normalized",
        )
        data = _json(res)
        assert data["success"] is True
        assert data["indentation_adjusted"] is False

    def test_partial_line_needle_not_found(self, tmp_path):
        target = tmp_path / "part.txt"
        target.write_text("hello world\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="wor x",
            new_string="W",
            operation="replace",
            match_mode="normalized",
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "OLD_STRING_NOT_FOUND"


# ---------------------------------------------------------------------------
# fuzzy (D3)
# ---------------------------------------------------------------------------


class TestFuzzy:
    def test_unique_similar(self, tmp_path):
        target = tmp_path / "f.txt"
        target.write_text("alpha one\nalpha two\nalpha three\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="alpha one\nalpha TOO\nalpha three",
            new_string="REPLACED",
            operation="replace",
            match_mode="fuzzy",
        )
        data = _json(res)
        assert data["success"] is True
        assert data["strategy_used"] == "fuzzy"
        assert "similarity" in data
        assert data["similarity"] >= 0.9
        assert target.read_text().startswith("REPLACED")

    def test_two_clusters_within_margin_ambiguous(self, tmp_path):
        # two distinct similar blocks (both close to the needle)
        target = tmp_path / "f2.txt"
        target.write_text(
            "alpha one\nalpha two\nalpha three\n\n"
            "alpha one\nalpha two\nalpha three\n",
            encoding="utf-8",
        )
        res = _invoke(
            target,
            old_string="alpha one\nalpha TOO\nalpha three",
            new_string="REPLACED",
            operation="replace",
            match_mode="fuzzy",
            similarity_margin=0.5,
        )
        data = _json(res)
        # With a huge margin, runner-up is within margin -> ambiguous.
        assert data["success"] is False
        assert data["error"] == "AMBIGUOUS_MATCH"

    def test_0_89_not_found_unless_lowered(self, tmp_path):
        target = tmp_path / "f3.txt"
        target.write_text("alpha one\nalpha two\nalpha three\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="alpha one\nalpha XXXXXXXXXXXXXXXXXX\nalpha three",
            new_string="REPLACED",
            operation="replace",
            match_mode="fuzzy",
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "OLD_STRING_NOT_FOUND"
        # lowered threshold succeeds
        res2 = _invoke(
            target,
            old_string="alpha one\nalpha XXXXXXXXXXXXXXXXXX\nalpha three",
            new_string="REPLACED",
            operation="replace",
            match_mode="fuzzy",
            min_similarity=0.5,
        )
        data2 = _json(res2)
        assert data2["success"] is True

    def test_overlapping_windows_no_self_ambiguate(self, tmp_path):
        target = tmp_path / "f4.txt"
        target.write_text("alpha one\nalpha two\nalpha three\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="alpha one\nalpha two\nalpha three",
            new_string="REPLACED",
            operation="replace",
            match_mode="fuzzy",
        )
        data = _json(res)
        assert data["success"] is True

    def test_fuzzy_scan_limit(self, tmp_path):
        # 6000 lines of 'x' -> candidate windows exceed 5000
        target = tmp_path / "big.txt"
        target.write_text(("x\n" * 6000), encoding="utf-8")
        res = _invoke(
            target,
            old_string="x\ny",
            new_string="R",
            operation="replace",
            match_mode="fuzzy",
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "FUZZY_SCAN_LIMIT"

    def test_out_of_range_thresholds(self, tmp_path):
        target = tmp_path / "t.txt"
        target.write_text("a\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="a",
            new_string="b",
            operation="replace",
            match_mode="fuzzy",
            min_similarity=1.5,
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"
        res2 = _invoke(
            target,
            old_string="a",
            new_string="b",
            operation="replace",
            match_mode="fuzzy",
            similarity_margin=-0.1,
        )
        data2 = _json(res2)
        assert data2["success"] is False
        assert data2["error"] == "INVALID_PARAMS"

    def test_fuzzy_plus_replace_all_invalid(self, tmp_path):
        target = tmp_path / "t2.txt"
        target.write_text("a\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="a",
            new_string="b",
            operation="replace",
            match_mode="fuzzy",
            replace_all=True,
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"

    def test_min_similarity_with_exact_invalid(self, tmp_path):
        target = tmp_path / "t3.txt"
        target.write_text("a\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="a",
            new_string="b",
            operation="replace",
            match_mode="exact",
            min_similarity=0.9,
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"


# ---------------------------------------------------------------------------
# EOL / BOM (D5)
# ---------------------------------------------------------------------------


class TestEolBom:
    def test_crlf_preserved(self, tmp_path):
        target = tmp_path / "crlf.txt"
        target.write_bytes(b"alpha=1\r\nbeta=2\r\n")
        # normalized replace of the whole first line block
        res = _invoke(
            target,
            old_string="alpha=1\nbeta=2",
            new_string="ALPHA=1\nBETA=2",
            operation="replace",
            match_mode="normalized",
        )
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"ALPHA=1\r\nBETA=2\r\n"

    def test_lf_stays_lf(self, tmp_path):
        target = tmp_path / "lf.txt"
        target.write_bytes(b"alpha=1\nbeta=2\n")
        res = _invoke(
            target,
            old_string="alpha=1",
            new_string="ALPHA=1",
            operation="replace",
        )
        assert target.read_bytes() == b"ALPHA=1\nbeta=2\n"

    def test_mixed_eol_untouched_preserved(self, tmp_path):
        target = tmp_path / "mixed.txt"
        target.write_bytes(b"line1\r\nline2\nline3\r")
        res = _invoke(
            target,
            old_string="line2",
            new_string="LINE2",
            operation="replace",
        )
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"line1\r\nLINE2\nline3\r"

    def test_bom_preserved_and_matching(self, tmp_path):
        target = tmp_path / "bom.txt"
        target.write_bytes(b"\xef\xbb\xbf" + b"alpha=1\nbeta=2\n")
        res = _invoke(
            target,
            old_string="alpha=1",
            new_string="ALPHA=1",
            operation="replace",
        )
        data = _json(res)
        assert data["success"] is True
        assert data.get("bom") is True
        assert target.read_bytes().startswith(b"\xef\xbb\xbf")
        assert b"ALPHA=1" in target.read_bytes()

    def test_no_trailing_newline_preserved(self, tmp_path):
        target = tmp_path / "notrail.txt"
        target.write_bytes(b"alpha=1\nbeta=2")
        res = _invoke(
            target,
            old_string="alpha=1\nbeta=2",
            new_string="ALPHA=1\nBETA=2",
            operation="replace",
            match_mode="normalized",
        )
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"ALPHA=1\nBETA=2"


# ---------------------------------------------------------------------------
# atomicity (D5/D7)
# ---------------------------------------------------------------------------


class TestAtomicity:
    def test_os_replace_fault_bytes_identical(self, tmp_path, monkeypatch):
        target = tmp_path / "atom.txt"
        target.write_text("original content\n", encoding="utf-8")
        original = target.read_bytes()

        def boom(src, dst):
            raise OSError("injected: rename failed")

        monkeypatch.setattr(os, "replace", boom)
        res = _invoke(target, old_string="original", new_string="edited", operation="replace")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "IO_ERROR"
        assert target.read_bytes() == original
        assert list(tmp_path.glob(".*.tmp-*")) == []

    def test_read_back_mismatch_verification_failed_restored(self, tmp_path, monkeypatch):
        import daemon.tools.filesystem as fs

        target = tmp_path / "drift.txt"
        target.write_text("alpha=1\n", encoding="utf-8")
        original = target.read_bytes()

        real_replace = os.replace
        calls = {"n": 0}

        def evil_replace(src, dst):
            # corrupt on the FIRST replace only (the write); the restore's
            # replace must succeed so restored:true.
            calls["n"] += 1
            real_replace(src, dst)
            if calls["n"] == 1:
                with open(dst, "ab") as f:
                    f.write(b"CORRUPT")

        monkeypatch.setattr(os, "replace", evil_replace)
        res = _invoke(target, old_string="alpha=1", new_string="ALPHA=1", operation="replace")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "VERIFICATION_FAILED"
        assert data.get("restored") is True
        assert target.read_bytes() == original

    def test_cas_stale_content_external_change_intact(self, tmp_path, monkeypatch):
        target = tmp_path / "cas.txt"
        target.write_text("original content\n", encoding="utf-8")
        original = target.read_bytes()

        real_fsync = os.fsync
        fired = {"n": 0}

        def racing_fsync(fd):
            real_fsync(fd)
            if fired["n"] == 0:
                fired["n"] += 1
                target.write_bytes(b"EXTERNAL\r\n")

        monkeypatch.setattr(os, "fsync", racing_fsync)
        res = _invoke(target, old_string="original", new_string="edited", operation="replace")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "STALE_CONTENT"
        # external change stays
        assert target.read_bytes() == b"EXTERNAL\r\n"

    def test_expected_hash_mismatch(self, tmp_path):
        target = tmp_path / "hash.txt"
        target.write_text("alpha=1\n", encoding="utf-8")
        original = target.read_bytes()
        res = _invoke(
            target,
            old_string="alpha=1",
            new_string="ALPHA=1",
            operation="replace",
            expected_hash="0" * 64,
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "STALE_CONTENT"
        assert "file_hash" in data
        assert target.read_bytes() == original


# ---------------------------------------------------------------------------
# path rules (D5/D9)
# ---------------------------------------------------------------------------


class TestPathRules:
    def test_relative_with_workdir_ok(self, tmp_path):
        target = tmp_path / "rel.txt"
        target.write_text("hi\n", encoding="utf-8")
        res = _invoke(target.name, old_string="hi", new_string="bye", operation="replace", workdir=str(tmp_path))
        data = _json(res)
        assert data["success"] is True
        assert (tmp_path / "rel.txt").read_text() == "bye\n"

    def test_escape_invalid_path(self, tmp_path):
        res = _invoke("../../../../../../etc/passwd", old_string="x", new_string="y", operation="replace", workdir=str(tmp_path))
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PATH"

    def test_prompt_artifact_refused(self, tmp_path, monkeypatch):
        import daemon.tools.prompt_artifacts as pa

        pa.reset_agents_roots_cache()
        agents_root = tmp_path / "agents"
        agents_root.mkdir()
        baby = agents_root / "_baby_template"
        baby.mkdir()
        test_agent = agents_root / "test_agent"
        test_agent.mkdir()
        for d in (baby, test_agent):
            for fname in ("soul.md",):
                (d / fname).write_text("# soul\n", encoding="utf-8")
        monkeypatch.setattr(pa, "_DEFAULT_AGENTS_ROOTS_CACHE", (agents_root,))
        target = test_agent / "soul.md"
        original = target.read_bytes()
        res = _invoke(target, old_string="# soul", new_string="# changed", operation="replace")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "REFUSED"
        assert target.read_bytes() == original
        pa.reset_agents_roots_cache()


# ---------------------------------------------------------------------------
# concurrency (race-fix pattern)
# ---------------------------------------------------------------------------


class TestConcurrency:
    def test_threads_no_lost_update(self, tmp_path):
        target = tmp_path / "conc.txt"
        n = 8
        target.write_text("".join(f"line{i}=0\n" for i in range(n)), encoding="utf-8")
        errors = []

        def worker(i):
            try:
                res = _invoke(
                    target,
                    old_string=f"line{i}=0",
                    new_string=f"line{i}=1",
                    operation="replace",
                )
                data = _json(res)
                if not data["success"]:
                    errors.append((i, res))
            except Exception as e:
                errors.append((i, str(e)))

        ts = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        assert errors == [], errors
        text = target.read_text()
        for i in range(n):
            assert f"line{i}=1" in text


# ---------------------------------------------------------------------------
# apply_patch (D6)
# ---------------------------------------------------------------------------


class TestApplyPatch:
    def test_valid_single_hunk(self, tmp_path):
        target = tmp_path / "p.txt"
        target.write_bytes(b"def foo():\n    return 1\n\ndef bar():\n    return 2\n")
        patch = "--- a/p.txt\n+++ b/p.txt\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 42\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        assert data["hunks_applied"] == 1
        assert data["patch_offsets"] == [0]
        assert target.read_bytes() == b"def foo():\n    return 42\n\ndef bar():\n    return 2\n"

    def test_multi_hunk(self, tmp_path):
        target = tmp_path / "m.txt"
        target.write_bytes(b"a\nb\nc\nd\ne\n")
        patch = (
            "--- a/m.txt\n+++ b/m.txt\n"
            "@@ -1,1 +1,1 @@\n-a\n+A\n"
            "@@ -5,1 +5,1 @@\n-e\n+E\n"
        )
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        assert data["hunks_applied"] == 2
        assert target.read_bytes() == b"A\nb\nc\nd\nE\n"

    def test_offset(self, tmp_path):
        target = tmp_path / "off.txt"
        target.write_bytes(b"xxx\n" + b"a\nb\nc\n" + b"yyy\n")
        patch = "--- a/off.txt\n+++ b/off.txt\n@@ -1,1 +1,1 @@\n-a\n+A\n"
        # declared start line 1 mismatches; unique match at offset +1 (after the xxx)
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        assert data["patch_offsets"] == [1]
        assert b"A" in target.read_bytes()

    def test_conflict_bytes_unchanged(self, tmp_path):
        target = tmp_path / "cf.txt"
        target.write_bytes(b"def foo():\n    return 1\n")
        original = target.read_bytes()
        patch = "--- a/cf.txt\n+++ b/cf.txt\n@@ -1,2 +1,2 @@\n def foo():\n-    return 999\n+    return 42\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "PATCH_CONFLICT"
        assert target.read_bytes() == original

    def test_partially_applicable_conflict(self, tmp_path):
        target = tmp_path / "pa.txt"
        target.write_bytes(b"a\nb\nc\n")
        original = target.read_bytes()
        patch = (
            "--- a/pa.txt\n+++ b/pa.txt\n"
            "@@ -1,2 +1,2 @@\n-a\n+A\n-b\n+B\n"
            "@@ -10,1 +10,1 @@\n-z\n+Z\n"
        )
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] in ("PATCH_CONFLICT", "INVALID_PATCH_FORMAT")
        assert target.read_bytes() == original

    def test_bad_counts(self, tmp_path):
        target = tmp_path / "bc.txt"
        target.write_bytes(b"a\nb\n")
        res = _invoke(
            target,
            patch="--- a/bc.txt\n+++ b/bc.txt\n@@ -1,3 +1,1 @@\n-a\n+b\n",
            operation="apply_patch",
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PATCH_FORMAT"

    def test_begin_patch_invalid_format(self, tmp_path):
        target = tmp_path / "bp.txt"
        target.write_bytes(b"a\n")
        res = _invoke(
            target,
            patch="*** Begin Patch\n*** Update File: bp.txt\n@@\n-a\n+b\n",
            operation="apply_patch",
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PATCH_FORMAT"

    def test_two_file_pairs(self, tmp_path):
        target = tmp_path / "two.txt"
        target.write_bytes(b"a\n")
        res = _invoke(
            target,
            patch=(
                "--- a/two.txt\n+++ b/two.txt\n@@ -1,1 +1,1 @@\n-a\n+A\n"
                "--- a/other.txt\n+++ b/other.txt\n@@ -1,1 +1,1 @@\n-x\n+X\n"
            ),
            operation="apply_patch",
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PATCH_FORMAT"

    def test_path_mismatch(self, tmp_path):
        target = tmp_path / "pm.txt"
        target.write_bytes(b"a\n")
        res = _invoke(
            target,
            patch="--- a/other.txt\n+++ b/other.txt\n@@ -1,1 +1,1 @@\n-a\n+A\n",
            operation="apply_patch",
        )
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PATCH_FORMAT"

    def test_no_newline_marker(self, tmp_path):
        target = tmp_path / "nn.txt"
        target.write_bytes(b"a\nb")
        res = _invoke(
            target,
            patch="--- a/nn.txt\n+++ b/nn.txt\n@@ -1,2 +1,2 @@\n a\n-b\n+B\n\\ No newline at end of file\n",
            operation="apply_patch",
        )
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"a\nB"

    def test_crlf_file_preserved(self, tmp_path):
        target = tmp_path / "crlf.txt"
        target.write_bytes(b"def foo():\r\n    return 1\r\n")
        patch = "--- a/crlf.txt\n+++ b/crlf.txt\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 42\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"def foo():\r\n    return 42\r\n"

    def test_ranges_reported(self, tmp_path):
        target = tmp_path / "rg.txt"
        target.write_bytes(b"a\nb\nc\n")
        patch = "--- a/rg.txt\n+++ b/rg.txt\n@@ -2,1 +2,1 @@\n-b\n+B\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        assert data["affected_ranges"] == [{"start_line": 2, "end_line": 2}]
        assert data["lines_added"] == 1
        assert data["lines_removed"] == 1

    def test_strict_param_matrix(self, tmp_path):
        target = tmp_path / "sp.txt"
        target.write_text("a\n", encoding="utf-8")
        # old_string with apply_patch -> INVALID_PARAMS
        res = _invoke(target, old_string="a", patch="x", operation="apply_patch")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"
        # unknown op
        res2 = _invoke(target, old_string="a", new_string="b", operation="frob")
        data2 = _json(res2)
        assert data2["success"] is False
        assert data2["error"] == "INVALID_PARAMS"
        # replace_all is forbidden with replace_lines (phase B wired)
        res3 = _invoke(target, start_line=1, end_line=1, new_string="b", operation="replace_lines", replace_all=True)
        data3 = _json(res3)
        assert data3["success"] is False
        assert data3["error"] == "INVALID_PARAMS"


# ---------------------------------------------------------------------------
# Fix-iteration 1 acceptance tests (F1, F2, F4)
# ---------------------------------------------------------------------------


class TestFixF1NonOverlappingReplaceAll:
    def test_single_overlap(self, tmp_path):
        target = tmp_path / "f1.txt"
        target.write_text("a\na\na\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="a\na",
            new_string="b",
            operation="replace",
            match_mode="normalized",
            replace_all=True,
        )
        data = _json(res)
        assert data["success"] is True
        assert data["replacements"] == 1
        assert data["affected_ranges"] == [{"start_line": 1, "end_line": 1}]
        assert target.read_bytes() == b"b\na\n"

    def test_three_windows(self, tmp_path):
        target = tmp_path / "f1b.txt"
        target.write_text("a\na\na\na\na\na\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="a\na",
            new_string="b",
            operation="replace",
            match_mode="normalized",
            replace_all=True,
        )
        data = _json(res)
        assert data["success"] is True
        assert data["replacements"] == 3
        assert data["affected_ranges"] == [
            {"start_line": 1, "end_line": 1},
            {"start_line": 2, "end_line": 2},
            {"start_line": 3, "end_line": 3},
        ]
        assert target.read_bytes() == b"b\nb\nb\n"

    def test_new_coords_convention_single(self, tmp_path):
        # replace a 3-line block with a 2-line block starting at line 4
        target = tmp_path / "conv.txt"
        target.write_text("x\nx\nx\nA\nB\nC\ny\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="A\nB\nC",
            new_string="P\nQ",
            operation="replace",
            match_mode="normalized",
        )
        data = _json(res)
        assert data["success"] is True
        assert data["affected_ranges"] == [{"start_line": 4, "end_line": 5}]
        assert target.read_bytes() == b"x\nx\nx\nP\nQ\ny\n"

    def test_new_coords_convention_replace_all(self, tmp_path):
        target = tmp_path / "conv2.txt"
        target.write_text("A\nB\nC\nD\nA\nB\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="A\nB",
            new_string="P\nQ\nR",
            operation="replace",
            match_mode="normalized",
            replace_all=True,
        )
        data = _json(res)
        assert data["success"] is True
        assert data["replacements"] == 2
        # each 2-line block -> 3-line block; first at new lines 1-3,
        # second at new lines 4-6 (non-overlapping, L-to-R)
        assert data["affected_ranges"] == [
            {"start_line": 1, "end_line": 3},
            {"start_line": 6, "end_line": 8},
        ]


class TestFixF2PureDeletionRange:
    def test_pure_deletion_range(self, tmp_path):
        target = tmp_path / "f2.txt"
        target.write_text("l1\nl2\nl3\nl4\n", encoding="utf-8")
        patch = "--- a/f2.txt\n+++ b/f2.txt\n@@ -2,2 +2,0 @@\n-l2\n-l3\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        for r in data["affected_ranges"]:
            assert r["start_line"] <= r["end_line"]
            assert 1 <= r["start_line"] <= len(target.read_text().splitlines())
            assert 1 <= r["end_line"] <= len(target.read_text().splitlines())
        # exact documented value for a mid-file deletion of lines 2-3
        assert data["affected_ranges"] == [{"start_line": 1, "end_line": 2}]
        assert target.read_bytes() == b"l1\nl4\n"

    def test_top_of_file_deletion(self, tmp_path):
        target = tmp_path / "f2top.txt"
        target.write_text("l1\nl2\n", encoding="utf-8")
        patch = "--- a/f2top.txt\n+++ b/f2top.txt\n@@ -1,1 +1,0 @@\n-l1\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        assert data["affected_ranges"] == [{"start_line": 1, "end_line": 1}]

    def test_eof_deletion(self, tmp_path):
        target = tmp_path / "f2eof.txt"
        target.write_text("l1\nl2\n", encoding="utf-8")
        patch = "--- a/f2eof.txt\n+++ b/f2eof.txt\n@@ -2,1 +2,0 @@\n-l2\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        assert data["affected_ranges"] == [{"start_line": 1, "end_line": 1}]

    def test_empty_file_after_patch(self, tmp_path):
        target = tmp_path / "f2empty.txt"
        target.write_text("l1\n", encoding="utf-8")
        patch = "--- a/f2empty.txt\n+++ b/f2empty.txt\n@@ -1,1 +1,0 @@\n-l1\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        assert data["affected_ranges"] == [{"start_line": 1, "end_line": 1}]


class TestFixF4NoNewlineMarker:
    def test_context_marker_appends_newline_when_output_follows(self, tmp_path):
        target = tmp_path / "f4.txt"
        target.write_bytes(b"last line")
        patch = (
            "--- a/f4.txt\n+++ b/f4.txt\n"
            "@@ -1 +1,2 @@\n"
            " last line\n"
            "\\ No newline at end of file\n"
            "+new line\n"
        )
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True, res
        assert target.read_bytes() == b"last line\nnew line\n"

    def test_context_marker_crlf_variant(self, tmp_path):
        target = tmp_path / "f4c.txt"
        target.write_bytes(b"first\r\nlast line")
        patch = (
            "--- a/f4c.txt\n+++ b/f4c.txt\n"
            "@@ -2,1 +2,2 @@\n"
            " last line\n"
            "\\ No newline at end of file\n"
            "+new line\n"
        )
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True, res
        assert target.read_bytes() == b"first\r\nlast line\r\nnew line\r\n"

    def test_has_eol_conflict(self, tmp_path):
        target = tmp_path / "f4e.txt"
        target.write_bytes(b"last line\n")
        patch = (
            "--- a/f4e.txt\n+++ b/f4e.txt\n"
            "@@ -1 +1,2 @@\n"
            " last line\n"
            "\\ No newline at end of file\n"
            "+new line\n"
        )
        original = target.read_bytes()
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "PATCH_CONFLICT"
        assert target.read_bytes() == original

    def test_plus_marker_no_trailing_newline(self, tmp_path):
        target = tmp_path / "f4p.txt"
        target.write_bytes(b"a\n")
        patch = "--- a/f4p.txt\n+++ b/f4p.txt\n@@ -1 +1,2 @@\n a\n+new line\n\\ No newline at end of file\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True, res
        assert target.read_bytes() == b"a\nnew line"

    def test_marker_not_last_of_image_invalid(self, tmp_path):
        target = tmp_path / "f4i.txt"
        target.write_bytes(b"a\nb\n")
        original = target.read_bytes()
        patch = (
            "--- a/f4i.txt\n+++ b/f4i.txt\n"
            "@@ -1,2 +1,2 @@\n"
            " a\n"
            "\\ No newline at end of file\n"
            " b\n"
            "+c\n"
        )
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PATCH_FORMAT"
        assert target.read_bytes() == original


# ---------------------------------------------------------------------------
# Fix-iteration 3 (G1, G2)
# ---------------------------------------------------------------------------


class TestFixG1EmptyReplacementLinesAdded:
    def test_exact_level(self, tmp_path):
        target = tmp_path / "g1e.txt"
        target.write_text("a\nb\nc\n", encoding="utf-8")
        res = _invoke(target, old_string="a\nb", new_string="", operation="replace")
        data = _json(res)
        assert data["success"] is True
        assert data["lines_added"] == 0
        assert data["lines_removed"] == 2
        # F2 bracketing of the deletion point in NEW coords
        assert data["affected_ranges"] == [{"start_line": 1, "end_line": 1}]
        assert target.read_bytes() == b"\nc\n"

    def test_normalized_level(self, tmp_path):
        target = tmp_path / "g1n.txt"
        target.write_text("    a = 1\n    b = 2\n    c = 3\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="a = 1\nb = 2",
            new_string="",
            operation="replace",
            match_mode="normalized",
        )
        data = _json(res)
        assert data["success"] is True
        assert data["lines_added"] == 0
        assert data["lines_removed"] == 2
        assert target.read_bytes() == b"    c = 3\n"


class TestFixG2BothNoNewlineMarkers:
    def test_both_markers(self, tmp_path):
        target = tmp_path / "g2.txt"
        target.write_bytes(b"a\nb")
        patch = (
            "--- a/g2.txt\n+++ b/g2.txt\n"
            "@@ -1,2 +1,3 @@\n"
            " a\n"
            " b\n"
            "\\ No newline at end of file\n"
            "+c\n"
            "\\ No newline at end of file\n"
        )
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True, res
        assert data["hunks_applied"] == 1
        assert data["lines_added"] == 1
        assert data["lines_removed"] == 0
        assert target.read_bytes() == b"a\nb\nc"
        assert not target.read_bytes().endswith(b"\n")


# ---------------------------------------------------------------------------
# Phase B — replace_lines / insert / delete
# ---------------------------------------------------------------------------


class TestPhaseBReplaceLines:
    def test_valid_lf(self, tmp_path):
        target = tmp_path / "rl.txt"
        target.write_text("l1\nl2\nl3\nl4\n", encoding="utf-8")
        res = _invoke(target, operation="replace_lines", start_line=2, end_line=3, new_string="X\nY")
        data = _json(res)
        assert data["success"] is True
        assert data["lines_added"] == 2
        assert data["lines_removed"] == 2
        assert data["matched_ranges"] == [{"start_line": 2, "end_line": 3}]
        assert target.read_bytes() == b"l1\nX\nY\nl4\n"

    def test_crlf_untouched_preserved(self, tmp_path):
        target = tmp_path / "rlc.txt"
        target.write_bytes(b"l1\r\nl2\r\nl3\r\nl4\r\n")
        res = _invoke(target, operation="replace_lines", start_line=2, end_line=2, new_string="X")
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"l1\r\nX\r\nl3\r\nl4\r\n"

    def test_empty_deletes(self, tmp_path):
        target = tmp_path / "rle.txt"
        target.write_text("l1\nl2\nl3\n", encoding="utf-8")
        res = _invoke(target, operation="replace_lines", start_line=2, end_line=2, new_string="")
        data = _json(res)
        assert data["success"] is True
        assert data["lines_added"] == 0
        assert data["lines_removed"] == 1
        assert target.read_bytes() == b"l1\nl3\n"

    def test_invalid_ranges(self, tmp_path):
        target = tmp_path / "rlv.txt"
        target.write_text("a\nb\nc\n", encoding="utf-8")
        lc = 3
        for sl, el in [(0, 1), (1, 0), (2, 1), (1, 4), (1, 3)]:
            if sl == 1 and el == 3:
                continue
            res = _invoke(target, operation="replace_lines", start_line=sl, end_line=el, new_string="X")
            data = _json(res)
            assert data["success"] is False
            assert data["error"] == "INVALID_LINE_RANGE", (sl, el, data)
            assert str(lc) in data["message"]
        # non-int
        res = _invoke(target, operation="replace_lines", start_line="a", end_line=1, new_string="X")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_LINE_RANGE"

    def test_expected_content_match(self, tmp_path):
        target = tmp_path / "rlec.txt"
        target.write_text("l1\nl2\nl3\n", encoding="utf-8")
        res = _invoke(target, operation="replace_lines", start_line=2, end_line=2, new_string="X", expected_content="l2")
        data = _json(res)
        assert data["success"] is True

    def test_expected_content_crlf_equiv(self, tmp_path):
        target = tmp_path / "rlecc.txt"
        target.write_bytes(b"l1\r\nl2\r\nl3\r\n")
        res = _invoke(target, operation="replace_lines", start_line=2, end_line=2, new_string="X", expected_content="l2\n")
        data = _json(res)
        assert data["success"] is True

    def test_expected_content_mismatch(self, tmp_path):
        target = tmp_path / "rlecm.txt"
        target.write_text("l1\nl2\nl3\n", encoding="utf-8")
        original = target.read_bytes()
        res = _invoke(target, operation="replace_lines", start_line=2, end_line=2, new_string="X", expected_content="nope")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "STALE_CONTENT"
        assert target.read_bytes() == original

    def test_expected_hash_mismatch(self, tmp_path):
        target = tmp_path / "rlh.txt"
        target.write_text("l1\nl2\nl3\n", encoding="utf-8")
        original = target.read_bytes()
        res = _invoke(target, operation="replace_lines", start_line=2, end_line=2, new_string="X", expected_hash="0" * 64)
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "STALE_CONTENT"
        assert target.read_bytes() == original

    def test_cas_stale(self, tmp_path, monkeypatch):
        import os
        target = tmp_path / "rlcas.txt"
        target.write_text("l1\nl2\nl3\n", encoding="utf-8")
        original = target.read_bytes()
        real_fsync = os.fsync
        fired = {"n": 0}

        def racing_fsync(fd):
            real_fsync(fd)
            if fired["n"] == 0:
                fired["n"] += 1
                target.write_bytes(b"EXTERNAL\n")

        monkeypatch.setattr(os, "fsync", racing_fsync)
        res = _invoke(target, operation="replace_lines", start_line=2, end_line=2, new_string="X")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "STALE_CONTENT"
        assert target.read_bytes() == b"EXTERNAL\n"


class TestPhaseBDelete:
    def test_valid_first(self, tmp_path):
        target = tmp_path / "d.txt"
        target.write_text("a\nb\nc\n", encoding="utf-8")
        res = _invoke(target, operation="delete", start_line=1, end_line=1)
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"b\nc\n"
        assert data["matched_ranges"] == [{"start_line": 1, "end_line": 1}]

    def test_valid_middle(self, tmp_path):
        target = tmp_path / "dm.txt"
        target.write_text("a\nb\nc\n", encoding="utf-8")
        res = _invoke(target, operation="delete", start_line=2, end_line=2)
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"a\nc\n"

    def test_valid_last(self, tmp_path):
        target = tmp_path / "dl.txt"
        target.write_text("a\nb\nc\n", encoding="utf-8")
        res = _invoke(target, operation="delete", start_line=3, end_line=3)
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"a\nb\n"

    def test_valid_whole(self, tmp_path):
        target = tmp_path / "dw.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        res = _invoke(target, operation="delete", start_line=1, end_line=2)
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b""

    def test_invalid(self, tmp_path):
        target = tmp_path / "di.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        res = _invoke(target, operation="delete", start_line=0, end_line=1)
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_LINE_RANGE"

    def test_forbidden_replace_all(self, tmp_path):
        target = tmp_path / "df.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        res = _invoke(target, operation="delete", start_line=1, end_line=1, replace_all=True)
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"


class TestPhaseBInsert:
    def test_before_first(self, tmp_path):
        target = tmp_path / "i1.txt"
        target.write_text("a\nb\nc\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="X\n", position="before", line=1)
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"X\na\nb\nc\n"

    def test_after_middle(self, tmp_path):
        target = tmp_path / "i2.txt"
        target.write_text("a\nb\nc\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="X\n", position="after", line=2)
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"a\nb\nX\nc\n"

    def test_before_append(self, tmp_path):
        target = tmp_path / "i3.txt"
        target.write_bytes(b"a\nb")
        res = _invoke(target, operation="insert", content="X\n", position="before", line=3)
        data = _json(res)
        assert data["success"] is True
        assert data.get("trailing_newline_added") is True
        assert target.read_bytes() == b"a\nb\nX\n"

    def test_after_last_append_with_trailing_eol(self, tmp_path):
        target = tmp_path / "i4.txt"
        target.write_bytes(b"a\nb")
        res = _invoke(target, operation="insert", content="X\n", position="after", line=2)
        data = _json(res)
        assert data["success"] is True
        assert data.get("trailing_newline_added") is True
        assert target.read_bytes() == b"a\nb\nX\n"

    def test_after_last_append_without_trailing_eol(self, tmp_path):
        target = tmp_path / "i5.txt"
        target.write_bytes(b"a\nb")
        res = _invoke(target, operation="insert", content="X", position="after", line=2)
        data = _json(res)
        assert data["success"] is True
        assert data.get("trailing_newline_added") is True
        assert target.read_bytes() == b"a\nb\nX"

    def test_content_with_trailing_newline(self, tmp_path):
        target = tmp_path / "i6.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="X\nY\n", position="before", line=2)
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"a\nX\nY\nb\n"

    def test_content_without_trailing_newline(self, tmp_path):
        target = tmp_path / "i7.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="X\nY", position="before", line=2)
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"a\nX\nYb\n"

    def test_anchor_before(self, tmp_path):
        target = tmp_path / "ia.txt"
        target.write_text("foo\nbar\nbaz\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="Q\n", position="before", anchor="bar")
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"foo\nQ\nbar\nbaz\n"

    def test_anchor_after(self, tmp_path):
        target = tmp_path / "ib.txt"
        target.write_text("foo\nbar\nbaz\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="Q\n", position="after", anchor="bar")
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"foo\nbar\nQ\nbaz\n"

    def test_anchor_not_found(self, tmp_path):
        target = tmp_path / "ic.txt"
        target.write_text("foo\nbar\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="Q", position="after", anchor="nope")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "OLD_STRING_NOT_FOUND"

    def test_anchor_ambiguous(self, tmp_path):
        target = tmp_path / "id.txt"
        target.write_text("x\nx\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="Q", position="after", anchor="x")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "AMBIGUOUS_MATCH"
        assert data["candidates"] == [{"start_line": 1, "end_line": 1}, {"start_line": 2, "end_line": 2}]

    def test_anchor_with_newline_invalid(self, tmp_path):
        target = tmp_path / "ie.txt"
        target.write_text("foo\nbar\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="Q", position="after", anchor="foo\nbar")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"

    def test_missing_content(self, tmp_path):
        target = tmp_path / "if.txt"
        target.write_text("a\n", encoding="utf-8")
        res = _invoke(target, operation="insert", position="before", line=1)
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"

    def test_missing_position(self, tmp_path):
        target = tmp_path / "ig.txt"
        target.write_text("a\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="Q", line=1)
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"

    def test_both_line_and_anchor(self, tmp_path):
        target = tmp_path / "ih.txt"
        target.write_text("a\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="Q", position="before", line=1, anchor="a")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"

    def test_neither_line_nor_anchor(self, tmp_path):
        target = tmp_path / "ii.txt"
        target.write_text("a\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="Q", position="before")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"

    def test_line_out_of_range(self, tmp_path):
        target = tmp_path / "ij.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="Q", position="before", line=5)
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_LINE_RANGE"

    def test_crlf_rendering(self, tmp_path):
        target = tmp_path / "icrlf.txt"
        target.write_bytes(b"a\r\nb\r\n")
        res = _invoke(target, operation="insert", content="X\n", position="after", line=1)
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"a\r\nX\r\nb\r\n"

    def test_matched_ranges_empty(self, tmp_path):
        target = tmp_path / "im.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="X\n", position="before", line=1)
        data = _json(res)
        assert data["success"] is True
        assert data["matched_ranges"] == []

    def test_cas_stale(self, tmp_path, monkeypatch):
        import os
        target = tmp_path / "icas.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        original = target.read_bytes()
        real_fsync = os.fsync
        fired = {"n": 0}

        def racing_fsync(fd):
            real_fsync(fd)
            if fired["n"] == 0:
                fired["n"] += 1
                target.write_bytes(b"EXTERNAL\n")

        monkeypatch.setattr(os, "fsync", racing_fsync)
        res = _invoke(target, operation="insert", content="X\n", position="before", line=1)
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "STALE_CONTENT"
        assert target.read_bytes() == b"EXTERNAL\n"

    def test_expected_hash_mismatch(self, tmp_path):
        target = tmp_path / "ih.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        original = target.read_bytes()
        res = _invoke(target, operation="insert", content="X\n", position="before", line=1, expected_hash="0" * 64)
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "STALE_CONTENT"
        assert target.read_bytes() == original


class TestPhaseBOperationDefault:
    def test_new_params_without_operation_returns_json_replace(self, tmp_path):
        target = tmp_path / "od.txt"
        target.write_text("hello world\n", encoding="utf-8")
        res = _invoke(target, old_string="hello", new_string="hi", match_mode="exact")
        data = _json(res)
        assert data["success"] is True
        assert data["strategy_used"] == "exact"
        assert isinstance(data, dict)

    def test_new_params_missing_required_returns_invalid_params(self, tmp_path):
        target = tmp_path / "od2.txt"
        target.write_text("hello world\n", encoding="utf-8")
        res = _invoke(target, expected_hash="abc")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PARAMS"
        assert "old_string" in data["message"] or "new_string" in data["message"]

    def test_legacy_shape_unchanged(self, tmp_path):
        target = tmp_path / "od3.txt"
        target.write_text("hello world\n", encoding="utf-8")
        res = _invoke(target, old_string="hello", new_string="hi")
        assert res == f"SUCCESS: Replaced 1 occurrence in {target}"


class TestPhaseBApplyPatchMatchedRanges:
    def test_pure_insertion_hunk_bracket(self, tmp_path):
        target = tmp_path / "pi.txt"
        target.write_text("b\nc\n", encoding="utf-8")
        patch = "--- a/pi.txt\n+++ b/pi.txt\n@@ -0,0 +1,1 @@\n+a\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        assert data["matched_ranges"] == [{"start_line": 1, "end_line": 1}]

    def test_replace_matched_ranges(self, tmp_path):
        target = tmp_path / "rm.txt"
        target.write_text("a\nb\nc\na\nb\nc\n", encoding="utf-8")
        res = _invoke(target, old_string="a\nb", new_string="X", operation="replace", replace_all=True)
        data = _json(res)
        assert data["success"] is True
        assert data["matched_ranges"] == [{"start_line": 1, "end_line": 2}, {"start_line": 4, "end_line": 5}]

    def test_apply_patch_matched_ranges_normal(self, tmp_path):
        target = tmp_path / "ap.txt"
        target.write_text("a\nb\nc\n", encoding="utf-8")
        patch = "--- a/ap.txt\n+++ b/ap.txt\n@@ -2,1 +2,1 @@\n-b\n+B\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        assert data["matched_ranges"] == [{"start_line": 2, "end_line": 2}]


class TestPhaseBEnvelopeKeys:
    def test_replace_keys(self, tmp_path):
        target = tmp_path / "ek.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        res = _invoke(target, old_string="a", new_string="A", operation="replace")
        data = _json(res)
        for k in ("success", "operation", "path", "strategy_used", "lines_added", "lines_removed", "affected_ranges", "matched_ranges", "hash_before", "hash_after", "message"):
            assert k in data, k

    def test_insert_keys(self, tmp_path):
        target = tmp_path / "ek2.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        res = _invoke(target, operation="insert", content="X\n", position="before", line=1)
        data = _json(res)
        for k in ("success", "operation", "path", "strategy_used", "lines_added", "lines_removed", "affected_ranges", "matched_ranges", "hash_before", "hash_after", "message"):
            assert k in data, k
        assert data["matched_ranges"] == []

    def test_delete_keys(self, tmp_path):
        target = tmp_path / "ek3.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        res = _invoke(target, operation="delete", start_line=1, end_line=1)
        data = _json(res)
        for k in ("success", "operation", "path", "strategy_used", "lines_added", "lines_removed", "affected_ranges", "matched_ranges", "hash_before", "hash_after", "message"):
            assert k in data, k

    def test_apply_patch_keys(self, tmp_path):
        target = tmp_path / "ek4.txt"
        target.write_text("a\nb\n", encoding="utf-8")
        patch = "--- a/ek4.txt\n+++ b/ek4.txt\n@@ -1,1 +1,1 @@\n-a\n+A\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        for k in ("success", "operation", "path", "strategy_used", "lines_added", "lines_removed", "affected_ranges", "matched_ranges", "hunks_applied", "patch_offsets", "hash_before", "hash_after", "message"):
            assert k in data, k


class TestPhaseBTrailingNewlineFlagNegative:
    def test_flag_absent_for_append_with_eol_and_middle(self, tmp_path):
        target = tmp_path / "tn1.txt"
        target.write_bytes(b"a\nb\n")
        res = _invoke(target, operation="insert", content="X\n", position="after", line=2)
        data = _json(res)
        assert data["success"] is True
        assert data.get("trailing_newline_added") is not True
        assert target.read_bytes() == b"a\nb\nX\n"

        target2 = tmp_path / "tn2.txt"
        target2.write_bytes(b"a\nb\nc\n")
        res2 = _invoke(target2, operation="insert", content="X\n", position="after", line=1)
        data2 = _json(res2)
        assert data2["success"] is True
        assert data2.get("trailing_newline_added") is not True
        assert target2.read_bytes() == b"a\nX\nb\nc\n"


# ---------------------------------------------------------------------------
# Reviewer-feedback regression tests (7 findings)
# ---------------------------------------------------------------------------


class TestReviewFeedback:
    def test_new_string_contains_old_string(self, tmp_path):
        target = tmp_path / "ns.txt"
        target.write_text("foo bar\n", encoding="utf-8")
        res = _invoke(target, old_string="foo", new_string="foobar", operation="replace")
        data = _json(res)
        assert data["success"] is True
        assert target.read_text() == "foobar bar\n"
        # second shape
        target2 = tmp_path / "ns2.txt"
        target2.write_text("x = 1\n", encoding="utf-8")
        res2 = _invoke(target2, old_string="x", new_string="x + 1", operation="replace")
        data2 = _json(res2)
        assert data2["success"] is True
        assert target2.read_text() == "x + 1 = 1\n"

    def test_fuzzy_absent_needle_not_io_error(self, tmp_path):
        target = tmp_path / "fz.txt"
        target.write_text("hello world\n", encoding="utf-8")
        res = _invoke(target, old_string="zzzzzzzzzz", new_string="R", operation="replace", match_mode="fuzzy")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "OLD_STRING_NOT_FOUND"
        assert data.get("match_count") == 0
        assert "strategies_tried" in data
        assert data["error"] != "IO_ERROR"

    def test_midfile_no_newline_marker_invalid(self, tmp_path):
        target = tmp_path / "mn.txt"
        target.write_bytes(b"a\nb\nc\n")
        original = target.read_bytes()
        patch = (
            "--- a/mn.txt\n+++ b/mn.txt\n"
            "@@ -1,3 +1,4 @@\n"
            " a\n"
            " b\n"
            "\\ No newline at end of file\n"
            " c\n"
            "+d\n"
        )
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is False
        assert data["error"] == "INVALID_PATCH_FORMAT"
        assert target.read_bytes() == original

    def test_midfile_deletion_affected_range(self, tmp_path):
        target = tmp_path / "md.txt"
        target.write_text("a\nb\nc\nd\ne\n", encoding="utf-8")
        res = _invoke(target, old_string="c", new_string="", operation="replace")
        data = _json(res)
        assert data["success"] is True
        # deletion at line 3 -> bracket {2,3} (not a char offset / bottom)
        assert data["affected_ranges"] == [{"start_line": 2, "end_line": 3}]

    def test_added_line_starting_pp(self, tmp_path):
        target = tmp_path / "pp.txt"
        target.write_text("a\n", encoding="utf-8")
        patch = "--- a/pp.txt\n+++ b/pp.txt\n@@ -1,1 +1,2 @@\n a\n+++counter;\n"
        res = _invoke(target, patch=patch, operation="apply_patch")
        data = _json(res)
        assert data["success"] is True
        assert target.read_bytes() == b"a\n++counter;\n"

    def test_reindent_no_double_indent(self, tmp_path):
        target = tmp_path / "ri.txt"
        target.write_text("    a = 1\n    b = 2\n", encoding="utf-8")
        res = _invoke(
            target,
            old_string="a = 1\nb = 2",
            new_string="    a = 9\n    b = 10",
            operation="replace",
            match_mode="normalized",
        )
        data = _json(res)
        assert data["success"] is True
        assert data["indentation_adjusted"] is False
        assert target.read_text() == "    a = 9\n    b = 10\n"
