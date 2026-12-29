#!/usr/bin/env python3
"""Sonic Team (ENSEMBLE-31) — agent-definition contract checker.

Companion checker for pack ``sonic_agent_defs_unit_test`` (see the .sh
sibling for the invocation contract).  Implements the phase-2 spec
(``phase2-test-pack-spec.md``) assertions PLUS the sonic-routing
amendment pins (user ruling 2026-11-14, decisions.md "Sonic routing
amendment") — each derived from the frozen blocks of the combined spec
(``phase1-implementation-spec-v1.1.md``, amend block 2026-11-14) — the
spec wins on any mismatch (spec §7-4 VERIFY-AT-IMPL doctrine).

Combined shape (user ruling 2026-11-13: v1.2 merged into v1.1): FIVE
sonic agents — the new ``sonic-developer`` layer plans/splits/dispatches/
merges and authors HANDOFF-v2; ``sonic-coder`` is a one-shot MODULE
executor (source exploration expected, RAG excluded, commits its module
branch, returns a compact module report); ``sonic-reviewer`` and
``sonic-tester`` operate at INTEGRATION level (HANDOFF-v2 + base..merged).

v0.30.2 amendment (user ruling 2026-11-13, decisions.md R16-R19):
giter re-added to sonic-leader + added to sonic-developer (escape hatch),
devops on the leader, and the image read-trio granted to leader/developer/
coder/reviewer via allow "image" + deny "image_save" (critic pattern).

v0.30.5 sonic-routing amendment (user ruling 2026-11-14, four rulings):
  A — the FROZEN blast-radius predicate (the frozen 14-glob block) is REMOVED; routing
      is by COMPLEXITY, not paths.  The developer assesses complexity after
      explore+plan and PAUSES on high/extremely-high with a handover
      suggestion to the leader; the leader adjudicates ACCEPT (HANDOVER
      REPORT to Ari) or REJECT (narrower split).
  B — cross-team interop: HANDOFF-v2 moves into
      ``.agents/shared/planning/sonic-team/<task>/``; the tester registers
      packs in ``.agents/tester/PACKS.md`` (one line, tagged sonic); the
      leader/developer prompts read the shared planning dir + PACKS; the
      POK ``DEFAULT_AUDIENCE_SETS`` code gains sonic-leader/developer.
  C — the handover is a RECOMMENDATION: user/Ari/leader overrides resolve
      it; nothing may silently downgrade the recorded verdict.
  D — "steady team" vocabulary becomes "expert team".
The former A7 (blast globs) and A10 (blast escalation line) legs are gone;
their replacements pin the complexity-handover protocol + interop.

Maintenance roster amendment (commission 2026-11-20): the EXISTING
``maintenancer`` agent joins sonic-leader's roster — sonic-leader = its SEVEN
team members (4 sonic + giter + devops + maintenancer); the agent's
``meta.json`` version goes 1.1.1 -> 1.1.2.  The tool grants are
UNCHANGED (a roster member is not a tool grant) and the maintenancer's
own roster (explorer/worker/coder) is untouched.

Business-analyst roster amendment (commission 2026-12-21): the NEW ``ba``
(business analyst) agent is APPENDED AFTER ``maintenancer`` — sonic-leader = its
EIGHT team members (4 sonic + giter + devops + maintenancer + ba); the
agent's ``meta.json`` version goes 1.1.2 -> 1.1.3.  Append-only: the
historical rows never reorder.  The tool grants are UNCHANGED again (a
roster member is not a tool grant).

Futurer roster amendment (commission 2026-12-22): the NEW ``futurer``
(dreamer-leader decision agent) is INSERTED IMMEDIATELY BEFORE ``ba`` —
sonic-leader = its NINE team members (4 sonic + giter + devops + maintenancer +
futurer + ba); the agent's ``meta.json`` version goes 1.1.3 -> 1.1.4.  The
historical append-only convention is deliberately BROKEN for this lane: the
"futurer before ba" ordering WINS and ``ba`` STAYS the tail member.  The
tool grants are UNCHANGED again (a roster member is not a tool grant).

Handover-TARGET amendment (2026-12-25, adaptive-sweep lane): the handover
pickup target moves from the expert team to the ADAPTIVE team
(``adaptive-leader``); the expert team (``leader``) is MANUAL-ONLY
(user-invoked) and no lane routes to it.  The protocol SHAPE is unchanged —
only the ``recommendation:`` field VALUE moves (see
``HANDOVER_REPORT_FIELDS``).  Ruling D's "expert team" vocabulary stays as
the dated record of the 2026-11-14 ruling; it is not re-applied to the
handover target.

Three layers:

  --static      stdlib-only contract checks against the real tree.
                NO daemon import (mirrors the
                ``scripts/protection/generate_prompt_artifact_baseline.py``
                doctrine: a bare host python3 must not drag the langchain
                stack).  Daemon CONSTANTS the assertions need
                (``TOOL_REQUIRED_AGENTS``, ``_ALLOWED_MODELS_DEFAULT``,
                ``DEFAULT_AUDIENCE_SETS``) are AST-extracted from source,
                never imported.

  --self-test   the mutation matrix: every assertion is (a) proven GREEN on
                a good in-memory fixture and (b) proven RED on that fixture
                with ONE planted counter-mutation (POK
                ``mutation-01-guards-need-counter-mutation``).  A leg that
                stays green under its own counter-mutation is a FAIL of the
                self-test, never a skip.  NO repo bytes are touched.

  --real        the REAL resolver layer: ``get_registry()`` +
                ``_check_team_membership`` (imports daemon — run under
                ``uv run``).  A2-real/A3-real drive the same expectations
                through the production authorization gate.  If the venv or
                an import fails this layer FAILS LOUDLY — skipping a
                resolver leg is the aegis blind-spot class.

Frozen strings are restated from phase1-implementation-spec-v1.1.md §3/§4
and the amend block, and must stay character-for-character identical (POK
``plan-body-ledger-agreement``).

Implementation notes (disclosed):
- Containment assertions whitespace-normalize both haystack and needle
  before matching: the landed prompts wrap sentences across markdown line
  breaks, so raw substring matching would false-RED on verbatim text.
- A8's baseline leg is a DERIVED PATH-SET PROPERTY, never a row count: the
  baseline's parsed PATHS must EQUAL the versioned-artifact paths derived at
  runtime (tests/unit/_prompt_artifact_baseline_prop.py — owned by module
  bpp-helper, loaded BY FILE PATH; the TREE for the static layer, the
  fixture's OWN synthetic roster for the self-test layer).  BOTH directions
  are asserted and BOTH diffs are named in the failure message: MISSING (in
  the tree, not stamped) / EXTRA (stamped, not in the tree).  A roster
  add/retire leaves the leg GREEN until the baseline is re-stamped.
- A9 (steady-team fence) judges the UNION of the committed delta
  (``git diff --name-only 3f45cd6dd..HEAD -- agents/``) and the working-tree
  status (``git status --porcelain -- agents/``); its fence base is the
  v0.30.4 release commit (this lane's base).

v1.3 contract-revision pins (AMENDMENT 2026-12-05, edits C1–C5; amendment
record V1-3-AMENDMENT.md §3 — the ids and leg names there are FROZEN):
A12 is REWRITTEN as the C4 grant-reversal pinned in BOTH directions (the
KNOWLEDGE-WRITE CONTRACT required in the developer's three artifacts + the
LEADER-KNOWLEDGE-WRITE CONTRACT in the leader's two; the three OLD
never-experience sentences PROHIBITED), and A24 (C1 explore-retry), A25
(C2 the CLOSED verdict vocabulary + its closed-set guard against minted
tokens), A26 (C3 the maintenancer invocation contract), A27 (C5 the
re-verify gate/sensitivity/receipt/leg + the §7 close-out receipt lines)
are added.  The spec's top amend block's five frozen markers and its §11.1
set-membership row are pinned in THAT file (SPEC_FILE).

Addendum A sweep pins (r3): A29 — the swept verdict surfaces AGREE (the
leader's soul.md terminal-FAIL + one-fix/FRESH sentences; the SUPERSEDED
pointer markers on BOTH spec surfaces; the superseded soul rule sentence
PROHIBITED).  A29's absence guards are MEASURED, not assumed: the
superseded disposition string still REMAINS in the v1 spec's §3 (the v1
record is amend-forward and deliberately unrewritten), so its ABSENCE is
NOT guarded — the SUPERSEDED pointer marker that neutralises it is
required instead (an absence guard there would be a permanently-RED
check — a defect, not a pin).
"""

from __future__ import annotations

import argparse
import ast
import dataclasses
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------------------
# FROZEN constants — single source: phase1-implementation-spec-v1.1.md §1-§4
# (+ the 2026-11-14 amend block).  The combined spec wins on any mismatch.
# ---------------------------------------------------------------------------

SONIC_AGENTS = (
    "sonic-leader",
    "sonic-developer",
    "sonic-coder",
    "sonic-reviewer",
    "sonic-tester",
)

# ---- FROZEN [sonic-tools-v2] (combined spec §1.2/§1.3/§2.1 + user ruling
# 2026-11-13: knowledge granted to sonic-developer + sonic-leader ONLY;
# coder/reviewer/tester ZERO-KNOWLEDGE — the coder grant is REVERSED; coder
# keeps SOURCE exploration with file tools, excluded ONLY from the RAG call)
# ---- v0.30.2 roster & support-parity amendment (user ruling 2026-11-13,
# decisions.md R16-R19): giter re-added to sonic-leader AND added to
# sonic-developer (escape hatch — workflow/worktree expertise); devops on the
# leader (rarely invoked by design — infra/deploy escape hatch); the image
# read-trio granted to leader/developer/coder/reviewer via allow "image" +
# deny "image_save" (critic pattern); sonic-tester UNCHANGED.
# ---- guideline-read-tool amendment (2026-11-13): "guidelines" (privileged
# category #22 — the READ-ONLY shipped-guideline window) tail-appended to
# sonic-leader's allow ONLY; sonic-developer/coder/reviewer/tester UNCHANGED.
# ----
FROZEN_TEAMS = {
    "sonic-leader": ["sonic-developer", "sonic-coder", "sonic-reviewer",
                     "sonic-tester", "giter", "devops", "maintenancer",
                     "futurer", "ba"],
    "sonic-developer": ["sonic-coder", "giter"],
    "sonic-coder": [],
    "sonic-reviewer": [],
    "sonic-tester": [],
}

FROZEN_TOOLS = {
    "sonic-leader": {
        "allow": ["instance", "bash", "filesystem", "time", "self", "help",
                  "context", "shared_meta_kv", "midflight", "knowledge", "image",
                  "job_pause", "job_resume", "pok", "nest-report", "guidelines",
                  "room"],
        # 2026-12-26 bounded self-edit grant (sonic-filetools): edit_file /
        # write_file UN-DENIED — held under the bounded self-edit policy
        # (agents/sonic-leader/rule.md rule 15: ≤3 files, ≤~150 lines,
        # tester-child verification always, reviewer above the trivial
        # threshold, write fences with the tool, no command execution in a
        # self-edit).  `bash` STAYS in the allow list (user ruling 2026-12-26:
        # "Sonic keep the shell."); image_save stays denied.
        "deny": ["image_save"],
    },
    "sonic-developer": {
        "allow": ["instance", "knowledge", "bash", "proc", "filesystem", "todo",
                  "shared_meta_kv", "time", "self", "help", "context", "image",
                  "pok", "nest-report"],
        "deny": ["edit_file", "write_file", "image_save"],
    },
    "sonic-coder": {
        "allow": ["bash", "proc", "filesystem", "time", "self", "help",
                  "context", "shared_meta_kv", "image", "pok", "nest-report"],
        "deny": ["image_save"],
    },
    "sonic-reviewer": {
        "allow": ["bash", "filesystem", "time", "self", "help", "context",
                  "image", "pok", "nest-report"],
        "deny": ["proc", "instance", "service", "midflight", "shared_meta_kv",
                 "infra", "mcp", "secrets", "edit_file", "write_file",
                 "image_save"],
    },
    "sonic-tester": {
        "allow": ["bash", "proc", "filesystem", "time", "self", "help",
                  "context", "pok", "nest-report"],
        "deny": ["instance", "service", "midflight", "shared_meta_kv",
                 "infra", "mcp", "secrets"],
    },
}
# ---- END FROZEN [sonic-tools-v2] ----

# Effective spawn sets (combined spec §9 + v0.30.2 amendment + the 2026-11-20
# maintenance-roster amendment + the 2026-12-21 business-analyst amendment +
# the 2026-12-22 futurer-roster amendment):
# sonic-leader = its nine team members (4 sonic +
# giter + devops + maintenancer + futurer + ba) PLUS the two knowledge-lane support
# agents (TOOL_REQUIRED_AGENTS maps "knowledge" -> ["explorer", "kb-writer"])
# PLUS image-reader (TOOL_REQUIRED_AGENTS maps "image" -> ["image-reader"]);
# developer = sonic-coder + giter PLUS the same three implicit members; coder/
# reviewer = image-reader ONLY; tester = EMPTY.
EXPECTED_EFFECTIVE = {
    "sonic-leader": {"sonic-developer", "sonic-coder", "sonic-reviewer",
                     "sonic-tester", "giter", "devops", "maintenancer",
                     "futurer", "ba", "explorer", "kb-writer",
                     "image-reader"},
    "sonic-developer": {"sonic-coder", "giter", "explorer", "kb-writer",
                        "image-reader"},
    "sonic-coder": {"image-reader"},
    "sonic-reviewer": {"image-reader"},
    "sonic-tester": set(),
}

# ---- FROZEN [sonic-handoff-v2] (combined spec §4.1; section 7 renamed per
# Ruling A: the blast predicate is gone, the handoff carries a complexity
# self-assessment instead).  Authorship = sonic-developer.  v0.30.5 Ruling B:
# the artifact lives in the shared planning dir. ----
HANDOFF_HEADERS = [
    "## Files touched across modules",
    "## What changed",
    "## What is UNTESTED",
    "## Known risks",
    "## How to verify",
    "## Bash-raises used",
    "## Complexity self-assessment",
]
HANDOFF_PATH_PREFIX = (
    "HANDOFF_PATH = .agents/shared/planning/sonic-team/<task>/HANDOFF.md"
)
PLANNING_HANDOFF_DIR_TOKEN = ".agents/shared/planning/sonic-team/<task>/HANDOFF.md"
HANDOFF_FILES = (
    "agents/sonic-developer/workflow.md",
    "agents/sonic-reviewer/workflow.md",
    "agents/sonic-tester/workflow.md",
)

# ---- FROZEN [sonic-module-report-v2] (combined spec §3.4) — the coder's
# compact module report shape (a MESSAGE, never a file).  v0.30.5: the former
# ``blast:`` field is replaced by ``complexity:`` (the predicate is gone; a
# module that turns out heavier than briefed flags its own band). ----
MODULE_REPORT_PREFIX = "MODULE-REPORT: <module-slug>"
MODULE_REPORT_KEYS = (
    "branch: <branch-name> @ <tip-sha>",
    "files:",
    "changed:",
    "self-test:",
    "untested:",
    "risks:",
    "raises:",
    "complexity:",
)

# ---- FROZEN [sonic-coder-discipline-v2] (combined spec §3.3) — the two
# pinned coder sentences; BOTH shapes in rule.md AND workflow.md ----
CODER_SOURCE_EXPLORE_SENTENCE = (
    "Source exploration is EXPECTED: it is a core part of module work, "
    "not ceremony, and it is unbounded within your module scope."
)
CODER_RAG_EXCLUSION_SENTENCE = (
    "The ONE exclusion is the RAG tool: no `explore()` call — the "
    "developer's plan carries the stored experience; explore the SOURCE "
    "freely with your file tools."
)
CODER_NO_KNOWLEDGE_MARKER = "NO `knowledge`"
CODER_TOOLS_NOTE = "agents/sonic-coder/tools_note.md"
CODER_DISCIPLINE_FILES = (
    "agents/sonic-coder/rule.md",
    "agents/sonic-coder/workflow.md",
)

# ---- FROZEN developer never-experience boundary (combined spec §2.3 +
# D-G/D-B rationale) — one pinned sentence per artifact.
# v1.3 REVERSAL (C4, amendment 2026-12-05): these three sentences are REMOVED
# from the prompts and are now the PROHIBITED set — A12 asserts their ABSENCE.
# Kept named + commented so the prohibition stays legible (the v1.1
# grant-reversal pattern: the old grant sentence becomes the counter-mutation). ----
DEV_RULE_NEVER_EXPERIENCE = (
    "You NEVER call `experience()` — the leader owns the single knowledge "
    "write at commission end."
)
DEV_WORKFLOW_EXPLORE_BOUND = (
    "The bound is hard: exactly ONE `explore()` per commission, at "
    "plan-open — no other knowledge call, and NEVER `experience()`."
)
DEV_TOOLSNOTE_NEVER_EXPERIENCE = (
    "`experience()` is NOT yours — the leader owns the single knowledge "
    "write at commission end"
)
DEV_RULE = "agents/sonic-developer/rule.md"
DEV_WORKFLOW = "agents/sonic-developer/workflow.md"
DEV_TOOLS_NOTE = "agents/sonic-developer/tools_note.md"
LEADER_RULE = "agents/sonic-leader/rule.md"
LEADER_WORKFLOW = "agents/sonic-leader/workflow.md"
REVIEWER_RULE = "agents/sonic-reviewer/rule.md"
REVIEWER_WORKFLOW = "agents/sonic-reviewer/workflow.md"
TESTER_RULE = "agents/sonic-tester/rule.md"
TESTER_WORKFLOW = "agents/sonic-tester/workflow.md"

# ---- FROZEN [sonic-contract-v1.3] (AMENDMENT 2026-12-05, edits C1–C5; the
# amendment record V1-3-AMENDMENT.md §3 + the spec's amend block carry these
# exact strings; the landed prompts are the operative authority). ----
SPEC_FILE = ".agents/shared/planning/sonic-team/phase1-implementation-spec-v1.1.md"
# The five frozen markers of the spec's top amend block (§3 of the amendment
# record: "the five frozen markers in the spec's top amend block ... are what
# the pack pins in THAT file").
SPEC_V13_MARKERS = (
    "EXPLORE-RETRY GATE",
    "REVIEW VERDICT SET (v1.3)",
    "MAINTENANCER INVOCATION CONTRACT",
    "KNOWLEDGE-WRITE CONTRACT",
    "RE-VERIFY GATE",
)

# C1 — EXPLORE-RETRY GATE (leader workflow §1(e); developer rule.md +
# workflow.md §1).
EXPLORE_RETRY_GATE = (
    "EXPLORE-RETRY GATE: a retry after a timeout counts as ONE logical call "
    "against the commission's mandated knowledge-call budget, not two: the "
    "timeout is a transport failure of the ONE call, not its consumption."
)
EXPLORE_RETRY_CORRUPTION = (
    "EXPLORE-RETRY GATE: the timeout consumes the call and the budget is "
    "refilled — a retry counts as a second call."
)

