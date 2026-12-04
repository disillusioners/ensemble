# Learning Engine — REVISION 3 (errata to REVISION 2)

**Status:** AUTHORITATIVE over `_revision-2-addendum.md` where they disagree. REVISION 2 remains
authoritative over the original brief. Read order: **brief → revision-2 → THIS FILE**.

**Provenance:** the planning lane's verification explorer cross-checked all twelve REVISION 2 items
(A–L) plus the tool-usage-artifacts question against the worktree at `4bf02c122a9`. Every correction
below was then **independently re-verified by the planning lane** (anchors given). This file exists
because REVISION 2 contained claims that were propagated as verified before they were.

**⚠ TREE-SELECTION CAVEAT (the POK row `source-01-never-read-the-checkout`, live and costing).**
`/home/nea/ensemble-src` sits detached at `bf4bfde6e720` — `daemon/api.py` there is 6,543 lines
(REVISION 2's `:7134` is past EOF), and `w5.py` / `tool_usage_observation.py` **do not exist** there.
Cross-checking against the main checkout yields **false contradictions**. Every anchor below was read
in the WORKTREE `/home/nea/ensemble-src-wt-learning-engine` @ `4bf02c122a9` (origin/latest).

---

## E1. ⛔ CORRECTION TO REVISION 2 §3 — THE 503 PATH **IS** REACHABLE

REVISION 2 said "the 503 `AUTH_NOT_CONFIGURED` gate is **UNREACHABLE**". **That inference was
inverted.** The same-block fact is right; the conclusion drawn from it is wrong.

- `daemon/api.py:7267` — `api_router.include_router(metrics_router)` is **UNCONDITIONAL** (no
  `if auth_enabled:` guard) (verified).
- `app.state.auth_config` has exactly **two** assignment sites — `api.py:7144` (inside
  `if auth_enabled:`) and `api.py:3828` (lifespan, `if config.auth.enabled:`) (verified). In the
  **auth-OFF posture neither runs**, so `auth_config` is unset.
- `daemon/routers/metrics.py:139-155` — `_require_auth_on`: `cfg = getattr(..., "auth_config",
  None); if cfg is None: raise 503 AUTH_NOT_CONFIGURED` (verified). Its own docstring says:
  *"The D3 fail-closed posture — auth_config absent ⇒ 503 … the deployed default is auth-OFF on a
  `0.0.0.0` bind with permissive CORS, so an open route here would publish the daemon's internals."*

**⇒ The 503 fires precisely when the middleware is ABSENT (auth-OFF). It is the designed contract,
not a dead branch.**

### What survives, and why it still matters

The **live** observation stands and is *consistent* with this: on live, `ENSEMBLE_AUTH_ENABLED=true`
is present in the env tier (probe finding, relayed), so auth is **ON**, `auth_config` **is** set, and
the door answers **200 / 401 / 302 — never 503**. The "one switch, not two" conclusion therefore
**holds on live**, but for the correct reason: *auth is already on*, not *the 503 is unreachable*.

**Binding for every plan doc:** state it as —
> "On live the D6 act is ONE switch because `ENSEMBLE_AUTH_ENABLED=true` is set in the env tier, so
> `auth_config` is populated and the door never 503s. The 503 path itself is REACHABLE and is the
> designed fail-closed contract for the auth-OFF posture; it is not a dead branch."

Any doc that says "the 503 is unreachable" must be corrected. Any doc that says "the door answers
200/401/302 on live" is correct and needs no change.

---

## E2. ⛔ CORRECTION TO REVISION 2 §4 — `checkpoint_blobs` HAS **THREE** RECLAMATION ROUTES, AND THE TIGHTEST IS **24 h**

> **E2 WAS ITSELF CORRECTED — read this version.** The first edition of this errata said
> "`maintenance.py` never mentions `checkpoint_blobs`". **That was FALSE.** It mentions the table
> **16 times** (planning-lane re-verification: `grep -c checkpoint_blobs daemon/services/maintenance.py`
> = 16). The absolute claim was wrong; the P5 worker caught it. The lesson is the same one this
> program exists to teach — an absolute ("never") asserted from a grep that was not run is the S6
> shape.

REVISION 2 (and P4's D4.12) said the blob route is "swept by the 168 h TTL". **The mechanism is
wrong in both directions — there is no 168 h TTL on blobs, and there IS a tighter route.**

**THREE reclamation routes touch `checkpoint_blobs` (all verified in the worktree):**

1. **Op B — the 168 h CHECKPOINT TTL.** `CHECKPOINT_TTL_HOURS: int = 168` (`daemon/constants.py:170`)
   drives `daemon/services/maintenance.py:2498-2509` over the **CHECKPOINTS** rows (`updated_at`).
   Blobs go when their checkpoint does.
2. **Op B2 — the TERMINAL-THREAD FULL REAP, default 24 h — THE TIGHTEST BOUND.**
   `_reap_terminal_threads` (`daemon/services/maintenance.py:2577-2645`, dispatched `:2213-2219`)
   reaps TERMINAL instances whose `updated_at` is older than
   `now − ENSEMBLE_CHECKPOINT_TERMINAL_REAP_HOURS` — **`DEFAULT_TERMINAL_REAP_HOURS = 24`**
   (`:392-410`; "7x tighter than the 168h TTL") — via `adelete_thread`, which deletes
   **`checkpoints + checkpoint_writes + checkpoint_blobs` in ONE transaction** (`:2610-2611`). Bounded
   per cycle (`DEFAULT_TERMINAL_REAP_BATCH = 50`), never raises. Kill-switch
   `ENSEMBLE_CHECKPOINT_BACKSTOP` (`:390` region).
3. **Op E — the reference-aware ANTI-JOIN PRUNE** (`daemon/services/maintenance.py:2986`,
   "Phase 1 C3"; `daemon/checkpoint_adapter.py:1031+`; `constants.py:523-569
   CHECKPOINT_BLOB_PRUNE_*`), plus the **UN_GATED backstop job** `checkpoint_backstop_prune`
   (`:328` `IdlePolicy.UN_GATED`, `run_backstop_prune` `:3039`).

**Also present and relevant:** the **`checkpoint_blobs` BYTES guard** (ITEM 2, SCOPE (c),
`maintenance.py:451-462`) — a dead-tuple-blind bloat class where `n_dead_tup` reads ZERO on a relation
carrying ~29 MB heap + ~39.1 GiB TOAST (~87% empty pages), so autovacuum never reclaims. The guard
measures BYTES (`pg_total_relation_size` + TOAST), not dead tuples.

**⇒ THE CORRECT STATEMENT:** a blob's lifetime is bounded by the **24 h terminal-thread reap** (the
tightest), not the 168 h TTL. The observed collapse (38,406 → 3,919) is real; the attribution was
wrong twice — first to a blob TTL, then to a two-step prune that omitted the 24 h route.

**The conclusion is UNCHANGED, and it is now STRONGER:** `checkpoint_blobs.thread_id` remains
**FORBIDDEN** as the durable receipt — it is a PARSE, not a key; 35.3% coverage; and its tightest
reclamation bound is **24 h**, not 168 h. A 24-hour receipt is worthless as a durable join key.

**And a correction to a correction:** the 24 h reap is an **existing self-audit surface with a real
reader** — precisely the class the consolidation map must place. Omitting it (as the first edition of
this errata did) would have hidden a surface the map exists to find.

---

## E3. ⛔ CORRECTION TO REVISION 2 — THE PROBE'S `S-UNSHIPPED` IS **WRONG**; THE PAYLOAD **SHIPS**

The eighth dark-switch instance ("tool-usage allow-list artifacts never shipped into the release
payload — S-UNSHIPPED") is **FALSE for this tree and for the live installs**.

- `scripts/upgrade/stage.sh:503-539` — `_stage_tool_usage_artifacts_generate()` **DERIVES** the
  payload at stage time and **REFUSES (rc 78)** when the generator, the interpreter or the weights are
  missing (verified at `:512`, `:525`, `:529`, `:535`).
- It creates `$stage_tmp/tool-usage-artifacts/`, copies `tool-weights.json` (`:533`) and **generates**
  `allowlists.json` from `$repo_root/agents` via `scripts/gen_tool_usage_allowlists.py` (`:534`)
  (verified).
- Live installs carry it: `/home/nea/agents-ensemble/releases/v0.32.5/tool-usage-artifacts/` =
  `allowlists.json` + `tool-weights.json`, and the same dir exists in `releases/v0.31.67/` (verified).
- **Conditional carve-out** (`stage.sh:510-522`): a tree with neither generator nor committed artifact
  stages an **EMPTY** payload dir, loudly. That is a *lane-less tree*, not a *missing payload*.

**⇒ RE-TYPE THE INSTANCE.** It is **NOT S-UNSHIPPED**. What the tree actually shows is a payload that
**ships but carries no data**: the live `tool-weights.json` content is `{}` (verified). The candidate
re-type is **S-SET-BUT-SOURCELESS** (the artifact exists end-to-end; nothing populates it) — the
registry worker must confirm the read site before fixing the subtype. **The registry's "eight named
instances" count is unchanged; one subtype changes.**

---

## E4. NUANCE — THE DOOR **DOES** READ THE SWITCH TRANSITIVELY (it just can never REFUSE)

REVISION 2 said the door "does NOT read `metrics_gate` anywhere on the REQUEST path". Narrower truth:

- `daemon/services/metrics_query/provider.py:119-132` — `census_enabled` → `self._census.gated` →
  `metrics_census.py:363 _gate()` → `metrics_gate.metrics_enabled()` (verified). The docstring itself
  says *"The query package NEVER reads the switch itself"* — a read-**through** of the census's public
  property, not a direct read.
- The switch can only **DARKEN a family** — it produces the availability reason
  `{"state": "dark", "reason": "census_gated"}` (`metrics_query/availability.py:99-100`). It can
  **never refuse a request**.

**Binding:** "never switch-gated" means *never refuses*. Say that; do not say "never reads the switch".

---

## E5. LINE-DRIFT ERRATA (citation accuracy — every doc that carries these must be corrected)

| REVISION 2 said | Actual (worktree @ `4bf02c122a9`) |
|---|---|
| `daemon/routers/metrics.py:224-231` (door contract) | **`daemon/routers/metrics.py:213-218`** (`:226-231` is the error vocabulary) |
| `daemon/services/availability.py:12-15` | **`daemon/services/metrics_query/availability.py:9-15`** (the file is not at `services/availability.py`) |
| `w5.py:55`, `:179` (F24 call sites) | those are **DOCSTRING** lines; the real read is **`w5.py:205`** (`from ...metrics_gate import metrics_enabled as _global_enabled` — a deliberate LOCAL binding so the textual census stays at two sites, `w5.py:185-191`) |
| `context_messages.py:2538` (blueprint drop) | **`context_messages.py:2518-2519`** (`if outcome.text is not None: return outcome.text`) |
| `memoir_briefing.py:667` (a carrier site) | **NOT a carrier** — it is `return capture_provenance_class_name(manager, instance_id)`. The memoir carrier is `:863` only |
| `max_results=5` in `_blueprint_scope.py` | **`blueprint_matcher.py:162`/`:188`**; `ScopeOutcome` is `_blueprint_scope.py:152-171` |
| `tail_cap=6` in `context_messages.py` | **`daemon/services/critical_notes_selector.py:66`** (plumbed via `critical_notes_selection_orchestrator.py:84`/`:106-107`); `context_messages.py:868` is the 12,000-char section cap |
| skills drop at `skill_search_service.py:1691` | the **DROP** is **`:1682`** (`candidates[:max_results]`); `:1691` is the LOW_MATCH window (`:1690-1692`) |
| `POKWriteGateLedger` "~:485-650", 13 cols | class starts **`models.py:443`** (`:485` is the `__tablename__` line); it has **24 columns** (the merge-proposal fields too) |
| `EngineRun` `:339-430` | class ends **`:424`** (`:427+` is `__all__`) |
| `metrics_census.py:355-364` | `:355-363` (the `_gate` body) |
| `metrics_listener.py:486-497` | `:482-493` (the `_gate` body); the `metrics_enabled()` call is `:497` |
| `roster.py:14-15` | `:13-16` |
| `tool_usage_observation.py:466-478` / `:268`,`:271` | resolve block `:459-466` (+ `:476-481`); the DROP is the **frozen signature** `:255-262` (no `instance_id` param) + `:270 del` + `:271` key tuple |
| `context_messages.py:1159-1172` (allowlist) | **`:1159-1173`**; `plane_workspace_discipline` is a member at **`:1162`** (also in the shed order `:1187`) |

---

## E6. THE CARRIER ENUM IS **15 REPO-WIDE, NOT 13** — AND THE PROBE MISSED EIGHT SITES

- **13** `CONTEXT_KIND_*` definitions live in `context_messages.py:131-246` (verified).
- **Two more live outside that file**: `joined_room_context.py:66 CONTEXT_KIND_JOINED_ROOM` and
  `pok_context.py:53 CONTEXT_KIND_POK` ⇒ **15 repo-wide** (verified).
- **`[SYSTEM CONTEXT:` carrier sites the probe MISSED** (all verified):
  `daemon/compaction.py:1154` ("Compacted Context"), `daemon/compaction.py:2054` ("Compaction
  Notice"), `daemon/graph.py:5191` ("Completion Check Nudge"), `daemon/graph.py:5265` and `:5277`
  ("Final Report Reminder"), `daemon/services/room_nudge.py:373` ("Team Room Nudge"),
  `context_messages.py:277` (snapshot-digest wrapper), `context_messages.py:1837` (inline auto-load
  wrapper).
- `CONTEXT_KIND_CHILD_REPORT_CHECK` — **NO PRODUCER, CONFIRMED**: every hit outside the definition is
  a READ (`attestation_resolver_activation.py:94` import, `:551`/`:804` `kwargs.get("context_kind")
  == ...`), plus its string twin `_CHILD_REPORT_CHECK_PREFIX` `:193`. The mint site is gone
  (`context_messages.py:192-205` says exactly that).

**⇒ The reconciliation is 9 (spec) / 15 (repo-wide constants) / ~16+ (injectors, and the count is
still open — eight sites were missed).** The consolidation map must use **15**, not 13, and must list
the missed sites rather than claiming a closed injector census.

---

## E7. THE BUDGET SPLIT IS **3 / 3 / 2**, NOT **2 / 3 / 1**

| Budget | Count in-band? | Anchor |
|---|---|---|
| POK block (2,900 / 8) | **YES** | `pok_injection.py:621-626` ("(N more entries not shown…)") |
| POK metadata (16,384 / 2,000) | **YES** | `_omitted_metadata_keys` (`context_messages.py:1223`, written `:1367`/`:1414`/`:1428`) |
| Critical notes (12,000 / tail 6) | **YES** | `(N additional notes not shown — use project_cn_list …)` (`context_messages.py:~953-1011`) |
| Skills (`max_inject_skills=2`) | **NO** | drop at `skill_search_service.py:1682` |
| Blueprint scope (τ 0.70 / 2338 / max 5) | **NO** | `ScopeOutcome.detail` dropped at `context_messages.py:2518-2519`; matcher max-5 at `blueprint_matcher.py:162`/`:188` |
| Snapshot digest (25,000) | **NO** | hint names the CEILING, not a dropped count (`context_messages.py:280-284`) |

**⇒ 3 of 6 expose a count in-band** (not 2), and **TWO drops happen before admission** (the skills
slice **and** the blueprint matcher's `max_results=5`), not one.

**The binding conclusion is UNCHANGED:** no budget cut is observable as a *structured receipt field*
at any seam — an in-band prose count is not a receipt field. Only the tally changes.

---

## E8. `decision_overlay` REGISTERS **19 NAMES**, NOT "19 FAMILIES"

`daemon/services/decision/metrics.py` registers **19 metric NAMES** through
`wiring_registry.register_family_metric` (`:219`/`:241`/`:263`; handles dict `:278-420`, bound
handles `:435-453`). The census count of **19 registered** families (13 IN + 6 PARTIAL) is a
different number that happens to coincide. Do not conflate them.

---

## WHAT REVISION 2 GOT RIGHT (unchanged, still binding)

- The door is never *refusing*-gated (E4 narrows the wording, not the conclusion).
- `limits.metrics_enabled` is the **census/exposition collection gate**; only F24 ANDs it.
- The **PULL-adapter publish path** (`wiring/registry.py:187-189`; `adapt_f23` at `w4.py:260-313`;
  `.set(value, **labels)` at `:299`/`:305`/`:311-313`; roster `:13-16`) — **zero flips**.
- The receipt join is **provably absent in both directions**; the ALTER target
  (`pok_write_gate_ledger` + `instance_id`, threaded at `pok_context.py:207` + `pok_ari_seam.py:188`)
  is **CONFIRMED**, and both seams hold the instance (`pok_context.py:118` `instance_id`;
  `pok_ari_seam.py:107` `current_instance_id` — note the **different parameter name**).
- `make_retrieval_recorder` has no instance parameter; `admit_view` has no instance/turn/task parameter.
- **No generic receipt decision point**; every builder discards its exclusion set internally.
- The USED stage is closed for **skills only**; D is not computable in principle for the rest.
- The arbitration gap (`plane_workspace_discipline` in four carriers; zero content-hash comparison at
  the seam; `_dedupe_turn1_skills` is within-mechanism only) — **CONFIRMED, one hit, unrelated
  (`context_messages.py:963`)**.
- `engine_runs` = **13 columns**, no `instance_id` today; the tool-usage tap drops the instance at the
  ledger boundary (by **frozen signature**, not by a `del` of a resolved value — E5 refines the
  mechanism).
- `instance_hierarchy` is transient; the rollup uses `instances.parent_id`.

---

## PLANNING-LANE RE-VERIFICATION (this file)

| Claim | Verdict | Anchor |
|---|---|---|
| `include_router(metrics_router)` unconditional | **CONFIRMED** | `daemon/api.py:7267` |
| `_require_auth_on` raises 503 on `cfg is None` | **CONFIRMED** | `daemon/routers/metrics.py:139-155` |
| `auth_config` has exactly 2 assignment sites, both auth-guarded | **CONFIRMED** | `daemon/api.py:7144`, `:3828` |
| `stage.sh` derives the tool-usage payload, rc 78 on missing inputs | **CONFIRMED** | `scripts/upgrade/stage.sh:503-539` (`:512`, `:525`, `:529`, `:535`) |
| `provider.census_enabled` reads through `CensusSampler.gated` | **CONFIRMED** | `daemon/services/metrics_query/provider.py:119-132` |
| Live `releases/v0.32.5/tool-usage-artifacts/` exists | **CONFIRMED** (directory listing) | `/home/nea/agents-ensemble/releases/v0.32.5/tool-usage-artifacts/` |
| `CHECKPOINT_TTL_HOURS = 168` over CHECKPOINTS, blobs by anti-join prune | **CONFIRMED** (explorer) | `daemon/constants.py:170`; `maintenance.py:2498-2509`; `checkpoint_adapter.py:1031+` |
| Live pid env `ENSEMBLE_AUTH_ENABLED=true` | **NOT verifiable from a read-only checkout** — "probe finding, relayed" | — |
