"""Phase 2 T2.1c/T2.2 — the FS write sites (design.md §2.3/§2.3.2).

Carried legs: redirect ordering BEFORE check_write, the ``[ephemeral]``
result line, mirrored lock/atomic-write/read-back, append COW, the edit
COW seed + rollback target.  Named mutation ids cite test-strategy.md
§4 / §12 (M-ROUTER-1: kill the hook ⇒ bytes land under ``.agents/``).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

from daemon.tools import filesystem as fs


def _flush_caches() -> None:
    from daemon.services import ephemeral_leak_gate as LG
    from daemon.services import ephemeral_manifest as M
    from daemon.services import ephemeral_router as R

    R.reset_repo_root_cache()
    M._MANIFEST_CACHE.clear()
    LG._IGNORE_LINE_CACHE.clear()


def _make_adopting_repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".agents" / "tester" / "RESULTS" / "raw").mkdir(parents=True)
    (root / ".gitignore").write_text("/.ephemeral/\n")
    _flush_caches()
    return root


def _committed_ephemeral(root: Path, rel: str, content: str) -> Path:
    """A committed-shaped ephemeral file under ``.agents`` (git add for shape)."""
    p = root / ".agents" / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return p


class TestWriteSiteRedirect:
    def test_write_file_redirects_ephemeral_class(self, tmp_path):
        """M-ROUTER-1 leg 1: bytes land in the mirror; the committed path is
        NOT written (RED signature: bytes under .agents/, mirror absent)."""
        root = _make_adopting_repo(tmp_path)
        out = fs.write_file.invoke({
            "content": "bulk bytes\n",
            "path": str(root / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"),
            "workdir": str(root),
        })
        assert out.startswith("SUCCESS")
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "o.txt"
        assert mirror.is_file(), f"mirror absent after redirected write:\n{out}"
        assert mirror.read_text() == "bulk bytes\n"
        assert not (root / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt").exists(), (
            "the committed path must NOT be written (M-ROUTER-1 RED signature)"
        )

    def test_result_line_names_both_paths(self, tmp_path):
        """M-ROUTER-1 leg 2: the ``[ephemeral]`` line names BOTH paths +
        class + manifest version."""
        root = _make_adopting_repo(tmp_path)
        orig = root / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt"
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "o.txt"
        out = fs.write_file.invoke({
            "content": "x\n", "path": str(orig), "workdir": str(root),
        })
        assert "[ephemeral]" in out
        assert str(orig) in out and str(mirror) in out
        assert "class=tester_results_raw" in out
        assert "manifest=manifest=default:" in out

    def test_durable_write_stays_put(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        out = fs.write_file.invoke({
            "content": "# verdict\n",
            "path": str(root / ".agents" / "tester" / "RESULTS" / "2026-12-06-v.md"),
            "workdir": str(root),
        })
        assert out.startswith("SUCCESS")
        assert "[ephemeral]" not in out
        assert (root / ".agents" / "tester" / "RESULTS" / "2026-12-06-v.md").is_file()
        assert not (root / ".ephemeral").exists()

    def test_append_seeds_cow_copy_first(self, tmp_path):
        """T2.2: append=True seeds the mirror from the committed bytes
        FIRST, then appends — the mirror carries original+appended."""
        root = _make_adopting_repo(tmp_path)
        orig = _committed_ephemeral(root, "tester/RESULTS/raw/log.txt", "line1\n")
        out = fs.write_file.invoke({
            "content": "line2\n", "path": str(orig),
            "workdir": str(root), "append": True,
        })
        assert out.startswith("SUCCESS"), out
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "log.txt"
        assert mirror.is_file(), f"mirror missing after COW append:\n{out}"
        assert mirror.read_text() == "line1\nline2\n", (
            "the COW append must carry the committed bytes + the appended "
            "bytes (RED signature: append-only content without the seed)"
        )
        assert orig.read_text() == "line1\n", "the committed original is never modified"

    def test_full_write_to_committed_ephemeral_does_not_touch_committed(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        orig = _committed_ephemeral(root, "tester/RESULTS/raw/run.txt", "old\n")
        out = fs.write_file.invoke({
            "content": "new\n", "path": str(orig), "workdir": str(root),
        })
        assert out.startswith("SUCCESS")
        assert orig.read_text() == "old\n", (
            "the committed original stays byte-identical (the write lands "
            "on the mirror)"
        )
        assert (root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "run.txt").read_text() == "new\n"


class TestEditSiteCOW:
    def test_edit_of_committed_ephemeral_copies_on_write(self, tmp_path):
        """M-ROUTER-3 leg: the edit COWs into the mirror; the committed
        file is not written in place.  Uses the NEW call shape so the
        structured payload (and its ``redirect`` field) is exercised."""
        root = _make_adopting_repo(tmp_path)
        orig = _committed_ephemeral(
            root, "tester/RESULTS/raw/notes.txt", "alpha\nbeta\n"
        )
        out = fs.edit_file.invoke({
            "path": str(orig), "old_string": "beta", "new_string": "BETA",
            "workdir": str(root), "operation": "replace",
        })
        payload = json.loads(out)
        assert payload.get("success") is True, out
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "notes.txt"
        assert mirror.is_file(), f"mirror missing after COW edit:\n{out}"
        assert "BETA" in mirror.read_text(), (
            "the mirror must carry the post-edit bytes (M-ROUTER-3 RED "
            "signature: the bytes never left the committed file)"
        )
        assert "redirect" in payload, "the structured payload must name the redirect"
        assert payload["redirect"]["to"] == str(mirror)
        assert payload["redirect"]["class"] == "tester_results_raw"

    def test_legacy_shape_edit_also_cows(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        orig = _committed_ephemeral(
            root, "tester/RESULTS/raw/notes.txt", "alpha\nbeta\n"
        )
        out = fs.edit_file.invoke({
            "path": str(orig), "old_string": "beta", "new_string": "BETA",
            "workdir": str(root),
        })
        assert out.startswith("SUCCESS"), out
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "notes.txt"
        assert "BETA" in mirror.read_text()
        assert orig.read_text() == "alpha\nbeta\n"

    def test_committed_original_byte_identical_after_edit(self, tmp_path):
        """M-ROUTER-3 leg: the COMMITTED original's sha256 is unchanged."""
        root = _make_adopting_repo(tmp_path)
        orig = _committed_ephemeral(
            root, "tester/RESULTS/raw/notes.txt", "alpha\nbeta\n"
        )
        before = hashlib.sha256(orig.read_bytes()).hexdigest()
        out = fs.edit_file.invoke({
            "path": str(orig), "old_string": "beta", "new_string": "BETA",
            "workdir": str(root),
        })
        assert out.startswith("SUCCESS"), out
        after = hashlib.sha256(orig.read_bytes()).hexdigest()
        assert before == after, (
            "the committed original's bytes changed (M-ROUTER-3 RED "
            "signature: sha drift on the original)"
        )

    def test_seed_preserves_the_cas_precondition(self, tmp_path):
        """T2.2: seeding happens BEFORE record capture — expected_hash of
        the COMMITTED bytes validates (the record read the seeded mirror
        bytes == committed bytes)."""
        root = _make_adopting_repo(tmp_path)
        orig = _committed_ephemeral(
            root, "tester/RESULTS/raw/notes.txt", "alpha\nbeta\n"
        )
        expected = hashlib.sha256(orig.read_bytes()).hexdigest()
        out = fs.edit_file.invoke({
            "path": str(orig), "old_string": "alpha", "new_string": "ALPHA",
            "expected_hash": expected, "workdir": str(root),
        })
        payload = json.loads(out)
        assert payload.get("success") is True, (
            f"the COW seed must precede record capture so the CAS "
            f"precondition (expected_hash of the committed bytes) holds:\n{out}"
        )

    def test_rollback_restores_the_mirrors_pre_edit_bytes(self, tmp_path):
        """T2.2: on a failed verification the MIRROR's pre-edit bytes are
        restored; the committed original is never a rollback target.

        Trigger: replace old="aaa"→new="aa" in "aaaa" — the needle-count
        verify fails (1 != 0) AFTER the write, exercising the rollback.
        """
        root = _make_adopting_repo(tmp_path)
        orig = _committed_ephemeral(
            root, "tester/RESULTS/raw/notes.txt", "aaaa\n"
        )
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "notes.txt"
        out = fs.edit_file.invoke({
            "path": str(orig), "old_string": "aaa", "new_string": "aa",
            "workdir": str(root), "operation": "replace",
        })
        payload = json.loads(out)
        assert payload.get("success") is not True, (
            f"the needle-count verify must fail this edit:\n{out}"
        )
        assert mirror.read_text() == "aaaa\n", (
            "rollback must restore the MIRROR's pre-edit bytes "
            "(RED signature: the mirror keeps the post-edit bytes)"
        )
        assert orig.read_text() == "aaaa\n", (
            "the committed original is NEVER a rollback target (and was "
            "never written)"
        )

    def test_redirect_field_in_structured_payload(self, tmp_path):
        """§2.4: edit_file's success envelope carries ``redirect`` with
        from/to/class/manifest_version."""
        root = _make_adopting_repo(tmp_path)
        orig = _committed_ephemeral(
            root, "tester/RESULTS/raw/notes.txt", "alpha\nbeta\n"
        )
        out = fs.edit_file.invoke({
            "path": str(orig), "old_string": "beta", "new_string": "BETA",
            "workdir": str(root), "operation": "replace",
        })
        payload = json.loads(out)
        red = payload.get("redirect")
        assert red, out
        assert red["from"] == str(orig)
        assert red["to"] == str(root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "notes.txt")
        assert red["class"] == "tester_results_raw"
        assert "manifest=default:" in red["manifest_version"]

    def test_non_ephemeral_edit_untouched(self, tmp_path):
        root = _make_adopting_repo(tmp_path)
        p = root / "daemon" / "plain.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("keep:1\n")
        out = fs.edit_file.invoke({
            "path": str(p), "old_string": "keep:1", "new_string": "keep:2",
            "workdir": str(root),
        })
        assert out.startswith("SUCCESS"), out
        assert "[ephemeral]" not in out
        assert p.read_text() == "keep:2\n"
        assert not (root / ".ephemeral").exists()