# C2 — the CLOSED verdict vocabulary + its handling lines.  Every literal
# below is verbatim from the landed prompts (leader rule 6 / workflow §3,
# reviewer rule.md / workflow §Verdict format).
REVIEW_VOCAB_CLOSED = (
    "REVIEW VERDICT VOCABULARY (CLOSED): `REVIEW: PASS`, "
    "`REVIEW: NEEDS-REVISION`, `REVIEW: FAIL`, `REVIEW: WITHDRAWN` — no "
    "other first line is a verdict."
)
REVIEW_SCOPE_BLOCK = (
    "SCOPE BLOCK: when the review's subject is a specific named defect or "
    "claim, the verdict MUST carry a scope block stating the subject, the "
    "file, the line, the introducing commit, the repairing commit (if any), "
    "the trees checked, and the resulting absence."
)
REVIEW_NONCONTRACT_DECLARATION = (
    "`REVIEW: APPROVE` and `REVIEW: DEFECT ABSENT` are NOT contract tokens: "
    "they are declared non-contract, and their meaning — an affirmative "
    "scoped absence claim — is preserved by the mandatory SCOPE BLOCK on "
    "`REVIEW: PASS`."
)
LEADER_FAIL_HANDLING_LINE = (
    "REVIEW: FAIL is the terminal kill verdict: the leader reports "
    "`SONIC-VERDICT: FAIL` with the reviewer block attached and does NOT "
    "re-dispatch."
)
LEADER_WITHDRAWN_HANDLING_LINE = (
    "REVIEW: WITHDRAWN is a void verdict: never aggregated as PASS or "
    "NEEDS-REVISION; the leader voids that leg and re-runs the review once "
    "on a corrected surface with fresh instances; a second WITHDRAWN ends "
    "the commission as `SONIC-VERDICT: FAIL`."
)
LEADER_MALFORMED_VERDICT_LINE = (
    "MALFORMED VERDICT: a first line outside the closed vocabulary is a "
    "malformed verdict — never aggregated as PASS; the leader voids that "
    "leg, re-runs the review once on a corrected surface with fresh "
    "instances, and records the token-minting as an anomaly."
)
LEADER_REVIEW_LEG_OUTCOMES_LINE = (
    "REVIEW LEG OUTCOMES: `REVIEW: PASS` closes; `REVIEW: NEEDS-REVISION` "
    "invites the one fix re-dispatch; `REVIEW: FAIL` is terminal "
    "(`SONIC-VERDICT: FAIL`, no re-dispatch); `REVIEW: WITHDRAWN` and a "
    "MALFORMED verdict void the leg and re-run the review once with fresh "
    "instances."
)
# The closed set + the two DECLARED non-contract tokens.  An out-of-set
# `REVIEW: <TOKEN>` in a reviewer artifact is a MINTED token unless the line
# also declares it non-contract (A25's closed-set guard).
REVIEW_CLOSED_SET = ("PASS", "NEEDS-REVISION", "FAIL", "WITHDRAWN")
REVIEW_DECLARED_NONCONTRACT_TOKENS = ("APPROVE", "DEFECT ABSENT")
REVIEW_TOKEN_RE = re.compile(r"REVIEW:\s*([A-Z][A-Z\- ]*[A-Z]|[A-Z])")
# Spec §11.1 v1.3 supersession row — the set-membership literal (verbatim
# replacement cell; a set change REQUIRES a new supersession row here).
SPEC_SET_MEMBERSHIP_ROW = (
    "REVIEW VERDICT SET (v1.3): `REVIEW: PASS`, `REVIEW: NEEDS-REVISION`, "
    "`REVIEW: FAIL`, `REVIEW: WITHDRAWN` — the set is CLOSED; adding or "
    "removing a token requires a new supersession row in this section."
)

# C3 — MAINTENANCER INVOCATION CONTRACT (leader rule 7 / workflow §5).
MAINTENANCER_INVOCATION_CONTRACT = (
    "MAINTENANCER INVOCATION CONTRACT: WHEN — a wedged lane, an exhausted "
    "NEEDS-REVISION/FAIL cycle, or a phantom or unverifiable verification "
    "surface; WHAT — repair-grade access (daemon-log forensics, controlled "
    "DB repair, gated live-system operations) beyond the sonic loop; NOT — "
    "the maintenancer is NOT a verdict authority, NOT a substitute for the "
    "sonic-reviewer verdict, and it never converts a FAIL into a PASS."
)

# C4 — the REVERSED knowledge-write contract (the grant, REQUIRED) and the
# prohibited leader-side re-assertions (the cross-module contradiction pin).
DEV_KNOWLEDGE_WRITE_CONTRACT = (
    "KNOWLEDGE-WRITE CONTRACT: the developer MAY write one `experience()` "
    "record at the moment of learning — at most ONE per commission, only "
    "when the commission taught something non-obvious, dated, "
    "commission-specific, and naming a file/function/rule; nothing learned "
    "means nothing recorded (no trivia manufacturing). A read-only "
    "commission is NOT exempt: a read-only commission that produced a "
    "non-obvious artifact MUST write."
)
LEADER_KNOWLEDGE_WRITE_CONTRACT = (
    "LEADER-KNOWLEDGE-WRITE CONTRACT: the leader's write is the leader's "
    "OWN learning — at most ONE `experience()` at commission completion, "
    "and NO DUPLICATE WRITE: if a child lane already recorded the "
    "commission's learning, the leader records nothing. A read-only "
    "commission is NOT exempt — a read-only commission that produced a "
    "non-obvious artifact MUST write, by the tier that learned it; the "
    "leader writes when there were zero children."
)
# PROHIBITED in the LEADER artifacts — any clause re-asserting that the
# developer cannot write knowledge (a future lane must not re-introduce the
# prohibition on either side).
LEADER_NO_DEVELOPER_WRITE_CLAUSES = (
    "NEVER writes experience",
    "never writes experience",
    "only developer-side knowledge call",
    "no other knowledge call",
)

# C5 — RE-VERIFY GATE / SENSITIVITY / RECEIPT (leader rule 12 / workflow §3)
# + the RE-VERIFY LEG line and the §7 close-out receipt lines.
RE_VERIFY_GATE = (
    "RE-VERIFY GATE: a commission that used its max-1 re-dispatch CANNOT "
    "close PASS without a FRESH reviewer instance AND a FRESH tester "
    "instance on the new tip — max-1 is a RE-DISPATCH cap, not a re-verify "
    "cap, and reviewer reuse is forbidden (a fresh instance, never the same "
    "reviewer re-messaged or revived)."
)
RE_VERIFY_SENSITIVITY = (
    "RE-VERIFY SENSITIVITY: the tester leg must demonstrate SENSITIVITY (a "
    "mutant or negative control that MUST go RED) and run a POSITIVE "
    "CONTROL — a green leg that cannot distinguish a broken system from a "
    "working one is not a passing leg."
)
RE_VERIFY_RECEIPT = (
    "RE-VERIFY RECEIPT: the close-out carries the re-verification's "
    "identity — reviewer instance id, tester instance id, tip sha — plus "
    "the leg's NOT-VERIFIABLES (what it could not check, volunteered rather "
    "than silent) and an explicit statement of the re-dispatch path taken."
)
RE_VERIFY_LEG_LINE = (
    "RE-VERIFY LEG: fresh reviewer instance AND fresh tester instance on "
    "the new tip (never a reused instance)"
)
RE_DISPATCH_RECEIPT_LINE = "re-dispatch: <used: <verdict> | none>"
RE_VERIFY_RECEIPT_LINE = (
    "re-verify: reviewer=<instance-id> tester=<instance-id> tip=<sha> "
    "not-verifiables: <list or none>"
)
# r2 (re-dispatch #1) — the §3 state-machine diagram is now a pinned surface:
# the leader's verdict-handling lives in BOTH the diagram (STANDARD + FAST
# lines) and the disposition table below it, so both surfaces are pinned
# (anti-drift: a rewrite of either one REDs).  The NEW disposition segments
# must each appear TWICE (STANDARD + FAST); the SUPERSEDED wording must be
# ABSENT (the stale-rule guard).
LEADER_DIAGRAM_DISPOSITION_SEGMENTS = (
    "(REVIEW: PASS) REPORT",
    "(REVIEW: NEEDS-REVISION or TEST: FAIL) one re-dispatch → RE-VERIFY on "
    "the new tip with a FRESH reviewer instance AND a FRESH tester instance "
    "(never a reused instance) → REPORT",
    "(REVIEW: FAIL) TERMINAL — no re-dispatch, report SONIC-VERDICT: FAIL "
    "with the reviewer block attached",
    "(REVIEW: WITHDRAWN or a MALFORMED verdict) void the leg, re-run the "
    "review once on a corrected surface with fresh instances",
)
LEADER_DIAGRAM_FRESH_SEGMENT = (
    "RE-VERIFY on the new tip with a FRESH reviewer instance AND a FRESH "
    "tester instance (never a reused instance)"
)
LEADER_DIAGRAM_STALE_STRINGS = (
    "(NEEDS-REVISION/FAIL) one re-dispatch",
    "re-verify once → REPORT",
)
LEADER_DIAGRAM_OLD_LINE = (
    "(NEEDS-REVISION/FAIL) one re-dispatch to the developer → re-verify once → REPORT"
)
# ---- END FROZEN [sonic-contract-v1.3] ----

# ---- FROZEN [sonic-sweep-r3] (addendum A — the swept verdict surfaces AGREE;
# landed by leader-soul-r3 + spec-sweep-r3; measured 2026-12-05 on the merged
# r3 tip).  A stale artifact that PRESCRIBES an action the new rule forbids is
# the most dangerous kind of stale: the pack FAILS if it drifts again. ----
LEADER_SOUL = "agents/sonic-leader/soul.md"
SPEC_V1_FILE = ".agents/shared/planning/sonic-team/phase1-implementation-spec.md"
# REQUIRED in the leader's soul.md (the sweep fix, verbatim):
SOUL_TERMINAL_FAIL_SENTENCE = (
    "A `REVIEW: FAIL` verdict is TERMINAL: no fix attempt, no re-dispatch — "
    "I report `SONIC-VERDICT: FAIL` with the reviewer block attached."
)
SOUL_ONE_FIX_FRESH_SENTENCE = (
    "only `REVIEW: NEEDS-REVISION` or `TEST: FAIL` earns the ONE fix "
    "attempt, and the fixed tip is re-verified by a FRESH reviewer instance "
    "AND a FRESH tester instance on the new tip"
)
# PROHIBITED (absent) in the leader's soul.md — the superseded rule sentence
# (measured GONE at the r3 tip; its return is the drift the guard catches):
SOUL_SUPERSEDED_RULE = "A failing change gets exactly one fix attempt"
# REQUIRED pointer markers — the SUPERSEDED pointers that neutralise each
# spec's own historical wording:
SPEC_V11_SUPERSEDED_MARKER = (
    "SUPERSEDED by AMENDMENT 2026-12-05 / §11.1 — the verdict vocabulary is "
    "CLOSED at four tokens:"
)
SPEC_V1_SUPERSEDED_MARKER = (
    "SUPERSEDED (v1 record — the operative flow is "
    "`phase1-implementation-spec-v1.1.md` §3 + §11.1 + AMENDMENT 2026-12-05):"
)
# NOT guarded absent, by measurement: this superseded disposition string
# REMAINS in the v1 spec (§3 state machine, line 274 — the v1 record is
# amend-forward and deliberately unrewritten).  Its prescription is
# neutralised by the SPEC_V1_SUPERSEDED_MARKER landed directly after it, so
# A29 requires THAT marker instead of an absence guard (a guard here would
# be a permanently-RED check — a defect, not a pin).
SPEC_V1_SUPERSEDED_DIAGRAM = (
    "(NEEDS-REVISION/FAIL) one re-dispatch → re-verify once → REPORT"
)
# ---- END FROZEN [sonic-sweep-r3] ----

# ---- FROZEN [sonic-fast-path-v1] (combined spec §7 / D-E) — the gate line
# pinned in the leader's rule.md AND workflow.md ----
FAST_PATH_GATE_LINE = (
    "FAST-PATH GATE: single module, single coder, no new agent dir, no "
    "cross-module risk — anything larger goes through sonic-developer."
)

# ---- Ruling A: the complexity-handover protocol (deterministic shape) ----
COMPLEXITY_BANDS = "low | medium | high | extremely-high"
DEV_PAUSE_SENTENCE = (
    "HIGH / EXTREMELY-HIGH → PAUSE the pipeline: do NOT dispatch any coder"
)
DEV_HANDOVER_LINE = (
    "handover suggestion: <complexity> because <reasons from the plan>"
)
DEV_ORDER_SENTENCE = "explore → plan → complexity verdict → THEN dispatch"
LEADER_ACCEPT_SENTENCE = (
    "ACCEPT → I end the commission as a HANDOVER REPORT to Ari"
)
LEADER_REJECT_SENTENCE = "REJECT → I continue"
HANDOVER_REPORT_FIELDS = (
    "HANDOVER-REPORT:",
    "complexity:",
    "reasons:",
    "leader-assessment:",
    "work-state:",
    "override:",
    # Re-pinned 2026-12-25 (adaptive-sweep lane): the handover TARGET moved from
    # the expert team to the ADAPTIVE team (`adaptive-leader`); the expert team
    # is MANUAL-ONLY (user-invoked) and no lane routes to it.  The SHAPE is
    # unchanged — only this field's VALUE moves.
    "recommendation: reroute to the adaptive team (`adaptive-leader`)",
)
# ---- Ruling C: override paths + no-silent-downgrade ----
OVERRIDE_TOKENS = ("USER OVERRIDE", "ARI OVERRIDE", "LEADER OVERRIDE")
NO_DOWNGRADE_SENTENCE = "NOTHING MAY SILENTLY DOWNGRADE THE RECORDED VERDICT"
HANDOVER_VERDICT_TOKEN = "handover-verdict:"
# ---- Ruling D: terminology ----
EXPERT_TEAM_TOKEN = "expert team"

# ---- Ruling B: interop contract ----
PACKS_REGISTRY = ".agents/tester/PACKS.md"
PACKS_GATE_TOKEN = "gate-verifiable = registered"
PACKS_PACK_ID = "sonic_agent_defs_unit_test"
PLANNING_DIR_READ_TOKEN = ".agents/shared/planning/"

# ---- Ruling B.4: POK audience defaults (CODE, AST-extracted) ----
POK_INJECTION_FILE = "daemon/services/pok_injection.py"
POK_AUDIENCE_CONST = "DEFAULT_AUDIENCE_SETS"
EXPECTED_POK_AUDIENCE = {
    "operation": {"ari", "leader", "devops", "sonic-leader", "sonic-developer", "adaptive-developer"},
    "implementation": {"leader", "developer", "sonic-developer", "adaptive-developer"},
}

# Ari note (Ruling A/D rework of the sonic triage section).
ARI_RULE = "agents/ari/rule.md"
# 2026-12-26 (lane sonic/three-team-bench, commission C1.2 — the section
# became the THREE-TEAM RULE): the ari module renamed the note heading in
# agents/ari/rule.md to the three-team form; the PIN MOVES to the exact new
# heading line (byte-identical to agents/ari/rule.md:125).  The a11_ari_note
# LOGIC is unchanged — the check still fails on a heading drift (the
# A11-heading-rename mutation stays RED) and on each anchor drop.  ONE anchor
# moved with the note body (see ARI_ANCHORS below); the region hygiene is
# unchanged.
ARI_HEADING = "### The Three-Team Rule — Sonic (Default) / Adaptive (Big or Complicated) / Expert (Manual-Only)"
ARI_ANCHORS = [
    "Routing is by COMPLEXITY, not paths",
    # 2026-12-26 (lane sonic/three-team-bench, commission C1.2 — the section
    # became the THREE-TEAM RULE): the ari module rewrote the note body, so
    # the UPPERCASE "MANUAL-ONLY" form no longer appears ANYWHERE inside the
    # note region (it survived only at ari/rule.md:27 / :73, OUTSIDE the
    # region) — the region now carries the expert-team row as
    # "**Expert (manual-only)**".  The PIN MOVES to that region-resident
    # literal (same concept, same discrimination: the anchor is still
    # region-scoped and still RED when dropped — the a11-anchor-drop-
    # manual-only leg proves it).  The other two anchors are UNCHANGED.
    "Expert (manual-only)",
    "never silently downgrade a recorded complexity verdict",
]
_BACKING_NOTE_TOKEN = "backed by Plane"

# Baseline / seal anchors.
BASELINE_FILE = "agents/.prompt-artifacts.sha256"
SEAL_FILE = "tests/test_chart_image_delivery_e2e.py"
SEAL_DICT_NAME = "SEALED_SHA_BASELINES"
DUTY_PROMPTS_FILE = "tests/unit/test_anomaly_report_duty_prompts.py"
SEAL_REPINNED_NAME = "SEAL_REPINNED_BASE_VALUES"
SEAL_UNTOUCHED_NAME = "SEAL_UNTOUCHED_BASE_VALUES"
# The baseline ROW COUNT is deliberately NOT pinned in this file.  The count
# was a ROSTER artifact: every prompt-artifact add/retire moved it, and the
# pin went RED when the tree grew by four rows with NO behavioural change
# (the tree simply carried more agents — the same roster churn that already
# killed the aegis baseline row-count pin).
#
# A8 now asserts the SET RELATION instead: the baseline's parsed PATHS must
# EQUAL the versioned-artifact paths DERIVED at runtime from the tree (the
# single source: daemon/tools/prompt_artifacts.py, loaded BY FILE PATH
# through tests/unit/_prompt_artifact_baseline_prop.py — stdlib only, no
# daemon package import).  A roster add/retire leaves the leg GREEN until
# the baseline is re-stamped; a DROPPED row (MISSING) or an EXTRA stamped row
# REDs, naming the path.  Neither the baseline leg nor the seal leg
# carries a row-count literal: the baseline is a runtime-derived path-set
# property and the seal set is cross-checked against an independent
# partition.
SONIC_ARTIFACTS = ("soul.md", "rule.md", "workflow.md", "tools_note.md")
SONIC_BASELINE_PATHS = tuple(
    f"agents/{agent}/{artifact}"
    for agent in SONIC_AGENTS
    for artifact in SONIC_ARTIFACTS
)  # 20 rows

