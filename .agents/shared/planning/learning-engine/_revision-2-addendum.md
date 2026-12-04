# Learning Engine — REVISION 2 (binding addendum)

**Status:** AUTHORITATIVE over the earlier steers (the original commission brief's C12, C15, C7, C16
and the parts of the review substance they restated). Read this BEFORE the brief; where the two
disagree, THIS FILE WINS. Everything else in `_commission-brief.md` stands.

**Provenance:** front-door commission (Ari) relaying the final "door-and-join" probe's findings.
Findings attributed to the probe are cited as "probe finding, relayed"; code claims carry
`file:line` and were independently re-verified by the planning lane against
`4bf02c122a901333321b704fd7abe1b8ebcfac0b` (verification table at the end of this file).

**What this addendum OVERTURNS** — two carried decisions, explicitly:

1. **C12's "METRICS-DOOR-DARK-BY-DEFAULT" naming and its "TWO-SWITCH PACKAGE" price are WRONG.** The
   door is authenticated-and-live, not dark. The knob is not a door gate.
2. **C7's "ALTER ONE primitive — the plan carries both alter candidates" is now RESOLVED and
   REVERSED.** The probe's ALTER target is `pok_write_gate_ledger` + `instance_id`, and it is
   CONFIRMED and QUANTIFIED. The no-migration alternative is now a named option with its own cost.
   The `checkpoint_blobs.thread_id` route is explicitly FORBIDDEN as the durable receipt.

---

## 1. THE METRICS DOOR IS **NOT DARK** — IT IS AUTHENTICATED-AND-LIVE

21 of 37 families served `state="live"` over HTTP on 2026-12-02 (scoped token, minted + revoked +
verified — probe finding, relayed).

- `limits.metrics_enabled` **EXISTS** (`daemon/services/settings_service.py:550`, default `False` =
  the UNOVERRIDDEN default; `app_settings` has 3 rows and no metrics row; env and yaml tiers absent)
  — probe finding, relayed.
- **THE DOOR IS NEVER SWITCH-GATED** (proven four ways):
  - `grep 'metrics_gate' daemon/routers/metrics.py` = **0** (verified);
  - the door's own contract: `daemon/routers/metrics.py:224-231` — "the door is NEVER switch-gated
    (AM-17/AM-18)" (verified);
  - `daemon/services/availability.py:12-15` (probe);
  - the provider reads the census's FACT, not the switch (probe).
- **THE KNOB HAS EXACTLY TWO CALL SITES** (both verified):
  - `daemon/services/metrics_census.py:355-364` — the census tick's `_gate()`;
  - `daemon/services/metrics_listener.py:486-497` — the exposition listener body's `_gate()`;
  - plus **F24's ANDed use** — `daemon/services/metrics_query/wiring/w5.py:55` ("F24 collects IFF
    (global metrics gate ON) AND (family gate ON)") and `:179` (verified).
- **F24 IS THE ONLY FAMILY WHOSE SINK ANDs THE GLOBAL GATE.** That asymmetry is WHY 21 are live and
  F24 alone is dark.

### RENAME THE FINDING (mandatory)

**The door is LIVE. What is dark is:** the census-idiom families, **F18 / F21 / F7**, the checkpoint
singles, **F24**, and the exposition body (200 + valid empty body = **designed** kill-switch
behaviour). The registry's `limits.metrics_enabled` row must be re-typed accordingly:
**it is NOT a door gate — it is the census/exposition collection gate, and only F24 ANDs it.**

### C12 REPLACEMENT — the corrected priced proposal

The "two-switch package" was an artifact of a false house note. **On live the D6 act is ONE switch,
and ZERO for a pull engine family.**

The corrected price of flipping `limits.metrics_enabled`: it **STARTS A RECURRING PG CENSUS POLLER**
against `ensemble_prod` + the exposition body + F24's sink — **global blast radius, FORWARD-ONLY for
F24** (durability="process"). **It does NOT light the door; the door is already lit.**

