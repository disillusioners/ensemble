# Evidence — never-dispatched-husk-recovery (durable record; the perishable log evidence survives rotation)

Purpose: the two specimen chains below were MEASURED by the leader from live logs/DB on 2026-11-26 → 2026-11-28. Logs rotate; the DB rows get healed. This file is the durable record the plan set cites. **Hygiene (binding):** ids and timestamps only. NO secret values, NO credential fragments, NO cookie values — a credential or cookie is named by NAME and (where the leader already published one) a sha256 PREFIX, never the value. Nothing here was re-derived at plan time; the code anchors were verified read-only at HEAD 5cc5912f7 (design §0, D7).

## 1. Specimen `4ae353b5` — BY-DESIGN idle (native Discord `/new`) — the discriminator

| Fact | Value |
|---|---|
| Agent / role | Ari, ROOT, Discord `#data-center` |
| Origin | the Emperor's native `/new` slash interaction → `force_new_instance=True` (adapter.py:1153-1156) → the slash path hard-codes `discord.message_id = None` (adapter.py:1252) and returns BEFORE enqueue (registry.py:1147-1159) |
| Mapping | a Discord-root Ari mapping exists. **`discord.message_id IS NULL` is the NORMAL state for these mappings (12 of 14 at the 05:03Z census) — NOT a discriminator; DROPPED from the design (cycle-2 correction)** |
| Evidence legs | E holds: no `message_queue` row, no `task` row; idle, version 1 |
| Intent stamp | absent (pre-stamp row) ⇒ Gate 0 branch (b): the structural test decides |
| Gate 0 (R7, corrected order) | branch (b) — stamp ABSENT: `parent_id` empty ∧ `metadata.source_type = discord` ⇒ conversation ⇒ **BY_DESIGN_IDLE_INFERRED** (exempt, reported separately) |
| `_protection_reasons` | `chat-root` ⇒ protected (never a mutation target) |
| Disposition | **LEAVE** — the next `#data-center` message routes to it; a detector false-positive of class (v), not a lost message |
| Refusal rule | fails conjunct 2 (unknown intent) AND conjunct 5 (mapped chat root) — by rule, not by special case |

**Discriminator vs the zombie (why the two specimens can never be confused):**

| Input | 4ae353b5 | 375b80f3 |
|---|---|---|
| `parent_id` | null | null |
| `metadata.source_type` | `discord` | absent / `default` |
| **Gate 0** (b) — stamp absent on both | **CONVERSATION** | **WORK** |
| Evidence | empty (E holds) | NOT empty: one task row, FAILED; zero MQ; zero checkpoints |
| Latest task | none | `failed` (terminal) |
| Class | by-design idle (v) — inferred, exempt | **class 4 zombie** (latest task FAILED ⇒ actionable) |
| Disposition | LEAVE (`BY_DESIGN_IDLE_INFERRED` pre-stamp / `BY_DESIGN_IDLE` stamped) | `ZOMBIE_TERMINALIZE_TO_MATCH` → ERROR when armed |

The partition is STRUCTURAL: D3's sets are built on E (no MQ ∧ no task) — 375b80f3 has a task row and version 2, so it is in NO D3 set; Gate 1 selects exactly the complement shape (¬E with a terminal latest task). A row can never be both.

## 2. Specimen `375b80f3-f929-4a75-8e77-a05921995f47` — class 4 zombie — the measured chain

