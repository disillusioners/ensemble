# Phase 1 — Dark-switch registry + surface census: the verified inventory, the accuracy statement, and the per-type read methods

**Amendments:** `architecture-recommendation.md` AMD-n applies to this phase; where this body and an amendment disagree, the amendment wins.
**Depends on:** **nothing** — a ROOT (as are P2, P3 and P4: the plan carries NO edges among the first four — see `plan-overview.md` §4's edge rule).
**Parallel with:** **P2, P3, P4** — all four are roots. **P2 and P5 consume P1's outputs: a FEED, not an edge** (they start against P1's DECLARED shapes).
**Feeds:** P2 (the report's **first section** — the registry), P3 (the population the cost rollup is
computed over), P4 (the carrier census), P5 (the registry's own attach).
**Companion artefact:** `dark-switch-registry.md` — the SEED registry. This phase turns the seed into
a **computed** registry with per-type read methods and a **census with an accuracy statement**.

**Section map (sibling skeleton → this plan):** the skeleton runs 1 Objective · 2 Scope ·
3 Decisions · 4 Task decomposition · 5 Effort · 6 Fences · 7 Dependencies · 8 Parallelism ·
9 Risks · 10 Acceptance gates. This plan inserts **§3 (the per-type read methods)** and
**§4 (the surface census)** — both mandated by the commission — ahead of the Decisions table, so
the skeleton sections shift to 5–12. The §8 Fences, §10 Parallelism and §12 Acceptance gates keep
the skeleton's shape exactly.

**Tree:** `/home/nea/ensemble-src-wt-learning-engine` · branch `feature/learning-engine` · base
`4bf02c122a901333321b704fd7abe1b8ebcfac0b`.

---

## Authority

- The commission came from the FRONT DOOR (Ari) on the Emperor's STATED GOAL. The Emperor's words are credited ONLY where an in-tree artifact attributes them, or where a passage is explicitly marked EMPEROR VERBATIM; everything else is a front-door instruction.
- Front-door instructions are credited as such. Quoted lines that reach this lane through the front door are credited as **QUOTED BY THE FRONT DOOR**.
- Review content is cited as **"review finding, relayed"**. Probe content is cited as **"probe finding, relayed"**. Neither is upgraded to a code fact.
- Board items / POK rows / plan documents are cited with THEIR OWN stated provenance; never upgraded.
- Every code anchor in this document was read **in the worktree** `/home/nea/ensemble-src-wt-learning-engine` @ `4bf02c122a9`. `/home/nea/ensemble-src` sits detached at `bf4bfde6e720` and yields **false contradictions** — it is not a cross-check source.
- Where a claim is live-DB or live-pid state, it is labelled **"probe finding, relayed"** and is NOT verified by this lane.

---

## 1. Objective

Build **the registry + the surface census as DATA with per-type read methods**, so that the report's
first section is **computed, not asserted** — and so that **the registry reports ON ITS OWN
ACCURACY**.

Three properties the deliverable must have, and the reason each one exists:

1. **COMPUTED, NOT ASSERTED.** Every value in the registry is produced by a **named read method**
   against a **named surface**, and every count is emitted as a **4-tuple**
   `(value, method, coverage, timestamp)` — never as a bare number. The commission's four censuses
   disagree *by method*; a bare number cannot carry the disagreement, so a bare number is the defect.
2. **THE REGISTRY REPORTS ITS OWN ACCURACY.** Every registry row carries a verification state
   (`verified-at-read-site` / `inferred` / `not-verified`) and a read-site anchor. The registry
   carries a **self-audit row**: how many instances were verified at their read site versus
   inferred. An unverified row is **never** silently counted as an off switch.
3. **THE LOAD-BEARING INVARIANT: A SWITCH WHOSE READ SITE IS DARK IS DARK, NOT OFF.** The declared
   value is not evidence of behaviour (house POK row `switch-01-declared-value-is-not-behaviour`).
   The registry reads the **effective** value **at the read site**.

The phase's real output is a **registry artifact** (a machine-readable row set) plus a **census
artifact** (a row set with a 4-tuple on every count) plus a **self-audit block**. The prose report
is P2's job; P1 supplies its first section as data.

---

## 2. Scope

### 2.1 In

- **The registry schema** — one row per instance, with the columns: `instance_id` · `declared_at`
  (file:line of the declaration) · `read_site` (file:line of the effective read) · `read_method_id`
  (a key into the read-method table) · `reachable` (bool) · `observed_default` · `effective_value`
  · `effective_state` (`on` / `off` / `dark` / `unknown` / `not-applicable`) · `has_gate` (bool) ·
  `provisional_subtype` · `fix_class` · `verification_state` · `confidence` · `what_it_would_enable`
  · `what_it_costs` · `what_depends_on_it` · `not_verified` **· PLUS the seven named columns below (AMD-12)**.
- **The per-type read methods** (§3) — the heart of the phase.
- **The surface census** (§4) — a direct table read across every source, with the dedup key and the
  alias table.
- **The dedup key + alias table.**
- **The accuracy statement** — the shape of it, and the self-audit row.
- **The `(value, method, coverage, timestamp)` emission rule** — the registry's and census's
  contract.
- **The two registry metrics** with their stated denominators.


**THE SEVEN NAMED COLUMNS (AMD-12) — one row per column; the DECLARATION/READ-SITE split is the
load-bearing part:**

| column | type | meaning | side | rationale (one line) | declared by |
|---|---|---|---|---|---|
| `declared_value` | str | the value as the DECLARATION states it, captured at declaration time | **DECLARED** | a read-time value would collapse the very disagreement `agreement` exists to detect — the declared side must be RECORDED, not re-read | **T1.1** |
| `declared_read_method_id` | str (key into the §3 method table) | the named, reproducible read method used to read the DECLARED value | **DECLARED** | the declaration side needs its own reproducible read; `read_method_id` already serves the read site, and **one `read_method_id` cannot serve both** (AMD-12) | **T1.1** |
| `agreement` | enum (`agree` / `disagree` / `unreadable`) | whether the declared value and the read-site value agree | **BOTH** (computed once, at validation) | it is the JOIN of the two sides, so it belongs to neither alone — and a declared side that cannot be read is `unreadable`, never `agree` | **T1.1** (the validator) |
| `zero_semantics` | str | what a zero/false/default means for THIS switch (`0 = OFF` vs `0 = UNARMED` vs `0 = DARK`) | **DECLARED** | the off-state's meaning is stated by the declaration (the knob's own docstring) — a read site reads a value, it cannot know what its zero means | **T1.1** |
| `switch_set` | list[str] | the set of switches this mechanism depends on (the multi-switch rule) | **DECLARED** | the dependency set is a property of what the mechanism REQUIRES — declared — not of any one read site | **T1.1** |
| `enabling_sequence` | list[str] | the ORDER in which the enabling steps must be applied | **DECLARED** | the order is an operator-facing instruction that belongs with the declaration, not with a read site | **T1.1** |
| `enabling_actor` | str | WHO performs the enabling step (the actor that flips it) | **DECLARED** | the actor is named at declaration (who owns the flip); a read site reads a value, it does not assign an actor | **T1.1** |

**THE SPLIT, STATED ONCE (AMD-12):** the **DECLARED** side reads with `declared_read_method_id`; the
**READ-SITE** side keeps `read_method_id` (with `read_site`, `observed_default`, `effective_value`,
`effective_state`). **One `read_method_id` cannot serve both** — a row whose two ids are the same
**FAILS** the validator, because it would make the declaration/read disagreement invisible, which is
exactly what `agreement` exists to expose.

### 2.2 Out

- **The report artifact** (P2). P1 supplies the data; P2 renders it.
- **The cost spine** (P3) — including the token ledger (M1) and the stale `MANAGED_KEYS` prose fix
  (`daemon/services/settings_service.py:80`, `:91`, `:228`). P1 **cites** the stale prose as a
  finding; P3 owns the fix.