# Adaptive team (merged d8ddfa75c): its OWN dir files are legitimate A9
# residents.  Derived from the dirs — meta.json + the 4 prompt artifacts per
# dir = 15 paths; never hand-listed.  The fence meaning is unchanged: the
# EXPERT-TEAM agent dirs (agents/leader/**, agents/planner/**, ...) stay
# UNTOUCHED by any lane judged against AGENTS_FENCE_BASE.
ADAPTIVE_AGENTS = ("adaptive-leader", "adaptive-planner", "adaptive-plan-reviewer")
ADAPTIVE_TEAM_FILES = ("meta.json",) + SONIC_ARTIFACTS

# Twin copies (adaptive-builders split): byte-copies of the sonic lanes'
# meta.json.  They carry the SAME agent-definition contract but are NOT
# frozen to a single tools/model/team value (they are meant to diverge).
TWIN_AGENTS = ("adaptive-developer", "adaptive-coder", "adaptive-tester", "adaptive-code-reviewer")
TWIN_DUTY_BLOCK = (
    "## Reporting Anomalies\n"
    "\n"
    "When I see something abnormal in my work — a defect, a contradiction, "
    "a stuck step — I report it\n"
    "with `report_anomaly`: what kind of problem, what I saw, how serious, "
    "what I think caused it. One\n"
    "report per distinct problem, never the same one twice. The tool "
    "collects the evidence itself.\n"
)
ADAPTIVE_TEAM_PATHS = tuple(
    f"agents/{agent}/{name}"
    for agent in ADAPTIVE_AGENTS
    for name in ADAPTIVE_TEAM_FILES
)  # 15 paths

# ---- FROZEN [sonic-llm-pins-v3] (combined spec §1/§2.2 + D-B: developer
# joins the judgment class at "agentic"; coder/tester stay "coding";
# leader/reviewer stay "agentic") ----
EXPECTED_LLM_MODEL = {
    "sonic-leader": "agentic",
    "sonic-developer": "agentic",
    "sonic-coder": "coding",
    "sonic-reviewer": "agentic",
    "sonic-tester": "coding",
}
EXPECTED_MODELS_IN_DEFAULT_SET = ("agentic", "coding")
# ---- END FROZEN [sonic-llm-pins-v3] ----

# This lane's base — the A9 steady-team fence is judged relative to it.
AGENTS_FENCE_BASE = "3f45cd6dd"

# Config single source (AST-extracted, never imported in the static layer).
ALLOWED_MODELS_CONST = "_ALLOWED_MODELS_DEFAULT"  # daemon/config.py
CONFIG_FILE = "daemon/config.py"
AUTH_FILE = "daemon/tools/_auth.py"
TOOL_REQUIRED_CONST = "TOOL_REQUIRED_AGENTS"

# Fallback copy of TOOL_REQUIRED_AGENTS used ONLY by the in-memory self-test
# fixtures (the static layer AST-extracts the live dict; if that extraction
# fails the static layer FAILS LOUDLY — never silently falls back).
_TOOL_REQUIRED_AGENTS_FROZEN = {
    "knowledge": ["explorer", "kb-writer"],
    "chart": ["charter"],
    "image": ["image-reader"],
    "council": ["governor"],
    "design": ["image-comparator"],
}


class CheckFailure(AssertionError):
    """One failed assertion, shaped ``FAIL <id> <message>`` per spec §3."""

    def __init__(self, ac_id: str, message: str) -> None:
        self.ac_id = ac_id
        self.message = message
        super().__init__(f"FAIL {ac_id} {message}")


# ---------------------------------------------------------------------------
# Baseline path-set property helper (owned by module bpp-helper).
#
# tests/unit/_prompt_artifact_baseline_prop.py owns the DERIVATION (the
# runtime-derived versioned-artifact path set — never a hand-written list)
# and the COMPARISON.  It is loaded BY FILE PATH — never as a package import
# — so this pack keeps running on a bare python3 with NO daemon package
# import (``import daemon...`` executes daemon/__init__.py, which drags the
# langchain stack).  REGISTER the module in sys.modules BEFORE exec_module:
# REGISTRATION-RATIONALE-POINTER: the true reason for registering THIS helper
# in sys.modules is stated ONCE, in tests/unit/_prompt_artifact_baseline_prop.py
# (the REGISTRATION-RATIONALE-CANONICAL block in that file's module docstring).
# Do not restate it here: a copy is how the false version spread.
#
# MERGE DEPENDENCY: the helper file is owned by module bpp-helper — merge
# that module FIRST (this module's merge order is 2).  A missing helper is a
# LOUD failure (A8 REDs naming the path), NEVER a silent skip.
# ---------------------------------------------------------------------------
BASELINE_PROP_HELPER_PATH = (
    ROOT / "tests" / "unit" / "_prompt_artifact_baseline_prop.py"
)
_BASELINE_PROP_MODULE = None


def _baseline_prop_helper():
    """Load the baseline-property helper BY FILE PATH (see the fence above)."""
    global _BASELINE_PROP_MODULE
    if _BASELINE_PROP_MODULE is not None:
        return _BASELINE_PROP_MODULE
    import importlib.util

    if not BASELINE_PROP_HELPER_PATH.is_file():
        raise CheckFailure(
            "A8",
            f"baseline-property helper not found: {BASELINE_PROP_HELPER_PATH} "
            "(owned by module bpp-helper — merge it FIRST)",
        )
    spec = importlib.util.spec_from_file_location(
        "_prompt_artifact_baseline_prop", BASELINE_PROP_HELPER_PATH
    )
    if spec is None or spec.loader is None:
        raise CheckFailure(
            "A8", f"cannot build import spec for {BASELINE_PROP_HELPER_PATH}"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # register BEFORE exec_module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # pragma: no cover - helper load failure path
        raise CheckFailure(
            "A8", f"cannot load {BASELINE_PROP_HELPER_PATH}: {exc}"
        ) from exc
    _BASELINE_PROP_MODULE = module
    return module


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _norm(text: str) -> str:
    """Collapse all whitespace runs to single spaces (markdown re-wrap safe)."""
    return " ".join(text.split())


def _contains(haystack: str, needle: str) -> bool:
    return _norm(needle) in _norm(haystack)


def _count_norm(haystack: str, needle: str) -> int:
    """Whitespace-normalized substring occurrence count (markdown re-wrap safe)."""
    return _norm(haystack).count(_norm(needle))


def _count_token(text: str, token: str) -> int:
    return len(re.findall(re.escape(token), text, flags=re.IGNORECASE))


# ---------------------------------------------------------------------------
# AST extraction of daemon constants (stdlib-only; loud on failure).
# ---------------------------------------------------------------------------

def _extract_const_from_source(path: Path, const_name: str):
    """literal_eval a module-level ``<name> = <literal>`` assignment."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == const_name for t in node.targets):
                return ast.literal_eval(node.value)
        if isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == const_name:
                if node.value is not None:
                    return ast.literal_eval(node.value)
    raise CheckFailure(
        "static",
        f"const {const_name!r} not found in {path} — daemon surface drifted; "
        "re-derive the pack constant (spec §7-4 VERIFY-AT-IMPL)",
    )


def _eval_audience_node(node) -> set:
    """Evaluate a set-ish AST node: ``{...}`` / ``set([...])`` / ``frozenset({...})``."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
            and node.func.id in ("set", "frozenset", "list", "tuple"):
        return set(_eval_audience_node(node.args[0]))
    if isinstance(node, (ast.Set, ast.List, ast.Tuple)):
        return {ast.literal_eval(elt) for elt in node.elts}
    raise CheckFailure(
        "A23",
        f"unsupported DEFAULT_AUDIENCE_SETS value node: {type(node).__name__}",
    )


def extract_pok_audience(root: Path = ROOT) -> dict:
    """AST-extract ``DEFAULT_AUDIENCE_SETS`` (dict[str, frozenset]) from source."""
    path = root / POK_INJECTION_FILE
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        target_node = None
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == POK_AUDIENCE_CONST for t in node.targets
        ):
            target_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) \
                and node.target.id == POK_AUDIENCE_CONST and node.value is not None:
            target_node = node.value
        if target_node is not None:
            if not isinstance(target_node, ast.Dict):
                raise CheckFailure("A23", f"{POK_AUDIENCE_CONST} is not a dict literal")
            out = {}
            for k, v in zip(target_node.keys, target_node.values):
                out[ast.literal_eval(k)] = _eval_audience_node(v)
            return out
    raise CheckFailure(
        "static", f"const {POK_AUDIENCE_CONST!r} not found in {path}"
    )


def extract_tool_required_agents(root: Path = ROOT) -> dict:
    value = _extract_const_from_source(root / AUTH_FILE, TOOL_REQUIRED_CONST)
    if not isinstance(value, dict):
        raise CheckFailure("static", f"{TOOL_REQUIRED_CONST} is not a dict")
    return value


def extract_allowed_models_default(root: Path = ROOT) -> list:
    value = _extract_const_from_source(root / CONFIG_FILE, ALLOWED_MODELS_CONST)
    return list(value)


# ---------------------------------------------------------------------------
# Fixture: the single data surface both the real tree and the self-test
# in-memory fixtures feed to the assertion functions.
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class Fixture:
    metas: dict  # agent -> RAW meta.json text
    texts: dict  # relpath -> file text
    baseline: dict  # baseline path -> sha row
    seal: dict  # SEALED_SHA_BASELINES rows
    agents_changed: list  # A9 input: committed-delta UNION working-tree paths
    tool_required_agents: dict
    allowed_models_default: list
    pok_audience: dict
    # A8's DERIVED side: the versioned-artifact path set this fixture
    # represents — RUNTIME-DERIVED for the real fixture (the tree), and the
    # fixture's OWN synthetic roster for the self-test fixture.  Never a
    # hand-written list, never a row COUNT.
    derived_paths: tuple = ()
    baseline_text: str = ""  # raw baseline file text (carries malformed lines)
    partition: set = dataclasses.field(default_factory=set)  # EXPECTED side for the seal leg

    def bytes(self, relpath: str) -> bytes:
        return self.texts[relpath].encode("utf-8")

    def sha(self, relpath: str) -> str:
        return _sha256_bytes(self.bytes(relpath))


def _git_changed_agents(root: Path) -> list:
    """A9 input: committed delta UNION working-tree status, under agents/."""
    changed: set = set()
    committed = subprocess.run(
        ["git", "diff", "--name-only", f"{AGENTS_FENCE_BASE}..HEAD", "--", "agents/"],
        capture_output=True, text=True, cwd=str(root), check=False,
    )
    if committed.returncode != 0:
        raise CheckFailure("A9", f"git diff failed: {committed.stderr.strip()}")
    changed.update(ln.strip() for ln in committed.stdout.splitlines() if ln.strip())
    status = subprocess.run(
        ["git", "status", "--porcelain", "--", "agents/"],
        capture_output=True, text=True, cwd=str(root), check=False,
    )
    if status.returncode != 0:
        raise CheckFailure("A9", f"git status failed: {status.stderr.strip()}")
    for line in status.stdout.splitlines():
        if len(line) < 4:
            continue
        path = line[3:].strip()
        if " -> " in path:  # rename rows: keep the NEW path
            path = path.split(" -> ", 1)[1]
        path = path.strip('"').rstrip("/")
        if path:
            changed.add(path)
    return sorted(changed)


def build_real_fixture(root: Path = ROOT) -> Fixture:
    metas = {}
    texts = {}
    for agent in SONIC_AGENTS:
        metas[agent] = (root / "agents" / agent / "meta.json").read_text(encoding="utf-8")
    for agent in TWIN_AGENTS:
        mp = root / "agents" / agent / "meta.json"
        metas[agent] = mp.read_text(encoding="utf-8") if mp.is_file() else ""
    needed = [
        LEADER_WORKFLOW,
        LEADER_RULE,
        DEV_WORKFLOW,
        DEV_RULE,
        DEV_TOOLS_NOTE,
        "agents/sonic-coder/workflow.md",
        "agents/sonic-coder/rule.md",
        "agents/sonic-coder/tools_note.md",
        "agents/sonic-reviewer/workflow.md",
        "agents/sonic-reviewer/rule.md",
        TESTER_WORKFLOW,
        TESTER_RULE,
        PACKS_REGISTRY,
        SPEC_FILE,  # v1.3: the amend-block markers + §11.1 set-membership row
        SPEC_V1_FILE,  # r3 sweep: the SUPERSEDED pointer marker on the v1 record
        ARI_RULE,
        "agents/ari/workflow.md",
        "agents/ari/soul.md",
    ] + list(SONIC_BASELINE_PATHS)  # A8(c) re-hashes every sonic artifact
    for rel in needed:
        texts[rel] = (root / rel).read_text(encoding="utf-8")
    for agent in TWIN_AGENTS:
        rp = root / "agents" / agent / "rule.md"
        texts[f"agents/{agent}/rule.md"] = rp.read_text(encoding="utf-8") if rp.is_file() else ""
    baseline = {}
    _baseline_text = (root / BASELINE_FILE).read_text(encoding="utf-8")
    for line in _baseline_text.splitlines():
        m = re.match(r"^([0-9a-f]{64})  (agents/.+)$", line)
        if m:
            baseline[m.group(2)] = m.group(1)
    seal = extract_seal_dict(root / SEAL_FILE)
    # The DERIVED side of A8's path-set property: the versioned-artifact
    # paths RUNTIME-DERIVED from this tree (never a hand-written list, never
    # a row count).  A missing helper (module bpp-helper not merged yet)
    # leaves it EMPTY and the A8 leg raises the LOUD failure — never a
    # silent skip.
    derived_paths: tuple = ()
    try:
        derived_paths = tuple(
            _baseline_prop_helper().derived_versioned_paths(root / "agents")
        )
    except CheckFailure:
        derived_paths = ()
    return Fixture(
        metas=metas,
        texts=texts,
        baseline=baseline,
        baseline_text=_baseline_text,
        seal=seal,
        partition=extract_seal_partition(root / DUTY_PROMPTS_FILE),
        agents_changed=_git_changed_agents(root),
        tool_required_agents=extract_tool_required_agents(root),
        allowed_models_default=extract_allowed_models_default(root),
        pok_audience=extract_pok_audience(root),
        derived_paths=derived_paths,
    )


def extract_seal_dict(path: Path) -> dict:
    """ast.literal_eval the SEALED_SHA_BASELINES dict out of the e2e test."""
    lines = path.read_text(encoding="utf-8").splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.startswith(SEAL_DICT_NAME) and "= {" in line:
            start = i
            break
    if start is None:
        raise CheckFailure("A8", f"{SEAL_DICT_NAME} not found in {path}")
    end = None
    for i in range(start, len(lines)):
        if lines[i] == "}":
            end = i
            break
    if end is None:
        raise CheckFailure("A8", f"{SEAL_DICT_NAME} closing brace not found")
    block = "\n".join(lines[start:end + 1])
    try:
        return ast.literal_eval(block.split("=", 1)[1].strip())
    except (ValueError, SyntaxError) as exc:
        raise CheckFailure("A8", f"{SEAL_DICT_NAME} literal_eval failed: {exc}")


def extract_seal_partition(path: Path) -> set:
    """AST-extract the independent partition set from the duty prompts file.

    Reads SEAL_REPINNED_BASE_VALUES and SEAL_UNTOUCHED_BASE_VALUES (dicts)
    by name; returns the set of paths (dict keys).  Stdlib only.
    """
    if not path.is_file():
        raise CheckFailure("A8", f"partition source file not found: {path}")
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        raise CheckFailure("A8", f"partition source unreadable: {path}: {exc}")
    found: dict[str, object] = {}
    for wanted in (SEAL_REPINNED_NAME, SEAL_UNTOUCHED_NAME):
        for node in tree.body:
            if isinstance(node, ast.AnnAssign):
                if isinstance(node.target, ast.Name) and node.target.id == wanted and node.value is not None:
                    try:
                        found[wanted] = ast.literal_eval(node.value)
                    except (ValueError, SyntaxError) as exc:
                        raise CheckFailure("A8", f"{wanted} literal_eval failed: {exc}")
                    break
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == wanted:
                        try:
                            found[wanted] = ast.literal_eval(node.value)
                        except (ValueError, SyntaxError) as exc:
                            raise CheckFailure("A8", f"{wanted} literal_eval failed: {exc}")
                        break
                if wanted in found:
                    break
        if wanted not in found:
            raise CheckFailure("A8", f"{wanted} not found in {path}")
    repinned = found[SEAL_REPINNED_NAME]
    untouched = found[SEAL_UNTOUCHED_NAME]
    if not isinstance(repinned, dict):
        raise CheckFailure("A8", f"{SEAL_REPINNED_NAME} is not a dict in {path}")
    if not isinstance(untouched, dict):
        raise CheckFailure("A8", f"{SEAL_UNTOUCHED_NAME} is not a dict in {path}")
    return set(repinned) | set(untouched)


# ---------------------------------------------------------------------------
# The assertion functions.  Each raises CheckFailure on drift.
# ---------------------------------------------------------------------------

