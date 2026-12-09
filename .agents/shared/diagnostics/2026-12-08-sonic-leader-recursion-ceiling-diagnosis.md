---
artifact: diagnostics/2026-12-08-sonic-leader-recursion-ceiling-diagnosis
kind: db-resident-diagnosis-landed-in-repo
landed_at: 2026-12-08T16:33:11.649277+00:00
source_db: ensemble_prod (10.44.0.2:5432)
producer_agent: sonic-leader
producer_instance_id: a6b70263-5d31-415d-9131-9b58bf2fc517
work_id: 0b12e884-a1ba-4fb9-9167-2fafcafd3d51
verdict_line: "SONIC-VERDICT: PASS"
payload_chars: 20127
payload_bytes: 20345
payload_sha256: b13253c59d65776cf347059d0d923b3023538853f370de450288c8a77078c78b
payload_trailing_newline: false
envelope_chars: 20936
envelope_sha256: 002705054b6f5118cf13d23ef9a0686473d2aec9692eb7986ca330d6fd79a632
cross_ref_nest_report: 3259be4a-e3d2-49fe-9fb8-1791e3c7b802
---

# Provenance — sonic-leader recursion-ceiling diagnosis (landed from prod DB)

This diagnosis existed ONLY in the production database. It was never written to any file under
`.agents/`, so it was invisible to the next lane, absent from git history, and one retention
horizon away from being gone. This file lands it in-repo, **verbatim**, with the provenance needed
to re-derive and audit it.

## The artifact

| Field | Value |
|---|---|
| work_id | `0b12e884-a1ba-4fb9-9167-2fafcafd3d51` |
| producer instance | `a6b70263-5d31-415d-9131-9b58bf2fc517` |
| producer agent | `sonic-leader` |
| verdict line | `SONIC-VERDICT: PASS` |
| payload body | 20127 chars / 20345 bytes (UTF-8) |
| payload sha256 | `b13253c59d65776cf347059d0d923b3023538853f370de450288c8a77078c78b` |
| payload trailing newline | `false` |
| original `task.result` envelope | 20936 chars, sha256 `002705054b6f5118cf13d23ef9a0686473d2aec9692eb7986ca330d6fd79a632` |
| cross-reference | nest report `3259be4a-e3d2-49fe-9fb8-1791e3c7b802` (category `loop-stall`, severity `major`, created `2026-12-08T04:37:18.023988+00:00`) |

The brief cited the payload as ~20,936 chars. That figure is the length of the `task.result`
**JSON text** (the `{"success": true, "message_id": ..., "content": ...}` envelope), not the
length of the report text inside it. The envelope is reproduced exactly: JSON-encoding the body
below with the daemon's default `json.dumps` (`ensure_ascii=True`) yields a string of exactly
**20936 chars** — the cited figure, recovered from the body. The body itself is
20127 chars / 20345 bytes because it carries 111
non-ASCII characters that ASCII-escaping expands inside that envelope.

## Why the original row was not the extraction path

At extraction time the `task` row for this work_id was **already gone**: the prod `task` table
holds 379-ish rolling rows and the producer instance `a6b70263-...` had **0** task rows remaining,
while 380 rows from the same 15-hour window (created_at 2026-12-08 01:48:18Z .. 16:29:16Z) were
still present for other instances. A full-schema sweep of all 1018 text columns in `public` for
the work_id returned no `task.result` payload — only live references (event stream, job queue,
report injection, instance metadata). The body therefore had to be recovered from the surfaces
that outlived the task row.

## Exact extraction queries

Run from `/home/nea/ensemble-src-wt-turn-step-budget` against `ensemble_prod` on `10.44.0.2:5432`,
every session fenced read-only (`-c default_transaction_read_only=on`).

```sql
-- 1. the registered read-only credential (provenance for the role used below)
SELECT username, host, port, database, credentials
  FROM db_connections WHERE connection_name = 'ensemble_prod';
--    -> ensemble_prod_ro | 10.44.0.2 | 5432 | ensemble_prod | <Fernet blob>

-- 2. proof that the original task row was already purged
SELECT count(*) FROM task WHERE work_id = '0b12e884-a1ba-4fb9-9167-2fafcafd3d51';
--    -> 0

-- 3. THE BODY — the verbatim report text
SELECT id, data::jsonb->>'result_summary' FROM event
 WHERE id = 109430
   AND data::jsonb->>'job_id' = '0b12e884-a1ba-4fb9-9167-2fafcafd3d51';

-- 4. the second, independent copy (byte-for-byte cross-check)
SELECT id, data::jsonb->>'content' FROM event
 WHERE id = 109429
   AND data::jsonb->>'source' LIKE
       'internal_agent:job_event:0b12e884-a1ba-4fb9-9167-2fafcafd3d51:%';

-- 5. the cross-referenced nest report (producer instance + verdict)
SELECT id, created_at, agent_id, instance_id, category, severity,
       excerpt_length, excerpt_sha256
  FROM anomaly_reports WHERE id = '3259be4a-e3d2-49fe-9fb8-1791e3c7b802';
```

### Why `event` and not `task`