| Time (UTC, 2026-11-26) | Event | Anchor / note |
|---|---|---|
| 00:58:35 | spawned: agent `project-manager`, ROOT (`parent=None`), `source_type` absent/`default`, `model=agentic`, `source=default`, by the **job_processor task path** | no intent stamp (pre-stamp history) ⇒ Gate 0 = WORK |
| 00:58:36 | message `0d54db6d` enqueued; task `48253` (work_id `42fd1984`) PENDING | the Task + Message pair is intact here |
| 00:58:36 → 01:01:47 | claim guard blocked the claim for **3 m 11 s**: log `[GUARD] claim_pending_task returned None — 9 eligible task(s) blocked by guard` | routed **F16** (claim-guard starvation of a PENDING task on a just-spawned running root) |
| 01:01:47 | daemon restart. Boot `discard_on_startup`: `about to wipe 9 task row(s) whose JobItem is ACTIVE on an ALIVE instance` — the list names `42fd1984` | routed **F14**: the TASK row survived, the MESSAGE row is gone (task/message split; the WARNING wording says "wipe task rows") |
| 01:01:58 | task claimed → message lookup MISS → task **FAILED**. `task.error = 'Message 0d54db6d-… not found in message_queue for task 48253'` | the raise: `daemon/services/task_processor.py:418-423` (`ValueError`) |
| 01:01:58 (minute) | **ZERO log lines at any level name the task/instance** (leader measurement) | plan-time caveat (Seam E P-E.1): the pre-existing failure-path lines truncate ids to `[:8]` and carry the error TEXT — a full-id search cannot see them; which handler fired is reproduced at HEAD before E-2 |
| 01:01:58 → | **never terminalized.** The only instance→ERROR writer on the chain is `_send_error_report_db_sync` (`error_reporting.py:133`, write at `:207-208`), reachable only past `_send_error_report`'s PARENT GUARD (`:505-508`: `if not parent_id: logger.debug("has no parent, skipping error report"); return` — **no else**) | **Seam E (i)** fixes this guard |
| 01:01:58 → | observer finalize RACE-ABORTED: the JobItem mirror was already terminal — rowcount 0 → `InvalidTransitionError` (`job_feedback_observer.py` — `_finalize_instance` def `:3145` → `_finalize_instance_db_sync` def `:3605`; raise at `:4460`); the instance write (`instance.status = terminal_status`, `:4554`) was never reached. **Cycle-3 anchor pass:** that write is ALSO skipped for an already-terminal instance by the guard `elif instance.status in _TERMINAL_INSTANCE_STATUSES:` at `:4520` ⇒ a finalize can never un-terminalize an instance (NO double-flip hazard; R15) | routed **F15** |
| every sweep since | all skip: (f1) self-hold ×7 — the husk's own `running` row is the live member (**F17**); boot orphan-sweep "no checkpoint"; stranded classification `class_2` = surface-only; strand-healer needs `COMPLETED`; stale_running leg 8 scopes out FAILED-only (**F19**) | the reconcile gap Seam C Gate 1 closes |
| at measurement | status `running` for **51 h**; `last_messages []` (zero checkpointed messages); version 2 | the shape fixture `husk_zombie_375b80f3_shape` replicates EXACTLY this — never the live row |

**Recurrence (standing upstream, not a one-off):** strict failed-signature `n=1`; stranded JobItems at boot: **9** at the 01:01:47 boot, **8** at 02:59:03; stranded-running population **23** (`class_2 = 18`) at 02:59:49. Class 4 is a NEW detection leg — the first observe count is the baseline.

**Not a cause:** the request title "family full" is the request's SUBJECT line, not a cause of either chain.

**Log lines of record (verbatim where they carry only ids/counts):**
- `[GUARD] claim_pending_task returned None — 9 eligible task(s) blocked by guard`
- `discard_on_startup … about to wipe 9 task row(s) whose JobItem is ACTIVE on an ALIVE instance` (list includes `42fd1984`)
- `task.error = 'Message 0d54db6d-… not found in message_queue for task 48253'`
- Named but NOT reproduced: the DEBUG httpcore header dumps incl. a Cloudflare `__cf_bm` cookie (**F21**) — the cookie VALUE is never copied into any plan file.

## 3. Detector-split history (how the by-design family left the husk count)

