# Independent Base-Side Evidence Pack — Front-Door Job/Mission Tool-Loss Cure

**Date:** 2026-12-23
**Role:** Independent verifier (read-only + scratch-only; no fix, no commits)
**Base under test:** `2e45d516bdc88265c8db96a4d95e6b4f8572abf5` (tag v0.32.139)
**Lane worktree (never read/written/checked out):** `/home/nea/ensemble-src-wt-jobtool-loss`
**Developer harness:** NOT reused — every measurement below was built independently from `git archive` of the base commit.

## Provenance / fences

| Leg | Instance | Skill | Scratch tree |
|---|---|---|---|
| A — facts F1–F7 | `b0ac1c26-eb5b-4001-ab3c-45384ddcc734` | none (infra) | `/home/nea/scratch-tester-base/A-base` |
| B — L1–L4 | `83de3e2d-d0e2-452e-a395-5de3c1c63df5` | `test-pack-execution` | `/home/nea/scratch-tester-base/B-l1l4` |
| C — L5–L6 + reconciliation | `b83e531b-1063-49d5-a2a7-12229a369ed7` | `test-pack-execution` | `/home/nea/scratch-tester-base/C-l5l6` |

- Materialization: `git archive 2e45d516bdc… | tar -x -C <scratch>` — read-only on the shared repo; **never a checkout**. Three separate scratch dirs ⇒ parallel legs could not race.
- **Editable-install leak defeated.** `/home/nea/ensemble-src/.venv/lib/python3.13/site-packages/_editable_impl_ensemble.pth` appends the **foreign worktree** `/home/nea/ensemble-src-wt-integrate-els-wire-pack` to `sys.path`. Every leg stripped `ensemble-src-wt-*` from `sys.path`, prepended its own scratch tree, printed `module.__file__` per module, and asserted the prefix. **0 FENCE-FAIL lines** across all runs (C: 585 distinct modules; B: `fence_failures: []`).
- No writes to any worktree or the shared working tree; no commits; no live daemon/DB contact; port 8088 untouched; no credential reads; no bare `env`; `PYTHONDONTWRITEBYTECODE=1`; `ENSEMBLE_PYTEST_SCRATCH_ROOT` redirected outside all worktrees.

## VERDICT: root cause **CONFIRMED** — exposure claim **PARTLY**

The developer's diagnosis is **correct in mechanism and in every per-agent loss count**, and is now corroborated by two independently-built harnesses (B and C) plus a source-facts leg (A). The claim that is **not** correct as stated is the *exposure census*: it undercounts by one directory and mislabels a registry count as a file-defined count.

---

## L1 — Original symptom RED at base, on the resolved surface

ari resolved name set, boot-window construction state (four gating attributes unwired):

| state | resolved | lost | gained |
|---|---|---|---|
| wired | **166** | — | — |
| unwired | **140** | **26** | **0** |

Machine-checkable (`l1_assert.py` exits 0 only when RED reproduces *and* the control is green):

| assertion | unwired | wired control |
|---|---|---|
| all declared job tools present | **FAIL — absent 22** | PASS — 0 |
| all declared mission tools present | **FAIL — absent 3** | PASS — 0 |
| all declared mission-watch tools present | **FAIL — absent 1** | PASS — 0 |
| other families absent | **0** | 0 |

Exact absent names:

- **JOB (22):** `dlq_list, dlq_replay, job_answer, job_cancel, job_continue, job_create, job_delete, job_get, job_inject, job_list, job_messages, job_pause, job_progress, job_restore, job_resume, job_retry, job_tree, list_watched_jobs, queue_create, queue_list, queue_update, unwatch_job`
- **MISSION-CLASS (3):** `await_mission, get_mission, list_missions`
- **MISSION-WATCH (1):** `watch_mission`
- **OTHER FAMILIES (0)**

**Silence CONFIRMED:** the ari unwired construction emitted **0 WARNING/ERROR** records. The only trace is a DEBUG filter-count line (`Filtered tools for ari: 237 → 140`), invisible at default log level.

---

## L2 — Independent fleet census

**Directory census (B):** 59 dirs under `agents/` · **57 with `meta.json`** · 56 registry-eligible.
**Corroborated (C):** **52 file-defined + 5 tagged = 57**; `registry.list_all()` = **51**.

`registry.list_all()` returns `self._agents` + customs only (`daemon/registry.py:1264-1285`); the 5 tagged versions live in `_versioned_agents`, and `_baby_template` is `SKIP_DIRS`-skipped (`registry.py:893`). So `list_all()` misses 6 identities.