def a1_meta_parse(fx: Fixture) -> None:
    """A1: meta.json parses; required keys present; id == directory name."""
    required = ("id", "name", "tools", "team_members", "innate_skills", "llm_model")
    for agent in SONIC_AGENTS:
        rel = f"agents/{agent}/meta.json"
        raw = fx.metas[agent]
        try:
            meta = json.loads(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            raise CheckFailure("A1", f"{rel}: JSON error: {exc}") from exc
        if not isinstance(meta, dict):
            raise CheckFailure("A1", f"{rel}: top level is not an object")
        missing = [k for k in required if k not in meta]
        if missing:
            raise CheckFailure("A1", f"{rel}: missing key(s) {missing}")
        if meta["id"] != agent:
            raise CheckFailure("A1", f"{rel}: id={meta['id']!r} != dirname {agent!r}")


def _team(fx: Fixture, agent: str) -> list:
    """Absent -> [] normalization (phase1 §3.5; naive ==[] KeyErrors)."""
    meta = json.loads(fx.metas[agent])
    team = meta.get("team_members")
    return list(team) if team else []


def _tools(fx: Fixture, agent: str) -> tuple:
    meta = json.loads(fx.metas[agent])
    tools = meta.get("tools") or {}
    allow = list(tools.get("allow") or [])
    deny = list(tools.get("deny") or [])
    return allow, deny


def a2_team_members(fx: Fixture) -> None:
    """A2: exact team sets after absent->[] normalization (D-H lockstep)."""
    for agent in SONIC_AGENTS:
        team = _team(fx, agent)
        expected = FROZEN_TEAMS[agent]
        if team != expected:
            raise CheckFailure("A2", f"team_members: {agent} actual={team} expected={expected}")


def _effective_spawn_set(fx: Fixture, agent: str) -> set:
    team = set(_team(fx, agent))
    allow, _deny = _tools(fx, agent)
    implicit: set = set()
    for category in allow:
        implicit.update(fx.tool_required_agents.get(category, []))
    return team | implicit


def a3_allow_deny(fx: Fixture) -> None:
    """A3: frozen allow/deny arrays verbatim + effective spawn sets."""
    for agent in SONIC_AGENTS:
        allow, deny = _tools(fx, agent)
        if allow != FROZEN_TOOLS[agent]["allow"]:
            raise CheckFailure(
                "A3", f"allow/deny drift: {agent} allow actual={allow} "
                f"expected={FROZEN_TOOLS[agent]['allow']}")
        if deny != FROZEN_TOOLS[agent]["deny"]:
            raise CheckFailure(
                "A3", f"allow/deny drift: {agent} deny actual={deny} "
                f"expected={FROZEN_TOOLS[agent]['deny']}")
    for agent in SONIC_AGENTS:
        effective = _effective_spawn_set(fx, agent)
        if effective != EXPECTED_EFFECTIVE[agent]:
            raise CheckFailure(
                "A3", f"effective spawn set: {agent} expected "
                f"{sorted(EXPECTED_EFFECTIVE[agent])} got {sorted(effective)}")


def a4_llm_model(fx: Fixture) -> None:
    """A4: per-agent llm_model pin map; BOTH pin values in the in-tree set."""
    for agent in SONIC_AGENTS:
        meta = json.loads(fx.metas[agent])
        model = meta.get("llm_model")
        expected = EXPECTED_LLM_MODEL[agent]
        if model != expected:
            raise CheckFailure("A4", f"{agent}.llm_model={model} expected={expected}")
    for model in EXPECTED_MODELS_IN_DEFAULT_SET:
        if model not in fx.allowed_models_default:
            raise CheckFailure(
                "A4", f"{model} missing from in-tree {ALLOWED_MODELS_CONST} "
                f"={fx.allowed_models_default}")


def a5_recursion(fx: Fixture) -> None:
    """A5: multiplier 7 on sonic-coder AND sonic-developer; key ABSENT on the
    other THREE (leader, reviewer, tester).

    v2 (2026-12-05): the developer joins the coder on the raised step quota
    (300 * 7 = 2100 steps against the 300-step global ceiling in
    config.yaml) — the developer dispatches and MERGES the commission's
    module branches, which is the longest-running role in the team.
    """
    values = {}
    for agent in SONIC_AGENTS:
        meta = json.loads(fx.metas[agent])
        values[agent] = meta.get("recursion_limit_multiplier")
    for agent in ("sonic-coder", "sonic-developer"):
        if values[agent] != 7:
            raise CheckFailure(
                "A5", f"multiplier: {agent}={values[agent]} expected=7")
    others = {a: v for a, v in values.items()
              if a not in ("sonic-coder", "sonic-developer")}
    not_absent = {a: v for a, v in others.items() if v is not None}
    if not_absent:
        raise CheckFailure(
            "A5", f"multiplier: coder=7 developer=7 others={not_absent} (must be ABSENT)")


def a6_integration_surfaces(fx: Fixture) -> None:
    """A6: HANDOFF-v2's 7 headers in the DEVELOPER workflow + HANDOFF_PATH
    three-way (developer/reviewer/tester, now the shared-planning-dir literal)
    + the FROZEN [sonic-module-report-v2] template in the coder workflow."""
    dev = fx.texts[DEV_WORKFLOW]
    for header in HANDOFF_HEADERS:
        if header not in dev:
            raise CheckFailure("A6", f'missing handoff-v2 header "{header}"')
    lines_by_file = {}
    for rel in HANDOFF_FILES:
        hits = [ln for ln in fx.texts[rel].splitlines()
                if ln.startswith("HANDOFF_PATH = ")]
        if len(hits) != 1:
            raise CheckFailure("A6", f"{rel}: expected exactly 1 HANDOFF_PATH line, got {len(hits)}")
        if not hits[0].startswith(HANDOFF_PATH_PREFIX):
            raise CheckFailure("A6", f"{rel}: HANDOFF literal drift: {hits[0]!r}")
        lines_by_file[rel] = hits[0]
    distinct = set(lines_by_file.values())
    if len(distinct) != 1:
        raise CheckFailure("A6", f"HANDOFF path drift: {sorted(distinct)}")
    coder = fx.texts["agents/sonic-coder/workflow.md"]
    if not any(ln.startswith(MODULE_REPORT_PREFIX) for ln in coder.splitlines()):
        raise CheckFailure("A6", "coder workflow missing the MODULE-REPORT template line")
    for key in MODULE_REPORT_KEYS:
        if key not in coder:
            raise CheckFailure("A6", f"coder workflow missing module-report key {key!r}")


def a8_ari_pins(fx: Fixture, run_generator_check: bool = False) -> None:
    """A8: Ari rule.md exactly-1-Plane + backing note; seal consistency;
    baseline 20 sonic rows with LIVE digests + the DERIVED path-set property
    (the baseline's parsed PATHS must EQUAL the versioned-artifact paths
    derived at runtime — MEMBERSHIP both directions, NO row count; plus the
    generator --check)."""
    rule = fx.texts[ARI_RULE]
    plane_count = _count_token(rule, "plane")
    if plane_count != 1:
        raise CheckFailure("A8", f"rule.md plane count={plane_count}")
    if _count_token(rule, _BACKING_NOTE_TOKEN) < 1:
        raise CheckFailure("A8", f"rule.md plane count={plane_count} but backing note token missing")
    for rel in ("agents/ari/workflow.md", "agents/ari/soul.md"):
        if _count_token(fx.texts[rel], "plane") != 0:
            raise CheckFailure("A8", f"{rel} plane count must be 0")
    # (b) seal consistency — the seal set IS cross-checked against an
    #     INDEPENDENT partition (the two base-value dicts in
    #     tests/unit/test_anomaly_report_duty_prompts.py); there is no
    #     row-count literal; the partition IS the derivation (re-deriving
    #     from the table itself would measure nothing).
    partition = fx.partition
    seal_keys = set(fx.seal)
    missing = partition - seal_keys
    extra = seal_keys - partition
    if missing or extra:
        raise CheckFailure(
            "A8",
            f"seal partition mismatch: missing={sorted(missing)} "
            f"extra={sorted(extra)}",
        )
    want = fx.seal.get(ARI_RULE)
    actual = fx.sha(ARI_RULE)
    if want is None:
        raise CheckFailure("A8", f"seal map missing row for {ARI_RULE}")
    if want != actual:
        raise CheckFailure("A8", f"seal stale for {ARI_RULE}: pinned {want} != actual {actual}")
    # (c) baseline, FIRST the DERIVED path-set property: the baseline's
    #     parsed PATHS must EQUAL the versioned-artifact paths derived at
    #     runtime (the real tree for the static layer; the fixture's OWN
    #     synthetic roster for the self-test layer).  MEMBERSHIP only —
    #     BOTH directions, BOTH diffs named.  A dropped row is MISSING (in
    #     the tree, not stamped); a stamped row the tree does not carry is
    #     EXTRA.  The row COUNT is a property of the tree, never a pin: a
    #     roster add/retire leaves this GREEN until the baseline is
    #     re-stamped.
    helper = _baseline_prop_helper()
    diff = helper.compare_baseline_text(fx.baseline_text, fx.derived_paths)
    if diff.missing or diff.extra or diff.malformed or diff.misordered:
        raise CheckFailure(
            "A8",
            "baseline path set != derived versioned-artifact path set — "
            "MISSING from baseline (in tree, not stamped): "
            f"{sorted(diff.missing) or '∅'}; "
            "EXTRA in baseline (stamped, not in tree): "
            f"{sorted(diff.extra) or '∅'}; "
            "MALFORMED baseline lines: "
            f"{list(diff.malformed) or '∅'}; "
            "MISORDERED paths: "
            f"{list(diff.misordered) or '∅'}",
        )
    # (d) baseline CONTENT pin: the 20 sonic rows carry LIVE digests.
    for rel in SONIC_BASELINE_PATHS:
        row = fx.baseline.get(rel)
        if row is None:
            raise CheckFailure("A8", f"baseline missing sonic row: {rel}")
        if row != fx.sha(rel):
            raise CheckFailure("A8", f"baseline row stale for {rel}: {row} != actual {fx.sha(rel)}")
    if run_generator_check:
        proc = subprocess.run(
            [sys.executable, "scripts/protection/generate_prompt_artifact_baseline.py",
             "--check", "--tree", "."],
            capture_output=True, text=True, cwd=str(ROOT), check=False,
        )
        if proc.returncode != 0:
            raise CheckFailure(
                "A8", f"generator --check rc={proc.returncode}: "
                f"{(proc.stdout + proc.stderr).strip()[:400]}")


def a9_steady_team(fx: Fixture) -> None:
    """A9: changed agents/ set (committed UNION worktree) = sonic-* + baseline
    + exactly ari/rule.md + the adaptive team's own files; positive shape:
    sonic dirs present.

    v0.30.5: the fence base is this lane's base commit (3f45cd6dd), so the
    only non-sonic, non-baseline agent change this lane may make is the Ari
    note.  The expert-team agent dirs stay UNTOUCHED (the dispatcher fence).

    2026-12-26 (adaptive-team reconcile, merge d8ddfa75c): the adaptive
    team's own dir files (meta.json + soul/rule/workflow/tools_note per dir,
    ADAPTIVE_TEAM_PATHS) are admitted into the expected set — derived from
    the dirs, never hand-listed.  The fence meaning is unchanged: expert-team
    agent dirs (leader / planner / developer / reviewer / ...) stay UNTOUCHED,
    and AGENTS_FENCE_BASE does NOT move.
    """
    residual = [p for p in fx.agents_changed
                if not p.startswith("agents/sonic-")
                and p != BASELINE_FILE
                and p not in ADAPTIVE_TEAM_PATHS]
    if sorted(residual) != [ARI_RULE]:
        raise CheckFailure("A9", f"unexpected agents/ edit: {residual or '(none)'}")
    if ARI_RULE not in fx.agents_changed:
        raise CheckFailure("A9", f"expected {ARI_RULE} in the changed set (positive shape)")
    if not any(p.startswith("agents/sonic-") for p in fx.agents_changed):
        raise CheckFailure("A9", "sonic dirs absent from the changed set (positive shape)")


def a10_dev_pause_handover(fx: Fixture) -> None:
    """A10 (Ruling A-i/ii): the developer pauses on high/extremely-high — the
    PAUSE sentence and the handover-suggestion line live in BOTH rule.md AND
    workflow.md (positive shape, normalized containment)."""
    for rel in (DEV_RULE, DEV_WORKFLOW):
        text = fx.texts[rel]
        if not _contains(text, DEV_PAUSE_SENTENCE):
            raise CheckFailure("A10", f"developer pause sentence missing in {rel}")
        if not _contains(text, DEV_HANDOVER_LINE):
            raise CheckFailure("A10", f"developer handover-suggestion line missing in {rel}")
        if not _contains(text, COMPLEXITY_BANDS):
            raise CheckFailure("A10", f"developer complexity bands missing in {rel}")


def a11_ari_note(fx: Fixture) -> None:
    """A11: Ari note heading + 3 frozen anchors; note region Plane-free."""
    text = fx.texts[ARI_RULE]
    lines = text.splitlines()
    heading_idx = None
    for i, ln in enumerate(lines):
        if ln.strip() == ARI_HEADING:
            heading_idx = i
            break
    if heading_idx is None:
        raise CheckFailure("A11", "Ari note heading/anchor missing (heading)")
    region_lines = []
    for ln in lines[heading_idx + 1:]:
        if re.match(r"^#{1,3} ", ln):
            break
        region_lines.append(ln)
    region = "\n".join(region_lines)
    for anchor in ARI_ANCHORS:
        if not _contains(region, anchor):
            raise CheckFailure("A11", f"Ari note heading/anchor missing: {anchor!r}")
    if _count_token(region, "plane"):
        raise CheckFailure("A11", "plane in Ari note")
    if re.search(r"^## Cardinal", region, flags=re.MULTILINE):
        raise CheckFailure("A11", "## Cardinal inside Ari note")


def a12_knowledge_write_contract(fx: Fixture) -> None:
    """A12 (v1.3 C4, REWRITTEN — pinned in BOTH directions): the
    KNOWLEDGE-WRITE CONTRACT literal is REQUIRED in the developer's THREE
    artifacts + the LEADER-KNOWLEDGE-WRITE CONTRACT in the leader's TWO
    artifacts + the spec's KNOWLEDGE-WRITE CONTRACT marker; the three OLD
    never-experience sentences are PROHIBITED (absent) from the developer
    artifacts, and the leader artifacts must NOT re-assert a developer
    knowledge prohibition (the cross-module contradiction pin)."""
    # REQUIRED side — the v1.3 grant.
    for rel in (DEV_RULE, DEV_WORKFLOW, DEV_TOOLS_NOTE):
        if not _contains(fx.texts[rel], DEV_KNOWLEDGE_WRITE_CONTRACT):
            raise CheckFailure("A12", f"KNOWLEDGE-WRITE CONTRACT literal missing in {rel}")
    for rel in (LEADER_RULE, LEADER_WORKFLOW):
        if not _contains(fx.texts[rel], LEADER_KNOWLEDGE_WRITE_CONTRACT):
            raise CheckFailure(
                "A12", f"LEADER-KNOWLEDGE-WRITE CONTRACT literal missing in {rel}")
    if not _contains(fx.texts[SPEC_FILE], "KNOWLEDGE-WRITE CONTRACT"):
        raise CheckFailure("A12", "spec amend block missing the KNOWLEDGE-WRITE CONTRACT marker")
    # PROHIBITED side — the reversed v1.2 never-experience sentences.
    prohibited = (
        (DEV_RULE, DEV_RULE_NEVER_EXPERIENCE),
        (DEV_WORKFLOW, DEV_WORKFLOW_EXPLORE_BOUND),
        (DEV_TOOLS_NOTE, DEV_TOOLSNOTE_NEVER_EXPERIENCE),
    )
    for rel, needle in prohibited:
        if _contains(fx.texts[rel], needle):
            raise CheckFailure(
                "A12",
                f"reversed never-experience prohibition re-asserted in {rel} "
                "(v1.3 C4 removed it — the developer MAY write one experience())")
    # PROHIBITED in the LEADER artifacts — a clause re-asserting that the
    # developer cannot write knowledge.
    for rel in (LEADER_RULE, LEADER_WORKFLOW):
        for clause in LEADER_NO_DEVELOPER_WRITE_CLAUSES:
            if _contains(fx.texts[rel], clause):
                raise CheckFailure(
                    "A12",
                    f"leader artifact re-asserts a developer knowledge "
                    f"prohibition ({clause!r}) in {rel}")


def a13_coder_discipline(fx: Fixture) -> None:
    """A13 (combined spec §3.3): the coder artifacts assert BOTH discipline
    shapes — source-exploration-expected AND RAG-excluded — in rule.md AND
    workflow.md, plus the tools_note no-knowledge marker."""
    for rel in CODER_DISCIPLINE_FILES:
        text = fx.texts[rel]
        if not _contains(text, CODER_SOURCE_EXPLORE_SENTENCE):
            raise CheckFailure("A13", f"coder source-exploration shape missing in {rel}")
        if not _contains(text, CODER_RAG_EXCLUSION_SENTENCE):
            raise CheckFailure("A13", f"coder RAG-exclusion shape missing in {rel}")
    note = fx.texts[CODER_TOOLS_NOTE]
    if CODER_NO_KNOWLEDGE_MARKER not in note:
        raise CheckFailure("A13", "coder tools_note missing the no-knowledge marker")
    if re.search(r"^- `knowledge` —", note, flags=re.MULTILINE):
        raise CheckFailure("A13", "coder tools_note still carries a HELD knowledge row")


def a14_leader_fast_path(fx: Fixture) -> None:
    """A14 (combined spec §7/D-E): the FROZEN fast-path gate line in the
    leader's rule.md AND workflow.md."""
    for rel in (LEADER_RULE, LEADER_WORKFLOW):
        if FAST_PATH_GATE_LINE not in fx.texts[rel]:
            raise CheckFailure("A14", f"fast-path gate line drift in {rel}")


def a15_handover_shape(fx: Fixture) -> None:
    """A15 (Ruling A-ii): the HANDOVER-REPORT shape — first line + six fields —
    present in the leader's workflow (the shape block lives there; the rule
    names the HANDOVER REPORT it produces)."""
    workflow = fx.texts[LEADER_WORKFLOW]
    if not _contains(workflow, "HANDOVER-REPORT:"):
        raise CheckFailure("A15", "HANDOVER-REPORT shape missing in workflow")
    for field in HANDOVER_REPORT_FIELDS:
        if not _contains(workflow, field):
            raise CheckFailure("A15", f"handover-report field missing in workflow: {field!r}")


def a16_leader_adjudication(fx: Fixture) -> None:
    """A16 (Ruling A-iii): ACCEPT ends as a HANDOVER REPORT to Ari; REJECT
    continues — both pinned in the leader's rule.md AND workflow.md."""
    for rel in (LEADER_RULE, LEADER_WORKFLOW):
        text = fx.texts[rel]
        if not _contains(text, LEADER_ACCEPT_SENTENCE):
            raise CheckFailure("A16", f"leader ACCEPT adjudication missing in {rel}")
        if not _contains(text, LEADER_REJECT_SENTENCE):
            raise CheckFailure("A16", f"leader REJECT adjudication missing in {rel}")


def a17_dev_ordering(fx: Fixture) -> None:
    """A17 (Ruling A-iv): the developer's ORDERING — explore → plan →
    complexity verdict → THEN dispatch — pinned in the rule AND workflow."""
    for rel in (DEV_RULE, DEV_WORKFLOW):
        if not _contains(fx.texts[rel], DEV_ORDER_SENTENCE):
            raise CheckFailure("A17", f"developer verdict-ordering sentence missing in {rel}")


def a18_overrides(fx: Fixture) -> None:
    """A18 (Ruling C-a/b/c): the three override paths present in the leader's
    rule (the binding record) — USER / ARI / LEADER OVERRIDE."""
    rule = fx.texts[LEADER_RULE]
    for token in OVERRIDE_TOKENS:
        if token not in rule:
            raise CheckFailure("A18", f"override path missing in leader rule: {token!r}")
    # The override must be a RECOMMENDATION, not a hard stop, and the original
    # verdict must stay visible — the leader rule carries that binding sentence.
    if not _contains(rule, "RECOMMENDATION"):
        raise CheckFailure("A18", "leader rule does not state the handover is a RECOMMENDATION")


def a19_no_silent_downgrade(fx: Fixture) -> None:
    """A19 (Ruling C-vi): nothing silently downgrades the recorded verdict —
    the binding sentence + the handover-verdict attribution token."""
    if not _contains(fx.texts[LEADER_RULE], NO_DOWNGRADE_SENTENCE):
        raise CheckFailure("A19", "leader rule missing the no-silent-downgrade sentence")
    if not _contains(fx.texts[LEADER_WORKFLOW], NO_DOWNGRADE_SENTENCE):
        raise CheckFailure("A19", "leader workflow missing the no-silent-downgrade sentence")
    if HANDOVER_VERDICT_TOKEN not in fx.texts[LEADER_WORKFLOW]:
        raise CheckFailure("A19", "leader workflow missing the handover-verdict attribution token")


def a20_interop_handoff_path(fx: Fixture) -> None:
    """A20 (Ruling B.1/B.5): HANDOFF-v2 lives in the shared planning dir — the
    literal in all three consuming workflows + the developer's authorship path."""
    for rel in HANDOFF_FILES:
        if not _contains(fx.texts[rel], PLANNING_HANDOFF_DIR_TOKEN):
            raise CheckFailure("A20", f"HANDOFF planning-dir token missing in {rel}")
    if PLANNING_HANDOFF_DIR_TOKEN not in fx.texts[DEV_WORKFLOW]:
        raise CheckFailure("A20", "developer workflow missing the shared-planning-dir handoff path")


def a21_packs_registration(fx: Fixture) -> None:
    """A21 (Ruling B.2/B.5): the sonic pack is registered in the shared PACKS
    registry (one line), and the tester prompt carries the registration
    contract (standard test tree + one-line PACKS entry)."""
    if PACKS_PACK_ID not in fx.texts[PACKS_REGISTRY]:
        raise CheckFailure("A21", f"pack {PACKS_PACK_ID} not registered in {PACKS_REGISTRY}")
    tester = fx.texts[TESTER_RULE] + "\n" + fx.texts[TESTER_WORKFLOW]
    if PACKS_REGISTRY not in tester:
        raise CheckFailure("A21", "tester prompt does not reference the PACKS registry")
    if not _contains(tester, PACKS_GATE_TOKEN):
        raise CheckFailure("A21", "tester prompt missing the gate-verifiable = registered token")
    if not _contains(tester, "standard test tree"):
        raise CheckFailure("A21", "tester prompt missing the standard-test-tree write instruction")


def a22_prompt_protocol_lines(fx: Fixture) -> None:
    """A22 (Ruling B.3/B.5): both-team prompt protocol — the developer reads
    the shared planning dir regardless of authoring team, and leader/developer/
    tester each point at the shared PACKS registry."""
    if PLANNING_DIR_READ_TOKEN not in fx.texts[DEV_RULE]:
        raise CheckFailure("A22", "developer rule missing the shared-planning-dir read line")
    for rel in (LEADER_RULE, DEV_RULE, TESTER_RULE):
        if PACKS_REGISTRY not in fx.texts[rel]:
            raise CheckFailure("A22", f"{rel} missing the shared PACKS-registry line")


def a23_pok_audience(fx: Fixture) -> None:
    """A23 (Ruling B.4/B.5): the CODE defaults put sonic-leader/developer in
    `operation` and sonic-developer in `implementation` (release content)."""
    actual = {k: set(v) for k, v in fx.pok_audience.items()}
    expected = {k: set(v) for k, v in EXPECTED_POK_AUDIENCE.items()}
    for audience, members in expected.items():
        got = actual.get(audience)
        if got is None:
            raise CheckFailure("A23", f"DEFAULT_AUDIENCE_SETS missing audience {audience!r}")
        if got != members:
            raise CheckFailure(
                "A23", f"DEFAULT_AUDIENCE_SETS[{audience!r}] actual={sorted(got)} "
                f"expected={sorted(members)}")


def a24_explore_retry_gate(fx: Fixture) -> None:
    """A24 (v1.3 C1): the EXPLORE-RETRY GATE literal in the developer's
    rule.md + workflow.md and the leader's workflow.md, plus the spec's
    marker.  A retry after a timeout is ONE logical call; the refused
    "budget refilled" corruption is exercised by the counter-mutation leg
    (the gate literal's exactness refuses it)."""
    for rel in (DEV_RULE, DEV_WORKFLOW, LEADER_WORKFLOW):
        if not _contains(fx.texts[rel], EXPLORE_RETRY_GATE):
            raise CheckFailure("A24", f"EXPLORE-RETRY GATE literal missing in {rel}")
    if not _contains(fx.texts[SPEC_FILE], "EXPLORE-RETRY GATE"):
        raise CheckFailure("A24", "spec amend block missing the EXPLORE-RETRY GATE marker")


def _a25_closed_set_guard(fx: Fixture) -> None:
    """A25's CLOSED-SET GUARD: scan the reviewer's rule.md + workflow.md for
    ``REVIEW: <TOKEN>`` occurrences.  Any token outside the closed four is a
    MINTED token unless its line also declares it non-contract — a minted
    token anywhere else FAILS the check (a reviewer must not mint a fourth
    token by adjective)."""
    for rel in (REVIEWER_RULE, REVIEWER_WORKFLOW):
        for i, ln in enumerate(fx.texts[rel].splitlines(), 1):
            for m in REVIEW_TOKEN_RE.finditer(ln):
                token = m.group(1).strip()
                if token in REVIEW_CLOSED_SET:
                    continue
                if "non-contract" in ln and token in REVIEW_DECLARED_NONCONTRACT_TOKENS:
                    continue
                raise CheckFailure(
                    "A25",
                    f"minted out-of-set verdict token {token!r} in {rel}:{i} "
                    "(not on the non-contract declaration line — the set is CLOSED)")


def a25_review_verdict_vocabulary(fx: Fixture) -> None:
    """A25 (v1.3 C2): the CLOSED verdict vocabulary — required literals in
    the reviewer's rule.md + workflow.md AND the leader's rule.md +
    workflow.md; the SCOPE BLOCK + non-contract declaration (reviewer); the
    leader's FAIL / WITHDRAWN / MALFORMED handling + REVIEW LEG OUTCOMES;
    the spec's §11.1 set-membership row; plus the closed-set guard."""
    for rel in (REVIEWER_RULE, REVIEWER_WORKFLOW, LEADER_RULE, LEADER_WORKFLOW):
        if not _contains(fx.texts[rel], REVIEW_VOCAB_CLOSED):
            raise CheckFailure(
                "A25", f"REVIEW VERDICT VOCABULARY (CLOSED) literal missing in {rel}")
    for rel in (REVIEWER_RULE, REVIEWER_WORKFLOW):
        if not _contains(fx.texts[rel], REVIEW_SCOPE_BLOCK):
            raise CheckFailure("A25", f"SCOPE BLOCK literal missing in {rel}")
        if not _contains(fx.texts[rel], REVIEW_NONCONTRACT_DECLARATION):
            raise CheckFailure("A25", f"non-contract declaration missing in {rel}")
    for rel in (LEADER_RULE, LEADER_WORKFLOW):
        if not _contains(fx.texts[rel], LEADER_FAIL_HANDLING_LINE):
            raise CheckFailure("A25", f"leader FAIL-handling line missing in {rel}")
        if not _contains(fx.texts[rel], LEADER_WITHDRAWN_HANDLING_LINE):
            raise CheckFailure("A25", f"leader WITHDRAWN-handling line missing in {rel}")
        if not _contains(fx.texts[rel], LEADER_MALFORMED_VERDICT_LINE):
            raise CheckFailure("A25", f"leader MALFORMED VERDICT line missing in {rel}")
    if not _contains(fx.texts[LEADER_WORKFLOW], LEADER_REVIEW_LEG_OUTCOMES_LINE):
        raise CheckFailure("A25", "REVIEW LEG OUTCOMES line missing in leader workflow")
    # r2 — §3 state-machine diagram DISPOSITION segments: each must appear
    # TWICE (STANDARD + FAST diagram lines).  The leader's verdict handling
    # now lives in the diagram as well as the disposition table, so both
    # surfaces are pinned (anti-drift: a rewrite of either one REDs).
    for seg in LEADER_DIAGRAM_DISPOSITION_SEGMENTS:
        if _count_norm(fx.texts[LEADER_WORKFLOW], seg) < 2:
            raise CheckFailure(
                "A25",
                f"leader workflow §3 diagram missing disposition segment (must "
                f"appear in BOTH STANDARD and FAST lines): {seg!r}")
    # stale-string guard — the superseded diagram wording must be ABSENT.
    for stale in LEADER_DIAGRAM_STALE_STRINGS:
        if _contains(fx.texts[LEADER_WORKFLOW], stale):
            raise CheckFailure(
                "A25",
                f"leader workflow §3 diagram still carries superseded wording "
                f"(anti-drift): {stale!r}")
    if not _contains(fx.texts[SPEC_FILE], SPEC_SET_MEMBERSHIP_ROW):
        raise CheckFailure(
            "A25", "spec §11.1 set-membership row missing or edited (the set is CLOSED)")
    if not _contains(fx.texts[SPEC_FILE], "REVIEW VERDICT SET (v1.3)"):
        raise CheckFailure("A25", "spec amend block missing the REVIEW VERDICT SET (v1.3) marker")
    _a25_closed_set_guard(fx)


def a26_maintenancer_invocation_contract(fx: Fixture) -> None:
    """A26 (v1.3 C3): the MAINTENANCER INVOCATION CONTRACT — WHEN / WHAT /
    NOT — in the leader's rule.md AND workflow.md, including the two named
    claws ("NOT a verdict authority", "never converts a FAIL into a PASS"),
    plus the spec's marker."""
    for rel in (LEADER_RULE, LEADER_WORKFLOW):
        if not _contains(fx.texts[rel], MAINTENANCER_INVOCATION_CONTRACT):
            raise CheckFailure(
                "A26", f"MAINTENANCER INVOCATION CONTRACT literal missing in {rel}")
        if not _contains(fx.texts[rel], "NOT a verdict authority"):
            raise CheckFailure("A26", f"'NOT a verdict authority' clause missing in {rel}")
        if not _contains(fx.texts[rel], "never converts a FAIL into a PASS"):
            raise CheckFailure(
                "A26", f"'never converts a FAIL into a PASS' clause missing in {rel}")
    if not _contains(fx.texts[SPEC_FILE], "MAINTENANCER INVOCATION CONTRACT"):
        raise CheckFailure(
            "A26", "spec amend block missing the MAINTENANCER INVOCATION CONTRACT marker")


def a27_re_verify_gate(fx: Fixture) -> None:
    """A27 (v1.3 C5): the re-verify leg is MANDATORY and OBSERVABLE — the
    RE-VERIFY GATE / SENSITIVITY / RECEIPT literals in the leader's rule.md
    AND workflow.md, the RE-VERIFY LEG line + the §7 close-out receipt lines
    in the leader's workflow.md, the spec's RE-VERIFY GATE marker.  A
    reused-reviewer wording (weakening the fresh-instance requirement) is
    refused by the gate literal's exactness."""
    for rel in (LEADER_RULE, LEADER_WORKFLOW):
        if not _contains(fx.texts[rel], RE_VERIFY_GATE):
            raise CheckFailure("A27", f"RE-VERIFY GATE literal missing in {rel}")
        if not _contains(fx.texts[rel], RE_VERIFY_SENSITIVITY):
            raise CheckFailure("A27", f"RE-VERIFY SENSITIVITY literal missing in {rel}")
        if not _contains(fx.texts[rel], RE_VERIFY_RECEIPT):
            raise CheckFailure("A27", f"RE-VERIFY RECEIPT literal missing in {rel}")
    if not _contains(fx.texts[LEADER_WORKFLOW], RE_VERIFY_LEG_LINE):
        raise CheckFailure("A27", "RE-VERIFY LEG line missing in leader workflow")
    if RE_DISPATCH_RECEIPT_LINE not in fx.texts[LEADER_WORKFLOW]:
        raise CheckFailure("A27", "§7 re-dispatch receipt line missing in leader workflow")
    if RE_VERIFY_RECEIPT_LINE not in fx.texts[LEADER_WORKFLOW]:
        raise CheckFailure("A27", "§7 re-verify receipt line missing in leader workflow")
    # r2 — the diagram's FRESH-instance requirement is pinned in the diagram
    # too (re-verify on the new tip with a fresh reviewer AND a fresh tester),
    # so the freshness rule cannot be dropped from the operative flow.
    if _count_norm(fx.texts[LEADER_WORKFLOW], LEADER_DIAGRAM_FRESH_SEGMENT) < 2:
        raise CheckFailure(
            "A27",
            f"leader workflow §3 diagram missing the FRESH re-verify segment "
            f"(must appear in BOTH STANDARD and FAST lines): "
            f"{LEADER_DIAGRAM_FRESH_SEGMENT!r}")
    if not _contains(fx.texts[SPEC_FILE], "RE-VERIFY GATE"):
        raise CheckFailure("A27", "spec amend block missing the RE-VERIFY GATE marker")


def a29_swept_verdict_surfaces(fx: Fixture) -> None:
    """A29 (addendum A sweep, r3): the swept verdict surfaces AGREE — no
    surface may still PRESCRIBE an action the v1.3 rule forbids.

    REQUIRED: the leader's soul.md terminal-FAIL sentence + the one-fix /
    FRESH-re-verify sentence; the v1.1 spec's SUPERSEDED pointer marker
    (neutralising its own §6 verdict-format record); the v1 spec's
    SUPERSEDED pointer marker (neutralising its §3 disposition string,
    which REMAINS in the v1 record — measured, NOT guarded absent).
    PROHIBITED: the superseded soul rule sentence (measured gone)."""
    soul = fx.texts[LEADER_SOUL]
    if not _contains(soul, SOUL_TERMINAL_FAIL_SENTENCE):
        raise CheckFailure("A29", "leader soul.md missing the terminal-FAIL sentence")
    if not _contains(soul, SOUL_ONE_FIX_FRESH_SENTENCE):
        raise CheckFailure(
            "A29", "leader soul.md missing the one-fix / FRESH-re-verify sentence")
    if _contains(soul, SOUL_SUPERSEDED_RULE):
        raise CheckFailure(
            "A29",
            "leader soul.md still carries the superseded 'one fix attempt' "
            "rule sentence (anti-drift — it prescribed a fix attempt for a "
            "kill verdict)")
    if not _contains(fx.texts[SPEC_FILE], SPEC_V11_SUPERSEDED_MARKER):
        raise CheckFailure(
            "A29",
            "v1.1 spec missing the SUPERSEDED pointer marker (it neutralises "
            "the §6 verdict-format record sentence)")
    if not _contains(fx.texts[SPEC_V1_FILE], SPEC_V1_SUPERSEDED_MARKER):
        raise CheckFailure(
            "A29",
            "v1 spec missing the SUPERSEDED pointer marker (it neutralises "
            "the §3 disposition string that REMAINS in the v1 record — an "
            "unmarked prescription is the drift this pin exists to catch)")



def a30_twin_copies(fx: Fixture) -> None:
    """A30 (TWIN group, adaptive-builders split): apply the same
    agent-definition contract to the four byte-copies of the sonic lanes
    (adaptive-developer / adaptive-coder / adaptive-tester /
    adaptive-code-reviewer).  No per-agent tools/model/team equality map
    (those would freeze divergence); only the structural contract."""
    for agent in TWIN_AGENTS:
        rel = f"agents/{agent}/meta.json"
        raw = fx.metas.get(agent, "")
        try:
            meta = json.loads(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            raise CheckFailure("A30", f"{rel}: JSON error: {exc}") from exc
        if not isinstance(meta, dict):
            raise CheckFailure("A30", f"{rel}: top level is not an object")
        if meta.get("id") != agent:
            raise CheckFailure("A30", f"{rel}: id={meta.get('id')!r} != {agent!r}")
        tools = meta.get("tools") or {}
        allow = list(tools.get("allow") or [])
        if not allow:
            raise CheckFailure("A30", f"{rel}: tools.allow must be non-empty")
        if "nest-report" not in allow or allow[-1] != "nest-report":
            raise CheckFailure("A30", f"{rel}: 'nest-report' must be present and LAST in allow")
        idx = allow.index("nest-report")
        if idx == 0 or allow[idx - 1] != "pok":
            raise CheckFailure("A30", f"{rel}: 'pok' must immediately precede 'nest-report'")
        model = meta.get("llm_model")
        if model not in fx.allowed_models_default:
            raise CheckFailure("A30", f"{rel}: llm_model={model!r} not in allowed set")
        team = meta.get("team_members")
        if not isinstance(team, list):
            raise CheckFailure("A30", f"{rel}: team_members must be a list")
        rule_text = fx.texts.get(f"agents/{agent}/rule.md", "")
        if not rule_text:
            raise CheckFailure("A30", f"agents/{agent}/rule.md: missing or unreadable")
        if not rule_text.endswith(TWIN_DUTY_BLOCK):
            raise CheckFailure("A30", f"{agent}/rule.md: duty block must be byte-identical and last")
        if rule_text.count("## Reporting Anomalies") != 1:
            raise CheckFailure("A30", f"{agent}/rule.md: duty block count != 1")


ASSERTIONS = (
    ("A1", a1_meta_parse, "meta.json parse + id==dirname x5"),
    ("A2", a2_team_members, "team_members exact sets (sonic-leader=4 sonic + giter + devops + maintenancer + futurer + ba; developer=[coder, giter])"),
    ("A3", a3_allow_deny, "frozen allow/deny arrays + effective spawn sets"),
    ("A4", a4_llm_model, "llm_model pin map + both in default set"),
    ("A5", a5_recursion, "multiplier 7 on coder + developer; absent on leader/reviewer/tester"),
    ("A6", a6_integration_surfaces, "HANDOFF-v2 headers in developer workflow + shared-planning HANDOFF_PATH three-way + coder module-report template"),
    ("A8", a8_ari_pins, "Ari plane==1 + seal + baseline 20 sonic rows + derived path-set property"),
    ("A9", a9_steady_team, "steady/expert-team fence (union predicate vs 3f45cd6dd)"),
    ("A10", a10_dev_pause_handover, "developer pause on high/extremely-high + handover-suggestion line"),
    ("A11", a11_ari_note, "Ari sonic-team note heading + anchors + region hygiene"),
    ("A12", a12_knowledge_write_contract, "v1.3 C4 knowledge-write contract pinned BOTH directions (required grant + prohibited never-experience sentences + leader no-duplicate)"),
    ("A13", a13_coder_discipline, "coder source-exploration + RAG-exclusion shapes + tools_note no-knowledge marker"),
    ("A14", a14_leader_fast_path, "leader fast-path gate line in rule.md + workflow.md"),
    ("A15", a15_handover_shape, "HANDOVER-REPORT first line + six fields"),
    ("A16", a16_leader_adjudication, "leader ACCEPT (handover report) / REJECT (continue) adjudication"),
    ("A17", a17_dev_ordering, "developer explore→plan→verdict→dispatch ordering"),
    ("A18", a18_overrides, "override paths USER/ARI/LEADER + recommendation-not-hard-stop"),
    ("A19", a19_no_silent_downgrade, "no-silent-downgrade sentence + handover-verdict attribution"),
    ("A20", a20_interop_handoff_path, "HANDOFF-v2 shared-planning-dir path (3 consumers + developer)"),
    ("A21", a21_packs_registration, "PACKS one-line registration + tester registration contract"),
    ("A22", a22_prompt_protocol_lines, "developer planning-dir read + leader/developer/tester PACKS lines"),
    ("A23", a23_pok_audience, "POK DEFAULT_AUDIENCE_SETS includes sonic-leader/developer"),
    ("A24", a24_explore_retry_gate, "v1.3 C1 explore-retry gate = ONE logical call (developer rule+workflow, leader workflow, spec marker)"),
    ("A25", a25_review_verdict_vocabulary, "v1.3 C2 CLOSED verdict vocabulary + scope block + non-contract declaration + leader FAIL/WITHDRAWN/MALFORMED handling + spec §11.1 set row + closed-set guard"),
    ("A26", a26_maintenancer_invocation_contract, "v1.3 C3 maintenancer invocation contract (leader rule+workflow, incl. NOT-a-verdict-authority + never-FAIL-into-PASS, spec marker)"),
    ("A27", a27_re_verify_gate, "v1.3 C5 re-verify gate/sensitivity/receipt/leg + §7 receipt lines (leader rule+workflow, spec marker)"),
    ("A29", a29_swept_verdict_surfaces, "addendum A sweep: soul.md terminal-FAIL + one-fix/FRESH sentences; v1.1 + v1 SUPERSEDED pointer markers; superseded soul rule sentence absent"),
    ("A30", a30_twin_copies, "TWIN group: agent-definition contract applied to the four adaptive copies"),
)


# ---------------------------------------------------------------------------
# Self-test: in-memory GOOD fixture + one counter-mutation leg per assertion.
# ---------------------------------------------------------------------------

def _meta_text(meta: dict) -> str:
    return json.dumps(meta, indent=2, ensure_ascii=False) + "\n"


def _good_rule(agent: str) -> str:
    return (
        f"# {agent} rules\n\n"
        "1. One-shot mandate. Explore, code, self-test, report.\n"
    )


def _good_workflow(role: str, with_handoff: bool, with_module_report: bool = False) -> str:
    parts = [f"# {role} workflow\n\n", "## 1. Intake\n\nRead the commission.\n\n"]
    if with_handoff:
        parts.append(
            "## Handoff\n\n"
            f"{HANDOFF_PATH_PREFIX}   # repo-root-relative; the ABSOLUTE path is passed in every dispatch\n\n"
        )
        for header in HANDOFF_HEADERS:
            parts.append(f"{header}\n\nnone\n\n")
    if with_module_report:
        parts.append(
            "## Module report\n\n"
            "MODULE-REPORT: <module-slug>\n"
            "branch: <branch-name> @ <tip-sha>\n"
            "files: <exact paths touched, comma-separated>\n"
            "changed: <1-3 lines>\n"
            "self-test: <what ran>\n"
            "untested: <list, or none>\n"
            "risks: <list, or none>\n"
            "raises: <bash-raises, or none>\n"
            "complexity: <low | medium | high | extremely-high>\n\n"
        )
    return "".join(parts)


def _good_leader_rule() -> str:
    return (
        "# sonic-leader rules\n\n"
        f"`handover suggestion: <complexity> because <reasons>`\n\n"
        f"1. {LEADER_ACCEPT_SENTENCE} (developer's reasoning + my assessment + work state). "
        f"{LEADER_REJECT_SENTENCE} with a narrower split and recorded reasoning.\n\n"
        "2. Overrides: (a) USER OVERRIDE — proceed, original verdict visible; "
        "(b) ARI OVERRIDE — Ari proceeds over my recommendation; "
        "(c) LEADER OVERRIDE — my reject-and-continue stands. The handover is a "
        f"RECOMMENDATION, never a hard stop. {NO_DOWNGRADE_SENTENCE}: an override only "
        "fills `override:`.\n\n"
        f"{FAST_PATH_GATE_LINE}\n\n"
        f"{PACKS_REGISTRY} is the shared pack registry — gate-verifiable = registered.\n\n"
        f"3. {REVIEW_VOCAB_CLOSED}\n"
        f"   {LEADER_FAIL_HANDLING_LINE}\n"
        f"   {LEADER_WITHDRAWN_HANDLING_LINE}\n"
        f"   {LEADER_MALFORMED_VERDICT_LINE}\n\n"
        f"4. {MAINTENANCER_INVOCATION_CONTRACT}\n\n"
        f"5. {LEADER_KNOWLEDGE_WRITE_CONTRACT}\n\n"
        f"6. {RE_VERIFY_GATE}\n"
        f"   {RE_VERIFY_SENSITIVITY}\n"
        f"   {RE_VERIFY_RECEIPT}\n\n"
    )


def _good_leader_workflow() -> str:
    return (
        "# sonic-leader workflow\n\n"
        f"{FAST_PATH_GATE_LINE}\n\n"
        f"{EXPLORE_RETRY_GATE}\n\n"
        "## State machine (fixture)\n\n"
        "- **STANDARD:** `INTAKE → route: ... → (PASS) REPORT | "
        + LEADER_DIAGRAM_DISPOSITION_SEGMENTS[1] + " | "
        + LEADER_DIAGRAM_DISPOSITION_SEGMENTS[2] + " | "
        + LEADER_DIAGRAM_DISPOSITION_SEGMENTS[3] + "`\n"
        "- **FAST:** `INTAKE → route: ... → (PASS) REPORT | "
        + LEADER_DIAGRAM_DISPOSITION_SEGMENTS[1] + " | "
        + LEADER_DIAGRAM_DISPOSITION_SEGMENTS[2] + " | "
        + LEADER_DIAGRAM_DISPOSITION_SEGMENTS[3] + "`\n\n"
        # segment 0 ("(REVIEW: PASS) REPORT") must appear in both lines too
        "- **STANDARD:** `... (REVIEW: PASS) REPORT`\n"
        "- **FAST:** `... (REVIEW: PASS) REPORT`\n\n"
        "## Complexity handover\n\n"
        f"{LEADER_ACCEPT_SENTENCE}; {LEADER_REJECT_SENTENCE}.\n\n"
        "HANDOVER-REPORT: <task-slug>\n"
        "complexity: <high | extremely-high>   # original verdict, never softened\n"
        "reasons: <developer reasons>\n"
        "leader-assessment: <mine>\n"
        "work-state: <branch/worktree/sha>\n"
        "override: <none | user:... | ari:...>\n"
        "recommendation: reroute to the adaptive team (`adaptive-leader`)\n\n"
        f"{NO_DOWNGRADE_SENTENCE}. A proceed-under-override report carries "
        "`handover-verdict: <original complexity> — overridden by <user|ari>`.\n\n"
        f"{PACKS_REGISTRY} is the shared pack registry — gate-verifiable = registered.\n\n"
        "## Verdict handling — the review leg\n\n"
        f"{REVIEW_VOCAB_CLOSED}\n"
        f"{LEADER_FAIL_HANDLING_LINE}\n"
        f"{LEADER_WITHDRAWN_HANDLING_LINE}\n"
        f"{LEADER_MALFORMED_VERDICT_LINE}\n"
        f"{LEADER_REVIEW_LEG_OUTCOMES_LINE}\n\n"
        "## The re-verify leg\n\n"
        f"{RE_VERIFY_GATE}\n"
        f"{RE_VERIFY_SENSITIVITY}\n"
        f"{RE_VERIFY_RECEIPT}\n"
        f"{RE_VERIFY_LEG_LINE}\n\n"
        "## Final report\n\n"
        f"{RE_DISPATCH_RECEIPT_LINE}\n"
        f"{RE_VERIFY_RECEIPT_LINE}\n\n"
        f"{MAINTENANCER_INVOCATION_CONTRACT}\n\n"
        f"{LEADER_KNOWLEDGE_WRITE_CONTRACT}\n\n"
        + _good_workflow("sonic-leader", with_handoff=False)
    )


def _good_dev_rule() -> str:
    return (
        "# Sonic Developer Rules\n\n"
        f"{EXPLORE_RETRY_GATE}\n\n"
        f"{DEV_KNOWLEDGE_WRITE_CONTRACT}\n\n"
        "## Complexity assessment\n\n"
        f"Assess {COMPLEXITY_BANDS}. {DEV_PAUSE_SENTENCE}, do NOT do half-work. "
        f"Report: {DEV_HANDOVER_LINE}. {DEV_ORDER_SENTENCE}.\n\n"
        "## Shared surfaces\n\n"
        f"Read relevant {PLANNING_DIR_READ_TOKEN} entries regardless of authoring team. "
        f"{PACKS_REGISTRY} is the shared pack registry — gate-verifiable = registered.\n\n"
    )


def _good_dev_workflow() -> str:
    return (
        "# Sonic Developer Workflow\n\n"
        f"{EXPLORE_RETRY_GATE}\n\n"
        f"{DEV_KNOWLEDGE_WRITE_CONTRACT}\n\n"
        "## Complexity verdict\n\n"
        f"Assess {COMPLEXITY_BANDS}. {DEV_PAUSE_SENTENCE} and report "
        f"{DEV_HANDOVER_LINE}. {DEV_ORDER_SENTENCE}.\n\n"
        f"Handoff lives at {PLANNING_HANDOFF_DIR_TOKEN}.\n\n"
        + _good_workflow("sonic-developer", with_handoff=True)
    )


def _good_reviewer_rule() -> str:
    return (
        "# Sonic Reviewer Rules\n\n"
        f"{REVIEW_VOCAB_CLOSED}\n\n"
        f"{REVIEW_SCOPE_BLOCK}\n\n"
        f"{REVIEW_NONCONTRACT_DECLARATION}\n\n"
        "REVIEW: PASS — the reviewed surface verified, nothing blocking.\n"
    )


def _good_reviewer_workflow() -> str:
    return (
        "# Sonic Reviewer Workflow\n\n"
        f"{REVIEW_VOCAB_CLOSED}\n\n"
        f"{REVIEW_SCOPE_BLOCK}\n\n"
        f"{REVIEW_NONCONTRACT_DECLARATION}\n\n"
        + _good_workflow("sonic-reviewer", with_handoff=True)
    )


def _good_spec_text() -> str:
    return (
        "# Phase 1 Implementation Spec (fixture)\n\n"
        "## AMENDMENT 2026-12-05 — sonic contract revision v1.3 (C1–C5)\n\n"
        "- **C1 — EXPLORE-RETRY GATE:** a retry after a timeout counts as ONE logical call.\n"
        "- **C2 — REVIEW VERDICT SET (v1.3):** the reviewer verdict vocabulary becomes a "
        "CLOSED four-token set.\n"
        "- **C3 — MAINTENANCER INVOCATION CONTRACT:** WHEN / WHAT / NOT.\n"
        "- **C4 — KNOWLEDGE-WRITE CONTRACT:** the developer MAY write ONE bounded "
        "`experience()`.\n"
        "- **C5 — RE-VERIFY GATE:** max-1 is a RE-DISPATCH cap, not a re-verify cap.\n\n"
        "### 11.1 v1.3 supersession rows (C1–C5)\n\n"
        f"| superseded wording | {SPEC_SET_MEMBERSHIP_ROW} |\n\n"
        f"> {SPEC_V11_SUPERSEDED_MARKER} `REVIEW: PASS`, `REVIEW: NEEDS-REVISION`, "
        "`REVIEW: FAIL` (terminal, no re-dispatch), `REVIEW: WITHDRAWN` (void the "
        "leg, one re-run with fresh instances). The §6 sentence above stands as "
        "the v1.1 record.\n\n"
    )


def _good_leader_soul() -> str:
    return (
        "# sonic-leader soul (fixture)\n\n"
        "5. **One re-dispatch, then the truth.** Three paths, no conflation.\n"
        f"{SOUL_TERMINAL_FAIL_SENTENCE} And the re-verify leg is FRESH: "
        f"{SOUL_ONE_FIX_FRESH_SENTENCE} — never the same reviewer instance "
        "re-messaged or revived.\n"
    )


def _good_spec_v1_text() -> str:
    return (
        "# Phase 1 Implementation Spec — v1 (fixture; the v1 historical record)\n\n"
        f"> {SPEC_V1_SUPERSEDED_MARKER} `REVIEW: FAIL` is TERMINAL (no "
        "re-dispatch); a re-verify leg uses a FRESH reviewer instance AND a "
        "FRESH tester instance on the new tip.\n\n"
    )


def _good_tester_rule() -> str:
    return (
        "# Sonic Tester Rules\n\n"
        "## Standard test tree + ONE line\n\n"
        "Write packs into the standard test tree and register each with one line in "
        f"{PACKS_REGISTRY} (tagged sonic) — {PACKS_GATE_TOKEN}.\n\n"
    )


def build_good_fixture(extra_rows: int = 0) -> Fixture:
    metas = {
        "sonic-leader": {
            "id": "sonic-leader", "name": "Sonic Leader", "version": "1.1.1",
            "llm_model": "agentic", "innate_skills": ["todo"],
            "skill_injection": False, "default_queue": "system_parallel_queue",
            "tools": {"allow": list(FROZEN_TOOLS["sonic-leader"]["allow"]),
                      "deny": list(FROZEN_TOOLS["sonic-leader"]["deny"])},
            "team_members": list(FROZEN_TEAMS["sonic-leader"]),
        },
        "sonic-developer": {
            "id": "sonic-developer", "name": "Sonic Developer", "version": "1.0.2",
            "llm_model": "agentic", "innate_skills": ["todo"],
            "skill_injection": False, "recursion_limit_multiplier": 7,
            "default_queue": "system_parallel_queue",
            "tools": {"allow": list(FROZEN_TOOLS["sonic-developer"]["allow"]),
                      "deny": list(FROZEN_TOOLS["sonic-developer"]["deny"])},
            "team_members": list(FROZEN_TEAMS["sonic-developer"]),
        },
        "sonic-coder": {
            "id": "sonic-coder", "name": "Sonic Coder", "version": "1.1.1",
            "llm_model": "coding", "innate_skills": ["todo"],
            "skill_injection": False, "recursion_limit_multiplier": 7,
            "tools": {"allow": list(FROZEN_TOOLS["sonic-coder"]["allow"]),
                      "deny": list(FROZEN_TOOLS["sonic-coder"]["deny"])},
            "team_members": [],
        },
        "sonic-reviewer": {
            "id": "sonic-reviewer", "name": "Sonic Reviewer", "version": "1.1.1",
            "llm_model": "agentic", "innate_skills": [], "skill_injection": False,
            "tools": {"allow": list(FROZEN_TOOLS["sonic-reviewer"]["allow"]),
                      "deny": list(FROZEN_TOOLS["sonic-reviewer"]["deny"])},
            "team_members": [],
        },
        "sonic-tester": {
            "id": "sonic-tester", "name": "Sonic Tester", "version": "1.1.0",
            "llm_model": "coding", "innate_skills": [], "skill_injection": False,
            "tools": {"allow": list(FROZEN_TOOLS["sonic-tester"]["allow"]),
                      "deny": list(FROZEN_TOOLS["sonic-tester"]["deny"])},
            "team_members": [],
        },
    }
    texts = {
        LEADER_WORKFLOW: _good_leader_workflow(),
        LEADER_RULE: _good_leader_rule(),
        DEV_WORKFLOW: _good_dev_workflow(),
        DEV_RULE: _good_dev_rule(),
        DEV_TOOLS_NOTE: (
            "# Sonic Developer Tools\n\n"
            f"- `knowledge` — ONE explore at plan-open plus the write below.\n\n"
            f"{DEV_KNOWLEDGE_WRITE_CONTRACT}\n"
        ),
        "agents/sonic-coder/workflow.md": (
            "# Sonic Coder Workflow\n\n"
            f"{CODER_SOURCE_EXPLORE_SENTENCE}\n\n"
            f"{CODER_RAG_EXCLUSION_SENTENCE}\n\n"
            + _good_workflow("sonic-coder", with_handoff=False, with_module_report=True)
        ),
        "agents/sonic-coder/rule.md": (
            "# Sonic Coder Rules\n\n"
            f"{CODER_SOURCE_EXPLORE_SENTENCE}\n\n"
            f"{CODER_RAG_EXCLUSION_SENTENCE}\n\n"
            + _good_rule("sonic-coder")
        ),
        "agents/sonic-coder/tools_note.md": (
            "# Sonic Coder Tools\n\n"
            f"- {CODER_NO_KNOWLEDGE_MARKER} — you make NO RAG/knowledge call.\n"
        ),
        "agents/sonic-reviewer/workflow.md": _good_reviewer_workflow(),
        REVIEWER_RULE: _good_reviewer_rule(),
        SPEC_FILE: _good_spec_text(),
        LEADER_SOUL: _good_leader_soul(),
        SPEC_V1_FILE: _good_spec_v1_text(),
        TESTER_WORKFLOW: (
            _good_workflow("sonic-tester", with_handoff=True)
            + f"\nWrite packs into the standard test tree; register in {PACKS_REGISTRY} — "
            f"{PACKS_GATE_TOKEN}.\n"
        ),
        TESTER_RULE: _good_tester_rule(),
        PACKS_REGISTRY: (
            "# PACKS registry (fixture)\n\n"
            f"| `{PACKS_PACK_ID}` | wrapper | sonic team defs | 2026-11-14 | PASS |\n"
        ),
        ARI_RULE: (
            "### CRITICAL: TASK TRIAGE\n\n"
            "- \"Help me set up project X\" — could be quick or huge; **ask** if unclear\n\n"
            f"{ARI_HEADING}\n\n"
            "Routing is by COMPLEXITY, not paths. Most project work defaults to the\n"
            "sonic team (`sonic-leader`). Big/complicated project work routes to the\n"
            "adaptive team (`adaptive-leader`). The expert team (`leader`) is\n"
            "Expert (manual-only) — invoked only when the Emperor explicitly names it.\n"
            "handover re-routes to the adaptive team; I never silently downgrade a recorded complexity verdict.\n\n"
            "---\n\n"
            "### Always Watch Jobs You Create\n\n"
            "Note: the PM interface is currently backed by Plane — an implementation\n"
            "detail that may change.\n"
        ),
        "agents/ari/workflow.md": "# ari workflow\n",
        "agents/ari/soul.md": "# ari soul\n",
    }
    fixture = Fixture(
        metas={a: _meta_text(m) for a, m in metas.items()},
        texts=texts,
        baseline={},
        seal={},
        agents_changed=[ARI_RULE, BASELINE_FILE] + list(SONIC_BASELINE_PATHS),
        tool_required_agents=dict(_TOOL_REQUIRED_AGENTS_FROZEN),
        allowed_models_default=["agentic", "coding", "vision", "img-gen", "decision"],
        pok_audience={k: set(v) for k, v in EXPECTED_POK_AUDIENCE.items()},
    )
    # Fill the remaining sonic artifact texts (baseline hashing needs all 20).
    for rel in SONIC_BASELINE_PATHS:
        if rel not in fixture.texts:
            fixture.texts[rel] = f"# {rel} (fixture)\n\nfixture body.\n"
    # Seal: TWO SEPARATE constructions over the fixture's own shape (the
    # baseline filler count) — a synthetic PARTITION (set of paths) and a
    # synthetic SEAL TABLE (dict path->digest). Neither is sized by a
    # literal count, and the seal table is NOT a copy of the partition
    # object. A8 then compares set(fx.seal) against fx.partition.
    filler_count = len(SONIC_BASELINE_PATHS)
    synthetic_partition = {ARI_RULE}
    for i in range(filler_count):
        synthetic_partition.add(f"agents/filler-{i}/rule.md")
    synthetic_seal = {}
    for i in range(filler_count):
        synthetic_seal[f"agents/filler-{i}/rule.md"] = f"{i:064x}"
    synthetic_seal[ARI_RULE] = fixture.sha(ARI_RULE)
    fixture.partition = synthetic_partition
    fixture.seal = synthetic_seal
    # Baseline: the fixture's OWN synthetic roster — the 20 sonic rows (with
    # bytes matching this fixture) + ari/rule.md + ONE filler per sonic
    # baseline path.  The filler COUNT is DERIVED from the fixture's own
    # shape (never a hand-written literal, never the real roster's count):
    # this fixture's baseline row count is a property of THIS fixture.
    filler_count = len(SONIC_BASELINE_PATHS)
    roster = {}
    for rel in SONIC_BASELINE_PATHS:
        roster[rel] = fixture.sha(rel)
    roster[ARI_RULE] = fixture.sha(ARI_RULE)
    for i in range(filler_count):
        roster[f"agents/filler-{i}/rule.md"] = f"{i:064x}"
    # Growable synthetic corpus: extra roster rows added to BOTH sides so the
    # path-set property stays GREEN on the grown corpus.
    for i in range(extra_rows):
        roster[f"agents/_grown-{i}/rule.md"] = f"{1000 + i:064x}"
    # The baseline rows and the DERIVED side carry the SAME roster in the
    # SAME (sorted) order — A8 compares the two PATH SETS.
    ordered_roster = sorted(roster)
    fixture.baseline = {rel: roster[rel] for rel in ordered_roster}
    fixture.derived_paths = tuple(ordered_roster)
    fixture.baseline_text = "".join(
        f"{roster[rel]}  {rel}\n" for rel in ordered_roster
    )
    # Synthetic TWIN copies for the self-test good fixture.
    for agent in TWIN_AGENTS:
        fixture.metas[agent] = _meta_text({
            "id": agent, "name": agent, "version": "1.0.0",
            "llm_model": "agentic", "innate_skills": [], "skill_injection": False,
            "tools": {"allow": ["pok", "nest-report"], "deny": []},
            "team_members": [],
        })
        fixture.texts[f"agents/{agent}/rule.md"] = "# rule\n\n" + TWIN_DUTY_BLOCK
    return fixture


def _mutate_meta(fixture: Fixture, agent: str, mutate) -> None:
    meta = json.loads(fixture.metas[agent])
    mutate(meta)
    fixture.metas[agent] = _meta_text(meta)


def _mutation_legs():
    """(leg_id, mutator) — one leg per counter-mutation, minimum.  Every
    assertion is reddened by AT LEAST one leg (POK mutation-01)."""

    def a1_drop_id(fixture):
        _mutate_meta(fixture, "sonic-leader", lambda m: m.pop("id"))

    def a1_trailing_comma(fixture):
        fixture.metas["sonic-leader"] = fixture.metas["sonic-leader"].replace(
            "}", ",}", 1)

    def a2_leader_add_planner(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["team_members"].append("sonic-planner"))

    def a2_leader_drop_maintenancer(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["team_members"].remove("maintenancer"))

    def a2_leader_drop_ba(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["team_members"].remove("ba"))

    def a2_leader_drop_futurer(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["team_members"].remove("futurer"))

    def a2_coder_add_worker(fixture):
        _mutate_meta(fixture, "sonic-coder",
                     lambda m: m.__setitem__("team_members", ["worker"]))

    def a2_developer_add_reviewer(fixture):
        _mutate_meta(fixture, "sonic-developer",
                     lambda m: m["team_members"].append("sonic-reviewer"))

    def a3_leader_drop_knowledge(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["tools"]["allow"].remove("knowledge"))

    def a3_coder_add_knowledge(fixture):
        _mutate_meta(fixture, "sonic-coder",
                     lambda m: m["tools"]["allow"].insert(-2, "knowledge"))

    def a3_developer_drop_knowledge(fixture):
        _mutate_meta(fixture, "sonic-developer",
                     lambda m: m["tools"]["allow"].remove("knowledge"))

    def a3_developer_deny_drop_editfile(fixture):
        _mutate_meta(fixture, "sonic-developer",
                     lambda m: m["tools"]["deny"].remove("edit_file"))

    def a3_reviewer_add_knowledge(fixture):
        _mutate_meta(fixture, "sonic-reviewer",
                     lambda m: m["tools"]["allow"].append("knowledge"))

    def a3_effective_drop_required_row(fixture):
        fixture.tool_required_agents.pop("knowledge")

    def a3_reviewer_drop_bash(fixture):
        _mutate_meta(fixture, "sonic-reviewer",
                     lambda m: m["tools"]["allow"].remove("bash"))

    def a3_reviewer_deny_drop_editfile(fixture):
        _mutate_meta(fixture, "sonic-reviewer",
                     lambda m: m["tools"]["deny"].remove("edit_file"))

    def a3_leader_drop_giter(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["team_members"].remove("giter"))

    def a3_leader_drop_devops(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["team_members"].remove("devops"))

    def a3_leader_drop_maintenancer(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["team_members"].remove("maintenancer"))

    def a3_leader_drop_ba(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["team_members"].remove("ba"))

    def a3_leader_drop_futurer(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["team_members"].remove("futurer"))

    def a3_developer_drop_giter(fixture):
        _mutate_meta(fixture, "sonic-developer",
                     lambda m: m["team_members"].remove("giter"))

    def a3_leader_drop_image(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["tools"]["allow"].remove("image"))

    def a3_developer_drop_image(fixture):
        _mutate_meta(fixture, "sonic-developer",
                     lambda m: m["tools"]["allow"].remove("image"))

    def a3_coder_drop_image(fixture):
        _mutate_meta(fixture, "sonic-coder",
                     lambda m: m["tools"]["allow"].remove("image"))

    def a3_reviewer_drop_image(fixture):
        _mutate_meta(fixture, "sonic-reviewer",
                     lambda m: m["tools"]["allow"].remove("image"))

    def a3_leader_deny_drop_image_save(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["tools"]["deny"].remove("image_save"))

    def a3_leader_deny_readd_editfile(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["tools"]["deny"].append("edit_file"))

    def a3_developer_deny_drop_image_save(fixture):
        _mutate_meta(fixture, "sonic-developer",
                     lambda m: m["tools"]["deny"].remove("image_save"))

    def a3_coder_deny_drop_image_save(fixture):
        _mutate_meta(fixture, "sonic-coder",
                     lambda m: m["tools"]["deny"].remove("image_save"))

    def a3_reviewer_deny_drop_image_save(fixture):
        _mutate_meta(fixture, "sonic-reviewer",
                     lambda m: m["tools"]["deny"].remove("image_save"))

    def a3_tester_add_image(fixture):
        _mutate_meta(fixture, "sonic-tester",
                     lambda m: m["tools"]["allow"].append("image"))

    def a3_effective_drop_image_row(fixture):
        fixture.tool_required_agents.pop("image")

    def a3_leader_add_design(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m["tools"]["allow"].append("design"))

    def a4_developer_model_coding(fixture):
        _mutate_meta(fixture, "sonic-developer",
                     lambda m: m.__setitem__("llm_model", "coding"))

    def a4_coder_model_agentic(fixture):
        _mutate_meta(fixture, "sonic-coder",
                     lambda m: m.__setitem__("llm_model", "agentic"))

    def a4_reviewer_model_coding(fixture):
        _mutate_meta(fixture, "sonic-reviewer",
                     lambda m: m.__setitem__("llm_model", "coding"))

    def a4_tester_model_agentic(fixture):
        _mutate_meta(fixture, "sonic-tester",
                     lambda m: m.__setitem__("llm_model", "agentic"))

    def a5_coder_drop_multiplier(fixture):
        _mutate_meta(fixture, "sonic-coder",
                     lambda m: m.pop("recursion_limit_multiplier"))

    def a5_developer_drop_multiplier(fixture):
        _mutate_meta(fixture, "sonic-developer",
                     lambda m: m.pop("recursion_limit_multiplier"))

    def a5_leader_add_multiplier(fixture):
        _mutate_meta(fixture, "sonic-leader",
                     lambda m: m.__setitem__("recursion_limit_multiplier", 7))

    def a5_reviewer_add_multiplier(fixture):
        _mutate_meta(fixture, "sonic-reviewer",
                     lambda m: m.__setitem__("recursion_limit_multiplier", 7))

    def a5_tester_add_multiplier(fixture):
        _mutate_meta(fixture, "sonic-tester",
                     lambda m: m.__setitem__("recursion_limit_multiplier", 7))

    def a6_developer_drop_header(fixture):
        fixture.texts[DEV_WORKFLOW] = fixture.texts[DEV_WORKFLOW].replace(
            "## What is UNTESTED\n\nnone\n\n", "", 1)

    def a6_tester_handoff_literal(fixture):
        fixture.texts[TESTER_WORKFLOW] = fixture.texts[TESTER_WORKFLOW].replace(
            HANDOFF_PATH_PREFIX, "HANDOFF_PATH = handoff.md", 1)

    def a6_coder_module_report_drop(fixture):
        fixture.texts["agents/sonic-coder/workflow.md"] = fixture.texts[
            "agents/sonic-coder/workflow.md"].replace(
            "MODULE-REPORT: <module-slug>\n", "", 1)

    def a8_ari_plane_append(fixture):
        fixture.texts[ARI_RULE] += "\n<!-- Plane -->\n"

    def a8_seal_revert(fixture):
        fixture.seal[ARI_RULE] = "fc0a7542157d79d16011a48d7e79d31d33fe1376ca5fc5c694d47e670bcfdf10"

    def a8_baseline_delete_row(fixture):
        # A dropped baseline row now trips the DERIVED path-set property's
        # MISSING leg (in the tree, not stamped) — NOT a row count.
        lines = fixture.baseline_text.splitlines()
        if lines:
            fixture.baseline_text = "\n".join(lines[1:]) + ("\n" if len(lines) > 1 else "")

    def a8_baseline_derived_drop_row(fixture):
        # Drop a row from the fixture's DERIVED side: the baseline then
        # carries a path the derived set lacks => the EXTRA leg.  The
        # counterpart of a8_baseline_delete_row (MISSING) — both directions
        # of the property are mutation-proven.
        fixture.derived_paths = tuple(
            p for p in fixture.derived_paths if p != SONIC_BASELINE_PATHS[0]
        )

    def a8_seal_drop_row(fixture):
        # Drop one row from the fixture's seal => seal-count leg RED.
        if fixture.seal:
            fixture.seal.pop(next(iter(fixture.seal)))

    def a8_seal_add_stray(fixture):
        # Add a stray row to the fixture's seal => seal-count leg RED.
        fixture.seal["agents/_stray/rule.md"] = "0" * 64

    def a8_baseline_malformed(fixture):
        # A malformed baseline line => MALFORMED leg RED.
        fixture.baseline_text = fixture.baseline_text + "this is not a valid baseline line\n"

    def a8_baseline_misordered(fixture):
        # Reordered baseline rows => ORDER (misordered) leg RED.
        lines = fixture.baseline_text.splitlines()
        if len(lines) >= 2:
            fixture.baseline_text = "\n".join([lines[-1]] + lines[:-1]) + "\n"

    def a9_extra_steady_path(fixture):
        fixture.agents_changed = fixture.agents_changed + ["agents/leader/rule.md"]

    def a10_pause_corrupt(fixture):
        fixture.texts[DEV_RULE] = fixture.texts[DEV_RULE].replace(
            DEV_PAUSE_SENTENCE, "assess the complexity but proceed regardless", 1)

    def a10_handover_line_corrupt(fixture):
        fixture.texts[DEV_WORKFLOW] = fixture.texts[DEV_WORKFLOW].replace(
            DEV_HANDOVER_LINE, "report the complexity", 1)

    def a11_heading_rename(fixture):
        fixture.texts[ARI_RULE] = fixture.texts[ARI_RULE].replace(
            ARI_HEADING, "### Sonic Lane (Opt-In)", 1)

    def a11_anchor_drop(fixture):
        fixture.texts[ARI_RULE] = fixture.texts[ARI_RULE].replace(
            "never silently downgrade a recorded complexity verdict",
            "never overrule", 1)

    def a11_anchor_drop_manual_only(fixture):
        # 2026-12-26 (commission C1.2): the re-pinned region-resident
        # manual-only anchor must still DISCRIMINATE — replacing the
        # expert-team row's literal must red A11.
        fixture.texts[ARI_RULE] = fixture.texts[ARI_RULE].replace(
            "Expert (manual-only)",
            "Expert (manual-invoked)", 1)

    def a11_note_plane_inject(fixture):
        fixture.texts[ARI_RULE] = fixture.texts[ARI_RULE].replace(
            ARI_HEADING, f"{ARI_HEADING}\n\nrouted through the Plane board.", 1)

    def _drop(fixture, rel, needle):
        text = fixture.texts[rel]
        assert needle in text, f"fixture drift: {rel} lost {needle[:40]!r}..."
        fixture.texts[rel] = text.replace(needle, "", 1)

    def _substitute(fixture, rel, needle, replacement):
        text = fixture.texts[rel]
        assert needle in text, f"fixture drift: {rel} lost {needle[:40]!r}..."
        fixture.texts[rel] = text.replace(needle, replacement, 1)

    # --- A12 (v1.3 C4) — the grant-reversal, pinned in BOTH directions ---
    def a12_drop_grant_rule_md(fixture):
        _drop(fixture, DEV_RULE, DEV_KNOWLEDGE_WRITE_CONTRACT)

    def a12_drop_grant_workflow_md(fixture):
        _drop(fixture, DEV_WORKFLOW, DEV_KNOWLEDGE_WRITE_CONTRACT)

    def a12_drop_grant_tools_note(fixture):
        _drop(fixture, DEV_TOOLS_NOTE, DEV_KNOWLEDGE_WRITE_CONTRACT)

    def a12_reinstate_never_experience(fixture):
        fixture.texts[DEV_RULE] += f"\n{DEV_RULE_NEVER_EXPERIENCE}\n"

    def a12_drop_leader_no_duplicate(fixture):
        _drop(fixture, LEADER_RULE, LEADER_KNOWLEDGE_WRITE_CONTRACT)

    # --- A24 (v1.3 C1) ---
    def a24_drop_retry_rule_md(fixture):
        _drop(fixture, DEV_RULE, EXPLORE_RETRY_GATE)

    def a24_drop_retry_workflow_md(fixture):
        _drop(fixture, DEV_WORKFLOW, EXPLORE_RETRY_GATE)

    def a24_drop_retry_leader_workflow(fixture):
        _drop(fixture, LEADER_WORKFLOW, EXPLORE_RETRY_GATE)

    def a24_corrupt_retry_budget_refill(fixture):
        _substitute(fixture, DEV_RULE, EXPLORE_RETRY_GATE, EXPLORE_RETRY_CORRUPTION)

    # --- A25 (v1.3 C2) ---
    def a25_drop_vocab_reviewer_rule(fixture):
        _drop(fixture, REVIEWER_RULE, REVIEW_VOCAB_CLOSED)

    def a25_drop_vocab_reviewer_workflow(fixture):
        _drop(fixture, REVIEWER_WORKFLOW, REVIEW_VOCAB_CLOSED)

    def a25_drop_vocab_leader_rule(fixture):
        _drop(fixture, LEADER_RULE, REVIEW_VOCAB_CLOSED)

    def a25_drop_vocab_leader_workflow(fixture):
        _drop(fixture, LEADER_WORKFLOW, REVIEW_VOCAB_CLOSED)

    def a25_drop_scope_block(fixture):
        _drop(fixture, REVIEWER_RULE, REVIEW_SCOPE_BLOCK)

    def a25_drop_noncontract_declaration(fixture):
        _drop(fixture, REVIEWER_RULE, REVIEW_NONCONTRACT_DECLARATION)

    def a25_drop_malformed_handling(fixture):
        _drop(fixture, LEADER_RULE, LEADER_MALFORMED_VERDICT_LINE)

    def a25_drop_fail_handling(fixture):
        _drop(fixture, LEADER_RULE, LEADER_FAIL_HANDLING_LINE)

    def a25_drop_withdrawn_handling(fixture):
        _drop(fixture, LEADER_WORKFLOW, LEADER_WITHDRAWN_HANDLING_LINE)

    def a25_mint_new_token(fixture):
        fixture.texts[REVIEWER_WORKFLOW] += (
            "\nREVIEW: GOOD — the fix is obviously fine, ship it.\n")

    def a25_restore_old_diagram(fixture):
        fixture.texts[LEADER_WORKFLOW] += (
            "\n- **STANDARD:** `DISPATCH sonic-developer → END TURN → "
            "developer reports (modules merged OR handover suggestion) → "
            "(handover: ADJUDICATE per section 2) | (merged: VERIFY HANDOFF-v2 "
            "→ ONE-WAVE review+test (base..merged) → END TURN → (PASS) REPORT "
            "| (NEEDS-REVISION/FAIL) one re-dispatch to the developer → "
            "re-verify once → REPORT)`\n")

    def a25_drop_spec_set_row(fixture):
        _drop(fixture, SPEC_FILE, SPEC_SET_MEMBERSHIP_ROW)

    # --- A26 (v1.3 C3) ---
    def a26_drop_invocation_contract(fixture):
        _drop(fixture, LEADER_RULE, MAINTENANCER_INVOCATION_CONTRACT)

    def a26_drop_not_a_verdict_authority(fixture):
        _substitute(fixture, LEADER_RULE,
                    "the maintenancer is NOT a verdict authority",
                    "the maintenancer is a verdict authority of last resort")

    def a26_drop_fail_conversion_clause(fixture):
        _substitute(fixture, LEADER_RULE,
                    "and it never converts a FAIL into a PASS",
                    "and it may convert a FAIL into a PASS once the repair lands")

    # --- A27 (v1.3 C5) ---
    def a27_drop_re_verify_gate(fixture):
        _drop(fixture, LEADER_RULE, RE_VERIFY_GATE)

    def a27_allow_reviewer_reuse(fixture):
        _substitute(fixture, LEADER_RULE,
                    "reviewer reuse is forbidden (a fresh instance, never the "
                    "same reviewer re-messaged or revived)",
                    "reviewer reuse is allowed when the original reviewer "
                    "still holds the review context")

    def a27_drop_receipt_identity(fixture):
        _drop(fixture, LEADER_WORKFLOW, RE_VERIFY_RECEIPT)

    def a27_drop_sensitivity_clause(fixture):
        _substitute(fixture, LEADER_WORKFLOW, RE_VERIFY_SENSITIVITY,
                    "RE-VERIFY SENSITIVITY: the tester leg may reuse a "
                    "previously green leg as its evidence.")

    def a27_drop_no_redispatch_statement(fixture):
        _drop(fixture, LEADER_WORKFLOW, RE_DISPATCH_RECEIPT_LINE)

    # --- A29 (addendum A sweep, r3) ---
    def a29_restore_soul_old_rule(fixture):
        fixture.texts[LEADER_SOUL] += f"\n{SOUL_SUPERSEDED_RULE}.\n"

    def a29_drop_v11_marker(fixture):
        _drop(fixture, SPEC_FILE, SPEC_V11_SUPERSEDED_MARKER)

    def a29_drop_v1_marker(fixture):
        _drop(fixture, SPEC_V1_FILE, SPEC_V1_SUPERSEDED_MARKER)

    def a29_restore_old_v1_diagram(fixture):
        # The superseded disposition string REMAINS in the REAL v1 spec
        # (line 274 — the amend-forward v1 record), so a bare absence guard
        # would be permanently RED.  The prescription is neutralised by the
        # SUPERSEDED pointer marker instead; this leg restores the old
        # disposition string IN PLACE OF the pointer — the unmarked
        # prescription drift — and REDs through the marker requirement.
        _substitute(fixture, SPEC_V1_FILE, SPEC_V1_SUPERSEDED_MARKER,
                    SPEC_V1_SUPERSEDED_DIAGRAM)

    def a13_workflow_drop_s1(fixture):
        fixture.texts["agents/sonic-coder/workflow.md"] = fixture.texts[
            "agents/sonic-coder/workflow.md"].replace(
            CODER_SOURCE_EXPLORE_SENTENCE,
            "Source exploration is optional if the brief is detailed enough.", 1)

    def a13_rule_drop_s2(fixture):
        fixture.texts["agents/sonic-coder/rule.md"] = fixture.texts[
            "agents/sonic-coder/rule.md"].replace(
            CODER_RAG_EXCLUSION_SENTENCE,
            "One bounded explore() at open is allowed when the brief is thin.", 1)

    def a13_toolsnote_drop_marker(fixture):
        fixture.texts[CODER_TOOLS_NOTE] = fixture.texts[CODER_TOOLS_NOTE].replace(
            CODER_NO_KNOWLEDGE_MARKER + " — you make NO RAG/knowledge call.",
            "Knowledge access follows the team default.", 1)

    def a13_toolsnote_add_knowledge_row(fixture):
        fixture.texts[CODER_TOOLS_NOTE] += (
            "- `knowledge` — read-once: exactly ONE bounded explore() at open.\n")

    def a14_leader_gate_corrupt(fixture):
        fixture.texts[LEADER_WORKFLOW] = fixture.texts[LEADER_WORKFLOW].replace(
            FAST_PATH_GATE_LINE,
            "FAST-PATH GATE: small work may skip the developer layer.", 1)

    def a15_field_drop(fixture):
        fixture.texts[LEADER_WORKFLOW] = fixture.texts[LEADER_WORKFLOW].replace(
            "leader-assessment: <mine>\n", "", 1)

    def a16_accept_corrupt(fixture):
        fixture.texts[LEADER_RULE] = fixture.texts[LEADER_RULE].replace(
            LEADER_ACCEPT_SENTENCE, "ACCEPT → I quietly absorb the work", 1)

    def a17_ordering_corrupt(fixture):
        fixture.texts[DEV_RULE] = fixture.texts[DEV_RULE].replace(
            DEV_ORDER_SENTENCE, "dispatch first, then think about complexity", 1)

    def a18_override_corrupt(fixture):
        fixture.texts[LEADER_RULE] = fixture.texts[LEADER_RULE].replace(
            "USER OVERRIDE", "soft hint", 1)

    def a19_downgrade_corrupt(fixture):
        fixture.texts[LEADER_WORKFLOW] = fixture.texts[LEADER_WORKFLOW].replace(
            NO_DOWNGRADE_SENTENCE, "an override may quietly lower the verdict", 1)

    def a20_handoff_path_corrupt(fixture):
        fixture.texts[DEV_WORKFLOW] = fixture.texts[DEV_WORKFLOW].replace(
            PLANNING_HANDOFF_DIR_TOKEN, "HANDOFF.md")

    def a21_packs_row_drop(fixture):
        fixture.texts[PACKS_REGISTRY] = fixture.texts[PACKS_REGISTRY].replace(
            PACKS_PACK_ID, "some_other_pack", 1)

    def a22_protocol_line_drop(fixture):
        fixture.texts[LEADER_RULE] = fixture.texts[LEADER_RULE].replace(
            PACKS_REGISTRY, "a pack list", 1)

    def a23_audience_drop(fixture):
        fixture.pok_audience["operation"].discard("sonic-developer")

    def a30_twin_drop_pok(fixture):
        _mutate_meta(fixture, "adaptive-developer",
                     lambda m: m["tools"]["allow"].remove("pok"))

    def a30_twin_corrupt_duty_block(fixture):
        fixture.texts["agents/adaptive-developer/rule.md"] = (
            fixture.texts["agents/adaptive-developer/rule.md"]
            + "\nextra trailing text\n")

    return [
        ("A1-drop-id", a1_drop_id),
        ("A1-trailing-comma", a1_trailing_comma),
        ("A2-leader-add-planner", a2_leader_add_planner),
        ("A2-leader-drop-maintenancer", a2_leader_drop_maintenancer),
        ("A2-leader-drop-ba", a2_leader_drop_ba),
        ("A2-leader-drop-futurer", a2_leader_drop_futurer),
        ("A2-coder-add-worker", a2_coder_add_worker),
        ("A2-developer-add-reviewer", a2_developer_add_reviewer),
        ("A3-leader-drop-knowledge", a3_leader_drop_knowledge),
        ("A3-coder-add-knowledge", a3_coder_add_knowledge),
        ("A3-developer-drop-knowledge", a3_developer_drop_knowledge),
        ("A3-developer-deny-drop-editfile", a3_developer_deny_drop_editfile),
        ("A3-reviewer-add-knowledge", a3_reviewer_add_knowledge),
        ("A3-effective-drop-required-row", a3_effective_drop_required_row),
        ("A3-reviewer-drop-bash", a3_reviewer_drop_bash),
        ("A3-reviewer-deny-drop-editfile", a3_reviewer_deny_drop_editfile),
        ("A3-leader-drop-giter", a3_leader_drop_giter),
        ("A3-leader-drop-devops", a3_leader_drop_devops),
        ("A3-leader-drop-maintenancer", a3_leader_drop_maintenancer),
        ("A3-leader-drop-ba", a3_leader_drop_ba),
        ("A3-leader-drop-futurer", a3_leader_drop_futurer),
        ("A3-developer-drop-giter", a3_developer_drop_giter),
        ("A3-leader-drop-image", a3_leader_drop_image),
        ("A3-developer-drop-image", a3_developer_drop_image),
        ("A3-coder-drop-image", a3_coder_drop_image),
        ("A3-reviewer-drop-image", a3_reviewer_drop_image),
        ("A3-leader-deny-drop-image_save", a3_leader_deny_drop_image_save),
        ("A3-leader-deny-readd-editfile", a3_leader_deny_readd_editfile),
        ("A3-developer-deny-drop-image_save", a3_developer_deny_drop_image_save),
        ("A3-coder-deny-drop-image_save", a3_coder_deny_drop_image_save),
        ("A3-reviewer-deny-drop-image_save", a3_reviewer_deny_drop_image_save),
        ("A3-tester-add-image", a3_tester_add_image),
        ("A3-effective-drop-image-row", a3_effective_drop_image_row),
        ("A3-leader-add-design", a3_leader_add_design),
        ("A4-developer-model-coding", a4_developer_model_coding),
        ("A4-coder-model-agentic", a4_coder_model_agentic),
        ("A4-reviewer-model-coding", a4_reviewer_model_coding),
        ("A4-tester-model-agentic", a4_tester_model_agentic),
        ("A5-coder-drop-multiplier", a5_coder_drop_multiplier),
        ("A5-developer-drop-multiplier", a5_developer_drop_multiplier),
        ("A5-leader-add-multiplier", a5_leader_add_multiplier),
        ("A5-reviewer-add-multiplier", a5_reviewer_add_multiplier),
        ("A5-tester-add-multiplier", a5_tester_add_multiplier),
        ("A6-developer-drop-header", a6_developer_drop_header),
        ("A6-tester-handoff-literal", a6_tester_handoff_literal),
        ("A6-coder-module-report-drop", a6_coder_module_report_drop),
        ("A8-ari-plane-append", a8_ari_plane_append),
        ("A8-seal-revert", a8_seal_revert),
        ("A8-baseline-delete-row", a8_baseline_delete_row),
        ("A8-baseline-derived-drop-row", a8_baseline_derived_drop_row),
        ("A8-seal-drop-row", a8_seal_drop_row),
        ("A8-seal-add-stray", a8_seal_add_stray),
        ("A8-baseline-malformed", a8_baseline_malformed),
        ("A8-baseline-misordered", a8_baseline_misordered),
        ("A9-extra-steady-path", a9_extra_steady_path),
        ("A10-pause-corrupt", a10_pause_corrupt),
        ("A10-handover-line-corrupt", a10_handover_line_corrupt),
        ("A11-heading-rename", a11_heading_rename),
        ("A11-anchor-drop", a11_anchor_drop),
        ("A11-anchor-drop-manual-only", a11_anchor_drop_manual_only),
        ("A11-note-plane-inject", a11_note_plane_inject),
        ("A12-drop-grant-rule-md", a12_drop_grant_rule_md),
        ("A12-drop-grant-workflow-md", a12_drop_grant_workflow_md),
        ("A12-drop-grant-tools-note", a12_drop_grant_tools_note),
        ("A12-reinstate-never-experience", a12_reinstate_never_experience),
        ("A12-drop-leader-no-duplicate", a12_drop_leader_no_duplicate),
        ("A24-drop-retry-rule-md", a24_drop_retry_rule_md),
        ("A24-drop-retry-workflow-md", a24_drop_retry_workflow_md),
        ("A24-drop-retry-leader-workflow", a24_drop_retry_leader_workflow),
        ("A24-corrupt-retry-budget-refill", a24_corrupt_retry_budget_refill),
        ("A25-drop-vocab-reviewer-rule", a25_drop_vocab_reviewer_rule),
        ("A25-drop-vocab-reviewer-workflow", a25_drop_vocab_reviewer_workflow),
        ("A25-drop-vocab-leader-rule", a25_drop_vocab_leader_rule),
        ("A25-drop-vocab-leader-workflow", a25_drop_vocab_leader_workflow),
        ("A25-drop-scope-block", a25_drop_scope_block),
        ("A25-drop-noncontract-declaration", a25_drop_noncontract_declaration),
        ("A25-drop-malformed-handling", a25_drop_malformed_handling),
        ("A25-drop-fail-handling", a25_drop_fail_handling),
        ("A25-drop-withdrawn-handling", a25_drop_withdrawn_handling),
        ("A25-mint-new-token", a25_mint_new_token),
        ("A25-restore-old-diagram", a25_restore_old_diagram),
        ("A25-drop-spec-set-row", a25_drop_spec_set_row),
        ("A26-drop-invocation-contract", a26_drop_invocation_contract),
        ("A26-drop-not-a-verdict-authority", a26_drop_not_a_verdict_authority),
        ("A26-drop-fail-conversion-clause", a26_drop_fail_conversion_clause),
        ("A27-drop-re-verify-gate", a27_drop_re_verify_gate),
        ("A27-allow-reviewer-reuse", a27_allow_reviewer_reuse),
        ("A27-drop-receipt-identity", a27_drop_receipt_identity),
        ("A27-drop-sensitivity-clause", a27_drop_sensitivity_clause),
        ("A27-drop-no-redispatch-statement", a27_drop_no_redispatch_statement),
        ("A29-restore-soul-old-rule", a29_restore_soul_old_rule),
        ("A29-drop-v11-marker", a29_drop_v11_marker),
        ("A29-drop-v1-marker", a29_drop_v1_marker),
        ("A29-restore-old-v1-diagram", a29_restore_old_v1_diagram),
        ("A13-workflow-drop-s1", a13_workflow_drop_s1),
        ("A13-rule-drop-s2", a13_rule_drop_s2),
        ("A13-toolsnote-drop-marker", a13_toolsnote_drop_marker),
        ("A13-toolsnote-add-knowledge-row", a13_toolsnote_add_knowledge_row),
        ("A14-leader-gate-corrupt", a14_leader_gate_corrupt),
        ("A15-field-drop", a15_field_drop),
        ("A16-accept-corrupt", a16_accept_corrupt),
        ("A17-ordering-corrupt", a17_ordering_corrupt),
        ("A18-override-corrupt", a18_override_corrupt),
        ("A19-downgrade-corrupt", a19_downgrade_corrupt),
        ("A20-handoff-path-corrupt", a20_handoff_path_corrupt),
        ("A21-packs-row-drop", a21_packs_row_drop),
        ("A22-protocol-line-drop", a22_protocol_line_drop),
        ("A23-audience-drop", a23_audience_drop),
        ("A30-twin-drop-pok", a30_twin_drop_pok),
        ("A30-twin-corrupt-duty-block", a30_twin_corrupt_duty_block),
    ]


def run_self_test() -> bool:
    good = build_good_fixture(extra_rows=5)
    ok = True
    print("--- self-test: good fixture must PASS every assertion ---")
    for ac_id, fn, desc in ASSERTIONS:
        try:
            fn(good)
            print(f"  GREEN {ac_id} ({desc})")
        except AssertionError as exc:
            ok = False
            print(f"  VACUOUS-FIXTURE {ac_id}: good fixture failed: {exc}")
    print("--- self-test: counter-mutation legs must RED ---")
    for leg_id, mutator in _mutation_legs():
        fixture = dataclasses.replace(
            good,
            metas=dict(good.metas),
            texts=dict(good.texts),
            baseline=dict(good.baseline),
            baseline_text=good.baseline_text,
            seal=dict(good.seal),
            agents_changed=list(good.agents_changed),
            tool_required_agents=dict(good.tool_required_agents),
            allowed_models_default=list(good.allowed_models_default),
            pok_audience={k: set(v) for k, v in good.pok_audience.items()},
            derived_paths=tuple(good.derived_paths),
            partition=set(good.partition),
        )
        mutator(fixture)
        target = leg_id.split("-", 1)[0]
        fn = dict((a, f) for a, f, _ in ASSERTIONS)[target]
        try:
            fn(fixture)
            ok = False
            print(f"  VACUOUS {leg_id}: stayed GREEN under its counter-mutation")
        except AssertionError as exc:
            print(f"  RED    {leg_id}: {str(exc).splitlines()[0][:100]}")
    print(f"SELF-TEST: {'PASS' if ok else 'FAIL'}")
    return ok


def run_static() -> bool:
    fixture = build_real_fixture()
    ok = True
    for ac_id, fn, desc in ASSERTIONS:
        try:
            if ac_id == "A8":
                fn(fixture, run_generator_check=True)
            else:
                fn(fixture)
            print(f"PASS {ac_id} ({desc})")
        except CheckFailure as exc:
            ok = False
            print(f"{exc}", file=sys.stderr)
    return ok


def run_real() -> bool:
    """Real-resolver layer — daemon imports; run under `uv run`."""
    sys.path.insert(0, str(ROOT))
    try:
        from daemon.registry import get_registry  # noqa: E402
        from daemon.tools._auth import _check_team_membership  # noqa: E402
    except Exception as exc:  # pragma: no cover - import failure path
        print(f"FAIL REAL-RESOLVER import: {exc}", file=sys.stderr)
        return False
    ok = True
    registry = get_registry()
    for agent in SONIC_AGENTS:
        meta = registry.get_resolved(agent)
        if meta is None:
            print(f"FAIL A2-real {agent} not discovered by get_registry()", file=sys.stderr)
            ok = False
            continue
        if meta.id != agent:
            print(f"FAIL A2-real registry id {meta.id!r} != {agent!r}", file=sys.stderr)
            ok = False
    if ok:
        for target in FROZEN_TEAMS["sonic-leader"]:
            err = _check_team_membership("sonic-leader", target)
            if err is not None:
                print(f"FAIL A2-real sonic-leader cannot spawn {target}: {err}", file=sys.stderr)
                ok = False
        for target in FROZEN_TEAMS["sonic-developer"]:
            err = _check_team_membership("sonic-developer", target)
            if err is not None:
                print(f"FAIL A2-real sonic-developer cannot spawn {target}: {err}", file=sys.stderr)
                ok = False
        err = _check_team_membership("sonic-coder", "worker")
        if err is None:
            print("FAIL A2-real sonic-coder spawned worker (deny-by-default broken)", file=sys.stderr)
            ok = False
    if ok:
        print("PASS A2-real (discovery + sonic-leader spawns its 9 + developer spawns coder + coder deny-by-default)")
    negatives = {
        "sonic-leader": ["leader", "developer", "planner", "worker"],
        "sonic-developer": ["worker", "sonic-reviewer", "sonic-leader",
                            "maintenancer"],
        "sonic-coder": ["worker"],
        "sonic-reviewer": ["worker", "sonic-coder"],
        "sonic-tester": ["worker"],
    }
    a3_ok = True
    for caller, targets in negatives.items():
        for target in targets:
            err = _check_team_membership(caller, target)
            if err is None:
                print(f"FAIL A3-real {caller} must NOT spawn {target}", file=sys.stderr)
                a3_ok = False
    if a3_ok:
        print("PASS A3-real (high-risk spawn negatives all denied)")
    else:
        ok = False
    return ok


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--static", action="store_true",
                        help="stdlib-only contract checks against the tree")
    parser.add_argument("--self-test", action="store_true",
                        help="in-memory counter-mutation matrix")
    parser.add_argument("--real", action="store_true",
                        help="real-resolver layer (daemon import — needs the venv)")
    args = parser.parse_args(argv)
    if not (args.static or args.self_test or args.real):
        parser.print_help()
        return 2
    ok = True
    if args.static:
        ok = run_static() and ok
    if args.self_test:
        ok = run_self_test() and ok
    if args.real:
        ok = run_real() and ok
    print(f"CHECKS: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