- **The receipt / consumer** (P4) — the join, the instance_id threading, the N-per-mechanism
  receipts. P1 does not touch `pok_write_gate_ledger`.
- **The engine attach** (P5) — the registry's own scheduled execution. P1 is a library + a CLI-level
  reader; P5 attaches it to the engine.
- **Any change to a switch's value.** P1 **reads**; it never flips. Flipping is the operator's
  decision and is priced by the registry, not performed by it.
- **The metric spine** (the seven slots + the cut list). C10's marker is carried forward verbatim:
  **"TO FILL FROM THE REVIEW'S SPEC — reconcile on relay."** P1 does not define the seven; it only
  guarantees the population they are computed over.

---

## 3. THE PER-TYPE READ METHODS — the heart of the phase

Each method is a **named, reproducible** read. The registry stores **`read_method_id` (the READ-SITE
side) and `declared_read_method_id` (the DECLARATION side)** per row — **two separate ids, because one
`read_method_id` cannot serve both** (AMD-12) — and the method table stores the **exact command or
anchor** for each, so any number in the registry can be re-derived by a third party without asking the
author. **The DECLARED side is a COMPARISON INPUT, never evidence for the effective value** — the
rule below (a declared value is never evidence) still governs the read-site side.

> **THE RULE THAT GOVERNS THIS WHOLE TABLE:**
> **A switch whose READ SITE is dark is DARK, not OFF.** The effective value is read **at the read
> site**, in the process's own resolution order. A declared value, a listing, or a docstring is
> never evidence.

