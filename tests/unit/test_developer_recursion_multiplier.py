"""Developer-class recursion-limit multiplier: proof through the REAL resolver.

The ``developer`` / ``developer[v2]`` classes resolved to the global
``limits.graph_recursion_limit`` (300) because their ``meta.json`` declared
neither ``recursion_limit`` nor ``recursion_limit_multiplier`` — while their
siblings (``coder``/``critic``/``designer``/``sonic-coder``/``sonic-developer``/
``worker``) carry ``recursion_limit_multiplier: 7``.  Four agent classes were
raised to ``recursion_limit_multiplier: 7`` across this lane's cuts —
``developer``, ``developer[v2]``, ``wanderer`` and ``architect`` — each raised
because the work it legitimately needed exceeded its previous 300-step
ceiling.

These tests do NOT re-implement the resolution rule: they call the shipped
``daemon.registry.resolve_recursion_limit`` on metadata produced by the shipped
``AgentRegistry`` discovery, so a change to either the resolver or the meta
schema breaks them.

Scope note: this is the MEASURED cut only. The house-wide census found 46 of
53 agent classes at 300; the remaining classes are deliberately NOT raised here
(release 2 raises each on its own measured distribution).
"""

import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parent.parent.parent
AGENTS_DIR = REPO_ROOT / "agents"
CONFIG_YAML = REPO_ROOT / "config.yaml"

DEVELOPER_META_PATH = AGENTS_DIR / "developer" / "meta.json"
DEVELOPER_V2_META_PATH = AGENTS_DIR / "developer[v2]" / "meta.json"

# The global base the multiplier is applied to.
BASE_LIMIT = 300
MULTIPLIER = 7
EXPECTED_LIMIT = 2100

# The key order of both metas before this change — asserted so that adding the
# multiplier cannot silently reorder, rename or drop any other key.
EXPECTED_KEY_ORDER = [
    "id",
    "name",
    "description",
    "icon",
    "color",
    "version",
    "innate_skills",
    "skill_injection",
    "snapshot_enabled",
    "no_force_explore",
    "context_injection",
    "tools",
    "team_members",
    "recursion_limit_multiplier",
]


