"""The CARRIER ENUM TABLE + the in-band counts (P4 T4.5, T4.3).

PURE DATA MODULE — dormant, import-time-side-effect-free. It touches no
DB, no network and no filesystem at import time; the one filesystem
walker (``derive_context_kinds``) runs ONLY when a test or a pack calls
it, against the tree root the caller names.

WHAT THIS TABLE IS (T4.5)
=========================
The carrier enum's CONTENT is P4's to carry: the classifier harness
(``daemon/services/learning_engine/classifier.py``) consumes carrier
properties and never defines the carriers. This module carries them as
DATA:

* the 15 repo-wide ``CONTEXT_KIND_*`` constants, each with its
  definition site, its DEAD flag, and a note where one is derivable;
* the 9 / 15 / ~16+ reconciliation, with the injector count OPEN;
* per-carrier receipt availability (IN / OUT) and the D4.7 carrier
  properties in the classifier's INPUT contract, verbatim;
* T4.3's in-band counts with their anchors, mechanisms and caveats.

ONE LABEL, ONE POPULATION: the ``carrier_id`` of every record here is
the CONTEXT KIND VALUE string — the same population the table lists.
No second vocabulary is merged into it.

THE WRITE-SHAPE FENCE: this module is scanned by the Phase 1 pack
(``test/packs/learning_engine_registry_unit_test.sh``, AC12) for
mutation verbs; it is a census, so it names no mutation path anywhere.
"""

from __future__ import annotations

import ast
import pathlib
from typing import Any

#: The 15 repo-wide ``CONTEXT_KIND_*`` constants, in file order. Each
#: row: the constant NAME, the KIND VALUE it binds, the definition site
#: (file:line at worktree HEAD 856e9944f), the DEAD flag, and a note
#: where one is derivable from the code.
CONTEXT_KINDS: tuple[dict[str, Any], ...] = (
    {
        "constant": "CONTEXT_KIND_PROJECT",
        "kind": "project",
        "source": "daemon/services/context_messages.py:131",
        "dead": False,
        "note": "the related-project block; KV metadata merges into the same block (ADR-11)",
    },
    {
        "constant": "CONTEXT_KIND_SHARED_CONTEXT",
        "kind": "shared_context",
        "source": "daemon/services/context_messages.py:132",
        "dead": False,
        "note": "",
    },
    {
        "constant": "CONTEXT_KIND_AUTO_LOAD_SKILLS",
        "kind": "auto_load_skills",
        "source": "daemon/services/context_messages.py:133",
        "dead": False,
        "note": "innate auto-load skill blocks; stable per-instance+agent message id",
    },
    {
        "constant": "CONTEXT_KIND_SKILLS",
        "kind": "skills",
        "source": "daemon/services/context_messages.py:134",
        "dead": False,
        "note": "dynamic-skill injection blocks; the ONE carrier with a usage table (skill_usage_records)",
    },
    {
        "constant": "CONTEXT_KIND_TASK_CONTEXT",
        "kind": "task_context",
        "source": "daemon/services/context_messages.py:135",
        "dead": False,
        "note": "send_message task-context injection; truncated at the tool layer before it reaches the turn",
    },
    {
        "constant": "CONTEXT_KIND_BLUEPRINT",
        "kind": "blueprint",
        "source": "daemon/services/context_messages.py:136",
        "dead": False,
        "note": "",
    },
    {
        "constant": "CONTEXT_KIND_PROJECT_SCOPE_GUIDE",
        "kind": "project_scope_guide",
        "source": "daemon/services/context_messages.py:137",
        "dead": False,
        "note": "",
    },
    {
        "constant": "CONTEXT_KIND_SHARED_META_KV",
        "kind": "shared_meta_kv",
        "source": "daemon/services/context_messages.py:145",
        "dead": False,
        "note": "",
    },
    {
        "constant": "CONTEXT_KIND_SYMPTOM_REPAIR",
        "kind": "symptom_repair",
        "source": "daemon/services/context_messages.py:191",
        "dead": False,
        "note": "",
    },
    {
        "constant": "CONTEXT_KIND_CHILD_REPORT_CHECK",
        "kind": "child_report_check",
        "source": "daemon/services/context_messages.py:205",
        "dead": True,
        "note": (
            "DEAD — its producer was removed from the tree on 2026-09-18 (D-CTD-7). The constant "
            "is KEPT so the resolver-side detector _is_child_report_check_note "
            "(daemon/services/context_block.py:134-143) still recognises note-shaped messages "
            "that older agents preserved through compaction."
        ),
    },
    {
        "constant": "CONTEXT_KIND_SNAPSHOT_DIGEST",
        "kind": "snapshot_digest",
        "source": "daemon/services/context_messages.py:216",
        "dead": False,
        "note": "wrapper + body with a token injection ceiling",
    },
    {
        "constant": "CONTEXT_KIND_MEMOIR",
        "kind": "memoir",
        "source": "daemon/services/context_messages.py:226",
        "dead": False,
        "note": "",
    },
    {
        "constant": "CONTEXT_KIND_MEMOIR_REFRESH",
        "kind": "memoir_refresh",
        "source": "daemon/services/context_messages.py:246",
        "dead": False,
        "note": "",
    },
    {
        "constant": "CONTEXT_KIND_JOINED_ROOM",
        "kind": "joined_room",
        "source": "daemon/services/joined_room_context.py:66",
        "dead": False,
        "note": "team room context block",
    },
    {
        "constant": "CONTEXT_KIND_POK",
        "kind": "pok",
        "source": "daemon/services/pok_context.py:53",
        "dead": False,
        "note": "the POK admission block, rendered per view",
    },
)

