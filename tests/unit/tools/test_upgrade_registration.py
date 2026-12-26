"""Registration + default-deny tests for the ``system_upgrade`` tool
category (P2.2, phase2-plan T2 acceptance + R-SR16).

The 4-step registration checklist (tool-api-design §3.3/§8, mirrored as the
comment block in ``daemon/tools/upgrade_tools.py``), asserted greppably AND
functionally:

1. **AST source discovery** — ``discover_source_only_tool_names()`` finds all
   4 factory-created tools in the category module.
2. **CATEGORY_MODULES entry** — ``"system_upgrade" → daemon.tools.upgrade_tools``.
3. **DYNAMIC_TOOL_NAMES** — the 4 names (factory-created, not import-time
   registered) so startup validation knows them.
4. **The CRITICAL list-append** — ``create_instance_tools()`` extends its
   tool list with ``create_upgrade_tools(...)`` (decorator-only =
   silently invisible — the gotcha that bit before).

Plus the R-SR16 default-deny surface (review minor #3's functional gap):

* ``PRIVILEGED_TOOL_CATEGORIES = {"system_upgrade", "system-log",
  "ens-db", "ens-env"}`` — never default-granted (behavioral
  criterion; trio as of override 2026-09-16 — D4 Option A added
  ``service`` then the override REMOVED it; ``ens-env`` joined per
  the W4 leader decision 2026-10-02; see
  .agents/shared/planning/service-tool/decisions.md §D4 override
  note).
* An agent with ``tools.allow=["system_upgrade"]`` resolves ALL 4 tool
  objects through the REAL ``create_instance_tools()`` path; without it,
  NONE — including an EMPTY-allow agent (watcher-like) which would
  otherwise get every category.
* Deny still wins over allow.
* The docs paths (``help._get_allowed_tools`` + the
  ``loader.load_tools_doc_for_agent`` system-prompt carry-in) mirror the
  execution side: an empty-allow agent's docs NEVER mention the category.
* ari's REAL ``meta.json`` resolves the 4 (get_version/get_resolved
  convention); non-allow agents (worker, watcher) resolve none.

Synthetic agents are staged under ``tmp_path`` (a copy of the real
``agents/watcher/meta.json`` with modified tools config) with the registry
boot path redirected — no repo file is modified, mirroring
``test_tool_config_validation_boot.py``.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import daemon.registry as dr
from daemon.registry import AgentRegistry
from daemon.tools._tool_registry import (
    CATEGORY_MODULES,
    DYNAMIC_TOOL_NAMES,
    KNOWN_TOOL_NAMES,
    PRIVILEGED_TOOL_CATEGORIES,
    discover_source_only_tool_names,
)

# Repo root: tests/unit/tools/test_upgrade_registration.py -> parents[3].
REPO_ROOT = Path(__file__).resolve().parents[3]

UPGRADE_TOOL_NAMES = {"release_info", "upgrade_status", "system_restart", "system_upgrade"}
UPGRADE_CATEGORY = "system_upgrade"
UPGRADE_MODULE = "daemon.tools.upgrade_tools"


# ── Step 1-3: static registration points (greppable checklist) ───────────────


class TestStaticRegistrationChecklist:
    def test_step1_ast_discovery_finds_all_four(self) -> None:
        """§8 step 1 + the AST walker: the category module's factory-created
        @tool functions are discoverable from source."""
        discovered = discover_source_only_tool_names()
        missing = UPGRADE_TOOL_NAMES - discovered
        assert missing == set(), f"AST discovery missed: {missing}"

    def test_step2_category_modules_entry(self) -> None:
        assert CATEGORY_MODULES.get(UPGRADE_CATEGORY) == UPGRADE_MODULE

    def test_step3_dynamic_tool_names_contains_all_four(self) -> None:
        missing = UPGRADE_TOOL_NAMES - set(DYNAMIC_TOOL_NAMES)
        assert missing == set(), f"DYNAMIC_TOOL_NAMES missing: {missing}"

    def test_step3b_known_tool_names_contains_all_four(self) -> None:
        """The frozen-binary fallback universe carries the 4 names too
        (exact drift equality is owned by test_frozen_tool_name_discovery)."""
        missing = UPGRADE_TOOL_NAMES - set(KNOWN_TOOL_NAMES)
        assert missing == set(), f"KNOWN_TOOL_NAMES missing: {missing}"

    def test_step4_create_instance_tools_list_append_present_in_source(self) -> None:
        """The CRITICAL list-append is greppable in daemon/tools/instance.py:
        create_upgrade_tools(...) extended into the tools list."""
        source = (REPO_ROOT / "daemon" / "tools" / "instance.py").read_text(
            encoding="utf-8"
        )
        assert "from .upgrade_tools import create_upgrade_tools" in source
        assert "tools.extend(upgrade_tool_list)" in source
        assert "create_upgrade_tools(" in source

    def test_privileged_categories_is_exactly_twenty_entries(self) -> None:
        """The default-deny set is exactly twenty entries —
        ``system_upgrade``, ``system-log``, ``ens-db``,
        ``ens-env``, ``view-views``, ``secrets``,
        ``settings``, ``board``, ``self-alarm``,
        ``view-write``, ``board-link``, ``wedge-capture``,
        ``instance_read``, ``instance_ops``, ``mcp_rpc``,
        ``notify-user`` and ``metrics-read``.

        ``service`` was REMOVED from this set by user override
        2026-09-16 (D4 reversed; see
        ``.agents/shared/planning/service-tool/decisions.md`` §D4
        override note): the category is now default-enabled for any
        agent whose effective toolset can include ``bash`` or
        ``proc``. ``ens-env`` joined per the W4 leader decision
        2026-10-02. ``view-views`` joined per the REWORK 2026-10-07
        (M1, user refinement #1) — the read-only ``view_link`` URL
        minter is RESTRICTED first-release (ari + leader + designer
        only). ``cu`` joined per the cu-mcp task 2026-10-16 and was
        REMOVED 2026-10-24 together with the cu builtin MCP server
        (the replacement surface is the ``mcps_client`` wrapper +
        gateway + the ``mcp_rpc`` category).
        ``secrets`` joined per the agent-secrets P1 commission
        (2026-10-17, plan f11965039) — the encrypted-secret-store
        category (septet → octet) is opt-in-only via
        ``tools.allow: ["secrets"]`` on the day-one allow-list
        (``worker``, ``tester``, ``leader``, ``ari``); the trust
        ruling (plan §1.2) is unconditional — secret-given =
        trusted for autonomous use — and the per-agent allow gate
        is the ONLY access boundary. settings-worker-slots P2
        (2026-10-18) adds ``settings`` (the daemon-runtime-settings
        category; opt-in-only; ari + leader allow entries landed
        2026-10-18, P3). ari-tools Phase 1 (2026-10-20) adds
        ``board`` (the global work-board category; opt-in-only; the
        board is ONE GLOBAL namespace, so the empty-allow inherit
        universe must never auto-grant write authority over it —
        ari + leader allow entries are the only access path).
        ari-tools Phase 2 (2026-10-20) adds ``self-alarm`` (the
        self-alarm wrapper category; opt-in-only; arming an alarm makes
        a FRESH Ari instance execute the message text VERBATIM, so the
        empty-allow inherit universe must never auto-grant it — the
        ari tools.allow entry is the only access path). Adding
        a category here is a
        deliberate trust decision, and this pin makes silent
        additions visible (D18/A14 —
        same-PR pin updates; this is pin file 1 of 7; the
        integration sanity pin lives at
        ``tests/integration/test_service_tool_flag_off_byte_identical.py``
        and the fifth exact-set pin at
        ``tests/unit/tools/test_secrets_registration.py:218``."""
        assert PRIVILEGED_TOOL_CATEGORIES == frozenset({
            "system_upgrade",
            "system-log",
            "ens-db",
            "ens-env",  # W4 (leader decision 2026-10-02) — key-returning tool
            # REWORK 2026-10-07 (M1): view_link is restricted first-release;
            # only ari / leader / designer opt in via tools.allow.
            "view-views",
            # agent-secrets P1 (2026-10-17, plan f11965039):
            # the encrypted-secret-store category. opt-in-only;
            # worker / tester / leader / ari day-one allow-list.
            # The trust ruling has no per-secret grants — the
            # per-agent ``tools.allow`` category gate is the
            # ONLY access boundary.
            "secrets",
            # settings-worker-slots P2 (2026-10-18): the
            # daemon-runtime-settings category (settings_get /
            # settings_set / settings_clear). opt-in-only;
            # mutates daemon-global runtime state — NEVER
            # default-granted (R-SR16).
            "settings",
            # ari-tools Phase 1 (2026-10-20): the global work-board
            # category (board_create / board_update / board_list /
            # board_get). opt-in-only; the board is ONE GLOBAL
            # namespace, so the empty-allow inherit universe must
            # never auto-grant write authority over it. ari + leader
            # allow entries are the only access path.
            "board",
            # ari-tools Phase 2 (2026-10-20): the self-alarm wrapper
            # category (self_alarm). opt-in-only; arming an alarm makes
            # a FRESH Ari instance execute the message text VERBATIM, so
            # the empty-allow inherit universe must never auto-grant it.
            # The ari tools.allow entry is the only access path.
            "self-alarm",
            # ari-tools Phase 3 (2026-10-20): the report-page writer
            # category (view_write). opt-in-only; the ``reports`` live-
            # view root is shared and customer-facing, so the empty-allow
            # inherit universe must never auto-grant write authority over
            # it. The ari-only tools.allow entry is the only access path;
            # the tool body ALSO carries the runtime agent_id gate.
            "view-write",
            # ari-tools Phase 3 (2026-10-20): the live board's link-
            # minter category (board_link). opt-in-only; minting the
            # board's passcode authorises reading the user's whole work
            # board. The ari + leader tools.allow entries are the only
            # access path; the tool body ALSO carries the runtime
            # agent_id gate.
            # nest-ops (2026-10-21): the two maintenancer fleet categories
            # (read #13 / act #14) — opt-in-only, never default-granted.
            "instance_read",
            "instance_ops",
            "board-link",
            "view-qa",
            # wedge-capture (2026-10-22): the READ-ONLY capture-evidence
            # surface — ``wedge_capture_list`` + ``wedge_capture_get``.
            # PRIVILEGED (entry #12): the capture payload is a privileged
            # diagnostic artifact (all-thread stack dumps, per-thread CPU
            # maps, process RSS); the empty-allow inherit universe must
            # NOT auto-grant it. The ari + leader + maintenancer allow
            # entries are the only access path, and every tool body ALSO
            # carries its own agent_id gate.
            "wedge-capture",
                # remote-hands center gateway (2026-10-22): the ``mcp_rpc``
        # category — the agent-facing surface that drives an ENROLLED
        # remote machine (SPEC.md v0.1). opt-in-only; the ari + leader
        # allow entries are the only access path, and every tool body
        # ALSO carries its own agent_id gate.
        "mcp_rpc",
        # ari-voice (2026-10-25): the ``notify-user`` category — ONE
        # deliberate message from a non-user-originated turn to the
        # SESSION'S OWN registered chat source. opt-in-only; the ari
        # allow entry is the only access path, and the tool body ALSO
        # carries its own agent_id gate.
        "notify-user",
        # metrics-read (2026-11-03, metrics-agent-tools lane): the
        # READ-ONLY metric-registry category — opt-in-only; the
        # maintenancer / devops / wanderer allow entries are the only
        # access path, and every tool body ALSO carries its own
        # agent_id gate.
        "metrics-read",
        # nest-report-read (2026-11-05, nest-anomaly-report lane):
        # the READ-ONLY anomaly-store category — opt-in-only; the
        # maintenancer / devops / wanderer allow entries are the only
        # access path, and every tool body ALSO carries its own
        # agent_id gate.
        "nest-report-read",
        # memoir (2026-11-05, memoir-store-v1 lane): the ``memoir``
        # category — ari's durable episodic memory + keepsake
        # governance. opt-in-only (PRIVILEGED entry #18); the ari
        # allow entry is the only access path, and every tool body
        # ALSO carries its own factory-captured agent_id gate.
        "memoir",
    # prompt-reload (2026-11-06, prompt-reload lane): privileged entry #20
    # (ari-exactly; see daemon/tools/_tool_registry.py).
    "prompt-reload",
    # prompt-assent (2026-11-10, prompt-assent lane): privileged entry #21
    # (ari-exactly; see daemon/tools/_tool_registry.py).
    "prompt-assent",
    # guidelines (2026-11-13, guideline-read-tool lane): the READ-ONLY
    # window onto the shipped guideline corpus — privileged entry #22;
    # the FIRST privileged grant to a sonic agent (sonic-leader,
    # ruling 2026-11-13); see daemon/tools/_tool_registry.py.
    "guidelines",
    # agent group chat P5 (2026-11-16): privileged entry #23 —
    # the room tool category (room_create / room_post / room_read /
    # room_task_decision); see daemon/tools/_tool_registry.py.
    "room",
    "supersession-census",
})

    def test_checklist_comment_block_present_in_module(self) -> None:
        """The T2 checklist is encoded as the module's comment block — the
        greppable artifact future tool changes must re-run."""
        source = (REPO_ROOT / "daemon" / "tools" / "upgrade_tools.py").read_text(
            encoding="utf-8"
        )
        assert "P2.2 REGISTRATION CHECKLIST" in source
        for marker in (
            "CATEGORY_MODULES",
            "DYNAMIC_TOOL_NAMES",
            "KNOWN_TOOL_NAMES",
            "create_instance_tools",
            "PRIVILEGED_TOOL_CATEGORIES",
        ):
            assert marker in source, f"checklist no longer names {marker}"


# ── Synthetic-agent staging (tmp tree + registry redirect) ───────────────────


def _stage_synthetic_agent(
    tmp_path: Path, agent_id: str, tools_cfg: dict | None
) -> Path:
    """Stage a synthetic agent dir under tmp_path by cloning watcher's real
    meta.json shape with a replaced tools config. Returns the tmp agents dir."""
    real_meta = json.loads(
        (REPO_ROOT / "agents" / "watcher" / "meta.json").read_text(encoding="utf-8")
    )
    real_meta.pop("watchover", None)  # irrelevant for tool filtering
    real_meta["id"] = agent_id
    real_meta["name"] = agent_id.title()
    real_meta["team_members"] = []
    real_meta["innate_skills"] = []
    real_meta["tools"] = tools_cfg
    agents_dir = tmp_path / "agents"
    agent_dir = agents_dir / agent_id
    agent_dir.mkdir(parents=True, exist_ok=True)
    (agent_dir / "meta.json").write_text(json.dumps(real_meta), encoding="utf-8")
    return agents_dir


@pytest.fixture
def registry_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Factory fixture: stage a synthetic agent, install a registry that
    discovers it, and return a fresh tool-builder bound to that registry."""

    def _install(agents_dir: Path) -> AgentRegistry:
        registry = AgentRegistry(agents_dir)
        registry.discover()
        monkeypatch.setattr(dr, "_registry", registry)
        return registry

    return _install


def _build_instance_tools(agent_id: str) -> dict[str, object]:
    from daemon.tools.instance import create_instance_tools

    manager = MagicMock(name="InstanceManager")
    manager.config.daemon.port = 0
    # Real-shaped LLMConfig default: the documented default for
    # ``allowed_models`` is ``[]`` (= "all models allowed"), and the
    # compare-tools vision gate (``compare_tools._verify_vision_allowed``,
    # P2-WP3 AC-5) fail-CLOSES at factory init on any non-list value —
    # a bare MagicMock auto-attr is not a list. Mirrors the established
    # sibling convention (test_dynamic_toolset_expansion.py). Real-config
    # enforcement is untouched: this only mirrors what a real manager
    # with default config presents.
    manager.config.llm.allowed_models = []
    tools = create_instance_tools(manager, f"inst-{agent_id}", agent_id)
    return {getattr(t, "name", "?"): t for t in tools}


def _upgrade_names(by_name: dict) -> set:
    return set(by_name) & UPGRADE_TOOL_NAMES


# ── Step 4 functional: allow resolves all 4; default-deny resolves none ─────


class TestFunctionalRegistration:
    def test_allow_entry_resolves_all_four(
        self, tmp_path: Path, registry_for
    ) -> None:
        agents_dir = _stage_synthetic_agent(
            tmp_path, "syn-allow", {"allow": [UPGRADE_CATEGORY]}
        )
        registry = registry_for(agents_dir)
        assert registry.exists("syn-allow")
        by_name = _build_instance_tools("syn-allow")
        got = _upgrade_names(by_name)
        assert got == UPGRADE_TOOL_NAMES, (
            f"tools.allow=[system_upgrade] must resolve all 4, got {got}"
        )

    def test_allow_single_tool_name_grants_only_that_tool(
        self, tmp_path: Path, registry_for
    ) -> None:
        """An individual tool name in allow passes through WITHOUT expanding
        the whole category (resolve_tool_filter semantics: category names
        expand, individual names don't)."""
        _stage_synthetic_agent(
            tmp_path, "syn-one-tool", {"allow": ["bash", "release_info"]}
        )
        agents_dir = tmp_path / "agents"
        registry = registry_for(agents_dir)
        assert registry.exists("syn-one-tool")
        by_name = _build_instance_tools("syn-one-tool")
        assert _upgrade_names(by_name) == {"release_info"}

    def test_without_allow_entry_resolves_none(
        self, tmp_path: Path, registry_for
    ) -> None:
        _stage_synthetic_agent(
            tmp_path, "syn-none", {"allow": ["bash", "filesystem", "time", "help"]}
        )
        registry_for(tmp_path / "agents")
        by_name = _build_instance_tools("syn-none")
        assert _upgrade_names(by_name) == set(), (
            "agent without a system_upgrade allow entry must not see the tools"
        )

    def test_empty_allow_default_deny_rsr16(
        self, tmp_path: Path, registry_for
    ) -> None:
        """R-SR16: an EMPTY allow list means "every non-privileged category"
        — the privileged system_upgrade category is NEVER default-granted
        (watcher-like agent; the review-minor-#3 functional gap)."""
        _stage_synthetic_agent(tmp_path, "syn-empty-allow", {"allow": []})
        registry = registry_for(tmp_path / "agents")
        assert registry.exists("syn-empty-allow")
        by_name = _build_instance_tools("syn-empty-allow")
        assert _upgrade_names(by_name) == set(), (
            "empty-allow agent default-granted the privileged system_upgrade "
            "category — R-SR16 regression"
        )
        # …but the agent still gets the ordinary categories (the exclusion
        # is scoped to privileged categories only, not a blanket deny).
        assert "bash" in by_name or "time" in by_name

    def test_no_tools_config_at_all_default_deny_rsr16(
        self, tmp_path: Path, registry_for
    ) -> None:
        """The other default-allow path: tools config entirely ABSENT — the
        strip must apply there too (defense-in-depth)."""
        _stage_synthetic_agent(tmp_path, "syn-no-tools", None)
        # tools: null in meta
        meta_path = tmp_path / "agents" / "syn-no-tools" / "meta.json"
        meta = json.loads(meta_path.read_text())
        meta["tools"] = None
        meta_path.write_text(json.dumps(meta))
        registry_for(tmp_path / "agents")
        by_name = _build_instance_tools("syn-no-tools")
        assert _upgrade_names(by_name) == set()

    def test_deny_wins_over_allow(self, tmp_path: Path, registry_for) -> None:
        _stage_synthetic_agent(
            tmp_path,
            "syn-deny",
            {"allow": [UPGRADE_CATEGORY], "deny": [UPGRADE_CATEGORY]},
        )
        registry_for(tmp_path / "agents")
        by_name = _build_instance_tools("syn-deny")
        assert _upgrade_names(by_name) == set(), "deny must strip the category"

    def test_deny_single_tool_strips_that_tool_only(
        self, tmp_path: Path, registry_for
    ) -> None:
        """deny=["release_info"] (an individual tool name — NOT the category
        key) strips only that tool; the category-named deny in the test
        above expands to all 4."""
        _stage_synthetic_agent(
            tmp_path,
            "syn-deny-one",
            {"allow": [UPGRADE_CATEGORY], "deny": ["release_info"]},
        )
        registry_for(tmp_path / "agents")
        by_name = _build_instance_tools("syn-deny-one")
        assert _upgrade_names(by_name) == UPGRADE_TOOL_NAMES - {"release_info"}


# ── Real-meta resolution (ari + non-allow agents) ────────────────────────────


class TestRealAgentResolution:
    @pytest.fixture
    def real_registry(self, monkeypatch: pytest.MonkeyPatch) -> AgentRegistry:
        registry = AgentRegistry(REPO_ROOT / "agents")
        registry.discover()
        monkeypatch.setattr(dr, "_registry", registry)
        return registry

    def test_ari_real_meta_resolves_all_four(
        self, real_registry: AgentRegistry
    ) -> None:
        """ari's REAL meta.json carries the category (T3) — resolved through
        the get_version/get_resolved convention."""
        meta = real_registry.get_version("ari", None) or real_registry.get_resolved("ari")
        assert meta is not None
        assert UPGRADE_CATEGORY in meta.tools.allow
        by_name = _build_instance_tools("ari")
        assert _upgrade_names(by_name) == UPGRADE_TOOL_NAMES

    # 2026-12-26 (jober-retire lane — Emperor directive): the ``jober``
    # meta was deleted with the agent, so it drops out of the real-registry
    # non-allow roster.
    @pytest.mark.parametrize("agent_id", ["worker", "watcher"])
    def test_non_allow_agents_resolve_none(
        self, real_registry: AgentRegistry, agent_id: str
    ) -> None:
        meta = (
            real_registry.get_version(agent_id, None)
            or real_registry.get_resolved(agent_id)
        )
        assert meta is not None, f"{agent_id} must exist in the real registry"
        allow = meta.tools.allow if meta.tools else []
        assert UPGRADE_CATEGORY not in allow and not (
            set(allow) & UPGRADE_TOOL_NAMES
        ), f"{agent_id} unexpectedly allow-lists system_upgrade"
        by_name = _build_instance_tools(agent_id)
        assert _upgrade_names(by_name) == set()


# ── Docs paths mirror the execution side (no docs leak) ─────────────────────


class TestDocsDefaultDeny:
    """The help/loader docs carry-in must not advertise privileged tools to
    agents that cannot call them (the system-prompt side of R-SR16)."""

    @pytest.fixture(autouse=True)
    def _ensure_upgrade_category_populated(self):
        """Make this class's process-global registry reads deterministic.

        The 4 ``system_upgrade`` tools are factory-created — they are NOT
        import-time registered, so ``_tool_metadata`` (the process-global
        singleton behind ``list_tools_by_category()``) only carries the
        category after some test in THIS pytest worker has run the REAL
        ``create_instance_tools()`` end-of-build
        ``scan_tools_for_full_docs(tools)`` (``daemon/tools/instance.py``,
        unpatched). Under ``-n auto`` the dynamic scheduler can land this
        class on a worker whose predecessors never did (the two-file
        suite reads the singleton directly; solo runs only pass because
        ``TestFunctionalRegistration`` happens to precede it in file
        order) — manifesting as ``KeyError: 'system_upgrade'`` /
        category-name-as-literal-tool leakage. Observed 2026-09-05 as the
        branch-correlated ``regression_unit_tools`` 2/4 flake
        (feature/fix-revive-guard-scope round 3): the branch's added
        instance-tools tests shifted the worker fill, exposing the latent
        missing-isolation defect; nothing was mutated.

        Fix: probe the singleton and, when the category is absent, run
        ONE real factory build (the same mechanism
        ``TestFunctionalRegistration`` uses) so the canonical entries
        exist before any read. Idempotent + additive — the entries are
        byte-identical to what production boot writes
        (``validate_tool_configs`` / ``_ensure_tool_metadata_populated``),
        so leaving them populated matches a booted daemon and needs no
        teardown.
        """
        from daemon.tools._tool_registry import list_tools_by_category

        if UPGRADE_CATEGORY not in list_tools_by_category():
            _build_instance_tools("docs-default-deny-bootstrap")
        assert UPGRADE_CATEGORY in list_tools_by_category(), (
            "system_upgrade category must be registered in the global "
            "_tool_metadata singleton after a real factory build"
        )

    @pytest.fixture
    def staged(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        def _stage(agent_id: str, tools_cfg: dict | None) -> None:
            _stage_synthetic_agent(tmp_path, agent_id, tools_cfg)
            # Redirect the registry boot path's agents-dir resolution.
            monkeypatch.setattr(dr, "__file__", str(tmp_path / "daemon" / "registry.py"))
            monkeypatch.setattr(dr, "_registry", None)

        (tmp_path / "daemon").mkdir(exist_ok=True)
        return _stage

    def test_empty_allow_agent_no_docs_leak(self, staged) -> None:
        from daemon.loader import load_tools_doc_for_agent
        from daemon.tools.help import _get_allowed_tools

        staged("docs-empty-allow", {"allow": []})
        allowed = _get_allowed_tools("docs-empty-allow")
        assert allowed is not None  # the None path became the non-privileged set
        assert set(allowed) & UPGRADE_TOOL_NAMES == set()
        doc = load_tools_doc_for_agent("docs-empty-allow")
        for leaked in (
            "system_upgrade",
            "system_restart",
            "release_info",
            "upgrade_status",
        ):
            assert leaked not in doc, f"docs leak: {leaked} advertised to empty-allow agent"

    def test_allow_agent_docs_include_category(self, staged) -> None:
        from daemon.loader import load_tools_doc_for_agent
        from daemon.tools.help import _get_allowed_tools

        staged("docs-allow", {"allow": [UPGRADE_CATEGORY]})
        allowed = _get_allowed_tools("docs-allow")
        assert UPGRADE_TOOL_NAMES <= set(allowed)
        doc = load_tools_doc_for_agent("docs-allow")
        for name in sorted(UPGRADE_TOOL_NAMES):
            assert name in doc, f"allowed agent's docs must include {name}"

    def test_default_documented_tools_excludes_privileged(self) -> None:
        from daemon.tools.help import _default_documented_tools

        universe = _default_documented_tools(None)
        assert set(universe) & UPGRADE_TOOL_NAMES == set()
        # …while the full registry DOES know the tools (the exclusion is the
        # privileged-category strip, not ignorance of the category).
        from daemon.tools._tool_registry import list_tools_by_category

        assert set(list_tools_by_category()[UPGRADE_CATEGORY]) == UPGRADE_TOOL_NAMES
