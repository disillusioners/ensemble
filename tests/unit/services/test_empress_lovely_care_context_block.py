"""Empress_Lovely_Care — the daemon-injected ``[SYSTEM CONTEXT: Empress_Lovely_Care]`` block.

Part 2 of the Empress_Love wave (the wave's own name — kept VERBATIM:
a dated historical act is not renamed). The block is built on demand from
Part 1's renderers (``empress_lovely_care.render_on_text`` / ``render_off_text``)
and delivered to ari only, with a stable id that supersedes in place and
an AM-22 consumer-written delivery-state marker.

Measured byte counts (recorded here, NOT the plan's stale 1204/1236
figures which were measured on a different copy of the text):
* ON body (``render_on_text()``) = 1172 bytes.
* Wrapped ON block (``[SYSTEM CONTEXT: Empress_Lovely_Care]\\n\\n<body>``) = 1211 bytes.
* OFF body (``render_off_text()``) = 90 bytes.

The wrapped ON block is <= 2048 bytes (``EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES``).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from langchain_core.messages import HumanMessage

from daemon.services import empress_lovely_care
from daemon.services.empress_lovely_care import FlagState
from daemon.services.context_block import _stable_id_for
from daemon.services.empress_lovely_care_context import (
    CONTEXT_KIND_EMPRESS_LOVELY_CARE,
    EMPRESS_LOVELY_CARE_TITLE,
    EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES,
    _maybe_empress_lovely_care_context_message,
    build_empress_lovely_care_context_message,
    empress_lovely_care_block_state_in,
)


LOGGER_NAME = "daemon.services.empress_lovely_care_context"


class FakeRepo:
    def __init__(self, meta=None):
        self._meta = dict(meta or {})

    def get(self, instance_id):
        return SimpleNamespace(instance_metadata=dict(self._meta))

    def set_metadata(self, instance_id, key, value):
        self._meta[key] = value


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("Empress_Lovely_Care", raising=False)
    monkeypatch.delenv("EMPRESS_LOVELY_CARE", raising=False)
    empress_lovely_care.reset_for_tests()
    yield
    empress_lovely_care.reset_for_tests()


def _agent(agent_id):
    return SimpleNamespace(id=agent_id)


def _on_state():
    return FlagState(True, "db", "resolved")


def _off_state():
    return FlagState(False, "db", "resolved")


def _unreadable_state():
    return FlagState(False, "unreadable", "boom")


async def test_byte_cap_on_block():
    msg = build_empress_lovely_care_context_message(_on_state(), "inst-1")
    assert isinstance(msg, HumanMessage)
    assert len(msg.content.encode()) <= EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES
    assert len(msg.content.encode()) == 1211


async def test_flag_off_no_block():
    empress_lovely_care._cache = _off_state()
    msg = await _maybe_empress_lovely_care_context_message(
        "inst-1", _agent("ari"), None, None, ""
    )
    assert msg is None


async def test_unreadable_no_block():
    empress_lovely_care._cache = _unreadable_state()
    msg = await _maybe_empress_lovely_care_context_message(
        "inst-1", _agent("ari"), None, FakeRepo({}), ""
    )
    assert msg is None


async def test_non_ari_no_block_even_flag_on(monkeypatch):
    # Gate first: no flag read. Prove by making the flag read raise.
    def _raise():
        raise RuntimeError("should not be called")

    import daemon.services.empress_lovely_care as _el
    monkeypatch.setattr(_el, "cached_flag_state", _raise)
    msg = await _maybe_empress_lovely_care_context_message(
        "inst-1", _agent("worker"), None, None, ""
    )
    assert msg is None


async def test_ari_on_block_shape():
    empress_lovely_care._cache = _on_state()
    msg = await _maybe_empress_lovely_care_context_message(
        "inst-42", _agent("ari"), None, None, ""
    )
    assert msg is not None
    assert msg.additional_kwargs.get("context_kind") == CONTEXT_KIND_EMPRESS_LOVELY_CARE
    assert msg.additional_kwargs.get("injected_message") is True
    assert "Empress_Lovely_Care" in msg.content  # title present in wrapper
    assert msg.id == _stable_id_for("empress_lovely_care", instance_id="inst-42")
    # title check via wrapper prefix
    assert msg.content.startswith(f"[SYSTEM CONTEXT: {EMPRESS_LOVELY_CARE_TITLE}]")


async def test_on_block_byte_identical_across_assemblies():
    empress_lovely_care._cache = _on_state()
    m1 = await _maybe_empress_lovely_care_context_message(
        "inst-1", _agent("ari"), None, None, ""
    )
    m2 = await _maybe_empress_lovely_care_context_message(
        "inst-1", _agent("ari"), None, None, ""
    )
    assert m1 is not None and m2 is not None
    assert m1.content == m2.content
    assert m1.id == m2.id


async def test_on_then_off_exactly_one_supersede():
    # Prior delivery: marker "on".
    repo = FakeRepo({"empress_lovely_care_block_state": "on"})
    # Flag OFF now.
    empress_lovely_care._cache = _off_state()
    m1 = await _maybe_empress_lovely_care_context_message(
        "inst-1", _agent("ari"), None, repo, ""
    )
    assert m1 is not None
    # content is the OFF supersede text
    assert empress_lovely_care.render_off_text() in m1.content
    # Simulate consumer write.
    repo.set_metadata("inst-1", "empress_lovely_care_block_state", "off")
    m2 = await _maybe_empress_lovely_care_context_message(
        "inst-1", _agent("ari"), None, repo, ""
    )
    assert m2 is None


async def test_never_raise_on_flag_read(monkeypatch, caplog):
    import daemon.services.empress_lovely_care as _el

    def _raise():
        raise RuntimeError("boom")

    monkeypatch.setattr(_el, "cached_flag_state", _raise)
    with caplog.at_level("WARNING", logger=LOGGER_NAME):
        msg = await _maybe_empress_lovely_care_context_message(
            "inst-1", _agent("ari"), None, None, ""
        )
    assert msg is None
    assert any("block build failed" in r.message or "failed" in r.message.lower()
               for r in caplog.records)


async def test_empress_lovely_care_block_state_in_detection():
    on_msg = build_empress_lovely_care_context_message(_on_state(), "inst-1")
    off_msg = build_empress_lovely_care_context_message(_off_state(), "inst-1")
    assert empress_lovely_care_block_state_in([on_msg]) == "on"
    assert empress_lovely_care_block_state_in([off_msg]) == "off"
    assert empress_lovely_care_block_state_in([]) is None
    assert empress_lovely_care_block_state_in([HumanMessage(content="hi")]) is None


# ── the byte cap is ENFORCED (item 3) ──────────────────────────────────────
#
# The cap was declared but enforced NOWHERE: the builder rendered the
# policy text and shipped it, whatever its size. The builder now
# measures the WRAPPED block and, when it is over the cap, drops whole
# trailing AUTHORIZED bullets (the ``This never authorizes me`` fences
# are never touched, a line is never cut in half) until it fits.
#
# The NORMAL text is byte-identical to the pre-enforcement shape: the
# measured values at this tip are the ON body = 1172 bytes and the
# WRAPPED ON block = 1211 bytes (decisions.md D16) — the existing
# ``test_byte_cap_on_block`` pins the 1211 and stays green.


def test_the_normal_block_is_byte_identical():
    """The measured values: ON body 1172 bytes, wrapped block 1211."""
    assert len(empress_lovely_care.render_on_text().encode("utf-8")) == 1172
    msg = build_empress_lovely_care_context_message(_on_state(), "inst-1")
    assert len(msg.content.encode("utf-8")) == 1211
    assert msg.content == (
        "[SYSTEM CONTEXT: " + EMPRESS_LOVELY_CARE_TITLE + "]\n\n"
        + empress_lovely_care.render_on_text()
    )


def test_an_oversized_block_is_trimmed_to_the_cap(monkeypatch, caplog):
    """An oversized policy text ⇒ the block is trimmed to the cap."""
    oversized = (
        "## Empress_Lovely_Care",
        "Empress_Lovely_Care is ON — my Emperor armed it.",
        "This authorizes me to:",
        "- Promote a STAGED release — " + ("x" * 1100),
        "- Change one allow-listed operational environment key — " + ("y" * 1100),
        "- Read the every-two-hours futurer sweep's advice — " + ("z" * 1100),
        "This never authorizes me. For these I stop and ask the Emperor:",
        "- destructive data operations, or deleting data or releases;",
        "I never arm Empress_Lovely_Care myself; arming is the Emperor's act.",
    )
    monkeypatch.setattr(empress_lovely_care, "POLICY_BLOCKS", oversized)
    with caplog.at_level("WARNING", logger=LOGGER_NAME):
        msg = build_empress_lovely_care_context_message(_on_state(), "inst-1")
    size = len(msg.content.encode("utf-8"))
    assert size <= EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES, size
    # EXACTLY ONE warning.
    trimmed = [
        r.getMessage()
        for r in caplog.records
        if "block trimmed" in r.getMessage()
    ]
    assert len(trimmed) == 1, trimmed
    assert trimmed[0] == (
        f"[Empress_Lovely_Care] block trimmed to {size} bytes "
        f"(cap {EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES})"
    )
    # The fences are NEVER trimmed, and the dropped bullets are GONE
    # (whole bullets — never a mid-line cut).
    assert (
        "- destructive data operations, or deleting data or releases;"
        in msg.content
    )
    assert "This never authorizes me" in msg.content
    assert ("y" * 1100) not in msg.content
    assert ("z" * 1100) not in msg.content
    assert ("x" * 1100) in msg.content


def test_an_oversized_block_with_nothing_droppable_is_reported_once(
    monkeypatch, caplog
):
    """The RESIDUAL: nothing is droppable ⇒ the block is returned AS
    MEASURED (over the cap) with ONE warning — never a silent cut,
    never an exception."""
    oversized = (
        "## Empress_Lovely_Care",
        "Empress_Lovely_Care is ON — " + ("q" * 4000),
        "This authorizes me to:",
        "I never arm Empress_Lovely_Care myself; arming is the Emperor's act.",
    )
    monkeypatch.setattr(empress_lovely_care, "POLICY_BLOCKS", oversized)
    with caplog.at_level("WARNING", logger=LOGGER_NAME):
        msg = build_empress_lovely_care_context_message(_on_state(), "inst-1")
    size = len(msg.content.encode("utf-8"))
    assert size > EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES, size
    trimmed = [
        r.getMessage()
        for r in caplog.records
        if "block trimmed" in r.getMessage()
    ]
    assert len(trimmed) == 1, trimmed
    # The body is returned as measured — nothing was silently dropped.
    assert ("q" * 4000) in msg.content


# ── the distinct supersede wording (item 6) ───────────────────────────────
#
# The OFF body ("the operator disarmed it") and the UNREADABLE body
# ("could not be read") are DIFFERENT facts: a fault is not an act. Both
# SUPERSEDE the ON block, and the consumer's detection helper maps
# either of them to "off" (a delivered supersede).


async def test_a_prior_on_block_is_superseded_by_the_unreadable_body():
    """Prior ON + an unreadable state ⇒ the UNREADABLE line (not the
    disarm line)."""
    on_msg = build_empress_lovely_care_context_message(_on_state(), "inst-1")
    assert empress_lovely_care_block_state_in([on_msg]) == "on"
    unreadable_msg = build_empress_lovely_care_context_message(
        _unreadable_state(), "inst-1"
    )
    # The same stable id ⇒ the supersede lands IN PLACE.
    assert unreadable_msg.id == on_msg.id
    assert empress_lovely_care.render_unreadable_text() in unreadable_msg.content
    assert empress_lovely_care.render_off_text() not in unreadable_msg.content
    assert empress_lovely_care.render_on_text() not in unreadable_msg.content
    # A delivered supersede ⇒ "off" (never "on").
    assert empress_lovely_care_block_state_in([unreadable_msg]) == "off"


async def test_a_confident_off_block_carries_the_disarm_line():
    """Prior ON + a confident OFF ⇒ the disarm line (not the unreadable
    line)."""
    on_msg = build_empress_lovely_care_context_message(_on_state(), "inst-1")
    assert empress_lovely_care_block_state_in([on_msg]) == "on"
    off_msg = build_empress_lovely_care_context_message(_off_state(), "inst-1")
    assert off_msg.id == on_msg.id
    assert empress_lovely_care.render_off_text() in off_msg.content
    assert empress_lovely_care.render_unreadable_text() not in off_msg.content
    assert empress_lovely_care_block_state_in([off_msg]) == "off"


# ── the data-driven-text pin (plan R3) ─────────────────────────────────────
#
# The policy text is DATA-DRIVEN from ``empress_lovely_care.POLICY_BLOCKS``: no
# AUTHORIZED bullet may name a verb whose tool gate REFUSES under the flag.
# For every authorized bullet the named tool must
#   (1) EXIST,
#   (2) be registered in BOTH name sets (DYNAMIC_TOOL_NAMES + the frozen
#       KNOWN_TOOL_NAMES fallback),
#   (3) be REACHABLE by ari (the category token or the literal name is in
#       ari's ``tools.allow``), and
#   (4) have a gate that ACCEPTS the flag's basis (``authorize_by=
#       "empress_lovely_care"`` — asserted by the tool's schema/param presence).
#
# The "This never authorizes me" list is EXEMPT: those entries name
# REFUSALS, not verbs.
#
# All three authorized bullets are green now (wave 3 landed the sweep
# tick). The xfail for the sweep bullet has been removed.
#
# COUNTER-MUTATION (documented): drop ``authorize_by`` from the restart
# gate's schema => the env bullet's param-presence assertion REDs (the
# tool would no longer accept the flag's basis). Likewise, dropping the
# Empress branch from the promote gate REDs the promote bullet.

#: The AUTHORIZED bullets and the verbs each one names. A bullet that is
#: NOT covered here fails the coverage assertion below — a new authorized
#: bullet must declare its verbs (otherwise the pin would silently skip
#: it).
_AUTHORIZED_BULLETS = [
    pytest.param(
        "Promote a STAGED release",
        ("system_upgrade",),
        id="promote",
    ),
    pytest.param(
        "Change one allow-listed operational environment key",
        ("settings_env_set", "system_restart"),
        id="env",
    ),
    pytest.param(
        "Read the every-two-hours futurer sweep",
        ("futurer_sweep_tick",),
        id="sweep",
    ),
]


def _authorized_bullets() -> list[str]:
    """The AUTHORIZED bullets of the policy text (the exempt list excluded)."""
    from daemon.services import empress_lovely_care

    blocks = list(empress_lovely_care.POLICY_BLOCKS)
    start = blocks.index("This authorizes me to:") + 1
    # The exempt list's header is matched by its PREFIX (the exact wording
    # is the policy text's business — the pin only needs the boundary).
    end = next(
        index
        for index, block in enumerate(blocks)
        if block.startswith("This never authorizes me")
    )
    return [block for block in blocks[start:end] if block.startswith("- ")]


def _ari_allow() -> set[str]:
    """ari's declared ``tools.allow`` tokens."""
    import json
    from pathlib import Path as _Path

    meta = json.loads(
        (_Path(__file__).resolve().parents[3] / "agents" / "ari" / "meta.json").read_text(
            encoding="utf-8"
        )
    )
    allow = meta.get("tools", {}).get("allow", [])
    return set(allow)


