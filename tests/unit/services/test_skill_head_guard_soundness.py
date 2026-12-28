"""SEAM 2 / M3 — the SOUNDNESS PROOF for the MERGED skill-load head guard.

WHAT THIS FILE PINS
-------------------
The skill-load head guard reached the end of its repair arc across three
modules (M1 the P5 open-A/B shadow belt + the marker-spec token, M2 the
marker-contract convergence on the canonical 12, M3 this soundness leg).
This file is the PROOF that the merged tree is SOUND — five questions,
one class each, each a REAL assertion over the MERGED tree.

* **Q1 — the inert metadata.** ``pinned_row_id`` / ``pinned_generation``
  in ``daemon/services/skill_load_head_guard_markers.json`` have NO
  consumer: the loader reads ONLY ``payload["skills"]``, and no Python
  file in the tree reads either key. They are INERT METADATA — pinned
  deliberately, to say WHICH generation and WHICH row the marker set
  belongs to, so a human (or a future lane) can re-derive the set.
* **Q2 — the marker contract is NOT weakened.** The guard spec's
  ``lane-disk-sweep`` markers are LIST-IDENTICAL (order and content) to
  the canonical ``daemon/services/destructive_marker_spec.json`` set;
  all 12 are present in the pinned body fixture; the ``worktree-reclaim``
  (9) and ``resource-threshold-response`` (4) sets are present in their
  own bodies; the ``source_of_truth`` entry resolves to a file that
  carries all 12. The replay CONVERGED two divergent specs onto the
  canonical one, and the repoint is TEST-ONLY — no production code
  reads ``source_of_truth``.
* **Q3 — the P5 belt vs the S1 resolver.** The highest-risk seam. The
  belt and the resolver are COMPLEMENTARY, not contradictory: each
  excludes rows the other admits, in BOTH directions. The belt's DEGRADE
  path elects NO reference head and reports an unresolved outcome; it
  never refuses the load and never raises.
* **Q4 — the ``source_of_truth`` consumer.** The test-side read path is
  the repointed fixture, and no PRODUCTION consumer exists.
* **Q5 — the threading holds.** ``SkillInjectionService.__init__`` sets
  both repos, the shadow predicate is already used in that module, the
  guard has EXACTLY ONE call site, and the repos really do reach the
  resolution.

MUTATION-PROOF (not a smoke test)
---------------------------------
The Q3 and Q5 legs FAIL if the belt or the threading is removed:

* delete the belt from ``resolve_head_with_scope_class`` and
  ``test_the_belt_never_elects_an_open_ab_shadowed_row`` +
  ``test_the_belt_excludes_a_row_the_s1_resolver_would_elect`` go RED;
* stop forwarding ``skill_repo`` / ``ab_test_repo`` and
  ``test_the_call_site_forwards_both_repos`` +
  ``test_the_repos_reach_the_resolution_through_the_guard`` go RED;
* drop the repos from ``SkillInjectionService.__init__`` and
  ``test_the_service_init_sets_the_two_repos`` +
  ``test_the_service_module_already_uses_the_shadow_predicate`` go RED.

TEST HYGIENE
------------
No store contact, no manager/app construction, no daemon boot, no
network. Every double is a local ``SimpleNamespace`` / small class. No
live-shaped (HOME-derived) path is resolved anywhere in this file. The
tree scan walks the checkout's text files and skips the heavy
non-product directories (``.git``, ``.venv``, ``node_modules``,
``__pycache__``, ``releases`` — the frozen release snapshot — and
``.agents`` — the agent workspace, which holds historical verification
artifacts, not product code).
"""

from __future__ import annotations

import asyncio
import json
import os
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from daemon.services import skill_head_selection as selection
from daemon.services import skill_injection_service as injection_module
from daemon.services import skill_load_head_guard as guard
from daemon.services.skill_deactivation import is_open_ab_shadowed
from daemon.services.skill_injection_service import SkillInjectionService
from daemon.services.skill_load_head_guard import (
    OUTCOME_HEAD_UNRESOLVABLE,
    load_protection_markers,
    resolve_head_with_scope_class,
)

REPO_ROOT = Path(__file__).resolve().parents[3]

GUARD_MARKERS_PATH = (
    REPO_ROOT / "daemon/services/skill_load_head_guard_markers.json"
)
CANONICAL_SPEC_PATH = REPO_ROOT / "daemon/services/destructive_marker_spec.json"