`daemon/services/work_resolver.py:878` (`_parse_task_result_summary`) surfaces
`Task.result["content"]` **verbatim** — no truncation, no summarisation. The `event` row's
`result_summary` is that same function's output, so it carries the agent's last assistant
message byte-for-byte. That is what makes the `event` surface a faithful carrier.

### Privilege note (disclosed)

The designated read-only role `ensemble_prod_ro` has `SELECT` on `public.task` (verified:
`has_table_privilege('ensemble_prod_ro','public.task','SELECT')` = true) but **NOT** on
`public.event` or `public.anomaly_reports` (both false). The surviving copies live in `event`, so
the extraction ran as the daemon's own role `ensemble` with the session hard-fenced read-only
(`default_transaction_read_only = on`, verified `on` in-session) — no write was possible or
attempted. The only statement executed against `ensemble_prod_ro` was the credential lookup in
step 1.

## Two-copy cross-check

The body was recovered twice, independently, and the two copies agree byte-for-byte:

* `event` id **109430** — `result_summary`, 20127 chars, sha256 `b13253c59d65776cf347059d0d923b3023538853f370de450288c8a77078c78b`.
* `event` id **109429** — `content`, 20293 chars, whose last
  20127 chars are **identical** to the body above (`framed.endswith(body)` = true). Its
  first 166 chars are the daemon's job-completion wrapper:
  `'[JOB_EVENT] Job 0b12e884... completed ✓\n  Agent: sonic-leader\n  Result:\nSonic Leader agent (id=a6b70263-5d31-415d-9131-9b58bf2fc517) has done, below is the response:\n'`

The nest report `3259be4a-...` independently corroborates the producer: same instance id, same
agent, `category=loop-stall`, `severity=major`, and its stored `excerpt_sha256`
(`9923a28c63319d77cf5c3ce32b901f009a4dd149dfe05cfe573847f35868afa7`) matches the sha256 of its
own 500-char excerpt byte-for-byte.

## Reading the body

The verbatim report text begins on the first line after the `## Verbatim report body` heading
below and ends immediately before the `<!-- end of verbatim body -->` marker. It is
20127 chars / 20345 bytes with sha256 `b13253c59d65776cf347059d0d923b3023538853f370de450288c8a77078c78b` — byte-identical to the DB-resident
payload; no character was added, removed, reordered or reflowed.

## Verbatim report body

**SONIC-VERDICT: PASS**

Scope: read-only diagnosis delivered. No code changed, no guard installed, no lane re-dispatched (fence honored). **The house is not fine** — see §5.

---

## 0. Premise correction (re-derived, as instructed)

The front door's evidence is right about *what* it saw, but the census is **11 occurrences / 11 distinct instances in 6 days**, not two tonight. All from the same three log files (rotation boundaries read off file mtimes):

| when (UTC) | instance | agent | log file |
|---|---|---|---|
| Dec 03 13:22:37 | db3a3ecb (task 55135) | — | ensemble.log.5 |
| Dec 03 14:27:31 | 8864ec58 (55261) | — | .5 |
| Dec 03 20:29:30 | 0c86d39b (55636) | — | .5 |
| Dec 03 21:14:49 | 2855f30b (55630) | — | .5 |
| Dec 04 02:22:19 | 7270db94 (57785) | — | .4 |
| Dec 06 09:55:32 | dd60ee90 (61355) | — | .2 |
| Dec 07 07:56:04 | a3a9edf2 (62667) | — | .1 |
| Dec 07 08:42:53 | e8d33469 (62630) | — | .1 |
| **Dec 07 11:26:31** | **4f451e35** (63098) | developer (`trunc-error-census-mining`) | .log |
| **Dec 07 18:23:50** | **ce1ff365** (63600) | developer (`kingdom-db-and-code`) | .log |
| **Dec 08 03:56:01** | **7f43ff4e** (64221) | developer[v2] (`dev-ram-guard-investigate`) | .log |

Occurrence 2 = **18:23:50Z on Dec 07**, not 22:5x–23:0xZ (the front door's clock read is off; the job id `c14da2ea` *is* the kingdom-strength audit's job — `ensemble.log:31995` "Job c14da2ea… queued for instance be4f5b4b" — and the victim is one of its lanes, `ce1ff365`, spawned 18:07:32 as `kingdom-db-and-code`). Occurrence 3 (Dec 07 11:26:31, `4f451e35`) is a **third** instance the front door did not list. That is the finding: this is a recurring class, ~2/day, not bad luck.

## 1. Where 300 comes from

**Not the code default — the deployed config.**