### (a) Mismatches at the fully-wired state: **EMPTY**
All 57 dirs: every declared allow/deny entry resolves to a live tool. 0 agents with a declared-but-unresolved tool.

### (b) Exposed set with boot-window boundaries

| agent dir | wired | unwired | lost | job | mission | watch |
|---|---|---|---|---|---|---|
| `_baby_template` | 188 | 160 | 28 | 24 | 3 | 1 |
| `watcher` | 188 | 160 | 28 | 24 | 3 | 1 |
| `ari` | 166 | 140 | 26 | 22 | 3 | 1 |
| `jober` | 77 | 51 | 26 | 22 | 3 | 1 |
| `futurer` | 52 | 44 | 8 | 8 | 0 | 0 |
| `leader` | 106 | 104 | 2 | 2 | 0 | 0 |
| `sonic-leader` | 55 | 53 | 2 | 2 | 0 | 0 |

**7 dirs job-family exposed; 4 dirs mission-family exposed. All other 50 dirs lose 0.**
Reproduced exactly — totals, family split and lost-name lists — by both B and C.

### (c) Independent window derivation (B and C, from source; no developer number imported)

- **Window OPENS** at `InstanceManager.__init__`: three job attrs `None` at `daemon/manager.py:2591-2593`; **`_mission_resolver` has no `__init__` assignment at all** — the attribute is *absent*, not `None`.
- **Job window CLOSES at `daemon/api.py:3871`** (`set_dead_letter_service`) — the **last** of the three attributes `create_job_tools_if_available` requires. Not `api.py:2390/2391` where the queue services are wired.
- **Mission + mission-watch windows CLOSE at `daemon/api.py:5479`** (`manager._mission_resolver = …`). `3871 < 5479` ⇒ **the mission window is strictly the longer one.**
- **Surface construction:** `daemon/services/instance_lifecycle.py:4998` (restore) / `:2189` (spawn) → `create_instance_tools(...)`; bound into the LLM at `daemon/graph.py:15982` (`tools=tools,`); cached in `manager.instances` (`:5171`).
- **Reachable because restore is LAZY:** `instance_lifecycle.py:4669` — `get_instance()` cache-miss → `_restore_instance` → `create_instance_tools`. A cold load anywhere between manager construction and `api.py:5479` builds a short surface.
- **Sticky because RUNNING is never swept:** TTL sweep releases only `COMPLETED/ERROR/TERMINATED/FAILED/PAUSED` (`manager.py:9283-9289`); LRU cap never evicts active entries (`manager.py:8555+`, `active_count >= max_entries` ⇒ evicts nothing). `INSTANCE_CACHE_TTL_HOURS=6`, `INSTANCE_CACHE_MAX_ENTRIES=64`.

---

## L3 — Count check

- **ari's true loss = 26 = 22 job + 3 mission-class + 1 mission-watch.** The developer's "22 job + 4 mission" is **CONFIRMED at the category level** — their 4 is the runtime category `mission` (3 mission-class + `watch_mission`), and 22 + 4 = 26.
- **"No other tool family exposed" — CONFIRMED.** ari spans **40 runtime categories**; **38 are stable** across both states; `other_absent = 0` for every exposed agent. B and C independently agree.
- 🔴 **Precision the fix must not miss:** `watch_mission` comes from a *separate factory* (`create_mission_watch_tools_if_available`) but registers under the **`mission` category**. A fix or gate scoped to the mission-*class* factory alone leaves `watch_mission` exposed.

---

## L4 — Negative-control inventory

- **Declaration-based** (effective allow names no job/mission category or tool): **52 dirs** — `developer` **is** among them (allow: `instance, bash, proc, filesystem, time, self, help, image, image-gen, knowledge, mcp, context, shared_meta_kv, service, pok, nest-report, project_future`).
- **Resolution-based** (resolve ZERO job **and** ZERO mission): **50 dirs, violations = 0**, verified in BOTH states:

```
_mother aegis approver approver[v2] architect ba blueprinter canary charter coder
cracker critic designer developer developer[v2] devops doc-maintainer doc-writer
experiencer explorer gaia giter governor hacker image-comparator image-reader
kb-importer kb-writer maintenancer planner planner[v2] project-manager reviewer
reviewer[v2] sketcher skill-keeper sonic-coder sonic-developer sonic-reviewer
sonic-tester sweeper tester tidier tidier[v2] video-capturer video-editor
video-producer video-verifier wanderer worker
```

**Post-fix negative-control contract:** these **50** must resolve **zero** job/mission tools in **both** states. (52 − 50 = `ari`, `jober` — which declare the families — plus `_baby_template`.)

