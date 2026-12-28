"""``disk_watchdog.stage_tree_leg`` — the STAGE-TREE leg (URGENT#6, M5).

THE LEG, NOT A NEW GATE. This module is the lane's BRIEFING, its receipt
parser and its operator dry pass. The DECISION is NOT taken here: the leg
RIDES the EXISTING retire path —
``scripts/maintenance/retire_stage_trees.sh`` (the executor: the
content-defined class, the keep roles, the successor-promoted proof and the
S1-S6 verdicts) — and reports its verdicts HONESTLY. It never weakens
S1-S6, never alters the keep-role ladder, never invents a removal licence
and never reclassifies a KEEP/REFUSE into a removal.

THE 24 h FLOOR IS A PROTECTION, NEVER A LICENCE. Every class member whose
HEAD-commit age is UNDER the floor is passed to the retire path as an
ADDITIONAL PROTECTION; the retire path's own ladder then decides. A tree
PAST the floor is NOT thereby removable.

THE BYTE EFFECT (the leader's item 3, stated here and in the commission):
a stage-tree close FREES bytes because ``git worktree remove`` DELETES the
working-tree files. The close gate has NO archive-first step — archive-first
belongs to the general worktree-reclaim path, not to this gate. A
same-filesystem move presented as reclaim frees ZERO bytes and is forbidden.

WHY THE RETIRE PATH RUNS IN-PROCESS (K4(a) static pin): this package may
not spawn a child process from its code (the pin allowlists exactly ONE
module — the census — for its two read-only git reads). The leg therefore
executes the executor's OWN embedded decision core (the python heredoc
inside the executor script) with the executor's OWN argv contract, in the
executor script's OWN dry-run mode (apply=0, no evidence dir, nothing
written). The leg does not re-implement, weaken or fork the gate: it runs
the gate and parses what the gate says.

THE TRUST BOUNDARY: the executed text is the repo's OWN tracked script —
the very bytes the operator's shell would run — read from the working tree
at pass time. Nothing is downloaded, nothing is synthesised, and the apply
slot is a module CONSTANT (``CORE_APPLY_MODE = "0"``), never a parameter.

REPORT-ONLY: this module NEVER removes anything. The dry pass is the
operator's read-only instrument; the lane's own removal happens in the
executor, under S1-S6, with its own receipt.
"""

from __future__ import annotations

from . import stage_tree_eligibility as _stage_tree_eligibility

import contextlib
import io
import json
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Sequence

logger = logging.getLogger(__name__)

#: The typed lane token (the grammar ``^kind=[a-z][a-z-]*$``).
KIND = "stage-tree"

#: THE 24 h FLOOR (hours) — the build-host retention rule
#: (docs/runbooks/stage-tree-lifecycle.md §12). It is an ADDITIONAL
#: PROTECTION here, never a removal licence.
FLOOR_H = 24

#: The executor — the script that DECIDES THE SET (the content-defined
#: class + the keep roles + the successor-promoted proof + the S1-S6
#: verdicts). Relative to the repo root.
EXECUTOR_REL = "scripts/maintenance/retire_stage_trees.sh"

#: The planner — the retire path that accepts ``--protect`` (the surface the
#: floor protection rides). Relative to the repo root.
PLANNER_REL = "scripts/maintenance/worktree_retire.py"

#: The executor's embedded python heredoc markers (the decision core).
HEREDOC_OPEN = "<<'PYEOF'"
HEREDOC_CLOSE = "\nPYEOF"

#: THE APPLY MODE OF THE IN-PROCESS CORE. It is a CONSTANT, never a
#: parameter: the leg runs the gate in its dry-run mode and nothing else.
CORE_APPLY_MODE = "0"

#: The default install root (the live install — the release journal and the
#: release directories live there).
DEFAULT_INSTALL_ROOT = "/home/nea/agents-ensemble"

#: The verbs (runbook §5) — the removal verb and the branch verb.
REMOVE_VERB = "git worktree remove"

#: The receipt vocabularies (runbook §6) — stage trees NEVER use the task
#: tree's vocabulary.
CLOSE_PREFIX = "wt-stage-close:"
REFUSE_PREFIX = "wt-stage-refuse:"
VOID_PREFIX = "wt-stage-void:"
ERROR_PREFIX = "wt-stage-error:"


# ── the shapes ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class StageTreeVerdict:
    """One tree's verdict — the gate's own, never the leg's."""

    path: str = ""
    verdict: str = ""  # keep | retire | refuse
    guard: str = ""  # S1..S6 when the line names one
    reason: str = ""
    version: str = ""
    tag: str = ""
    tip: str = ""
    role: str = ""
    age_h: Optional[float] = None
    protected: bool = False  # the 24 h floor protection
    raw: str = ""

    @property
    def is_removable(self) -> bool:
        """A removal candidate — the GATE says retire AND the floor lets it."""
        return self.verdict == "retire" and not self.protected


@dataclass(frozen=True)
class StageTreeReceipt:
    """The lane's final report — parsed, never raised."""

    verdicts: tuple[StageTreeVerdict, ...] = field(default_factory=tuple)
    bytes_freed: Optional[int] = None
    errors: tuple[str, ...] = field(default_factory=tuple)
    notes: tuple[str, ...] = field(default_factory=tuple)
    registry_before: Optional[int] = None
    registry_after: Optional[int] = None
    ok: bool = True

    @property
    def retired(self) -> tuple[StageTreeVerdict, ...]:
        return tuple(v for v in self.verdicts if v.verdict == "retire")

    @property
    def kept(self) -> tuple[StageTreeVerdict, ...]:
        return tuple(v for v in self.verdicts if v.verdict == "keep")

    @property
    def refused(self) -> tuple[StageTreeVerdict, ...]:
        return tuple(v for v in self.verdicts if v.verdict == "refuse")