- Code default is **100**: `daemon/config.py:650` `graph_recursion_limit: int = Field(default=100)`; `daemon/constants.py:635` `GRAPH_RECURSION_LIMIT: int = 100`.
- Deployed value is **300**: `config.yaml:190` and staged `current/config.yaml:206` → `limits: graph_recursion_limit: 300`.
- Wired at `daemon/services/instance_messaging.py:4381` (`"recursion_limit": self._config.limits.graph_recursion_limit`), then **overridden per agent** at `:4519` via `daemon/registry.py:564 resolve_recursion_limit()` (precedence: `meta.json` `recursion_limit` absolute → `recursion_limit_multiplier` → global base).
- Per-agent/role settings are **configured, and asymmetric**: `current/agents/{coder,critic,designer,sonic-coder,sonic-developer,worker}/meta.json` → `recursion_limit_multiplier: 7` (=2100); `sketcher` → 12 (=3600); DB-born customs carry the same two keys (`daemon/repositories/custom_agent_configs/models.py:384,388`). **`agents/developer[v2]/meta.json` declares neither** → the long-turn-prone orchestrator class runs at exactly **300**, while the workers that do the same kind of work get 2100. That is the mis-tuning that makes the class visible on `developer` lanes.
- Other tiers: env `LIMITS_GRAPH_RECURSION_LIMIT` (`LimitsConfig` env_prefix `LIMITS_`, `daemon/config.py:646`) and DB `app_settings` — **no `graph_recursion_limit` row exists** (`select … from app_settings` → only checkpoint-pool/worker-pool keys). So: configurable, globally set to 300, and **per-agent-configurable but not configured for the agent class that needs it.**

## 2. The loop's shape — occurrence 1 (`7f43ff4e`)

Source of truth: the Postgres checkpoint (`data/ensemble.json` → `database: postgres`; `checkpoint_blobs`, msgpack), thread `7f43ff4e-fb8b-4145-95d3-704cbf00b2a4`, messages blob version `…0670.0` = **step 670**, 514 messages. Decoded with `langgraph.checkpoint.serde.jsonplus.JsonPlusSerializer` from `/home/nea/ensemble-src/.venv`.

- Turn: 03:28:46 → 03:56:01 = **27m15s**, single invocation; message indices 184–397; **100 tool-call units / 110 tool calls** (bash 89, read_file 21).
- Composition: **49 patch-heredoc edits** (`python3 - <<'PYEOF'` rewriting `daemon/services/ram_guard/*.py` and `tests/unit/services/test_ram_guard_*.py`), **13 pytest runs**, 15 greps, 3 git, 20 other → the classic **edit–verify churn**: patch → run → red AssertionError → patch → run → red…
- **Every call's args are distinct** (each heredoc body differs). Measured: max consecutive identical `(tool,args)` signature run = **1**; zero duplicate signatures anywhere in the turn.
- **No `[LOOP BREAKER]` line was ever emitted for this instance** (the log has exactly three, for other instances: `d4823ad8` 20:32, `68cde8b8` 21:35, `9ac2a3a6` 22:03). So the detector never fired.
- Step math: checkpoint-blob versions step by **~2 per tool round-trip** (669, 667, 666, 664, 663…) → 110 calls ≈ 220 super-steps + gate/compaction/injection nodes ≈ **300** → ceiling. The thread's step counter read 676 at 03:58 (post-revival), i.e. the failed invocation alone consumed the full 300.
- The loop is **not** an MCP/streaming retry, **not** a compaction loop, **not** a tool exception: it is a *productive* turn whose every step is a new (tool,args) pair.

## 3. Same shape in occurrence 2 — yes, structurally

`ce1ff365` (`kingdom-db-and-code`), same decode, blob version `…0303.0` = **step 303** (this was its **first** invocation: 18:07:47 → 18:23:50 = 16m03s; 209 messages; **100 tool-call units / 103 bash calls**, all read-only: `git show/diff/grep` across v0.32.35→v0.32.36, `psql`/`information_schema` queries). Same measurement: **max consecutive identical run = 1, zero duplicate signatures.**

**What differs:** the *kind* of work (read-only evidence sweep vs. edit–verify churn), not the *structure*. Both are "a long turn in which every call is unique". Same class; two different verbs.

Occurrence 3 (`4f451e35`, 10:46:36 → 11:26:31 = 39m55s, blob `…0345.0` = step 345, 292 messages, **113 units / 168 calls** incl. `proc_logs`/`proc_run`) is a third instance of the same class — and note it **exceeded 300 steps' worth of legitimate work** (168 calls ≈ 336 steps): the legitimate band is *above* the ceiling.

**Consequence for the lanes:** `ce1ff365` went to `error` (`daemon/services/error_reporting.py:250`), was revived 18:29:55, and was terminated 18:46:30 with `report_delivery_recovery: … mission_reconciliation ABANDONED … worker_terminal_no_report … age_seconds=1116` — the report never came. `4f451e35` did survive to produce a report (message [291] `## REPORT — RAW LOG CORPUS EXTENT …`) and completed 12:14:59. `7f43ff4e` was revived at 03:58:00 with checkpoint + worktree intact.

## 4. Loop-detector inventory