#: The canonical ``lane-disk-sweep`` marker set — 10 TAGGED
#: ``<!-- BEGIN ADDED ... -->`` lead-ins + the 2 UNTAGGED lead-ins
#: ("MANDATORY COLUMN" / "THE SECOND READER").
CANONICAL_TWELVE = (
    "<!-- BEGIN ADDED 2026-12-01 BY THE DISK-CLEANUP SKILLS LANE",
    "<!-- BEGIN ADDED 2026-12-03 BY THE DISK-LEVERS STAGE LANE",
    "<!-- BEGIN ADDED 2026-12-04 BY THE SKILL-KEEPER (owner-ruled)",
    "<!-- BEGIN ADDED 2026-12-04 (SIDECAR-CORRECTION)",
    "<!-- BEGIN ADDED 2026-12-04 (REACHABILITY-KEYSTORE-CLASSIFICATION)",
    "<!-- BEGIN ADDED 2026-12-04 (FRONT-DOOR-TMP-FENCE)",
    "<!-- BEGIN ADDED 2026-12-05 (DELIVERY-DRIFT)",
    "<!-- BEGIN ADDED 2026-12-16 (RECLAIM-RUN-DEFECTS)",
    "<!-- BEGIN ADDED 2026-12-20 (TEMPLATE-EXEMPTION)",
    "<!-- BEGIN ADDED 2026-12-21 (STAGE-TREE-24H-RETENTION)",
    "MANDATORY COLUMN",
    "THE SECOND READER",
)

#: The marker the BRANCH-HALF's divergent spec used for
#: ``lane-disk-sweep`` and that the LIVE template no longer carries —
#: the reason the branch-half alone was RED before the replay.
BRANCH_HALF_MARKER = "tmp-first-level-unattended"

NAME = "demo-skill"
PROJECT = "proj-1"


# ================================================================
# THE TREE SCAN — one pass, four needles
# ================================================================

_SKIP_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".agents",
        "releases",
        "dist",
        "build",
        ".pytest-scratch",
    }
)

#: The PRODUCTION roots — the trees a runtime consumer can live in.
#: ``tests/`` is deliberately NOT one of them: the claims this file
#: makes are about PRODUCTION code, and the test tree legitimately
#: reads the metadata (that is the point of the repoint being
#: TEST-ONLY).
PRODUCTION_ROOTS = ("daemon", "scripts", "agents", "plugins", "tools")

_TEXT_SUFFIXES = frozenset(
    {".py", ".json", ".md", ".sh", ".yaml", ".yml", ".toml", ".cfg", ".ini"}
)

#: The needles the whole file greps for. The plain key-name needle is
#: the PROSE/DATA inventory (a comment may mention the key without
#: reading it); the other three are the READ patterns — a subscript or
#: a ``dict.get`` — which are what "consumes the key" actually means.
_NEEDLES = (
    "pinned_row_id",
    "pinned_generation",
    "source_of_truth",
    '["source_of_truth"]',
    '.get("source_of_truth")',
    ".get('source_of_truth')",
    "check_explicit_load_head(",
)

#: The READ patterns for the ``source_of_truth`` key.
_SOURCE_OF_TRUTH_READ_NEEDLES = (
    '["source_of_truth"]',
    '.get("source_of_truth")',
    ".get('source_of_truth')",
)