| Round | Rule | Where |
|---|---|---|
| BASE (pre-lane) | the detector counts every evidence-free idle v1 root as a husk — including the `/new` mint (4ae353b5 is counted) | `instance_read.py` H legs; tester proof (1) BASE variant reproduces it |
| Round 1 (R6) — **SUPERSEDED by the cycle-2 correction (next row)** | NO stamp backfill; unstamped legacy rows classify by INFERENCE (the ROUND-1 `BY_DESIGN_IDLE_INFERRED` conjuncts — mapped root ∧ mapping minted ≤ 2 s after the instance ∧ interaction-shaped mapping `discord.message_id IS NULL` — are WITHDRAWN by D7.9(1)/(2)(b); the operative definition is 'stamp ABSENT ∧ structural CONVERSATION'); the detector reports inferred-by-design SEPARATELY from husks and never acts on them; the subject stops being counted — pinned | Seam B §2, Seam C taxonomy, proof (1) |
| Cycle 2 (R7 / D7.1.4) — SUPERSEDED in part by the correction below | the inference was narrowed to Gate-0 `CONVERSATION` rows; a WORK row stamped `none-by-design` surfaced as `HELD_USER_ORIGIN` | Seam B §2, Seam C §4/§11 (historical) |
| **Cycle-2 CORRECTION (live census 2026-11-28 05:03Z — binding)** | The mapping `discord.message_id IS NULL` signal is DROPPED (12 of 14 Discord-root Ari mappings carry NULL — sessions predating any `/new` path and a live `waiting_children` session included; the normal state). Gate 0 gets a fixed ORDER: stamp PRESENT ⇒ the stamp decides (`none-by-design` ⇒ exempt; actionable ⇒ proceed, even on a conversation root — the lost-Discord-inbound case); stamp ABSENT ⇒ the structural test (conversation ⇒ `BY_DESIGN_IDLE_INFERRED`). `HELD_USER_ORIGIN` is RETIRED. Gate 1 acts ONLY on a FAILED / CANCELLED latest task; COMPLETED is never terminalized in v1 (root ⇒ `SESSION_IDLE_BY_DESIGN`; child ⇒ `COMPLETED_NOT_LANDED_CHILD`) | Seam B §2, Seam C §4/§11.1/§11.2, design D7.9; AC-B13/B14, AC-C21/AC-C23; legs M-B12, M-C22, M-C24b |

The by-design-exempt set EQUALS the act surface's protected set because both read `_is_user_facing_root` — an exemption can never become a mutation target.

## 4. New-core verdict (NOT routed)

- **Verdict:** the recovery lane is built UNDER the new central polling/event core (`daemon/services/engine/`) as an engine-native job (`husk-recovery`) with ZERO edits to the core — per the Emperor's architectural directive (2026-11-28): new services go under the NEW core; the core may have bugs and any related root cause must be REPORTED. The core gaps G1–G13 are findings in design D4 / Seam C §6, not workarounds.
- **Old-service touch (Emperor rule 2: updating an old service = migrate it): SUPERSEDED by the cycle-4 leader ruling (B2).** The design no longer adds a read-only task-status leg to the stranded boot pass's repository: the boot pass does NOT surface class 4 (the classifier short-circuits at `task/repository.py:1697-1706` before any task read) and the lane detects class 4 on its OWN cadence via the NEW read-only method `find_terminal_task_on_non_terminal_instances` + a lane-local classifier. The boot-pass surfacing leg remains **routed as F12** (separate lane / unassigned — NOT fixed here). Nothing is migrated into the old service; the lane has no legacy twin and no private loop.
- **Not routed to the old service:** nothing. The lane has no legacy twin and no private loop.
- **Routed under R11 (findings only — carried in Seam D §11):** F14 boot discard split · F15 observer finalize race · F16 claim-guard starvation · F17 f1 self-hold · F18 recency lie (`task.started_at` does not move `last_activity_at`) · F19 stale_running leg 8 scope-out · F20 `ens_system_log_search` counter · F21 DEBUG httpcore header dumps (cookie name only) · F22 stop path janitorial-before-durability (B-5, next release) · F23 pre-existing text-bearing failure-path log lines (cycle 2) · F11–F13 hardening (declared front-facing property; boot-pass migration ticket; "no retry pending" leg) · **F24** landing ladder (parent `51239018` `waiting_children` ≥ 29 h on child `2f964ca3`, carrier completed 39 h ago; 7 completed-latest children) · **F25** 11 of 14 Discord mapping rows dangling (no `instances` row) · **F26** stale-running detector fires on a heartbeating 65-min worker turn (`last_activity_at` does not advance during a turn) · D6 F1–F4, F6–F10 · **F27** (cycle 3) — the resume-path DEAD writer (`manager.py:17076-17085`): ROUTED, not fixed, and never relied upon (leader ruling R12) · **X1** (cycle 3) — the `child_reports.py` report-mint path is owned by the liveness commission 57a9e9dd / board wi-e14ad425 via `fix/revive-wedge-terminalization` @ c3eded04a (gate-passed, UNLANDED — the owed successor); this lane's ONLY `child_reports.py` hunk is `_ghost_child_filter` `:3556-3590` (AC-C28a). · **F29** (cycle 6) — pre-existing missing `session.commit()` on the bus-present / `all_children_done` path of `_send_error_report_db_sync` (commits only at `:413`/`:434`; `WriteGuardSession.__exit__` → `close()` does not commit) ⇒ child row may stay non-terminal after a child failure; ROUTE, do not fix; child block byte-identical (AC-E2a).