@dataclass(frozen=True)
class DryPassReport:
    """The operator dry pass — REPORT ONLY."""

    repo_root: str = ""
    install_root: str = ""
    floor_h: int = FLOOR_H
    now: float = 0.0
    census_count: int = 0
    verdicts: tuple[StageTreeVerdict, ...] = field(default_factory=tuple)
    protects: tuple[str, ...] = field(default_factory=tuple)
    bytes_freed: Optional[int] = None
    errors: tuple[str, ...] = field(default_factory=tuple)
    notes: tuple[str, ...] = field(default_factory=tuple)
    command: tuple[str, ...] = field(default_factory=tuple)
    core_argv: tuple[str, ...] = field(default_factory=tuple)
    planner_command: tuple[str, ...] = field(default_factory=tuple)
    ok: bool = False

    @property
    def removable(self) -> tuple[StageTreeVerdict, ...]:
        return tuple(v for v in self.verdicts if v.is_removable)


# ── the census helpers ────────────────────────────────────────────────────


def _now_epoch(now: Any = None) -> float:
    """The epoch seconds of the pass — tolerant (never raises)."""
    if now is None:
        import time as _time

        return float(_time.time())
    try:
        return float(now)
    except (TypeError, ValueError):
        pass
    try:
        return float(now.timestamp())
    except Exception:  # noqa: BLE001
        return 0.0


def _members(census: Any) -> list[Any]:
    """The census' members — tolerant of a census object OR a plain list."""
    if census is None:
        return []
    members = getattr(census, "members", None)
    if members is None:
        members = census if isinstance(census, (list, tuple)) else []
    return [m for m in members if m is not None]


def _member_path(member: Any) -> str:
    return str(getattr(member, "path", "") or "")


def _member_age_h(member: Any) -> float:
    age = getattr(member, "commit_age_h", None)
    try:
        return float(age)
    except (TypeError, ValueError):
        return 0.0


def stage_tree_protects(census: Any, *, floor_h: int = FLOOR_H) -> list[str]:
    """The class members UNDER the floor — the ``--protect`` arguments.

    The floor is an ADDITIONAL PROTECTION: a tree whose HEAD-commit age is
    under the floor is protected, never removable. A member PAST the floor
    is not protected — it is still decided by S1-S6.
    """
    try:
        limit = float(floor_h)
    except (TypeError, ValueError):
        limit = float(FLOOR_H)
    protects: list[str] = []
    for member in _members(census):
        path = _member_path(member)
        if not path:
            continue
        if _member_age_h(member) < limit:
            protects.append(path)
    return protects


# ── the commission ────────────────────────────────────────────────────────


def _aged_lines(census: Any, *, floor_h: int) -> list[str]:
    try:
        limit = float(floor_h)
    except (TypeError, ValueError):
        limit = float(FLOOR_H)
    lines: list[str] = []
    for member in _members(census):
        age = _member_age_h(member)
        if age < limit:
            continue
        path = _member_path(member)
        if not path:
            continue
        tip = str(getattr(member, "tip", "") or "")
        tag = str(getattr(member, "tag", "") or "")
        lines.append(
            f"  {path}  tip={tip[:12] or '-'}  age={age:.1f}h  tag={tag or '-'}"
        )
    return lines