@lru_cache(maxsize=1)
def _needle_hits() -> dict[str, tuple[tuple[str, int, str], ...]]:
    """ONE pass over the checkout's text files; the hits per needle.

    Returns ``{needle: ((relative path, line no, line), ...)}``. The
    paths are repo-relative and POSIX-shaped so the assertions read
    cleanly.
    """
    found: dict[str, list[tuple[str, int, str]]] = {n: [] for n in _NEEDLES}
    for dirpath, dirnames, filenames in os.walk(REPO_ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        for filename in sorted(filenames):
            path = Path(dirpath) / filename
            if path.suffix.lower() not in _TEXT_SUFFIXES:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:  # pragma: no cover — unreadable file
                continue
            if not any(needle in text for needle in _NEEDLES):
                continue
            rel = path.relative_to(REPO_ROOT).as_posix()
            for lineno, line in enumerate(text.splitlines(), 1):
                for needle in _NEEDLES:
                    if needle in line:
                        found[needle].append((rel, lineno, line.strip()))
    return {k: tuple(v) for k, v in found.items()}


def _hits(
    needle: str,
    *,
    roots: tuple[str, ...] = (),
    suffixes: tuple[str, ...] = (),
) -> list[tuple[str, int, str]]:
    """The hits for *needle*, optionally scoped to roots/suffixes.

    ``roots`` are repo-relative directory prefixes (``daemon``,
    ``scripts``, ...); an empty tuple means the WHOLE tree.
    """
    out = []
    for rel, lineno, line in _needle_hits().get(needle, ()):
        if roots and not any(
            rel == root or rel.startswith(root + "/") for root in roots
        ):
            continue
        if suffixes and not any(rel.endswith(s) for s in suffixes):
            continue
        out.append((rel, lineno, line))
    return out


def _production_hits(needle: str) -> list[tuple[str, int, str]]:
    """The hits for *needle* in PRODUCTION code only (no ``tests/``)."""
    return _hits(needle, roots=PRODUCTION_ROOTS)


def _non_test_hits(needle: str) -> list[tuple[str, int, str]]:
    """The hits for *needle* outside the ``tests/`` tree."""
    return [
        hit
        for hit in _hits(needle)
        if not (hit[0] == "tests" or hit[0].startswith("tests/"))
    ]


def _production_source_of_truth_reads() -> list[tuple[str, int, str]]:
    """The production-code hits for the ``source_of_truth`` READ patterns.

    A prose comment that merely NAMES the key is not a consumer; a
    subscript or a ``dict.get`` is.
    """
    return [
        hit
        for needle in _SOURCE_OF_TRUTH_READ_NEEDLES
        for hit in _production_hits(needle)
        if hit[0].endswith(".py")
    ]


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


# ================================================================
# THE DOUBLES
# ================================================================


def _row(
    generation: int,
    *,
    name: str = NAME,
    project_id: str = PROJECT,
    group: str | None = None,
    status: str = "active",
    is_active: bool = True,
    content: str = "body",
    row_id: str | None = None,
) -> SimpleNamespace:
    """One duck-typed skill row."""
    return SimpleNamespace(
        id=row_id or f"row-{generation}-{group or 'plain'}",
        name=name,
        project_id=project_id,
        generation=generation,
        created_at=f"2026-01-{generation:02d}",
        content=content,
        is_active=is_active,
        status=status,
        ab_test_group=group,
    )


class _AbTestRepo:
    """The A/B test repository double — one group, one test row."""

    def __init__(self, test: Any) -> None:
        self._test = test

    def get_by_group(self, group: str) -> Any:
        return self._test


class _SkillRepo:
    """The skill repository double — the group's variants."""

    def __init__(self, variants: list[Any]) -> None:
        self._variants = variants

    def get_ab_variants(self, group: str) -> list[Any]:
        return self._variants

    def list_by_name_all_scopes(self, name: str) -> list[Any]:
        return self._variants

    def list_by_name(self, project_id: str, name: str) -> list[Any]:
        return self._variants


class _RaisingRepo:
    """A repository whose every call raises — the degrade double."""

    def get_by_group(self, group: str) -> Any:
        raise RuntimeError("boom")

    def get_ab_variants(self, group: str) -> list[Any]:
        raise RuntimeError("boom")


def _open_test(test_id: str = "ab-1") -> SimpleNamespace:
    """An OPEN A/B test (``resolved_at`` unset)."""
    return SimpleNamespace(id=test_id, resolved_at=None)


def _resolved_test(test_id: str = "ab-1") -> SimpleNamespace:
    """A RESOLVED A/B test (``resolved_at`` set)."""
    return SimpleNamespace(id=test_id, resolved_at="2026-01-01")


def _resolve(
    rows: list[Any],
    *,
    skill_repo: Any = None,
    ab_test_repo: Any = None,
) -> Any:
    return resolve_head_with_scope_class(
        rows,
        project_id=PROJECT,
        name=NAME,
        skill_repo=skill_repo,
        ab_test_repo=ab_test_repo,
    )


# ================================================================
# Q1 — THE INERT METADATA
# ================================================================


class TestQ1TheInertMetadata:
    """``pinned_row_id`` / ``pinned_generation`` carry NO consumer.

    VERDICT: INERT METADATA — pinned deliberately. They say WHICH
    generation (10) and WHICH row (2f735f66-efa5-48bb-8205-dab404a4ecfd)
    the marker set belongs to, so the set can be re-derived rather than
    guessed. Nothing in the daemon reads them.
    """

    def test_the_loader_reads_only_the_skills_map(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Behavioural proof: the loader ignores every key but ``skills``.

        A spec file carrying sentinel values under the pinned keys and
        under ``source_of_truth`` must load to EXACTLY the skills map —
        the sentinels never reach the caller.
        """
        payload = {
            "schema_version": 1,
            "description": "SENTINEL-DESCRIPTION",
            "pinned_row_id": "SENTINEL-ROW-ID",
            "pinned_generation": 4242,
            "source_of_truth": {"demo-skill": "SENTINEL-SOURCE"},
            "skills": {"demo-skill": ["MARKER-ONE", "MARKER-TWO"]},
        }
        spec_file = tmp_path / "markers.json"
        spec_file.write_text(json.dumps(payload), encoding="utf-8")

        monkeypatch.setattr(guard, "_marker_spec_candidates", lambda: [spec_file])
        monkeypatch.setattr(guard, "_marker_spec_cache", None)
        monkeypatch.setattr(guard, "_marker_spec_loaded", False)

        spec = load_protection_markers()

        assert spec == {"demo-skill": ("MARKER-ONE", "MARKER-TWO")}
        assert "SENTINEL" not in repr(spec)

    def test_the_checked_in_spec_loads_to_its_own_skills_map(self) -> None:
        """The shipped spec loads to exactly its ``skills`` map."""
        payload = _read_json(GUARD_MARKERS_PATH)
        spec = load_protection_markers()

        assert spec is not None
        assert spec == {
            str(name): tuple(str(m) for m in markers)
            for name, markers in payload["skills"].items()
        }

    def test_no_python_file_reads_the_pinned_keys(self) -> None:
        """Neither pinned key is read by ANY production Python file."""
        for needle in ("pinned_row_id", "pinned_generation"):
            hits = [
                hit
                for hit in _production_hits(needle)
                if hit[0].endswith(".py")
            ]
            assert hits == [], f"{needle} is read by {hits}"

    def test_the_pinned_keys_exist_only_in_the_marker_spec(self) -> None:
        """The keys are WRITTEN in exactly one file — the marker spec."""
        for needle in ("pinned_row_id", "pinned_generation"):
            hits = _non_test_hits(needle)
            assert [rel for rel, _n, _l in hits] == [
                "daemon/services/skill_load_head_guard_markers.json"
            ], hits

    def test_the_pinned_values_describe_the_canonical_head_row(self) -> None:
        """The pinned values name the canonical head row and generation."""
        payload = _read_json(GUARD_MARKERS_PATH)

        assert payload["pinned_row_id"] == (
            "2f735f66-efa5-48bb-8205-dab404a4ecfd"
        )
        assert payload["pinned_generation"] == 10
        # The pinned ROW is the canonical head row the marker set was
        # derived from — the same row the canonical spec names.
        canonical = _read_json(CANONICAL_SPEC_PATH)
        assert payload["pinned_row_id"] in canonical["source_of_truth"][
            "lane-disk-sweep"
        ]
        assert "generation 10" in canonical["source_of_truth"][
            "lane-disk-sweep"
        ]


# ================================================================
# Q2 — THE MARKER CONTRACT IS NOT WEAKENED
# ================================================================


class TestQ2TheMarkerContractIsNotWeakened:
    """The replay CONVERGED two divergent specs onto the canonical one.

    VERDICT: NOT WEAKENED. The guard spec's ``lane-disk-sweep`` set is
    LIST-IDENTICAL to the canonical spec's set (same 12, same order),
    and every marker of every family is present in the body the spec
    names.
    """

    def test_the_guard_spec_is_list_identical_to_the_canonical_spec(self) -> None:
        """Order AND content — the two specs are the SAME list."""
        guard_spec = _read_json(GUARD_MARKERS_PATH)
        canonical = _read_json(CANONICAL_SPEC_PATH)

        assert guard_spec["skills"]["lane-disk-sweep"] == canonical["skills"][
            "lane-disk-sweep"
        ]

    def test_the_canonical_set_is_the_twelve(self) -> None:
        """The converged set IS the canonical 12 (10 tagged + 2 untagged)."""
        guard_spec = _read_json(GUARD_MARKERS_PATH)
        markers = guard_spec["skills"]["lane-disk-sweep"]

        assert len(markers) == 12
        assert tuple(markers) == CANONICAL_TWELVE
        tagged = [m for m in markers if m.startswith("<!-- BEGIN ADDED")]
        untagged = [m for m in markers if not m.startswith("<!-- BEGIN ADDED")]
        assert len(tagged) == 10
        assert untagged == ["MANDATORY COLUMN", "THE SECOND READER"]

    def test_all_twelve_are_present_in_the_pinned_body_fixture(self) -> None:
        """All 12 are present in the digest-pinned fixture body."""
        fixture = (
            REPO_ROOT
            / "tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.md"
        )
        assert fixture.is_file(), fixture
        body = fixture.read_text(encoding="utf-8")

        for marker in CANONICAL_TWELVE:
            assert marker in body, f"{marker!r} is missing from the fixture"

    def test_the_worktree_reclaim_markers_are_present_in_its_body(self) -> None:
        """The 9 ``worktree-reclaim`` markers live in the giter body."""
        guard_spec = _read_json(GUARD_MARKERS_PATH)
        markers = guard_spec["skills"]["worktree-reclaim"]
        assert len(markers) == 9

        body = (
            REPO_ROOT / "agents/giter/skills-template/worktree-reclaim.md"
        ).read_text(encoding="utf-8")

        for marker in markers:
            assert marker in body, f"{marker!r} is missing from the giter body"

    def test_the_resource_threshold_markers_are_present_in_its_body(self) -> None:
        """The 4 ``resource-threshold-response`` markers live in the ari body."""
        guard_spec = _read_json(GUARD_MARKERS_PATH)
        markers = guard_spec["skills"]["resource-threshold-response"]
        assert len(markers) == 4

        body = (
            REPO_ROOT
            / "agents/ari/skills-template/resource-threshold-response.md"
        ).read_text(encoding="utf-8")

        for marker in markers:
            assert marker in body, f"{marker!r} is missing from the ari body"

    def test_the_source_of_truth_entry_resolves_and_carries_the_twelve(
        self,
    ) -> None:
        """``source_of_truth['lane-disk-sweep']`` resolves, and carries 12/12."""
        guard_spec = _read_json(GUARD_MARKERS_PATH)
        rel = guard_spec["source_of_truth"]["lane-disk-sweep"]
        body_path = REPO_ROOT / rel

        assert body_path.is_file(), body_path
        body = body_path.read_text(encoding="utf-8")
        for marker in CANONICAL_TWELVE:
            assert marker in body, f"{marker!r} is missing from {rel}"

    def test_the_source_of_truth_entry_points_at_the_pinned_fixture(
        self,
    ) -> None:
        """The repointed entry IS the digest-pinned fixture."""
        guard_spec = _read_json(GUARD_MARKERS_PATH)

        assert guard_spec["source_of_truth"]["lane-disk-sweep"] == (
            "tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.md"
        )

    def test_the_fixture_is_still_the_digest_pinned_body(self) -> None:
        """The fixture's digest still matches its sidecar.

        The sidecar records the canonical head row's size and digest,
        so the fixture cannot be silently edited. This ties Q1's pinned
        metadata to the body Q2 checks the markers against.
        """
        import hashlib

        fixture = (
            REPO_ROOT
            / "tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.md"
        )
        sidecar = _read_json(
            REPO_ROOT
            / "tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.meta.json"
        )
        raw = fixture.read_bytes()

        assert hashlib.sha256(raw).hexdigest() == sidecar["body_sha256"]
        assert len(raw) == sidecar["body_bytes"]

        # The sidecar names the SAME row the marker spec pins.
        guard_spec = _read_json(GUARD_MARKERS_PATH)
        assert sidecar["row_id"] == guard_spec["pinned_row_id"]
        assert sidecar["generation"] == guard_spec["pinned_generation"]
        assert sidecar["project_id"] == (
            "71931ae0-0f25-5fbf-853b-2a78cc978d7e"
        )

    def test_the_live_template_carries_the_canonical_twelve(self) -> None:
        """The LIVE template also carries all 12 canonical markers.

        WHY THIS MATTERS: the branch-half alone was RED because its
        DIVERGENT spec carried the OLD fence vocabulary (9 markers,
        including ``tmp-first-level-unattended``) and pointed at the
        live template — which no longer carries that old marker. The
        live template does carry the canonical 12, so the canonical set
        is NOT fixture-specific: the replay converged onto a set the
        live body satisfies too.
        """
        live = (
            REPO_ROOT / "agents/maintenancer/skills-template/lane-disk-sweep.md"
        )
        assert live.is_file(), live
        body = live.read_text(encoding="utf-8")

        for marker in CANONICAL_TWELVE:
            assert marker in body, f"{marker!r} is missing from the live template"
        assert BRANCH_HALF_MARKER not in body

    def test_the_repoint_is_test_only(self) -> None:
        """No PRODUCTION code READS ``source_of_truth``.

        The repoint is a TEST-SIDE concern: the daemon reads the marker
        STRINGS (the ``skills`` map) and never the prose map beside
        them. The load-bearing assertion is the READ pattern — a
        subscript ``["source_of_truth"]`` or a ``dict.get`` — not the
        bare key name, which a prose comment may legitimately mention.
        ``daemon/services/destructive_marker_spec.json`` carries its
        OWN ``source_of_truth`` key — likewise unconsumed by code.
        """
        read_hits = _production_source_of_truth_reads()
        assert read_hits == [], f"production code reads source_of_truth: {read_hits}"


# ================================================================
# Q3 — THE P5 BELT vs THE S1 RESOLVER
# ================================================================


class TestQ3TheP5BeltVersusTheS1Resolver:
    """The belt and the resolver are COMPLEMENTARY, not contradictory.

    VERDICT: COMPLEMENTARY.

    * the S1 resolver (``skill_head_selection._is_head_candidate``)
      elects only a ``status == "active"`` row — an ``ab_testing`` ARM
      is NEVER a head;
    * the P5 belt (``skill_load_head_guard.resolve_head_with_scope_class``
      + ``skill_deactivation.is_open_ab_shadowed``) refuses to elect a
      row that an OPEN A/B group shadows (an ACTIVE row in an open group
      with >= 2 same-name active variants);
    * neither predicate subsumes the other — each admits rows the other
      excludes, in BOTH directions;
    * the belt's DEGRADE path elects NO head and reports an unresolved
      outcome: it never refuses the load and never raises;
    * with the repos absent the belt is SKIPPED ENTIRELY (no
      fabrication).

    NOTE ON THE OVERLAP: the two exclusion sets are not disjoint in the
    strict set-theoretic sense — a row can be excluded by BOTH (an
    ``ab_testing`` row that also sits in an open A/B group). What is
    proved here is the weaker, load-bearing claim: neither predicate
    SUBSUMES the other, so neither belt nor resolver can be deleted
    without changing a verdict.
    """

    def test_s1_never_elects_an_ab_testing_arm(self) -> None:
        """The S1 resolver excludes any row whose status is not active."""
        arm = _row(3, group="grp-1", status="ab_testing")
        active = _row(3, group="grp-1", status="active")

        assert selection._is_head_candidate(arm) is False
        assert selection._is_head_candidate(active) is True

    def test_the_belt_never_elects_an_open_ab_shadowed_row(self) -> None:
        """The belt excludes the shadowed row the resolver would elect."""
        shadowed = _row(3, group="grp-1", status="active")
        variants = [shadowed, _row(2, group="grp-1", status="active")]
        skill_repo = _SkillRepo(variants)
        ab_repo = _AbTestRepo(_open_test())

        with_belt = _resolve([shadowed], skill_repo=skill_repo, ab_test_repo=ab_repo)
        without_belt = _resolve([shadowed])

        assert with_belt.head is None
        # Without the repos the SAME row IS elected — the belt is what
        # excluded it, not the servable predicate.
        assert without_belt.head is not None
        assert without_belt.head.skill_id == shadowed.id

    def test_the_belt_excludes_a_row_the_s1_resolver_would_elect(self) -> None:
        """DIRECTION A: belt-only exclusion.

        An ACTIVE row in an OPEN A/B group with >= 2 same-name active
        variants: the S1 resolver admits it (status is active), the
        belt rejects it.
        """
        shadowed = _row(3, group="grp-1", status="active")
        variants = [shadowed, _row(2, group="grp-1", status="active")]
        skill_repo = _SkillRepo(variants)
        ab_repo = _AbTestRepo(_open_test())

        assert selection._is_head_candidate(shadowed) is True
        assert is_open_ab_shadowed(shadowed, skill_repo, ab_repo)[0] is True

        resolution = _resolve(
            [shadowed], skill_repo=skill_repo, ab_test_repo=ab_repo
        )
        assert resolution.head is None

    def test_s1_excludes_a_row_the_belt_would_not(self) -> None:
        """DIRECTION B: resolver-only exclusion.

        An ``ab_testing`` ARM of a RESOLVED A/B group: the S1 resolver
        rejects it (an ARM is never a head), the belt does not (the
        group is resolved, so nothing shadows the row).
        """
        arm = _row(3, group="grp-1", status="ab_testing")
        variants = [arm, _row(2, group="grp-1", status="ab_testing")]
        skill_repo = _SkillRepo(variants)
        ab_repo = _AbTestRepo(_resolved_test())

        assert selection._is_head_candidate(arm) is False
        assert is_open_ab_shadowed(arm, skill_repo, ab_repo) == (False, None)

    def test_neither_predicate_subsumes_the_other(self) -> None:
        """The summary of both directions — each admits what the other rejects."""
        shadowed_active = _row(3, group="grp-1", status="active")
        shadowed_active_variants = [
            shadowed_active,
            _row(2, group="grp-1", status="active"),
        ]
        open_repo = _SkillRepo(shadowed_active_variants)
        open_ab = _AbTestRepo(_open_test())

        arm = _row(3, group="grp-2", status="ab_testing")
        arm_variants = [arm, _row(2, group="grp-2", status="ab_testing")]
        resolved_repo = _SkillRepo(arm_variants)
        resolved_ab = _AbTestRepo(_resolved_test())

        belt_excludes_s1_admits = (
            is_open_ab_shadowed(shadowed_active, open_repo, open_ab)[0]
            and selection._is_head_candidate(shadowed_active)
        )
        s1_excludes_belt_admits = (
            not selection._is_head_candidate(arm)
            and not is_open_ab_shadowed(arm, resolved_repo, resolved_ab)[0]
        )

        assert belt_excludes_s1_admits is True
        assert s1_excludes_belt_admits is True

    def test_a_resolved_ab_test_leaves_the_row_electable(self) -> None:
        """A RESOLVED group is not a shadow — the row is still the head."""
        row = _row(3, group="grp-1", status="ab_testing")
        variants = [row, _row(2, group="grp-1", status="ab_testing")]

        resolution = _resolve(
            [row],
            skill_repo=_SkillRepo(variants),
            ab_test_repo=_AbTestRepo(_resolved_test()),
        )
        assert resolution.head is not None
        assert resolution.head.skill_id == row.id

    def test_the_degrade_path_elects_no_head_and_never_refuses(self) -> None:
        """EVERY candidate shadowed ⇒ NO head, an unresolved verdict, no refusal.

        The guard must NOT refuse the load (the refusal token is the
        destructive-stale-head refusal, and an unresolvable head is NOT
        that) and must NOT raise.
        """
        shadowed = _row(3, group="grp-1", status="active")
        variants = [shadowed, _row(2, group="grp-1", status="active")]
        skill_repo = _SkillRepo(variants)
        ab_repo = _AbTestRepo(_open_test())

        async def rows_provider(name: str, scope: str | None) -> list[Any]:
            return [shadowed]

        report = asyncio.run(
            guard.check_explicit_load_head(
                served=shadowed,
                skill_name=NAME,
                project_id=PROJECT,
                load_class=guard.LOAD_CLASS_DB_ROW,
                rows_provider=rows_provider,
                skill_repo=skill_repo,
                ab_test_repo=ab_repo,
            )
        )

        assert report.outcome == OUTCOME_HEAD_UNRESOLVABLE
        assert report.refusal is None
        assert report.head_skill_id is None

    def test_the_belt_is_skipped_when_the_repos_are_absent(self) -> None:
        """No repos ⇒ the belt is SKIPPED ENTIRELY (no fabrication)."""
        shadowed = _row(3, group="grp-1", status="active")
        variants = [shadowed, _row(2, group="grp-1", status="active")]

        resolution = _resolve([shadowed])

        assert resolution.head is not None
        assert resolution.head.skill_id == shadowed.id
        # ... and the same holds with ONE repo missing: the belt needs
        # BOTH, so a half-wired seam skips it rather than guessing.
        half = _resolve(
            [shadowed], skill_repo=_SkillRepo(variants), ab_test_repo=None
        )
        assert half.head is not None

    def test_a_raising_repo_degrades_to_not_shadowed(self) -> None:
        """A repo that raises degrades to "not shadowed" — never a raise."""
        shadowed = _row(3, group="grp-1", status="active")

        resolution = _resolve(
            [shadowed],
            skill_repo=_RaisingRepo(),
            ab_test_repo=_RaisingRepo(),
        )

        assert resolution.head is not None
        assert resolution.head.skill_id == shadowed.id


# ================================================================
# Q4 — THE source_of_truth CONSUMER
# ================================================================


class TestQ4TheSourceOfTruthConsumer:
    """The test-side read path is the repointed fixture; no production consumer.

    VERDICT: TEST-ONLY. ``source_of_truth`` is prose metadata beside
    the marker strings. The loader reads ONLY ``skills``, so the
    repoint can never change a runtime verdict — it only changes where
    a TEST looks for the canonical body.
    """

    def test_the_test_side_read_path_is_the_repointed_fixture(self) -> None:
        """The shipped ``source_of_truth`` entry IS the pinned fixture."""
        guard_spec = _read_json(GUARD_MARKERS_PATH)
        rel = guard_spec["source_of_truth"]["lane-disk-sweep"]

        assert rel == (
            "tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.md"
        )
        assert (REPO_ROOT / rel).is_file()

    def test_no_production_module_reads_source_of_truth(self) -> None:
        """ZERO production-code hits for the ``source_of_truth`` READ patterns."""
        hits = _production_source_of_truth_reads()
        assert hits == [], f"production code reads source_of_truth: {hits}"

    def test_the_loader_never_touches_source_of_truth(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Behavioural proof: the loader ignores the key entirely.

        A spec file whose ``source_of_truth`` carries a sentinel must
        load to EXACTLY the skills map — the sentinel never reaches the
        caller, so the repoint can never move a runtime verdict.
        """
        payload = {
            "schema_version": 1,
            "description": "SENTINEL-DESCRIPTION",
            "pinned_row_id": "SENTINEL-ROW-ID",
            "pinned_generation": 4242,
            "source_of_truth": {"lane-disk-sweep": "SENTINEL-SOURCE"},
            "skills": {"lane-disk-sweep": list(CANONICAL_TWELVE)},
        }
        spec_file = tmp_path / "markers.json"
        spec_file.write_text(json.dumps(payload), encoding="utf-8")

        monkeypatch.setattr(guard, "_marker_spec_candidates", lambda: [spec_file])
        monkeypatch.setattr(guard, "_marker_spec_cache", None)
        monkeypatch.setattr(guard, "_marker_spec_loaded", False)

        loaded = load_protection_markers()

        assert loaded == {"lane-disk-sweep": CANONICAL_TWELVE}
        assert "SENTINEL" not in repr(loaded)

    def test_the_other_two_source_of_truth_entries_still_resolve(self) -> None:
        """The untouched entries still resolve to their bodies."""
        guard_spec = _read_json(GUARD_MARKERS_PATH)

        for skill in ("worktree-reclaim", "resource-threshold-response"):
            rel = guard_spec["source_of_truth"][skill]
            assert (REPO_ROOT / rel).is_file(), rel


# ================================================================
# Q5 — THE THREADING HOLDS
# ================================================================


class TestQ5TheThreadingHolds:
    """The repos reach the guard, and the guard has ONE call site.

    VERDICT: THE THREADING HOLDS. ``SkillInjectionService.__init__``
    stores both repos, the module already uses the shadow predicate on
    the serving path, ``check_explicit_load_head`` has exactly ONE call
    site, and that call site forwards both repos into the resolution.
    """

    def test_the_service_init_sets_the_two_repos(self) -> None:
        """``__init__`` stores ``_skill_repo`` and ``_ab_test_repo``."""
        skill_repo = _SkillRepo([])
        ab_repo = _AbTestRepo(_open_test())

        service = SkillInjectionService(
            search_service=SimpleNamespace(),
            config=SimpleNamespace(),
            ab_test_repo=ab_repo,
            skill_repo=skill_repo,
        )

        assert service._skill_repo is skill_repo
        assert service._ab_test_repo is ab_repo

    def test_the_service_module_already_uses_the_shadow_predicate(self) -> None:
        """The serving path already used the SAME shadow predicate."""
        source = (REPO_ROOT / "daemon/services/skill_injection_service.py").read_text(
            encoding="utf-8"
        )

        assert "is_open_ab_shadowed" in source
        assert (
            "from daemon.services.skill_deactivation import is_open_ab_shadowed"
            in source
        )

    def test_the_guard_has_exactly_one_call_site(self) -> None:
        """``check_explicit_load_head`` is called from EXACTLY ONE place."""
        hits = [
            (rel, lineno, line)
            for rel, lineno, line in _hits(
                "check_explicit_load_head(", roots=("daemon",)
            )
            if "def " not in line
        ]

        assert len(hits) == 1, hits
        assert hits[0][0] == "daemon/services/skill_injection_service.py"

    def test_the_call_site_forwards_both_repos(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The ONE call site forwards ``self._skill_repo`` / ``self._ab_test_repo``."""
        skill_repo = _SkillRepo([])
        ab_repo = _AbTestRepo(_open_test())
        service = SkillInjectionService(
            search_service=SimpleNamespace(),
            config=SimpleNamespace(),
            ab_test_repo=ab_repo,
            skill_repo=skill_repo,
        )
        seen: dict[str, Any] = {}

        async def spy(**kwargs: Any) -> Any:
            seen.update(kwargs)
            return None

        monkeypatch.setattr(injection_module, "check_explicit_load_head", spy)

        asyncio.run(
            service._observe_explicit_body(
                served=_row(1),
                skill_name=NAME,
                project_id=PROJECT,
                load_class=guard.LOAD_CLASS_DB_ROW,
            )
        )

        assert seen.get("skill_repo") is skill_repo
        assert seen.get("ab_test_repo") is ab_repo

    def test_the_repos_reach_the_resolution_through_the_guard(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The repos really arrive at ``resolve_head_with_scope_class``."""
        skill_repo = _SkillRepo([])
        ab_repo = _AbTestRepo(_open_test())
        service = SkillInjectionService(
            search_service=SimpleNamespace(),
            config=SimpleNamespace(),
            ab_test_repo=ab_repo,
            skill_repo=skill_repo,
        )
        seen: dict[str, Any] = {}

        real_resolve = guard.resolve_head_with_scope_class

        def spy(rows: Any, **kwargs: Any) -> Any:
            seen.update(kwargs)
            return real_resolve(rows, **kwargs)

        monkeypatch.setattr(guard, "resolve_head_with_scope_class", spy)

        async def rows_provider(name: str, scope: str | None) -> list[Any]:
            return [_row(1)]

        asyncio.run(
            guard.check_explicit_load_head(
                served=_row(1),
                skill_name=NAME,
                project_id=PROJECT,
                load_class=guard.LOAD_CLASS_DB_ROW,
                rows_provider=rows_provider,
                skill_repo=skill_repo,
                ab_test_repo=ab_repo,
            )
        )

        assert seen.get("skill_repo") is skill_repo
        assert seen.get("ab_test_repo") is ab_repo

    def test_the_service_call_site_is_the_single_one_in_the_source(self) -> None:
        """The forwarding is IN THE SOURCE, not an artefact of the double."""
        source = (
            REPO_ROOT / "daemon/services/skill_injection_service.py"
        ).read_text(encoding="utf-8")

        assert "skill_repo=self._skill_repo," in source
        assert "ab_test_repo=self._ab_test_repo," in source