---

## L5 — Base red set (the six absence-posture tests)

| file | nodes | pass | fail | err | rc | status |
|---|---|---|---|---|---|---|
| `tests/e2e/test_p2_8_list_instances_consumer_pin.py` | 6 | 1 | 0 | 5 | 1 | **NOT-RUNNABLE-IN-FENCED-SCRATCH** |
| `tests/job_queue/test_watcher_loss_terminal_strand.py` | 26 | 26 | 0 | 0 | 0 | PASS |
| `tests/job_queue/test_watcher_loss_terminal_strand_gap.py` | 13 | 13 | 0 | 0 | 0 | PASS |
| `tests/test_council_tools.py` | 28 | 25 | **3** | 0 | 1 | FAIL |
| `tests/test_governor_recursion_acceptance_walk.py` | 16 | 16 | 0 | 0 | 0 | PASS |
| `tests/test_governor_integration.py` | 25 | 9 | **16** | 0 | 1 | FAIL |

🔴 **19 base reds, ALL pre-existing debt, NONE in the job/mission family.** They must be **subtracted**, not attributed, in the base-vs-tip comparison:

- **council (3)** — `manager.spawn_instance.assert_called_once_with(...)` at `tests/test_council_tools.py:237`; production passes an extra `dispatch_intent=` kwarg (`daemon/tools/instance.py:4416`). Archaeology: `54f85677d` (2026-11-28) is the only commit adding it; `git log -S dispatch_intent -- tests/test_council_tools.py` is **empty**.
- **governor (16)** — `VisionModelNotAllowedError: compare_images: 'vision' model is missing from config.llm.allowed_models` (`daemon/tools/compare_tools.py:1187` ← `create_instance_tools:7749`). Environment-independent — the test hardcodes `allowed_models` at `tests/test_governor_integration.py:101/106` without `'vision'`.
- **p2_8** — needs live PostgreSQL at `localhost:5432` **plus** `PG_TEST_PASSWORD` (`tests/helpers/pg_test_credentials.py:90`). Socket guard refused 5432; live DB never contacted. **This file cannot be base-measured in a fenced scratch — it needs a real gate environment.**

---

## L6 — Empty-allow / auto-grant cross-check

**Rule CONFIRMED** (`daemon/tools/instance.py:597-607`): empty-allow ⇒ union of **non-privileged** categories; privileged categories are `continue`d out of the default universe and require an explicit `tools.allow` entry naming the category or one of its tools. Non-empty-allow branch (`:608-615`) admits only what is declared. Privileged set = `PRIVILEGED_TOOL_CATEGORIES` (`_tool_registry.py:532`, 25 entries); `_strip_privileged_category_tools` at `:8217`; `expand_allow_for_innate_skills` (`:217-262`) never expands privileged categories.

**Empirical:** 1 empty-allow (`watcher`), 56 non-empty, 57 dirs.
- Check 1 — non-privileged category auto-granted to a non-empty-allow agent: **0 violations**.
- Check 2 — the empty-allow agent mis-granted: **0 privileged leaks, 0 non-privileged drops**.
- Check 3 — **WIRED steady state: 0 mismatches across all 57.** UNWIRED mismatches are all race-explained; **NON-RACE mismatches = 0.**

---

## Independent findings NOT in the developer's claim

1. 🔴 **`_baby_template` is registry-absent ⇒ it OVER-GRANTS.** It carries a `meta.json` declaring only `["knowledge","mcp","context","shared_meta_kv","pok","nest-report"]`, but `_apply_tool_filter` takes the `agent_meta is None` path (`daemon/tools/instance.py:8281-8285`), so it **inherits the entire non-privileged universe**, ignoring its declared allow entirely. That is why it resolves 188 and loses 28. This is a **separate latent over-grant defect**, not part of the race.
2. 🟠 **Phantom category literals.** When a category is unregistered, `resolve_tool_filter` (`:611-615`) admits the **bare category name as if it were a tool name**. This is why a name-level diff is blind: it reports `job`/`mission` as present tools, and admits literally-named tools (`job_inject`, `job_messages`, `job_progress`, `job_tree`) whose objects were never constructed.
3. 🟠 **`_mission_resolver` has no `__init__` assignment** — it is a bare late-bound attribute (`api.py:5479`). `getattr(manager, '_mission_resolver', None)` yields `None` for the entire pre-`5479` span.
4. 🟠 **The job family gates on THREE attributes, not four**; mission-watch gates on two. "Four attributes" is the union, not any single factory's requirement — and the three job attributes are wired at *different* positions (`2390/2391` vs `3871`).

