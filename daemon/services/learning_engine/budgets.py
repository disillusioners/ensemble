"""The SIX delivery budgets' render contract (P2 T2.6).

PURE DATA MODULE — dormant, import-time-side-effect-free.

D2.12: the six budgets are six, and the report shows DELIVERED-vs-EXISTS
WITHOUT claiming a cut-set. The observability class per budget is one
of three:

* ``in-band count`` — the count is rendered in the carrier's own text;
* ``needs a code change`` — the count is observable only as prose;
* ``dropped before admission`` — the drop happens inside the search and
  never reaches the injector.

**⇒ NO BUDGET CUT IS OBSERVABLE AS A STRUCTURED RECEIPT FIELD AT ANY
SEAM.** An in-band prose count is NOT a receipt field: it is rendered
text, it carries no machine-readable cut-set, and it is unreachable from
any table. That conclusion is printed ADJACENT to the table, so the
tally cannot be read as weakening it.

The skills cap is a SEARCH-RESULT cap, not a delivery cap: the carrier
is unbounded in bytes once selected.
"""

from __future__ import annotations

from typing import Any

from .value_shape import value_block

#: The three observability classes (D2.12).
OBSERVABILITY_CLASSES: tuple[str, ...] = (
    "in-band count",
    "needs a code change",
    "dropped before admission",
)

#: The columns of a budget row.
BUDGET_COLUMNS: tuple[str, ...] = (
    "budget",
    "value",
    "home",
    "observability_class",
    "what_survives",
    "what_is_lost",
)

#: The binding conclusion, printed adjacently to the table (D2.12, E7).
BUDGET_CONCLUSION = "no budget cut is observable as a structured receipt field at any seam"

#: The same conclusion, unabridged — it is printed so the tally change
#: is not read as weakening it.
BUDGET_CONCLUSION_FULL = (
    "NO BUDGET CUT IS OBSERVABLE AS A STRUCTURED RECEIPT FIELD AT ANY SEAM — "
    "an in-band prose count is NOT a structured receipt field: it is rendered "
    "text, it carries no machine-readable cut-set, and it is unreachable from "
    "any table."
)

#: The TWO drops that happen BEFORE admission (E7). Both are
#: search-result caps, not delivery budgets.
PRE_ADMISSION_DROPS: tuple[dict[str, str], ...] = (
    {
        "drop": "the skills search-result slice",
        "anchor": "daemon/services/skill_search_service.py:1682",
        "note": (
            "max_inject_skills=2 is applied INSIDE the search, so the drop "
            "never reaches the injector"
        ),
    },
    {
        "drop": "the blueprint matcher's max_results",
        "anchor": "daemon/services/blueprint_matcher.py:162, :188",
        "note": (
            "max_results=5 is a search-result cap, not a delivery budget — the "
            "blueprint block is bounded downstream by the token budget"
        ),
    },
)

#: The skills row's classification — a SEARCH-RESULT cap, not a delivery
#: cap. Carried verbatim because a reader who misses it reads the cap as
#: a delivery bound.
SKILLS_CAP_CLASSIFICATION = "SEARCH-RESULT cap — not a delivery cap"


def _cap(value: str, method: str, coverage: str, timestamp: str) -> dict[str, Any]:
    return value_block(value, method, coverage, timestamp)


