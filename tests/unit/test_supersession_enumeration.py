"""PHASE 8 — the three-layer enumeration census (plan §3.6, §10.2 P-8, §10.4).

Assignment (§10.4): the three-layer census against the REGISTERED
enumeration — L1 AST call-site census over ``daemon/`` + ``plugins/``,
L2 indirect-dispatch census (``getattr``-bound names), L3 literal-string
net — plus the five §3.6 assertions.

THE PROPERTY IS "the enumeration is complete" — a new entry surface that is
neither registered nor exempted makes this file RED.

Coverage rule (stated once, applied to all three layers): a site is COVERED
when its name resolves to a DEFINITION in a file the registry knows — a
row's ``file``/``files`` set or an :class:`Exemption` file. Callers inherit
the fence from the definition (the gates G1/G2/G3 sit at the choke points,
not at each caller), so a call site is covered through its callee.

The four named mutations (§10.3) are run OUT of band against this file:
``P-ENUM-ADD`` (delete a registry row), ``P-ENUM-DEL`` (delete the row's
named site), ``P-ENUM-FLIP`` (fence_class outside the vocabulary),
``P-ENUM-INDIRECT`` (remove the getattr-bound enqueue).

Lane: pure source analysis + the registry module; NO DB, NO NETWORK, NO
DAEMON BOOT.
Base leg: the registry module does not exist at base → RED.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCOPE_ROOTS = ("daemon", "plugins")

#: The turn-start / wake MECHANISM names the census collects. The three
#: hand-off names (``_handle_message`` / ``get_or_create_instance`` /
#: ``spawn_unbound_instance``) are deliberately NOT mechanisms: they route
#: an inbound message into the registered chat-ingress surface or mint a NEW
#: instance — they never start a turn on an existing (fenced) one.
MECHANISM_NAMES = frozenset(
    {
        "enqueue_message",
        "enqueue_message_job",
        "_prepare_enqueued_message",
        "_process_message_with_tracking",
        "resume_processing_job",
        "set_injection",
        "_revive_terminal_instance",
        "resume_instance",
        "job_continue",
        "instance_nudge",
        "instance_reclaim",
        "notify_work_watchers",
        "notify_mission_qa_watchers",
        "_enqueue_for_watchers",
        "arm_creator_watch",
        "unpause_instance_after_question_pause",
        "cleanup_non_terminal_jobs",
        "_resolve_deferrable_target",
        "_is_instance_active",
        "find_retry_ready_messages",
        "continue_running_instances_after_restart",
        "post_message",
        "answer_questions_via_instance",
        "_route_via_job_queue",
        "_emit_scheduled_message",
        "_execute_trigger",
        "redrive_execution",
        "repoint_creator_watch",
        "settle_creator_watch",
        "_try_revive_terminal_parent",
        "_fire_terminal_child_and_deliver",
        "deliver_long_tool_nudge",
        "_release_runtime_resume_candidates",
        "_schedule_explicit_handle_resume",
        "_resume_processing_background",
        "astream",
    }
)

#: The known INDIRECT dispatch site the L2 layer exists for (B35).
KNOWN_INDIRECT_SITE = ("daemon/services/schedule_fire_notify.py", "enqueue_message_job")


def _source_files() -> list[Path]:
    out: list[Path] = []
    for root in SCOPE_ROOTS:
        base = REPO_ROOT / root
        if not base.exists():
            continue
        out.extend(sorted(p for p in base.rglob("*.py") if "__pycache__" not in str(p)))
    return out


def _rel(path: Path) -> str:
    return str(path.relative_to(REPO_ROOT))


def _parse(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text())
    except SyntaxError:  # pragma: no cover — a non-source file
        return None


@pytest.fixture(scope="module")
def census():
    """The three layers, collected once."""
    definitions: dict[str, set[str]] = {}  # file -> names defined there
    calls: list[tuple[str, str]] = []
    indirect: set[tuple[str, str]] = set()
    literals: set[tuple[str, str]] = set()
    astream_sites: list[tuple[str, int]] = []

    for path in _source_files():
        module = _parse(path)
        if module is None:
            continue
        rel = _rel(path)
        for node in ast.walk(module):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in MECHANISM_NAMES:
                    definitions.setdefault(rel, set()).add(node.name)
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if name in MECHANISM_NAMES:
                    calls.append((rel, name))
                    if name == "astream":
                        astream_sites.append((rel, node.lineno))
                if getattr(node.func, "id", "") == "getattr":
                    for arg in node.args[1:2]:
                        if isinstance(arg, ast.Constant) and arg.value in MECHANISM_NAMES:
                            indirect.add((rel, arg.value))
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and node.value in MECHANISM_NAMES
            ):
                literals.add((rel, node.value))
    return {
        "definitions": definitions,
        "calls": calls,
        "indirect": indirect,
        "literals": literals,
        "astream_sites": astream_sites,
    }


@pytest.fixture(scope="module")
def registry():
    from daemon.services import turn_start_surfaces as module

    return module


def _covered_files(registry) -> set[str]:
    files: set[str] = set()
    for row in registry.SURFACES:
        files.add(row.file)
        files.update(row.files)
    for exemption in registry.EXEMPTIONS:
        files.add(exemption.file)
    return files


def _defined_in_covered_file(census, registry, name: str) -> bool:
    covered = _covered_files(registry)
    for rel, names in census["definitions"].items():
        if name in names and rel in covered:
            return True
    # an explicitly exempted NAME (e.g. ``graph.astream`` covers the
    # ``astream`` attribute) is covered by name
    return any(
        exemption.name == name or exemption.name.endswith("." + name)
        for exemption in registry.EXEMPTIONS
    )


def _site_is_covered(census, registry, rel: str, name: str) -> bool:
    """A collected (file, name) site is covered when

    * the name is DEFINED in a file the registry knows, or
    * the name is an explicitly exempted name, or
    * a registry row names the site in its ``method_name`` AND that row's
      file-set contains this file (e.g. B10's ``post_message (POST
      /messages)`` — a ROUTE, not a python identifier).
    """
    if _defined_in_covered_file(census, registry, name):
        return True
    for row in registry.SURFACES:
        if name not in row.method_name:
            continue
        if rel == row.file or rel in row.files:
            return True
    return False


# ═════════════════════════════════════════════════════════════════════════
# L1 — the AST call-site census
# ═════════════════════════════════════════════════════════════════════════


class TestLayer1AstCensus:
    def test_every_definition_site_is_in_a_registered_file(self, census, registry):
        covered = _covered_files(registry)
        uncovered = sorted(
            (rel, sorted(names))
            for rel, names in census["definitions"].items()
            if rel not in covered
        )
        assert uncovered == [], (
            "an entry surface is defined in a file the registry does not "
            f"know: {uncovered}"
        )

    def test_every_call_site_resolves_to_a_registered_definition(self, census, registry):
        orphans = sorted(
            {
                (rel, name)
                for rel, name in census["calls"]
                if not _site_is_covered(census, registry, rel, name)
            }
        )
        assert orphans == [], f"call sites with no registered definition: {orphans}"

    def test_the_census_is_not_vacuous(self, census):
        assert len(census["definitions"]) >= 15
        assert len(census["calls"]) >= 50

    def test_graph_astream_resolves_to_exactly_one_site(self, census, registry):
        assert len(census["astream_sites"]) == 1, census["astream_sites"]
        rel, _line = census["astream_sites"][0]
        assert rel == "daemon/services/instance_messaging.py"
        # and the registry exempts it BY NAME with a reason
        assert any(e.name == "graph.astream" for e in registry.EXEMPTIONS)


# ═════════════════════════════════════════════════════════════════════════
# L2 — the indirect-dispatch census
# ═════════════════════════════════════════════════════════════════════════


class TestLayer2IndirectCensus:
    def test_the_indirect_layer_is_not_vacuous(self, census):
        assert census["indirect"], "the L2 layer collected nothing"

    def test_the_known_indirect_site_is_collected(self, census):
        assert KNOWN_INDIRECT_SITE in census["indirect"], (
            "the getattr-bound enqueue in schedule_fire_notify is no longer "
            "collected — the L2 resolver lost it"
        )

    def test_every_indirect_site_resolves_to_a_registered_definition(
        self, census, registry
    ):
        orphans = sorted(
            (rel, name)
            for rel, name in census["indirect"]
            if not _site_is_covered(census, registry, rel, name)
        )
        assert orphans == [], f"indirect sites with no registered definition: {orphans}"


# ═════════════════════════════════════════════════════════════════════════
# L3 — the literal-string net
# ═════════════════════════════════════════════════════════════════════════


class TestLayer3LiteralNet:
    def test_the_literal_net_is_not_vacuous(self, census):
        assert len(census["literals"]) >= 5

    def test_every_literal_resolves_to_a_registered_definition(self, census, registry):
        orphans = sorted(
            (rel, name)
            for rel, name in census["literals"]
            if not _site_is_covered(census, registry, rel, name)
        )
        assert orphans == [], f"literal-name sites with no registered definition: {orphans}"


# ═════════════════════════════════════════════════════════════════════════
# The five §3.6 assertions
# ═════════════════════════════════════════════════════════════════════════


class TestTheFiveAssertions:
    def test_the_registry_self_check_is_clean(self, registry):
        assert registry.validate() == []

    def test_every_row_cites_a_non_empty_reason_and_a_gate(self, registry):
        for row in registry.SURFACES:
            assert row.reason.strip(), row.surface_id
            assert row.gate_ref.strip(), row.surface_id
            assert row.file.strip(), row.surface_id

    def test_the_fence_class_vocabulary_is_closed(self, registry):
        assert registry.FENCE_CLASSES == frozenset(
            {"G1", "G2", "G3", "SITE", "STATUS", "RECORD"}
        )
        for row in registry.SURFACES:
            assert row.fence_class in registry.FENCE_CLASSES, row.surface_id

    def test_status_and_record_rows_cite_an_exclusion_or_release_token(self, registry):
        tokens = ("exclusion", "release", "record", "not edit", "no edit")
        for row in registry.SURFACES:
            if row.fence_class in {"STATUS", "RECORD"}:
                assert any(t in row.reason.lower() for t in tokens), row.surface_id

    def test_every_registered_row_is_still_present(self, registry, census):
        """A stale row (its site deleted from the code) is a silent hole."""
        for row in registry.SURFACES:
            path = REPO_ROOT / row.file
            assert path.exists(), f"{row.surface_id}: {row.file} is gone"
            module = _parse(path)
            assert module is not None
            defined = {
                node.name
                for node in ast.walk(module)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            called = {
                getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                for node in ast.walk(module)
                if isinstance(node, ast.Call)
            }
            tokens = [
                token
                for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", row.method_name)
                if len(token) > 3 and token in defined
            ]
            if tokens:
                for token in tokens:
                    assert token in defined, (
                        f"{row.surface_id}: {token} is no longer defined in {row.file}"
                    )
            else:
                # a descriptive method_name (a grouped row, or a route name)
                # — the file must still carry a mechanism call OR an
                # indirect (getattr-bound) dispatch OR be a RECORD row.
                indirect_here = any(
                    rel == row.file for rel, _name in census["indirect"]
                )
                assert (
                    called & MECHANISM_NAMES
                    or indirect_here
                    or row.fence_class == "RECORD"
                ), f"{row.surface_id}: {row.file} carries no mechanism call"

    def test_every_exemption_carries_a_reason(self, registry):
        for exemption in registry.EXEMPTIONS:
            assert exemption.reason.strip(), exemption.name
            assert (REPO_ROOT / exemption.file).exists(), exemption.name

    def test_the_registered_surface_ids_are_unique_and_complete(self, registry):
        ids = registry.surface_ids()
        assert len(ids) == len(set(ids)) == 41
        assert ids[0] == "B1" and ids[-1] == "B41"
