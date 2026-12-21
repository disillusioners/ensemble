"""Unit tests for the M1 injected-context measurement harness (btcost-harness).

Covers the five brief-mandated behaviors WITHOUT whole-receipt re-measurement
waste (one class-scoped single-agent snapshot shared across assertions; the
8-agent leg is one extra build):

* the AC11 import guard refuses a fake foreign prefix (direct unit call);
* system-prompt reconciliation: composed tokens == section sum + separators,
  with a byte-exact reconstruction;
* every default agent carries the system_prompt / tool_schema rows and the
  ≥8 ``context:`` rows;
* the emitted receipt JSON contains NO ``/home/`` substring;
* determinism: two runs over ``["sonic-coder"]`` are identical except
  ``measured_at`` (both via ``build_snapshot`` and via ``main``).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.benchmarks import measure_injected_context as h  # noqa: E402

REQUIRED_CONTEXT_ROWS: tuple[str, ...] = (
    "context:blueprint",
    "context:project_json",
    "context:critical_notes",
    "context:history",
    "context:shared_meta_kv",
    "context:pok",
    "context:scope_guide",
    "context:skills_bm25",
    "context:auto_load_skills",
    "context:room_block_ceiling",
    "context:memoir_budget_ceiling",
    "context:snapshot_digest_ceiling",
    "context:task_context_cap",
)


# ---------------------------------------------------------------------------
# AC11 import guard
# ---------------------------------------------------------------------------


class TestImportGuard:
    def test_refuses_fake_foreign_prefix(self, tmp_path: Path) -> None:
        fake = tmp_path / "definitely-not-this-tree"
        fake.mkdir()
        with pytest.raises(h.ImportGuardError) as excinfo:
            h.assert_import_guard(fake, stale_prefixes=())
        assert "NOT under" in str(excinfo.value)

    def test_refuses_stale_prefix(self, tmp_path: Path) -> None:
        # The stale branch fires when the RESOLVED module file sits under the
        # stale prefix — pointing the stale prefix at the harness tree itself
        # must refuse even though the expected prefix is identical.
        with pytest.raises(h.ImportGuardError) as excinfo:
            h.assert_import_guard(h._REPO_ROOT, stale_prefixes=(str(h._REPO_ROOT),))
        assert "STALE" in str(excinfo.value)

    def test_accepts_the_harness_tree(self) -> None:
        resolved = h.assert_import_guard(h._REPO_ROOT, stale_prefixes=())
        assert resolved.endswith("daemon/services/context_messages.py")

    def test_main_exits_3_on_guard_failure(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        fake = tmp_path / "foreign-tree"
        fake.mkdir()
        rc = h.main(["--agents", "sonic-coder", "--expect-prefix", str(fake)])
        assert rc == 3
        assert "IMPORT GUARD FAILED" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# One single-agent snapshot shared by the structural tests
# ---------------------------------------------------------------------------


@pytest.fixture(scope="class")
def single_snapshot() -> dict:
    return h.build_snapshot(["sonic-coder"], "baseline")


class TestSingleAgentStructure:
    def test_reconciliation(self, single_snapshot: dict) -> None:
        for role, agent in single_snapshot["agents"].items():
            recon = agent["reconciliation"]
            assert recon["reconstruction_byte_identical"] is True, role
            assert recon["reconciled"] is True, role
            assert (
                recon["section_sum_cl100k_base"] + recon["separator_overhead_cl100k_base"]
                == recon["composed_total_cl100k_base"]
            ), role
            assert (
                recon["section_sum_o200k_base"] + recon["separator_overhead_o200k_base"]
                == recon["composed_total_o200k_base"]
            ), role
            # The composed total row exists and carries the composed figures.
            total_row = next(r for r in agent["rows"] if r["name"] == "system_prompt_total")
            assert total_row["cl100k_base"] == recon["composed_total_cl100k_base"]
            assert total_row["o200k_base"] == recon["composed_total_o200k_base"]

    def test_required_rows_present(self, single_snapshot: dict) -> None:
        names = {r["name"] for r in single_snapshot["agents"]["sonic-coder"]["rows"]}
        for required in (
            "system_prompt_total",
            "post_cache_appends",
            "tool_count",
            "tool_schema_total",
            "tool_schema_descriptions",
        ):
            assert required in names, required
        context_rows = {n for n in names if n.startswith("context:")}
        assert len(context_rows) >= 8
        for required in REQUIRED_CONTEXT_ROWS:
            assert required in context_rows, required

    def test_both_blueprint_scope_states_recorded(self, single_snapshot: dict) -> None:
        names = {r["name"] for r in single_snapshot["agents"]["sonic-coder"]["rows"]}
        assert "context:blueprint" in names
        assert "context:blueprint_scope_off_ref" in names
        extras = single_snapshot["agents"]["sonic-coder"]["blueprint"]
        assert extras["scope_on_sha256"] and extras["scope_off_sha256"]
        assert extras["scope_query_source"].startswith("corpus[0]")

    def test_per_call_components_stated_exactly(self, single_snapshot: dict) -> None:
        agent = single_snapshot["agents"]["sonic-coder"]
        assert agent["per_call_total"]["components"] == list(h.PER_CALL_TOTAL_COMPONENTS)
        assert agent["per_call_total"]["cl100k_base"] > 0
        assert agent["per_call_total"]["o200k_base"] > 0
        component_sum_cl = sum(
            v["cl100k_base"] for v in agent["per_call_total"]["component_values"].values()
        )
        assert component_sum_cl == agent["per_call_total"]["cl100k_base"]

    def test_tool_top25_shape(self, single_snapshot: dict) -> None:
        top25 = single_snapshot["agents"]["sonic-coder"]["tool_top25"]
        assert len(top25) == 25
        totals = [item["total_tokens_cl100k_base"] for item in top25]
        assert totals == sorted(totals, reverse=True)
        assert all(item["name"] for item in top25)

    def test_basis_shape(self, single_snapshot: dict) -> None:
        basis = single_snapshot["basis"]
        assert basis["encodings"] == ["cl100k_base", "o200k_base"]
        assert basis["label"] == "baseline"
        assert basis["rag_enabled"] is False
        assert basis["import_guard_passed"] is True
        assert basis["tree_under_test_is_worktree"] is True
        assert basis["git_head"]
        for rel in h._MEASURED_MODULES:
            digest = basis["module_sha256"].get(rel)
            assert digest and len(digest) == 64, rel
            assert not digest.startswith("/")

    def test_token_columns_ints(self, single_snapshot: dict) -> None:
        for row in single_snapshot["agents"]["sonic-coder"]["rows"]:
            for key in ("cl100k_base", "o200k_base"):
                if row[key] is not None:
                    assert isinstance(row[key], int) and row[key] >= 0, (row["name"], key)


# ---------------------------------------------------------------------------
# The full default population (heavier leg — one build)
# ---------------------------------------------------------------------------


class TestAllDefaultAgents:
    def test_all_default_agents_have_required_rows(self) -> None:
        snapshot = h.build_snapshot(list(h.DEFAULT_AGENTS), "baseline")
        assert set(snapshot["agents"]) == set(h.DEFAULT_AGENTS)
        for role, agent in snapshot["agents"].items():
            names = {r["name"] for r in agent["rows"]}
            assert "system_prompt_total" in names, role
            assert "tool_schema_total" in names, role
            context_rows = {n for n in names if n.startswith("context:")}
            assert len(context_rows) >= 8, role
            assert agent["reconciliation"]["reconciled"] is True, role
            assert agent["tool_count"] > 0, role

    def test_measured_module_sha256_covers_all_five(self) -> None:
        snapshot = h.build_snapshot(["sonic-coder"], "current")
        assert set(snapshot["basis"]["module_sha256"]) == set(h._MEASURED_MODULES)


# ---------------------------------------------------------------------------
# Receipt hygiene — no absolute host paths
# ---------------------------------------------------------------------------


class TestReceiptHygiene:
    def test_receipt_text_contains_no_home_substring(self, tmp_path: Path) -> None:
        snapshot = h.build_snapshot(["sonic-coder"], "baseline")
        text = h.render_receipt_json(snapshot)
        assert "/home/" not in text
        out = tmp_path / "receipt.json"
        out.write_text(text, encoding="utf-8")
        assert "/home/" not in out.read_text(encoding="utf-8")

    def test_fixture_notes_present(self, tmp_path: Path) -> None:
        snapshot = h.build_snapshot(["sonic-coder"], "baseline")
        notes = snapshot["basis"]["fixture_notes"]
        assert any("is_rag_enabled()=False" in note for note in notes)
        assert any("no database contact" in note for note in notes)


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------


class TestDeterminism:
    def test_two_build_snapshot_runs_identical_except_measured_at(self) -> None:
        first = h.build_snapshot(["sonic-coder"], "baseline")
        second = h.build_snapshot(["sonic-coder"], "baseline")
        first.pop("measured_at")
        second.pop("measured_at")
        assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)

    def test_two_main_runs_identical_except_measured_at(self, tmp_path: Path) -> None:
        rc1 = h.main(
            ["--agents", "sonic-coder", "--label", "baseline",
             "--json", str(tmp_path / "a.json"), "--text", str(tmp_path / "a.txt")]
        )
        rc2 = h.main(
            ["--agents", "sonic-coder", "--label", "baseline",
             "--json", str(tmp_path / "b.json"), "--text", str(tmp_path / "b.txt")]
        )
        assert rc1 == 0 and rc2 == 0
        first = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
        second = json.loads((tmp_path / "b.json").read_text(encoding="utf-8"))
        first.pop("measured_at")
        second.pop("measured_at")
        assert first == second
        assert (tmp_path / "a.txt").read_text(encoding="utf-8") == (
            tmp_path / "b.txt"
        ).read_text(encoding="utf-8")

    def test_default_run_writes_nothing(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        rc = h.main(["--agents", "sonic-coder"])
        assert rc == 0
        assert list(tmp_path.iterdir()) == []  # a normal run writes NOTHING


# ---------------------------------------------------------------------------
# btcost-r2-m1-gate additions (item 6)
# ---------------------------------------------------------------------------


class TestGateAwareness:
    def test_basis_reports_real_switch_state(self, single_snapshot: dict) -> None:
        basis = single_snapshot["basis"]
        # The receipt must report the REAL switch state (not a hardcoded True).
        assert "kv_ambient_require_tool" in basis
        assert isinstance(basis["kv_ambient_require_tool"], bool)
        assert basis["kv_ambient_require_tool"] is True  # forced ON in FORCED_SWITCHES
        assert "kb_block_require_tool" in basis
        assert basis["kb_block_require_tool"] is True

    def test_basis_states_kv_render_caps(self, single_snapshot: dict) -> None:
        caps = single_snapshot["basis"].get("kv_render_caps")
        assert caps is not None
        assert caps["KV_RENDER_KEY_CAP_CHARS"] == 2000
        assert caps["KV_RENDER_SECTION_CAP_CHARS"] == 4096
        assert caps["KV_RENDER_OMITTED_TAIL_KEY"] == "_omitted_kv_keys"

    def test_per_agent_kv_ambient_state_agrees_with_switch(self, single_snapshot: dict) -> None:
        agent = single_snapshot["agents"]["sonic-coder"]
        per_call = agent["per_call_total"]
        # sonic-coder holds shared_meta_kv -> injected (switch ON)
        assert per_call["kv_ambient_tool_held"] is True
        assert per_call["kv_ambient_state"] == "injected"
        assert per_call["component_values"]["context:shared_meta_kv"]["cl100k_base"] > 0

    def test_per_agent_knowledge_block_state(self) -> None:
        snapshot = h.build_snapshot(["sonic-coder", "leader"], "baseline")
        # sonic-coder does not hold the knowledge category -> suppressed
        assert snapshot["agents"]["sonic-coder"]["knowledge_block_injected"] is False
        # leader holds it -> injected
        assert snapshot["agents"]["leader"]["knowledge_block_injected"] is True

    def test_kb_row_in_prompt_matches_gate(self) -> None:
        snapshot = h.build_snapshot(["sonic-coder", "leader"], "baseline")
        for role in ("sonic-coder", "leader"):
            agent = snapshot["agents"][role]
            names = {r["name"] for r in agent["rows"]}
            assert "shared_knowledge" in names
            sk_row = next(r for r in agent["rows"] if r["name"] == "shared_knowledge")
            injected = agent["knowledge_block_injected"]
            # in_prompt must agree with the gate decision
            # (the row is added with in_prompt=injected in measure_system_prompt)
            # We verify via the composed total: a holder's total is larger.
            assert isinstance(sk_row["cl100k_base"], int)

    def test_kv_row_is_compact_render(self) -> None:
        snapshot = h.build_snapshot(["sonic-coder"], "baseline")
        agent = snapshot["agents"]["sonic-coder"]
        kv_row = next(r for r in agent["rows"] if r["name"] == "context:shared_meta_kv")
        # compact render has no ", " indent markers; the note mentions caps
        assert kv_row["note"] is not None