Keep the C12 *substance* (the engine's own substrate) — it survives this correction unchanged, and
correction #2 below strengthens it.

---

## 2. THE ENGINE'S PUBLISH PATH SHOULD BE **PULL, NOT PUSH** — AND IT NEEDS **ZERO FLIPS**

- `register_pull_adapter(family, adapter)` — `daemon/services/metrics_query/wiring/registry.py:187`
  (verified) — reads an **already-computed** value + `.set(value, **labels)`.
- The shape to copy: `adapt_f23` — `daemon/services/metrics_query/wiring/w4.py:260-310` (verified).
- **Pull adapters consult NO GATE** (probe: `grep metrics_gate` in w2/w4/sampler = 0) ⇒ **an engine
  family reads live IMMEDIATELY with no settings change.**
- A **push sink inherits the global gate** and reads dark / `series_absent` until the flip.
- `daemon/services/decision/metrics.py:219/:241/:263` — `decision_overlay` is the **live precedent**
  for a non-core subsystem registering through the same registrar (19 names live today — probe).
- `daemon/services/metrics_query/roster.py:14-15` (verified): a family needs **one `chart_role=`
  kwarg + one roster row — NO DOOR EDIT, NO FE EDIT**. A family not in the roster is stat-primary by
  default.
- The door's own words: `daemon/services/engine/metrics.py:5-6` — "no ensemble_engine_* family is
  registered here (F-1). P6 owns the family ceremony."

**Binding consequence for the plan:** the engine's signals publish via a **PULL adapter**, not a push
sink. The plan MUST NOT spend a settings flip on the publish path.

---

## 3. AUTH — THE "TWO-SWITCH PACKAGE" WAS AN ARTIFACT OF A FALSE HOUSE NOTE

- The 503 `AUTH_NOT_CONFIGURED` gate is **UNREACHABLE**: `daemon/api.py:7138-7144` installs the
  middleware **AND** sets `app.state.auth_config` **in the same block** (verified).
- The release `config.yaml` says `auth: enabled: false`, but `AuthConfig` is `BaseSettings` with
  `env_prefix="ENSEMBLE_AUTH_"` and **THE ENV TIER WINS** (verified on the live pid's environ:
  `ENSEMBLE_AUTH_ENABLED` present, `sha256[:12] == sha256("true")[:12]` — probe finding, relayed).
- The door answers **200 / 401 / 302, never 503**. **cn 09934459 IS FALSE** (anomaly `c319a1e2`
  filed — probe finding, relayed).
- The 302 is a **BROWSER HEURISTIC** (`_401_HEURISTIC_PREFIXES` excludes `/api/metrics` ⇒
  `Accept: */*` → 302 to login; `Accept: application/json` → 401).

**Binding consequence:** the priced proposal drops from "two switches" to **one switch** (and zero for
a pull engine family). The house note claiming a 503 path is FALSE and must not be cited.

---

## 4. THE RECEIPT JOIN IS **PROVABLY ABSENT IN BOTH DIRECTIONS**

- Schema sweep: **1,286 columns / 118 tables**; **3 slug-tables × 39 instance-tables = EMPTY
  INTERSECTION**; `checkpoint_blobs` has no `instance_id` (probe finding, relayed).
- Code proof: `make_retrieval_recorder`'s signature (`daemon/services/pok_injection.py:645-652`,
  verified) has **no instance parameter**, and `admit_view` (`daemon/services/pok_injection.py:318-329`,
  verified) has **no instance/turn/task parameter**.

### THE ALTER TARGET — CONFIRMED AND QUANTIFIED

**One additive `instance_id TEXT` on `pok_write_gate_ledger`**, threaded at the two call sites —
**BOTH SEAMS ALREADY HOLD `instance_id`** (`daemon/services/pok_context.py:118` and
`daemon/services/pok_ari_seam.py:107` — verified); it is simply not forwarded.

- Cost: **~350 rows/day** (per-event, with a slug array) or **~2,844 rows/day** (per-slug, doubling
  the injection leg).
- Measured: **2,802 injection events, avg 8.12 slugs/event (min 3, max 40)** — probe finding, relayed.
- The ledger already has `candidate_slug`, `target_slug`, `entry_id`, `agent_id`, `source`
  (`daemon/repositories/pok/models.py:544-647` — verified). It has **no `instance_id`** — verified.
- The two `make_retrieval_recorder(...)` call sites are `daemon/services/pok_context.py:207` and
  `daemon/services/pok_ari_seam.py:188` — verified. **These are the two seams to thread.**

### THE NO-MIGRATION ALTERNATIVE (named option, with its own cost)

A `pok_injection_receipt` JSONB key on `instances.metadata` at the consumer
(`daemon/services/instance_messaging.py:5423` — verified: `set_metadata(instance_id,
POK_INJECTION_FLAG, True)`) — **requires the seam to hand the slug list back**.

### ⛔ FORBIDDEN — `checkpoint_blobs.thread_id` IS NOT THE DURABLE RECEIPT

It **is** `instance_id` by construction and recovers an exact slug set for 956 instances (avg 7.51),
but it is **a PARSE, not a key**, with **35.3% coverage**, and it is **swept by the 168 h TTL**
(3,919 blobs today vs 38,406 on 2026-11-23). Any plan that proposes it as the durable receipt is
wrong on the evidence.

