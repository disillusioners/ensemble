"""G3.2 — the COMPLETENESS PIN: ELEVEN sites, ELEVEN labels, one-to-one.

Learning-engine Phase 3, T3.2 / D3.2 / §3.1. The census is over the
SOURCE (an AST walk of the four production files), so it is robust to
line drift: every assertion is anchored on the ENCLOSING FUNCTION and
the site LABEL, never on a line number.

What it pins:

* exactly ELEVEN sink call sites across the four production files, and
  exactly the ELEVEN closed labels — one-to-one (a label with no site,
  or a site with no label, is RED);
* the two W2 heal-retry sites are DISTINCT emission points (they live
  in two different ``except ToolPairingInvalidError`` handlers);
* NO sink call sits inside a WRAPPER layer (the plan's wrapper list:
  the retry ``RunnableLambda``s in ``graph.py``, ``llm_failover.py``,
  ``llm_error_classifier.py``, ``compaction.py``'s
  ``_invoke_summarizer_llm`` + the snapshot wrapper, and
  ``skill_search_service.py``'s TEST-ONLY branch);
* the compaction sink sits at the AIMessage RECEPTION POINT — after
  ``response`` is bound and at/before the ``content = response.content``
  read.
"""

from __future__ import annotations

import ast
import time
from pathlib import Path

import pytest

from daemon.services.learning_engine.m1_schema import SITE_LABELS

REPO_ROOT = Path(__file__).resolve().parents[4]

GRAPH_PY = REPO_ROOT / "daemon" / "graph.py"
COMPACTION_PY = REPO_ROOT / "daemon" / "compaction.py"
SYMPTOM_PY = REPO_ROOT / "daemon" / "services" / "symptom_repair_engine.py"
SKILL_SEARCH_PY = REPO_ROOT / "daemon" / "services" / "skill_search_service.py"
LLM_FAILOVER_PY = REPO_ROOT / "daemon" / "services" / "llm_failover.py"
LLM_CLASSIFIER_PY = REPO_ROOT / "daemon" / "llm_error_classifier.py"

#: The plan's §3.1 table order — the PINNED vocabulary.
PLAN_SITE_LABELS = (
    "dispatch",
    "dispatch_heal_retry",
    "post_compaction",
    "post_compaction_heal_retry",
    "pre_terminal_repair",
    "summarizer_loop_repair",
    "watchover_check",
    "watchover_snapshot",
    "summarizer_compaction",
    "summarizer_symptom",
    "skill_selector",
)

#: The plan's per-file site counts.
EXPECTED_PER_FILE = {
    GRAPH_PY: 8,
    COMPACTION_PY: 1,
    SYMPTOM_PY: 1,
    SKILL_SEARCH_PY: 1,
}


