"""THE ONE skill -> destructive-class map (the enumeration surface).

WHAT THIS MODULE IS
-------------------
The SINGLE DEFINITION of the skill -> ``class_key`` map that the
skill lane consults before it changes which body a serving path
delivers.  It was moved here (out of
``daemon/services/skill_load_head_guard.py``) so that the map has ONE
home and BOTH consumers — the explicit-load head guard and the
selection resolver (``daemon/services/skill_head_selection.py``) —
read the SAME object.  A second copy of this table anywhere is a
DRIFT BUG: the two consumers would classify the same skill
differently and the refusal set would silently change.

THE LAYERING RULE (why the leaf lives on the ``daemon/`` side)
----------------------------------------------------------------
``daemon/`` must NOT import from ``scripts/`` — that would be a new
layering edge.  ``scripts/`` MAY import from ``daemon/``.  So the
shared leaf is here, on the ``daemon/`` side, and
``scripts/maintenance/disk_class_budget.py`` (the OWNER of the
``class_key`` vocabulary — its ``BUDGET_TABLE``) imports THIS leaf.
The ``class_key`` VALUES are not invented here: they are the class
keys the registry in ``disk_class_budget.py`` declares, and a unit
test asserts that every key in this map is a member of that table
(``tests/unit/services/test_skill_class_registry.py``).

THIS MODULE IS A LEAF
---------------------
stdlib-only, import-time inert, no imports of its own — so every
layer may depend on it without creating a cycle.  It holds DATA and
DERIVED accessors; it never reads the store, never raises on a
missing name, and never performs I/O.

THE FOUR GROUPS
----------------
``DESTRUCTIVE_SKILL_CLASS_EXECUTES``
    The skill body performs the destructive act itself.  These are
    the members of the DESTRUCTIVE CLASS REGISTRY — the names the
    selection resolver may REFUSE or FLIP for.
``DESTRUCTIVE_SKILL_CLASS_DELEGATING``
    The skill body DECIDES; the destructive act happens in another
    lane.  Also members of the destructive class registry.
``DESTRUCTIVE_CAPABILITY_UNCLASSIFIED``
    Destructive BY NAME with no declaration to adjudicate them
    against.  REPORT-ONLY: they carry NO class key, so they are
    NEVER in the destructive class registry and are NEVER refused.
``DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS``
    Carries destructive-sounding PROCEDURES but maps to NO class at
    all.  REPORT-ONLY, for the same reason.

THE REPORT-ONLY GROUPS ARE NOT IN THE REGISTRY
-----------------------------------------------
``destructive_skill_names()`` is DERIVED from the two class maps
(EXECUTES + DELEGATING) only.  The unclassified / unknown groups
have no ``class_key`` by construction, so admitting them to the
registry would mean inventing a class for them — which the S1
specification forbids (§3.3: "What I will NOT do: invent a class_key
for them").
"""

from __future__ import annotations

from typing import Any, Optional

__all__ = [
    "DESTRUCTIVE_SKILL_CLASS_EXECUTES",
    "DESTRUCTIVE_SKILL_CLASS_DELEGATING",
    "DESTRUCTIVE_CAPABILITY_UNCLASSIFIED",
    "DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS",
    "DESTRUCTIVE_CLASSIFICATION_EXECUTES",
    "DESTRUCTIVE_CLASSIFICATION_DELEGATING",
    "DESTRUCTIVE_CLASSIFICATION_UNCLASSIFIED",
    "DESTRUCTIVE_CLASSIFICATION_UNKNOWN_WITH_IDIOMS",
    "SKILL_CLASS_MAP",
    "destructive_skill_names",
    "destructive_class_keys",
    "classify_destructive_capability",
    "is_destructive_class_skill",
]


