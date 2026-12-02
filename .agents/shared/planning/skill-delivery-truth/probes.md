# SKILL DELIVERY-TRUTH — PROBES (P1, P2)

Module: `probes` · branch `sonic/skill-delivery-truth-probes` · base `6b79cc900`
Author: sonic-coder (leaf) · written 2026-12-02

**Scope:** two read-only probes, no code change, no live write, no promote.
**Fences honoured:** DB SELECT-only (`BEGIN READ ONLY` + `SET LOCAL statement_timeout`),
per-variable env scrub (never bare `env`), `umask 077`, no secret echoed (name + sha256 prefix only),
no `agents/*` edit, no allow-list/grant change, no managed-key write.
**DB surface:** live PG `10.44.0.2:5432/ensemble_prod` (user `ensemble`), password loaded from
`/home/nea/agents-ensemble/.env` into `PGPASSWORD` in a subshell, never printed.
**Live release at measurement time:** `v0.32.5` (promoted 2026-12-02T07:19:20Z per
`/home/nea/agents-ensemble/releases/state.json`); the P1 subject ran on `v0.32.3`
(promoted 2026-12-01T04:16Z). `git diff v0.32.3..HEAD` over
`context_messages.py` / `instance_messaging.py` / `skill_injection_service.py` /
`skill_identity_dedupe.py` / `skill_clone_service.py` is **empty** → the code read below is the
code that ran.

---

## P1 — `dev-strategy` injected TWICE: **DEFECT** (intra-block duplicate render)

**Verdict: defect. Not a deliberate multi-skill budget, not a reporting artifact.**
The same *skill id* is rendered twice inside ONE `[SYSTEM CONTEXT: Auto-Load Skills]` message.

### P1.1 The subject instance (and a correction to the review's citation)

`findings.md` §3 / §2.2 item 5 cites `54debc61-f61c-4a59-bc02-2310e560a3a9` as the acceptance
probe's **instance** id. In the live DB that UUID is a **project id**:
`instances.instance_id = '54debc61-…'` → **0 rows** (surface: `instances`, 2026-12-02T07:2xZ);
`instances.project_id = '54debc61-…'` → **639** rows and `skills.project_id = '54debc61-…'` →
**122** rows. The actual instance is:

| field | value | surface |
|---|---|---|
| instance_id | `d5e441f9-880f-4bcb-8462-f70fbf1816ec` | `instances`, 2026-12-02 |
| agent | `developer` / `Developer[V2]` / tag `v2` | `instances` |
| project | `54debc61-f61c-4a59-bc02-2310e560a3a9` (llmproxy) | `instances` |
| created / completed | 2026-12-02T02:06:11Z / 2026-12-02T05:04:34Z | `instances` |
| `instance_name` / title | `acceptance-probe-dev` / "Acceptance Probe: Context Verification" | `instances.metadata` |

### P1.2 The proof: two identical headers, one skill id, one message

Decoded the LangGraph checkpoint for that thread (surface: `checkpoint_blobs`, `channel='messages'`,
`thread_id='d5e441f9-…'`, versions `…03` … `…12`, msgpack; read-only decode, no daemon code run):

```
[2] HumanMessage id=auto_load:d5e441f9-880f-4bcb-8462-f70fbf1816ec
    context_kind=auto_load_skills   len=32882
    HDR> 📋 **Skill: dev-strategy** (id: f9e96887-1af0-44cd-89f8-2f20482ad5ea)
    HDR> 📋 **Skill: dev-strategy** (id: f9e96887-1af0-44cd-89f8-2f20482ad5ea)
```

* **Same skill id twice** (`f9e96887-…`), so it is one skill rendered twice — not two skills.
* **Byte-exact reconstruction** (surface: `skills.content` of `f9e96887-…` + the render constants in
  `daemon/services/context_messages.py`, 2026-12-02): the auto-load block is
  `CONTEXT_PREFIX(17) + "Auto-Load Skills"(15) + CONTEXT_SUFFIX(3) + [header(68) + "\n\n" +
  content.strip()(16 349)] + "\n\n---\n\n" + [same section] + "\n" = **32 882 chars** — the
  reconstructed length equals the checkpoint message length **exactly (delta 0)**.
  ⇒ the whole auto-load block is **exactly two copies of dev-strategy and nothing else**
  (dev-strategy `content` is 16 350 chars raw; `.strip()` → 16 349, used by the renderer).
* **No BM25 block exists**: the checkpoint contains **0** messages with `context_kind='skills'`
  (consistent with `findings.md` §1 Q1 — `developer` has `skill_injection=NO`). So the duplicate is
  **not** auto-load-vs-BM25; it is **inside** the auto-load block.
* The QW4 guard cannot help here by construction: `ENSEMBLE_SKILL_DEDUP_TURN1` / `_dedupe_turn1_skills`
  (`daemon/services/skill_identity_dedupe.py:364`, `daemon/services/context_messages.py:2086`) only
  strips BM25 sections that duplicate an auto-load entry.

### P1.3 Root cause (code path)

`context_messages.py:1964 _build_auto_load_block` → `:1854 _fetch_auto_load_skills` →
`skill_clone_service.py:225 ensure_auto_load_skills_sync` → `:291 _clone_missing_templates_sync`:

```python
for template in templates:                       # ALL auto_load templates for the agent
    existing = self._skill_repo.get_by_name(     # keyed by (project_id, name, generation)
        project_id=project_id, name=template.name, generation=0)   # ← ignores source_skill_bank_id
    results.append(refreshed_or_cloned)