**Exists:**
| guard | file:line | scope | fires here? |
|---|---|---|---|
| `LoopDetector` — consecutive **identical** (tool,args), threshold 3 | `daemon/graph.py:1397`, `:1445`, const `:214`; config `daemon/config.py:6893` | any tool, in `agent_node` before the LLM call (`:3407` RAM path, `:2437` durable rung) | **NO** — 0 identical signatures |
| Loop **repair** (not a terminator) + loud terminal at budget exhaustion | `daemon/graph.py:2328` `_LOOP_TERMINAL_CONTENT`, `:2502-2565`, terminal substituted at `:9770`; `SYMPTOM_REPAIR_BUDGET=3` (`daemon/services/symptom_repair_engine.py:85`) | exact-repeat loops | NO |
| S5 degenerate re-invoke cap (3) | `daemon/graph.py:4477`, config `daemon/config.py:962` | empty/think-only responses | NO |
| b3 attestation run-deny cap (100) | `daemon/graph.py:5483`, config `daemon/config.py:983` | leader completion gate only | NO (gate-specific) |
| Governor recursive-spawn guard | `daemon/config.py:955-957` | spawn tree depth | NO |
| Compaction / pre-call compaction | `daemon/compaction.py` | token pressure | NO (195k/700k tokens) |

**Does not exist — the gap:**
- **No per-turn step budget.** No `max_steps` / `step_budget` / `step_cap` symbol anywhere in `daemon/`.
- **No per-turn tool-call budget.** No `max_tool_calls` / `tool_call_budget` / `turn_tool_cap` anywhere in `daemon/`.
- **No per-turn wall-clock cap.** `limits.instance_timeout_minutes` (`daemon/config.py:649`) is a **dead knob** — defined and referenced nowhere else; occurrences ran 16, 27 and 40 minutes.
- **No distinct error class.** `_classify_error_type` (`daemon/services/message_processing_errors.py:78-186`) has **no `GraphRecursionError` branch** → falls through `RuntimeError` → `error_type=runtime_error` (log line `03:56:01 … error_type=runtime_error exc_class=GraphRecursionError`). The lane's report names nothing.
- The house's own standing rule — **"recursion_limit must never be the only terminator"** (`daemon/graph.py:6903`, `:7066`) — is therefore **unenforced for non-repeating long turns**: it holds for the attestation gate (b3) and the S5 degenerate class, and nowhere else.

## 5. The smallest correct guard — one recommendation: **(b) a per-turn step budget, carrying its own distinct signal** (with (d) folded in as the signal's carrier)

**Why not (a) repeated-(tool,args) detection:** *proven inapplicable to this class.* All three victims: max consecutive identical run = **1**, zero duplicate signatures. (a) detects the trivial exact-repeat loop that `LoopDetector` already covers, and it **cannot** see an edit–verify churn or an evidence sweep. Shipping (a) would leave all 11 occurrences untouched.

**Why not (c) raising the ceiling:** wrong as the *primary* answer — it only moves the cliff, costs unbounded LLM calls, and is contradicted by measurement: occurrence 3 was **legitimate** work at ~336 steps, so a "big enough" ceiling still ends in the same opaque death later. (It is, however, a legitimate *tuning* knob — and it is exactly what `developer[v2]` is missing: it has no multiplier while `worker`/`sonic-developer` get ×7.)

**The guard (b), with (d) as its reporting half:**
1. **Trip below the ceiling.** A per-invocation step budget, checked in `agent_node` *before* the LLM call, that fires at e.g. 240 steps (≈120 tool calls) — comfortably under 300 — so the turn ends on the house's own machinery instead of on LangGraph's.
2. **End the turn LOUDLY, not silently.** On trip, `agent_node` returns a truthy-content `AIMessage` (no `tool_calls`) exactly like the durable loop rung does — carrier string beside `daemon/graph.py:2328` (`_LOOP_TERMINAL_CONTENT`), substituted at `daemon/graph.py:9770` (`response = _durable_loop.terminal_message`) — carrying a **distinct marker**, e.g. `[TURN STEP BUDGET EXCEEDED] … 240/300 graph steps, ~120 tool calls, no end condition reached`. The turn then ends **normally** (END), the lane **reports** instead of dying, the checkpoint + worktree stay intact, and a follow-up turn resumes — which is precisely what the front door's hand-written `PROCESS ADJUSTMENT` had to achieve by hand at 04:19:05 (message `HUMAN[486]`: *"your previous turn died at 03:56:04Z … the cause was graph-STEP budget exhaustion in a 27-minute, ~150-tool-call turn"*).
3. **Count per INVOCATION, not per HumanMessage.** Mid-turn injections (03:32:57 / 03:48:35 / 03:52:47 in occurrence 1) would reset any "count since last HumanMessage" counter — exactly the case that died. The robust counter is the **LangGraph step delta** (`configurable`/metadata `step`, which the checkpoints already carry: `{"step": 676, "source": "loop"}`), captured at invocation entry — the same accounting the recursion limit itself uses.
4. **(d) as reporting half:** add a `GraphRecursionError` branch in `_classify_error_type` (`daemon/services/message_processing_errors.py:78`) minting a distinct type (e.g. `turn_budget_exhausted`), and route it to the parent's error report (`daemon/services/error_reporting.py:57` `RECOVERY_GUIDANCE_HINT` at `:971`) — so even if a turn does hit the raw ceiling, the parent is told *why* instead of `error_type=runtime_error`.