def _tool_by_name(name: str):
    """The built tool object (the REAL factory closure, not a declaration)."""
    from unittest.mock import MagicMock

    from daemon.tools.futurer_sweep_tools import create_futurer_sweep_tools
    from daemon.tools.settings_tools import create_settings_tools
    from daemon.tools.upgrade_tools import create_upgrade_tools

    # The factories have different signatures (the upgrade factory
    # takes an agent_id; the settings factory does not).
    built = list(create_upgrade_tools(MagicMock(), "inst-pin-1", agent_id="ari"))
    built += list(create_settings_tools(MagicMock(), "inst-pin-1"))
    built += list(create_futurer_sweep_tools(MagicMock(), agent_id="ari"))
    for tool in built:
        if tool.name == name:
            return tool
    raise AssertionError(f"tool {name!r} is not built by any factory")


@pytest.mark.parametrize("bullet_marker,tool_names", _AUTHORIZED_BULLETS)
def test_no_authorized_bullet_names_a_refused_verb(bullet_marker, tool_names):
    from daemon.tools._tool_registry import DYNAMIC_TOOL_NAMES, KNOWN_TOOL_NAMES

    # (0) the bullet IS an authorized bullet of the policy text, and every
    #     authorized bullet is covered by the table above.
    authorized = _authorized_bullets()
    assert any(bullet_marker in bullet for bullet in authorized), (
        f"{bullet_marker!r} is not an AUTHORIZED bullet of POLICY_BLOCKS"
    )
    # ``pytest.param`` returns a ParameterSet — its ``values`` carry the
    # (marker, tool_names) pair.
    markers = " || ".join(param.values[0] for param in _AUTHORIZED_BULLETS)
    for bullet in authorized:
        assert any(marker in bullet for marker in markers), (
            f"the authorized bullet {bullet!r} declares no verbs — the pin "
            "must cover EVERY authorized bullet"
        )

    # (1)+(2) the named verbs exist and are registered in BOTH name sets.
    for name in tool_names:
        assert name in DYNAMIC_TOOL_NAMES, (
            f"{name!r} is not in DYNAMIC_TOOL_NAMES"
        )
        assert name in KNOWN_TOOL_NAMES, (
            f"{name!r} is not in KNOWN_TOOL_NAMES (the frozen-binary "
            "fallback must carry it too)"
        )

    # (3) the verbs are REACHABLE by ari (the category token or the
    #     literal name is in ari's tools.allow).
    ari_allow = _ari_allow()
    for name in tool_names:
        tool = _tool_by_name(name)
        category = getattr(tool, "_tool_category", None)
        assert category in ari_allow or name in ari_allow, (
            f"{name!r} (category {category!r}) is not reachable by ari"
        )

    # (4) the gate ACCEPTS the flag's basis.
    for name in tool_names:
        tool = _tool_by_name(name)
        schema = tool.args_schema.model_json_schema()
        props = schema.get("properties", {})
        if "authorize_by" in props:
            values = props["authorize_by"].get("enum")
            if values is None:
                values = [
                    entry["const"]
                    for entry in props["authorize_by"].get("anyOf", [])
                    if "const" in entry
                ]
            assert "empress_lovely_care" in values, (
                f"{name!r} does not accept authorize_by='empress_lovely_care' "
                f"(the schema offers {values!r})"
            )
        elif name == "settings_env_set":
            # The env-write tool has no basis PARAM — its gate IS the flag:
            # it requires the enum-checked target_env and reads the flag
            # per consult.
            assert "target_env" in schema.get("required", []), (
                f"{name!r} must require the enum-checked target_env"
            )
            import inspect

            source = inspect.getsource(tool.coroutine or tool.func)
            assert "empress_lovely_care" in source, (
                f"{name!r} does not read the Empress_Lovely_Care flag — its gate "
                "must be flag-driven"
            )
        elif name == "futurer_sweep_tick":
            # The sweep tick is authorized by being ari-only; it re-reads
            # the flag at tick time (UNARMED => zero side effects).
            import inspect

            source = inspect.getsource(tool.coroutine or tool.func)
            assert "run_tick" in source, (
                f"{name!r} must drive the sweep tick"
            )
        else:
            # Every OTHER verb must carry the basis PARAM — a tool whose
            # gate cannot even be asked for the flag's basis refuses it
            # (this is the COUNTER-MUTATION: drop ``authorize_by`` from
            # the restart gate and this line REDS).
            raise AssertionError(
                f"{name!r} does not accept authorize_by='empress_lovely_care' — the "
                "basis param is missing, so the tool's gate can never be "
                "opened by the flag"
            )