```

`templates` comes from `skill_bank_repository.py:311 get_auto_load_by_agent(agent_id)` — it returns
**every** `auto_load=true` template for the agent, **not deduped by name**. Two same-named templates
therefore map to the **same** project skill row (`get_by_name` is unique on
`(project_id, name, generation)` — `daemon/repositories/skill/repository.py:251`) and the row is
appended **twice** to the render list.

### P1.4 DB evidence: the duplicate template pair

`skill_bank` (surface: `skill_bank`, 2026-12-02T07:3xZ) — two `dev-strategy` templates for
`agent_id='developer'`, both `auto_load=true`, both `template_version=1.4.0`, both 16 350 chars,
**identical content sha256 `4b1f79be9259da862a7a3ddc1a7f197c5636abd5fbc180727773a7e7b6974bc1`**:

| bank id | created | auto_load | version | content sha256 |
|---|---|---|---|---|
| `2d2a6562-8c44-40ea-82a9-43a804f22827` | 2026-07-30T15:35:10.550114Z | t | 1.4.0 | `4b1f79be…6974bc1` |
| `77d334d6-8518-4cdf-9f02-d700a3c42fac` | 2026-08-24T17:01:10.206964Z | t | 1.4.0 | `4b1f79be…6974bc1` |

Join proof (bank template → cloned project skill, llmproxy project):

| bank template | cloned skill | `source_skill_bank_id` |
|---|---|---|
| `2d2a6562-…` | `f9e96887-1af0-44cd-89f8-2f20482ad5ea` | `2d2a6562-…` |
| `77d334d6-…` | `f9e96887-1af0-44cd-89f8-2f20482ad5ea` | `2d2a6562-…` (same row) |

The second template owns **no** project row of its own **in the llmproxy project** — it re-resolves to
the first one's clone (`source_skill_bank_id = 2d2a6562-…`), which is what makes the two rendered
sections byte-identical. (Globally the second template does own **5** generation-0 clones in other
projects — `fd8bd379…` @ `5b625629`, `fae89e05…` @ `fa62815c`, `b25e7e0d…` @ `1b0168b8`,
`0b8b6545…` @ `a5f20438`, `e0c8a048…` @ `494348b1`, created 2026-10-15 → 2026-11-06; there both
templates re-resolve to that same row and the same double render occurs.)

### P1.5 It is systemic, not a one-off (second live instance, this project)

`checkpoint_blobs` / thread `b9a634c1-d8f1-4f58-85af-ee8d4d9bb88b` — developer instance on
**agents-ensemble** (`83da04de-…`, created 2026-12-02T03:32:43Z), version `…37`:

```
[2] HumanMessage id=auto_load:b9a634c1-… context_kind=auto_load_skills len=32882
    HDR> 📋 **Skill: dev-strategy** (id: e0591321-ab7d-4194-9a74-a9bf4d9f0ab1)
    HDR> 📋 **Skill: dev-strategy** (id: e0591321-ab7d-4194-9a74-a9bf4d9f0ab1)