---

## Claim adjudication

| Developer claim | Verdict | Evidence |
|---|---|---|
| Symptom: ari loses ALL job + ALL mission; other families stay | **CONFIRMED** | L1: 22 job + 3 mission-class + 1 watch lost, 0 other |
| Silent, no grant error logged | **CONFIRMED** | 0 WARNING/ERROR; DEBUG-only trace |
| Root cause = boot-order construction race, not resolution defect | **CONFIRMED** | A F1–F5 + two independent harnesses |
| Three factories fail open `[]` with ZERO logging | **CONFIRMED** | `instance.py:2776/2780`, `:2822`, `:2858`; no logger on any fail-open path |
| Gating attributes: the four named | **CONFIRMED as the union** | job = 3 of them; mission-watch = 2; `_mission_resolver` not in `__init__` |
| Surface built at `:4998`/`:2189`, bound `graph.py:15978-15982` | **CONFIRMED — line numbers accurate, no drift** | A F4 |
| Cached in `manager.instances`; TTL sweep + LRU skip ACTIVE | **CONFIRMED** | `manager.py:9283-9289`, `:8555+` |
| ari/jober lose 22 job each | **CONFIRMED** | 22 + 4 = 26 |
| watcher 24 | **CONFIRMED** | 24 job + 3 + 1 = 28 |
| futurer 8 | **CONFIRMED** | 8 job, 0 mission |
| leader/sonic-leader 2 (`job_pause`/`job_resume`) | **CONFIRMED** | declared **literally**, not via the `job` category |
| No other tool family exposed | **CONFIRMED** | 38 of 40 categories stable; `other_absent = 0` |
| "6/57 agents lose job tools; 3/57 lose mission" | **PARTLY** | measured **7** dirs job / **4** dirs mission (the +1 each is `_baby_template`); registry-level 6 and 3 are right, the **denominator/numerator are off by the template dir** |
| "51 file-defined + 5 tagged = 56" | **REFUTED (off by one)** | **52 file-defined + 5 tagged = 57**; `list_all()`'s 51 is `52 − _baby_template` — a registry count mislabeled as file-defined |
| `registry.list_all()` under-counts | **CONFIRMED** | misses `_baby_template` + all 5 tagged = 6 identities |

---

## Gate / fix-scope requirements (from the evidence, not from preference)

1. **Regression gate must diff wired-vs-unwired resolved sets over all 57 agent dirs.** A gate keyed on "who declares the `job`/`mission` CATEGORY" would miss **4 of the 7** exposed surfaces: `watcher` (empty allow), `_baby_template` (registry-absent), `leader` and `sonic-leader` (literal-name declarers). C's leg-1 "3 agents" was exactly this blind spot and was corrected to 7.
2. **Count `watch_mission` inside the mission family.** It is a separate factory but registers under the `mission` category.
3. **Do not reason the window from the queue-service wiring.** The job window closes at `api.py:3871`, the mission window at `api.py:5479` — the mission window is strictly longer.
4. **Negative-control contract:** the 50 listed agents must stay at **zero** job/mission in **both** states.
5. **Subtract the 19 pre-existing L5 reds** before any base-vs-tip comparison; `p2_8` needs a real gate environment.

## Open questions for the orchestrator

1. **Regression-gate scope** — 7 exposed surfaces (required, else `watcher`/`_baby_template`/`leader`/`sonic-leader` ship unprotected) or 3 category declarers (insufficient)? I recommend 7. I will validate against 7 unless told otherwise.
2. **`_baby_template` over-grant** — it is registry-absent and therefore inherits the full non-privileged universe regardless of its declared allow. In scope for this commission, or a separate hygiene item for the fix owner? I have recorded it as a distinct defect either way.

## Artifacts

- `A-base`: F1–F7 facts with file:line + verbatim quotes
- `B-l1l4`: `EVIDENCE.md`, `harness.py`, `analyze.py`, `l1_assert.py`, `out/{import_proof.json, families.json, census_raw.json, census.csv, analysis.txt, l1_assertions.json, harness_run.txt}`
- `C-l5l6`: `_fence/out/{L5_base_red_set.csv,json, L6_audit_report.json,txt, L6_resolved_diff.json, L6_exposed_set.json, L5-0{1..6}-*.log}`, `_fence/{l6_resolved_diff.py, r2_decompose.py, r2_reconcile.py, r2_discriminator.py, r2_matrix.py}`

**Not committed** — per the leg's no-commit constraint; this file awaits the standard leader sweep.
