# Adaptive-Team Commission — Implementation Record Plan (v2)

Cycle-2 revision of v1 after adaptive-reviewer's cycle-1 verdict (REVISE). Addresses all ten required changes. Critical parts flagged `needs council` per the reviewer's rule. Anchors re-verified by re-grep at edit time (tree moves between read and edit).

---

## Part 1 — WITHDRAWN: mechanical dispatch gate (retracted 2026-12-25)

> **Retraction note (added by adaptive-fix/C, 2026-12-25).** The mechanical dispatch gate that plan-v1 and the earlier Part 1 described is **WITHDRAWN**. The retirement of the expert team (`leader`) is POLICY ONLY, carried in the Ari prompt files; there is no mechanical enforcement at the tool seams, no managed override, and no refusal token. On 2026-12-25 the Emperor said: "You don't have to ensure the user turn to allow call expert team. This feature just made system more complicated. Write the policy in your prompt file is good enough." Historical detail of the withdrawn mechanism lives in plan-v1.md (dated retraction banner) and the dated verdict/tester records, retained as the run record at the superseded tip. None of the retired mechanism, override, or token is part of the current design.

---

## Part 2 — Ari routing: commissions route to sonic-leader; handover to adaptive-leader

### (a) Mechanism (file anchors, re-verified)

> **STATUS AT THIS TIP — CORRECTED 2026-12-26 (adaptive-fix/CLOSE-RECORD). ALL FIVE Ari FILES ARE MERGED.** The "merged / not merged" split below is the **PRE-RECONCILIATION** state this plan recorded at its own tip; it is **SUPERSEDED**. The reconciliation has landed and the truth at this tip is measured from `git diff f9552a29c..HEAD -- agents/ari/`.
>
> The three commits that made the Ari files merged:
> - `d090aef1a` — front-door routing remap in `agents/ari/rule.md` + `agents/ari/workflow.md` (routine → `sonic-leader`, big/complicated → `adaptive-leader`, expert team manual-only).
> - `a6eefffbd` — the Sonic Team section heading retitle in `agents/ari/rule.md`.
> - `81d026f77` — the B2 rewrite of `agents/ari/soul.md`, `agents/ari/user.md`, `agents/ari/tools_note.md`, `agents/ari/workflow.md` (the composed prompt set agrees with the policy).
>
> Measured sonic-mention counts at `26415a7e9`: `rule.md` 13, `soul.md` 10, `workflow.md` 15, `user.md` 2, `tools_note.md` 2 — every Ari file now names the sonic team; none is left on a Leader-default front door. **The composed set agrees with `rule.md`: routine → `sonic-leader`, big/complicated → `adaptive-leader`, expert team (`leader`) MANUAL-ONLY (Emperor-named only).**