```

Same 32 882-char block, same double header, this project's own clone id. (Control: a `leader`
instance on the **llmproxy** project — `6c199496-…`, created 2026-12-02T05:33:55Z — has **no**
auto-load block at all, because `leader` has **0** auto-load templates in `skill_bank`
(surface: `skill_bank`, 2026-12-02T07:4xZ).)

### P1.6 Blast radius (surface: `skill_bank` ⋈ `skills`, 2026-12-02T07:3xZ)

**9** `(agent_id, name)` families hold **2** auto-load templates each; every project that has the
skill cloned renders that skill **twice**:

| agent_id | skill name | bank templates | projects cloned | duplicate renders |
|---|---|---|---|---|
| reviewer | review-strategy | 2 | 12 | 24 |
| coder | work-partition | 2 | 10 | 20 |
| developer | dev-strategy | 2 | 10 | 20 |
| wanderer | investigation-strategy | 2 | 10 | 20 |
| tester | test-strategy | 2 | 8 | 16 |
| approver | approval-strategy | 2 | 7 | 14 |
| planner | planning-strategy | 2 | 6 | 12 |
| architect | architecture-strategy | 2 | 5 | 10 |
| tidier | tidier-strategy | 2 | 5 | 10 |
| **total** | | **18** | **73** | **146** |

### P1.7 Why the metrics surface never saw it (the receipt question)

* `skill_metrics_service.record_task_completion` writes **one usage row per injected skill id** and
  then **clears** `last_injected_skill_ids` (step 3 of the docstring,
  `daemon/services/skill_metrics_service.py:370-413`). One id → one row ⇒ a double render of the
  same id is **structurally invisible** to `skill_usage_records`.
* The P1 subject's usage rows: **exactly 1** — `skill_id=f9e96887-…`, `agent_id='developer'`,
  `selected=true`, `applied=false`, `task_succeeded=true`, `created_at=2026-12-02T02:28:25.681093Z`
  (surface: `skill_usage_records`).
* Instance metadata today (surface: `instances.metadata`, 2026-12-02T07:2xZ): keys
  `title, project_id, pok_injected, instance_name, mcp_tool_names, dispatch_intent,
  original_source, project_injected, initiative_message, auto_load_block_active(=true)` —
  **`last_injected_skill_ids` is absent**. That is the *designed* clear at task completion, not a
  defect, and it is **not** a receipt for or against double-injection.
* ⇒ The review's cited receipt (`last_injected_skill_ids` "(cleared)") carries **no signal** for
  this question. The only surface that carries the truth is the checkpointed message list.

### P1.8 Fix options (NOT applied — this module is probe-only)

1. **Render guard (cheap, 3 lines):** dedupe the returned list by skill id in
   `_clone_missing_templates_sync` / `ensure_auto_load_skills_sync` → each skill renders once,
   regardless of how many same-named bank templates exist.
2. **Data cure:** merge/retire the 9 duplicate `skill_bank` rows. The second template of each pair is
   a *shadow* clone-source: its own clones are re-resolved by the `(project_id, name, generation=0)`
   lookup anyway, so retiring it changes nothing about what is rendered — but it sits inside the
   stranded-A/B families, so it belongs to the curation lane (S3), not to a hotfix.
3. **Look-up semantics (do NOT take blind):** make the clone lookup honour `source_skill_bank_id` →
   each template would clone its **own** row (2 rows per project). That changes row counts and
   re-opens the A/B-pair question; it is a design decision, not a bugfix.
Recommendation: (1) as the guard, (2) as the cure.

---

## P2 — Are worker-written usage rows the ONLY usage rows? **NO**

**Answer: no.** Workers dominate, but they are not the only writers: **20 non-worker agent types**
produced **4 412 of 14 428** all-time rows (**30.6 %**), and **8 non-worker types** produced
**82 of 244** rows in the baseline 24 h window (**33.6 %**).

### P2.1 All-time census (surface: `skill_usage_records`, measured 2026-12-02T07:3xZ)

* **14 428** rows total; first row 2026-07-21T08:33:04.980660Z, last row 2026-12-02T07:37:12.864235Z.
  (The brief's baseline 14 412 @06:1xZ → +16 rows in the interim — consistent, the table is live.)
* `agent_id` is populated on **every** row (**0** blank of 14 428) → **no join is needed** to
  attribute a row to an agent.
* The `instances` join is mostly *impossible*: **13 783 / 14 428 (95.5 %)** usage rows have **no
  surviving `instances` row** (instance rows are pruned after completion). Where the instance row
  does survive (**645** rows), `usage.agent_id = instances.agent_id` in **645/645** (0 mismatches).
* `superseded` rows: 296. Dangling `skill_id` (usage row whose skill row is gone): **0**.

| agent_id | rows | share | agent_id | rows | agent_id | rows |
|---|---|---|---|---|---|---|
| **worker** | **10 016** | 69.4 % | tidier | 161 | giter | 19 |
| coder | 1 193 | 8.3 % | planner | 156 | designer | 11 |
| developer | 736 | 5.1 % | maintenancer | 148 | aegis | 7 |
| reviewer | 553 | 3.8 % | architect | 145 | explorer | 6 |
| wanderer | 505 | 3.5 % | skill-keeper | 27 | sweeper | 3 |
| tester | 500 | 3.5 % | leader | 26 | sketcher | 2 |
| approver | 211 | 1.5 % | | | devops / experiencer | 2 / 1 |

→ **21 agent types have ever produced a usage row**; non-worker total **4 412 (30.6 %)**.

### P2.2 Rolling 24 h

* **Baseline window** `2026-12-01T06:15:00Z → 2026-12-02T06:15:00Z` (the brief's instant):
  **244** rows · `selected` 244/244 · `applied` 141 · **216** distinct instances · **73** distinct skills.
  By agent: worker **162** (66.4 %), coder 20, wanderer 19, developer 14, maintenancer 9, tester 9,
  reviewer 7, approver 3, tidier 1 → **9 agent types**, non-worker **82 (33.6 %)**.
* **Current window** (measured 2026-12-02T07:4xZ): **246** rows — worker 167, other 79.

### P2.3 The deactivated-served subset (reconciling the brief's "59")

| predicate | window | rows | worker | other |
|---|---|---|---|---|
| `skills.is_active=false` | rolling 24 h (now, 07:4xZ) | **42** | **42 (100 %)** | 0 |
| `is_active=false OR status<>'active'` | rolling 24 h (now, 07:4xZ) | **55** | 54 | 1 |
| `skills.is_active=false` | rolling 24 h (06:15Z baseline) | **45** | **45 (100 %)** | 0 |
| `is_active=false OR status<>'active'` | rolling 24 h (06:15Z baseline) | **59** | 58 | 1 |
| `skills.is_active=false` | all-time | **2 934** | 2 909 (99.1 %) | 25 |
| `is_active=false OR status<>'active'` | all-time | **4 321** | 4 285 | 36 |

The brief's **59** is reproduced first-hand on the baseline window by the **wide** predicate
(58 worker + 1 other); the **narrow** predicate gives 45 on that window and 42 on the current one.
Either way the *deactivated-served* subset is essentially worker-only — which is exactly the scope
of the review's "43/43 … all written by workers" (`findings.md` §1 Q1 / watch #22, 2026-12-01).
That claim is **true for the deactivated subset and false as a general statement about usage rows.**
Note the one non-worker row in the wide 24 h set: `maintenancer` on
`schedule-message-byte-exact-update` (1 row; that skill is `is_active=true, status='ab_testing'`,
i.e. it counts as "non-active" only because of its A/B status).

### P2.4 Who uses skills at all

21 agent types ever; 9 in the last 24 h; the dominant consumer is `worker` (69.4 % all-time, 66.4 %
in 24 h), then `coder` (8.3 %), `developer` (5.1 %), `reviewer` (3.8 %), `wanderer` (3.5 %),
`tester` (3.5 %). Long tail: `approver 211`, `tidier 161`, `planner 156`, `maintenancer 148`,
`architect 145`, `skill-keeper 27`, `leader 26`, `giter 19`, `designer 11`, `aegis 7`, `explorer 6`,
`sweeper 3`, `sketcher 2`, `devops 2`, `experiencer 1`.

**Delivery-path cross-read (repo surface: `agents/*/meta.json`, worktree @ `6b79cc900`)** — the
24 h writers split by `skill_injection`:

| 24 h writer | rows | `skill_injection` | delivery path |
|---|---|---|---|
| worker | 162 | true | BM25 **and** auto-load |
| coder | 20 | **false** | auto-load only (`work-partition`) |
| wanderer | 19 | **false** | auto-load only (`investigation-strategy`) |
| developer | 14 | **false** | auto-load only (`dev-strategy`) |
| maintenancer | 9 | true | BM25 |
| tester | 9 | **false** | auto-load only (`test-strategy`) |
| reviewer | 7 | true | BM25 |
| approver | 3 | true | BM25 |
| tidier | 1 | true | BM25 |

⇒ **62 of the 244** baseline-window rows (25.4 %) come from the four agents whose **only** skill
delivery path is the auto-load block — i.e. the very block that P1 proves renders its skill twice.
For those agents the double render is invisible to the usage surface (one id → one row) and
unavoidable in the prompt (the BM25 dedup cannot apply).

---

## Surfaces used (all read-only)

`instances` (`.metadata`), `skills`, `skill_bank`, `skill_usage_records`, `skill_ab_tests` (schema
only), `checkpoint_blobs` (`channel='messages'`, msgpack, decoded offline with a throwaway decoder in
`/tmp`), `/home/nea/agents-ensemble/releases/state.json` (release pointer), git objects
(`git diff v0.32.3..HEAD` on the 5 skill/context files; `git tag --contains d9172c718`).

## Honest gaps

* The msgpack decode used a purpose-built minimal decoder (no `msgpack` module in the venv); it
  parsed the `messages` channel structure (class path, kwargs, `additional_kwargs.context_kind`) and
  the byte-length arithmetic closes, but it was not cross-checked against langgraph's own reader.
* No live daemon call was made; the double render is proven from **checkpointed bytes + DB rows**,
  not by re-running the agent.
* P1 counts the duplicate at the **render** layer. How many *distinct* turns/instances actually
  received the doubled block is not counted (would need a checkpoint scan across all instances of
  the 9 families) — the 146 figure is the number of project-clones that render the skill twice, not
  a count of observed deliveries.
* No fix was applied and no test was added — probe-only brief.