| # | Type | Read method (command / anchor) | The failure mode it avoids |
|---|---|---|---|
| **R1** | **MANAGED_KEYS** (26 entries, `daemon/services/settings_service.py:253`) | Resolve each key by its **FULL dotted path** through the resolver `daemon/services/settings_service.py:1064` `resolve(key, …)`, which returns `{key, value, source, default, env_value, yaml_value, db_override}` with `source ∈ {"db","env","yaml","default"}`. A key not in the registry raises `UnknownManagedKeyError` (`daemon/services/settings_service.py:119-124`) — **that is a LOUD refusal, not an absent value**. DB-tier inputs come from `SettingsService.get_overrides()` (`:1315-1320`), which returns **only registered rows**. | **S6 — key queried by the wrong name reads as absent.** A prefix-dropped key (`semantic_enforcement` for `pok_gate.semantic_enforcement`) is simply **not in `get_overrides()`**, so `overrides.get(short_name)` returns `None` → falsy → **"OFF"**. The registry must (i) always use the full dotted path, and (ii) distinguish *key absent from the registry* (loud) from *key present, value false* (off). |
| **R2** | **DB-only managed keys** (`pok_gate.*`) | `daemon/tools/pok.py:237-266` `read_gate_switches(engine)` → returns `(semantic_enforcement, softmax_tightening)`. The same overrides map as R1, but the **DB-only** keys have `env_var=""`, so the env tier is skipped (**the mechanism is `daemon/services/settings_service.py:1127-1132`; `pok_gate.semantic_enforcement` declares `env_var=""` at `:814+`**). Read the **per-key** value, not the pair, where the row is the unit of analysis. | The DB-only family has **no env tier**, so a reader that only checks `os.environ` will conclude "unset" and then map "unset" to "off" without noticing that the DB row is authoritative. The registry records `source` explicitly so "no env tier" is distinguishable from "off". |
| **R3** | **Project-metadata keys** (`snapshot_create_enabled`) | `daemon/services/snapshot_settings_utils.py:47` `get_snapshot_create_enabled(repo)` — a `project_metadata_records` row keyed to `SYSTEM_DEFAULT_PROJECT_ID` (`daemon/constants.py:663`, key at `:724`). Effective read site: `daemon/tools/snapshot_tools.py:480`. | **S6 again, one layer deeper.** This key is **NOT** in `MANAGED_KEYS` and **NOT** on the `settings:write` managed surface. A registry that only reads the settings surface reports it **ABSENT** — which reads as "no gate" and lands in the wrong denominator of `gated_mechanisms_disabled_fraction`. (House POK row `switch-03-snapshot-create-global`: per-project tuning does nothing.) |
| **R4** | **Env knobs** (`ENSEMBLE_ENGINE_ENABLED` / `ENSEMBLE_ENGINE_SHADOW_MODE` / `SERVICES_*_USE_ENGINE` / `ENSEMBLE_HUSK_RECOVERY_MODE` / `ENSEMBLE_SKILL_EVOLUTION_ENABLED` / `ENSEMBLE_METRICS_ENABLED`) | Read the **daemon process env** (the live pid's environ), **or** the engine **boot posture** log line: `daemon/api.py:4443-4449` — `"engine boot posture: enabled=%s shadow=%s registrations=%d observer specs (execute_fn withheld); use_engine_flags=%s; executable_specs=%s; …"`, where `use_engine_flags` is rendered by `daemon/services/engine/boot.py:246-280` `describe_use_engine_flags` and reports `"all unset (0/N)"` or `SERVICES_A_USE_ENGINE=1, … (2/N)`. `ENSEMBLE_HUSK_RECOVERY_MODE` values: `{"observe","act"}` (`daemon/services/husk_recovery.py:190`). | **Reading a knob from a LISTING** (a settings surface, a config dump, a doc) rather than from the process that resolves it. The env tier **wins** over the managed tier for `limits.metrics_enabled` (`daemon/services/metrics_gate.py:104` vs `:111`), so a managed-surface read alone reports the wrong winner. The boot posture line is the operator-facing truth **and** it names the `SERVICES_*_USE_ENGINE` family explicitly — a listing would not. |
| **R5** | **Install artifacts** (`releases/current/tool-usage-artifacts/*.json`) | Read the **live install** payload: `/home/nea/agents-ensemble/releases/<v>/tool-usage-artifacts/{allowlists.json,tool-weights.json}`. The runtime read site is `daemon/services/tool_usage_digest.py:107` `_artifact_dir()` — frozen ⇒ `Path(sys.executable).parent / "tool-usage-artifacts"` (`:113`); non-frozen ⇒ the repo's `.agents/shared/planning/tool-usage-metrics-p1` (`:114`). The **stage-time derivation** is `scripts/upgrade/stage.sh:503` `_stage_tool_usage_artifacts_generate()` (refusals at `:512`, `:525`, `:529`, `:535`; copy at `:533`; generation at `:534`). | **Reading the artifact from the TREE instead of the INSTALL.** The two differ: the payload is *derived at stage time* from the staged tree, and the tree's committed copy is a different file. A registry that reads the repo copy reports the developer's artifact, not the shipped one. Also: `tool_weights()` (`daemon/services/tool_usage_digest.py:375`) returns `{}` on **any** load failure — so "empty" and "unreadable" are the same output unless the reader checks the file itself. |
| **R6** | **Capability grants** (`agents/<agent>/meta.json` `tools.allow`) | Parse every `agents/*/meta.json` and extract `tools.allow` / `tools.deny` **and** the top-level boolean meta flags. A category name in `tools.allow` maps through the tool registry (`daemon/tools/_tool_registry.py:1628` maps `"skill-evolution"` → `daemon.tools.skill_evolution_tools`). | **Conflating a TOOL CATEGORY with a META FLAG.** `skill_injection` is a **top-level `AgentMetadata` boolean** (`daemon/registry.py:377-380`), read as `meta.get("skill_injection", False)` (`:735`, `:801`) — it is **not** a tool and appears in **zero** `tools.allow` lists across all 55 agent directories (the flag is on 34). A registry that looked for it in `tools.allow` would report "absent" for the wrong reason. (This is exactly the mistake the brief's instance 3 makes — see `dark-switch-registry.md` §4.3.) |
| **R7** | **Code call-site counts** (e.g. the embedding mint hook, the A/B resolution) | Grep-based, with **the grep recorded in the row** so it is reproducible: e.g. `grep -rn "ensure_embedding" --include=*.py .` → definition + prose only ⇒ **zero callers**. | **Counting a definition as a caller.** The mint hook's own docstring says "ZERO callers" and the repository repeats it (`daemon/repositories/pok/repository.py:184`, `:209`, `:1003`, `:1007`) — but only a **grep that returns hits which are all definitions/comments** proves it. Also: **a docstring is not a call site** (the `w5.py:55`/`:179` DOCSTRING-vs-`:205`-real-read case). |
| **R8** | **DB table reads** (the census — §4) | Direct `SELECT` against the named tables, paged to completeness. Never a tool listing. | **The `task_schedule_list` shape**: agent-scoped by default and truncated at the tool layer. See §4.2. |

**Every method records:** the exact command/anchor, the timestamp, the coverage (what it covers and
what it does not), and the resolution tier it observed. A method whose read fails records
`effective_state = "unknown"` — **never** `"off"`.

---

## 4. THE SURFACE CENSUS (C8, binding)

### 4.1 What the census is

A census of **every recurring surface** in the house — the things that wake up on a timer and do
work — so that the report can state *what is running* as a **computed** population, and so that
P4's carrier census and P3's cost rollup have a denominator.

### 4.2 The sources — and why `task_schedule_list` is FORBIDDEN

| # | Source | How it is read | Notes |
|---|---|---|---|
| 1 | **the schedules TABLE**, across **EVERY** agent | Direct read of `source_configs` (`daemon/repositories/source/models.py:80`) filtered to `source_type = "scheduler"` (`daemon/services/scheduling_service.py:105` `SCHEDULER_SOURCE_TYPE`). Read the rows, **not** the listing. | Every agent's schedules, not just the caller's. |
| 2 | **the job queue** | `job_queue_items` (`daemon/repositories/job_queue/models.py:272`); fires carry `dispatch_intent{kind:"schedule-fire"}` — the closed intent-kind vocabulary is `{"inbound-message","schedule-fire","spawn-brief","none-by-design"}` (`daemon/services/dispatch_intent.py:42-44`; the key is `DISPATCH_INTENT_KEY` at `:38`). | **Each fire = 2 job rows** — the queue rows and the execution rows must be counted as ONE fire, not two. |
| 3 | **`engine_jobs`** | `daemon/repositories/engine/models.py:110-` (`__tablename__` at `:125`); `engine_runs` at `:339-424` (13 columns, `host_pid` at `:421`). | The engine's own registered jobs. Live count 13 (probe finding, relayed) — re-derived by the census, never asserted. |
| 4 | **code-derived daemon loops** | The `MaintenanceService` registrations (e.g. `skill_metric_scan` `daemon/manager.py:5026`, `skill_orphan_sweep` `:5036`, `skill_ab_inactivity_sweep` `:5055-5059`) plus the standalone loops, named in probe histories `c09f5741` / `da6a26ad`. | **14 MaintenanceService + 13 sweep lanes + standalone** (probe finding, relayed). The census re-derives the list from the code and records the derivation command. |
| 5 | **board output homes** | Direct read of the board's own store (`task`, `daemon/repositories/task/models.py:171`). | Board rows are **outputs**, not schedulers — they are counted under their own source_kind. |
| 6 | **DB views** | `public.dump_lane_heartbeat` — read by `scripts/audit/dump_lane_staleness.py:123` (`HEARTBEAT_TABLE`). | **A missing view = RED**, not zero. A missing view and an empty view are different facts. |

> **⛔ WHY `task_schedule_list` IS FORBIDDEN.**
> 1. **It is agent-scoped by default.** `daemon/tools/scheduling.py:208-213` passes
>    `caller_agent_id=agent_id or caller_agent_id`, and `daemon/services/scheduling_service.py:1303-1304`
>    filters `if caller_agent_id is not None and config.get("agent") != caller_agent_id: continue`.
>    A caller sees **only its own** schedules — the census needs **every** agent's.
> 2. **It is truncated at the tool layer.** `daemon/tools/scheduling.py:226` calls
>    `truncate_dict_result(result, "schedules")`, whose default limit is **50**
>    (`daemon/tools/_truncate.py:113-117`) — the result carries `_pagination{shown:50,total:N}`.
>    *(The commission's figure of "cap 100" is **stale**; the tool-layer cap is 50. The underlying
>    service read is NOT capped — it pages at `SOURCE_CONFIG_PAGE_SIZE = 500`
>    (`daemon/constants.py:156`) until a short page, precisely to observe every row
>    (`daemon/services/scheduling_service.py:1275-1293`). The **agent-scoping** and the
>    **tool-layer truncation** are the two real defects; the "100" is wrong and "newest-first
>    incompleteness" is now fixed upstream.)*
> 3. **It hides armed alarms behind stopped ones.** The listing's shape does not distinguish an
>    armed one-shot from a stopped recurring row; the census must classify them (see
>    **ARMED ONE-SHOT** below).
>
> **The census reads the TABLE.** Always.

### 4.3 The dedup key + the alias table

- **Dedup key: `(source_kind, source_id)`.** A surface is identified by *what kind of thing it is*
  and *its stable id* — never by its name alone.
- **Alias table:** `CONTINUITY_JOBS` (`daemon/services/engine/estate.py:67+` — **12** rows, verified
  by AST) maps each **legacy loop** to its **engine observer spec**
  (`job_id` → `services_attr` → `default_seconds` → `category` → `service_tag` → `module_info`).
  A legacy loop and its engine observer spec are **one surface**, not two. The census emits them as
  one row under the alias, with both ids recorded.
- **Each fire = 2 job rows** ⇒ the census counts **fires**, not rows, and records the multiplier.

### 4.4 "stopped" ≠ dead · the ARMED ONE-SHOT class

A schedule with `status = "stopped"` is **not** dead — it is a **fired-once schedule that will not
fire again**. The census classifies it as a distinct named class:

> **ARMED ONE-SHOT** — a schedule whose trigger is a single future instant. It is *armed* (it will
> fire) but it is *not recurring*. Counting it as recurring over-counts the recurring population;
> counting it as dead under-counts the armed population. It gets **its own class**, and it is
> reported separately from both.

### 4.5 The accuracy statement

**FOUR censuses disagree by method:**

| Disagreement | Values | Note |
|---|---|---|
| schedule rows | **58** (tool, 3 agents) vs **65** (table, all agents) | the tool-scoped-vs-table-read gap |
| armed count | **8** vs **9** | `central-maintenance-weekly-v2`'s `agent_id` is **unresolved** — the row exists; its owning agent is not established |
| daemon loops | **20** (stack-dump instant, lower bound) vs **45** (code-derived, upper bound) | a stack dump sees only the loops running *at that instant* |

*(All four figures: probe finding, relayed / review finding, relayed.)*

**⇒ THE RULE: EVERY COUNT IS EMITTED AS `(value, method, coverage, timestamp)` — NEVER A BARE
NUMBER.** A bare number cannot carry the disagreement, so a bare number IS the defect.

- **The review's stack-dump census is a SEED**, cross-checked against the table read — not a
  competing authority.
- **The `central-maintenance-weekly-v2` ambiguity is carried UNRESOLVED.** The census does **not**
  silently resolve it to whichever agent looks plausible; it records the row, the candidate agent
  ids, and the reason the id is unresolved. An ambiguity resolved by a guess is a false-dark (S6).

---

## 5. Decisions

| ID | Decision | Rationale (anchor) | Rejected |
|---|---|---|---|
| **D1.1** | **The registry is a ROW SET, not prose.** One row per instance, with a fixed column set (§2.1), emitted as machine-readable data (JSON/CSV) alongside the markdown rendering. | The report's first section must be **computed, not asserted** (commission §P1). Prose cannot carry a 4-tuple, cannot be diffed against the seed, and cannot be machine-audited. | A prose table with hand-written values (the seed's shape) — it is the thing being replaced. |
| **D1.2** | **Every value carries `read_method_id` + the read's own timestamp + coverage.** The method table (§3) is the single source of the read procedure; a row may not invent a method. | "an honest gap beats a fabricated number" (QUOTED BY THE FRONT DOOR). A value with no method is an assertion. | A value with an inline command string per row (drifts; the method table is one place to correct). |
| **D1.3** | **THE LOAD-BEARING INVARIANT: a switch whose read site is DARK is DARK, not OFF.** `effective_state ∈ {on, off, dark, unknown, not-applicable}`; `dark` is distinct from `off` because the fix class differs. | House POK row `switch-01-declared-value-is-not-behaviour`; and the seed's instance 1: the declared `False` and the effective `False` coincide, but for instance 7 the declared default and the effective value are in tension (review finding, relayed). | A binary `on/off` — it cannot express "the gate exists but the branch is unreachable". |
| **D1.4** | **`has_gate` and `gate_effective_state` are SEPARATE COLUMNS.** Only `has_gate == true` rows enter the denominator of `gated_mechanisms_disabled_fraction`; a gateless mechanism gets `gate_effective_state = "not-applicable"` and is counted in a separate `gateless_mechanisms` figure. | **S5 — denominator wrong by construction.** A gateless mechanism in the denominator makes "no gate" read as "gate off". The commission names the S5 shape explicitly. | A single `state` column with `off` covering both — that IS the S5 shape. |
| **D1.5** | **`switches_off_count` counts instances whose EFFECTIVE value is off/dark. An instance that could not be read at its read site is counted in `switches_unverified_count`, NEVER in `switches_off_count`.** The registry publishes `switches_off_count + switches_unverified_count = instance_count`. **THE IDENTITY'S DOMAIN — EXPLICIT (ruled 2026-12-03):** that identity holds **over the GATED subset only** (`has_gate = true`): today **1 off + 1 unverified = 2**. It CANNOT hold over the full row set — D1.4 mandates `not-applicable` rows for gateless mechanisms — so the full-set accounting is published as a **SEPARATE DECOMPOSITION, never as the same identity**: **5 not-applicable + 2 unverified + 1 off = 8** (the implementer's `artifacts/registry.json`: `has_gate` false ×6 / true ×2; `gate_effective_state` not-applicable ×5 / unknown ×2 / off ×1). **The rule: an identity over a set must either hold for every element or be stated as a scoped identity — a scoped identity is not a weaker claim, it is an honest one.** | An unreadable switch is not an off switch — that is the S6 shape (a key queried by the wrong name reads as absent). | Folding "unknown" into "off" (the common mistake; it manufactures dark switches). |
| **D1.6** | **THE PER-TYPE READ METHOD TABLE (§3) IS PART OF THE DELIVERABLE, NOT A COMMENT.** Eight types: R1 MANAGED_KEYS · R2 DB-only managed keys · R3 project-metadata keys · R4 env knobs · R5 install artifacts · R6 capability grants · R7 code call-site counts · R8 DB table reads. | The registry is only as good as its weakest read method. Each type has its own false-dark shape; the table names the shape each method avoids. | One generic "read the settings" method — it would miss R2, R3, R4, R5 and R6 entirely, i.e. **five of the eight registry instances**. |
| **D1.7** | **R3 and R6 are ADDITIONS beyond the commission's six types.** The commission lists MANAGED_KEYS / DB-only / env / install-artifact / capability-grant / call-site-count. The seed's instances 3 and 7 need two more surfaces: the **project-metadata store** (R3) and the **top-level agent meta flags** (R6's second half). | Instance 7's key is **not** in `MANAGED_KEYS` (`daemon/constants.py:724`); instance 3's `skill_injection` is **not** a tool (`daemon/registry.py:377-380`). Without R3 and R6, two of the eight rows would be unreadable — and unreadable rows drift into "off". | Reading the settings surface for R3 (it is not there) and the `tools.allow` list for R6's flag (it is not there). |
| **D1.8** | **MANAGED_KEYS values are read through the resolver by the FULL dotted path; the registry distinguishes "key absent from the registry" (a loud `UnknownManagedKeyError`, `daemon/services/settings_service.py:119-124`) from "key present, value false".** | S6 — key queried by wrong name reads as absent. `get_overrides()` (`:1315-1320`) returns only registered rows, so `overrides.get(short_name)` is `None` → falsy → "off". | `.get(key)` on the overrides map with no membership check — silently manufactures "off". |
| **D1.9** | **THE CENSUS READS TABLES DIRECTLY. `task_schedule_list` IS FORBIDDEN** (agent-scoped by default: `daemon/services/scheduling_service.py:1303-1304`; tool-layer truncation to 50: `daemon/tools/_truncate.py:113-117` + `daemon/tools/scheduling.py:226`). | C8, binding. A census read through an agent-scoped, truncated listing is a census of the caller's own schedules. | The listing "because it is one call" — it is the wrong population AND a truncated one. |
| **D1.10** | **Dedup key `(source_kind, source_id)`; the alias table is `CONTINUITY_JOBS` (`daemon/services/engine/estate.py:67+`, 12 rows) mapping legacy loop → engine observer spec; each fire counts as 2 job rows but ONE fire.** | A legacy loop and its engine observer spec are one surface. Counting them twice inflates the population and the cost rollup. | Dedup on the surface *name* — names are not stable ids; a rename would silently split a surface. |
| **D1.11** | **EVERY COUNT IS A 4-TUPLE `(value, method, coverage, timestamp)`.** The registry's two metrics are counts over the registry, so they are emitted in the same shape. | Four censuses disagree **by method** (58 tool/3 agents vs 65 table/all agents; 8 vs 9 armed; 20 stack-dump lower bound vs 45 code-derived upper bound). A bare number cannot carry the disagreement. | A single number with a footnote — the footnote is where the disagreement disappears. |
| **D1.12** | **THE REGISTRY EMITS A SELF-AUDIT ROW**: `instances_total`, `verified_at_read_site`, `inferred_only`, `not_verified`, `retyped_from_the_seed`, `refuted_mechanisms`. | The commission: "the registry reports ON ITS OWN ACCURACY". A registry that cannot state its own verification rate is exactly the artefact it exists to prevent. | A separate "limitations" paragraph — it is prose, so it cannot be diffed or asserted. |
| **D1.13** | **THE `central-maintenance-weekly-v2` AMBIGUITY IS CARRIED UNRESOLVED** — the row is counted, its owning agent id is recorded as unresolved with the candidate set, and the ambiguity is named in the accuracy statement. | The disagreement is 8 vs 9 **because** of this row (probe finding, relayed). Resolving it by a guess would hide the very disagreement the accuracy statement exists to surface. | Picking the plausible agent — a guess that converts a visible disagreement into a silent number. |
| **D1.14** | **THE REVIEW'S STACK-DUMP CENSUS IS A SEED, CROSS-CHECKED AGAINST THE TABLE READ** — it appears as one method among several, never as the authority. | C8, binding: the stack-dump census is a lower bound (it sees only the loops running at that instant). | Treating the stack dump as the truth and the table read as a correction — it has the wrong direction. |
| **D1.15** | **"stopped" ≠ dead.** The **ARMED ONE-SHOT** class is separate from both recurring and dead. | The commission's named class. Counting a one-shot as recurring inflates the recurring population; counting it as dead under-counts the armed population. | A binary recurring/dead classification. |
| **D1.16** | **The phase ships a UNIT TEST PACK with a hard leg asserting the S6 shape**: a prefix-dropped managed key reads as ABSENT and is labelled **S6** — never silently counted as off. | The seed's central failure mode is an unverified subtype. The test must fail if a future edit lets an absent key count as off. | A comment saying "use the full dotted path" — a comment cannot fail. |
| **D1.17** | **P1 READS; IT NEVER FLIPS.** The registry prices each flip (`what_it_costs`) and names the decision owner; the value change is the operator's. | The commission's register is a registry of switches, not a switchboard. Also: flipping `semantic_enforcement` changes the POK write path's fail-closed posture — a live-config change, not a plan artefact. | A "dry-run flip" helper — a flip helper on a live-config switch is an accidental-mutation vector. |
| **D1.18** | **THE SEED REGISTRY CARRIES EIGHT INSTANCES ACROSS SEVEN SUBTYPES — both numbers are stated HERE, once.** The subtypes are a closed seven-word vocabulary; a row that does not fit any subtype carries an explicit `subtype = "UNCLASSIFIED"` with a reason** rather than being forced into the nearest word. | The seed's S-UNSHIPPED is now an EMPTY class after the revision-3 re-type (errata E3) — the vocabulary has a class with no member, which is itself a finding. A forced fit would manufacture false precision. **TWO TAXONOMIES OVER THE SAME EIGHT INSTANCES — NOT A CONTRADICTION:** this phase's *registry taxonomy* counts **seven** subtype WORDS in the closed vocabulary, while the seed counts **six** POPULATED subtypes (`S-UNSHIPPED` empty). Same eight instances, two different questions — how many words does the vocabulary HAVE, and how many of them do the eight instances actually OCCUPY. **Both numbers stand.** | Forcing the nearest subtype — that is how the probe's `S-UNSHIPPED` error happened. |
| **D1.19** | **THE CENSUS KEY's PER-KIND `source_id` SEMANTICS ARE PINNED (AMD-7 rider i).** `(source_kind, source_id)` + the `CONTINUITY_JOBS` alias is **CONFIRMED**, and the `source_id`'s meaning is pinned **per kind**, because one shape does not fit all six: **a uuid wherever a uuid exists** — schedule row, job-queue fire, board output; **a convention-frozen name plus the migration-note discipline** for `engine_job`; **the qualified module path** for `daemon_loop`; **the view name** for `db_view`. | **AMD-7 rider (i)** — `(source_kind, source_id)` is uuid-stable for three kinds and **name-fragile for three**; pinning the semantics per kind is what makes the key auditable. Verified: `daemon/repositories/source/models.py:82`, `daemon/services/dispatch_intent.py:126`, `daemon/repositories/engine/models.py:133-141`, `daemon/services/engine/estate.py:68-158`. | A single `source_id` shape for all kinds (it would force a name into a uuid column or a uuid into a name column, and one of the two would be lossy). |
| **D1.20** | **A DANGLING-ALIAS ROW IS PART OF THE REGISTRY's SELF-AUDIT (AMD-7 rider ii).** A rename without an `estate.py` edit must surface as a **self-audit FINDING**, never as a silent split — i.e. a `CONTINUITY_JOBS` row whose `module_info` no longer resolves to a live module emits a `dangling_alias` finding with the row's `job_id`, the stale path, and the candidate replacements. | **AMD-7 rider (ii)** — `CONTINUITY_JOBS` is name-derived on **BOTH** sides, so a rename without an `estate.py` edit double-counts one surface as two **and nothing fails**. A silent split is the S5 shape (denominator wrong by construction). | A dangling alias surfacing only as a count discrepancy (it would be indistinguishable from a genuine second surface). |
| **D1.21** | **THE CENSUS-STATE TRUTH TABLE HAS TWO UNKNOWN CELLS, and the (legacy-off, spec-registered) cell is NEVER labelled "stopped" (AMD-7 rider iii).** The two UNKNOWN cells are **(legacy off, spec registered)** and **(spec registered, engine flag unreadable)**. | **AMD-7 rider (iii)** — labelling the first cell "stopped" would violate D1.15's definition of stopped ("stopped" means DISPATCHED, not absent). An unreadable flag is UNKNOWN, not off — the same discipline as D1.5's `switches_unverified_count`. | Labelling either cell "stopped" (a false negative on a live lane) or "off" (a false positive on an unreadable one). |

---

## 6. Task decomposition

| ID | Task | Outcome | Files / anchors |
|---|---|---|---|
| **T1.1** | **The registry schema** — a frozen column spec + a validator | Every row validates against the schema; a row missing `read_site` or carrying `read_method_id` not in the method table is REJECTED (a loud refusal, mirroring `UnknownManagedKeyError`) | New module under the learning-engine tree (**within F6** — a new, un-imported module is a plan artifact in spirit; see F6); schema mirrors `daemon/services/settings_service.py:1064` `resolve()`'s returned field set (`value`, `source`, `default`, `env_value`, `yaml_value`, `db_override`) |
| **T1.2** | **R1 + R2 readers** — MANAGED_KEYS (26 entries) and the DB-only `pok_gate.*` family | One row per managed key with the **full dotted path**, the resolution `source`, and the effective value; a key absent from the registry raises rather than returning absent | `daemon/services/settings_service.py:253` (registry), `:1064` (`resolve`), `:119-124` (`UnknownManagedKeyError`), `:1315-1320` (`get_overrides`); `daemon/tools/pok.py:237-266` (`read_gate_switches`) |
| **T1.3** | **R3 reader** — the project-metadata store | `snapshot_create_enabled` is read at its EFFECTIVE site (`daemon/tools/snapshot_tools.py:480`) and its stored row is read at `daemon/services/snapshot_settings_utils.py:47`; the row's key and project scope are recorded | `daemon/constants.py:724`, `:663`; `daemon/services/snapshot_settings_utils.py:47`; `daemon/tools/snapshot_tools.py:480` |
| **T1.4** | **R4 reader** — env knobs | The daemon process env is read directly; the engine boot posture line (`daemon/api.py:4443-4449`) is parsed as the operator-facing cross-check; the two must AGREE or the row is `unknown` | `daemon/services/engine/boot.py:246-280` (`describe_use_engine_flags`); `daemon/services/metrics_gate.py:104`/`:111` (env-over-managed precedence); `daemon/services/husk_recovery.py:164`, `:189` |
| **T1.5** | **R5 reader** — install artifacts | The live install's `tool-usage-artifacts/{allowlists.json,tool-weights.json}` are read from the **install**, and the stage-time derivation is recorded as the artifact's provenance | `daemon/services/tool_usage_digest.py:107` (`:113` frozen, `:114` tree), `:272`, `:375`; `scripts/upgrade/stage.sh:503` (`:512`, `:525`, `:529`, `:533`, `:534`, `:535`) |
| **T1.6** | **R6 reader** — capability grants | Every `agents/*/meta.json` parsed into two distinct sets: `tools.allow`/`tools.deny` categories, and the top-level meta flags (`skill_injection`, `snapshot_enabled`) — **never conflated** | `daemon/registry.py:377-380` (flag), `:735`/`:801` (read); `daemon/tools/_tool_registry.py:1628` (category map); `agents/skill-keeper/meta.json` |
| **T1.7** | **R7 reader** — code call-site counts | Each "is it called?" row carries the **exact grep** and the count of hits that are definitions/docstrings vs call sites | `daemon/services/pok_service.py:1498` (mint hook); `daemon/services/skill_evolution_service.py:2069` (resolution); the `w5.py:55`/`:179` docstring-vs-`:205` case as the worked example of the failure. **THE GREP IS STORED ON THE ROW (decided 2026-12-03):** registry rows **4** and **5** (`dark-switch-registry.md:77`/`:78` — the `S-UNCALLED` mint hook and the `S-DEGENERATE` echo) carry the corrected count (**0 call sites**); R7's own rule (the requirements table: “the grep recorded in the row so it is reproducible”) REQUIRES the exact command too — **the implementer records it in those rows' `Read site(s)` cells; a count without its command is un-re-derivable.** |
| **T1.8** | **The census reader (R8)** — direct table reads across all six sources | A row per surface with `(source_kind, source_id)`, the dedup applied, the alias applied, and the ARMED ONE-SHOT classification. **The PER-KIND `source_id` SEMANTICS are applied as read (D1.19):** a uuid wherever a uuid exists (schedule row, job-queue fire, board output), a convention-frozen name for `engine_job`, the qualified module path for `daemon_loop`, the view name for `db_view` — one shape does not fit all six kinds | `source_configs` (`daemon/repositories/source/models.py:80`) + `SCHEDULER_SOURCE_TYPE` (`daemon/services/scheduling_service.py:105`); `job_queue_items` (`daemon/repositories/job_queue/models.py:272`); `dispatch_intent` kinds (`daemon/services/dispatch_intent.py:42-44`); `engine_jobs`/`engine_runs` (`daemon/repositories/engine/models.py:110`, `:339-424`); `task` (`daemon/repositories/task/models.py:171`); `public.dump_lane_heartbeat` (`scripts/audit/dump_lane_staleness.py:123`) |
| **T1.9** | **The alias table + the ARMED ONE-SHOT classifier** | `CONTINUITY_JOBS` (12 rows) maps legacy loop → engine observer spec; each fire is one surface carrying two row ids; a one-shot is classified as ARMED, never as recurring or dead. **A DANGLING ALIAS is classified, not split (D1.20):** a row whose `module_info` no longer resolves to a live module emits a `dangling_alias` finding (job_id + stale path + candidate replacements) and the surface counts ONCE. **THE CENSUS-STATE TRUTH TABLE HAS TWO UNKNOWN CELLS (D1.21):** (legacy off, spec registered) and (spec registered, engine flag unreadable) — both UNKNOWN, neither ever "stopped" | `daemon/services/engine/estate.py:67+` |
| **T1.10** | **The accuracy emitter** — the 4-tuple rule + the accuracy statement + the self-audit row | Every emitted count is `(value, method, coverage, timestamp)`; the accuracy statement names all four method disagreements; the self-audit row states `instances_total`, `verified_at_read_site`, `inferred_only`, `not_verified`, `retyped_from_the_seed`, `refuted_mechanisms` **— and carries the `dangling_alias` findings (D1.20), so a renamed surface is a FINDING and never a silent split** | D1.11, D1.12, D1.13; the seed's §6 |
| **T1.11** | **The metrics computer** — `switches_off_count`, `switches_unverified_count`, `gated_mechanisms_disabled_fraction`, `gateless_mechanisms` | Both metrics computed with the stated denominators; a gateless mechanism is provably excluded from the fraction | D1.4, D1.5 |
| **T1.12** | **The unit test pack** | Hard legs: (a) a **prefix-dropped** managed key reads as ABSENT and is labelled **S6**, never counted as off; (b) a **gateless** mechanism is excluded from the fraction's denominator; (c) every emitted count is a 4-tuple; (d) the self-audit row's totals reconcile with the row set **+ a `dangling_alias` finding appears and its surface is counted once**; (e) a mutation that turns an "unknown" into "off" ⇒ RED **+ a mutation that relabels either UNKNOWN cell as "stopped" ⇒ RED**; (f) a row whose `declared_read_method_id` equals its `read_method_id` ⇒ RED (one id cannot serve both sides) | `tests/unit/metrics/test_metrics_family_adjudication.py:487-504` (the sibling census pin's shape); the pack registers in the phase's test lane |
| **T1.13** | **The seed→computed diff** — reconcile the computed registry against `dark-switch-registry.md` | Every seed row that changes subtype carries the diff, the new read-site evidence, and the reason — the diff IS the phase's accuracy claim. **POINTER (AMD-10):** the engine-module comment correction (`daemon/services/engine/metrics.py:5-6` — the door's words "P6 owns the family ceremony" are STALE) is **P3's T3.9/G3.10**, not this phase's — the comment lives in the engine module and P3 owns the single +1, so there is **no duplicate owner** | `dark-switch-registry.md` §4, §6 |
| **T1.14** | **The P1 pack — `test/packs/learning_engine_registry_unit_test.sh`.** One pack carrying this phase's gates: every registry row has a read-site anchor or a `not_verified` reason **+ the seven named columns + the declaration/read-site id split** (AC1), a prefix-dropped key is labelled **S6** not OFF (AC2), the two metrics' denominators + the gateless exclusion (AC3), every census count a 4-tuple (AC4), the self-audit reconciliation identity **+ the `dangling_alias` finding** (AC5), the census never calls `task_schedule_list` (AC6), the dedup key + alias **+ the per-kind `source_id` semantics** (AC7), `stopped ≠ dead` **+ neither UNKNOWN cell is ever "stopped"** (AC8), the accuracy statement's four method disagreements (AC9), the seed→computed diff **(AC10 — the registry census; the engine-module comment is P3's T3.9/G3.10)**, the fences (AC11), no value flipped / no live surface mutated (AC12), and the tree assertion (AC13).**REGISTRATION (the pack is a GATE, so it is REGISTERED):** the pack is registered in **`.agents/tester/PACKS.md`** (the house pack registry) by the **tester lane**, and **this gate asserts the registration** — the pack file exists AND `.agents/tester/PACKS.md` lists it — **an unregistered pack is an unenforced gate**; every pack in this programme carries the same registration clause. | Every P1 gate is mechanically enforced. | `test/packs/` (the house pack convention) |

---

## 7. Effort

| Bucket | Low | High | Basis |
|---|---|---|---|
| Schema + validator (T1.1) | 4 | 7 | **24 columns (17 base + the 7 AMD-12)**; the validator is the S6/S5 guard |
| R1/R2/R3 readers (T1.2, T1.3) | 8 | 14 | 26 managed keys + the DB-only family + one project-metadata key; the resolver's field set is already well-defined |
| R4/R5/R6 readers (T1.4, T1.5, T1.6) | 7 | 12 | env + boot-posture cross-check; the install payload (two files, three load paths); 55 agent meta files × two surfaces |
| R7 reader (T1.7) | 3 | 5 | greps + a definition-vs-call-site classifier |
| Census reader (T1.8) | 10 | 18 | six sources, paging, the fire/row multiplier, the ARMED ONE-SHOT class, the missing-view=RED rule |
| Alias table + classifier (T1.9) | 3 | 5 | 12 alias rows; the classifier's edge cases |
| Accuracy emitter + metrics (T1.10, T1.11) | 5 | 8 | the 4-tuple rule is mechanical; the accuracy statement is prose but has a fixed shape |
| Test pack (T1.12) | 5 | 9 | **six hard legs (a)–(f)**, each mutation-tested |
| Seed diff (T1.13) | 2 | 4 | eight rows |
| **Phase total** | **47** | **82** | ~**62 mid** |

**Band:** the phase is sized for **one developer instance** at the **~30–50 h** working band for the
registry half, plus a comparable band for the census half — i.e. **47–82 h** of task-time, which at
the observed house throughput sits inside a **~30–50 h per-instance** allocation once the review
pass, the seed reconciliation, and the pack authoring are counted. The **basis** for the range:

- The **upper** bound assumes every read method needs live-DB access, a fenced install read, and a
  per-method live cross-check (R4's two-source agreement is the expensive one).
- The **lower** bound assumes the readers are pure and the live surfaces are read once, cached, and
  timestamped.
- The **middle** is pushed up by the census: six heterogeneous sources, two of which (`engine_jobs`,
  the code-derived daemon loops) are **code-derived rather than table-derived** and therefore carry a
  derivation step that must be re-runnable.
- The census half is the part most likely to grow: the four existing censuses disagree, so the
  census must be able to *explain* a disagreement, not merely report one.

---

## 8. Fences that constrain the design

**F1 — the `MANAGED_KEYS` pins are load-bearing.** `tests/test_settings_resolution.py:710` asserts
`len(MANAGED_KEYS) == 26` and `:715-741` pins the **exact key set** (26 names, including
`limits.metrics_enabled`, `pok_gate.semantic_enforcement`, `pok_gate.softmax_tightening`,
`pok_gate.merge_policy`). Verified in this tree: the registry literal at
`daemon/services/settings_service.py:253` holds **26** top-level keys (AST count). The duplicate-literal
AST guard is `tests/test_daemon_settings_api.py:723-746` (`test_managed_keys_literal_has_no_duplicate_string_keys`)
and `:747-…` (`test_managed_keys_literal_count_matches_runtime_len`); the AST literal extractor is `:702`.
**⇒ The registry's R1 reader enumerates from the registry literal; it must never hard-code a key
list**, and it must not change the registry. P3 owns the stale prose at
`daemon/services/settings_service.py:80`/`:91`/`:228` ("NINE managed keys", "EIGHTEEN entries") —
P1 only cites it.

**F2 — the metrics-family census is CLOSED. The registry registers ZERO families.**
`tests/unit/metrics/test_metrics_family_adjudication.py:487-504` asserts
`len(CATALOG_FAMILY_VERDICTS) == 29`, the key set is `F0.1–F0.4 ∪ F1–F24 ∪ {decision_overlay}`, and
**13 IN + 6 PARTIAL = `REGISTERED_FAMILIES`** (verified in this tree). The registry is a
**report-side** artifact; it registers **no** metrics family, adds **no** door row, and adds **no**
FE row. Any change here would RED two pins and hijack a separate lane's ceremony.

**F3 — `job_metrics()`'s byte shape is pinned.** `tests/unit/test_maintenance_idle_starvation.py:812-822`
(`test_job_metrics_exposes_one_block_per_job`) pins the block's exact key set
(`{"last_success_ts", "consecutive_skips"}`) and the producer is `daemon/services/maintenance.py:856-875`.
*(The commission's `:800-804` figure is stale — the pin lives at `:812-822`.)*
**⇒ The census may READ `job_metrics()`; it must not change its shape.**

**F4 — `task_schedule_list`'s shape is the reason it is forbidden.** Agent-scoped default
(`daemon/services/scheduling_service.py:1303-1304`), tool-layer truncation at 50
(`daemon/tools/_truncate.py:113-117`, `daemon/tools/scheduling.py:226`), and a `created_at DESC`
page order (`daemon/services/scheduling_service.py:1275-1293`, page size
`SOURCE_CONFIG_PAGE_SIZE = 500` at `daemon/constants.py:156`).
**⇒ The census must not call it, must not change it, and must not assume its ordering.**

**F5 — the read-site anchors are load-bearing.** Every registry row's read site must be a
**file:line** that a reviewer can open. A row whose read site cannot be cited carries
`verification_state = "not-verified"` — it does not carry an inferred value dressed as a fact.

**F6 — no promotion, no live mutation, no value flip.** This phase writes **plan artifacts and
test code only**. It does not flip a switch, does not touch the live DB, does not promote, and does
not edit anything outside its own tree and its own test pack. **F6's intent INCLUDES new library files (ruled 2026-12-03):** a NEW module that no existing runtime file imports and that wires nothing is a plan artifact in spirit — the engine is dormant by design; the fence forbids EDITING an existing runtime file and any WIRING, not the creation of an un-imported module (T1.1's module is within F6).

**F7 — the tree-selection rule.** All reads come from
`/home/nea/ensemble-src-wt-learning-engine` @ `4bf02c122a9` **or any DESCENDANT of it — the pin is ANCESTRY, never equality: `git merge-base --is-ancestor 4bf02c122a9 HEAD`** (an equality pin REDs on the correct implementation tree once branch commits land). `/home/nea/ensemble-src` is detached at
`bf4bfde6e720` and yields **false contradictions** (house POK row `source-01-never-read-the-checkout`).
The pack asserts the tree it ran against.

**F8 — the seven-metric marker is carried, not filled.** C10's marker — **"TO FILL FROM THE
REVIEW'S SPEC — reconcile on relay"** — stays on the metric spine and the classifier's A–E buckets.
P1 defines **neither**; it guarantees only the **population** they are computed over.

---

## 9. Dependencies

**Phase:** **none.** P1 is the **root of the dependency graph** — it has no phase dependency, no
external dependency, and no ceremony to wait for. It **can land first**, and it should: P2 (the
report), P3 (the cost rollup's population), P4 (the carrier census) and P5 (the registry's own
attach) all consume its outputs.

- **Consumes:** `source_configs`, `job_queue_items`, `engine_jobs`, `engine_runs`, `task`,
  `public.dump_lane_heartbeat`, `app_settings` / `project_metadata_records`, the live install tree,
  the live daemon env, and the `agents/*/meta.json` tree.
- **Blocks:** P2 (the report's first section), P3 (the population + the rollup denominator), P4 (the
  carrier census), P5 (the registry's own attach).
- **What P1 does NOT need:** the engine, the LLM, the report artifact, the receipt substrate, the
  cost ledger, and **no decision from the user**. It reads; it does not ask.

---

## 10. Parallelism

- **Two independent workstreams inside the phase:**
  1. **The registry readers** (T1.1–T1.7, T1.10–T1.13) — one row set, eight read methods.
  2. **The census reader** (T1.8, T1.9) — one row set, six sources.
  They meet only at the **accuracy emitter** (T1.10) and the **test pack** (T1.12).
- **Shared files / collision points:**
  - **The accuracy emitter and the metrics computer** are the only files both workstreams write.
    ⇒ Land them **last**, after both row sets exist, or land the **schema + emitter contract first**
    so both sides code against a frozen interface.
  - **The test pack** is shared. ⇒ Both workstreams contribute legs to one pack; the pack is owned by
    whoever finishes second.
  - **No daemon file is edited by either workstream.** The readers are **read-only** consumers of
    the daemon's surfaces. ⇒ **The phase does not collide with any other phase in this programme**
    at the daemon level, and cannot break a daemon pin (F1–F4 are read-side observations).
- **Cross-phase collisions to coordinate:** the commission's revision-2 §10 names two lanes that
  touch the same surfaces — the **"POK Injection Ledger Readiness Audit"** worker (`edc5eca8`) on
  the same ledger P4 touches, and the **"Snapshot Metric Substrate"** coder lane (`31e4523e`)
  building a metric substrate this programme consumes by name. **P1's collision surface with the
  second lane is the metric-family census fence (F2)** — P1 registers zero families, so the lanes
  do not collide on the fence; but P1's registry rows and P5's engine families must use the SAME
  family names the snapshot lane fixes as final. **Coordination is P5's obligation; P1 records the
  obligation.**

---

## 11. Risks / mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| **The registry asserts a subtype it did not verify** — the exact defect the doc exists to prevent | the report's first section asserts a fix class that does not apply (the probe's `S-UNSHIPPED` error is the precedent) | Every row carries `verification_state` + a read-site anchor + a `not_verified` field; `provisional_subtype` is renamed to `subtype` **only** when `verification_state == "verified-at-read-site"`; D1.18's `UNCLASSIFIED` escape hatch; T1.13's seed→computed diff makes every change visible |
| **The probe's own `S-UNSHIPPED` error recurs** | the programme repeats the single most expensive repeat it is trying to stop | The seed already records the precedent (`dark-switch-registry.md` §2 — the subtype is now an EMPTY class) and §4.6 records the exact correction (the payload ships; the defect is a missing producer). The pack's S6 leg (T1.12a) and the "absent ≠ off" rule (D1.5, D1.8) are the mechanical guards. |
| **A census emits a bare number** | the four disagreements collapse into one confident wrong number, and the report cannot explain it | D1.11's 4-tuple is enforced by a **pack leg**, not a convention (T1.12c); the accuracy statement names all four disagreements (T1.10) |
| **A managed key is read by a prefix** and reads as absent | a live switch is reported OFF (or a live one ON) on a name error — the S6 shape | D1.8: full dotted path + membership check + the loud `UnknownManagedKeyError`; T1.12a is a **mutation-tested** leg |
| **The `central-maintenance-weekly-v2` agent_id ambiguity is silently resolved** | the 8-vs-9 disagreement disappears into a number nobody can audit | D1.13: carried unresolved, with the candidate set and the reason recorded; the ambiguity is named in the accuracy statement |
| **A gateless mechanism enters the fraction's denominator** | `gated_mechanisms_disabled_fraction` reports the ABSENCE of a gate as the PRESENCE of a dark gate (S5) | D1.4's two columns + T1.12b's mutation-tested leg |
| **A live read is run against production and mutates it** | a read-only phase causes a live mutation | every live read is a `SELECT`; no value flip (D1.17); no live DB write; the phase's pack runs against a fenced fixture |
| **The seed and the computed registry drift apart** | the report cites the seed while the data says otherwise | T1.13 makes the diff a **deliverable**, not a courtesy; the computed registry is the authority and the seed is marked superseded |
| **The census's code-derived leg is not re-runnable** | a future reader cannot reproduce the number | every code-derived row records its derivation command; the census is re-run and diffed before it is published |
| **The live install and the tree disagree** and the registry picks the wrong one | the registry reports a developer's artifact as the shipped one | R5 reads the **install**; the stage-time derivation is recorded as provenance; the tree copy is labelled separately |
| **P1's population is wrong, so P3's cost rollup has a wrong denominator** | the cost spine measures the wrong population — the rollup's denominator is the thing this phase produces | P1's population is emitted with the same 4-tuple discipline as every other count; P3 consumes the population **with its method and coverage**, not as a bare number |

---

## 12. Acceptance gates (measurable)

| ID | Gate |
|---|---|
| **AC1** | **Every registry row carries a read-site anchor (`file:line`) OR an explicit `verification_state = "not-verified"` with a `not_verified` reason.** Zero rows carry a value with no anchor and no reason. **AND EVERY ROW CARRIES THE SEVEN NAMED COLUMNS (AMD-12):** `declared_value` · `declared_read_method_id` · `agreement` · `zero_semantics` · `switch_set` · `enabling_sequence` · `enabling_actor` — the **DECLARATION-side** read method (`declared_read_method_id`) and the **READ-SITE-side** read method (`read_method_id`) are **SEPARATE**, and a row whose two ids are the same **FAILS** (one `read_method_id` cannot serve both: it would hide the declaration/read disagreement that `agreement` exists to expose). |
| **AC2** | **A prefix-dropped managed key is labelled S6, not OFF.** Mutation test: querying `semantic_enforcement` instead of `pok_gate.semantic_enforcement` ⇒ the reader raises `UnknownManagedKeyError` (or returns `effective_state = "unknown"`), and the metrics computer **does not** increment `switches_off_count`. |
| **AC3** | **The two metrics are computed with the stated denominators**, and a test **proves a gateless mechanism is excluded from the fraction**: a registry containing one gated-off mechanism, one gated-on mechanism, and one gateless mechanism yields `gated_mechanisms_disabled_fraction == 1/2` (not 1/3), and `gateless_mechanisms == 1`. |
| **AC4** | **Every census count is a 4-tuple.** A pack leg asserts that every emitted count carries `value`, `method`, `coverage`, `timestamp`; a mutation that emits a bare integer ⇒ RED. |
| **AC5** | **The self-audit row states verified-vs-inferred counts**, and `instances_total == verified_at_read_site + inferred_only + not_verified` reconciles exactly against the row set. **AND A DANGLING ALIAS IS A FINDING, NOT A SILENT SPLIT (D1.20):** a `CONTINUITY_JOBS` row whose `module_info` no longer resolves to a live module emits a `dangling_alias` finding carrying that row's `job_id`, the stale path and the candidate replacements; the surface is counted **ONCE** (not as two), and the finding is present in the self-audit row's output. |
| **AC6** | **The census never calls `task_schedule_list`.** The pack greps the census module for `task_schedule_list` and asserts **zero** hits; the census reads the `source_configs` table directly and its row count for a fixture is **larger** than the agent-scoped listing's. **AC6's posture (ruled 2026-12-03):** the census takes the engine as an **explicit caller-supplied parameter** — never a live accessor — because the engine is dormant by design. The test exercises the read through a **fake engine**, which proves the read is **called and its rows consumed**; it does **not** prove the SQL text against a real database. **SQL-text verification is deferred to the adoption phase.** (Built to the ruling: `build_registry(engine=None)` · `run_census(engine=None)` · the dead `daemon.db.get_engine` accessor branch deleted · the test `test_ac6_fake_read_path_through_census`.) |
| **AC7** | **The dedup key works**: a fixture containing a legacy loop and its engine observer spec yields **one** surface row (via the `CONTINUITY_JOBS` alias) carrying both ids; and one fire with 2 job rows counts as **one** fire. **AND THE PER-KIND `source_id` SEMANTICS HOLD (D1.19):** for EVERY surface kind the fixture asserts the SHAPE of its `source_id` — a **uuid** for the schedule row, the job-queue fire and the board output; a **convention-frozen name** (plus the migration-note discipline) for `engine_job`; the **qualified module path** for `daemon_loop`; the **view name** for `db_view` — and a kind whose id is NOT in that shape **FAILS** the leg (a uuid column carrying a name, or a name column carrying a uuid, is lossy in one direction or the other). |
| **AC8** | **"stopped" ≠ dead**: the ARMED ONE-SHOT class is present in the census output, is counted separately from recurring and from dead, and the pack asserts a one-shot schedule is classified as ARMED. **AND NEITHER UNKNOWN CELL IS EVER "STOPPED" (D1.21):** the census-state truth table has **TWO UNKNOWN cells** — (legacy off, spec registered) and (spec registered, engine flag unreadable) — and **both** render as UNKNOWN, **never** as "stopped", **never** as "off" and **never** as dead; "stopped" means DISPATCHED (D1.15) and nothing else, so labelling the first cell "stopped" would assert a fire that never happened, and an unreadable flag is not an off switch. |
| **AC9** | **The accuracy statement names all four method disagreements** (58 vs 65 schedule rows; 8 vs 9 armed; 20 vs 45 daemon loops; and the `central-maintenance-weekly-v2` ambiguity) with each disagreement's method labels — and the `central-maintenance-weekly-v2` ambiguity is carried **unresolved**, not assigned to an agent. |
| **AC10** | **The seed→computed diff is published**: every row whose subtype changed carries the new read-site evidence and the reason, and the diff lists the rows that moved from `PROVISIONAL` to `CONFIRMED`. **POINTER (AMD-10) — AC10 ASSERTS THE REGISTRY CENSUS, NOT THE ENGINE-MODULE COMMENT:** the correction of `daemon/services/engine/metrics.py:5-6` (the door's words "P6 owns the family ceremony" are STALE) is **P3's T3.9/G3.10** — the comment lives in the engine module and P3 owns the single +1 — so **no phase owns it twice**. |
| **AC11** | **Fences hold**: `tests/unit/metrics/test_metrics_family_adjudication.py` passes with **zero** delta (the registry registers no metrics family); `tests/unit/test_maintenance_idle_starvation.py::test_job_metrics_exposes_one_block_per_job` unchanged; `tests/test_settings_resolution.py` (26-key count + key set) unchanged; `tests/test_daemon_settings_api.py` duplicate-literal guard unchanged. **Migration delta from P1 == 0.** |
| **AC12** | **No value was flipped and no live surface was mutated.** The pack asserts the phase's readers are read-only: no `set_override`, no `set_metadata`, no `UPDATE`/`INSERT`/`DELETE` string appears in the reader modules. |
| **AC13** | **The tree the pack ran against is asserted **by ANCESTRY** (`git merge-base --is-ancestor 4bf02c122a9 HEAD` in `/home/nea/ensemble-src-wt-learning-engine`), so a run against the stale detached checkout fails rather than producing false contradictions — and a run on a DESCENDANT branch PASSES (an equality pin would RED on the correct tree). |