#: The SIX budgets, transcribed from the consolidation map's §5
#: (E7's tally). Every row's ``value`` is a LIST of value blocks — one
#: per cap — so each bound carries its own read site.
BUDGETS: tuple[dict[str, Any], ...] = (
    {
        "budget": "POK_BLOCK_MAX_CHARS + POK_BLOCK_MAX_ENTRIES",
        "value": [
            _cap(
                "POK_BLOCK_MAX_CHARS=2900 chars (full rendered block incl. wrapper, per view)",
                "daemon/services/pok_service.py:154",
                "the POK admission block, per view",
                "code constant — a configured bound, not a measurement",
            ),
            _cap(
                "POK_BLOCK_MAX_ENTRIES=8 entries (per view)",
                "daemon/services/pok_service.py:156",
                "the POK admission block, per view",
                "code constant — a configured bound, not a measurement",
            ),
        ],
        "home": "POK admission",
        "observability_class": "in-band count",
        "drops_before_admission": False,
        "pre_admission_drop": "",
        "what_survives": (
            'the in-band hint "(N more entries not shown — use pok_query for the '
            'full view)"'
        ),
        "what_is_lost": "WHICH budget cut a row, and the excluded SLUGS",
        "anchors": "daemon/services/pok_service.py:154, :156; hint at daemon/services/pok_injection.py:621-628",
    },
    {
        "budget": "max_inject_skills",
        "value": [
            _cap(
                "max_inject_skills=2 (applied inside the SEARCH)",
                "daemon/config.py:6734",
                "the skill-search candidate slice",
                "code constant — a configured bound, not a measurement",
            ),
            _cap(
                "the drop happens at skill_search_service.py:1682 (candidates[:max_results])",
                "daemon/services/skill_search_service.py:1682",
                "the skill-search candidate slice",
                "code constant — a configured bound, not a measurement",
            ),
        ],
        "home": "skill search",
        "observability_class": "dropped before admission",
        "drops_before_admission": True,
        "pre_admission_drop": "the skills search-result slice",
        "what_survives": (
            "nothing in-band — the drop happens inside the search and never "
            "reaches the injector; the cap is a SEARCH-RESULT cap — not a "
            "delivery cap (the carrier is unbounded in bytes once selected)"
        ),
        "what_is_lost": "the dropped candidates' ids (the count itself is structural)",
        "anchors": "daemon/config.py:6734; drop at daemon/services/skill_search_service.py:1682",
    },
    {
        "budget": "SCOPE_TAU + BUDGET_TOKENS_CL100K + max_results",
        "value": [
            _cap(
                "SCOPE_TAU=0.70 (blueprint scope)",
                "daemon/services/_blueprint_scope.py:80",
                "the blueprint scope budget",
                "code constant — a configured bound, not a measurement",
            ),
            _cap(
                "BUDGET_TOKENS_CL100K=2338 (blueprint scope)",
                "daemon/services/_blueprint_scope.py:105",
                "the blueprint scope budget",
                "code constant — a configured bound, not a measurement",
            ),
            _cap(
                "max_results=5 (blueprint matcher)",
                "daemon/services/blueprint_matcher.py:162, :188",
                "the blueprint matcher candidate slice",
                "code constant — a configured bound, not a measurement",
            ),
        ],
        "home": "blueprint scope",
        "observability_class": "needs a code change",
        "drops_before_admission": True,
        "pre_admission_drop": "the blueprint matcher's max_results",
        "what_survives": "the scope outcome as PROSE only",
        "what_is_lost": (
            "retained_trimmable_paragraphs, area_paragraphs, scoped_chars and the "
            "fired rule — ScopeOutcome.detail is COMPUTED THEN DISCARDED"
        ),
        "anchors": "daemon/services/_blueprint_scope.py:80, :105, :152-171; max_results=5 at daemon/services/blueprint_matcher.py:162, :188; detail dropped at daemon/services/context_messages.py:2518-2519",
    },
    {
        "budget": "POK_METADATA_SECTION_CAP_CHARS (+ key cap)",
        "value": [
            _cap(
                "POK_METADATA_SECTION_CAP_CHARS=16384 chars (the project-metadata section)",
                "daemon/services/context_messages.py:1222",
                "the project-metadata section",
                "code constant — a configured bound, not a measurement",
            ),
            _cap(
                "key cap=2000 chars (the shed tail key)",
                "daemon/services/context_messages.py:1223",
                "the project-metadata section",
                "code constant — a configured bound, not a measurement",
            ),
        ],
        "home": "project metadata",
        "observability_class": "in-band count",
        "drops_before_admission": False,
        "pre_admission_drop": "",
        "what_survives": "the in-band `_omitted_metadata_keys`",
        "what_is_lost": "the shed ORDER",
        "anchors": "daemon/services/context_messages.py:1222, :1223; written :1367, :1414, :1428",
    },
    {
        "budget": "_CRITICAL_NOTES_DEFAULT_SECTION_CHAR_CAP (+ tail_cap)",
        "value": [
            _cap(
                "_CRITICAL_NOTES_DEFAULT_SECTION_CHAR_CAP=12000 chars (the critical-notes section)",
                "daemon/services/context_messages.py:868",
                "the critical-notes section",
                "code constant — a configured bound, not a measurement",
            ),
            _cap(
                "tail_cap=6 notes (the critical-notes tail)",
                "daemon/services/critical_notes_selector.py:66",
                "the critical-notes section",
                "code constant — a configured bound, not a measurement",
            ),
        ],
        "home": "critical notes",
        "observability_class": "in-band count",
        "drops_before_admission": False,
        "pre_admission_drop": "",
        "what_survives": (
            'the in-band hint "(N additional notes not shown — use project_cn_list '
            'for the full view)"'
        ),
        "what_is_lost": "which keys",
        "anchors": "daemon/services/context_messages.py:868; tail_cap at daemon/services/critical_notes_selector.py:66; hint at :1089, :1098",
    },
    {
        "budget": "SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS",
        "value": [
            _cap(
                "SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS=25000 (the snapshot-digest injection ceiling)",
                "daemon/services/context_messages.py:269",
                "the snapshot-digest injection gate",
                "code constant — a configured bound, not a measurement",
            ),
        ],
        "home": "snapshot digest",
        "observability_class": "needs a code change",
        "drops_before_admission": False,
        "pre_admission_drop": "",
        "what_survives": "the hint names the CEILING, not a dropped count",
        "what_is_lost": "everything structured (no flag, no count, no offset)",
        "anchors": "daemon/services/context_messages.py:269, hint :280-284, gate :382-424",
    },
)