---

## 5. ONE RECEIPT FOR ALL MECHANISMS IS **NOT AVAILABLE AT ANY SINGLE SEAM**

- `assemble_context_messages` (`daemon/services/context_messages.py:2528` — verified) contains
  **EIGHT per-mechanism seams**. The generic OUTPUT shape is uniform, but **THE GENERIC DECISION
  POINT DOES NOT EXIST**.
- By the time control returns, **EVERY EXCLUDED SET HAS BEEN DISCARDED INSIDE EACH BUILDER**:
  - POK — `admit_view` discards per-unit cost on rejection (`daemon/services/pok_injection.py:410-414`
    region — the body-budget binary search; the per-unit costs are gone);
  - blueprint — `ScopeOutcome.detail` computed then discarded (`daemon/services/context_messages.py:2538`
    returns `outcome.text` only — verified);
  - RAG — `MatchedFile` scores dropped (`daemon/services/context_messages.py:2959` region — verified).
- The one generic observation surface (`_make_context_message`) records only what was **INCLUDED**,
  never EXCLUDED.

**Binding consequence:** capturing exclusions requires **N per-mechanism receipts** OR **threading a
Receipt accumulator through each builder's admission call (a REFACTOR, not a hook)**. **The plan
MUST state which route it takes and PRICE it.**

---

## 6. THE CARRIER ENUM MUST BE RECONCILED: **9 (the spec) vs 13 `CONTEXT_KIND_*` constants vs ~16 INJECTORS**

- **Twelve `[SYSTEM CONTEXT:]` carriers**: `context_messages.py:1445`, `:1592`, `:1615`, `:1709`,
  `:1768`, `:2042`, `:3055`, `:431`; `pok_context.py:71`; `memoir_briefing.py:863`, `:667`;
  `joined_room_context.py:418` — PLUS task context, symptom repair, the attestation pair, the RAM
  `set_injection` lane, and the persona system prompt (`loader.py:989`, assembled `:1027-1083`)
  ⇒ **~16 injectors**.
- **13 `CONTEXT_KIND_*` constants exist** — `daemon/services/context_messages.py:131-246` (verified;
  the file has 38 `CONTEXT_KIND_` occurrences including uses). `CONTEXT_KIND_CHILD_REPORT_CHECK`
  (`:205`) is **RETAINED WITH NO PRODUCER** — verified as the named dead constant.

**Binding:** use the **`CONTEXT_KIND_*` vocabulary as the enum source** and **name the dead
constant** (`child_report_check`). The plan must reconcile 9 / 13 / ~16 explicitly — the review's
"NINE carriers" is a SPEC number, not a code-derived count, and the consolidation map must say so.

---

## 7. THE BUDGETS ARE **SIX, NOT FOUR** — and each has a MEASURED data source

| # | Budget | Where | What survives | What is LOST |
|---|---|---|---|---|
| 1 | `POK_BLOCK_MAX_CHARS` 2,900 + `POK_BLOCK_MAX_ENTRIES` 8 (+ curated 2, pinned 2) | POK admission | omitted COUNT + `visible_total` | **WHICH budget cut a row; the excluded slugs** |
| 2 | `max_inject_skills=2` (`daemon/config.py:6735` — verified) | skill search | the drop happens INSIDE the search (`skill_search_service.py:1691`) and never reaches the injector | — (the skills carrier is **UNBOUNDED IN BYTES** once selected) |
| 3 | blueprint `SCOPE_TAU` 0.70 + `BUDGET_TOKENS_CL100K` 2338 + `max_results` 5 | blueprint scoping | observable ONLY AS PROSE ("{retained} of {total} sections retained") | `ScopeOutcome.detail` — `retained_trimmable_paragraphs`, `area_paragraphs`, `scoped_chars`, the fired rule — COMPUTED AND DISCARDED |
| 4 | `POK_METADATA_SECTION_CAP_CHARS` 16,384 + key cap 2,000 | metadata | the shed COUNT (`_omitted_metadata_keys`) | the shed ORDER. The constant's NAME is a historical artifact (no second 16,384 budget) |
| 5 | `_CRITICAL_NOTES_DEFAULT_SECTION_CHAR_CAP` 12,000 + `tail_cap` 6 (`daemon/services/context_messages.py:868` — verified) | critical notes | the dropped COUNT is **in-band** — the best of the six | which keys |
| 6 | `SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS` 25,000 (`daemon/services/context_messages.py:269` — verified) | snapshot digest | the truncation fact is an in-band hint line with **no flag/count/offset** | everything structured |