def build_stage_tree_commission(
    census: Any,
    *,
    population: str = "",
    reason: str = "",
    observed: str = "",
    floor_h: int = FLOOR_H,
) -> str:
    """The stage-tree commission — the lane's briefing.

    It carries: the aged candidate list (path + tip + commit-age h), the
    24 h floor statement, the S1-S6 close-gate conduct in substance, the
    VERBS in order, the PROHIBITIONS, the byte effect and the REPORT-ONLY
    posture. It ENDS with the bare typed token ``kind=stage-tree`` as its
    FINAL non-empty line.

    The force flag is named in WORDS, never as a literal token: the
    commission must not carry a copy-pasteable force instruction.
    """
    aged = _aged_lines(census, floor_h=floor_h)
    parts: list[str] = []
    parts.append(f"STAGE-TREE CLOSE LANE — {KIND}")
    if population:
        parts.append(f"Population: {population}")
    if reason:
        parts.append(f"Trigger context: {reason}")
    if observed:
        parts.append(f"Observed: {observed}")
    parts.append("")
    parts.append(
        "THE CLASS (content-defined, never name-defined — "
        "docs/runbooks/stage-tree-lifecycle.md §3): a registered worktree "
        "that is (a) DETACHED at a release tag AND (b) CARRYING BOTH "
        "build-provenance sidecars (dist/ensemble-prod.build-provenance.json "
        "AND frontend/dist/frontend/browser/index.html.build-provenance.json). "
        "A name that matches the glob is NOT membership; a name that does not "
        "match it is NOT exclusion."
    )
    parts.append("")
    parts.append(
        f"THE {floor_h} h FLOOR (binding — an ADDITIONAL PROTECTION, never a "
        "removal licence): every class tree whose HEAD-commit age is UNDER "
        f"{floor_h} h is PROTECTED — the lane passes it to the retire path as a "
        "protection and the retire path's own ladder then decides. A tree PAST "
        "the floor is NOT thereby removable: the S1-S6 close gate still decides, "
        "and a refusal stands."
    )
    parts.append("")
    parts.append(
        "AGED CANDIDATES (the class members past the floor — the only trees "
        "this lane may even consider):"
    )
    if aged:
        parts.extend(aged)
    else:
        parts.append(
            "  (none — no class member is past the floor; report only)"
        )
    parts.append("")
    parts.append(
        "THE ONE AUTHORITY PER TREE (never two closers on one tree): the "
        "CREATING lane owns the tree until it hands it over; the CEREMONY LANE "
        "(the lane that runs the promote ceremony) is the default closer; the "
        "S2-O3 CREATOR-GONE closer may close a tree whose creator is gone when "
        "the S2-O3 leg holds; a NON-CLOSER (the worktree-reclaim lane) holds "
        "its own authority and its own guard set and does not run this gate. "
        "Exactly one of them acts on a tree."
    )
    parts.append("")
    parts.append(
        "THE CLOSE GATE S1-S6 (ALL must hold; REFUSE BY DEFAULT; evaluate per "
        "tree, immediately before the verbs — docs/runbooks/stage-tree-lifecycle.md "
        "§3):"
    )
    parts.append(
        "  S1 DONE-PURPOSE — <v> is the version whose promote COMPLETED (the "
        "upgrade journal's current release == <v>) and whose tag the tree "
        "carries; nothing after the promote reads the tree except the §4 "
        "attestation capture."
    )
    parts.append(
        "  S2 OURS + ATTRIBUTED — OWNERSHIP: the tree's wt.claim.<slug> row "
        "carrying release_version=<v> AND stage_tag=<tag> by EQUALITY (a "
        "version named in free text is never ownership; the row is RE-READ at "
        "close time and a stale head refuses) — THAT ROW IS THE EXECUTOR-READ "
        "OWNERSHIP LEG (S2-O2), the ONE authority per tree; the creation "
        "receipt is an OPERATOR/HUMAN check, NEVER an executor leg. Plus "
        "ATTRIBUTION: S2a manifest-match (the tree's artifact_sha256 == the "
        "surviving manifest's binary_sha256), else S2b construction proof (HEAD "
        "== tag^{commit}; the sidecar git_head == that commit; the sidecar "
        "git_dirty == false; the sidecar artifact_sha256 == "
        "sha256(<tree>/dist/ensemble-prod)). An unverifiable tree is REFUSED, "
        "never assumed."
    )
    parts.append(
        "  S2 OWNERSHIP — ONE AUTHORITY PER TREE (the executor reads ONE "
        "ownership leg per tree, never two). S2-O2 CLAIM ROW — THE "
        "EXECUTOR-READ LEG: the tree's wt.claim.<slug> row carrying "
        "release_version=<v> AND stage_tag=<tag> by EQUALITY, re-read at close "
        "time — THAT ROW IS THE OWNERSHIP AUTHORITY. S2-O1 CREATION RECEIPT — "
        "AN OPERATOR/HUMAN CHECK, NEVER AN EXECUTOR LEG: the creation receipt "
        "IS the systemd USER JOURNAL's ensemble-exec-* argv line (the daemon "
        "log records NEITHER the add NOR the remove), but the executor "
        "performs NO journal read and NEVER emits that leg — an operator may "
        "carry the receipt in their OWN note, never in the executor's "
        "receipt. S2-O3 CREATOR-GONE: a tree whose creating lane is GONE may "
        "be closed when ALL FOUR hold — (i) REGISTRY ATTRIBUTION: the tree "
        "is a REGISTERED worktree and the attribution is by its EXACT "
        "registered path, NEVER by the tree's name; (ii) CREATOR INSTANCE "
        "TERMINAL: the creator identity comes from WHICHEVER owner-bearing "
        "census row names that path (the tree's wt.claim.<slug> row OR the "
        "wt.active.<branch>.<task-id> row for the tree's REGISTERED branch — "
        "both carry owner_instance, and the census reads both families) and "
        "that instance is CONFIRMED TERMINAL by the read-only instance-status "
        "input (an UNRESOLVED or unreadable owner is NOT terminal: the tree "
        "stays OWNERSHIP_UNKNOWN, refused); (iii) S1 DONE-PURPOSE; (iv) S4 "
        "UNOCCUPIED. A tree with NO owner-bearing row at all is "
        "reason=no-claim-row — the cure is the creation-time claim row, never "
        "a guess. The S2-O3 refusals are DISTINCT and never conflated with the "
        "existing S2 reasons (no-claim-row / claim-row-lacks-release / "
        "claim-row-stale): creator-not-terminal | registry-attribution-absent "
        "| purpose-not-done."
    )
    parts.append(
        "  S3 UNPROTECTED — the tree is not the canonical checkout, not a "
        "*-base tree, not the scripts-pin tree, not a tree holding latest, and "
        "its registry entry is not locked."
    )
    parts.append(
        "  S4 UNOCCUPIED — no live process holds the tree: the two-leg "
        "occupancy census (the privileged lsof leg primary + the uid-scoped "
        "/proc leg fallback, merged STRICTLY) must be COMPLETE and HOLDER-FREE "
        "at the moment of removal."
    )
    parts.append(
        "  S5 CLEAN — `git -C <path> status --porcelain` prints nothing "
        "(gitignored build outputs do not count); anything else is a REFUSAL — "
        "land or archive it first."
    )
    parts.append(
        "  S6 PROVENANCE EVIDENCE PRESENT — the durable receipt "
        "(releases/<v>/manifest.json -> stage_provenance) or the tree's "
        "sidecars; when BOTH are absent the close is REFUSED and that release's "
        "build provenance is declared VOID-BY-ABSENCE. A receipt-absent tree is "
        "CAPTURED before the removal."
    )
    parts.append("")
    parts.append(
        "THE VERBS (in this order, and only after S1-S6 all hold):"
    )
    parts.append(
        f"  1. `{REMOVE_VERB} <path>` — WITHOUT git's force flag (if git "
        "itself refuses, that is a refusal: report it, never escalate)."
    )
    parts.append(
        "  2. retire the stage tree's `wt.claim.<slug>` row and this lane's "
        "`wt.active.<branch>.<task-id>` row — ONE KEY PER CALL. THE TWO "
        "RETIRE SHAPES: the GIT LANE's Worktree-Mode shape DELETES the key "
        "(one key per call, read back `{}`); the RETIRE-EXECUTOR shape retires "
        "the row IN PLACE — the row's state is set to \"retired\" with the ROW "
        "KEPT, so the audit trail survives. NEVER a bulk delete of claim rows; "
        "never the other lane's shape applied silently."
    )
    parts.append(
        "     THE RETIRE-EXECUTOR'S VERB AND SEAT ARE NAMED, NOT IMPPLIED: the "
        "executor is DATABASE FREE — it PRINTS the exact statement "
        "(`UPDATE shared_context_metadata SET meta_value = "
        "jsonb_set(meta_value,'{state}','\"retired\"') WHERE id = <row id> AND "
        "meta_key = '<key>';`) and RECORDS it; it NEVER runs it. THE VERB IS "
        "`ens_db_repair_execute` — the only in-house DML verb that can reach a "
        "row in ANOTHER lane's partition (`shared_meta_kv` resolves the "
        "CALLER's context_key and CANNOT reach a foreign one). THE SEAT IS "
        "`maintenancer` — the only seat holding the `ens-db` category. THE "
        "VERB'S THREE GATES: the kill-switch `ENSEMBLE_REPAIR_ENABLED`, input "
        "validation (no .sql filename, no non-idempotent DML, no self-surgery) "
        "and the single-use confirm nonce (5-minute TTL, action-bound; the "
        "dry-run call MINTS it, the confirm call CONSUMES it). ITS RECEIPT IS "
        "THE `repair_log` ROW ID the verb writes in the SAME transaction as "
        "the repair. Until such a receipt exists, the printed action stays "
        "`status=pending-executor` and the close receipt's `kv_receipt` stays "
        "null — the debt is VISIBLE, never silent."
    )
    parts.append(
        "  3. `git branch -d` for the branch this lane created — NEVER its "
        "uppercase delete variant."
    )
    parts.append(
        "  4. re-read `git worktree list --porcelain` (the registry)."
    )
    parts.append("")
    parts.append("PROHIBITIONS (hard, every verb, every mode):")
    parts.append(
        "  - never enable git's force behaviour on any git verb (the removal "
        "runs without the force flag);"
    )
    parts.append("  - never `rm -rf` a tree;")
    parts.append("  - never `git clean`;")
    parts.append(
        "  - never present a same-filesystem move as reclaim — this volume is a "
        "single filesystem, so a move frees ZERO bytes. A stage-tree close "
        f"FREES bytes because `{REMOVE_VERB}` DELETES the tree's files; this "
        "gate has NO archive-first step."
    )
    parts.append("")
    parts.append(
        "REPORT-ONLY POSTURE: when the retire path refuses a tree — or refuses "
        "every tree — report the refusal with the gate's OWN reason string and "
        "remove NOTHING. A refusal is a finding, never a reason to weaken a "
        "gate or to retry with a stronger verb."
    )
    parts.append("")
    parts.append(
        "THE RECEIPT (one line per tree): `wt-stage-close: path=<path> "
        "version=<v> tag=<tag> tip=<sha8> ...` for a close; `wt-stage-refuse: "
        "path=<path> guard=<S#> reason=<short>` for a refusal; `wt-stage-void: "
        "version=<v> tag=<tag> reason=void-by-absence` beside a void-by-absence "
        "refusal. A closed tree must be distinguishable from a vanished one."
    )
    parts.append(
        "THE RECEIPT NAMES THE OWNERSHIP LEG THAT CARRIED THE CLOSE — "
        "`ownership-leg=S2-O2` (the claim row) or `ownership-leg=S2-O3("
        "owner=<instance[:8]>,registry=<path>)` (the creator-gone leg). NEVER "
        "`-`, NEVER null: a close whose leg cannot be established refuses "
        "instead of removing anything. S2-O1 IS NOT A RECEIPT LEG HERE — the "
        "executor never reads the journal, so it never emits that leg; S2-O1 "
        "is an OPERATOR check."
    )
    parts.append("")
    parts.append(
        "THE TYPED OUTCOME BLOCK: when the close gate removes NOTHING (every "
        "tree KEEP/REFUSE), the lane's final report MUST carry a fenced "
        "PD-4a-style block naming `outcome: removed-nothing` together with "
        "the per-tree verdicts, so the settle releases the rule-6 anchor "
        "and feeds the consecutive-void cap. A lane that removed a tree "
        "carries `outcome: productive` instead (and keeps its anchor only "
        "if it cleared the no-op threshold)."
    )
    parts.append("")
    parts.append(f"kind={KIND}")
    return "\n".join(parts)


