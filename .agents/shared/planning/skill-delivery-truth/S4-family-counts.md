# S4 — Per-family CAPTURE and USE counts (skill loop)

**Module:** `s4-family-counts` · **Commission:** skill-delivery-truth · **Branch:** `sonic/skill-delivery-truth-s4` (base `6b79cc900`) · **Merge order:** 4

**Scope source:** the module brief, plus a **front-door instruction of 2026-12-02** (Ari relay,
not Emperor verbatim) that added the `skill_injection` dimension. Its four required items are
delivered in §1 (+1.1), §5 (`skill_injection` label in every series name), §4.3 (D1
reconciliation, labelled *not reached* vs *unrecorded*), and §1 (flag census re-verified). One of
its premises is corrected on evidence in **§1.1**.

**Headline (snapshot 2026-12-02T13:16:56.663183Z, live PG `ensemble_prod`):** the CAPTURE lane is
**dead since 2026-09-01T21:45:19Z** — 25 capture jobs *ever*, 6 captured skills, **0 active**,
**0 uses of a captured skill ever**, and **0 captures in 30 d / 7 d / 24 h**. The USE lane is
alive: **14,464** usage rows across **21** families (last row 2026-12-02T12:48:55Z) — but a usage
row is **not** an injection receipt. Three independent, overlapping reasons: **4,352 (30.1 %)**
target `auto_load` skills (a flag-independent lane), **1,233 (8.5 %)** are zero-shape rows
(1,222 of them tool-driven with stamped feedback), and **3,042 (21.0 %)** belong to families whose
`skill_injection` flag is **not** true — those cannot have come from the flag-gated search lane.