class BudgetShapeError(ValueError):
    """A budget row violates the six-budget contract."""


def validate_budgets(rows: tuple[dict[str, Any], ...] = BUDGETS) -> None:
    """Validate the budget table. Raises :class:`BudgetShapeError`.

    * exactly SIX rows;
    * every row carries the six columns;
    * every row's observability class is one of the three;
    * exactly TWO rows are marked as dropping before admission;
    * the skills row carries the SEARCH-RESULT-cap classification.
    """
    rows = tuple(rows)
    if len(rows) != 6:
        raise BudgetShapeError("there are SIX budgets, got %d" % len(rows))
    for row in rows:
        missing = [c for c in BUDGET_COLUMNS if c not in row]
        if missing:
            raise BudgetShapeError("budget %r is missing columns: %s" % (row.get("budget"), missing))
        if row.get("observability_class") not in OBSERVABILITY_CLASSES:
            raise BudgetShapeError(
                "budget %r has an unknown observability class: %r"
                % (row.get("budget"), row.get("observability_class"))
            )
    pre = [r for r in rows if r.get("drops_before_admission") is True]
    if len(pre) != 2:
        raise BudgetShapeError(
            "exactly TWO budgets drop before admission, got %d" % len(pre)
        )
    skills = [r for r in rows if r.get("budget") == "max_inject_skills"]
    if len(skills) != 1:
        raise BudgetShapeError("the skills budget row is missing or duplicated")
    if SKILLS_CAP_CLASSIFICATION not in (skills[0].get("what_is_lost") or "") + (
        skills[0].get("what_survives") or ""
    ):
        raise BudgetShapeError(
            "the skills row must carry the classification %r" % SKILLS_CAP_CLASSIFICATION
        )


def render_budgets(
    *,
    method: str = "the consolidation map's §5 six-budget table (code constants, not measurements)",
    timestamp: str = "code constants — a configured bound, not a measurement",
) -> dict[str, Any]:
    """Render the six-budget table with the conclusion ADJACENT to it.

    The payload carries no field that names which rows a budget cut, and
    no field that carries a cut-set: the conclusion states that no such
    field can exist at any seam.
    """
    validate_budgets()
    rows = []
    for row in BUDGETS:
        rendered = value_block(
            list(row["value"]),
            method,
            "the budget's configured bound (a code constant — not a measurement)",
            timestamp,
        )
        rendered.update(
            {
                "budget": row["budget"],
                "home": row["home"],
                "observability_class": row["observability_class"],
                "drops_before_admission": bool(row["drops_before_admission"]),
                "pre_admission_drop": row["pre_admission_drop"],
                "what_survives": row["what_survives"],
                "what_is_lost": row["what_is_lost"],
                "anchors": row["anchors"],
            }
        )
        rows.append(rendered)
    return {
        "rows": rows,
        "row_count": value_block(
            len(rows), method, "the six delivery budgets", timestamp
        ),
        "conclusion": BUDGET_CONCLUSION,
        "conclusion_full": BUDGET_CONCLUSION_FULL,
        "pre_admission_drops": [
            {"drop": d["drop"], "anchor": d["anchor"], "note": d["note"]}
            for d in PRE_ADMISSION_DROPS
        ],
        "skills_cap_classification": SKILLS_CAP_CLASSIFICATION,
    }

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