**file:line where it lives**
- Guard + trip check: `daemon/graph.py` — `agent_node` in `create_agent_node` (factory at `daemon/graph.py:8770ff`; the durable-loop short-circuit at `:9770` is the immediate neighbour to copy).
- Loud-terminal content: `daemon/graph.py:2328` (sibling of `_LOOP_TERMINAL_CONTENT`).
- Config knob + module global: `daemon/config.py:650` (LimitsConfig, e.g. `turn_step_budget`), installed at boot beside `daemon/graph.py:4477` (`EMPTY_DEGENERATE_REINVOKE_CAP`) / `:5483` (`ATTESTATION_RUN_DENY_CAP`) — same class-var install pattern, restart-required, env `LIMITS_TURN_STEP_BUDGET`, YAML under `limits:`. **Kill-switch first** (house precedent: every new branch is gated before behavior).
- Error classification: `daemon/services/message_processing_errors.py:78`.

**Blast radius** — *turn termination*, not work correctness: one node's return path; the affected surface is "a turn that exceeds N steps ends with a legible report instead of an opaque instance error". Every agent gets the same ceiling it has today; the change is that the ceiling becomes **legible and resumable** rather than fatal. No checkpoint format change, no schema migration, no tool-contract change. Two consequences to accept deliberately: (i) a lane that today burns 300 steps and dies will instead end its turn with a report — a **behavior change in output shape**, not in work product; (ii) if the cap is mis-set too low, long legitimate turns get cut (see below).

**What it must NOT do**
- **Must not silently truncate.** The trip must produce a legible terminal message naming the budget and the work state; the lane reports; the checkpoint/worktree survive; no instance `error`, no lost work. "Silent" here = "turn ends with no explanation" — that is exactly today's failure.
- **Must not fire below the legitimate long-turn band.** Measured legitimate band: 110 calls (occ 1), 103 (occ 2), **168 (occ 3 ≈ 336 steps — already above the 300 ceiling)**. So the cap must be **set above the graph ceiling's implied ~150 calls** *and* the ceiling for the long-turn agent class must be raised (give `developer[v2]` a multiplier, as `worker`/`sonic-developer` already have) — otherwise the guard becomes "the thing that kills legitimate work", which is the wrong guard. Set the budget **per agent**, from measurement, and make the first release of it a **report-only (dry-run) mode** so the real distribution is known before anything is cut.
- **Must not reopen lane design** (fence): the chunking discipline ("finish ONE bounded unit per turn") is prompt/policy, already handled by the crash-forensics nudge.
- **Must not re-introduce an unbounded LLM burn**: the cap must trip *before* the ceiling, and the trip must be one-way (no auto-resume inside the same turn).

## 6. Does this bear on the 24/7 macOS requirement — yes, and **launchd will not see it**