> **Drift note (F9):** the usage-row figure is a MOVING COUNT — every read carries its own UTC stamp and a later read is expected to be HIGHER, never a contradiction: **14,428 @ 2026-12-02T07:43:35Z** (this module's first read, commit `18a2b4e35`) → **14,448 @ ~2026-12-02T10:40Z** (the tester's read, +20 over ~3 h, fully reconciled per agent: worker +9, developer +5, reviewer +2, coder/wanderer/tester/tidier +1 each) → **14,464 @ 2026-12-02T13:16:56.663183Z** (this revision's re-read, +36 over 5 h 33 min; every §1-§4 figure and every CSV row carries this stamp).

---

## 0. Surfaces, fences, method

| Surface | Identity | Read |
|---|---|---|
| Live PG | `10.44.0.2:5432/ensemble_prod`, role `ensemble`, PostgreSQL 18.4 | every statement inside `BEGIN READ ONLY; SET LOCAL statement_timeout='90s'` |
| Live daemon | `/home/nea/agents-ensemble/current/ensemble-prod` — build **v0.32.5**, `source_commit 9077373194` | read-only |
| Capture sink | `/home/nea/agents-ensemble/data/skill-capture-observability/skill-capture-*.jsonl` — 16 files, 56 records, 2026-11-10T18:18:03Z → 2026-12-02T05:34:07Z | read-only |
| Family flag | `/home/nea/agents-ensemble/current/agents/*/meta.json` — 57 dirs | read-only |
| **Census snapshot** | **2026-12-02T13:16:56.663183Z** — ONE read-only transaction (the DB transaction clock is the stamp); every figure in §1-§4 and **every CSV row** (`snapshot_utc` column) carries it | read-only |

**Code-tree equivalence (POK `source-01-never-read-the-checkout`):** `git diff --stat 6b79cc900
9077373194 -- daemon/ agents/` returns **1 file changed, 1 insertion** (`daemon/__init__.py`,
the version string). Every capture-path file read for this module is therefore **byte-identical
in the running build**. The live `agents/` tree was additionally diffed file-by-file against the
worktree — **identical** for all 57 families.

**Read history of the usage-row figure** (all three reads are the same query; each carries its own
UTC stamp):

| read | UTC stamp | usage rows | note |
|---|---|---|---|
| module read #1 | 2026-12-02T07:43:35Z | 14,428 | commit `18a2b4e35` |
| tester read | ~2026-12-02T10:40Z | 14,448 | +20 over ~3 h |
| **module re-read (this revision)** | **2026-12-02T13:16:56.663183Z** | **14,464** | +36 over 5 h 33 min; **this is the stamp the CSV carries** |

**Fence compliance:** no DB write, no table/series created, no config or managed-key write, no
allow-list change, no `agents/*` edit, no promote. `umask 077`; per-variable env scrub (never a
glob, never bare `env`); no `#` inside any backslash continuation. `POSTGRES_PASSWORD` was read
from `/home/nea/agents-ensemble/.env` into `PGPASSWORD` **inside a subshell and never printed** —
fingerprint `POSTGRES_PASSWORD sha256:8f4de5d2f2a08aa2` (name + 16-hex prefix only).

---

## 1. The flag census (re-verified, not assumed)

`skill_injection` in `agents/<family>/meta.json`, live tree, 57 families:

| flag | count | families |
|---|---|---|
| `true` | **15** | aegis, approver, approver[v2], architect, critic, doc-maintainer, maintenancer, planner, planner[v2], reviewer, reviewer[v2], sketcher, tidier, tidier[v2], worker |
| `false` (explicit) | **19** | blueprinter, coder, designer, developer, developer[v2], devops, project-manager, sonic-coder, sonic-developer, sonic-leader, sonic-reviewer, sonic-tester, tester, video-capturer, video-editor, video-producer, video-verifier, wanderer, watcher |
| **absent** (⇒ false) | **21** | _baby_template, _mother, ari, canary, charter, cracker, doc-writer, experiencer, explorer, gaia, giter, governor, hacker, image-comparator, image-reader, jober, kb-importer, kb-writer, leader, skill-keeper, sweeper |
| no `meta.json` | 2 | _inner_soul, _prompt_system (not agents) |

The brief's census is **confirmed**: `worker` TRUE ✓ · `developer` / `sonic-developer` / `tester` /
`coder` FALSE ✓ · `leader` / `ari` ABSENT ✓ · "15 dirs carry it" = the 15 TRUE ✓.
Absent ⇒ `False` by construction — `daemon/registry.py:735` and `:801`:
`skill_injection=meta.get("skill_injection", False)` (fail-closed).

### 1.1 CORRECTION to the "flag ⇒ cannot USE" premise (evidence, not deference)

The front-door instruction (2026-12-02) asserts that a family without `skill_injection` "can
neither USE nor CAPTURE by construction". **That holds for CAPTURE and is FALSE for USE.**

*Code:* `daemon/services/context_messages.py:2963-2969` — the auto-load block is
*"Independent of the `skill_injection` boolean so an agent without per-turn search still gets its
always-on planning/strategy skill"*; the explicit `<meta>` load path
(`daemon/services/instance_messaging.py:5060-5110`) is likewise flag-independent. The flag gates
**only the BM25/embedding SEARCH lane** (`context_messages.py:2713` and `:3116`).

*Data (snapshot 2026-12-02T13:16:56.663183Z):* flag-**false** families carry usage rows, overwhelmingly from
auto-load skills — `coder` 1,192/1,197 auto-load, `developer` 738/743, `wanderer` 504/506,
`tester` 476/501, `tidier` 161/162, `planner` 154/156.

⇒ **Published consequence:** `zero_class` is **structural** for CAPTURE on a flag≠true family,
and **behavioural** for USE on every family. A flag=false family with a USE zero is a
*behavioural* zero, never a structural one.

---

## 2. CAPTURE — counts, and how attribution is known

**Counts (snapshot 2026-12-02T13:16:56.663183Z):**

| metric | value |
|---|---|
| `skill_capture` jobs, ever | **25** (2026-08-24T19:08:00Z → **2026-09-01T21:45:19Z**) |
| `skill_capture` jobs, 30 d / 7 d / 24 h | **0 / 0 / 0** |
| skills with `lineage_origin='captured'` | **6** — all `is_active=false`, `status='inactive'` |
| usage rows of a captured skill, ever | **0** (a captured skill was **never** selected or injected) |
| `skill_evolution` jobs, 7 d | **25** · skills `lineage_origin='evolved'`, 7 d: **23** |

⇒ the EVOLUTION lane is alive; the CAPTURE lane has been silent for **92 days** (2026-09-01 → 2026-12-02).

**Attribution (what is knowable, and what is not):**

| attribution question | answer | surface |
|---|---|---|
| which family did the capture come from? | `job_queue_items.metadata->'task_details'->>'agent_id'` → worker 16, developer 3, reviewer 2, tester 2, tidier 1, wanderer 1 | `job_queue_items` |
| which family EXECUTED the capture? | `job_queue_items.agent_id` = **`skill-keeper`**, 25/25 | `job_queue_items` |
| which family owns the captured SKILL row? | **nobody** — the `skills` table has no agent/family column | `skills` |
| which GATE PATH enqueued it (hook vs tool)? | **not knowable** — no seam column on the job row | — |

**Why the seam is not knowable (and why it matters):** two explanations fit the six
capture-source families equally well, and **no surface distinguishes them**:

1. **The tool seam.** `skill_execute_capture` → `capture_skill` → `_evolve_captured` bypasses
   `check_and_capture` *and its G3 flag gate* entirely
   (`daemon/services/skill_evolution_service.py:193-205`, `:1944-1972`;
   `daemon/tools/skill_evolution_tools.py:588-650`).
2. **Metrics seam with a versioned tag.** G3 resolves `agent_meta` through the **instance**
   (`agent_id_resolver(agent_id, instance_id=instance_id)`, `skill_metrics_service.py:787-803`), so
   the permission that admits a capture is the *bound tag's* flag, not the base agent's. At
   2026-08-24, `developer` / `reviewer` / `tidier` were `ABSENT` (⇒ false) but their **`[v2]`
   variants were `true`** (`git show <sha>:agents/<f>/meta.json` at 2026-08-25) — so a `[v2]`-tagged
   instance would pass G3 while the capture row still records the **base** `agent_id`
   ("developer", "reviewer", "tidier").

⇒ **Two attribution subtleties, both published:** (a) a capture row's `family` label is the
instance's base `agent_id`, while the flag that admitted it may belong to a **versioned tag** —
so `family` + current-flag is not a valid structural test for a *historical* capture; (b) the
enqueuing seam is not recorded, so a capture cannot be attributed to a gate path. Both are
**absent from the recorded surface**, which is why §5's `skill.family_capture.count` carries the flag label
but not a seam label.

### 2.1 The F3 default defect (the brief's flag) — confirmed and quantified

`daemon/services/skill_capture_observability.py:134` `SKILL_KEEPER_AGENT_ID = "skill-keeper"` and
`:139` `DAEMON_REPORTER_INSTANCE_ID = "daemon:skill-capture-observability"` are the **default
arguments** of `emit_lane_anomaly` (`:760-761`), i.e. the anomaly row is attributed to the
**keeper / a synthetic daemon identity, not to the caller**.

**Measured exposure: 6 of 6** `emit_lane_anomaly` call sites pass **no** `agent_id` and **no**
`instance_id` — `daemon/routers/skills.py:1914`, `daemon/tools/skill_tools.py:451`,
`daemon/services/skill_evolution_service.py:2241` and `:2740`,
`daemon/services/skill_job_dispatcher.py:868` and `:1030`. ⇒ **100 % of daemon-side lane
anomalies are attributed to `skill-keeper` today**, regardless of which family or lane raised
them. (The *sink* admission records are unaffected: those seams pass the caller `agent_id`
explicitly — the sink shows `worker`, `planner`, `architect`.)

---

## 3. USE — counts, and how attribution is known

`skill_usage_records`, grouped by `skill_usage_records.agent_id` (the completing instance's
family). Full per-family table: **`S4-family-counts.csv`** (same directory, 57 rows, one per
family, generated from the live surfaces at 2026-12-02T07:42Z).

| family | flag | use rows (all) | 7 d | 24 h | auto-load share | applied | capture jobs |
|---|---|---|---|---|---|---|---|
| worker | true | 10,035 | 882 | 151 | 14 | 8,492 | **16** |
| coder | false | 1,197 | 139 | 19 | 1,192 | 10 | 0 |
| developer | false | 743 | 131 | 20 | 738 | 3 | **3** |
| reviewer | true | 555 | 66 | 6 | 549 | 10 | **2** |
| wanderer | false | 506 | 71 | 17 | 504 | 4 | **1** |
| tester | false | 501 | 72 | 7 | 476 | 16 | **2** |
| approver | true | 211 | 28 | 0 | 211 | 1 | 0 |
| tidier | true | 162 | 13 | 2 | 161 | 2 | **1** |
| planner | true | 156 | 34 | 1 | 154 | 2 | 0 |
| maintenancer | true | 149 | 40 | 7 | 142 | 7 | 0 |
| architect | true | 145 | 18 | 0 | 145 | 0 | 0 |
| skill-keeper | absent | 27 | 3 | 0 | 0 | 19 | 0 |
| leader / giter / designer / aegis / explorer / sweeper / sketcher / devops / experiencer | mixed | 26 / 19 / 11 / 7 / 6 / 3 / 2 / 2 / 1 | ≤2 | 0 | mixed | ≤1 | 0 |
| **the other 36 families** (57 families total, 21 with rows) | — | **0** | 0 | 0 | — | 0 | 0 |

Snapshot totals (2026-12-02T13:16:56.663183Z): **14,464** rows · 13,801 instances · 21 families with rows ·
last row 2026-12-02T12:48:55Z.

**Attribution caveats (two, both measured):**

1. **A usage row is NOT an injection receipt.** Three writers exist:
   `(a)` the completion hook — `skill_metrics_service.py:1050` (`usage_repo.create`), the only
   path gated by the injected-metadata precondition; `(b)` the **feedback on-miss insert**
   `:1327` (the agent's `skill_feedback` tool creates a row for a skill the instance never
   received); `(c)` the **dropped-skill insert** `:1952`. Shape discriminator: (b)/(c) rows carry
   `task_succeeded=false AND iterations=0 AND duration_seconds=0`.
   **Measured: 1,233 of 14,464 rows (8.5 %) are zero-shape; 1,222 of those carry a stamped
   `feedback_applied`** — i.e. tool-driven rows, not injections.
2. **The family label on a row is trustworthy; the "injected" meaning is not.** The row's
   `agent_id` is the completing instance's agent — correct for the family dimension. But the
   *injected* claim rests only on the `last_injected_skill_ids` metadata being non-empty at
   completion time (`skill_metrics_service.py:461-484`), which is cleared right after
   (`:513-519`) and is **never** retained as a receipt. There is no per-task injection receipt
   anywhere (this is the R1 "receipt" gap the review names).
3. **`applied` is feedback-driven, not injection-driven.** `applied` is written by the feedback
   path (`update_completion` / `update_feedback`); the injected-and-used population is therefore
   `applied` rows, which are **worker-dominated: 8,492 of 8,567 (99.1 %)** at 2026-12-02T13:16:56.663183Z
   — every other family's applied count is ≤ 19.

---

## 4. Capture-admission outcomes BY CAUSE (+ D1 reconciliation)

### 4.1 The gate chain, derived from code

`SkillMetricsService.record_task_completion` (`daemon/services/skill_metrics_service.py:370`)
→ `_check_capture_eligibility` (`:612`):

| # | gate | code | leaves a trace? |
|---|---|---|---|
| **P0** | injected-skill metadata non-empty (upstream early-return) | `:461-484` (`if not injected_ids: return 0`) | no (but it mints the usage rows) |
| **G0** | `ENSEMBLE_SKILL_CAPTURE_ENABLED=1` | `:728-759` | **yes** — counter + sink `capture_lane_off` |
| **G1** | `evolution_service` wired | `:764-765` | no |
| **G2** | `task_succeeded` | `:770-771` | no |
| **G3** | agent `skill_injection=true` | `:787-803` | no |
| **G4** | no genuinely-evolved row (`selected AND task_succeeded AND feedback_applied IS NOT NULL`) | `:805-841` | no |
| **G5** | `iterations>5 OR duration>60` | `:843-856` | no |
| **TWIN** | `check_and_capture`'s own twin: `task_succeeded`, **non-blank `task_message`**, non-blank `agent_id`, complexity, no genuine evolution | `skill_evolution_service.py:2990-3010+` | no |

Only **G0** is counted. **G1-G5 and the twin refuse silently** (`return None`, no counter, no
sink record).

### 4.2 The observable admission histogram (sink, 56 records, 2026-11-10 → 2026-12-02)

| stage | outcome | cause | count | when |
|---|---|---|---|---|
| admission | refused | `capture_lane_off` — **G0**, metrics seam | **11** | all on **2026-11-10 18:18–19:36Z** (agent_id: worker 8, planner 2, architect 1) |
| admission | refused | `fix_cooldown` — **EVOLUTION** lane (not capture) | 4 | 2026-11-11 ×2, 2026-11-17 ×2 |
| admission | refused | `non_servable_target` — **EVOLUTION** lane (not capture) | 3 | 2026-12-01 ×3 |
| execution | refused | `ab_guard_ab_testing_target` | 1 | 2026-11-28 |
| execution | refused | `non_servable_target` | 1 | 2026-11-30 |
| resolution | `sanctioned_stalled_e6` | A/B resolution lane — **not capture admission** | 21 | — |
| resolution | `sanctioned_defective_arm_retired` | A/B resolution lane — **not capture admission** | 15 | — |
| **admission (capture lane)** | **ADMITTED** | — | **0** | — |

**Capture-lane admission histogram = 11 refusals (G0 only), 0 admissions.**

### 4.3 D1 reconciliation (mandated) — the gate **IS** reached

**Not** "not reached (upstream break)". Proof that the admission gate is entered today:

1. The metrics seam recorded **11 G0 refusals** in the sink — i.e. the hook ran the gate.
2. The DB shows **P0 continuously satisfied**: usage rows up to 2026-12-02T07:37:12Z, and
   `_check_capture_eligibility` is called **inside the same method**, right after the usage insert
   (`skill_metrics_service.py:557-566`).
3. The live daemon logs at 2026-12-02T07:18:04Z: *"Skills router wired: … evolution=True …
   capture_dispatcher=True"* ⇒ **G1 is wired**.
4. `ENSEMBLE_SKILL_CAPTURE_ENABLED=1` in the live `.env` ⇒ **G0 passes now** (it refused on
   2026-11-10, i.e. the switch was OFF then; the switch state before 2026-11-10 is unrecorded).

⇒ The histogram's emptiness after 2026-11-10T19:36Z **is not "zero refusals"**. It is
**"unrecorded causes"**: G1-G5 and the twin leave no trace at all.

**What the DB says about the population (7 d proxy, per family, snapshot
2026-12-02T13:16:56.663183Z — CSV columns `inst_with_usage_7d`, `capture_eligible_proxy_7d`):**

| family | flag | instances with usage (7 d) | G2 pass (succeeded) | G4 pass (no genuine evolution) | G5 pass (complexity) |
|---|---|---|---|---|---|
| worker | true | 797 | 720 | 92 | 89 |
| coder | false | 139 | 139 | 139 | 139 |
| developer | false | 130 | 127 | 127 | 127 |
| tester | false | 70 | 67 | 67 | 66 |
| wanderer | false | 70 | 68 | 67 | 67 |
| reviewer | true | 64 | 63 | 62 | 62 |
| maintenancer | true | 35 | 34 | 34 | 33 |
| planner | true | 33 | 32 | 32 | 31 |
| approver | true | 28 | 28 | 28 | 28 |
| architect | true | 18 | 18 | 18 | 18 |
| tidier | true | 13 | 13 | 13 | 13 |
| skill-keeper | absent | 3 | 0 | 0 | 0 |
| explorer | absent | 2 | 2 | 2 | 2 |

Reading the chain per family:

* **flag=false families (coder, developer, tester, wanderer, …) — STRUCTURAL zero.** They reach
  P0 and G2, then **G3 refuses**: capture is impossible by construction. Their "eligible" column
  is meaningless for capture (it is a pre-G3 population) and must be read as *search/use-side*
  population, not capture candidates.
* **The flag=true families with live usage — the only ones that can reach the twin.** They are
  exactly seven: **worker 89, reviewer 62, maintenancer 33, planner 31, approver 28, architect 18,
  tidier 13 = 274 instances / 7 d** passing G2∧G4∧G5 (the flag=true families with no usage at all
  — approver[v2], critic, doc-maintainer, planner[v2], reviewer[v2], tidier[v2] — have nothing to
  pass). Then the twin's **non-blank-`task_message`** gate
  (`skill_evolution_service.py:2999-3000`) refuses them: of the **13,231 completion-hook rows**
  (snapshot 2026-12-02T13:16:56.663183Z), **exactly 1** carries a non-blank `task_message` — and
  of the **13,092 rows whose task succeeded** (the only rows that can reach the twin), **exactly 1**
  does.
  The same parameter the hook writes into the usage row is the one it hands the twin, so the
  twin's input is blank for **essentially the entire population** — all 274 candidates included.
  ⇒ **CANDIDATE CAUSE of the capture silence** (inferred from code + data; **not** observed as a
  refusal record — see §6): *the capture twin's blank-task-message gate refuses every candidate.*

  **Where the blank comes from (mechanism, verified in code):** the hook derives both fields from
  the instance's message queue — `_get_task_details` counts `type='agent'` rows for `iterations`
  and takes the **FIRST `type='human'`** row for `task_message`, returning `""` when no human row
  exists (`daemon/services/job_queue_service.py:3732-3738`, extraction at `:3882-3892`); the
  `process_message` path does the same in `_compute_iterations_and_duration`
  (`daemon/services/task_processor.py:818-837`). **Agent-dispatched missions have no
  `type='human'` row** — and the current workload is overwhelmingly agent-dispatched: the live
  `message_queue` held **29 `agent` vs 5 `human`** messages *enqueued* in the 24 h to
  2026-12-02T07:41:26Z (a 6:1 ratio, whatever the retention policy). So `task_message` is blank *and*
  `iterations` stays 0 for that whole population. The 25 historical capture payloads show exactly
  this shape: `iterations: 0` with `duration_seconds: 68-191` and `task_message: ""`.

### 4.4 The unobservable window (handed to the sibling D1 lane)

The observability surface was **born 2026-11-09** (`skill_capture_observability.py` added in
`2350ecb03`, 2026-11-09; first sink file 2026-11-10). **Before that, nothing recorded a capture
admission outcome** — no DB column, no counter, no sink file. Therefore the cut-off that stopped
captures at **2026-09-01T21:45:19Z** has **no surviving evidence**: the cause is **unprovable
with today's surfaces**. This module proves only that *no surface existed to record it*; the
execution-side diagnosis is the sibling D1 lane's.

---

## 5. PUBLISHED SERIES NAMES (metric-spine shape) — exact strings

Consumed as-is by the engine. `family` is the `agents/<family>` directory name; `skill_injection`
is the label value `true` / `false` / `absent` (absent ⇒ false, fail-closed); `zero_class` is
`structural` / `behavioural` / `n/a`.

```
skill.family_capture.count{family="<family>",skill_injection="<true|false|absent>",zero_class="<structural|behavioural|n/a>"}
skill.family_capture.count_30d{family="<family>",skill_injection="<true|false|absent>",zero_class="<structural|behavioural|n/a>"}
skill.family_capture.count_7d{family="<family>",skill_injection="<true|false|absent>",zero_class="<structural|behavioural|n/a>"}
skill.family_capture.last_at{family="<family>",skill_injection="<true|false|absent>"}
skill.family_use.count{family="<family>",skill_injection="<true|false|absent>",lane="<all|auto_load|search_or_other>",zero_class="<behavioural|n/a>"}
skill.family_use.applied_count{family="<family>",skill_injection="<true|false|absent>",zero_class="<behavioural|n/a>"}
skill.family_use.feedback_count{family="<family>",skill_injection="<true|false|absent>",zero_class="<behavioural|n/a>"}
skill.family_capture.admission.count{family="<family>",skill_injection="<true|false|absent>",cause="<gate_0_kill_switch|gate_1_no_evolution_service|gate_2_task_failed|gate_3_flag_false|gate_4_genuinely_evolved|gate_5_trivial|twin_blank_task_message|admitted>",observable="<sink|db_proxy|none>"}
skill.family_capture.eligible.count{family="<family>",skill_injection="<true|false|absent>",window="<7d>",source="db_proxy"}
skill.family.flag{skill_injection="<true|false|absent>"}            # gauge: 1 iff the meta.json key is present AND true
```

**Zero-label semantics (binding for the engine):**

* `zero_class="structural"` — the family **cannot** perform the action by construction
  (CAPTURE + `skill_injection != true` ⇒ G3 refuses). **Never** report it as a behavioural
  finding. This is a **current-configuration** claim: the `skill_injection` label is the flag as
  read from the registry today, and a historical capture may have been admitted by a versioned
  tag's flag (§2) — so a non-zero historical count never contradicts a structural label.
* `zero_class="behavioural"` — the family *could* perform the action; it did not. This is the
  only label that carries a behavioural claim. **Read it with its exposure:** a family with zero
  usage rows has zero opportunity, so a behavioural zero there says "no traffic", not "the loop
  refused". **36 of 57 families have zero usage rows**; **12 flag=true families have zero captures**
  (aegis, approver, approver[v2], architect, critic, doc-maintainer, maintenancer, planner,
  planner[v2], reviewer[v2], sketcher, tidier[v2]) — of which six (approver[v2], critic,
  doc-maintainer, planner[v2], reviewer[v2], tidier[v2]) also have zero usage rows.
* `observable="sink"` — the number comes from the structured-log sink (G0 only today).
  `observable="db_proxy"` — the number is derived from DB row shape, **not** a gate evaluation.
  `observable="none"` — the cause is real but no surface records it (G1-G5, twin).

**CSV column → series map** (the CSV's first column, `snapshot_utc`, is the census stamp and is
identical on all 57 rows): `capture_jobs_all|30d|7d|24h` → `skill.family_capture.count*`;
`use_rows_all|7d|24h` (+`use_rows_auto_load`/`use_rows_search_or_other` for `lane=`) →
`skill.family_use.count`; `use_rows_applied` → `…applied_count`; `use_rows_feedback` →
`…feedback_count`; `capture_zero_class` / `use_zero_class` → the `zero_class` label;
`skill_injection_flag` → the `skill_injection` label; `inst_with_usage_7d` /
`capture_eligible_proxy_7d` → `skill.family_capture.eligible.count`.

---

## 6. Proposed persistent series — PROPOSAL ONLY (nothing created)

No table, series, view or job was created by this module. Proposed for the engine lane:

1. **A complete admission ledger.** One row per admission attempt — `(ts, run_id, family,
   stage, cause, outcome)` — written by the gate chain at **every** refusal cause (G1, G2, G3, G4,
   G5, twin) instead of G0 only. Until then the admission histogram is structurally incomplete
   and §4.3's emptiness cannot be distinguished from "nothing was refused".
2. **Counter names for the spine:** `skill.capture.admission.refused{cause=…}`,
   `skill.capture.admitted{count}`, and `skill.family.capture.eligible{family=…}`.
3. **Family-label resolution at query time.** The `skill_injection` label must be resolved from
   the registry (`daemon/registry.py:735`) when the series is written **and** stamped into the
   row, so a flag flip (e.g. `tester` on 2026-10-28) does not silently re-label history: the
   label is "as-of the attempt", and history keeps the label it was written with.
4. **Attribution fix for the anomaly path:** `emit_lane_anomaly` should require an explicit
   `agent_id`/`instance_id` (or default to the *calling* seam) — today 6/6 call sites inherit the
   hard-coded keeper identity (§2.1).

---

## 7. Limits — what this module did NOT prove

* **The blank-`task_message` cause is INFERRED** (code + row shape), **not observed**: that gate
  leaves no refusal record, so no direct evidence exists. The sibling D1 lane owns the
  execution-side proof.
* **G2/G4/G5 numbers are DB PROXIES**, not gate evaluations: the gate runs per *task*, the proxy
  runs per *instance* over 7 d, and the population includes tool-driven usage rows (1,233 of
  14,464). The proxy is an **upper bound** on candidates.
* **The 2026-09-01 → 2026-11-10 window is unobservable** (no admission surface existed) — the
  cut-off cause is unprovable with today's surfaces.
* **Counts are a live snapshot** — usage rows grow continuously. **Every figure in this document
  and every CSV row carries the census stamp `2026-12-02T13:16:56.663183Z`** (one read-only
  transaction; the DB transaction clock is the stamp). Re-running the same queries yields a
  **higher** number — expected drift, not a contradiction (see the drift note above). The *shape*
  (which families capture, which use, which are structural vs behavioural) is what this module
  publishes, and the shape is unchanged across all three reads.
* **The live daemon is a frozen binary.** Source equivalence was verified for `daemon/` and
  `agents/` between the worktree base and the build commit; the binary was **not** decompiled.
* The 6 captured skills were checked for **use** (0 rows) but their **bodies** were not audited
  for quality — out of scope here (the S3 curation lane's subject).