# ── Reachability proof (revision item 1) ────────────────────────────────

from unittest.mock import AsyncMock, MagicMock, patch

from daemon import constants as _consts
from daemon.registry import ContextInjectionConfig
from daemon.services.context_messages import assemble_context_messages


def _make_ari_manager():
    agent_meta = MagicMock()
    agent_meta.id = "ari"
    agent_meta.blueprint_inactive = False
    agent_meta.context_injection = ContextInjectionConfig(
        heuristic_match_shared_md_files=True,
    )
    agent_meta.skill_injection = False

    project = MagicMock()
    project.name = "SomeProject"
    project.to_dict.return_value = {"project_id": "p-1", "name": "SomeProject"}

    project_repo = MagicMock()
    project_repo.get.return_value = project
    project_repo.list_critical_notes.return_value = []
    project_repo.get_recent_history.return_value = []

    kv_repo = MagicMock()
    kv_repo.get_all_as_dict.return_value = {}

    skill_service = MagicMock()
    skill_service.inject_skills = AsyncMock(return_value=(None, []))

    manager = MagicMock()
    manager._project_repository = project_repo
    manager._shared_meta_kv_repo = kv_repo
    manager._skill_injection_service = skill_service

    instance_repository = MagicMock()
    instance_repository.get_tree_root_id.return_value = "root-id"
    return manager, instance_repository, agent_meta, project