**⇒ NO BUDGET CUT IS OBSERVABLE AS A STRUCTURED RECEIPT FIELD AT ANY SEAM** — **2 of 6** expose a
count in-band; **3** need a small code change (return the cut set / the detail); **1** is dropped
before admission (budget #2).

**Binding:** C15's "FOUR silent budgets" is superseded — **SIX**, each with a named per-budget data
source and a named observability class. The skills carrier is a **SEARCH-RESULT cap, not a delivery
cap** — the plan must not describe it as a delivery budget.

---

## 8. THE **USED STAGE** IS CLOSED FOR EXACTLY ONE MECHANISM: **SKILLS**

- `skill_usage_records`: `skill_id`, `instance_id`, `selected`, `applied`, `task_succeeded`,
  `feedback_applied`, `feedback_usefulness`, `feedback_improvement` ⇒
  **ELIGIBLE → ADMITTED → INJECTED → USED** closed. Caveat: **per-skill-AT-COMPLETION, not per-turn.**
- **POK'S USED STAGE IS STRUCTURALLY UNREPRESENTABLE**: `access_count` is **query-path only**; the
  ledger records **injection, not use**; and **there is NO `pok_feedback` tool**.
- For RAG / snapshot / blueprint / project metadata / critical notes / memoir: **no usage table, no
  feedback hook, no per-item access log.**

**⇒ The D bucket cannot be computed for most carriers even in principle — this is WHY the
handed-over baseline reads D=0-BY-PROOF. The report states it as a STRUCTURAL LIMIT, not a gap to be
closed.** (This overrides the earlier steer's "C/D split" framing where it implied D was merely
"unresolved".)

---

## 9. THE ARBITRATION GAP IS NOW NAMED: `plane_workspace_discipline` IN **FOUR** CARRIERS WITH NOTHING RECONCILING THEM

1. the **POK store**;
2. the **project-metadata carrier** — because it is literally in `POK_METADATA_ALLOWLIST`
   (`daemon/services/context_messages.py:1159-1172` — verified: `plane_workspace_discipline` is an
   allowlisted key) ⇒ **DESIGNED TO BE INJECTED TWICE IN THE SAME TURN**;
3. the **critical notes** (cn `5c1d9535`);
4. the **dispatch system context**.

**Proof of absence** (verified by the planning lane):
- `grep -rn 'arbitrat|precedence'` over the five context files ⇒ **exactly TWO unrelated hits**
  (one is `context_messages.py:963` — a comment, unrelated);
- **`grep -c 'hashlib|sha256' daemon/services/context_messages.py` = 0** — **THERE IS NOT EVEN
  CONTENT-HASH COMPARISON AT THE SEAM TO DETECT DUPLICATION**;
- the only cross-block logic is `_dedupe_turn1_skills` (**within**-mechanism).

**Second instance:** `source-01-never-read-the-checkout` is duplicated into skill bodies ⇒ **POK's own
admission renders two assertions of the same invariant adjacently with no merge.**

**Binding:** this is **the consolidation map's arbitration point AND the report's headline**.

---

## 10. TWO CROSS-LANE COLLISIONS TO COORDINATE BEFORE ANYTHING LANDS

- **(a) "POK Injection Ledger Readiness Audit" worker (`edc5eca8`)** — running on the **SAME ledger**
  this lane's `instance_id` column touches.
- **(b) "Snapshot Metric Substrate" coder lane (`31e4523e`)** — building a metric substrate **THE
  ENGINE LANE CONSUMES BY NAME**, with **the family naming FIXED AS FINAL** ⇒ **the engine's family
  names must be COORDINATED with that lane, not chosen independently.**
- The engine's own receipt substrate is **`engine_runs`** — **13 cols**: `job_id`, `service_tag`,
  `started_at`, `finished_at`, `outcome`, `skip_reason`, `duration_seconds`, `attempt`, `error_class`,
  `error_digest`, `boot_id`, `host_pid` (+ `id`) — **append-only, restart-safe, NOT behind
  `limits.metrics_enabled`** — **plus an `instance_id` column** to add. Live **46,142/46,142
  SKIPPED_SHADOW** (probe finding, relayed).
- ⛔ **The pattern the engine must NOT repeat:** the tool-usage tap **RESOLVES `instance_id` per batch**
  (`daemon/services/tool_usage_observation.py:466-478` — verified) and then **DELETES it at the ledger
  boundary** (`:268`, `:271` — verified) — a deliberate drop.

**Binding:** the plan carries a **coordination section** naming (a) and (b), states the shared-surface
risks, and proposes the coordination mechanism (who contacts which lane, and what is fixed vs
negotiable). It also names `engine_runs` + `instance_id` as the engine's receipt substrate and states
that the engine does NOT drop `instance_id` at its own ledger boundary.

---

## PLANNING-LANE VERIFICATION TABLE (independently re-verified at `4bf02c122`)

| Claim | Verdict | Anchor |
|---|---|---|
| `grep metrics_gate daemon/routers/metrics.py` = 0 | **CONFIRMED** | — |
| The knob's two call sites | **CONFIRMED** | `daemon/services/metrics_census.py:355-364` (`_gate`), `daemon/services/metrics_listener.py:486-497` (`_gate`) |
| F24 ANDs the global gate | **CONFIRMED** | `daemon/services/metrics_query/wiring/w5.py:55`, `:179` |
| `register_pull_adapter(family, adapter)` | **CONFIRMED** | `daemon/services/metrics_query/wiring/registry.py:187` |
| `adapt_f23` pull shape (`.set(value, **labels)`) | **CONFIRMED** | `daemon/services/metrics_query/wiring/w4.py:260-310` |
| Roster = one `chart_role=` kwarg + one row, no door/FE edit | **CONFIRMED** | `daemon/services/metrics_query/roster.py:14-15` |
| `decision_overlay` registers through the same registrar | **CONFIRMED** | `daemon/services/decision/metrics.py:219`, `:241`, `:263` |
| Auth middleware + `app.state.auth_config` set in the same block | **CONFIRMED** | `daemon/api.py:7138-7144` |
| `make_retrieval_recorder` has NO instance parameter | **CONFIRMED** | `daemon/services/pok_injection.py:645-652` |
| `admit_view` has no instance/turn/task parameter | **CONFIRMED** | `daemon/services/pok_injection.py:318-329` |
| Both POK seams already hold `instance_id` | **CONFIRMED** | `daemon/services/pok_context.py:118`, `daemon/services/pok_ari_seam.py:107` |
| The two recorder call sites to thread | **CONFIRMED** | `daemon/services/pok_context.py:207`, `daemon/services/pok_ari_seam.py:188` |
| `pok_write_gate_ledger` has NO `instance_id` (has slug/entry_id/agent_id/source) | **CONFIRMED** | `daemon/repositories/pok/models.py:544-647` |
| `assemble_context_messages` is the orchestrator | **CONFIRMED** | `daemon/services/context_messages.py:2528` |
| `scope outcome` returns `outcome.text` only (detail discarded) | **CONFIRMED** | `daemon/services/context_messages.py:2538` region |
| `grep -c 'hashlib\|sha256' context_messages.py` = 0 | **CONFIRMED** | — |
| `grep 'arbitrat\|precedence'` over the 5 context files ⇒ 2 unrelated hits | **CONFIRMED** | — |
| `plane_workspace_discipline` IS in `POK_METADATA_ALLOWLIST` | **CONFIRMED** | `daemon/services/context_messages.py:1159-1172` |
| 13 `CONTEXT_KIND_*` constants; `child_report_check` at `:205` | **CONFIRMED** | `daemon/services/context_messages.py:131-246` |
| `SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS = 25_000` | **CONFIRMED** | `daemon/services/context_messages.py:269` |
| `_CRITICAL_NOTES_DEFAULT_SECTION_CHAR_CAP = 12000` | **CONFIRMED** | `daemon/services/context_messages.py:868` |
| `max_inject_skills` default 2 | **CONFIRMED** | `daemon/config.py:6735` |
| `instance_messaging` POK injection flag write | **CONFIRMED** | `daemon/services/instance_messaging.py:5423` region |
| `engine_runs` has `host_pid` (13-col shape) | **CONFIRMED** | `daemon/repositories/engine/models.py:421` (plus `:339-420`) |
| tool-usage tap resolves `instance_id` then drops it at the ledger boundary | **CONFIRMED** | `daemon/services/tool_usage_observation.py:466-478`, `:268`, `:271` |
| `POK_INJECTION_FLAG` / `pok_block_present` consumer | **CONFIRMED** | `daemon/services/instance_messaging.py:5415-5432` |
| 21/37 families live; 503 unreachable; env tier wins; cn 09934459 false; 1,286 cols / 118 tables; empty intersection; 2,802 events @ 8.12 slugs; 35.3% checkpoint coverage; 46,142 SKIPPED_SHADOW | **NOT independently verifiable from a read-only checkout** (live-DB / live-pid facts) — cited as "probe finding, relayed" | — |

**House rule honored:** `source-01-never-read-the-checkout` — every code claim above was re-read in the
WORKTREE at the plan's base, not taken from memory or from the live install.