def _load(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(scope="module")
def registry():
    """The REAL registry over the shipped agents/ directory."""
    from daemon.registry import AgentRegistry

    reg = AgentRegistry(AGENTS_DIR)
    reg.discover()
    return reg


class TestMetaJsonShape:
    """The two metas declare the key, with the sibling's shape, in parallel."""

    @pytest.mark.parametrize(
        "path",
        [DEVELOPER_META_PATH, DEVELOPER_V2_META_PATH],
        ids=["developer", "developer[v2]"],
    )
    def test_key_present_and_numeric(self, path: Path) -> None:
        meta = _load(path)
        assert "recursion_limit_multiplier" in meta, (
            f"{path} must declare recursion_limit_multiplier"
        )
        value = meta["recursion_limit_multiplier"]
        assert isinstance(value, (int, float)) and not isinstance(value, bool), (
            f"{path}: multiplier must be numeric, got {type(value).__name__}"
        )
        assert value == MULTIPLIER, f"{path}: expected multiplier {MULTIPLIER}, got {value}"

    @pytest.mark.parametrize(
        "path",
        [DEVELOPER_META_PATH, DEVELOPER_V2_META_PATH],
        ids=["developer", "developer[v2]"],
    )
    def test_key_count_and_order(self, path: Path) -> None:
        meta = _load(path)
        assert len(meta) == 14, (
            f"{path}: expected 14 keys (13 + the new multiplier), got {len(meta)}"
        )
        assert list(meta.keys()) == EXPECTED_KEY_ORDER, (
            f"{path}: key set/order drifted from the expected shape: {list(meta.keys())}"
        )

    def test_no_absolute_recursion_limit_added(self) -> None:
        """The multiplier path must be the one that resolves — not an absolute."""
        for path in (DEVELOPER_META_PATH, DEVELOPER_V2_META_PATH):
            meta = _load(path)
            assert "recursion_limit" not in meta, (
                f"{path}: an absolute recursion_limit would silently override the multiplier"
            )

    def test_the_two_metas_are_identical(self) -> None:
        """developer[v2] stays parallel to developer — now byte-identical.

        v2-parity-image-gen (Emperor decision 2026-12-14 via Ari front
        door): the last delta closed — BOTH twins carry the ``image-gen``
        grant (immediately adjacent to ``image``) and an empty ``deny``,
        so the metas are equal. This pin is STRONGER than the prior
        differ-only-in-tools pin (exact equality over the whole meta).
        """
        base = _load(DEVELOPER_META_PATH)
        v2 = _load(DEVELOPER_V2_META_PATH)
        differing = {k for k in set(base) | set(v2) if base.get(k) != v2.get(k)}
        assert not differing, (
            "the developer twins must be identical after the "
            f"v2-parity-image-gen consolidation; differing keys: {sorted(differing)}"
        )
        assert base == v2
        allow = base["tools"]["allow"]
        assert allow.index("image-gen") == allow.index("image") + 1, (
            "image-gen must stay ADJACENT to image (plan AM12)"
        )
        assert base["tools"]["deny"] == []


class TestResolutionThroughRealResolver:
    """The proof: the REAL resolver over the REAL registry."""

    @pytest.mark.parametrize(
        ("agent_id", "version_tag"),
        [("developer", None), ("developer", "v2")],
        ids=["developer", "developer[v2]"],
    )
    def test_resolves_to_2100(self, registry, agent_id: str, version_tag) -> None:
        from daemon.registry import resolve_recursion_limit

        if version_tag is None:
            meta = registry.get(agent_id)
        else:
            meta = registry.get_version(agent_id, version_tag)
        assert meta is not None, f"{agent_id}[{version_tag}] was not discovered"
        assert meta.recursion_limit_multiplier == MULTIPLIER
        assert meta.recursion_limit is None
        resolved = resolve_recursion_limit(BASE_LIMIT, meta)
        assert resolved == EXPECTED_LIMIT, (
            f"{agent_id}[{version_tag}] resolved to {resolved}, expected {EXPECTED_LIMIT}"
        )

    def test_sibling_classes_are_unchanged(self, registry) -> None:
        """The sibling carriers already resolve to 2100 — this change must not move them."""
        from daemon.registry import resolve_recursion_limit

        for sibling in ("coder", "critic", "designer", "worker"):
            meta = registry.get(sibling)
            assert meta is not None, f"{sibling} was not discovered"
            assert resolve_recursion_limit(BASE_LIMIT, meta) == EXPECTED_LIMIT

    def test_agent_without_either_key_still_resolves_to_base(self, registry) -> None:
        """NEGATIVE CASE: an agent with neither key must still resolve to 300."""
        from daemon.registry import resolve_recursion_limit

        meta = registry.get("leader")
        assert meta is not None, "leader was not discovered"
        assert meta.recursion_limit_multiplier == 1.0
        assert meta.recursion_limit is None
        assert resolve_recursion_limit(BASE_LIMIT, meta) == BASE_LIMIT, (
            "the base ceiling must still apply to classes that declare neither key"
        )

    def test_base_limit_is_the_shipped_global_default(self) -> None:
        """2100 must be 7x the REAL shipped base, not an arbitrary number."""
        import re

        text = CONFIG_YAML.read_text(encoding="utf-8")
        match = re.search(r"^\s*graph_recursion_limit:\s*(\d+)\s*$", text, re.MULTILINE)
        assert match is not None, "graph_recursion_limit not found in config.yaml"
        assert int(match.group(1)) == BASE_LIMIT
        assert BASE_LIMIT * MULTIPLIER == EXPECTED_LIMIT


# ---------------------------------------------------------------------------
# wanderer / architect — the second MEASURED cut.
#
# Measured evidence (from the dispatcher): both classes died at the 300-step
# ceiling and then COMPLETED the same task — instance 93c724b4 (wanderer) died
# 04:38:42Z and completed 04:54:51Z; instance 7e7b6314 (architect) died
# 17:02:44Z, was revived, and completed 17:58:32Z.  A revive grants a FRESH
# per-run recursion budget, so that work needed MORE than 300 steps and
# finished within a further ~300.  The ceiling cut legitimate work; the
# legitimate band is roughly 300 < band <= ~600 steps.
#
# Same proof discipline as the developer class above: the REAL resolver
# (daemon.registry.resolve_recursion_limit) is called on metadata produced by
# the REAL AgentRegistry discovery.  The rule is never re-implemented here.
# ---------------------------------------------------------------------------

WANDERER_META_PATH = AGENTS_DIR / "wanderer" / "meta.json"
ARCHITECT_META_PATH = AGENTS_DIR / "architect" / "meta.json"

# The key order of both metas after this change — asserted so that adding the
# multiplier cannot silently reorder, rename or drop any other key.
EXPECTED_KEY_ORDER_WANDERER = [
    "id",
    "name",
    "description",
    "icon",
    "color",
    "version",
    "innate_skills",
    "skill_injection",
    "team_members",
    "tools",
    "context_injection",
    "lifecycle_hooks",
    "recursion_limit_multiplier",
]

EXPECTED_KEY_ORDER_ARCHITECT = [
    "id",
    "name",
    "description",
    "icon",
    "color",
    "version",
    "innate_skills",
    "skill_injection",
    "no_force_explore",
    "context_injection",
    "skill_search_interval",
    "tools",
    "team_members",
    "recursion_limit_multiplier",
]

EXPECTED_KEY_ORDER_BY_PATH = {
    WANDERER_META_PATH: EXPECTED_KEY_ORDER_WANDERER,
    ARCHITECT_META_PATH: EXPECTED_KEY_ORDER_ARCHITECT,
}


# ---------------------------------------------------------------------------
# BASELINE — the pre-change blob of each meta this lane raised.
#
# WHY A PINNED BLOB SHA AND NOT ``HEAD``: the multiplier edits were absorbed
# into commit 33f6e1e7a, so ``HEAD:agents/wanderer/meta.json`` ALREADY
# carries ``recursion_limit_multiplier``.  A HEAD-relative baseline therefore
# compares each file against ITSELF — ``added`` comes out empty by
# construction and the assertion measures nothing (it went RED as a false
# positive, not because a property broke).  The baseline below is the blob as
# it stood in the PARENT of that commit (e1c7b4eb6) — the last state that
# provably predates the multiplier — so the comparison is against a fixed,
# NAMED artifact that no later commit can move.  Both blobs are reachable from
# history, so ``git cat-file blob <sha>`` resolves in any clone of this repo.
# ---------------------------------------------------------------------------
PRE_CHANGE_META_BLOBS = {
    # agents/wanderer/meta.json @ e1c7b4eb6 (pre-multiplier)
    WANDERER_META_PATH: "076422af93b70b155927e185b20437f3d7a6f91e",
    # agents/architect/meta.json @ e1c7b4eb6 (pre-multiplier)
    ARCHITECT_META_PATH: "9b461bda76e71d904317be7a31c25be403502a6a",
}


class TestWandererArchitectMetaJsonShape:
    """The two metas declare the key, last, with the sibling's shape."""

    @pytest.mark.parametrize(
        "path",
        [WANDERER_META_PATH, ARCHITECT_META_PATH],
        ids=["wanderer", "architect"],
    )
    def test_key_present_and_numeric(self, path: Path) -> None:
        meta = _load(path)
        assert "recursion_limit_multiplier" in meta, (
            f"{path} must declare recursion_limit_multiplier"
        )
        value = meta["recursion_limit_multiplier"]
        assert isinstance(value, (int, float)) and not isinstance(value, bool), (
            f"{path}: multiplier must be numeric, got {type(value).__name__}"
        )
        assert value == MULTIPLIER, f"{path}: expected multiplier {MULTIPLIER}, got {value}"

    @pytest.mark.parametrize(
        "path",
        [WANDERER_META_PATH, ARCHITECT_META_PATH],
        ids=["wanderer", "architect"],
    )
    def test_key_count_and_order(self, path: Path) -> None:
        meta = _load(path)
        expected_order = EXPECTED_KEY_ORDER_BY_PATH[path]
        assert len(meta) == len(expected_order), (
            f"{path}: expected {len(expected_order)} keys, got {len(meta)}"
        )
        assert list(meta.keys()) == expected_order, (
            f"{path}: key set/order drifted from the expected shape: {list(meta.keys())}"
        )

    @pytest.mark.parametrize(
        "path",
        [WANDERER_META_PATH, ARCHITECT_META_PATH],
        ids=["wanderer", "architect"],
    )
    def test_multiplier_is_the_last_key(self, path: Path) -> None:
        """The multiplier is appended last, so the previously-last key gains a comma."""
        meta = _load(path)
        keys = list(meta.keys())
        assert keys[-1] == "recursion_limit_multiplier", (
            f"{path}: multiplier must be the LAST key, got {keys[-1]!r}"
        )

    def test_no_absolute_recursion_limit_added(self) -> None:
        """The multiplier path must be the one that resolves — not an absolute."""
        for path in (WANDERER_META_PATH, ARCHITECT_META_PATH):
            meta = _load(path)
            assert "recursion_limit" not in meta, (
                f"{path}: an absolute recursion_limit would silently override the multiplier"
            )

    def test_exactly_one_key_added_and_none_reordered(self) -> None:
        """Key count grows by EXACTLY 1 vs the NAMED baseline; none reordered.

        BASELINE: the pre-change blobs pinned in ``PRE_CHANGE_META_BLOBS`` —
        each meta as it stood in commit e1c7b4eb6, the parent of the multiplier
        commit 33f6e1e7a, and the last state that provably predates
        ``recursion_limit_multiplier``.  The baseline is a pinned blob SHA, NOT
        ``HEAD``: ``HEAD`` already carries the multiplier, so a HEAD-relative
        comparison is against the file itself and cannot observe the change it
        claims to police.

        The assertion is a PROPERTY, not a diff against a moving reference: it
        fails if the multiplier key is REMOVED (``added`` comes back empty), if
        it is REORDERED (no longer the last key, or a pre-existing key moved),
        or if its VALUE changes (not MULTIPLIER).
        """
        import subprocess

        for path, baseline_blob in PRE_CHANGE_META_BLOBS.items():
            rel = path.relative_to(REPO_ROOT).as_posix()
            old_raw = subprocess.run(
                ["git", "-C", str(REPO_ROOT), "cat-file", "blob", baseline_blob],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            old = json.loads(old_raw)
            new = _load(path)
            added = [k for k in new if k not in old]
            removed = [k for k in old if k not in new]
            assert added == ["recursion_limit_multiplier"], (
                f"{rel}: expected exactly one added key vs baseline "
                f"{baseline_blob[:12]}, got {added}"
            )
            assert removed == [], f"{rel}: keys were removed: {removed}"
            assert [k for k in new if k in old] == list(old.keys()), (
                f"{rel}: pre-existing keys were reordered"
            )
            assert list(new.keys())[-1] == "recursion_limit_multiplier", (
                f"{rel}: multiplier must be the LAST key, got {list(new.keys())[-1]!r}"
            )
            assert new["recursion_limit_multiplier"] == MULTIPLIER, (
                f"{rel}: expected multiplier {MULTIPLIER}, "
                f"got {new['recursion_limit_multiplier']}"
            )


class TestWandererArchitectResolutionThroughRealResolver:
    """The proof: the REAL resolver over the REAL registry."""

    @pytest.mark.parametrize("agent_id", ["wanderer", "architect"])
    def test_resolves_to_2100(self, registry, agent_id: str) -> None:
        from daemon.registry import resolve_recursion_limit

        meta = registry.get(agent_id)
        assert meta is not None, f"{agent_id} was not discovered"
        assert meta.recursion_limit_multiplier == MULTIPLIER
        assert meta.recursion_limit is None
        resolved = resolve_recursion_limit(BASE_LIMIT, meta)
        assert resolved == EXPECTED_LIMIT, (
            f"{agent_id} resolved to {resolved}, expected {EXPECTED_LIMIT}"
        )

    def test_sibling_classes_are_unchanged(self, registry) -> None:
        """The sibling carriers already resolve to 2100 — this change must not move them."""
        from daemon.registry import resolve_recursion_limit

        for sibling in ("coder", "critic", "designer", "worker"):
            meta = registry.get(sibling)
            assert meta is not None, f"{sibling} was not discovered"
            assert resolve_recursion_limit(BASE_LIMIT, meta) == EXPECTED_LIMIT

    def test_agent_without_either_key_still_resolves_to_base(self, registry) -> None:
        """NEGATIVE CASE: an agent with neither key must still resolve to 300."""
        from daemon.registry import resolve_recursion_limit

        meta = registry.get("leader")
        assert meta is not None, "leader was not discovered"
        assert meta.recursion_limit_multiplier == 1.0
        assert meta.recursion_limit is None
        assert resolve_recursion_limit(BASE_LIMIT, meta) == BASE_LIMIT, (
            "the base ceiling must still apply to classes that declare neither key"
        )
