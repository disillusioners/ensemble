# S2 — BOTH PATHS PREPARED: the GRANT path and the TRUTH path

**Module:** `s2-both-paths` · **Lane:** sonic-coder (module executor) · **Date:** 2026-12-02
**Worktree:** `/home/nea/ensemble-src-wt-sdt-s2` · **Branch:** `sonic/skill-delivery-truth-s2` · **Base:** `6b79cc900`
**Status:** **PREPARED — UNAPPLIED.** No diff in this document has been applied to any file in the repo. No `agents/*` file was touched. No DB write. No config/managed-key write. No promote.

**Fences honoured in producing this document:** STAGED only (no promote, no live config write, no allow-list/grant change, no `agents/*` edit) · DB access READ-ONLY (`BEGIN READ ONLY` + `SET LOCAL statement_timeout` + `default_transaction_read_only=on`) against prod `ensemble_prod` only for SELECT census · no bare `env` (per-variable scrub; one leak occurred and was reported — see §7) · `umask 077` · secrets never echoed (name + sha256 prefix only) · no `#` inside backslash-continued commands.

**Inputs read (absolute paths, NOT in this worktree):** `/home/nea/ensemble-src/.agents/shared/planning/experience-architecture-review/{findings.md,truth-table.md,architecture-recommendation.md}` (§B.3, §5.1–5.4, M5; SK-1..SK-8; R4) and `/home/nea/ensemble-src/.agents/shared/planning/skill-system-revival/{decisions.md:707,phase1-plan.md}` (R4 census, E-6). No `explore()`/knowledge call was made.

**Scope addition:** *front-door instruction 2026-12-02* (Ari relay — **not** an Emperor ruling, **not** a decision; cited only as the source of the added census + the two-population pricing). It added §2 (census) and §3.2 (population a2).

---

## 0. The claim under test, stated precisely