class TestDurableWriteOverMirror:
    def test_durable_write_over_existing_mirror_prefers_committed(self, tmp_path):
        """T2.2: a durable write bumps the committed mtime ⇒ the read rule
        prefers the COMMITTED copy; the orphaned mirror is NOT deleted
        (it is the janitor's — Phase 5)."""
        root = _make_adopting_repo(tmp_path)
        # A stale mirror exists for a path that classifies DURABLE today
        # (e.g. the dated receipt class).
        committed = root / ".agents" / "tester" / "RESULTS" / "2026-12-06-v.md"
        mirror = root / ".ephemeral" / "tester" / "RESULTS" / "2026-12-06-v.md"
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_text("STALE MIRROR\n")
        os.utime(mirror, ns=(2_000_000_000, 2_000_000_000))
        committed.write_text("committed verdict\n")
        # The committed mtime now exceeds the mirror's ⇒ committed wins.
        out = fs.read_file.invoke({"path": str(committed), "workdir": str(root)})
        assert "committed verdict" in out, (
            "the durable write must prefer the committed copy on read "
            "(RED signature: the stale mirror shadowed it)"
        )
        assert "[committed copy is newer than" in out
        assert mirror.is_file(), (
            "the orphaned mirror must NOT be deleted — it is the "
            "janitor's (Phase 5), not the router's"
        )