class _SinkCallVisitor(ast.NodeVisitor):
    """Collect every ``record_llm_usage(...)`` call with its context."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self._stack: list[str] = []

    def _visit_function(self, node) -> None:
        self._stack.append(node.name)
        self.generic_visit(node)
        self._stack.pop()

    visit_FunctionDef = _visit_function
    visit_AsyncFunctionDef = _visit_function

    def visit_Lambda(self, node) -> None:
        self._stack.append("<lambda>")
        self.generic_visit(node)
        self._stack.pop()

    def visit_Call(self, node) -> None:
        is_sink_call = False
        if isinstance(node.func, ast.Name) and node.func.id == "record_llm_usage":
            is_sink_call = True
        elif (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "record_llm_usage"
        ):
            is_sink_call = True
        if is_sink_call:
            site = None
            for keyword in node.keywords:
                if keyword.arg == "site" and isinstance(
                    keyword.value, ast.Constant
                ):
                    site = keyword.value.value
            self.calls.append(
                {
                    "function": ".".join(self._stack),
                    "site": site,
                    "node": node,
                }
            )
        self.generic_visit(node)


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _sink_calls(path: Path, tree: ast.Module | None = None) -> list[dict]:
    """The sink calls in ``path`` (parses once when ``tree`` is given)."""
    visitor = _SinkCallVisitor()
    visitor.visit(tree if tree is not None else _parse(path))
    return visitor.calls


def _all_sink_calls() -> list[tuple[Path, dict]]:
    out: list[tuple[Path, dict]] = []
    for path in EXPECTED_PER_FILE:
        for call in _sink_calls(path):
            out.append((path, call))
    return out


# ── the census ────────────────────────────────────────────────────────


def test_the_vocabulary_is_the_plans_eleven_labels_in_order():
    """MUTATION (reorder or drop a label): the tuple differs ⇒ red."""
    assert SITE_LABELS == PLAN_SITE_LABELS
    assert len(SITE_LABELS) == 11


def test_exactly_eleven_sink_sites_exist_across_the_four_production_files():
    """MUTATION (add or remove a call site): the count differs ⇒ red."""
    calls = _all_sink_calls()
    assert len(calls) == 11, [(p.name, c["site"]) for p, c in calls]


@pytest.mark.parametrize("path", list(EXPECTED_PER_FILE))
def test_each_production_file_carries_its_planned_number_of_sites(path):
    """MUTATION (move a site to another file): the per-file count differs ⇒ red."""
    assert len(_sink_calls(path)) == EXPECTED_PER_FILE[path]


def test_the_eleven_labels_are_one_to_one_with_the_eleven_sites():
    """MUTATION (duplicate a label): the multiset differs ⇒ red."""
    labels = [call["site"] for _, call in _all_sink_calls()]
    assert sorted(labels) == sorted(PLAN_SITE_LABELS)
    assert len(set(labels)) == 11


def test_every_site_names_a_label_from_the_closed_vocabulary():
    """MUTATION (use an ad-hoc label): the membership fails ⇒ red.

    B5 NON-VACUITY: the census is materialised and pinned non-empty
    BEFORE the membership loop — the previous form was GREEN on an
    empty census (``for`` over ``[]`` skips every assertion), so the W8
    mutation guarded a leg that could not fail. NAMED REVERT PROOF:
    make ``_all_sink_calls`` return ``[]`` ⇒ this leg REDs at the
    hollow-census guard.
    """
    calls = list(_all_sink_calls())
    assert calls, "the census is hollow — no sink calls found"
    # Non-vacuity control: the planned census is exactly ELEVEN calls.
    assert len(calls) == 11, [(p.name, c["site"]) for p, c in calls]
    for _, call in calls:
        assert call["site"] in SITE_LABELS, call


def test_the_two_w2_heal_retry_sites_are_distinct_emission_points():
    """MUTATION (merge the two heal calls): the handler count differs ⇒ red."""
    graph = _parse(GRAPH_PY)
    calls = _sink_calls(GRAPH_PY, graph)
    by_site = {call["site"]: call for call in calls}

    # Each heal-retry call must live inside a DIFFERENT
    # ``except ToolPairingInvalidError`` handler.
    handlers: list[ast.ExceptHandler] = []
    for node in ast.walk(graph):
        if isinstance(node, ast.Try):
            for handler in node.handlers:
                if handler.type is not None and "ToolPairingInvalidError" in ast.dump(
                    handler.type
                ):
                    handlers.append(handler)

    def _owning_handler(call):
        for handler in handlers:
            for node in ast.walk(handler):
                if node is call["node"]:
                    return handler
        return None

    primary = _owning_handler(by_site["dispatch_heal_retry"])
    compact = _owning_handler(by_site["post_compaction_heal_retry"])
    assert primary is not None, "the dispatch heal-retry site is not in a W2 handler"
    assert compact is not None, "the compaction heal-retry site is not in a W2 handler"
    assert primary is not compact, (
        "the two W2 heal-retry sites must be DISTINCT emission points"
    )


def test_the_sites_are_anchored_in_their_planned_enclosing_functions():
    """MUTATION (move a site into another function): the map differs ⇒ red."""
    by_site = {
        call["site"]: call["function"] for _, call in _all_sink_calls()
    }
    assert by_site["dispatch"].endswith("agent_node")
    assert by_site["dispatch_heal_retry"].endswith("agent_node")
    assert by_site["post_compaction"].endswith("agent_node")
    assert by_site["post_compaction_heal_retry"].endswith("agent_node")
    assert by_site["pre_terminal_repair"].endswith("_maybe_pre_terminal_repair")
    assert by_site["summarizer_loop_repair"].endswith("_summarize_loop")
    assert by_site["watchover_check"].endswith("evaluate")
    assert by_site["watchover_snapshot"].endswith("_regenerate_snapshot")
    assert by_site["summarizer_compaction"].endswith("_call_summarization_llm")
    assert by_site["summarizer_symptom"].endswith("_invoke_summarizer")
    assert by_site["skill_selector"].endswith("_llm_select")


# ── the wrapper layers (no sink call may live there) ──────────────────


def test_no_sink_call_sits_inside_a_graph_retry_wrapper():
    """MUTATION (move a site into ``_run_with_retry``): the assertion fails ⇒ red."""
    graph = _parse(GRAPH_PY)
    wrapper_names = set()
    for node in ast.walk(graph):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "RunnableLambda"
        ):
            for arg in node.args:
                if isinstance(arg, ast.Name):
                    wrapper_names.add(arg.id)
    assert wrapper_names, "no RunnableLambda wrapper found — the census is hollow"

    for call in _sink_calls(GRAPH_PY):
        assert call["function"] not in wrapper_names, call


def test_no_sink_call_sits_in_the_failover_or_classifier_modules():
    """MUTATION (add a sink call to the failover wrapper): red."""
    assert _sink_calls(LLM_FAILOVER_PY) == []
    assert _sink_calls(LLM_CLASSIFIER_PY) == []


def test_no_sink_call_sits_inside_the_compaction_wrappers():
    """MUTATION (add a sink call to ``_invoke_summarizer_llm``): red."""
    calls = _sink_calls(COMPACTION_PY)
    assert len(calls) == 1
    assert calls[0]["function"].endswith("_call_summarization_llm")
    # The plan's named wrappers exist and carry no sink call.
    compaction_source = COMPACTION_PY.read_text(encoding="utf-8")
    assert "def _invoke_summarizer_llm(" in compaction_source
    assert "def call_summarization_llm_for_snapshot(" in compaction_source


def test_the_compaction_sink_sits_at_the_aimessage_reception_point():
    """MUTATION (move the sink above the ``response`` binding): red."""
    tree = _parse(COMPACTION_PY)
    function = None
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.AsyncFunctionDef)
            and node.name == "_call_summarization_llm"
        ):
            function = node
            break
    assert function is not None

    response_at = None
    content_at = None
    sink_at = None
    for index, statement in enumerate(function.body):
        if isinstance(statement, ast.Assign):
            targets = [t.id for t in statement.targets if isinstance(t, ast.Name)]
            if "response" in targets and response_at is None:
                response_at = index
            if "content" in targets and content_at is None:
                content_at = index
        if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call):
            call = statement.value
            if (
                isinstance(call.func, ast.Name)
                and call.func.id == "record_llm_usage"
            ):
                sink_at = index

    assert response_at is not None, "the response binding was not found"
    assert content_at is not None, "the content read was not found"
    assert sink_at is not None, "the sink call was not found"
    assert response_at < sink_at <= content_at, (
        "the sink must sit AFTER the response binding and AT/BEFORE the "
        f"content read (response@{response_at}, sink@{sink_at}, "
        f"content@{content_at})"
    )


def test_the_skill_selector_sink_sits_in_the_production_branch():
    """MUTATION (move the sink into the TEST-ONLY branch): red."""
    tree = _parse(SKILL_SEARCH_PY)
    calls = _sink_calls(SKILL_SEARCH_PY, tree)
    assert len(calls) == 1
    sink_node = calls[0]["node"]

    production_branch = None
    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            test_dump = ast.dump(node.test)
            if "client" in test_dump and "None" in test_dump:
                for statement in node.body:
                    for inner in ast.walk(statement):
                        if inner is sink_node:
                            production_branch = node
                if production_branch is not None:
                    break
    assert production_branch is not None, (
        "the skill_selector sink must sit in the `if client is None` "
        "production branch, never in the TEST-ONLY branch"
    )
    # The TEST-ONLY branch carries no sink call.
    for statement in production_branch.orelse:
        for inner in ast.walk(statement):
            assert inner is not sink_node


# ── the 2013-class pairing heal ───────────────────────────────────────


def test_the_2013_heal_pair_yields_two_rows_one_per_label():
    """LIMIT (LABELLED) — the real ``agent_node`` is NOT driven here.

    The 2013-class pairing heal needs a full graph state, a node config,
    the compaction and loop-breaker machinery — the real ``agent_node``
    is not driven hermetically in this suite. What THIS fixture proves
    is the two real sites' shared SHAPE: the same response recorded
    twice — once under ``dispatch`` and once under
    ``dispatch_heal_retry`` — lands TWO rows, one per label, and the
    two labels are DISTINCT. The distinctness of the two REAL sites is
    proven structurally by
    ``test_the_two_w2_heal_retry_sites_are_distinct_emission_points``.

    MUTATION (drop the heal-retry row, or merge the two labels): the
    row count / the label set differs ⇒ red.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool
    from sqlmodel import Session, select

    from daemon.repositories.llm_token_ledger.models import M1
    from daemon.repositories.llm_token_ledger.repository import M1Repository
    from daemon.services.learning_engine import m1_sink

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    M1.__table__.create(engine)
    m1_sink._reset_state()
    try:
        m1_sink.configure_repository(lambda: M1Repository(engine))
        m1_sink.arm(True)

        class _Response:
            usage_metadata = {
                "input_tokens": 10,
                "output_tokens": 5,
                "total_tokens": 15,
            }
            response_metadata = {"model_name": "mock-model"}

        response = _Response()
        m1_sink.record_llm_usage(
            response, instance_id="inst-1", site="dispatch"
        )
        m1_sink.record_llm_usage(
            response, instance_id="inst-1", site="dispatch_heal_retry"
        )

        deadline = time.monotonic() + 20.0
        rows = []
        while time.monotonic() < deadline:
            with Session(engine) as session:
                rows = list(session.exec(select(M1)).all())
            if len(rows) == 2:
                break
            time.sleep(0.02)

        assert len(rows) == 2, rows
        assert {row.site for row in rows} == {"dispatch", "dispatch_heal_retry"}
    finally:
        m1_sink._reset_state()


def test_the_census_sees_the_attribute_call_form():
    """MUTATION (drop the ast.Attribute branch): the attribute-form call
    becomes invisible ⇒ red."""
    import ast as _ast
    src = "def f():\n    m1_sink.record_llm_usage(response, site='dispatch')\n"
    tree = _ast.parse(src)
    visitor = _SinkCallVisitor()
    visitor.visit(tree)
    assert len(visitor.calls) == 1, visitor.calls
    assert visitor.calls[0]["site"] == "dispatch"