**CLAIM (the house's standing assertion):** *the skill system evolves* — skills are captured from real work, analysed, evolved (FIX / DERIVED / CAPTURED) by the `skill-keeper`, A/B-tested against their predecessor, and the loser is deactivated once the evidence threshold is met; the resulting corpus feeds back into later turns.

**Measured truth (prod `ensemble_prod`, READ-ONLY, 2026-12-02):**

| # | Measurement | Value | Surface |
|---|---|---|---|
| 1 | A/B groups total | **101** | `skill_ab_tests`, prod, 2026-12-02 |
| 2 | Resolved (have a `winner_skill_id`) | **74** (2026-10-19 → 2026-12-02) | `skill_ab_tests.resolved_at IS NOT NULL` |
| 3 | …of which resolved **on traffic** (`comparisons >= 10`) | **2** (2026-11: 1, 2026-12: 1) | `skill_ab_tests` |
| 4 | …of which resolved **below** the threshold | **72** (Oct 32, Nov 38, Dec 2) | `skill_ab_tests` |
| 5 | Groups that accrued **zero** comparisons | **78 of 101** | `skill_ab_tests.comparisons = 0` |
| 6 | Groups still unresolved | **27** (16 with traffic, 11 zero-traffic) | `skill_ab_tests.resolved_at IS NULL` |
| 7 | `skill_triggers` rows | **13** (6 distinct conditions) — **every** action is `analyze`; **no A/B-resolution trigger exists** | `skill_triggers`, prod, 2026-12-02 |
| 8 | Skill rows | **948** (441 created in the last 30 d; 81 `is_active=false`; 133 `status<>'active'`) | `skills`, prod, 2026-12-02 |

**⇒ The precise claim is NOT "the A/B strategy has never selected a winner" (as the truth-table's SK-2 puts it).** A winner *has* been declared on 74 groups. The accurate statement is:

> **The A/B strategy has almost never resolved on evidence: 2 of 74 declared winners (2.7 %) crossed the ≥10-comparison threshold; 72 were resolved by a non-traffic path, and 78 of 101 groups never accrued a single comparison.**

That correction is itself a TRUTH-path item — the house's own wording over-states the failure in one direction and under-states it in another.

---

## 1. Two paths, neither chosen

| | Path | What it changes | Risk | Reversibility |
|---|---|---|---|---|
| **A** | **GRANT** — set `skill_injection: true` on chosen agents | `agents/<dir>/meta.json` (one key per dir) | behaviour change, token/latency cost, capture volume | one-line revert |
| **B** | **TRUTH** — remove/soften every assertion of the claim | prompt surfaces (ceremony-gated), docs, project metadata | none at runtime; touches the SEAL + baseline | prose revert |

**This document prepares both and chooses neither.** The Emperor chooses.

---

## 2. THE CENSUS — `skill_injection` across every agent dir

**Method:** for each dir under `agents/` at **`origin/latest` = `0433b5b1f1`** (read 2026-12-02), the `skill_injection` key was read from `agents/<dir>/meta.json` via `git show origin/latest:…`. The same census was repeated at the worktree base `6b79cc900` — **byte-identical shape**, so the census below holds for this branch's base too.

**The flag is fail-closed:** `daemon/registry.py:735` and `:801` — `skill_injection=meta.get("skill_injection", False)`. **Absent ⇒ False.** (`daemon/registry.py:377-380` is the `AgentMetadata` field, default `False`.)

**`meta.json` is the only live source for these dirs:** `custom_agent_configs` = **0 rows** (prod `ensemble_prod`, 2026-12-02) ⇒ the DB-backed custom-agent path (`daemon/routers/custom_agents.py:142,395`) carries no rows that could grant the flag today.

### 2.1 The full table (55 agent dirs with a `meta.json`)

`logical agent` = the base agent when the dir is a versioned duplicate (`[v2]`); the flag value is at `origin/latest`.

**TRUE — 15 dirs (11 distinct logical agents)**

| dir | logical agent | `skill_injection` |
|---|---|---|
| `aegis` | aegis | **true** |
| `approver` | approver | **true** |
| `approver[v2]` | approver | **true** |
| `architect` | architect | **true** |
| `critic` | critic | **true** |
| `doc-maintainer` | doc-maintainer | **true** |
| `maintenancer` | maintenancer | **true** |
| `planner` | planner | **true** |
| `planner[v2]` | planner | **true** |
| `reviewer` | reviewer | **true** |
| `reviewer[v2]` | reviewer | **true** |
| `sketcher` | sketcher | **true** |
| `tidier` | tidier | **true** |
| `tidier[v2]` | tidier | **true** |
| `worker` | worker | **true** |

**FALSE (explicit) — 19 dirs**

| dir | logical agent | `skill_injection` |
|---|---|---|
| `blueprinter` | blueprinter | **false** |
| `coder` | coder | **false** |
| `designer` | designer | **false** |
| `developer` | developer | **false** |
| `developer[v2]` | developer | **false** |
| `devops` | devops | **false** |
| `project-manager` | project-manager | **false** |
| `sonic-coder` | sonic-coder | **false** |
| `sonic-developer` | sonic-developer | **false** |
| `sonic-leader` | sonic-leader | **false** |
| `sonic-reviewer` | sonic-reviewer | **false** |
| `sonic-tester` | sonic-tester | **false** |
| `tester` | tester | **false** |
| `video-capturer` | video-capturer | **false** |
| `video-editor` | video-editor | **false** |
| `video-producer` | video-producer | **false** |
| `video-verifier` | video-verifier | **false** |
| `wanderer` | wanderer | **false** |
| `watcher` | watcher | **false** |

**ABSENT ⇒ FALSE (fail-closed) — 21 dirs**

| dir | logical agent | `skill_injection` |
|---|---|---|
| `_baby_template` | *(template)* | **absent** |
| `_mother` | *(template)* | **absent** |
| `ari` | ari | **absent** |
| `canary` | canary | **absent** |
| `charter` | charter | **absent** |
| `cracker` | cracker | **absent** |
| `doc-writer` | doc-writer | **absent** |
| `experiencer` | experiencer | **absent** |
| `explorer` | explorer | **absent** |
| `gaia` | gaia | **absent** |
| `giter` | giter | **absent** |
| `governor` | governor | **absent** |
| `hacker` | hacker | **absent** |
| `image-comparator` | image-comparator | **absent** |
| `image-reader` | image-reader | **absent** |
| `jober` | jober | **absent** |
| `kb-importer` | kb-importer | **absent** |
| `kb-writer` | kb-writer | **absent** |
| `leader` | leader | **absent** |
| `skill-keeper` | skill-keeper | **absent** |
| `sweeper` | sweeper | **absent** |

**Shape (verified 2026-12-02, `origin/latest` = `0433b5b1f1`, and identical at base `6b79cc900`):**
`true = 15` · `false = 19` · `absent (⇒ false) = 21` · **total dirs with a `meta.json` = 55** (of 58 entries under `agents/`; the other 3 are `.prompt-artifacts.sha256`, `_inner_soul`, `_prompt_system`).
Versioned duplicates: **5** (`approver[v2]`, `developer[v2]`, `planner[v2]`, `reviewer[v2]`, `tidier[v2]`) ⇒ **50 logical dirs**, minus 2 templates (`_baby_template`, `_mother`) ⇒ **48 logical agents**; of those 48, **11** are flag-true and **37** are not.

### 2.2 The 15-vs-rest sentence (quotable)

> **Of the 55 agent dirs carrying a `meta.json`, exactly 15 declare `skill_injection: true` — 11 distinct logical agents (`aegis`, `approver`, `architect`, `critic`, `doc-maintainer`, `maintenancer`, `planner`, `reviewer`, `sketcher`, `tidier`, `worker`) — and 40 do not (19 explicitly `false`, 21 with the key absent ⇒ fail-closed false); the flag-true set is the review/analysis family plus `worker`, while the entire development and delivery population (`developer`, `sonic-developer`, `tester`, `coder`, `sonic-tester`, `sonic-reviewer`, `sonic-leader`, `sonic-coder`) and the `skill-keeper` itself are flag-off, so they can neither DISCOVER a skill per turn nor CAPTURE one — while 12 of those flag-off dirs (`developer`, `developer[v2]`, `coder`, `tester`, `canary`, `designer`, `sweeper`, `video-capturer`, `video-editor`, `video-producer`, `video-verifier`, `wanderer`) still receive their always-on `auto_load` skills through the flag-independent auto-load lane, and `skill-keeper` — which has no `skill-set.yaml` at all — receives nothing today.**

*(The "neither DISCOVER nor CAPTURE" phrasing is deliberate: the `auto_load` lane is **flag-independent** (`daemon/services/context_messages.py:2963-2969`: *"Independent of the `skill_injection` boolean so an agent without per-turn search still gets its always-on planning/strategy skill"*), so "flag-off ⇒ receives nothing" would be false for those 12 dirs. Sibling lanes measured the same thing independently: 3 029 usage rows sit on flag-off families, 2 909 of them via the auto-load block.)*

### 2.3 The mechanism that the flag actually gates (read 2026-12-02)

| Axis | Site | Gate |
|---|---|---|
| **DISCOVER + INJECT** (per-turn 3-stage search → BM25 block) | `daemon/services/context_messages.py:2713` (`skills_enabled_only`) and `:3116` (`skills_enabled`); `daemon/services/instance_messaging.py:4742` | `skill_injection` true ⇒ the 3-stage search runs and up to `max_inject_skills` bodies are injected |
| **CAPTURE** (automatic, from completed work) | `daemon/services/skill_metrics_service.py:652` (gate 3 of 5) | `skill_injection` true ⇒ the instance is capture-eligible |
| **A/B traffic** (`comparisons` counter) | `daemon/services/skill_injection_service.py:1105-1112` | bumped when a variant of an A/B group is **served** — i.e. only on the DISCOVER/INJECT path |
| **ALWAYS-ON skills** (`auto_load`) | `daemon/services/context_messages.py:2963-2969` | **FLAG-INDEPENDENT** — *"an agent without per-turn search still gets its always-on planning/strategy skill"* |
| **NOT gated** | `daemon/tools/skill_evolution_tools.py:566` (manual `skill_execute_capture`; kill-switch contract at `:581-586`), `skill_create`, explicit `load_skill` | kill-switch-gated (`ENSEMBLE_SKILL_CAPTURE_ENABLED`), not flag-gated |

**⇒ The flag gates per-turn DISCOVERY + the injected BM25 block + (automatic) CAPTURE. It does not gate the always-on `auto_load` lane, and it does not gate the explicit tool paths.** Evidence that flag-off agents still consume skills: `skill_usage_records` (prod, 7 d to 2026-12-02) contains **coder 144**, **developer 129**, **tester 77**, **wanderer 74** rows — agents whose flag is `false` — while `skill-keeper` (flag absent, **no `skill-set.yaml`**) has **3** rows.

---

## 3. PATH A — THE GRANT (prepared, UNAPPLIED)

### 3.0 A correction to the brief's premise (state it plainly)

The brief says granting `skill_injection` to `skill-keeper` "makes the A/B ≥10 threshold reachable". **Measured, that is not what the flag does.**

The ≥10 threshold (`ab_sample_size`) is crossed when `skill_ab_tests.comparisons >= 10`, and `comparisons` is bumped **only on the RECEIVE path** (`skill_injection_service.py:1105-1112`). So the threshold needs **traffic from flag-true receiving agents**. Two further facts, both measured:

1. **Crossing the threshold does not resolve anything by itself.** `check_ab_test_resolution` has **no automatic caller**: the only skill-related maintenance jobs registered are `skill_metric_scan`, `skill_orphan_sweep`, `skill_ab_inactivity_sweep` and `project_skill_gc` (`daemon/manager.py:5023-5077`) — the sweep resolves **only zero-traffic pairs** (`daemon/manager.py:8300-8314`) and **parks** the rest; the gc is bookkeeping; and `skill_triggers` contains **no A/B-resolution condition** (13 rows, all action `analyze`). A traffic-resolved group needs a human/agent to call `skill_resolve_ab` or the REST resolve route.
2. **The keeper is a marginal traffic source.** It has **3** usage rows in 7 days (prod, 2026-12-02). `worker` has **894**. Granting the keeper the flag creates a *new, small* traffic source; it does not light up the 78 groups with zero traffic.

> **Honest statement of what a1 buys:** the keeper goes from "can neither receive nor capture" to "receives discovered skills and is capture-eligible". It **does not** make any A/B group cross ≥10, and it **does not** make a winner get declared. Those two are separate, unshipped mechanisms.

### 3.1 Population a1 — `skill-keeper` (+ `skill_injection: true`)

**Diff — NOT APPLIED:**

```diff
--- a/agents/skill-keeper/meta.json
+++ b/agents/skill-keeper/meta.json
@@ -7,6 +7,7 @@
   "version": "0.3.0",
   "innate_skills": ["dynamic-skill", "todo"],
+  "skill_injection": true,
   "system": true,
   "read_scope": "project",
   "tools": {
```

**What it enables:** (i) the keeper **RECEIVES** discovered skills per turn (3-stage search + injection); (ii) the keeper becomes **capture-eligible** — gate 3 of the capture admission (`skill_metrics_service.py:652`) opens for its completed work, subject to the remaining four gates (kill-switch, `task_succeeded`, "no skill genuinely evolved", complexity threshold `iterations > 5` ∨ `duration > 60 s` — `daemon/config.py:6776-6777`); (iii) the keeper becomes a (small) source of A/B traffic.

**What it costs:**
- **Latency:** one 3-stage search (BM25 → embedding → LLM rerank) **~200–2000 ms** on the first message of each search window (`daemon/registry.py:404-408`). `skill_search_interval` defaults to **1** ⇒ **every** message. Cost lever: set `"skill_search_interval": 5` (as `architect` already does) to amortise 1 search over 5 messages.
- **Tokens:** up to `max_inject_skills` = **2** bodies injected per turn (`daemon/config.py:6734`). **Measured body sizes of the 190 distinct skills actually served in the last 7 days** (prod `skills`, 2026-12-02): **avg 6 650 chars · p50 5 310 · p90 12 619 · max 25 132**. At ≈4 chars/token that is **≈1 660 tokens per body on average, ≈3 150 at p90, ≈6 280 at the max** ⇒ roughly **3 300 tokens/turn average, ≈12 600 at the p90×2 worst case**, plus the `low_match` hint block. ⚠️ The **8 000-char cap is a DISPLAY cap** (`daemon/tools/skill_tools.py:663`, `skill_view`/`skill_list`) — **not** an injection cap, so an injected body can exceed it.
- **Capture rows:** the keeper is low-volume (3 usage rows / 7 d) ⇒ capture-row volume added is small; the strict admission gate keeps it narrow.
- **Risk:** the keeper's tool surface **denies** `bash`, `write_file`, `edit_file`, `proc`, `service` (`agents/skill-keeper/meta.json` `tools.deny`). Injecting skill bodies that contain shell/file recipes into an agent that cannot run them risks **inert instructions** (and, per `agents/skill-keeper/soul.md:145`, the keeper's read reach is broader than the project). Mitigation: pair the grant with a content rule (keeper-injected skills must be tool-compatible), or accept the noise.

**What it does NOT fix:** it does not revive the dead capture lane (**defect D1**, sibling lane) — the capture kill-switch `ENSEMBLE_SKILL_CAPTURE_ENABLED` gates the whole path and is a separate question; it does not fix the file-backed loader (**defect D2**); it does not create an A/B-resolution caller; it does not make the 78 zero-traffic groups reachable.

### 3.2 Population a2 — the development/expert-team population

**Diff — NOT APPLIED.** Every target already carries an explicit `"skill_injection": false,` line, so each hunk is a one-word change:

```diff
--- a/agents/developer/meta.json
+++ b/agents/developer/meta.json
@@ -6,7 +6,7 @@
   "innate_skills": ["todo", "chart", "dynamic-skill"],
-  "skill_injection": false,
+  "skill_injection": true,
   "snapshot_enabled": true,

--- a/agents/developer[v2]/meta.json
+++ b/agents/developer[v2]/meta.json
@@ -6,7 +6,7 @@
   "innate_skills": ["todo", "chart", "dynamic-skill"],
-  "skill_injection": false,
+  "skill_injection": true,
   "snapshot_enabled": true,

--- a/agents/sonic-developer/meta.json
+++ b/agents/sonic-developer/meta.json
@@ -7,7 +7,7 @@
   "innate_skills": ["todo"],
-  "skill_injection": false,
+  "skill_injection": true,

--- a/agents/tester/meta.json
+++ b/agents/tester/meta.json
@@ -5,7 +5,7 @@
   "innate_skills": ["skill-pack", "todo", "dynamic-skill"],
-  "skill_injection": false,
+  "skill_injection": true,
   "snapshot_enabled": true,

--- a/agents/coder/meta.json
+++ b/agents/coder/meta.json
@@ -7,7 +7,7 @@
   "innate_skills": ["todo", "chart", "dynamic-skill"],
-  "skill_injection": false,
+  "skill_injection": true,
```

*(Optional cost-control addition, same diff hunks: `"skill_search_interval": 5,` on each of the five files — reduces the per-turn 3-stage search to one per 5 messages.)*

**Extended a2 (the remaining expert-team siblings, same one-word change):** `agents/sonic-tester/meta.json:10`, `agents/sonic-reviewer/meta.json:10`, `agents/sonic-leader/meta.json:10`, `agents/sonic-coder/meta.json:10` — all `"skill_injection": false,`.

**What it enables:** per-turn **DISCOVERY** (the 3-stage search) and injection of up to 2 matched skills for the dev/expert families, and (for the ones with `dynamic-skill` in `innate_skills`) the CAPTURE axis opens for their completed work. This is the population the Emperor asked about (`front-door instruction 2026-12-02`).

⚠️ **Marginal-benefit note (measured):** 12 of the 40 flag-off dirs — including **every a2 core target** (`developer`, `developer[v2]`, `coder`, `tester`) — **already receive their always-on `auto_load` skills** through the flag-independent auto-load lane (`daemon/services/context_messages.py:2963-2969`; 26 dirs ship a `skill-set.yaml`, 24 with ≥1 `auto_load: true`). The a2 grant therefore adds the **per-turn discovery lane on top of** a block they already pay for — it is **not** "skills for the first time" for them, and the token cost is additive to the auto-load block they already carry. By contrast `skill-keeper` (a1) has **no `skill-set.yaml` at all**, so for the keeper the grant *is* the only route to any skill.

**What it costs:**
- **Tokens/turn, per receiving agent:** up to 2 bodies injected. Measured body sizes for the 190 skills served in the last 7 days (prod, 2026-12-02): **avg 6 650 chars · p50 5 310 · p90 12 619 · max 25 132** ⇒ ≈**1 660 tokens/body average** (≈3 300 for 2 bodies), **≈12 600 tokens/turn at the p90×2 worst case**, plus the low-match hint block. With `skill_search_interval` default 1, a search runs on **every** message (200–2000 ms each). Setting `skill_search_interval: 5` cuts the search count ~5×.
- **Latency:** +200–2000 ms per turn (per receiving agent) until the interval lever is set.
- **Capture-row volume:** the capture admission gate is strict (`task_succeeded` ∧ flag ∧ "no skill genuinely evolved" ∧ complexity). Measured baseline for scale: **441 skill rows created in the last 30 days** (prod `skills`, 2026-12-02) under the current population; a grant widens the *eligible* population but the gate keeps the *admitted* volume narrow. Live kill-switch state: `ENSEMBLE_SKILL_CAPTURE_ENABLED=1` and `ENSEMBLE_SKILL_EVOLUTION_ENABLED=1` in the live `.env` (read 2026-12-02) ⇒ the *switches* are on; the *lane* is dead for a different reason — that reason is **D1** (sibling lane), not the flag.
- **Risk:** the dev teams already hold an explicit `load_skill` path (they are the ones with 129–144 usage rows/7 d). Granting the flag gives them a **second** route to the same corpus — double-delivery, double-token-cost, and the risk of two divergent variants of the same A/B group reaching one turn (the standing identity-dedupe concern from the skill-system-revival plan).

**What it does NOT fix:** D1 (dead capture lane) and D2 (file-backed loader) are untouched by any grant; the A/B resolution *caller* is still missing; the 78 zero-traffic groups stay at zero.

### 3.3 The two populations priced together

| | a1 (`skill-keeper`) | a2 (dev/expert team, 5 core + 4 extended) | together |
|---|---|---|---|
| dirs touched | 1 | 5 (+4) | 10 |
| RECEIVE | keeper only | dev + expert families | 10 dirs auto-inject |
| CAPTURE (automatic path) | opens for the keeper | opens for the dev team | both |
| tokens/turn | ≈3 300 (2 bodies, avg body size) | ≈3 300 per receiving agent (≈12 600 at the p90×2 worst case) | ≈3 300 × (number of receiving agents) |
| latency/turn | +200–2000 ms (search window) | +200–2000 ms per agent per window | scales with the fleet |
| A/B ≥10 threshold | **not** made reachable (see §3.0) | adds traffic; still **not** sufficient without a resolution caller | still not |
| blast radius | smallest | largest (the busiest families) | — |

---

## 4. PATH B — THE TRUTH (prepared, UNAPPLIED)

### 4.1 The inventory — every assertion of the opposite-of-shipped claim

**25 assertion sites carry the opposite-of-shipped claim: 17 in agent prompt surfaces (`agents/*`), 6 in documentation, 2 in project-metadata rows.** The inventory below lists **21** prompt rows — the 4 extra are TRUE as written and are carried so the sweep is complete (no edit proposed for them) — **0** board rows (the one relevant board item already states the falsity in the house's own voice), plus the adjacent-but-different-mechanism rows in group E. Each row carries `file:line` and the honest replacement.

**A. Agent prompt surfaces (`agents/*`) — 21 rows, of which 17 carry the claim.** ⛔ **These edits are NOT applied and NOT proposed for direct application: editing `agents/*` triggers SEAL RE-PIN + PROMPT-BASELINE REGEN (see §4.3). The Emperor chooses first.**

| # | file:line | the assertion | honest replacement (proposed text) |
|---|---|---|---|
| A1 | `agents/skill-keeper/soul.md:5` | "I am the **Skill Keeper** — a dedicated agent for the Skill Evolution System. I analyze, evolve, and maintain the dynamic skill library… spawned on-demand through the job queue whenever the trigger engine flags a skill for analysis or evolution, run the evolution pipeline, and exit." | "…I am spawned on-demand through the job queue when the trigger engine flags a skill. **The evolution lane currently has no automatic A/B-resolution step: a group resolves only when someone calls `skill_resolve_ab` or the zero-traffic inactivity sweep fires.**" |
| A2 | `agents/skill-keeper/soul.md:14` | "**Purpose:** Analyze flagged skills, perform FIX/DERIVED/CAPTURED evolution, and resolve A/B tests." | "…and resolve A/B tests **when a group has traffic that crossed the threshold, or when the zero-traffic sweep presents one**." |
| A3 | `agents/skill-keeper/soul.md:59` | "After `ab_sample_size` comparisons (default **10**) with sufficient difference (default **15%**), the loser is deactivated." | "…**the configured `ab_sample_size`** (the code default is **20**; `config.yaml` mirrors **10**) … **the threshold has been crossed on 2 of 74 declared winners to date (2026-12-02); most groups never accrue a single comparison**." |
| A4 | `agents/skill-keeper/soul.md:86` | "If `evolution_type == FIX`, record an A/B plan (`ab_sample_size`, `ab_min_difference`)." | unchanged in substance; add "**the plan records intent, not resolution — no background process resolves the group**." |
| A5 | `agents/skill-keeper/soul.md:116` | "After `ab_sample_size` comparisons on a FIX A/B group, fetch the comparison counts." | "…**if the group has accrued comparisons** (78 of 101 groups have accrued none — prod, 2026-12-02)." |
| A6 | `agents/skill-keeper/soul.md:132` | "`skill_fix(…)` … when the evolution lane is enabled this dispatches a Tier-3 mutation job IMMEDIATELY" | unchanged (the `skill_fix` lane is ungated and live — `.agents/shared/context.md:190`); keep the wording but **do not** imply the resulting FIX is A/B-resolved. |
| A7 | `agents/skill-keeper/soul.md:138` | "`skill_resolve_ab(ab_test_group)` — Apply A/B resolution rules (never force a verdict below `ab_sample_size`)." | "…**a group with fewer than `ab_sample_size` comparisons returns `needs_more_data`; only the zero-traffic inactivity sweep resolves a stalled pair, and it parks the rest.**" |
| A8 | `agents/skill-keeper/soul.md:160` | "✅ **A/B test every FIX** unless the skill has **zero successful uses** (then deactivate directly)." | "✅ A/B test every FIX — **knowing that a group only resolves if traffic crosses the threshold; a FIX with no traffic stays open**." |
| A9 | `agents/worker/rule.md:124` | "`skill_feedback` is the **primary signal** driving skill evolution" | "…is the signal the evolution lane **would** read; the lane's automatic resolution is not running." |
| A10 | `agents/worker/rule.md:125` | "**A/B tests run on aggregated feedback**; silent consumption leaves the corpus static" | "**A/B groups resolve on aggregated feedback only when a group has traffic that crossed the threshold — most groups never do**." |
| A11 | `agents/worker/rule.md:132` | "The evolution engine will rank it on real usage." | "…**if the evolution lane is running; it is not producing traffic-resolved winners (2 of 74 declared winners, prod, 2026-12-02)**." |
| A12 | `agents/worker/soul.md:69` | "The evolution engine will score it on real usage." | "…**when the evolution lane runs.**" |
| A13 | `agents/worker/soul.md:71` | "Usefulness and improvement notes drive skill evolution." | "…**are the inputs the evolution lane reads.**" |
| A14 | `agents/worker/soul.md:97` | "call `skill_create`; the evolution engine will rank it" | "…**the evolution engine ranks it if the lane is running.**" |
| A15 | `agents/worker/soul.md:115` | "Records a request; the skill-keeper agent does the actual evolution pass." | unchanged (true — the `skill_fix` lane dispatches a Tier-3 job immediately, ungated). |
| A16 | `agents/worker/soul.md:131` | "usefulness + improvement_note are the primary signals driving skill evolution; skipping them makes the corpus worse" | "…**are the signals the evolution lane reads; they do not by themselves cause a skill to change.**" |
| A17 | `agents/worker/workflow.md:329` | "→ let skill-keeper evolve" | unchanged (the request is filed and the keeper does run the pass). |
| A18 | `agents/tester/soul.md:72` | "Low usefulness scores are GOOD: they tell the system what to fix and can trigger skill evolution." | "…**and feed the evolution lane's triggers.**" |
| A19 | `agents/tester/rule.md:6` | "low scores signal what to fix and may trigger skill evolution" | "…**and feed the evolution lane's trigger rules.**" |
| A20 | `agents/tester/tools_note.md:23` | "low scores are GOOD and may trigger skill evolution" | "…**and feed the evolution lane's trigger rules.**" |
| A21 | `agents/skill-keeper/soul.md:164` | "✅ **Report what changed, why, and the expected improvement** on every evolution." | unchanged (a per-run duty, not a system claim). |

**B. Documentation — 6 assertions (B1–B5 + B6 = `README.md:272`).**

| # | file:line | the assertion | honest replacement |
|---|---|---|---|
| B1 | `docs/skill-evolution.md:3` | "Skills are living entities: dynamically selected per task, **self-improving over time**, and versioned through lineage." | "Skills are living entities: dynamically selected per task, **versioned through lineage, and improved only when the evolution lane is armed and a group has traffic that crossed the threshold**." |
| B2 | `docs/skill-evolution.md:7` | "…and **improve skills automatically** based on task outcomes." | "…and **can** improve skills based on task outcomes **when the evolution lane is armed**." |
| B3 | `docs/skill-evolution.md:13` | "**Self-improvement** means skills that fail or underperform are repaired, specialized, or replaced via an on-demand `skill-keeper` agent." | "…**on demand — there is no background resolver; a group resolves only when a caller invokes the resolution**." |
| B4 | `docs/skill-evolution.md:14` | "**A/B testing** ensures that evolved skills genuinely outperform their predecessors." | "**A/B testing is the intended guard** — in practice 2 of 74 declared winners (prod, 2026-12-02) were decided on traffic evidence." |
| B5 | `docs/skill-evolution.md:88` + `:138` | "After `ab_sample_size` comparisons (default 10) … the loser is deactivated." / table default `10` | "…after the **configured** `ab_sample_size` (**code default 20**, `config.yaml` 10) …" — and add the measured base rate. |
| B6 | `README.md:272` | "Native skill evolution system — **skills that learn, adapt, and improve from real execution data**" | "Native skill evolution system — skills that are **lineage-versioned and selected per task**; the improvement loop exists but is **not producing traffic-resolved winners** (2 of 74 declared winners, prod, 2026-12-02)." |

**C. Project metadata (DB, `project_metadata_records`, prod) — 2 rows.**

| # | row (`meta_key`) | the assertion | honest replacement |
|---|---|---|---|
| C1 | `skill_evolution_decisions` → `evolution_strategy` | "C — A/B testing: serve both+new versions, compare performance, **deactivate loser after 10 comparisons** (configurable)" | append a status field, e.g. `"evolution_strategy_status": "DESIGN RECORD — NOT OPERATING: 74 groups resolved, only 2 on traffic evidence; 78/101 groups have zero traffic (prod, 2026-12-02). No automatic resolution caller exists."` |
| C2 | `skill_evolution_decisions` → `skill_capture` | "CAPTURED trigger only on `skill_injection=true` agents." | append `"skill_capture_status": "the flag is one of five gates; the lane is dead for a separate reason (defect D1). 15 of 55 agent dirs carry the flag; `skill-keeper` does not."` |

**D. Board text — 0 assertions.** `board_items.wi-072cb3f7` (todo, created 2026-12-02) already states the claim's falsity in the house's own voice ("**The A/B strategy has never selected a winner**"), so **no board edit is proposed**; the §0 correction (2 of 74, not 0 of 74) is a **relay note for the item's owner**, not an edit.

**E. Adjacent — a DIFFERENT mechanism, not the skill-system claim (listed so the count is honest; no edit proposed):** `docs/agent-architecture.md:3` and `agents/*/growth.md:3` ("You are a self-evolving agent…" — this is about **prompt-file / memoir** growth, not the skill store), `agents/_mother/soul.md:21`. These are **not** counted in the 25.

**F. Also verified and NOT asserted (0 edits):** `docs/guidelines/` — **0 hits** for "skill" across all 9 guideline documents (grep, 2026-12-02), so there is no guide to correct; `.agents/shared/context.md:194` carries a **stale-in-the-other-direction** statement ("`ENSEMBLE_SKILL_CAPTURE_ENABLED` absent from live daemon env") — the live `.env` now carries it as `1` (read 2026-12-02); that is a stale record, not a claim of the skill system evolving, so it is flagged for the context owner rather than edited here.

### 4.2 Ready-to-apply diffs (TEXT ONLY — none applied)

**D1 — documentation (apply-ready; no ceremony needed):**

```diff
--- a/docs/skill-evolution.md
+++ b/docs/skill-evolution.md
@@ -1,16 +1,18 @@
 # Skill Evolution System
 
-> Replaces the external OpenSpace MCP with a native, deeply-integrated skill engine. Skills are living entities: dynamically selected per task, self-improving over time, and versioned through lineage.
+> Replaces the external OpenSpace MCP with a native, deeply-integrated skill engine. Skills are living entities: dynamically selected per task, versioned through lineage, and improved only when the evolution lane is armed and a group has traffic that crossed the threshold.
 
 ## Overview
 
-The Skill Evolution System gives agents the ability to **search a skill library**, **have relevant skills auto-injected into their prompts**, and **improve skills automatically** based on task outcomes.
+The Skill Evolution System gives agents the ability to **search a skill library**, **have relevant skills auto-injected into their prompts** (opt-in per agent via `skill_injection`), and **improve skills** based on task outcomes **when the evolution lane is armed**.
 
 Key concepts:
 
 - **Skills** are markdown instruction blocks that agents load at runtime.
 - **Dynamic selection** means the right skill is injected automatically based on the task at hand — no manual retrieval required.
-- **Self-improvement** means skills that fail or underperform are repaired, specialized, or replaced via an on-demand `skill-keeper` agent.
-- **A/B testing** ensures that evolved skills genuinely outperform their predecessors.
+- **Self-improvement** means skills that fail or underperform are repaired, specialized, or replaced via an on-demand `skill-keeper` agent — **on demand: no background resolver runs; a group resolves only when a caller invokes the resolution, or when the zero-traffic inactivity sweep presents one**.
+- **A/B testing** is the intended guard that evolved skills outperform their predecessors — **measured 2026-12-02: of 74 resolved groups (of 101), only 2 were decided on traffic evidence (`comparisons >= 10`); 78 groups never accrued a single comparison**.
 - **Lineage tracking** preserves version history so no change is ever destructive.
@@ -85,7 +87,7 @@
 **A/B testing rules (FIX only):**
 
 - Both old and new versions stay active during the test.
 - Deterministic selection via hash (same instance + same message → same variant on retry).
-- After `ab_sample_size` comparisons (default 10) with `ab_min_difference` (default 15%), the loser is deactivated.
+- After the **configured** `ab_sample_size` (code default **20**, `config.yaml` mirror **10**) comparisons with `ab_min_difference` (default 15%), the loser is deactivated **— this path resolved 2 of 74 winners to date (2026-12-02)**.
 - If difference is below threshold, the test is extended (up to `max_extensions` times).
```

```diff
--- a/docs/skill-evolution-config.md
+++ b/docs/skill-evolution-config.md
@@ -6,8 +6,8 @@
 ## Overview
 
-The skill evolution system lets agents discover, inject, analyze, and mutate
-skills over time. Configuration lives in `SkillEvolutionConfig` (a
+The skill evolution system lets agents discover, inject, analyze, and mutate
+skills **when the evolution lane is armed** (the mutation path is not currently
+producing resolved winners — measured 2026-12-02). Configuration lives in `SkillEvolutionConfig` (a
@@ -66,7 +66,7 @@
-| `ab_sample_size` | `10` | Comparisons collected before resolving an A/B test |
+| `ab_sample_size` | `10` (YAML mirror; **code default `20`**) | Comparisons collected before resolving an A/B test — **resolved on this path for 2 of 74 winners to date (2026-12-02)** |
```

```diff
--- a/README.md
+++ b/README.md
@@ -269,7 +269,7 @@
-| [Skill Evolution](docs/skill-evolution.md) | Native skill evolution system — skills that learn, adapt, and improve from real execution data |
+| [Skill Evolution](docs/skill-evolution.md) | Native skill evolution system — skills that are lineage-versioned and selected per task; the improvement loop exists but is **not producing traffic-resolved winners** (2 of 74 declared winners, measured 2026-12-02) |
```

**D2 — project metadata (DB rows; apply through the metadata write path, NOT a raw UPDATE):**

```diff
--- a/project_metadata_records[skill_evolution_decisions].meta_value
+++ b/project_metadata_records[skill_evolution_decisions].meta_value
@@
   "evolution_strategy": "C — A/B testing: serve both old+new versions, compare performance, deactivate loser after 10 comparisons (configurable)",
+  "evolution_strategy_status": "DESIGN RECORD — NOT OPERATING AS DESIGNED. Measured 2026-12-02 (prod ensemble_prod, read-only): 101 A/B groups, 74 resolved (all with a winner_skill_id), only 2 resolved on traffic evidence (comparisons >= 10), 78 of 101 groups accrued zero comparisons, 27 still unresolved (16 with traffic). No automatic resolution caller exists: skill_triggers carries no A/B-resolution condition and the only sanctioned periodic resolver (skill_ab_inactivity_sweep) handles zero-traffic pairs only and parks the rest.",
   "skill_capture": "CAPTURED trigger only on skill_injection=true agents. Agent can also explicitly create via skill_create tool.",
+  "skill_capture_status": "skill_injection is one of five capture gates (kill-switch, task_succeeded, flag, not-already-evolved, complexity). Census 2026-12-02: 15 of 55 agent dirs carry the flag (19 false, 21 absent => false); skill-keeper does not. The capture lane is dark for a separate reason (defect D1).",
```

### 4.3 ⛔ THE CEREMONY REQUIREMENT — stated, and why it is not optional

**Editing anything under `agents/*` is NOT a free edit.** The house pins the prompt artifacts:

- `agents/.prompt-artifacts.sha256` is the **committed baseline** (`daemon/tools/prompt_artifacts.py:352` `BASELINE_FILENAME`), regenerated by `scripts/protection/generate_prompt_artifact_baseline.py` (`--check --tree <dir>` for a read-only verify, exit 1 = drift).
- Drift is **detected**, not blocked: `scripts/upgrade/stage.sh` (read-only + journaled, never gating, per the allow-stale policy) and a daemon-boot **WARN** (`daemon/api.py:1783-1798`).
- Prompt artifacts are **DB-versioned with a HUMAN-SESSION-ONLY approval lane** — runtime writes are refused at two sites in `daemon/tools/filesystem.py` by `daemon/tools/prompt_artifacts.py` `check_write` (contract `agent-prompt-versioning`).

**⇒ The 21 prompt-surface assertions (A1–A21) are listed for the Emperor's decision, with proposed replacement text, and are NOT applied. Applying them means: SEAL RE-PIN + PROMPT-BASELINE REGEN (`generate_prompt_artifact_baseline.py`) + the prompt-baseline drift gate, under the Emperor's choice. The brief's fence (`NO agents/* edits`) is honoured here.**

---

## 5. What a grant does NOT fix (the two named defects)

| defect | what it is | does a grant fix it? |
|---|---|---|
| **D1 — dead capture lane** | the automatic capture path does not run end-to-end | **No** — the capture kill-switch and the lane's own gates are separate from `skill_injection`; sibling lane owns the diagnosis |
| **D2 — file-backed loader** | the project-skill loader's status is mis-stated in metadata (`parked_project_skill_loader` says PARKED; the loader shipped as v0.28.3) | **No** — it is a loader/indexing defect; the metadata row is a TRUTH-path item (see §4.1 C) |

---

## 6. Numbers → surface + date (evidence index)

| number | surface | date |
|---|---|---|
| 15 true / 19 false / 21 absent / 55 dirs | `agents/*/meta.json` at `origin/latest` `0433b5b1f1` (and identical at base `6b79cc900`) | 2026-12-02 |
| `custom_agent_configs` = 0 rows | prod `ensemble_prod` | 2026-12-02 |
| 26 dirs ship a `skill-set.yaml`, 24 with ≥1 `auto_load: true`; **12 flag-off dirs already receive always-on skills** (incl. `developer`, `developer[v2]`, `coder`, `tester`); `skill-keeper` has none | `agents/*/skill-set.yaml` + `daemon/services/context_messages.py:2963-2969` | 2026-12-02 |
| 101 / 27 / 74 / 2 / 72 / 78 A/B counts | prod `skill_ab_tests` | 2026-12-02 |
| `skill_triggers` 13 rows, all action `analyze` | prod `skill_triggers` | 2026-12-02 |
| 948 skill rows; 441 created in 30 d; 81 inactive; 133 status≠active | prod `skills` | 2026-12-02 |
| served-skill body sizes: avg 6 650 · p50 5 310 · p90 12 619 · max 25 132 chars (190 distinct skills served in 7 d) | prod `skills` ⨝ `skill_usage_records` | 2026-12-02 |
| 14 425 usage rows; 243 in 24 h; 1 522 in 7 d; per-agent split | prod `skill_usage_records` | 2026-12-02 |
| `ENSEMBLE_SKILL_CAPTURE_ENABLED=1`, `ENSEMBLE_SKILL_EVOLUTION_ENABLED=1` | live `.env` (names/values only) | 2026-12-02 |
| `max_inject_skills` 2 · `ab_sample_size` 20 (code) / 10 (YAML) · `ab_min_difference` 0.15 · `max_extensions` 3 · `ab_stall_timeout_days` 7 · `capture_min_iterations` 5 · `capture_min_duration_seconds` 60 | `daemon/config.py:6734,6751-6764,6776-6777`; `config.yaml:688-693` | 2026-12-02 |
| 3-stage search ~200–2000 ms; `skill_search_interval` default 1 | `daemon/registry.py:377-408,735,801` | 2026-12-02 |
| flag gates | `daemon/registry.py:735,801`; `daemon/services/context_messages.py:2713,3116`; `daemon/services/instance_messaging.py:4742`; `daemon/services/skill_metrics_service.py:652` | 2026-12-02 |
| comparisons bump | `daemon/services/skill_injection_service.py:1105-1112` | 2026-12-02 |
| maintenance registrations (4 skill-related) | `daemon/manager.py:5023-5077` | 2026-12-02 |
| sweep = zero-traffic only, parks the rest | `daemon/manager.py:8300-8314` | 2026-12-02 |
| prompt baseline + seal surfaces | `daemon/tools/prompt_artifacts.py:352`; `scripts/protection/generate_prompt_artifact_baseline.py`; `scripts/upgrade/stage.sh`; `daemon/api.py:1783-1798` | 2026-12-02 |
| board item `wi-072cb3f7` (truthful already) | prod `board_items` | 2026-12-02 |

---

## 7. Disclosures and residuals

1. **Secret leak (self-inflicted, reported).** An early command — `grep -nE "^SKILL_[A-Z_]*=" <live .env>` — printed whole matching lines and therefore the **live `SKILL_EVOLUTION_EMBEDDING_API_KEY`** (sha256 prefix `d65dc60c8437769a`, len 164) into this session's transcript, alongside the live embedding base URL. Nothing was written to the repo or to any commit; the key is **not** reproduced in this document. Reported as anomaly `ff10330e`. **That key should be treated as exposed** and folded into the standing `deferred_key_rotation` item. All subsequent env reads used name-only extraction (`grep -oE` + `tr -d '='`) with values hashed or discarded.
2. **Prod DB was read** (READ-ONLY txn, `statement_timeout` 15 s, `default_transaction_read_only=on`) using the live install's `.env` credentials. No write, no DDL, no lock.
3. **Not measured here** (named, not guessed): whether any A/B group would cross ≥10 if the dev teams were granted the flag — the traffic projection is a hypothesis, and the honest projection is "the dev teams are not the historical traffic source (`worker` is: 894 of 1 522 usage rows in 7 d)".
4. **Not read:** the live daemon's in-memory effective `ab_sample_size` (auth-gated API; a GET was refused with HTTP 302). The code default is 20 and `config.yaml` mirrors 10 — **the effective value on a live install depends on which wins**, and the doc diffs in §4.2 deliberately say "configured" instead of naming one.
5. **`agents/*` untouched**, no diff applied, no promote, no DB write, no managed-key/allow-list change.

---

## 8. What is left to the Emperor (not decided here)

1. **Path A or Path B or both** — grant, truth, or truth-now-then-grant.
2. **If Path A: which populations** — a1 alone, a2 alone, a2 core (5) vs a2 core + extended (9); and whether `skill_search_interval` is set on the same edit to bound the per-turn cost.
3. **If Path B: the ceremony** — the 21 prompt-surface edits need SEAL RE-PIN + PROMPT-BASELINE REGEN; the Emperor chooses first.
4. **The two mechanisms the grant does not supply** — an A/B-resolution caller, and the D1/D2 defects — whether they are commissioned now or explicitly deferred.
5. **Whether the board item `wi-072cb3f7` D1/D4 is re-worded** to carry the measured base rate (2 of 74, not "never") — the item's owner decides; no edit proposed here.