#: The dead kind's value, named once so a reader greps one token.
DEAD_KIND: str = "child_report_check"

#: The 9 / 15 / ~16+ reconciliation (T4.5 item 2). The OPEN part is
#: marked OPEN and no total is claimed for it.
CENSUS_RECONCILIATION: dict[str, Any] = {
    "spec_review_count": 9,
    "spec_review_status": (
        "RELAYED — the review's SPEC number, NOT a code-derived count; the plan "
        "labels it as the review's own figure"
    ),
    "constant_count": 15,
    "constant_count_status": (
        "code-derived — the repo-wide CONTEXT_KIND_* constant vocabulary; G4.9 "
        "proves table == tree by AST set equality"
    ),
    "injector_count": "~16+ (OPEN)",
    "injector_count_status": (
        "OPEN — the first census missed eight [SYSTEM CONTEXT: injector sites "
        "(listed below); the census is not closed and NO injector total is claimed"
    ),
}

#: The eight [SYSTEM CONTEXT: injector sites the first census missed —
#: carried at their CURRENT lines (the plan's D4.8 list; every anchor
#: verified against the tree on 2026-12-05). Two of the eight are
#: builder-mediated (no literal at the site) — recorded as such.
FIRST_CENSUS_MISSED_SITES: tuple[dict[str, Any], ...] = (
    {
        "file": "daemon/compaction.py",
        "line": 1154,
        "what": "the Compacted Context wrapper (literal)",
    },
    {
        "file": "daemon/compaction.py",
        "line": 2054,
        "what": "the Compaction Notice constant (literal)",
    },
    {
        "file": "daemon/graph.py",
        "line": 5257,
        "what": "the Completion Check Nudge header (literal)",
    },
    {
        "file": "daemon/graph.py",
        "line": 5331,
        "what": "the Final Report Reminder header (literal)",
    },
    {
        "file": "daemon/graph.py",
        "line": 5343,
        "what": "the bundled-call Final Report Reminder header (literal)",
    },
    {
        "file": "daemon/services/room_nudge.py",
        "line": 373,
        "what": "the Team Room Nudge (literal)",
    },
    {
        "file": "daemon/services/context_messages.py",
        "line": 277,
        "what": "the snapshot digest wrapper — BUILDER-MEDIATED (CONTEXT_PREFIX/SUFFIX; no literal at the site)",
    },
    {
        "file": "daemon/services/context_messages.py",
        "line": 1837,
        "what": "the auto-load skills builder — BUILDER-MEDIATED (no literal at the site)",
    },
)

#: The HEAD re-scan of the injector census (2026-12-05, worktree HEAD
#: 69e387c4): the census stays OPEN, and the drift is recorded rather
#: than silently reconciled.
HEAD_RESCAN_NOTE: dict[str, str] = {
    "rescan_date": "2026-12-05 (worktree HEAD 69e387c4)",
    "graph_literal_sites_now": (
        "daemon/graph.py:5257 (the Completion Check Nudge header), :5331 and "
        ":5343 (the two Final Report Reminder headers) — the first census's "
        "graph.py anchors have DRIFTED to these lines (the plan's D4.8 carries "
        "the current ones)"
    ),
    "builder_mediated_note": (
        "context_messages.py:277 and :1837 build through the CONTEXT_PREFIX/"
        "CONTEXT_SUFFIX wrappers, so a literal '[SYSTEM CONTEXT:' grep cannot see "
        "them — one structural reason the census cannot close on a literal grep"
    ),
    "census_status": "OPEN",
}