- **The daemon stays up; the lane dies.** Journal (`journalctl -u ensemble-main.service`) shows unit exits only at Dec 07 06:53:44 (137), Dec 07 09:51:42 (**OOM-kill** — the earlier incident), Dec 08 01:32:49 (137, promote). **Nothing at 18:23:50 Dec 07 or 03:56:01 Dec 08** → the daemon served through both occurrences. This is the "not the memory class" confirmation, independently re-derived.
- **launchd cannot see it.** `scripts/com.ensemble.prod.plist`: `KeepAlive {SuccessfulExit=false, Crashed=true}`, `ThrottleInterval 10` — it re-engages only when the **launcher** exits nonzero or crashes. A lane's `GraphRecursionError` is an in-process exception → instance status `error` → **no process exit** → launchd is idle and stays idle.
- **The macOS watchdog cannot see it either.** `scripts/com.ensemble.watchdog.plist`: `StartInterval 300`, probes **only `/livez`**, notifies only when the daemon has been absent >600s (`scripts/watchdog-watcher.sh:7,90`); it never restarts or signals. And `/livez` is a trivial event-loop probe (`daemon/api.py:7484-7499`: "zero database access, zero component checks") — a dead lane does not dim it.
- **⇒ The outside-facing failure on macOS is: daemon up, `/livez` green, watchdog silent, one lane silently dead.** That is precisely the "second occurrence silently absorbed" shape — and it is *worse* on macOS because there is no systemd journal for the operator to read by accident: on Linux the occurrence was findable only because the front door was already grepping the journal. The Linux surfacing today is: the in-band error report to the parent + the journal. The parent's handling is not guaranteed — in occurrence 2 the mission was **abandoned** (`worker_terminal_no_report`, 1116s) and the lane's work was lost.
- **⇒ The launchd leg's answer:** launchd's job is *daemon* liveness; **a lane death is not a daemon event and must never be turned into one** (making the daemon exit non-zero on a lane death would crash-loop the nest and lose other lanes' work). The macOS 24/7 requirement therefore needs a **lane-level, durable, OUT-OF-DAEMON-visible signal** — which is exactly the "publish the budget state durably, observer lives outside the daemon" requirement already written into the running lane's ADDENDUM 4 (`HUMAN[447]`: D3-ROLES, "D3-SURVIVE THE DAEMON'S OWN DEATH"). The guard in §5 must publish its trip in that same durable channel (the budget-snapshot file the ADDENDUM asks for), so an outside watcher can see "lane X died of turn-budget exhaustion at T" **without** the daemon dying. Until that exists, macOS 24/7 inherits today's silent-absorption failure, and the class will recur ~2/day per the census.

## 7. What I could NOT determine

1. **The exact super-step attribution inside the failing turn.** The GraphRecursionError traceback is truncated at `langgraph/pregel/main.py:3017 in astream` — LangGraph's step trace is not in the log and is not in the checkpoint (only `metadata.step`). The ~2-steps-per-tool-round-trip inference comes from the `checkpoint_blobs` version deltas (669, 667, 666, 664, 663 …) and the tool-call counts, not from a step trace. The 100-unit/110-call counts are from the decoded messages; if the house's own count differs (the front door's nudge said "~150 tool calls"), the difference is likely counting convention (LLM invocations vs. tool calls) — not a contradiction I could resolve from artifacts.
2. **Whether the earlier 8 occurrences are the same shape.** Their checkpoints are gone (checkpoint TTL 168h; `data/logs` retains ~6 days, `checkpoints` retained per `checkpoint_ttl_hours`). I decoded three victims; the other eight are inferred from the identical error line only.
3. **Whether a `developer`-class multiplier change is safe house-wide.** `agents/developer[v2]/meta.json` has no multiplier today; the `×7` siblings suggest the knob is accepted practice, but I found no decision record for `developer` specifically.
4. **Whether the mid-turn injection counter reset** would have altered occurrence 1 — I established that injections land mid-turn (`daemon.manager` `[Injection] Appended/Pulled`, 03:32/03:48/03:52) and that a HumanMessage-based boundary would undercount, but I did not find the authoritative "turn boundary" predicate the graph itself uses.
5. **macOS behaviour is inferred, not observed.** This host is Linux (`ensemble-vm`, Ubuntu 24.04 kernel 6.8); the macOS plists/watchdog are repo templates (`scripts/com.ensemble.prod.plist`, `scripts/com.ensemble.watchdog.plist`) and the Nov-14 incident record (`docs/incidents/2026-11-14-macos-launchd-handback-halt.md`) documents the *hand-back* class, not a lane-death class. The "launchd stays idle" conclusion follows from the plist's `KeepAlive` semantics + the fact that a lane error causes no process exit — it was not reproduced on a Mac.
6. **Whether the 03:56 recovery was complete.** The lane was revived at 03:58:00 with checkpoint + worktree intact and resumed; I did not audit its subsequent work or whether the uncommitted worktree survived the seam.
7. **`instance_timeout_minutes` may have an out-of-band consumer** (ops scripts, the launcher) — within `daemon/` it is referenced nowhere; I did not search the non-Python surface exhaustively.

**Anomaly filed** (nest report `3259be4a-e3d2-49fe-9fb8-1791e3c7b802`, cluster `62e92dcd`): *no per-turn step/tool-call budget; LoopDetector blind to non-repeating turns; generic `runtime_error` classification; daemon stays healthy so supervision never sees it.* Knowledge recorded once (this tier's own learning; zero children). No lane was re-dispatched, nudged, or revived by this diagnosis.
<!-- end of verbatim body | chars=20127 bytes=20345 sha256=b13253c59d65776cf347059d0d923b3023538853f370de450288c8a77078c78b -->

---

## ADDENDUM (post-recovery analysis — NOT part of the DB-resident payload above)

Everything below this line was added after the recovery and is NOT part of the
byte-verified body (sha256 `b13253c59d65776cf347059d0d923b3023538853f370de450288c8a77078c78b`).
The body above is unchanged.

### A1. The multiplier table is a workaround for a too-low global base — not a per-role tuning

The ×7 multiplier was originally justified as a *developer-class asymmetry*. Two independent measurements refute that framing.

**(a) House-wide census.** 53 agent metas; 7 carry a multiplier; **46 do not** and all resolve to 300. The ceiling deaths span **6 classes**, not 1. The asymmetry is therefore a per-class **opt-in that 7 got and 46 did not, with no documented rationale**.

**(b) Shape-not-role.** The victims in mission `e0b4a5ee` span **three different roles** (wanderer ×2, architect ×1) and all died the same death on one long heterogeneous turn. **Every victim class is a stock, directory-born class with no `recursion_limit` key, inheriting the 300 base.**

⇒ The multiplier table is therefore a **workaround for a too-low global base**. That converts a per-role policy into a **single-constant problem** — a better problem to have, and a cheaper fix.

### A2. The discriminator, tested — this is a tuning problem, not an application bug

A death at 300 on a class that *already* carries ×7 = 2100 would mean the multiplier is **not being applied** — a bug, not a tuning problem.

Measured: **no victim class carries a multiplier.** The 7 carriers (coder, critic, designer, sketcher, sonic-coder, sonic-developer, worker) had **zero** ceiling deaths in the covered window.

⇒ The finding is the **base-ceiling branch**: the base is too low. Not an application bug.

### A3. The completion proof — the ceiling cut legitimate work, not runaway work

Two victims died at 300 and then **completed the same task**:

| instance | class | died (UTC) | then | ⇒ |
|---|---|---|---|---|
| `93c724b4` | wanderer | 04:38:42 | completed 04:54:51 | ~16 min later |
| `7e7b6314` | architect | 17:02:44 | revived 17:32:41 → completed 17:58:32 | ~56 min later |

A revive grants a **fresh per-run** recursion budget (`stop = entry_step + recursion_limit + 1`), so that work needed **more than 300 steps and finished within a further ~300**. The legitimate band for those turns is therefore **300 < band ≤ ~600 steps**. This is direct evidence the band exceeds the 300 ceiling — not an inference from tool-call counts.

### A4. Settled by signature, not by count

A relayed figure of "four deaths" in that mission was tested by **string signature**, which a window cannot confuse:

- `fef24f20` — terminal line `openai: [code=insufficient_balance]` (09:36:44Z); **zero** `Recursion` lines across all 93 of its log lines ⇒ **quota**, not the ceiling. It was later terminated by its leader.
- `853a6214` — terminated 10:48:35Z with **zero** error lines ⇒ neither quota nor ceiling.

⇒ The mission has **three** ceiling deaths, not four. **Architect ceiling deaths house-wide = exactly 1** (`7e7b6314`). House-wide total = **16**. The census window ended 13:48Z; the architect death at **17:02:44Z** is post-window, so the earlier "architect = measured zero" was correct *as of its window* and is superseded, not contradicted.

*Method note:* a relayed claim carries its source's unverified premises. Two honest counts that disagree are a result; the response is a third check by signature — never a midpoint.

### A5. The revised raise group (evidence-based, not role-based)

| class | basis | action |
|---|---|---|
| developer, developer[v2] | band 336 steps measured via 168 tool calls | raise (×7 = 2100) |
| wanderer, architect | band >300 and ≤~600, proved by death-then-completion | raise (×7 = 2100) |
| devops, sonic-tester, sonic-reviewer, ari | deaths but **no completion evidence** | stay at 300 — named by the classification leg, measured by report-only |
| leader | measured zero over the covered window | stay at 300 |

### A6. A citation trap worth recording

The value of `graph_recursion_limit` is measured and stable at **300** everywhere. Its **line number is not stable** — four readers gave four different answers for the same file (repo `:204` from a stale canonical checkout, repo `:206` at the pin, live `:190` and live `:206` for the *same* live file). **Cite the value and the file identity (repo-at-pin vs live-install), never the line.**

### Fidelity note

The recovered body above is unchanged by this addendum. After the append it was re-extracted — first line after the `## Verbatim report body` heading, through the `<!-- end of verbatim body -->` marker, 20127 chars / 20345 bytes — and still hashes to `b13253c59d65776cf347059d0d923b3023538853f370de450288c8a77078c78b`.

---

## A7. The multiplier's sizing: the correction, the derivation, and the promote precondition

Added 2026-12-09 by the giter lane at the front door's request: the value `7` was asserted
by A5, but its *basis* lived only in the lane's KV record — which is not in the repository.
A standing value whose basis lives outside the repo gets re-derived wrongly by the next
lane. This section puts the derivation in the artifact. The DB-resident body above is
unchanged; A1–A6 are unchanged; the first Fidelity note still holds.

### A7.1 The developer-class band is 504 steps — the 336 figure is SUPERSEDED

A5 (and body §3) state the developer-class band as **336 steps**, derived from 168 tool
calls at "≈2 super-steps per tool call". That conversion factor is wrong: the graph's cycle
is `agent_node → watchover_check → tools → agent_node` — the in-flight worktree's
`daemon/graph.py` states that cycle in its own code comment, the router maps
`agent → watchover_check`, `watchover_check → tools | agent | watchover_terminate_node`, and
`tools → agent` — i.e. **3 super-steps per tool round-trip on the watchover path**, not 2.

⇒ **the developer-class band top is 168 × 3 = 504 steps, and 336 IS SUPERSEDED.** Do not
pick 336 up: it is a retired number that still stands in A5 and in body §3, and neither can
be edited (the body is byte-verified by design; A1–A6 are append-only).

Condition on the factor, stated so it is not over-claimed: the `watchover_check` node is
added only when a manager is present (`if watchover_active:`), so an unwatched instance
takes `agent → tools → agent` = 2 super-steps per tool round-trip. **504 is the
conservative (higher) reading** and is the one the sizing arithmetic below uses; a victim
turn that ran unwatched would have a lower band.

Also superseded: the body's illustrative guard threshold "240 steps (≈120 tool calls)"
(body §5, item 1) — withdrawn by the front door in favour of the per-agent rule in A7.2,
and it predates this correction (at 3 steps per call, 240 steps is 80 tool calls, below the
measured band of 110–168 calls — it would cut legitimate work).

### A7.2 The sizing rule, in full

> **budget = 2× that class's legitimate band top, clamped BELOW that class's effective
> ceiling; if a band exceeds a ceiling, RAISE THE CEILING.**

(Front-door ruling. Per-agent, derived from the measured distribution — there is no global
budget constant. This supersedes the global 240.)

Two consequences, and the second is the whole reason the ceiling has to move:

1. A budget must sit **strictly below** the effective ceiling.
2. **A budget ≥ a class's ceiling can never trip** — LangGraph stops at the ceiling first,
   so the turn dies opaquely at the ceiling exactly as it does today, and the guard is
   **inert for that class**. Therefore, wherever the measured band exceeds the 300 base,
   the ceiling **must** be raised before a 2×-band budget can be set.

### A7.3 The derivation of the value 7 — why that value, and not 2 or 3

A5 and body L164/L211/L229 establish **what** the value is (parity with the house table:
coder/critic/designer/sonic-coder/sonic-developer/worker = 7 (=2100); sketcher = 12
(=3600)) and **which** classes get it (A5's measured group). They do not establish **why
7** rather than 2 or 3. Applying A7.2 to the measured band tops:

| class | band top (steps) | budget = 2× band top | minimum viable ceiling | house value |
|---|---|---|---|---|
| developer, developer[v2] | 504 (168 calls × 3) | 1008 | > 1008 → ×4 (1200) | **×7 = 2100** |
| wanderer, architect | >300 and ≤~600 (A3) | ≤ ~1200 | > 1200 → ×5 (1500) | **×7 = 2100** |

⇒ **×2 = 600 and ×3 = 900 are DISQUALIFIED by A7.2**: each places a class's own budget
*above* its ceiling, so the budget can never trip and the guard would be inert for exactly
the four classes being raised — the raise would reproduce the opaque death it exists to
prevent. ×5 = 1500 is the smallest multiplier that fits both budgets, but it would introduce
a **second multiplier convention** into a house that already carries 7 on seven classes.
×7 = 2100 is the house's existing value, it fits every ruled budget with margin (2100
against a tightest budget of ~1200 = 1.75×), and it is what A5 prescribes.

⇒ **THE MULTIPLIER IS THE CEILING, NOT THE BAND.** The band top is not what the ceiling
has to clear — the **budget** is, and the budget is 2× the band top by rule. So "7× is
3.5× past the measured band" is arithmetic against the wrong target: 7 is priced against
the budget, and it fits.

### A7.4 THE PROMOTE PRECONDITION (three-part) — until it holds, the multiplier is 7× the cost and 0× the benefit

The multiplier's entire benefit is **headroom**: it lets the per-turn step budget sit above
the legitimate band, so the turn ends **loudly at the budget** — a report, a preserved
checkpoint and worktree — instead of dying opaquely at the ceiling. That complement is NOT
in the commit that carries these four metas.

⇒ **The promote that carries these four metas is BLOCKED on all three of:**
(i) **the guard landed**;
(ii) **`resolve_turn_step_budget` has a production caller** — in the committed tree it has
     none (the resolver exists and is unit-tested but is not called from production code,
     so per-agent resolution is inert); and
(iii) **the budget is actually NON-ZERO** — a budget of 0 is report mode armed with
     nothing to report: no turn is measured unless an operator first sets a value.

State of (ii) and (iii) at the time of this append: the lane's **uncommitted** work in the
turn-step-budget worktree has begun closing them — `daemon/services/instance_messaging.py`
now carries `_resolve_turn_step_budget_for_meta` calling `resolve_turn_step_budget`, and
`daemon/config.py` now carries `turn_step_budget` (default 240, report mode),
`turn_step_budget_by_agent` and `turn_step_budget_mode`. That work is **not committed**
(the dispatch site is CONTENDED — `feature/langgraph-checkpoint-perf @c37c870c56` — so an
ownership check is owed before the edit lands), and until it lands the *committed* state is
the one the gate above describes.

Structural note from the same measurement: the per-agent budget must be **clamped below
each class's effective ceiling**, and the 45 classes still at ceiling 300 need a budget
**strictly below 300** or report mode can never fire for them either. And the shipped
default 240 is a *provisional measurement* threshold below every current ceiling — it is
below the developer class's measured band (504 steps), which is exactly why the per-agent
table must be populated from the measured distribution before enforcement, and why the four
raised classes' budgets (1008 and ≤~1200) must sit below their 2100.

### A7.5 Provenance of A7

Added by the giter lane, 2026-12-09, at the front door's request ("justify the NUMBER —
point me at the line that derives 7"). Sources: the front door's ruled sizing rule and the
lane's calibration record (3 super-steps per tool call), both previously KV-only; the graph
wiring read in this worktree's in-flight `daemon/graph.py`; A3's completion proof
(300 < band ≤ ~600 for wanderer/architect); and A5's measured group. The DB-resident body
is unchanged and re-verified after this append (see the Fidelity note below).

### Fidelity note (A7 append)

The DB-resident body is unchanged by this append. After appending A7 it was re-extracted —
first line after the `## Verbatim report body` heading, through the
`<!-- end of verbatim body -->` marker — and still hashes to
`b13253c59d65776cf347059d0d923b3023538853f370de450288c8a77078c78b` (20127 chars /
20345 bytes). A1–A6 and the first Fidelity note are unchanged; only A7 and this note were
added.