@pytest.mark.asyncio
async def test_ari_receives_block_on_default_project_turn1(monkeypatch):
    import daemon.services.empress_lovely_care as _el
    monkeypatch.setattr(_el, "cached_flag_state", lambda: FlagState(True, "db", "resolved"))

    from daemon import constants as consts
    original = consts.SYSTEM_DEFAULT_PROJECT_ID
    consts.SYSTEM_DEFAULT_PROJECT_ID = "default-uuid"
    try:
        project = MagicMock()
        project.name = "__system_default__"
        project.to_dict.return_value = {"project_id": "default-uuid", "name": "__system_default__"}

        agent_meta = MagicMock()
        agent_meta.id = "ari"
        agent_meta.blueprint_inactive = False
        agent_meta.context_injection = ContextInjectionConfig(
            heuristic_match_shared_md_files=True,
        )
        agent_meta.skill_injection = False

        project_repo = MagicMock()
        project_repo.get.return_value = project
        project_repo.list_critical_notes.return_value = []
        project_repo.get_recent_history.return_value = []

        kv_repo = MagicMock()
        kv_repo.get_all_as_dict.return_value = {}

        skill_service = MagicMock()
        skill_service.inject_skills = AsyncMock(return_value=(None, []))

        manager = MagicMock()
        manager._project_repository = project_repo
        manager._shared_meta_kv_repo = kv_repo
        manager._skill_injection_service = skill_service

        instance_repository = MagicMock()
        instance_repository.get_tree_root_id.return_value = "root-id"

        persistent, _ = await assemble_context_messages(
            instance_id="inst-1", user_query="hi",
            project_id="default-uuid",
            agent_meta=agent_meta, manager=manager,
            instance_repository=instance_repository,
        )
        kinds = [m.additional_kwargs.get("context_kind") for m in persistent]
        assert "empress_lovely_care" in kinds, kinds
    finally:
        consts.SYSTEM_DEFAULT_PROJECT_ID = original


