"""Registration + property pins for the D13 ONE-TIME CLEANUP CENSUS
(chat-bound instance lifecycle, plan §12.6 P1–P7).

The census SHIPS as (a) an ADVISORY ``supersession-census`` detector
inside ``instance_health`` (daemon/tools/instance_read.py, ari-only) and
(b) ONE explicit, audited retire act ``instance_retire``
(daemon/tools/instance_ops.py, ``create_instance_retire_tools``) under a
NEW PRIVILEGED tool category ``supersession-census`` whose holder set is
``ari`` EXACTLY (plan §12.2 / decisions.md D-46).

THE ENTITLEMENT ROUTE (the house two-layer rule): the category is
PRIVILEGED (never default-granted) AND every body calls the ONE shared
helper ``_is_supersession_census_authorized`` (a literal tool name in an
allow list bypasses the category gate, so the body gate is required too).

THE PINS (plan §12.6 — each GREEN at head, RED at base; the base export
lacks the whole surface, so a collection error is the RED):

* P1 — the act is registered and its dry-run default is TRUE.
* P2 — the census (dry-run) mutates NOTHING: no audit row, no release.
* P3 — the census output carries NO ``kind=`` token (the forbidden token
  kept WHOLE in ``FORBIDDEN_TOKEN`` and its strict prefix scanned).
* P4 — the APPLY output carries ``kind=instance-supersede`` as the FINAL
  non-empty, UNINDENTED line (the second actor's parser: ``rstrip()``
  with no ``lstrip``, so an indented token is invisible forever).
* P5 — the classification is ADVISORY: the census writes no row, and the
  act's dry-run preview reports the SAME class it would act on.
* P6 — the census is ari-only (the body gate refuses a non-ari agent).
* P7 — the registration seam + the append-only PACKS.md row (+ AC6:
  the vocab/artifact pair is 15/72 — ``VOCABULARY_VERSION == 15`` and
  the artifact ``count == 72``; the historical 13/69 pair green at the
  Empress_Love lane base moved WITH the 2026-12-26 Part 4 bump, the
  NON-privileged ``futurer-history`` + ``futurer-sweep`` categories;
  14 → 15 / 71 → 72 is the v0.33.8 futurer consult-bundle cut,
  2027-01-01 — the NON-privileged ``futurer-bundle`` category).

NO DB, NO NETWORK, NO DAEMON BOOT: every behavioural leg patches the
service seams and drives the tool through ``ainvoke``.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from daemon.checkpoint_metrics import VOCABULARY_VERSION, tool_category_artifact_path
from daemon.tools import instance_ops as io
from daemon.tools import instance_read as ir
from daemon.tools._tool_registry import (
    CATEGORY_MODULES,
    DYNAMIC_TOOL_NAMES,
    KNOWN_TOOL_NAMES,
    PRIVILEGED_TOOL_CATEGORIES,
)
from daemon.tools.instance_ops import InstanceRetireInput, create_instance_retire_tools
from daemon.tools.supersession_census_auth import (
    SUPERSESSION_CENSUS_AGENTS,
    SUPERSESSION_CENSUS_CATEGORY,
    _is_supersession_census_authorized,
)
from daemon.services.supersession import StandingDutyClassification

REPO_ROOT = Path(__file__).resolve().parents[3]

CATEGORY = "supersession-census"
TOOL_NAME = "instance_retire"
DETECTOR_NAME = "supersession-census"

#: The forbidden token, kept WHOLE (>= token length) so a prefix scan is
#: non-vacuous (§12.6 pre-ship hygiene).
FORBIDDEN_TOKEN = "kind=instance-supersede"
#: A STRICT prefix of the forbidden token — a truncated token must not
#: slip through a prefix-only scan.
FORBIDDEN_PREFIX = "kind=instance"


# ── a minimal fake audit ledger (the only writer the act touches) ──────


class _FakeAudit:
    def __init__(self) -> None:
        self.writes: list[dict] = []
        self.refusals: list[dict] = []
        self.settles: list[tuple] = []

    def count_committed_supersedes(self, *, actor_instance_id=None, hours=24):
        return 0

    def write_audit_ahead(self, **kw):
        self.writes.append(kw)
        return "row-1"

    def settle_audit(self, row_id, outcome, error_message=None, after=None):
        self.settles.append((row_id, outcome, after))

    def write_refusal(self, **kw):
        self.refusals.append(kw)
        return "ref-1"


def _tool(agent_id: str):
    manager = SimpleNamespace(
        engine=object(),
        _instance_repository=None,
        _settings_service=None,
    )
    tools = create_instance_retire_tools(
        manager, current_instance_id="caller-1", agent_id=agent_id
    )
    return tools[0], manager


def _patch_seams(
    monkeypatch,
    *,
    classification: StandingDutyClassification,
    d12: dict,
    info: dict,
    audit: _FakeAudit,
    teardown_calls: list,
    receipts: list[dict] | None = None,
):
    async def _resolve(manager, instance_id):
        return "target-1"

    def _state(manager, instance_id):
        return info

    monkeypatch.setattr(io, "_resolve_target", _resolve)
    monkeypatch.setattr(io, "_target_state", _state)
    monkeypatch.setattr(io, "_audit_repo_for", lambda manager: audit)
    monkeypatch.setattr(io, "_is_protected_target", lambda manager, i: False)
    monkeypatch.setattr(
        io, "_provenance_for", lambda manager, i: SimpleNamespace(
            ok=True, pclass="direct", depth=1, root_source="s", root_message_id="m",
            detail="",
        )
    )
    monkeypatch.setattr(ir, "_supersession_read", lambda manager, i: dict(d12))
    import daemon.services.supersession as supersession

    monkeypatch.setattr(
        supersession, "classify_standing_duty", lambda *a, **k: classification
    )
    # import-guard: _make_default_release_resolver is imported INSIDE the body
    _receipts = receipts or [{"handle": "task", "status": "released", "count": 1}]

    def _factory(engine, successor_instance_id=None):
        async def _resolver(predecessor_instance_id):
            return list(_receipts)

        return _resolver

    monkeypatch.setattr(supersession, "_make_default_release_resolver", _factory)

    def _teardown(manager, instance_id, *, engine=None):
        teardown_calls.append(instance_id)
        return {}

    import daemon.services.supersession_teardown as teardown

    monkeypatch.setattr(teardown, "p_scoped_teardown", _teardown)


def _legacy_zombie_info():
    return {
        "instance_id": "target-1",
        "status": "running",
        "agent_id": "ari",
        "metadata": {"original_source": "discord:c:u", "source_type": "discord"},
        "created_at": "2026-12-01T00:00:00+00:00",
        "last_activity_at": "2026-12-01T00:00:00+00:00",
    }


def _no_binding_no_record():
    return {"chat_binding": None, "superseded_by": None, "supersession_status": None}


# ── P1 — registered + dry-run default TRUE ─────────────────────────────


def test_the_act_is_registered_under_the_census_category() -> None:
    tool, _ = _tool("ari")
    assert tool.name == TOOL_NAME
    assert getattr(tool, "_tool_category", None) == CATEGORY


def test_the_dry_run_default_is_true() -> None:
    assert InstanceRetireInput.model_fields["dry_run"].default is True


# ── P2 — the census mutates nothing ────────────────────────────────────


@pytest.mark.asyncio
async def test_the_census_dry_run_writes_no_row_and_releases_nothing(
    monkeypatch,
) -> None:
    audit = _FakeAudit()
    teardown_calls: list = []
    _patch_seams(
        monkeypatch,
        classification=StandingDutyClassification(standing_duty=False),
        d12=_no_binding_no_record(),
        info=_legacy_zombie_info(),
        audit=audit,
        teardown_calls=teardown_calls,
    )
    tool, _ = _tool("ari")
    out = await tool.ainvoke({"id": "target-1", "reason": "census pass"})
    payload = json.loads(out.split("\nNO mutation happened")[0])
    assert payload["dry_run"] is True
    assert audit.writes == [] and audit.refusals == [] and audit.settles == []
    assert teardown_calls == []


# ── P3 — the census output carries NO kind= token ──────────────────────


@pytest.mark.asyncio
async def test_the_census_output_has_no_kind_token(monkeypatch) -> None:
    audit = _FakeAudit()
    _patch_seams(
        monkeypatch,
        classification=StandingDutyClassification(standing_duty=False),
        d12=_no_binding_no_record(),
        info=_legacy_zombie_info(),
        audit=audit,
        teardown_calls=[],
    )
    tool, _ = _tool("ari")
    out = await tool.ainvoke({"id": "target-1", "reason": "census pass"})
    # the forbidden token WHOLE + its strict prefix, both absent
    assert FORBIDDEN_TOKEN not in out
    assert FORBIDDEN_PREFIX not in out
    final = [line for line in out.splitlines() if line.strip()][-1]
    assert not final.startswith("kind=")


# ── P4 — the APPLY token is the FINAL non-empty, UNINDENTED line ───────


@pytest.mark.asyncio
async def test_the_apply_output_ends_with_the_kind_token(monkeypatch) -> None:
    audit = _FakeAudit()
    teardown_calls: list = []
    _patch_seams(
        monkeypatch,
        classification=StandingDutyClassification(standing_duty=False),
        d12=_no_binding_no_record(),
        info=_legacy_zombie_info(),
        audit=audit,
        teardown_calls=teardown_calls,
    )
    tool, _ = _tool("ari")
    out = await tool.ainvoke(
        {"id": "target-1", "reason": "retire", "dry_run": False}
    )
    final = [line for line in out.splitlines() if line.strip()][-1]
    assert final == "kind=instance-supersede"
    assert final == final.lstrip()  # unindented (rstrip-without-lstrip parser)
    assert teardown_calls == ["target-1"]
    assert len(audit.writes) == 1  # ONE audit row per act
    assert audit.settles and audit.settles[-1][1] == "committed"


# ── P5 — advisory: the preview reports the class it would act on ───────


@pytest.mark.asyncio
async def test_the_census_preview_reports_its_class_advisory(monkeypatch) -> None:
    # legacy zombie: eligible
    audit = _FakeAudit()
    _patch_seams(
        monkeypatch,
        classification=StandingDutyClassification(standing_duty=False),
        d12=_no_binding_no_record(),
        info=_legacy_zombie_info(),
        audit=audit,
        teardown_calls=[],
    )
    tool, _ = _tool("ari")
    out = await tool.ainvoke({"id": "target-1", "reason": "census"})
    payload = json.loads(out.split("\nNO mutation happened")[0])
    assert payload["advisory"] is True
    assert payload["class"] == "legacy-zombie"
    assert payload["eligible_act"] == "instance_retire"
    assert payload["would_refuse_with_tokens"] == []

    # standing duty: the preview still reports the class, but the act
    # would refuse (the preview REPORTS what apply requires — §12.5).
    audit2 = _FakeAudit()
    _patch_seams(
        monkeypatch,
        classification=StandingDutyClassification(
            standing_duty=True, arms=({"source_id": "s1"},)
        ),
        d12=_no_binding_no_record(),
        info=_legacy_zombie_info(),
        audit=audit2,
        teardown_calls=[],
    )
    out2 = await tool.ainvoke({"id": "target-1", "reason": "census"})
    payload2 = json.loads(out2.split("\nNO mutation happened")[0])
    assert payload2["class"] == "standing-duty"
    assert "standing-duty-protected" in payload2["would_refuse_with_tokens"]
    assert payload2["eligible_act"] is None


# ── P6 — ari-only (the body gate refuses a non-ari agent) ──────────────


@pytest.mark.asyncio
async def test_a_non_ari_agent_is_refused_by_the_body_gate() -> None:
    tool, _ = _tool("maintenancer")
    out = await tool.ainvoke({"id": "target-1", "reason": "nope"})
    assert "not permitted" in out


def test_the_authorized_set_is_ari_exactly() -> None:
    assert SUPERSESSION_CENSUS_AGENTS == frozenset({"ari"})
    assert _is_supersession_census_authorized("ari") is True
    assert _is_supersession_census_authorized("maintenancer") is False
    assert _is_supersession_census_authorized("") is False


@pytest.mark.asyncio
async def test_the_census_detector_is_ari_only_on_the_read_surface() -> None:
    """P6 (read surface) — the census detector is REPORTED for ari only.

    The body gate withholds it from every other caller, whose payload is
    the seven-detector wedge report (a widening of the gate set reddens
    this leg).
    """

    def build(agent: str):
        manager = SimpleNamespace(
            list_instances=lambda **kw: ([], 0, False),
            engine=object(),
            _instance_repository=None,
            _task_repo=None,
        )
        return ir.create_instance_read_tools(
            manager, current_instance_id="c", agent_id=agent
        )

    async def detector_names(agent: str) -> list[str]:
        tool = next(t for t in build(agent) if t.name == "instance_health")
        payload = json.loads(await tool.ainvoke({}))
        return [d["detector"] for d in payload["detectors"]]

    non_ari = await detector_names("maintenancer")
    assert "supersession-census" not in non_ari
    assert len(non_ari) == 7
    ari_names = await detector_names("ari")
    assert ari_names[-1] == "supersession-census"
    assert len(ari_names) == 8


# ── P7 — the registration seam + the PACKS.md row ──────────────────────


def test_the_category_module_entry() -> None:
    assert CATEGORY_MODULES.get(CATEGORY) == "daemon.tools.instance_ops"
    # the ONE spelling — the decorator literal, the auth constant, the
    # CATEGORY_MODULES key and the artifact's key are the SAME string.
    assert SUPERSESSION_CENSUS_CATEGORY == CATEGORY


def test_the_tool_name_is_dynamic_and_known() -> None:
    assert TOOL_NAME in DYNAMIC_TOOL_NAMES
    assert TOOL_NAME in KNOWN_TOOL_NAMES


def test_the_category_is_privileged() -> None:
    assert CATEGORY in PRIVILEGED_TOOL_CATEGORIES


def test_the_count_is_twenty_five() -> None:
    assert len(PRIVILEGED_TOOL_CATEGORIES) == 25


def test_the_construction_extend_is_greppable() -> None:
    source = (REPO_ROOT / "daemon" / "tools" / "instance.py").read_text(
        encoding="utf-8"
    )
    assert "from .instance_ops import create_instance_ops_tools, create_instance_retire_tools" in source
    assert "create_instance_retire_tools(" in source
    assert "tools.extend(" in source


def test_the_census_detector_is_wired_beside_the_husk_detector() -> None:
    source = (REPO_ROOT / "daemon" / "tools" / "instance_read.py").read_text(
        encoding="utf-8"
    )
    assert "def _build_supersession_census(" in source
    assert 'detector": "supersession-census"' in source
    # the detector is reported ONLY for the ari caller (the body gate)
    assert "_is_supersession_census_authorized(caller_agent_id)" in source
    assert "include_census=include_census" in source


def test_the_act_has_exactly_one_registered_tool_body() -> None:
    tree = ast.parse(
        (REPO_ROOT / "daemon" / "tools" / "instance_ops.py").read_text(
            encoding="utf-8"
        )
    )
    hits = 0
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        has_register = any(
            isinstance(d, ast.Call)
            and isinstance(d.func, ast.Name)
            and d.func.id == "register_tool_category"
            and d.args
            and isinstance(d.args[0], ast.Constant)
            and d.args[0].value == CATEGORY
            for d in node.decorator_list
        )
        has_tool = any(
            isinstance(d, ast.Call)
            and (
                (isinstance(d.func, ast.Name) and d.func.id == "tool")
                or (isinstance(d.func, ast.Attribute) and d.func.attr == "tool")
            )
            for d in node.decorator_list
        )
        if has_register and has_tool:
            hits += 1
    assert hits == 1


def test_ari_is_the_only_holder() -> None:
    ari_meta = json.loads(
        (REPO_ROOT / "agents" / "ari" / "meta.json").read_text(encoding="utf-8")
    )
    assert CATEGORY in ((ari_meta.get("tools") or {}).get("allow") or [])
    for meta_path in sorted((REPO_ROOT / "agents").glob("*/meta.json")):
        if meta_path.parent.name == "ari":
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        allow = (meta.get("tools") or {}).get("allow") or []
        assert CATEGORY not in allow, meta_path


def test_the_packs_md_row_is_registered() -> None:
    packs = (REPO_ROOT / ".agents" / "tester" / "PACKS.md").read_text(
        encoding="utf-8"
    )
    assert "chat_bound_supersession_census_unit_test" in packs


# ── AC6 — the vocabulary + artifact pair ───────────────────────────────


def test_vocabulary_version_is_thirteen() -> None:
    # HISTORICAL NAME — the live pair is now 14/71. 13 → 14 with the
    # Empress_Love wave 3 Part 4 lane (2026-12-26): the two
    # NON-privileged ``futurer-history`` + ``futurer-sweep`` categories
    # joined the tool-category label set (69 → 71; NEITHER is
    # privileged — the privileged count stays 25). This file's pin was
    # GREEN at the lane base at 13/69 (base-red-set
    # /home/nea/ensemble-scratch/pytest-empress-love/base-red-set.txt
    # "GREEN at base" line) and moves WITH the F-1 pair contract: the
    # constant and the artifact move in the SAME change.
    #
    # 14 → 15 (v0.33.8 futurer consult-bundle cut, 2027-01-01): the
    # NON-privileged ``futurer-bundle`` category joined the tool-category
    # label set (artifact 71 → 72; the privileged count stays 25).
    assert VOCABULARY_VERSION == 15


def test_the_artifact_count_is_sixty_nine() -> None:
    # HISTORICAL NAME — the pair is now 14/71 (13 → 14, 69 → 71 with
    # the Empress_Love wave 3 Part 4 lane, 2026-12-26: the
    # NON-privileged ``futurer-history`` + ``futurer-sweep`` categories
    # joined; the privileged count stays 25). GREEN at the lane base at
    # 13/69 (base-red-set "GREEN at base" line) — this pin rode the
    # SAME change as the constant bump and the regeneration, never a
    # hand-edit.
    #
    # 14 → 15 (v0.33.8 futurer consult-bundle cut, 2027-01-01): the
    # NON-privileged ``futurer-bundle`` category joined the tool-category
    # label set (artifact 71 → 72; the privileged count stays 25).
    payload = json.loads(tool_category_artifact_path().read_text(encoding="utf-8"))
    assert payload["count"] == 72
    assert payload["vocabulary_version"] == 15
    assert CATEGORY in payload["categories"]