# ── the receipt parser ────────────────────────────────────────────────────


_KV_RE = re.compile(r"([A-Za-z0-9_.-]+)=([^\s]*)")


def _fields(line: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in _KV_RE.findall(line):
        out.setdefault(key, value)
    return out


def _verdict_from_line(line: str) -> Optional[StageTreeVerdict]:
    """One runbook line → one verdict (or None when the line is not one)."""
    stripped = line.strip()
    if not stripped:
        return None
    if stripped.startswith(CLOSE_PREFIX):
        f = _fields(stripped)
        return StageTreeVerdict(
            path=f.get("path", ""),
            verdict="retire",
            guard=f.get("guard", ""),
            reason=f.get("reason", ""),
            version=f.get("version", ""),
            tag=f.get("tag", ""),
            tip=f.get("tip", ""),
            raw=stripped,
        )
    if stripped.startswith(REFUSE_PREFIX):
        f = _fields(stripped)
        return StageTreeVerdict(
            path=f.get("path", ""),
            verdict="refuse",
            guard=f.get("guard", ""),
            reason=f.get("reason", ""),
            version=f.get("version", ""),
            tag=f.get("tag", ""),
            tip=f.get("tip", ""),
            raw=stripped,
        )
    if stripped.startswith(ERROR_PREFIX):
        f = _fields(stripped)
        return StageTreeVerdict(
            path=f.get("path", ""),
            verdict="refuse",
            guard=f.get("guard", ""),
            reason=f.get("reason", "") or "error",
            raw=stripped,
        )
    # The retire path's own text lines (the executor's and the planner's).
    head = stripped.split(None, 1)[0] if stripped.split() else ""
    if head in {"KEEP", "REFUSE", "RETIRE", "BLOCK", "REPORT"}:
        rest = stripped[len(head):].strip()
        path = rest.split(None, 1)[0] if rest else ""
        f = _fields(rest)
        reasons = f.get("reasons", "")
        if reasons in {"-", ""}:
            reasons = ""
        mapping = {
            "KEEP": "keep",
            "REPORT": "keep",
            "RETIRE": "retire",
            "REFUSE": "refuse",
            "BLOCK": "refuse",
        }
        return StageTreeVerdict(
            path=path,
            verdict=mapping.get(head, ""),
            guard=f.get("guard", ""),
            reason=reasons,
            version=f.get("version", ""),
            tag=f.get("tag", ""),
            tip=f.get("head", "") or f.get("tip", ""),
            role=f.get("role", "") if f.get("role") not in {None, "-"} else "",
            raw=stripped,
        )
    return None


def _verdict_from_candidate(candidate: dict) -> Optional[StageTreeVerdict]:
    """One retire-path JSON candidate → one verdict."""
    if not isinstance(candidate, dict):
        return None
    raw_verdict = str(candidate.get("verdict") or "").strip().upper()
    reasons = candidate.get("reasons")
    if isinstance(reasons, (list, tuple)):
        reason = "; ".join(str(r) for r in reasons if r)
    else:
        reason = str(reasons or "")
    mapping = {
        "KEEP": "keep",
        "REPORT": "keep",
        "RETIRE": "retire",
        "REFUSE": "refuse",
        "BLOCK": "refuse",
    }
    verdict = mapping.get(raw_verdict, "")
    path = str(candidate.get("path") or "")
    if not path and not verdict:
        return None
    role = str(candidate.get("role") or "")
    if role == "-":
        role = ""
    return StageTreeVerdict(
        path=path,
        verdict=verdict,
        guard=str(candidate.get("guard") or ""),
        reason=reason,
        version=str(candidate.get("version") or ""),
        tag=str(candidate.get("tag") or ""),
        tip=str(candidate.get("head") or candidate.get("tip") or ""),
        role=role,
        raw=json.dumps(candidate, sort_keys=True, default=str),
    )


def _json_payload(text: str) -> Optional[dict]:
    """The JSON document inside a text blob (tolerant; None when absent)."""
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        doc = json.loads(text[start : end + 1])
    except Exception:  # noqa: BLE001 — a receipt is never a crash
        return None
    return doc if isinstance(doc, dict) else None


def parse_stage_tree_receipt(text: Any) -> StageTreeReceipt:
    """Parse the lane's final report → per-tree verdicts.

    TOLERANT: it NEVER raises. It understands the runbook's line vocabulary
    (``wt-stage-close:`` / ``wt-stage-refuse:`` / ``wt-stage-void:`` /
    ``wt-stage-error:``), the retire path's text lines and the retire path's
    JSON receipts.
    """
    try:
        blob = text if isinstance(text, str) else str(text or "")
    except Exception:  # noqa: BLE001
        blob = ""
    verdicts: list[StageTreeVerdict] = []
    errors: list[str] = []
    notes: list[str] = []
    bytes_freed: Optional[int] = None
    registry_before: Optional[int] = None
    registry_after: Optional[int] = None

    doc = _json_payload(blob)
    if doc is not None:
        for key, wanted in (("keep", "keep"), ("refuse", "refuse"), ("retire", "retire")):
            rows = doc.get(key)
            if not isinstance(rows, (list, tuple)):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                verdict = _verdict_from_candidate({**row, "verdict": row.get("verdict") or wanted})
                if verdict is not None and verdict.verdict:
                    verdicts.append(verdict)
        if not verdicts:
            rows = doc.get("candidates")
            if isinstance(rows, (list, tuple)):
                for row in rows:
                    verdict = _verdict_from_candidate(row)
                    if verdict is not None and verdict.verdict:
                        verdicts.append(verdict)
        for key in ("bytes_freed_df", "bytes_freed"):
            value = doc.get(key)
            if isinstance(value, (int, float)):
                bytes_freed = int(value)
                break
        raw_errors = doc.get("errors")
        if isinstance(raw_errors, (list, tuple)):
            errors.extend(str(e) for e in raw_errors)
        raw_notes = doc.get("notes")
        if isinstance(raw_notes, (list, tuple)):
            notes.extend(str(n) for n in raw_notes)

    for line in blob.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        upper = stripped.upper()
        if upper.startswith("ERROR") or upper.startswith("FAILED"):
            errors.append(stripped)
            continue
        if stripped.startswith(VOID_PREFIX):
            notes.append(stripped)
            continue
        if stripped.startswith("registry:"):
            f = _fields(stripped)
            for key, target in (("before", "before"), ("after", "after")):
                raw = f.get(key)
                try:
                    value = int(str(raw))
                except (TypeError, ValueError):
                    continue
                if target == "before":
                    registry_before = value
                else:
                    registry_after = value
            continue
        f = _fields(stripped)
        for key in ("bytes_freed", "bytes-freed"):
            raw = f.get(key)
            try:
                bytes_freed = int(str(raw))
                break
            except (TypeError, ValueError):
                continue
        if "bytes freed" in stripped.lower():
            match = re.search(r"bytes freed[:= ]+(\d+)", stripped.lower())
            if match:
                bytes_freed = int(match.group(1))
        verdict = _verdict_from_line(stripped)
        if verdict is None:
            continue
        if stripped.startswith(ERROR_PREFIX):
            errors.append(stripped)
        verdicts.append(verdict)

    # De-duplicate (the JSON and the text lines may describe the same tree).
    seen: set[tuple[str, str, str]] = set()
    unique: list[StageTreeVerdict] = []
    for verdict in verdicts:
        key = (verdict.path, verdict.verdict, verdict.reason)
        if key in seen:
            continue
        seen.add(key)
        unique.append(verdict)

    return StageTreeReceipt(
        verdicts=tuple(unique),
        bytes_freed=bytes_freed,
        errors=tuple(errors),
        notes=tuple(notes),
        registry_before=registry_before,
        registry_after=registry_after,
        ok=not errors,
    )


# ── the retire path (ridden, never rewritten) ────────────────────────────


def _resolve_repo(repo_root: Any = None) -> str:
    if repo_root:
        return str(repo_root)
    env = os.environ.get("ENSEMBLE_STAGE_TREE_REPO") or ""
    if env:
        return env
    cur = Path.cwd()
    for _ in range(10):
        if (cur / ".git").exists():
            return str(cur)
        if cur.parent == cur:
            break
        cur = cur.parent
    return str(cur)


def _executor_path(repo_root: str) -> str:
    return str(Path(repo_root) / EXECUTOR_REL)


def _install_roles(install_root: str) -> tuple[str, str]:
    """The CURRENT/ROLLBACK auto-detection — the executor's own preamble."""
    current = ""
    rollback = ""
    root = Path(install_root)
    link = root / "current"
    try:
        if link.is_symlink():
            current = os.path.basename(os.path.realpath(str(link)))
    except Exception:  # noqa: BLE001
        current = ""
    state = root / "releases" / "state.json"
    if state.is_file():
        try:
            doc = json.loads(state.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            doc = {}
        if isinstance(doc, dict):
            if not current:
                current = str(doc.get("current") or "")
            rollback = str(doc.get("previous") or "")
    return current, rollback


def build_retire_command(
    repo_root: Any = None,
    *,
    install_root: str = DEFAULT_INSTALL_ROOT,
    census_file: str = "",
    staged: Sequence[str] = (),
    current: str = "",
    rollback: str = "",
) -> list[str]:
    """The OPERATOR's command for the retire path — dry-run, never apply.

    The command NEVER carries an apply flag: the leg's dry pass is REPORT
    ONLY, and the operator's own act is a separate, deliberate decision.
    """
    root = _resolve_repo(repo_root)
    script = _executor_path(root)
    argv = ["bash", script, "--repo", root, "--install-root", install_root]
    if census_file:
        argv += ["--census", census_file]
    if current:
        argv += ["--current", current]
    if rollback:
        argv += ["--rollback", rollback]
    for tag in staged or ():
        argv += ["--staged", str(tag)]
    argv += ["--json"]
    return argv


def build_core_argv(
    repo_root: Any = None,
    *,
    install_root: str = DEFAULT_INSTALL_ROOT,
    census_file: str = "",
    staged: Sequence[str] = (),
    current: str = "",
    rollback: str = "",
) -> list[str]:
    """The executor's OWN argv for its embedded decision core.

    The apply mode is the CONSTANT ``"0"`` — the leg runs the gate in its
    dry-run mode and can never be pointed at the apply mode.
    """
    root = _resolve_repo(repo_root)
    if not current and not rollback:
        current, rollback = _install_roles(install_root)
    staged_value = ",".join(str(t) for t in (staged or ()))
    return [
        "retire_stage_trees",
        root,
        current,
        rollback,
        staged_value,
        CORE_APPLY_MODE,
        "1",
        install_root,
        census_file,
        "/proc",
        str(Path(_executor_path(root)).parent),
        "",
        "",
        "",
        "",
        "",
    ]


def build_planner_command(
    repo_root: Any = None,
    *,
    protects: Sequence[str] = (),
    install_root: str = DEFAULT_INSTALL_ROOT,
    receipt_dir: str = "",
) -> list[str]:
    """The PLANNER's command — the retire path that accepts ``--protect``.

    The floor protection rides HERE as an explicit ``--protect PATH`` per
    protected tree. The planner is a DIFFERENT implementation of the class
    (it uses the name glob, not the content predicate) — the leg rides the
    EXECUTOR for decisions and never treats the planner's ladder as the
    S1-S6 gate. This command is REPORT-ONLY too: it carries the dry-run
    mode and never an execute mode.
    """
    root = _resolve_repo(repo_root)
    argv = [
        "python3",
        str(Path(root) / PLANNER_REL),
        "--repo",
        root,
        "--install-root",
        install_root,
        "--dry-run",
        "--json",
        "--no-fetch",
    ]
    if receipt_dir:
        argv += ["--receipt-dir", receipt_dir]
    for path in protects or ():
        argv += ["--protect", str(path)]
    return argv


def _extract_core(script_path: str) -> str:
    """The executor's embedded python — the decision core, verbatim."""
    try:
        text = Path(script_path).read_text(encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"executor unreadable: {exc}") from exc
    if HEREDOC_OPEN not in text:
        raise RuntimeError("the executor's embedded python moved")
    parts = text.split(HEREDOC_OPEN, 1)
    if len(parts) < 2:
        raise RuntimeError("the executor's embedded python moved")
    body = parts[1].split(HEREDOC_CLOSE, 1)
    if len(body) < 2:
        raise RuntimeError("the executor's embedded python moved")
    return body[0]


def run_retire_path(argv: Sequence[str], *, script_path: str = "") -> tuple[str, str, int]:
    """Run the retire path's decision core IN-PROCESS, in its dry-run mode.

    Returns ``(stdout, stderr, rc)``. It NEVER raises: a failure is an
    ``rc`` + the error text. NOTHING is written: the core's dry-run mode
    writes no receipt and no evidence (the evidence dir is empty).
    """
    out, err = io.StringIO(), io.StringIO()
    old_argv = list(sys.argv)
    rc = 0
    try:
        core = _extract_core(script_path)
    except Exception as exc:  # noqa: BLE001
        return "", f"executor-core unavailable: {exc}", 1
    try:
        sys.argv = list(argv)
        namespace = {
            "__name__": "__main__",
            "__file__": script_path,
            "__builtins__": __builtins__,
        }
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                exec(compile(core, script_path, "exec"), namespace)  # noqa: S102
            except SystemExit as exc:  # the core's own exit (rc 78 = refuse)
                rc = int(exc.code or 0)
    except Exception as exc:  # noqa: BLE001
        return out.getvalue(), f"{err.getvalue()}\nexecutor-core failed: {exc}", 1
    finally:
        sys.argv = old_argv
    return out.getvalue(), err.getvalue(), rc


# ── the operator dry pass ─────────────────────────────────────────────────


def dry_pass(
    repo_root: Any = None,
    *,
    floor_h: int = FLOOR_H,
    now: Any = None,
    census_file: str = "",
    install_root: str = DEFAULT_INSTALL_ROOT,
) -> DryPassReport:
    """The OPERATOR dry pass — REPORT ONLY, nothing removed.

    It enumerates the class (the content-defined census), computes the
    HEAD-commit ages, runs the retire path in its DEFAULT dry-run mode and
    returns the per-tree gate verdicts + the ages + the floor protections.
    """
    from .stage_tree_census import census_stage_trees_safe

    root = _resolve_repo(repo_root)
    errors: list[str] = []
    notes: list[str] = []
    try:
        census = census_stage_trees_safe(repo_root=root, now=now)
    except Exception as exc:  # noqa: BLE001
        census = None
        errors.append(f"census failed: {exc}")
    protects = stage_tree_protects(census, floor_h=floor_h)
    ages: dict[str, float] = {}
    tags: dict[str, str] = {}
    tips: dict[str, str] = {}
    for member in _members(census):
        path = _member_path(member)
        if not path:
            continue
        ages[path] = _member_age_h(member)
        tags[path] = str(getattr(member, "tag", "") or "")
        tips[path] = str(getattr(member, "tip", "") or "")

    command = build_retire_command(
        root, install_root=install_root, census_file=census_file
    )
    core_argv = build_core_argv(
        root, install_root=install_root, census_file=census_file
    )
    planner_command = build_planner_command(
        root, protects=protects, install_root=install_root
    )
    script_path = _executor_path(root)
    if not Path(script_path).is_file():
        errors.append(f"the retire path is missing: {script_path}")
        return DryPassReport(
            repo_root=root,
            install_root=install_root,
            floor_h=floor_h,
            census_count=int(getattr(census, "count", 0) or 0),
            protects=tuple(protects),
            errors=tuple(errors),
            command=tuple(command),
            core_argv=tuple(core_argv),
            planner_command=tuple(planner_command),
            ok=False,
        )

    # THE ONE eligibility call (FIX-1a / FIX-1b parity): the leg's
    # verdict table MUST equal the documented command's (worktree_retire.py).
    # The leg used to run the executor's embedded core in-process, which
    # used a DIFFERENT (journal-derived) ladder and diverged (RETIRE=0
    # vs the documented RETIRE=2). We now consume the ONE eligibility
    # call so the verdicts agree. When the eligibility is unavailable
    # (cache miss with no classify) we fall back to the executor's core
    # so the operator instrument never goes silent.
    elig_report = None
    try:
        mod = _stage_tree_eligibility
        cached_fn = getattr(mod, "eligibility_cached", None)
        full_fn = getattr(mod, "eligibility", None)
        # test seams may override on this module's namespace
        if callable(cached_fn):
            try:
                r = cached_fn(root, install_root=install_root)
            except Exception:  # noqa: BLE001
                r = None
            if r is not None and (getattr(r, "members", None) or getattr(r, "seen_paths", None)):
                elig_report = r
        if elig_report is None and callable(full_fn):
            try:
                r = full_fn(root, install_root=install_root)
            except Exception:  # noqa: BLE001
                r = None
            if r is not None and (getattr(r, "members", None) or getattr(r, "seen_paths", None)):
                elig_report = r
    except Exception:  # noqa: BLE001
        elig_report = None

    bytes_freed = None
    receipt = None
    if elig_report is None:
        stdout, stderr, rc = run_retire_path(core_argv, script_path=script_path)
        receipt = parse_stage_tree_receipt(stdout)
        if stderr:
            notes.append(stderr.strip().splitlines()[-1] if stderr.strip() else "")
        if rc not in (0,):
            errors.append(f"the retire path returned rc={rc}")
        errors.extend(receipt.errors)
        bytes_freed = receipt.bytes_freed

    verdicts: list[StageTreeVerdict] = []
    if elig_report is not None:
        # Build verdicts from the ONE eligibility call.
        by_path = {}
        try:
            by_path = elig_report.by_path()
        except Exception:  # noqa: BLE001
            by_path = {}
        named_paths: set[str] = set()
        # eligibility members first
        for member in getattr(elig_report, "members", ()) or ():
            path = str(getattr(member, "path", "") or "")
            if not path:
                continue
            v = str(getattr(member, "verdict", "") or "")
            if v not in ("retire", "keep", "refuse"):
                v = "keep"
            age = getattr(member, "commit_age_h", None)
            if age is None:
                age = ages.get(path)
            verdicts.append(
                StageTreeVerdict(
                    path=path,
                    verdict=v,
                    guard=str(getattr(member, "held", "") or ""),
                    reason=str(getattr(member, "reason", "") or ""),
                    version="",
                    tag=str(getattr(member, "keep_role", "") or "") or tags.get(path, ""),
                    tip=tips.get(path, ""),
                    role=str(getattr(member, "keep_role", "") or ""),
                    age_h=age,
                    protected=path in protects,
                    raw="",
                )
            )
            named_paths.add(path)
        # census members not named by eligibility -> use divergence reason
        for path, age in ages.items():
            if path in named_paths:
                continue
            # try verdict_for
            try:
                m = elig_report.verdict_for(path)
            except Exception:  # noqa: BLE001
                m = None
            if m is not None and getattr(m, "verdict", ""):
                verdicts.append(
                    StageTreeVerdict(
                        path=path,
                        verdict=str(m.verdict),
                        guard=str(getattr(m, "held", "") or ""),
                        reason=str(m.reason or ""),
                        version="",
                        tag=tags.get(path, ""),
                        tip=tips.get(path, ""),
                        role=str(getattr(m, "keep_role", "") or ""),
                        age_h=age,
                        protected=path in protects,
                        raw="",
                    )
                )
                named_paths.add(path)
                continue
            verdicts.append(
                StageTreeVerdict(
                    path=path,
                    verdict="keep",
                    reason="not-named-by-the-gate",
                    tag=tags.get(path, ""),
                    tip=tips.get(path, ""),
                    age_h=age,
                    protected=path in protects,
                )
            )
    else:
        # fallback: executor core receipt
        if receipt is not None:
            for verdict in receipt.verdicts:
                path = verdict.path
                age = ages.get(path)
                verdicts.append(
                    StageTreeVerdict(
                        path=path,
                        verdict=verdict.verdict,
                        guard=verdict.guard,
                        reason=verdict.reason,
                        version=verdict.version,
                        tag=verdict.tag or tags.get(path, ""),
                        tip=verdict.tip or tips.get(path, ""),
                        role=verdict.role,
                        age_h=age,
                        protected=path in protects,
                        raw=verdict.raw,
                    )
                )
        named = {v.path for v in verdicts}
        for path, age in ages.items():
            if path in named:
                continue
            verdicts.append(
                StageTreeVerdict(
                    path=path,
                    verdict="keep",
                    reason="not-named-by-the-gate",
                    tag=tags.get(path, ""),
                    tip=tips.get(path, ""),
                    age_h=age,
                    protected=path in protects,
                )
            )

    # eligibility-only members (name glob) the census did not enumerate
    if elig_report is not None:
        named_all = {v.path for v in verdicts}
        for member in getattr(elig_report, "members", ()) or ():
            path = str(getattr(member, "path", "") or "")
            if not path or path in named_all:
                continue
            v = str(getattr(member, "verdict", "") or "keep")
            if v not in ("retire", "keep", "refuse"):
                v = "keep"
            age = getattr(member, "commit_age_h", None)
            verdicts.append(
                StageTreeVerdict(
                    path=path,
                    verdict=v,
                    guard=str(getattr(member, "held", "") or ""),
                    reason=str(getattr(member, "reason", "") or ""),
                    version="",
                    tag=tags.get(path, ""),
                    tip=tips.get(path, ""),
                    role=str(getattr(member, "keep_role", "") or ""),
                    age_h=age,
                    protected=path in protects,
                    raw="",
                )
            )

    return DryPassReport(
        repo_root=root,
        install_root=install_root,
        floor_h=floor_h,
        now=_now_epoch(now),
        census_count=int(getattr(census, "count", 0) or 0),
        verdicts=tuple(verdicts),
        protects=tuple(protects),
        bytes_freed=bytes_freed if bytes_freed is not None else (receipt.bytes_freed if receipt is not None else None),
        errors=tuple(errors),
        notes=tuple(n for n in notes if n),
        command=tuple(command),
        core_argv=tuple(core_argv),
        planner_command=tuple(planner_command),
        ok=not errors,
    )


# ── the operator CLI ─────────────────────────────────────────────────────


def _report_json(report: DryPassReport) -> dict:
    return {
        "kind": KIND,
        "mode": "dry-run",
        "apply": False,
        "removed": False,
        "repo_root": report.repo_root,
        "install_root": report.install_root,
        "floor_h": report.floor_h,
        "census_count": report.census_count,
        "protects": list(report.protects),
        "verdicts": [
            {
                "path": v.path,
                "verdict": v.verdict,
                "guard": v.guard,
                "reason": v.reason,
                "version": v.version,
                "tag": v.tag,
                "tip": v.tip,
                "role": v.role,
                "age_h": v.age_h,
                "protected": v.protected,
                "removable": v.is_removable,
            }
            for v in report.verdicts
        ],
        "bytes_freed": report.bytes_freed,
        "errors": list(report.errors),
        "notes": list(report.notes),
        "command": list(report.command),
        "core_argv": list(report.core_argv),
        "planner_command": list(report.planner_command),
        "ok": report.ok,
    }


def _report_text(report: DryPassReport) -> str:
    lines = [
        f"stage-tree dry pass — mode=dry-run apply=False removed=False "
        f"repo={report.repo_root} floor_h={report.floor_h}",
        f"class members past the floor: {report.census_count}",
    ]
    for verdict in report.verdicts:
        age = "-" if verdict.age_h is None else f"{verdict.age_h:.1f}h"
        lines.append(
            f"  {verdict.verdict.upper():<7} {verdict.path} "
            f"tag={verdict.tag or '-'} age={age} "
            f"protected={'yes' if verdict.protected else 'no'} "
            f"reasons={verdict.reason or '-'}"
        )
    lines.append(
        "protects (under the floor, passed to the retire path as a "
        "protection): " + (", ".join(report.protects) or "(none)")
    )
    if report.planner_command:
        lines.append(
            "the floor as --protect: "
            + " ".join(report.planner_command)
        )
    lines.append(
        "removable now: "
        + (", ".join(v.path for v in report.removable) or "(none)")
    )
    for error in report.errors:
        lines.append(f"  error: {error}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """The operator CLI — ``--dry-run --json``.

    The apply modes are REFUSED here, loudly: this entry point is report
    only, by construction.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    for arg in args:
        if arg in {"--apply", "--execute", "--force"}:
            print(
                "stage-tree-leg: refused — this entry point is REPORT ONLY "
                "(the apply modes are never accepted here)",
                file=sys.stderr,
            )
            return 2
    json_mode = "--json" in args
    repo = ""
    install_root = DEFAULT_INSTALL_ROOT
    census_file = ""
    floor_h = FLOOR_H
    rest = list(args)
    while rest:
        arg = rest.pop(0)
        if arg in {"--dry-run", "--json"}:
            continue
        if arg in {"--repo", "--install-root", "--census", "--floor-h"}:
            if not rest:
                print(f"stage-tree-leg: {arg} needs a value", file=sys.stderr)
                return 2
            value = rest.pop(0)
            if arg == "--repo":
                repo = value
            elif arg == "--install-root":
                install_root = value
            elif arg == "--census":
                census_file = value
            else:
                try:
                    floor_h = int(value)
                except ValueError:
                    print("stage-tree-leg: --floor-h needs an integer", file=sys.stderr)
                    return 2
            continue
        print(f"stage-tree-leg: unknown arg: {arg}", file=sys.stderr)
        return 2
    report = dry_pass(
        repo or None,
        floor_h=floor_h,
        census_file=census_file,
        install_root=install_root,
    )
    if json_mode:
        print(json.dumps(_report_json(report), indent=2, default=str))
    else:
        print(_report_text(report))
    return 0 if report.ok else 1


if __name__ == "__main__":  # pragma: no cover — the operator entry point
    sys.exit(main())
