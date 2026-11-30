"""Phase 1b tidier-fix round — error-branch coverage for the B2 harness.

Covers the three error branches the tidier flagged, WITHOUT whole-corpus
tokenisation (each test is a direct helper call or a 2-entry synthetic fixture):

* (M1) a ``--current`` run with an UNAVAILABLE compactor must exit non-zero —
  never a vacuous green;
* (M3) a failing stale-prefix derivation must refuse (fail closed) — the
  helper raises, and the harness turns a recorded derivation error into a
  non-zero exit;
* (B4) the receipt writer strips every absolute host path.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "benchmarks"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.benchmarks import _harness_common as hc  # noqa: E402
from tests.benchmarks import measure_output_tokens as h  # noqa: E402


class _Args:
    """Minimal argparse stand-in for build_snapshot."""

    expect_prefix = None
    stale_prefix = None


# ---------------------------------------------------------------------------
# (M3) stale-prefix derivation fails closed
# ---------------------------------------------------------------------------


class TestStalePrefixDerivationFailsClosed:
    def test_empty_gitdir_pointer_raises(self, tmp_path: Path) -> None:
        (tmp_path / ".git").write_text("gitdir:   \n", encoding="utf-8")
        with pytest.raises(hc.StalePrefixDerivationError):
            hc.derive_stale_tree_prefixes(tmp_path)

    def test_shallow_gitdir_pointer_raises(self, tmp_path: Path) -> None:
        # ``parents[2]`` of a 2-component path does not exist -> IndexError.
        (tmp_path / ".git").write_text("gitdir: /tmp\n", encoding="utf-8")
        with pytest.raises(hc.StalePrefixDerivationError):
            hc.derive_stale_tree_prefixes(tmp_path)

    def test_unreadable_git_marker_raises(self, tmp_path: Path) -> None:
        marker = tmp_path / ".git"
        marker.write_text("gitdir: /tmp/x/y\n", encoding="utf-8")
        marker.chmod(0o000)
        try:
            with pytest.raises(hc.StalePrefixDerivationError):
                hc.derive_stale_tree_prefixes(tmp_path)
        finally:
            marker.chmod(0o644)

    def test_plain_clone_has_no_stale_prefix(self, tmp_path: Path) -> None:
        (tmp_path / ".git").mkdir()
        assert hc.derive_stale_tree_prefixes(tmp_path) == ()

    def test_harness_refuses_when_derivation_failed(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(h, "_STALE_DERIVATION_ERROR", "boom — refusing to run unfenced")
        rc = h.main(["--baseline", "--output", str(tmp_path / "x.json")])
        assert rc == 8


# ---------------------------------------------------------------------------
# (M1) --current with an unavailable compactor refuses
# ---------------------------------------------------------------------------


def _snapshot_with_compactor(present: bool, error: str | None = None) -> dict:
    return {
        "mode": "current",
        "compactor": {
            "present": present,
            "error": error,
            "entrypoint": "daemon.tools._output_compactor.compact" if present else None,
            "note": "" if present else "absent",
        },
        "corpus": {
            "present": False,
            "entries": 0,
            "selection_mismatches": [],
            "entry_mismatches": [],
            "scrub_hits": {},
            "git_residency": {
                "entries_checked": 0,
                "tracked": 0,
                "untracked": [],
                "install_root_src": [],
                "probe_unknown": [],
                "manifest_git_resident_only": "unknown",
                "failures": [],
            },
            "plan_table_deviation": None,
            "path": "tests/benchmarks/fixtures/output_compactor",
            "manifest": "tests/benchmarks/fixtures/output_compactor/manifest.json",
        },
        "tree_resolution": {
            "expected_prefix": ".",
            "stale_prefixes": [hc.STALE_TREE_PLACEHOLDER],
            "stale_prefix_count": 1,
            "modules": {
                "daemon.tools._tail_truncate": {"resolved": "daemon/tools/_tail_truncate.py", "status": "ok"}
            },
            "passed": True,
        },
        "M1_per_family_savings": {
            "corpus_total": {"files": 0, "before_tokens": None, "after_tokens": None},
            "per_family": {
                family: {
                    "files": 0,
                    "band_claim": "n/a",
                    "before_tokens": None,
                    "after_tokens": None,
                    "savings": None,
                    "worst_case": None,
                }
                for family in h.FAMILIES
            },
        },
        "M2_worst_case": {},
        "M3_behavioral_deltas": {"files": 0, "per_file": []},
        "M4_M5_M6_switch_states": {
            "states": {},
            "marker_extraction": {"per_family": {}, "total_markers": 0},
            "violations": [],
            "passed": True,
        },
        "band": {"per_family": {}},
        "plan_ambiguities": [],
    }


class TestCurrentRequiresCompactor:
    def test_unavailable_compactor_is_refused(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(
            h, "build_snapshot", lambda mode, args: _snapshot_with_compactor(False, "ImportError")
        )
        rc = h.main(["--current"])
        assert rc == 9

    def test_available_compactor_passes_the_gate(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(
            h, "build_snapshot", lambda mode, args: _snapshot_with_compactor(True)
        )
        rc = h.main(["--current", "--output", str(tmp_path / "cur.json")])
        assert rc == 0
        assert (tmp_path / "cur.json").is_file()


# ---------------------------------------------------------------------------
# (B4) the receipt writer strips every absolute host path
# ---------------------------------------------------------------------------


class TestReceiptHasNoHostPaths:
    def _sample_snapshot(self) -> dict:
        root = str(h._REPO_ROOT)
        synthetic_stale = "/synthetic/other-checkout"  # never a real host path
        return {
            "corpus": {
                "present": True,
                "path": f"{root}/tests/benchmarks/fixtures/output_compactor",
                "manifest": f"{root}/tests/benchmarks/fixtures/output_compactor/manifest.json",
            },
            "tree_resolution": {
                "expected_prefix": root,
                "stale_prefixes": [synthetic_stale],
                "modules": {
                    "daemon.tools._tail_truncate": {
                        "resolved": f"{root}/daemon/tools/_tail_truncate.py",
                        "status": "ok",
                    }
                },
            },
            "note": f"measured under {root} (embedded)",
        }

    def test_known_path_fields_are_relativized(self) -> None:
        receipt = h._receipt_snapshot(self._sample_snapshot())
        assert receipt["corpus"]["path"] == "tests/benchmarks/fixtures/output_compactor"
        assert receipt["corpus"]["manifest"].endswith("manifest.json")
        assert "/" not in receipt["corpus"]["manifest"].split("tests/")[0]
        assert receipt["tree_resolution"]["expected_prefix"] == "."
        resolved = receipt["tree_resolution"]["modules"]["daemon.tools._tail_truncate"]["resolved"]
        assert resolved == "daemon/tools/_tail_truncate.py"

    def test_stale_prefixes_become_labels_plus_count(self) -> None:
        receipt = h._receipt_snapshot(self._sample_snapshot())
        tree = receipt["tree_resolution"]
        assert tree["stale_prefixes"] == [hc.STALE_TREE_PLACEHOLDER]
        assert tree["stale_prefix_count"] == 1

    def test_no_residual_absolute_host_path(self) -> None:
        root = str(h._REPO_ROOT)
        receipt = h._receipt_snapshot(self._sample_snapshot())

        def walk(value: object) -> None:
            if isinstance(value, str):
                assert root not in value, value
            elif isinstance(value, dict):
                for inner in value.values():
                    walk(inner)
            elif isinstance(value, list):
                for inner in value:
                    walk(inner)

        walk(receipt)
        assert f"measured under {root}" not in receipt["note"]
        assert "measured under" in receipt["note"]  # the prose survives, the path does not

    def test_underscore_keys_are_dropped(self) -> None:
        snapshot = self._sample_snapshot()
        snapshot["_delta_details"] = [{"internal": True}]
        assert "_delta_details" not in h._receipt_snapshot(snapshot)


# ---------------------------------------------------------------------------
# fast structural tests (no whole-corpus tokenisation)
# ---------------------------------------------------------------------------


class TestScrubSourceOfTruth:
    """The harness's AC1 scrub check and the builder's rescan must agree."""

    def test_agreement_on_committed_corpus(self) -> None:
        entries, _facts = h.load_corpus()
        harness_counts = h._scrub_check(entries)
        builder_counts = {cls: 0 for cls in h.build_output_corpus.CLASSES}
        builder_counts["uuid"] = 0
        for entry in entries:
            for cls, n in h.build_output_corpus.rescan(entry["text"]).items():
                builder_counts[cls] += int(n)
            builder_counts["uuid"] += len(h.build_output_corpus.UUID.findall(entry["text"]))
        for cls in h.build_output_corpus.CLASSES:
            assert harness_counts[cls]["hit_count"] == builder_counts[cls], cls
            assert harness_counts[cls]["hit_count"] == 0, cls
        assert harness_counts["uuid"]["hit_count"] == builder_counts["uuid"]

    def test_negative_control_source_ref_is_not_a_port(self) -> None:
        assert h.build_output_corpus.rescan("waiting.pyx:241: in x")["host_port"] == 0

    def test_negative_control_real_port_is_a_hit(self) -> None:
        assert h.build_output_corpus.rescan("localhost:8079")["host_port"] == 1

    def test_scrub_check_delegates_to_builder(self) -> None:
        loaded = [{"file": "x.txt", "text": "localhost:8079 and waiting.pyx:241: in x\n"}]
        hits = h._scrub_check(loaded)
        assert hits["host_port"]["hit_count"] == 1
    def test_estimator_stamp_is_the_single_source(self) -> None:
        stamp = hc.estimator_stamp()
        assert stamp["estimator"] == "tiktoken 0.12.0"
        assert stamp["basis"] == "cl100k_base + o200k_base"
        assert h.ESTIMATOR_LABEL == stamp["estimator"]

    def test_relativize_path_root_and_relative(self) -> None:
        assert hc.relativize_path(str(h._REPO_ROOT), h._REPO_ROOT) == "."
        assert (
            hc.relativize_path(f"{h._REPO_ROOT}/daemon/x.py", h._REPO_ROOT) == "daemon/x.py"
        )
        assert hc.relativize_path("already/relative", h._REPO_ROOT) == "already/relative"

    def test_entry_count_verification_reports_family_drift(self) -> None:
        mismatches: list[dict] = []
        h._verify_entry_counts([{"id": "1"}], {"pytest": 1}, mismatches)
        fields = {m["id"] for m in mismatches}
        assert "family:git_diff" in fields and "corpus" in fields

    def test_scrub_check_counts_a_hit(self) -> None:
        loaded = [{"file": "a.txt", "text": "trying 10.0.0.1 ...\n"}]
        hits = h._scrub_check(loaded)
        assert hits["ipv4"]["hit_count"] == 1

    def test_load_entry_text_reports_digest_drift(self, tmp_path: Path) -> None:
        target = tmp_path / "e.txt"
        target.write_bytes(b"hello\n")
        mismatches: list[dict] = []
        h._load_entry_text(
            {"file": "e.txt", "sha256": "0" * 64, "stored_bytes": 6, "stored_lines": 1},
            "1",
            str(target),
            mismatches,
        )
        assert {m["field"] for m in mismatches} == {"sha256"}