#: EXECUTES (destructive) — the skill body performs the destructive
#: act itself.  The value is the class_key (or class keys) in
#: ``scripts/maintenance/disk_class_budget.py``'s ``BUDGET_TABLE``.
#:
#: SOURCE (per entry) — MOVED VERBATIM from
#: ``daemon/services/skill_load_head_guard.py`` (the single home
#: before this leaf existed):
#:
#: ``lane-disk-sweep`` -> ``tmp-first-level-unattended``
#:     ``agents/maintenancer/skills-template/lane-disk-sweep.md:273``
#:     declares "**Class key:** `tmp-first-level-unattended`"; the
#:     companion janitor is ``scripts/maintenance/
#:     disk_class_tmp_unattended.py:190`` (``CLASS_KEY``). The class's
#:     guard is the 3-day age guard + the ordered fence set, with the
#:     "SCOPED OVERRIDE -- /tmp ONLY" ruling (``disk_class_budget.py``
#:     class row, and the policy body class 3).
#:
#: ``worktree-reclaim`` -> ``superseded-release-stage-trees``
#:     ``scripts/maintenance/disk_reclaim_eligibility.py:10`` names
#:     ``agents/giter/skills-template/worktree-reclaim.md`` as the
#:     prose source of the eligibility rule; that module owns the D4
#:     PROTECT CLASS and the unpushed-commits test, which are exactly
#:     the class row's guard ("D4 protect class (ABSOLUTE) + unpushed
#:     commits (verify per tree: clean/dirty, pushed/unpushed,
#:     held/unheld)"); ``scripts/maintenance/worktree_retire.py`` is
#:     the worktree auto-retirement instrument that ported the
#:     keep-by-ROLE model the class row's budget encodes.
DESTRUCTIVE_SKILL_CLASS_EXECUTES: dict[str, tuple[str, ...]] = {
    "lane-disk-sweep": ("tmp-first-level-unattended",),
    "worktree-reclaim": ("superseded-release-stage-trees",),
}

#: DELEGATING (destructive) — the skill body DECIDES; the destructive
#: act happens in another lane.
#:
#: SOURCE:
#:
#: ``resource-threshold-response`` -> ``tmp-first-level-unattended`` +
#: ``superseded-release-stage-trees``
#:     This body IS the POLICY side of the class table (the class
#:     registry names it: ``disk_class_budget.py:13`` and
#:     ``:131`` ``DEFAULT_POLICY_PATH``); its class table (policy
#:     body lines 316-326) carries every class key and every
#:     executability token. Its own POINTERS section delegates the
#:     destructive acts: ``worktree-reclaim`` -- "deletion authority"
#:     -> ``superseded-release-stage-trees``; ``lane-disk-sweep`` --
#:     "deletes scratch; the fence is the authority" ->
#:     ``tmp-first-level-unattended``.
DESTRUCTIVE_SKILL_CLASS_DELEGATING: dict[str, tuple[str, ...]] = {
    "resource-threshold-response": (
        "tmp-first-level-unattended",
        "superseded-release-stage-trees",
    ),
}

#: UNCLASSIFIED — pending adjudication. Destructive BY NAME, with no
#: ``skill-set.yaml`` declaration at the tip. These are REPORTED
#: distinctly and are NEVER placed in a refusal set.
#:
#: SOURCE: the 2026-12-23 census of the served skill corpus (the
#: destructive-by-name candidates with no declaration to adjudicate
#: them against).
#:
#: COUNTER-EVIDENCE (why this group stays a REPORT and is never
#: promoted to a refusal): the blast-radius leg of the same census
#: found SIX regex-only "destructive" hits that are FALSE POSITIVES
#: -- ``code-refactor`` ("remove duplication"), ``health-check``
#: ("read-only diagnostic" -- the body says "I never mutate state"),
#: ``opendesign.generate-pipeline`` ("regenerate-on-truncation") and
#: three more. A NAME/PROSE MATCH IS NOT A CLASSIFICATION: that is
#: why the map above is explicit and small, and why this group is
#: reported without adjudication.
DESTRUCTIVE_CAPABILITY_UNCLASSIFIED: frozenset[str] = frozenset(
    {
        "bounded-tmp-credential-sweep",
        "compute-only-reclaim-allowlist-lane",
        "evidence-preserving-scratch-prune-with-credential-sweep",
        "post-fold-residue-sweep",
        "read-only-seal-baseline-sweep",
        "retention-surface-audit-for-leaked-credentials",
        "bulk-tree-removal-registry-set-difference-proof",
        "bounded-semantic-branch-deletion-review",
        "branch-delete-safety-residual-metric",
        "git-object-content-retention-verification",
        "planning-artifact-final-gate-secrets-sweep",
        "Blueprint Anchor Verification Sweep",
        "Plan Missed-Items Data-Flow Sweep",
        "fold-ledger-regression-sweep-with-introduction-bisect",
        "reviewer-number-reconciliation-by-payload-shape-sweep",
        "ensure-core-await-sweep-ast",
        "Mechanism-removal counter-mutation and blind-spot matrix",
        "ab-partition-sweep-two-shot-signflip",
    }
)