#: Per-carrier D4.7 properties in the classifier's INPUT contract,
#: VERBATIM (the three keys classifier.py names). SKILLS is the only
#: carrier whose USED stage is computable in principle; every record's
#: usage_measurement_state is not-yet-computed because NO USED-side
#: measurement is published anywhere yet. Feed these to
#: classifier.classify() as-is.
CARRIER_PROPERTIES: tuple[dict[str, Any], ...] = (
    {
        "carrier_id": "project",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "shared_context",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "auto_load_skills",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "skills",
        "used_stage_computable_in_principle": True,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "task_context",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "blueprint",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "project_scope_guide",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "shared_meta_kv",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "symptom_repair",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "child_report_check",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "snapshot_digest",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "memoir",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "memoir_refresh",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "joined_room",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
    {
        "carrier_id": "pok",
        "used_stage_computable_in_principle": False,
        "usage_measurement_state": "not-yet-computed",
    },
)

#: The skills chain, with its caveat (T4.5 item 3).
SKILLS_USED_CHAIN: str = (
    "skills: ELIGIBLE - ADMITTED - INJECTED - USED is closed IN PRINCIPLE — "
    "skill_usage_records carries skill_id, instance_id, selected, applied, "
    "task_succeeded, feedback_applied, feedback_usefulness, feedback_improvement "
    "(daemon/repositories/skill/models.py:304, table at :368-372). CAVEAT: the "
    "record lands per-skill-AT-COMPLETION, not per-turn — a per-turn USED "
    "measurement is NOT available from it."
)

#: MEMOIR IS THE EXCEPTION TO THE WORDING, NOT TO THE CONCLUSION (D4.7,
#: CORRECTED 2026-12-05). Memoir DOES carry a per-item access counter
#: AND a per-episode counter statement — but the counter is
#: RETRIEVAL-driven, not USE-driven, so the USED stage stays not
#: computable in principle for memoir as well. The earlier wording
#: ("no per-item access log") was FALSE for memoir; the conclusion
#: survives on the retrieval-vs-use distinction, not on the counter's
#: absence.
MEMOIR_ACCESS_COUNTER_EXCEPTION: str = (
    "MEMOIR IS THE EXCEPTION TO THE WORDING, NOT TO THE CONCLUSION: memoir "
    "DOES carry a per-item access counter — last_accessed_at + access_count "
    "(daemon/repositories/memoir/models.py:279-284) — and a per-episode "
    "counter statement (_MEMOIR_MARK_RECALLED_SQL, "
    "daemon/repositories/memoir/repository.py:510-512, called ONLY by the "
    "recall service). But the counter is RETRIEVAL-driven, not USE-driven: it "
    "names no instance and records no USE event, and there is still no usage "
    "table, no feedback hook and no per-item USE log for memoir ⇒ the USED "
    "stage stays NOT COMPUTABLE IN PRINCIPLE for memoir too, and D=0-BY-PROOF "
    "holds on the retrieval-vs-use distinction, NOT on the counter's absence."
)

#: The structural limit behind every other carrier's D verdict (T4.5
#: item 3): a PROOF about mechanism, never a measurement. The memoir
#: exception is NAMED here and spelled out in
#: :data:`MEMOIR_ACCESS_COUNTER_EXCEPTION` (one text, one place).
STRUCTURAL_LIMIT_PROOF: str = (
    "every carrier other than skills: the USED stage is NOT computable in "
    "principle — no usage table, no feedback hook, and no per-item USE log "
    "names its items together with an instance id. POK's counter is "
    "query-path only (the ledger records injection, not use; the note that "
    "says access_count cannot disambiguate query-vs-injection is at "
    "daemon/repositories/pok/models.py:217-219, and the counter itself is the "
    "POK ROW's access_count field at :384 on ProjectOperatingKnowledge — the "
    "ledger class carries no such column). MEMOIR IS THE NAMED EXCEPTION TO "
    "THE WORDING, NOT TO THE CONCLUSION — see "
    "MEMOIR_ACCESS_COUNTER_EXCEPTION for its counter anchors and the "
    "retrieval-vs-use distinction. The 'no per-item access log' wording "
    "therefore applies ONLY to the carriers that have none (the plan's RAG / "
    "snapshot / blueprint / project metadata / critical notes). There is NO "
    "POK feedback tool anywhere in the tree — that tool's NAME occurs NOWHERE "
    "in the tree's code (a repo-wide search finds ZERO occurrences; measured "
    "2026-12-05 at HEAD 69e387c4). "
    "D=0-BY-PROOF is therefore a STRUCTURAL LIMIT, never a measurement."
)

#: Per-carrier receipt availability (T4.5 item 3): IN means a structured
#: per-instance delivery row EXISTS for that carrier; OUT means it does
#: not, and the delivery is visible only in the rendered turn text.
_RECEIPT_OUT_EVIDENCE: str = (
    "no per-item, per-instance row names this carrier's items with an instance "
    "id — the delivery is visible only in the rendered turn text (an in-band "
    "count at best), never as a structured row"
)

RECEIPT_AVAILABILITY: tuple[dict[str, Any], ...] = (
    {
        "kind": "project",
        "receipt": "OUT",
        "evidence": _RECEIPT_OUT_EVIDENCE,
    },
    {
        "kind": "shared_context",
        "receipt": "OUT",
        "evidence": _RECEIPT_OUT_EVIDENCE,
    },
    {
        "kind": "auto_load_skills",
        "receipt": "OUT",
        "evidence": _RECEIPT_OUT_EVIDENCE,
    },
    {
        "kind": "skills",
        "receipt": "IN",
        "evidence": (
            "skill_usage_records rows carry instance_id with the "
            "selected/applied flags (daemon/repositories/skill/models.py:304, "
            "table at :368-372) — per-skill-AT-COMPLETION, not per-turn"
        ),
    },
    {
        "kind": "task_context",
        "receipt": "OUT",
        "evidence": _RECEIPT_OUT_EVIDENCE,
    },
    {
        "kind": "blueprint",
        "receipt": "OUT",
        "evidence": _RECEIPT_OUT_EVIDENCE,
    },
    {
        "kind": "project_scope_guide",
        "receipt": "OUT",
        "evidence": _RECEIPT_OUT_EVIDENCE,
    },
    {
        "kind": "shared_meta_kv",
        "receipt": "OUT",
        "evidence": _RECEIPT_OUT_EVIDENCE,
    },
    {
        "kind": "symptom_repair",
        "receipt": "OUT",
        "evidence": _RECEIPT_OUT_EVIDENCE,
    },
    {
        "kind": "child_report_check",
        "receipt": "OUT",
        "evidence": _RECEIPT_OUT_EVIDENCE,
    },
    {
        "kind": "snapshot_digest",
        "receipt": "OUT",
        "evidence": _RECEIPT_OUT_EVIDENCE,
    },
    {
        "kind": "memoir",
        "receipt": "OUT",
        "evidence": (
            "memoir HAS a per-item access counter (last_accessed_at + "
            "access_count, daemon/repositories/memoir/models.py:279-284) and a "
            "per-episode counter statement "
            "(daemon/repositories/memoir/repository.py:510-512) — but it is "
            "RETRIEVAL-driven: it names no instance and records no USE event, "
            "so no per-instance delivery row exists for this carrier either"
        ),
    },
    {
        "kind": "memoir_refresh",
        "receipt": "OUT",
        "evidence": (
            "the refresh block rides the same memoir rows and the same "
            "RETRIEVAL-driven counter (daemon/repositories/memoir/models.py:279-284) "
            "— no per-instance delivery row names this carrier's items"
        ),
    },
    {
        "kind": "joined_room",
        "receipt": "OUT",
        "evidence": _RECEIPT_OUT_EVIDENCE,
    },
    {
        "kind": "pok",
        "receipt": "IN",
        "evidence": (
            "the ledger's RETRIEVAL rows carry the instance attribution through "
            "the fixed read count_ledger_instance_coverage (source IN "
            "('injection','query') is the ledger's own vocabulary, "
            "daemon/repositories/pok/models.py:238 and the check at :508). The "
            "instance column lands with the parallel repository lane — this "
            "census consumes the READ, never the column, so the IN is "
            "structural-by-contract at this HEAD, not a column pin"
        ),
    },
)

# ---------------------------------------------------------------------------
# T4.3 — the in-band counts: PIN + CAVEAT, not a read
# ---------------------------------------------------------------------------

#: The caveat carried by every in-band count row (D2.12's conclusion,
#: restated per count so the tally cannot be read as weakening it).
IN_BAND_COUNT_CAVEAT: str = (
    "an in-band prose count is NOT a structured receipt field — it is rendered "
    "text, it carries no machine-readable cut-set, and it is unreachable from "
    "any table"
)

#: The importability caveat: neither count can be read programmatically.
IN_BAND_COUNT_IMPORT_NOTE: str = (
    "neither count is importable as a function or constant — this row is a PIN "
    "+ CAVEAT, not a read"
)

#: T4.3's in-band counts, each with its file:line anchor and mechanism.
#: Row 3 (critical notes) has TWO producers by TWO mechanisms.
IN_BAND_COUNTS: tuple[dict[str, str], ...] = (
    {
        "count": "the POK block's omitted-entry count",
        "anchor": (
            "daemon/services/pok_injection.py:621-626 (the COMMITTED state at "
            "HEAD 69e387c4 — a parallel lane's uncommitted work carries the "
            "same block further down the file, so the commit is the reference)"
        ),
        "mechanism": (
            "the renderer appends a prose line 'N more entries not shown — use "
            "pok_query for the full view' from result.omitted when omitted > 0"
        ),
        "caveat": IN_BAND_COUNT_CAVEAT,
    },
    {
        "count": "the project-metadata shed count",
        "anchor": (
            "daemon/services/context_messages.py:1223 (POK_METADATA_OMITTED_TAIL_KEY "
            "= '_omitted_metadata_keys'); produced by the shed loop at :1419-1430 "
            "under the section cap POK_METADATA_SECTION_CAP_CHARS = 16384 (:1222)"
        ),
        "mechanism": (
            "when the cap forces shedding, the section carries a synthetic tail "
            "key whose value is the number of shed metadata keys"
        ),
        "caveat": IN_BAND_COUNT_CAVEAT,
    },
    {
        "count": "the critical-notes dropped count",
        "anchor": (
            "TWO producers: the renderer's own local hidden_count "
            "(daemon/services/context_messages.py:1048, computed :1072-1091, "
            "rendered :1089) and the selection orchestrator's per-row sentinel "
            "__hint_drop_count (daemon/services/critical_notes_selection_"
            "orchestrator.py:351-359, consumed at context_messages.py:1049-1057, "
            "rendered :1098)"
        ),
        "mechanism": (
            "the renderer's local hidden_count fires when the character cap cuts "
            "whole rows; separately the orchestrator attaches a __hint_drop_count "
            "sentinel to the last surviving row and the renderer consumes-and-"
            "strips it; BOTH render the same canonical '- ...(N additional notes "
            "not shown — use project_cn_list for the full view)' line, so an "
            "operator grep cannot tell them apart"
        ),
        "caveat": IN_BAND_COUNT_CAVEAT,
        "importability": IN_BAND_COUNT_IMPORT_NOTE,
    },
)


# ---------------------------------------------------------------------------
# The derivation helper (T4.5 item 5) — called by tests/packs, NEVER at
# import time
# ---------------------------------------------------------------------------

def derive_context_kinds(tree_root: Any) -> tuple[dict[str, Any], ...]:
    """Derive the repo-wide ``CONTEXT_KIND_*`` vocabulary from a tree root.

    AST-based — it reads constant NAMES bound to constant STRING values,
    not text — so a farm copy or a mutated tree can be scanned too and a
    16th constant in a farm turns the G4.9 set equality RED. One record
    per (constant, value) pair, with EVERY definition site (a test-local
    re-binding of the same pair rides along as a second site, never as a
    second label). Sorted by (kind, constant). Reads the given root
    only — there is no default tree.
    """
    root = pathlib.Path(tree_root)
    found: dict[tuple[str, str], list[str]] = {}
    for path in sorted(root.rglob("*.py")):
        parts = path.parts
        if ".git" in parts or "__pycache__" in parts or ".venv" in parts:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "CONTEXT_KIND_" not in text:
            continue
        try:
            parsed = ast.parse(text, filename=str(path))
        except (SyntaxError, ValueError, RecursionError):
            continue
        for node in ast.walk(parsed):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if not (
                    isinstance(target, ast.Name)
                    and target.id.startswith("CONTEXT_KIND_")
                ):
                    continue
                value = node.value
                if not (
                    isinstance(value, ast.Constant) and isinstance(value.value, str)
                ):
                    continue
                key = (target.id, value.value)
                site = str(path.relative_to(root)) + ":" + str(node.lineno)
                found.setdefault(key, []).append(site)
    return tuple(
        {
            "constant": name,
            "kind": kind,
            "sources": sites,
            "source": sites[0],
        }
        for (name, kind), sites in sorted(
            found.items(), key=lambda item: (item[0][1], item[0][0])
        )
    )

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