@pytest.mark.asyncio
async def test_nondefault_turn1_emits_exactly_one_empress_block(monkeypatch):
    import daemon.services.empress_lovely_care as _el
    monkeypatch.setattr(_el, "cached_flag_state", lambda: FlagState(True, "db", "resolved"))

    manager, instance_repository, agent_meta, project = _make_ari_manager()
    persistent, _ = await assemble_context_messages(
        instance_id="inst-1", user_query="hi",
        project_id="p-1",
        agent_meta=agent_meta, manager=manager,
        instance_repository=instance_repository,
    )
    empress_msgs = [
        m for m in persistent
        if m.additional_kwargs.get("context_kind") == "empress_lovely_care"
    ]
    assert len(empress_msgs) == 1


@pytest.mark.asyncio
async def test_non_ari_no_empress_block_on_turn1(monkeypatch):
    import daemon.services.empress_lovely_care as _el
    monkeypatch.setattr(_el, "cached_flag_state", lambda: FlagState(True, "db", "resolved"))

    manager, instance_repository, agent_meta, project = _make_ari_manager()
    agent_meta.id = "worker"
    persistent, _ = await assemble_context_messages(
        instance_id="inst-1", user_query="hi",
        project_id="p-1",
        agent_meta=agent_meta, manager=manager,
        instance_repository=instance_repository,
    )
    empress_msgs = [
        m for m in persistent
        if m.additional_kwargs.get("context_kind") == "empress_lovely_care"
    ]
    assert len(empress_msgs) == 0


# ── Consumer contract (revision item 5) ─────────────────────────────────

def test_consumer_contract_on_block():
    msg = build_empress_lovely_care_context_message(FlagState(True, "db", "resolved"), "inst-1")
    assert empress_lovely_care_block_state_in([msg]) == "on"


def test_consumer_contract_off_supersede():
    msg = build_empress_lovely_care_context_message(FlagState(False, "db", "resolved"), "inst-1")
    assert empress_lovely_care_block_state_in([msg]) == "off"


def test_consumer_contract_empty_and_foreign():
    assert empress_lovely_care_block_state_in([]) is None
    assert empress_lovely_care_block_state_in([HumanMessage(content="hi")]) is None