**Pre-reconciliation state (SUPERSEDED — retained as the plan's own tip record):**

**Merged (sonic mentions present):**
- `agents/ari/rule.md` — at the plan's tip: the only Ari file mentioning sonic (12 occurrences). TASK TRIAGE decision tree: project work → `sonic-leader` by default; genuinely heavy/high-complexity or a sonic handover → `leader` (expert team). Default Delegation Targets table row: project work default → `sonic-leader`. "Sonic Team (Default) — Expert Team for Genuinely Heavy Work" section at the `### Sonic Team (Default) — Expert Team for Genuinely Heavy Work` heading with the three ARI_ANCHORS pinned strings. Current end state: big/complicated work routes to the adaptive team, not the expert team; a sonic handover report targets adaptive-leader. **Superseded at this tip: the reconciliation did NOT remove the section — it RETITLED the heading (now `### Sonic Team (Default) — Adaptive Team for Big / Complicated Work — Expert Team Manual-Only`, pinned as `ARI_HEADING` in `test/packs/sonic_agent_defs_checks.py:605`) and the section now carries the adaptive/manual-only map.**

**Not merged (zero sonic mentions; still describe a Leader-default front door) — SUPERSEDED, ALL FOUR ARE NOW MERGED:**
- `agents/ari/soul.md` — "Project work always goes to Leader"; Mode 2 delegates to Leader. → **MERGED at this tip** (`81d026f77`): Mode 2 delegates to the sonic team; `job_create(agent_id="sonic-leader", …)`; expert team MANUAL-ONLY.
- `agents/ari/workflow.md` — Mode 2 dispatches `job_create(agent_id="leader", ...)`; triage matrix rows say Mode 2 (→ leader). → **MERGED at this tip** (`d090aef1a` + `81d026f77`): Mode 2 dispatches `job_create(agent_id="sonic-leader", …)` (routine) / `adaptive-leader` (big/complicated).
- `agents/ari/user.md` — "Routes to Leader"; dispatching to Leader. → **MERGED at this tip** (`81d026f77`): "Routes to the sonic team"; "Dispatching to: Sonic Leader".
- `agents/ari/tools_note.md` — project operation is Mode 2 (Leader). → **MERGED at this tip** (`81d026f77`): project operation is Mode 2 (sonic-leader routine; adaptive-leader big/complicated; expert team only when the Emperor names it).

Per-file merged/not-merged table (PRE-RECONCILIATION — superseded; the last column is the current truth):

| File | sonic mentions (plan tip → this tip) | Status at the plan's tip | Status at this tip (`26415a7e9`) |
|------|---------------:|--------|--------|
| `agents/ari/rule.md` | 12 → 13 | Merged (sonic default) | Merged (`d090aef1a`, `a6eefffbd`) |
| `agents/ari/soul.md` | 0 → 10 | Not merged (Leader default) | **Merged** (`81d026f77`) |
| `agents/ari/workflow.md` | 0 → 15 | Not merged (Leader default) | **Merged** (`d090aef1a`, `81d026f77`) |
| `agents/ari/user.md` | 0 → 2 | Not merged (Leader default) | **Merged** (`81d026f77`) |
| `agents/ari/tools_note.md` | 0 → 2 | Not merged (Leader default) | **Merged** (`81d026f77`) |

Council ruling (adopted, not re-litigated) — as recorded at the plan's tip: Part 2 reconciled `agents/ari/rule.md` only; `soul.md`, `workflow.md`, `user.md`, `tools_note.md` still describe a Leader-default front door. **SUPERSEDED at this tip: all four remaining files are reconciled and merged (`d090aef1a`, `a6eefffbd`, `81d026f77`); no Ari file is left on a Leader-default front door.**

### (b) Invariants (council handover contract, verbatim)
3. **On `SONIC-VERDICT: ESCALATED`, Ari forwards the HANDOVER-REPORT verbatim to adaptive-leader — never to the expert `leader` — so the adaptive team resumes warm from the recorded work-state; `leader` is manual-only (explicit user invocation only) and is the target of no automated routing lane.**

Reconciliation tiers for the remaining four files (**the reconciliation LANDED at this tip** — `d090aef1a`, `a6eefffbd`, `81d026f77`; the tiers below are retained as the plan's own record of how the work was to be ordered):
- **PRIMARY** `agents/ari/rule.md` — the `:121` heading `### Sonic Team (Default) — Expert Team for Genuinely Heavy Work` and the anchor "roughly 80–90% of tasks" must survive verbatim (pinned by `ARI_HEADING`/`ARI_ANCHORS` in `test/packs/sonic_agent_defs_checks.py`). **SUPERSEDED at this tip: the heading was RETITLED in a6eefffbd to `### Sonic Team (Default) — Adaptive Team for Big / Complicated Work — Expert Team Manual-Only` (pinned as `ARI_HEADING` in `test/packs/sonic_agent_defs_checks.py:605`); what the pack now pins (`ARI_HEADING` + `ARI_ANCHORS`) is the NEW title plus the "MANUAL-ONLY" anchor, not the old "Expert Team for Genuinely Heavy Work" heading. Retained as the plan's own pre-reconciliation record.**
- **SECONDARY** the other `rule.md` rows (default-delegation table, triage tree).
- **TERTIARY** `soul.md`, `workflow.md`, `user.md`, `tools_note.md` — either reconciled to sonic default or disclosed with the council's sentence above.

Additional invariants:
1. Default project commission target is `sonic-leader` — **TRUE of the merged tree at this tip** (corrected 2026-12-26): the reconciliation landed (`d090aef1a`, `a6eefffbd`, `81d026f77`), so `soul.md`, `workflow.md`, `user.md` and `tools_note.md` now agree with `rule.md` — routine → `sonic-leader`, big/complicated → `adaptive-leader`, expert team (`leader`) MANUAL-ONLY (Emperor-named only). The plan-tip text ("not yet true of the merged tree until the reconciliation lands") is superseded. `needs council` (cross-cutting).
4. Ari never spawns instances directly (`instance` tools denied); commissions go through `job_create`/`job_continue` with `watch=True` (no orphan jobs).
5. Seal/hash pins protect the routing rows as sealed artifacts; editing them requires re-sealing.

Two definitions, stated side by side (council ruling 4):
- **POLICY (prompt-carried)** = the retirement of the expert team is carried in the Ari prompt files only; there is no mechanical enforcement at the tool seams (the Emperor retracted the mechanical gate on 2026-12-25). It is a statement of intent, not a refusal floor.
- **ROUTING CONTRACT** = user-invoked, no automated lane routes to `leader`; on the Ari lane it is prompt-text-only. The policy does **not** enforce the routing contract. No "permitted by the policy" sentence may stand without this qualifier.

### (c) Seal/pin surfaces (all three, named)
1. `agents/.prompt-artifacts.sha256` — baseline rows for `ari/rule.md`, `ari/soul.md`, `ari/tools_note.md`, `ari/workflow.md` (`BASELINE_FILE`/`EXPECTED_BASELINE_ROWS = 225` in `test/packs/sonic_agent_defs_checks.py`).
2. `tests/test_chart_image_delivery_e2e.py` — `SEALED_SHA_BASELINES` dict, `EXPECTED_SEAL_ROWS = 35` (the two re-pinned ari rows live here).
3. `test/packs/sonic_agent_defs_checks.py` — `ARI_HEADING` and `ARI_ANCHORS` (three literal strings pinned inside the "### Sonic Team (Default) — Expert Team for Genuinely Heavy Work" region — **SUPERSEDED at this tip: the pinned region's heading is the NEW title `### Sonic Team (Default) — Adaptive Team for Big / Complicated Work — Expert Team Manual-Only` since a6eefffbd; the OLD-heading parenthetical above is retained as the plan's own pre-reconciliation record**) plus `a8_ari_pins`/row counters.

Re-stamping obligation on every edited Ari artifact: regenerate the baseline file, re-stamp the test seal rows (house re-pin comment convention: prior value + brief + date), and re-check the A11 region anchors, the row counters, and `a8_ari_pins`.

### (d) Verification
- GREEN (no re-seal needed): none for Part 2 — all Part-2 verification is re-seal-dependent.
- Re-seal-dependent (after reconciliation):
  - `test/packs/sonic_agent_defs_checks.py` — `ARI_HEADING`/`ARI_ANCHORS`/`a8_ari_pins`/`EXPECTED_BASELINE_ROWS`/`EXPECTED_SEAL_ROWS`.
  - `agents/.prompt-artifacts.sha256` baseline rows for the four ari files.
  - `tests/test_chart_image_delivery_e2e.py` seal rows for the two ari files.
  - Futurer/ba seal rows (cross-agent seal discipline).
- Council's positive/negative handover pair (new pins to add):
  - `agents/ari/rule.md` must NOT contain "re-route the commission to leader"; must name `adaptive-leader` as the handover target.
  - Negative pin: NO composed Ari file names `leader` as the Mode 2 default (otherwise the next edit silently re-opens the expert-team lane). Part 1 is WITHDRAWN since 2026-12-25 (see Part 1), so the surviving protection here is the PROMPT TEXT alone — there is no mechanical fence left to enforce this pin.

### (e) What could break it
- Reconciliation drift: editing `rule.md` without re-stamping the three seal surfaces → red tests; must re-stamp deliberately.
- **(WITHDRAWN GATE — superseded by the Emperor's 2026-12-25 retraction; the risk itself remains real, but the mechanical fence that was meant to defeat it is gone.)** Leaving `workflow.md`/`soul.md`/`user.md`/`tools_note.md` on Leader-default while `rule.md` says sonic default → an implementer reading the wrong file dispatches to `leader`. This was the risk the WITHDRAWN mechanical fence existed to defeat; the fence itself no longer exists — the Emperor, 2026-12-25: "You don't have to ensure the user turn to allow call expert team. This feature just made system more complicated. Write the policy in your prompt file is good enough." The retirement is therefore POLICY-ONLY (see Part 1) and there is no fence left to "defeat"; what remains at this tip is a **PROMPT-TEXT DRIFT risk** (the four files are merged and agree today — see (a)). `needs council` (cross-cutting).
- Handover report shape change in sonic-leader breaks warm take-over in adaptive-leader.
- New specialist agents without a delegation row → Ari has no routing rule → falls through to ambiguous-scope ask.

---

## Part 3 — Three new agents' resolved tool surfaces

### (a) Mechanism (file anchors)
- `agents/adaptive-leader/meta.json`: allow `instance, filesystem, time, self, help, context, shared_meta_kv, todo, pok, nest-report, job_pause, job_resume`; deny `edit_file, write_file, image_save`; team_members `adaptive-planner, adaptive-reviewer, sonic-developer, sonic-coder, sonic-tester, sonic-reviewer, giter` (7). No category-implied backing agents (none of its categories are in `TOOL_REQUIRED_AGENTS` in `daemon/tools/_auth.py`).
- `agents/adaptive-planner/meta.json`: allow `filesystem, time, self, help, context, todo, pok, nest-report, shared_meta_kv`; deny `edit_file, write_file`; team_members `[]`. No category-implied backing agents.
- `agents/adaptive-reviewer/meta.json`: allow `instance, council, filesystem, time, self, help, context, todo, pok, nest-report, shared_meta_kv`; deny `edit_file, write_file`; team_members `governor` (also implied by the `council` category via `TOOL_REQUIRED_AGENTS["council"] = ["governor"]` — union, no double-authorization).
- Resolved surface computed by `daemon.tools.instance.resolve_tool_filter` against `daemon.tools._tool_registry` categories; census pins in `tests/unit/agents/test_adaptive_team.py`.

### (b) Invariants
1. adaptive-planner has **no** write/exec surface: resolved set must not contain `edit_file`, `write_file`, `bash`, `proc`. Planner writes plans only via hand-off text.
2. adaptive-reviewer resolves council tools (`convene_council`, `spawn_councilor`, `clear_councilor_errors`) and has no write/exec surface. **Corrected:** `spawn_councilor` and `clear_councilor_errors` are governor-only at runtime (`daemon/tools/instance.py` — the governor-only guard raises `ValueError` for any non-governor caller); adaptive-reviewer's usable council surface is `convene_council` / `convene_council_with_skill` only (which spawn the governor that spawns the councilors). `needs council` (auth).
3. adaptive-leader's resolved team set == exactly the 7 declared members (no implied additions); must not include `leader`, `developer`, `reviewer`, `planner`, `ari`.
4. adaptive-leader never implements directly: `edit_file`/`write_file`/`image_save` denied; implementation routes through sonic implementers.
5. Duty block byte-identical and last in each agent's canonical home, with exactly one `## Reporting Anomalies` section.
6. Loop caps and terminal states stated in adaptive-leader surface: the plan→review loop records an explicit terminal state (APPROVED | DISPOSITIONED | ESCALATED) with an open-objection count; HARD CAP 2 review cycles is a convergence rule — at the cap with an open objection the leader ESCALATES to the Emperor/front door and does NOT ship (the cap is never a licence to ship unapproved); at most one governor/council round per plan. Cycle bound stays 2 for now (convergence rule), pending a second shipped-tree data point; n=1 on a stale tree does not licence raising it.
7. adaptive-reviewer's `council` allow implies `governor` in the effective team set; governor must remain in `team_members`.

### (c) Verification
- GREEN: `tests/unit/agents/test_adaptive_team.py` — meta parses, duty block, planner no write/exec, reviewer council tools present, leader resolved team set (7), loop caps.

### (d) What could break it
- Widening adaptive-planner's allow to include write/exec tools violates the plan-only contract. `needs council` (cross-cutting).
- Removing `governor` from adaptive-reviewer's team_members while keeping `council` in allow still implies governor via the category, but an explicit deny or a `TOOL_REQUIRED_AGENTS` edit could silently drop council capability. `needs council` (auth).
- Adding a new tier-B agent-backed category without an entry in `TOOL_REQUIRED_AGENTS` requires manual sync of allow + team_members (regression risk). `needs council` (auth + cross-cutting).
- Drift between `meta.json` team_members and the implied set — caught by `test_leader_resolved_team_set` for adaptive-leader; same discipline needed for any new adaptive agent.

---

## Cross-cutting critical parts (needs council)
- **Security/auth:** retirement fence predicate, caller-identity closure, F11 chain authority, category-implied spawn rights, REST ingress residual, durable audit ledger, council seam extension. **WITHDRAWN (2026-12-25, Emperor) — the fence half of this line is SUPERSEDED:** the retirement fence predicate, its caller-identity closure, the durable audit ledger and the council seam extension are **NOT current critical parts** — the retirement is POLICY-ONLY and nothing mechanical enforces it. The items that REMAIN current critical parts are: category-implied spawn rights, the F11 chain authority (prompt/tool-surface), and the REST ingress residual as a standing bound. The withdrawn items are retained here as the plan's pre-reconciliation record; plan-v1.md carries the dated retraction banner for the same mechanism.
- **Cross-cutting behaviour:** Ari's default routing + handover path (prompt-text-only contract); adaptive-leader hard caps (2 review cycles, 1 council round, terminal state with open-objection count, escalate-not-ship at cap); planner no-write surface; reviewer council gating; POLICY vs ROUTING CONTRACT distinction.
- **Schema/release/upgrade pipeline:** no managed key for the withdrawn gate remains in the current design; the managed-key census and durable-audit rows described in the superseded Part 1 are retired with it. Any future re-introduction requires a ruled registry update.

---

## Verification command (lean)
```
PYTHONPATH=$PWD python -m pytest tests/unit/agents/test_adaptive_team.py -v
```
Part 2 verification is re-seal-dependent: re-run `python3 test/packs/sonic_agent_defs_checks.py --static` after any Ari artifact edit and confirm A8 (seal + baseline) green plus the A11 region anchors.

**End turn.** Revised plan handed to adaptive-reviewer for cycle-2 review. No new council round available.