#: UNKNOWN-WITH-IDIOMS — a skill that carries destructive-sounding

#: UNKNOWN-WITH-IDIOMS — a skill that carries destructive-sounding
#: PROCEDURES but maps to NO class in the class registry. It is not
#: in the UNCLASSIFIED group either: it is not a disk class at all.
#:
#: SOURCE: ``install-opendesign`` is the capability resolver's
#: installer skill (``daemon/services/capability_resolver.py`` names
#: it as the installer for a missing capability); it carries the
#: install IDIOMS (node/nvm bootstrap, clone/build, durable run) and
#: no disk class. It is reported as unknown — NEVER refused, and
#: NEVER invented a class for.
DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS: frozenset[str] = frozenset(
    {"install-opendesign"}
)

#: The classification tokens carried by a report.
DESTRUCTIVE_CLASSIFICATION_EXECUTES: str = "executes"
DESTRUCTIVE_CLASSIFICATION_DELEGATING: str = "delegating"
DESTRUCTIVE_CLASSIFICATION_UNCLASSIFIED: str = "unclassified"
DESTRUCTIVE_CLASSIFICATION_UNKNOWN_WITH_IDIOMS: str = "unknown-with-idioms"

#: THE skill -> class_key MAP — the ONE enumeration surface.  It is
#: the union of the EXECUTES and DELEGATING maps; the two groups stay
#: separate above because their SOURCE notes differ, but a consumer
#: that asks "which class keys does this skill map to?" reads THIS.
SKILL_CLASS_MAP: dict[str, tuple[str, ...]] = {
    **DESTRUCTIVE_SKILL_CLASS_EXECUTES,
    **DESTRUCTIVE_SKILL_CLASS_DELEGATING,
}


def destructive_skill_names() -> frozenset[str]:
    """The names in the DESTRUCTIVE CLASS REGISTRY — DERIVED, not kept.

    A member of this set carries a ``class_key`` (EXECUTES or
    DELEGATING).  The UNCLASSIFIED / UNKNOWN-WITH-IDIOMS groups are
    NOT members: they have no class key, so admitting them would
    mean inventing one.

    The set is recomputed from the map on every call — it is a
    ``frozenset`` over at most a handful of names, so there is no
    cache to drift.
    """
    return frozenset(SKILL_CLASS_MAP)


def destructive_class_keys(name: Any) -> tuple[str, ...]:
    """The destructive class keys a skill maps to (the skill -> class map).

    Empty when the skill maps to no class — including the UNCLASSIFIED
    and UNKNOWN-WITH-IDIOMS families, which have NO class key by
    construction.
    """
    if name is None:
        return ()
    return SKILL_CLASS_MAP.get(str(name), ())


def is_destructive_class_skill(name: Any) -> bool:
    """True iff ``name`` is a member of the destructive class registry."""
    if name is None:
        return False
    return str(name) in SKILL_CLASS_MAP


def classify_destructive_capability(name: Any) -> Optional[str]:
    """The destructive-capability classification of a skill name.

    Returns ``"executes"``, ``"delegating"``, ``"unclassified"``,
    ``"unknown-with-idioms"`` or ``None``. The classification comes from
    the EXPLICIT registries in this module — never inferred from the
    body text at runtime.
    """
    if name is None:
        return None
    text = str(name)
    if text in DESTRUCTIVE_SKILL_CLASS_EXECUTES:
        return DESTRUCTIVE_CLASSIFICATION_EXECUTES
    if text in DESTRUCTIVE_SKILL_CLASS_DELEGATING:
        return DESTRUCTIVE_CLASSIFICATION_DELEGATING
    if text in DESTRUCTIVE_CAPABILITY_UNCLASSIFIED:
        return DESTRUCTIVE_CLASSIFICATION_UNCLASSIFIED
    if text in DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS:
        return DESTRUCTIVE_CLASSIFICATION_UNKNOWN_WITH_IDIOMS
    return None