## 5. Live census summary (read-only; 2026-11-28 05:03Z — the basis of the cycle-2 correction)

Scope: the 14 currently flagged instances + the engine tables + all 14 Discord-root Ari mappings. Ids/timestamps only.

| Fact | Value | Consequence |
|---|---|---|
| Flagged instances | **14** at 05:03Z | the detector's current output |
| "row exists, carrier never minted" family | **0 of 13** non-husk rows | the detector's headline class has NO genuine live member besides the by-design subject — not a defect (I1) |
| terminal-carrier / non-terminal-instance | **8 of 13** | the class-4 pool (Gate 1). **ONE definition (cycle 5, A2-2(v)): class 4 = non-terminal instance ∧ no live task ∧ LATEST task terminal {completed, failed, cancelled} — ALL detected (status-agnostic repository leg, reached ONLY via the tick's `tick_class4()` step in both modes); the classifier splits completed ⇒ observe-only (root `SESSION_IDLE_BY_DESIGN` / child `COMPLETED_NOT_LANDED_CHILD`) vs failed/cancelled ⇒ `ZOMBIE_TERMINALIZE_TO_MATCH` (armed only). The 8 terminal-carrier rows = the specimen + 7 children (rows below) ARE class-4 rows under this definition — the cycle-4 `{failed, cancelled}` detection filter would have returned only the specimen; the 3 leader roots are BY-DESIGN idle sessions (`SESSION_IDLE_BY_DESIGN`) and are NOT part of the 8** |
| **STATUS split of the terminal-carrier rows (approver 003 — final fix pass)** | **all 8 are `status='running'`; NONE is `idle`** (the specimen + the 7 completed-latest children recorded below are `running` carriers — counts as recorded in those rows, not re-measured in this pass; the 3 leader roots are by-design idle sessions, NOT part of the 8) | an `idle` ∧ `completed` row is the HEALTHY turn-end shape (design D7.2 conjunct 2; fixture `healthy_turn_end`) — never a zombie — yet under the newest-first, `limit`-bounded, cursor-less feed it OUTRANKED every older zombie, and the shared candidate cap compounded it ⇒ the class-4 source was STARVED (approver 003). RULED (a): the repository leg EXCLUDES `status='idle' ∧ latest task='completed'` at the SQL; `running` carriers (all three terminal statuses) and `idle` ∧ `failed`/`cancelled` (`ZOMBIE_IDLE_SUSPECTED`) stay in the feed; step (3) gets its OWN cap (`CLASS4_CAP_PER_TICK`) |
| healthy-idle population (`idle` ∧ latest task `completed`) | **UNMEASURED** — the census did not count it (none of the 14 flagged instances carries the shape; the fleet-wide count is unknown) | stated honestly: its SIZE was the starvation driver (a healthy set larger than the cap hides every older zombie); with the SQL exclusion the cap's reach NO LONGER DEPENDS on that population — the exclusion is what makes the feed independent of it (population-pressure pin AC-C22d). Residual, stated not fixed: a post-exclusion population larger than `CLASS4_CAP_PER_TICK` still starves its oldest rows under newest-first — the lane logs ONE id-bearing WARNING when the feed returns exactly the cap |
| `engine_runs` | **26,667** all-time, **100 % `SKIPPED_SHADOW` / SHADOW** | no engine job has ever acted on live |
| orphan-watcher | **954 runs / 24 h**, all shadow | the pilot is dormant too |
| Discord-root Ari mappings with `message_id IS NULL` | **12 of 14** — including sessions minted 11-09…11-20 (predating any `/new` path) and a live `waiting_children` session from 11-25 | the mapping NULL is the NORMAL state ⇒ signal DROPPED |
| Discord mapping rows pointing at ids with NO `instances` row | **11 of 14** (dangling) | routed **F25** |
| Leader ROOTS `running` with a COMPLETED latest task | **3** (awaiting follow-ups, by design) | `SESSION_IDLE_BY_DESIGN` — not a defect, not counted. **DB status `running`; classified `SESSION_IDLE_BY_DESIGN` — the census wording is a historical snapshot, the classification is the interpretation** |
| CHILDREN with a COMPLETED latest task | **7**; parent `51239018` in `waiting_children` ≥ 29 h on child `2f964ca3` whose carrier completed 39 h ago | `COMPLETED_NOT_LANDED_CHILD` (surface-only); routed **F24** |
| Stale-running detector on a heartbeating worker | fires on a live 65-min turn — `instances.last_activity_at` does not advance during a turn | routed **F26** (same root as F18) |
| `#data-center` inbounds | NONE landed after **11:41:37Z** on any instance | no live inbound to reconcile at census time |

## 6. Cycle-3 finding F27 — the resume path is a DEAD writer (measured, read-only, 2026-11-28)

| Fact | Value |
|---|---|
| Anchor | `daemon/manager.py:17076-17085` (the `[RESUME]` stale-task resume failure) |
| The call | `self._instance_repository.update_instance(instance_id, status=InstanceStatus.ERROR.value)` at `:17079-17082`, wrapped in `try:` `:17078` with `except Exception: pass` `:17084-17085` |
| Why it is DEAD | `update_instance` is NOT DEFINED on `InstanceRepository` — the repo exposes `update` (`repository.py:1835`), `update_status` (`:1894`), `transition_status_if` (`:1898`); `grep "\.update_instance(" daemon/ --include=*.py` returns exactly ONE hit (`manager.py:17079`) ⇒ the call raises `AttributeError`, swallowed at `:17084-17085` |
| Consequence | the resume path has NEVER set an instance to ERROR — silently non-terminal since 2026-06-17 (no error line, no status change) |
| Ruling (R12) | **ROUTE, do not fix.** The lane neither fixes nor relies on it: a one-line `update_status` fix belongs to the liveness lane's scope (it would put manager.py's resume path in this lane's edit surface). Pinned as census class `dead` (AC-E12) so nobody later relies on it. |
| Detector blind spot | a resume-path failure may not create a FAILED/CANCELLED `task` row ⇒ Seam C's Gate 1 (latest task FAILED/CANCELLED) may NEVER see this family. The gap is STATED, not implied (Seam E §3 coverage caveat). |
| Verification method | read-only `sed -n` of `daemon/manager.py:17072-17088`; `grep -n "    def update\|    def update_status\|    def transition_status_if\|    def update_instance" daemon/repositories/instance/repository.py`; `grep -rn "\.update_instance(" daemon/ --include=*.py` — all at HEAD 5cc5912f7 in the worktree `/home/nea/ensemble-src-wt-husk-recovery` |

**What this changed (binding):** (1) the mapping signal is gone from design and pins; (2) Gate 0 is evaluated stamp-FIRST, structural test only for legacy rows; (3) Gate 1 acts ONLY on FAILED / CANCELLED latest tasks — COMPLETED is never terminalized in v1; (4) the two pins that moved: the Gate-0 pin now asserts BOTH branches (AC-C21 / AC-B11 / AC-B13 — the lost-Discord-inbound case is the new discriminator, M-C22 / M-B12), and the verdict-map pin asserts the COMPLETED negatives (AC-C23 — M-C24b).
