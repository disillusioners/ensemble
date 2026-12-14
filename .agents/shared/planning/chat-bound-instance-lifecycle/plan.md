# Plan — chat-bound instance lifecycle

Worktree: `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle` — the citations below were verified against `8990fffde3db0cda96302e9b3ea10e87de84b6c3`; the worktree HEAD is now `fc11e0aec36600ede53621377682517c49363e68` (**see the base-relative note below**).
Author: consolidator (merged from part-a1r / part-a2r / part-b).

**Normative lists are single-sourced:** §3 (fence, 41 rows), §4 (release, R1–R16), §5 (five classes), §6 (observability: counters M1–M4, label vocabularies), §11 (phases). Every other section references them by number and never restates a row.

**⚠ READING RULE (B-non-blocking-6): every "zero behaviour change / byte-identical" claim in this plan is to be read as "ABSENT A FENCE-READ ERROR."** The fence's read-error posture DEFAULTS TO `fail_open` (§7.6) — NEUTRAL, today's behaviour — so an unreadable record lets the would-be-identical turn PROCEED (logged + counted + audited). `fail_closed` is ONLY an audited operator OPT-IN: under it, and only under it, an unreadable record turns a would-be-identical turn into a typed `supersession-read-failed` refusal — the one deliberate, bounded deviation (D-52).

> ## ⚠ CITATIONS ARE BASE-RELATIVE — RE-VERIFY ON `fc11e0aec`
>
> **Every `file:line` citation in this document was verified against `8990fffde3db0cda96302e9b3ea10e87de84b6c3`** — the lane's base when this plan was written. **The base has since advanced to `fc11e0aec36600ede53621377682517c49363e68`** (origin/latest moved two commits; the branch itself carries no commits of its own).
>
> **The citations are deliberately NOT mass-rewritten.** They are base-relative by design: a line number is a *hint to re-verify*, not a fact to trust. **Re-derive every anchor you act on, on `fc11e0aec`.**
>
> **The one file whose shift is known: `daemon/sources/adapters/scheduler.py` — the shift is NOT uniform.**
> - **+21 in the reuse-mode region** (verified on `fc11e0aec`): the mapping lookup `:1503-1506` → **`:1524-1527`**, the `is_active` tuple `:1528-1532` → **`:1549-1553`**.
> - **+7 in the chain-detection region**: the chain marker read `:801-806` → **`:808-813`** (`self._chain_config = dict(chain) …`).
> - **Every other anchor in that file must be re-derived, not assumed.**
>
> The same caution applies to every other path: the two moved commits touched `daemon/sources/adapters/scheduler.py` (+23/−1) and added a test file, so files *outside* the adapter are unchanged — but that is a claim to re-verify, not to assume.

---

## 1. State machine

### 1.1 What participates in state today

The instance row is `daemon/repositories/instance/models.py:47-126` (`__tablename__ = "instances"`, `:49`). The columns that participate in state, and who writes them:

| Element | Storage | Writer(s) | Note |
|---|---|---|---|
| `status` | `instances.status` — `daemon/repositories/instance/models.py:62` (indexed) | the enqueue prelude (`daemon/services/instance_messaging.py:3375`), the terminal-revive row write (`daemon/manager.py:13237`), the terminate cascade (`daemon/services/instance_lifecycle.py:5757-5823` band + the status write), pause/resume | The revive gates compare **inline tuples of `InstanceStatus.*.value`**, NOT `daemon/constants.py:1061` — `instance_messaging.py:3365-3370` and `manager.py:13205-13212` + `:13230-13235`. `daemon/constants.py:1061-1066` (`TERMINAL_INSTANCE_STATUSES`) is a *different* set, imported by `daemon/repositories/instance/repository.py:48`, `daemon/repositories/job_queue/_idle_predicate_sql.py:146`, `daemon/repositories/job_queue/repository.py:3464`, `daemon/repositories/message_queue/repository.py:27`, `daemon/repositories/task/repository.py:33`. |
| `version` | `instances.version` — `daemon/repositories/instance/models.py:70` | every enqueue bumps it (`instance_messaging.py:3516`), the revive row write bumps it (`manager.py:13241`) | a weak discriminator: **every** enqueue bumps it, terminal revival or not. |
| `last_activity_at` | `instances.last_activity_at` — `daemon/repositories/instance/models.py:72` | `instance_messaging.py:3515`, `manager.py:13240` | naive-UTC column (DC-A fix, `instance_messaging.py:3513-3514`). |
| `paused_at` | `instances.paused_at` — `daemon/repositories/instance/models.py:88` | the pause path | the PAUSED marker. |
| `instance_metadata` (JSONB, column name `metadata`) | `daemon/repositories/instance/models.py:64-67` | many (e.g. `project_injected` written by the messaging path; `dispatch_intent` read by the husk lane at `daemon/services/husk_recovery.py:703`) | the carrier the successor's opening-context note would ride (§2.8). |
| `boot_re_drive_at` | `daemon/repositories/instance/models.py:84` | boot-consistency reconciler | "advisory bookkeeping ONLY — never a status" (`:74-83`). |
| `attestation_denied_count`, `completion_gate_escalated` | `daemon/repositories/instance/models.py:90-126` | the attestation gate | orthogonal to liveness. |

**There is no supersession column** on `instances` and no supersession vocabulary anywhere in the status space (`daemon/repositories/instance/models.py:47-126`).

### 1.1.1 The status writer table (who writes `instances.status`)

The `InstanceStatus` enum has **10 members** (`daemon/repositories/instance/models.py:20-31`); `ALIVE = {idle, running, paused, queued, waiting_children}` (`daemon/constants.py:1119-1125`) and **`waiting` is in NO liveness set**. Who writes `status`:

| status | writer(s) | code |
|---|---|---|
| `idle` | row-creation default (no direct ORM assignment writer) | `daemon/repositories/instance/models.py:62` |
| `running` | the enqueue prelude flip; the turn-start revive row write | `daemon/services/instance_messaging.py:3365-3375`; `daemon/manager.py:13230-13250` |
| `paused` | the pause cascade batched SQL (running/idle/waiting_children → paused) | `daemon/services/instance_lifecycle.py:6142-6160` |
| `completed` | guarded CAS terminalizer (`WHERE status='running'`); parent finalize on child report; job observer finalize; job queue service finalize | `daemon/repositories/task/repository.py:2798-2802`; `daemon/services/child_reports.py:2092`, `:6327`; `daemon/services/error_reporting.py:427`; `daemon/services/job_feedback_observer.py:3358` (else `error` `:3360`); `daemon/services/job_queue_service.py:5353`, `:5512` |
| `error` | error reporting; resume-failure CAS | `daemon/services/error_reporting.py:298`; `daemon/services/job_feedback_observer.py:171-173`, `:1928`, `:3360`; `daemon/manager.py:17649-17653` |
| `failed` | job recovery | `daemon/services/job_recovery_service.py:4623` |
| `terminated` | terminate (UPDATE only — the row SURVIVES) | `daemon/services/instance_lifecycle.py:5627-5635` |
| `waiting_children` | parent set on dispatch/wait | `daemon/services/child_reports.py:2147`, `:3201`, `:4351`, `:4675`, `:4733`, `:4868`, `:6349`, `:6751`; `daemon/services/error_reporting.py:478` |
| `waiting` / `queued` | no direct ORM assignment writer (repo helpers only) | `daemon/repositories/instance/repository.py:2032` (`update_status`), `:2036` (`transition_status_if`) |

The **RECLAIM** path is a REVIVER, not a terminal writer: `daemon/tools/instance_ops.py:1470-1500` gates on terminal-only, then `manager.enqueue_message` at `:1539` → the enqueue prelude flips the terminal row to RUNNING at `:3375`.

**Park is orthogonal to status.** The only "park" in the tree is the question-pause tombstone: a marker in the ASKER's `instances.metadata` JSONB (`QUESTION_PAUSED_SET_METADATA_KEY`, `daemon/services/question_pause_set.py:404-496`, `_merge_record_sync` `:301-334`), read at `:499-532`, released by `release_question_paused_set` `:1250-1349`. The instances it holds are `PAUSED` in the ordinary sense (`unpause_instance_after_question_pause` flips `PAUSED → <pre_status>`, `:859-889`). So "park" = the question-pause tombstone, orthogonal to `status` exactly as the supersession record will be.

**A superseded instance can carry a STALE park tombstone.** `release_question_paused_set` is the only clearer and it is wake-shaped (`unpause_instance_after_question_pause` enqueues a wake, `:879-889`); **no code clears the tombstone at terminate or at `/new`**. Under supersession, R8 (the question-pack release, §4) covers the park tombstone on the superseded instance's own row **when present** — **CLEAR-ONLY** (R8, §4.4(c)): the marker is cleared via the wake-free `clear_question_pause_marker`, the wake is **never** enqueued, and the tombstone is **never released** (`release_question_paused_set` would wake the instance the fence forbids). R8 is idempotent, so an instance with no park tombstone is a no-op. **Ruling:** supersession CLEARS a park when one exists and never releases one. (Settles the doc-04 U12-adjacent "must §1 say" question in favour of **CLEAR-ONLY**.)

**Migration-count note (doc 04 D-6 / U9).** The project blueprint's "119 migration files, zero exceptions" is STALE: the measured count at HEAD `8990fffde` is **152** `daemon/migrations/versions/*.sql` files, and the prompt-artifact manifest carries **217** rows (`agents/.prompt-artifacts.sha256`). The blueprint rule ("every new SQLModel table requires its own `*.sql`") still holds; only the count is wrong.

### 1.2 The transition diagram

```mermaid
stateDiagram-v2
    direction TB
    [*] --> IDLE
    IDLE --> RUNNING : enqueue prelude (G1)
    WAITING_CHILDREN --> RUNNING : enqueue prelude (G1)
    COMPLETED --> RUNNING : G1 enqueue prelude / G3 revive row write
    TERMINATED --> RUNNING : G1 enqueue prelude / G3 revive row write
    ERROR --> RUNNING : G1 enqueue prelude / G3 revive row write
    FAILED --> RUNNING : G1 enqueue prelude / G3 revive row write
    RUNNING --> PAUSED : pause_instance_cascade
    PAUSED --> RUNNING : resume (DB-only PAUSED to RUNNING)
    RUNNING --> WAITING_CHILDREN : children spawned
    RUNNING --> COMPLETED : completion
    RUNNING --> TERMINATED : terminate_instance (cascades to children)
    RUNNING --> ERROR : error path
    RUNNING --> FAILED : error path
    COMPLETED --> TERMINATED : terminate_instance
    ERROR --> TERMINATED : terminate_instance
    FAILED --> TERMINATED : terminate_instance
```

The supersession transition lives on a **second, orthogonal machine** — a record, not a status:

```mermaid
stateDiagram-v2
    direction TB
    [*] --> UNRESOLVED
    UNRESOLVED --> TOMBSTONED : tombstone + ledger act row ONE txn (D-22); re-point = LATER CAS
    TOMBSTONED --> RELEASED : release list settled (idempotent; retried by the reconcile)
    UNRESOLVED --> SKIPPED : P is standing-duty (armed arm bound to P) - no tombstone, no release
```

### 1.3 Every transition, WHO may perform it, and the PRECONDITION

| # | From → To | Who (the only permitted actor) | Precondition | Code |
|---|---|---|---|---|
| T1 | `idle` → `running` | any enqueuer (the enqueue prelude) | status ∈ {idle, waiting_children} **or** terminal; NOT paused | `daemon/services/instance_messaging.py:3371-3376` (test at `:3365-3370`) |
| T2 | `waiting_children` → `running` | any enqueuer | same | `daemon/services/instance_messaging.py:3371-3376` |
| T3 | terminal → `running` (**free revive**) | any enqueuer | status ∈ {completed, terminated, error, failed} — **terminal-set membership ONLY** | `daemon/services/instance_messaging.py:3365-3375` |
| T4 | terminal → `running` (**free revive, turn-start**) | the turn funnel (`_process_message_with_tracking`) | the row is terminal at turn start; **FAIL-OPEN** by design ("a failed flip never blocks the turn") | `daemon/services/instance_messaging.py:4706-4719` (the fail-open comment at `:4705`) → `daemon/manager.py:13205-13250` |
| T5 | `running` → `paused` | `pause_instance_cascade` | — | `daemon/services/instance_lifecycle.py` (the cascade entry points documented at `:209-217`) |
| T6 | `paused` → `running` | the resume path | DB-only; the next dispatch with `is_retry=True` resumes from checkpoint | same module (resume cascade at `:236-264`) |
| T7 | `running` → `waiting_children` | the spawn path | children exist | `daemon/services/instance_lifecycle.py:2572` ("Parent-waits-for-children is now tracked via the Dependency Bus") |
| T8 | any → `terminated` | `terminate_instance` | — | `daemon/services/instance_lifecycle.py:2684-2740`; DB band `:5757-5851` |
| T9 | `running` → `completed` / `error` / `failed` | the completion/error paths | — | the completion gate / error reporting |
| T10 | `running` → `paused` is NOT reversible by a message | — | PAUSED is deliberately excluded from the revive | `daemon/services/instance_messaging.py:3346-3350`; PAUSED is not in the terminal tuples (`instance_messaging.py:3365-3370`, `manager.py:13205-13212`) |

### 1.3.1 The pause cascade contract (for T5 and the pause path)

`pause_instance_cascade` (`daemon/services/instance_lifecycle.py:3627`) is **one batched transaction** flipping `running/idle/waiting_children → paused` (`:6142-6160`; already-paused and terminal rows go to `skipped_ids`, docstring `:3672-686`). It:

- cancels in-flight LLM requests (`cancel_by_instance(node_id, USER_STOPPED)` `:3869`);
- cancels the graph task at the checkpoint boundary (`:3875`, `:3888` — the resume point);
- cancels the RAM injection (`:3907`) and the task rows via `SuspendTurn` inside a `WriteGuardSession` (all-or-nothing, `:6074-6077`);
- records `pre_pause_status` (`:3917-3923`);
- cascades to root by default (`:3729-3755`);
- applies the question-pause guard (`:3692-3727`);
- **PRESERVES dependency-bus watchers** — the bus call graph is terminate-only (`:365-370`); pause does not fire the UP side.

Enqueue never flips PAUSED (`daemon/services/instance_messaging.py:3346-3350`). Resume is `resume_instance_cascade_with_exclusions` (`daemon/services/question_pause_set.py:738+`); HTTP `POST /messages` auto-resumes a PAUSED target (`daemon/routers/messages.py:413-450`).

**Pause vs park.** The ONLY "park" in the tree is the question-pause tombstone, and it is **not a status**: it is a marker in the ASKER's `instances.metadata` JSONB (`QUESTION_PAUSED_SET_METADATA_KEY`), written by `daemon/services/question_pause_set.py:404-496` (`_merge_record_sync` at `:301-334`), read at `:499-532`, released by `release_question_paused_set` `:1250-1349`. The instances it holds are `PAUSED` in the ordinary sense (`unpause_instance_after_question_pause` flips `PAUSED → <pre_status>`, `daemon/services/question_pause_set.py:859-889`). So "park" in this plan means *the question-pause tombstone*, and it is orthogonal to `status` exactly as the supersession record will be.

**Reclaim.** `instance_reclaim` is TERMINAL-ONLY **by design** (`daemon/tools/instance_ops.py:1470-1471`; the refusal text names the rule at `:1480-1499`). A superseded instance's row stays TERMINATED (direction 2), so **reclaim would happily revive it** unless the fence refuses it first (§3, site B3).

### 1.4 Which transitions are IRREVERSIBLE today, and which a later message reverses

**Irreversible today (nothing but a manual row write reverses them):** `terminated` → any other status *except* `running`; `error`/`failed` → any status except `running`; the deletion of an instance row; the teardown band rows (`:5757-5851`).

**Reversed by a later message — the exact reversibility set:**

```
{completed, terminated, error, failed}  →  running
```

and **nothing else**. The set is produced by exactly two code shapes:

1. **G1 — the enqueue prelude** (`daemon/services/instance_messaging.py:3365-3377`). The condition is *terminal-set membership only*: no supersession check, no budget, no audit row.
2. **G3 — the manager row write** (`daemon/manager.py:13149-13262`, terminal test at `:13205-13212` and again at `:13230-13236`, write at `:13237-13250`). Same condition, same absence of checks. Callers: the turn-start funnel (`daemon/services/instance_messaging.py:4706-4719`), the RDRS parent revive (`daemon/services/report_delivery_recovery.py:1818-1823`), and the deferred-report leg (`daemon/manager.py:16206-16210`).

Two partial brakes exist and **neither is a fence**:

- the agent-tool revive-once counter (`daemon/tools/instance.py:5296-5302`) — it covers only the `send_message` path, only `ERROR`/`FAILED`, and it is **IN-MEMORY** (it resets on restart);
- the `job_continue` revive-once guard (`daemon/tools/job_queue.py:2333-2341`) — `FAILED` branch only, same in-memory counter.

`COMPLETED → running` and `TERMINATED → running` have **no** budget at all on the enqueue path.

### 1.5 The supersession transition is ORTHOGONAL to the status machine

It does **not** touch `instances.status`. The instance row stays `TERMINATED` (direction 2), so every existing liveness set, query predicate, enum pin and metrics cross-check is byte-identical for a superseded instance. The supersession fact lives in a **separate record**:

- **Carrier: the `instance_supersessions` table** (`daemon/repositories/supersession/models.py` — NEW, §8.5) — the DEDICATED state-machine + handle-list table (`predecessor_instance_id`, `successor_instance_id`, the binding-key columns, `released_handles`, `forwarded_chat_rows`, `status ∈ {pending, committed, error}`; `idx_instance_supersessions_pred` + the partial pending index + `idx_instance_supersessions_pending` are the reconcile's FIND work list). The `instance_ops_audit` table (`daemon/repositories/instance_ops/models.py:50-109`, `__tablename__ = "instance_ops_audit"` at `:93`) is the **ACT-SIDE MIRROR ONLY** (§8.2/§8.6, B2 correction — it is NOT the record the fence or the reconcile read). It is an append-only ledger with:
  - `target` — the target instance id (`:130`), indexed by `idx_instance_ops_audit_target` (`:100-103`) → **the MIRROR also names the superseded instance** (the structural fact §1 was required to settle), but the reconcile keys on the DEDICATED table (B2);
  - `action` — free text (`:128`) → a new action value `instance_supersede` needs no schema change;
  - `outcome` — one of `previewed | pending | committed | refused | error` (`:74-75`);
  - `before_snapshot` / `after_snapshot` — JSONB (`:71-73`) → `after_snapshot` is where the **released-handles receipt** lands (§4.5);
  - `idx_instance_ops_audit_outcome_created` (`:104-108`) → the MIRROR's pending-act scan — never the reconcile's work list (B2).
- **Tier:** Tier-2 **write-ahead** (`:19-24`: "They INSERT the row FIRST with `outcome="pending"` and the full intent, run the act, then UPDATE the row to `committed`/`error`. A crash mid-act leaves a durable `pending` row.") — with ONE deliberate refinement recorded in §2: the tombstone INSERT and the ledger act row commit in ONE transaction (D-22), while the binding re-point is a SEPARATE, LATER CAS (the fence is already visible when the routing move happens), and the *releases* remain a second, idempotent, retryable phase settled onto the same row.

**Why not a new `InstanceStatus` member** (direction 1): the status enum cannot carry the released-handles record; `superseded` is already a reserved token elsewhere (`daemon/constants.py:756-764` — "`superseded` is RESERVED to the mint lanes (job_continue parent-supersede) and is NEVER written by the sweep"); and `api_gate_supersede` is a live question-gate route token (`daemon/routers/instances.py:992`, `:1037`) — a vocabulary collision, not a precedent.

**Q-A IS SETTLED BY RULING (doc 04 MUST-STOP 2).** The leader's directions 1+2 settle Q-A in favour of the **orthogonal-durable-flag** option: a dedicated durable record in the instance-ops audit family, the instance row staying `TERMINATED`. This is the shape §1.6 and §1.2 already commit to. The consequence (doc 04 §3.4) is that the edit at every site splits into two shapes:

- **Flag shape (chosen):** the 30+ terminal-set sites keep their CLASS-A canonical set **untouched**; each needs a **SECOND conjunct** — a supersession-record read — before it treats a row as terminal/revivable/reapable. The canonical `daemon/constants.py:1061-1066` set does NOT gain a member.
- **Status-value shape (rejected):** CLASS A flips for free (every canonical importer follows TS-1), but the **FLIP-shaped sites** (TS-15 guard, TS-20, TS-21 in the doc 04 census) would need NEW refusal arms, because terminal membership there **AUTHORISES a flip to RUNNING** — adding `superseded` would re-animate the fenced row, not fence it.

The plan therefore commits to the flag shape and to the **refusal predicate evaluated BEFORE the flip** (§3.1) — the fence's correctness must NOT depend on ANY terminal set. This is the unintended proof of leader direction 2: under the settled design the row stays `TERMINATED`, so the FLIP-shaped sites never see `superseded` in their tuples at all.

**Fence-correctness invariant (stated for §1 and §3).** The fence reads the **record**, never `instances.status` and never any terminal-set membership. Adding or removing a member from any terminal set in `daemon/constants.py` or any of the 35 shadow copies (doc 04 §3.1) must NOT change whether a superseded instance is fenced. The fence is a refusal predicate evaluated before the enqueue prelude (G1) and before the manager revive write (G3); terminal-set membership is a separate, downstream classification concern. See §3.1 and doc 04 MUST-STOP 1.

**Settled:** the marker is the `instance_supersessions` row (§8.5); the `instance_ops_audit` row is its act-side mirror (the ledger holds the act rows); the fence reads the RECORD, never the status; the row stays `TERMINATED`.

### 1.6 Can a durable superseded marker be ADDED without widening the status enum?

**Yes — and that is the chosen shape.** Three facts make it mechanical:

1. Adding a member to `daemon/constants.py:1061-1066` would **not** fence G1/G3: both gates compare inline tuples (`daemon/services/instance_messaging.py:3365-3370`; `daemon/manager.py:13205-13212`, `:13230-13235`). A new status member would have to be edited into those tuples by hand, and would then also be picked up by the four query sites that use `instances.status NOT IN TERMINAL_INSTANCE_STATUSES` (`daemon/repositories/message_queue/repository.py:1449`, `:1753`; `daemon/repositories/task/repository.py:7087`, `:7232`).
2. The `instances` table has no supersession column, so adding one would require a new `daemon/migrations/versions/*.sql` file (the blueprint's "every new SQLModel table requires its own `*.sql`" rule is about tables; a column still belongs in the migration trail) — and it would still not carry the released-handles receipt.
3. The `instance_ops_audit` ledger already has the target column, the target index, the outcome vocabulary, the two-tier discipline, and the JSONB snapshot columns needed for the receipt. **No status widening, no enum pin change, no metrics cross-check change.**

**Settled:** the marker is the `instance_supersessions` row (§8.5); the `instance_ops_audit` row is its act-side mirror (the ledger holds the act rows); the fence reads the RECORD, never the status; the row stays `TERMINATED`.

---

## 2. The `/new` choreography

### 2.1 Today's sequence (the four-commit shape) — quoted from the investigation

From `01-investigation-turn-start-surfaces.md` (§"`/new` — the ordered sequence and its transaction boundaries"), which I re-verified in code:

1. `:1249` reads `force_new = msg.metadata.get("force_new_instance", False)` — `daemon/sources/registry.py:1249`.
2. `:1254` reads the binding with `get_instance_mapping(source_id, msg.external_user_id)` — `daemon/sources/registry.py:1254`.
3. `:1258` `delete_instance_mapping(mapping_id)` — **the mapping is deleted FIRST**, in its own committed transaction (`daemon/repositories/source/repository.py:1330-1342`) — `daemon/sources/registry.py:1258`.
4. `:1265` `await self._manager.terminate_instance(old_instance_id)` inside a `try` — **the failure is SWALLOWED** (`:1267-1268`) — `daemon/sources/registry.py:1265`.
5. `:1321-1329` `mapper.get_or_create_instance(..., force_new=force_new, …)` — the mapping is already gone, so the mapper's force-new branch (`daemon/sources/mapper.py:411-418`) is NOT taken; a new instance is spawned and the new mapping written (`daemon/sources/mapper.py:528-536`) — `daemon/sources/registry.py:1321-1329`.
6. `:1342-1347` the user payload `"✨ Started new conversation! Your chat history has been reset."` (`:1344`) sent through `adapter.send(confirmation)`; the branch **returns at `:1378`** (`# Don't queue to agent`) — `daemon/sources/registry.py:1342-1378`.

> "The atomicity gap — **FOUR separate commits, not one transaction**: mapping delete → terminate → spawn → mapping write. A crash between them leaves a binding with no target, or a live orphan with no binding." — `01-investigation-turn-start-surfaces.md:330-332`

### 2.2 Adjudication: the leader's resolution WINS — but the code forces a TWO-PHASE record (correction)

**The leader's resolution wins** (the two-phase Shape A fence — tombstone + ledger act row in ONE transaction, the in-place CAS re-point a LATER step, no delete), for the four code-grounded reasons in the previous draft (no tombstone in the four-commit shape; the delete re-opens the mapper's miss-spawn path; the swallowed terminate makes P's death uncertain; the four-commit shape cannot host "same transaction").

**But the code forces a correction that the previous draft got wrong.** The previous draft assumed the tombstone INSERT, the binding re-point UPDATE, and P's status write could commit in ONE transaction at the `/new` site (`daemon/sources/registry.py:1252-1268`). That is impossible, for two code-grounded reasons (sibling explorer's verified findings):

1. **Today only the PREDECESSOR is known at the registry site — and that is exactly what SHAPE A changes.** At `daemon/sources/registry.py:1252-1268` the successor id does not exist yet — it is minted later by `mapper.get_or_create_instance` (`:1321-1329`). The re-point (`UPDATE instance_mappings SET agent_instance_id = S`) requires S's id, so today it cannot be written at the registry site. **⇒ SHAPE A hoists the spawn** (§2.3's S4 split, `daemon/sources/mapper.py:485-493`) so that **S's id exists BEFORE the tombstone is written**. After that hoist the registry site knows BOTH ids, so the tombstone can carry `successor_instance_id` and the binding key as first-class columns — the two facts §8.2's capacity evaluation says the ledger cannot hold. **Shape A is a SCHEMA requirement, not a preference:** §8.5's table declares `successor_instance_id TEXT NOT NULL`, and a NOT NULL column can only be written if S's id already exists (architect §1.7, §3.4).
2. **A single transaction spanning delete + terminate + spawn is IMPOSSIBLE today.** Each writer owns its own Session — four separate commits (mapping delete → terminate → spawn → mapping write). The mapper's defensive re-delete at `daemon/sources/mapper.py:410-418` is **NOT** taken when the registry already deleted at `:1258`.

**Where the re-point CAN happen.** The mapper's resolution knows both ids: the predecessor from the local `mapping` dict read at `daemon/sources/mapper.py:408` (it survives the force_new delete at `:418`; its `agent_instance_id` is logged at `:416`), and the successor — which under **Shape A** is minted **before** the tombstone (§2.3's S4). The successor **CONSUMES** the binding at the atomic upsert `create_instance_mapping` (`mapper.py:528-536` → `daemon/repositories/source/repository.py:1221-1280`, `ON CONFLICT(source_id, external_user_id) DO UPDATE` that preserves `mapping_id` and `created_at`) — **which the re-point must NOT use.** ⇒ **The re-point is an in-place CAS UPDATE; it may be taken at the mapper upsert site or at the registry site — whichever holds the binding's current target — because it CAS'es on the EXPECTED PREDECESSOR, not on a location.**

**The coherent two-phase record (state this, not "one transaction").**

- **Phase 1 — INTENT + tombstone, AFTER the successor is minted (Shape A).** Mint S unbound (S4), then write the **`instance_supersessions` row** (`status="pending"`, `successor_instance_id=S`, the binding-key columns `binding_source_id` + `binding_external_user_id` — §8.5's shape) **together with** the `instance_ops_audit` ledger act row — ONE transaction, **MANDATORY** (B4; the re-point is a later CAS) — for P **before** any terminate attempt, so a crash cannot leave a predecessor that G1/G3 can still resurrect. **From this commit onward P is fenced, regardless of what happens to the terminate.**
- **Phase 2 — COMPLETION + the in-place CAS re-point.** Re-point the binding row to S with the NEW `repoint_instance_mapping` (an **in-place CAS `UPDATE`**, NOT the wholesale upsert — `create_instance_mapping` replaces `mapping_metadata` wholesale, `daemon/sources/mapper.py:502-511`, which would drop the self-alarm binding keys and re-open the E1 stranger-spawn door), mark P `TERMINATED` via the P-scoped teardown (§2.6), then run the releases (§4 — in the corrected order **R5 → R13 → R2/R14**, §4.2) and settle the row `pending → committed`.

Between the two phases the binding row still points at P, but P is fenced (Phase 1 committed), so a message landing in the window hits G1 and is refused — no new turn on P. The binding eventually re-points to S in Phase 2. This is a latency window, not a safety hole.

**The ordering window, precisely (name the exception path).** The mapping delete is written BEFORE both P's terminal mark and S's row; P is marked `TERMINATED` strictly BEFORE S's mapping write ⇒ **NO window where S consumes the binding while P is still un-marked — EXCEPT when the terminate throws** (`daemon/sources/registry.py:1267-1268` swallows it), leaving P **alive-and-UNMAPPED** (unmapped, not double-bound). Under the fence, P is still fenced (Phase 1 committed) even though its status stayed `RUNNING` — which is exactly why B12 (the additive exclusion on the auto-continue selector) is load-bearing, and why the fence reads the RECORD, not the status.

**The re-point must NOT be the wholesale upsert.** `create_instance_mapping` is `INSERT … ON CONFLICT(source_id, external_user_id) DO UPDATE` and the conflict SET **replaces `mapping_metadata` wholesale** (`daemon/repositories/source/repository.py:1221-1280`). Using it for the re-point would silently drop the self-alarm binding keys (`bound_to_caller`, `caller_instance_id`, `source` — `daemon/sources/mapper.py:133-137`, stamped by `daemon/tools/self_alarm.py:977-981`) and re-open the E1 stranger-spawn door (`daemon/sources/mapper.py:442-462`).

> **NORMATIVE (new repo method required):** `repoint_instance_mapping(source_id, external_user_id, new_agent_instance_id, expected_predecessor_instance_id)` — a **compare-and-set**: `UPDATE instance_mappings SET agent_instance_id = :new WHERE source_id = :sid AND external_user_id = :euid AND agent_instance_id = :expected_P` — that touches **no other column** and **never** uses the wholesale upsert. **The CAS IS the concurrency guard** — no `SELECT … FOR UPDATE` row lock exists today (`get_instance_mapping`, `daemon/repositories/source/repository.py:1282-1293`, is a plain read), and the CAS alone is sufficient for correctness (architect §3.2). **The loser re-reads, never overwrites:** if the CAS matches 0 rows because the other side already re-pointed, the caller re-reads the current target and either joins the in-flight supersede or refuses loudly.

### 2.3 The ordered choreography (normative) — two-phase

| Step | Action | Phase | Fence visible? | Code anchor |
|---|---|---|---|---|
| **S0** | **READ THE KILL SWITCH** (`INSTANCE_SUPERSESSION_ENABLED`, §7) — at S0, BEFORE S4's mint (B9 ruling; OFF = the LEGACY path wholesale) | read | — | §7; the registry site `daemon/sources/registry.py:1249` |
| **S1** | Read the command intent (`force_new_instance`) | — | — | `daemon/sources/registry.py:1249` |
| **S2** | Resolve the binding's **CURRENT** instance P: `get_instance_mapping(source_id, external_user_id)` | read | — | `daemon/sources/registry.py:1254`; `daemon/repositories/source/repository.py:1282-1293` |
| **S3** | **Classify P** (standing-duty? armed arms?) using the §5 predicate; if P has an armed arm → take the **SKIP branch** (§2.7) and STOP | read | — | `daemon/services/scheduling_service.py:680-690`; `daemon/tools/self_alarm.py:968-982` |
| **S4** | **Mint S unbound (SHAPE A — this step PRECEDES the tombstone):** spawn the successor instance WITHOUT writing any mapping row | own txn | — | `daemon/sources/mapper.py:485-493` — **requires a new split** (see S4 note) |
| **S5a** | **PHASE 1 — INTENT + tombstone (AFTER S4, BEFORE the terminate):** INSERT the `instance_supersessions` row (`status="pending"`, `successor_instance_id=S`, `binding_source_id`, `binding_external_user_id`, `released_handles`) **plus** the `instance_ops_audit` ledger act row (action `instance_supersede`, target P, outcome `pending`, `before_snapshot` = {status, binding, arms}) — ONE transaction, **MANDATORY** (B4: the tombstone + the ledger act row ARE the atomicity boundary; "where feasible" is deleted) — **the shared-session seam (named, iteration 002): ONE `Session`/transaction object shared by BOTH repository modules — the `instance_supersessions` INSERT (`daemon/repositories/supersession/repository.py`) and the `instance_ops_audit` INSERT (`daemon/repositories/instance_ops/repository.py`) take the SAME session and are committed ONCE; neither module opens its own session for this write** | **commit at registry site** | **YES — from this commit onward P is fenced** | `daemon/repositories/supersession/` (NEW — §8.5); `daemon/repositories/instance_ops/repository.py` (write-ahead shape, `daemon/repositories/instance_ops/models.py:19-24`) |
| **S5b-pre** | **FORWARD the pre-T queued CHAT rows to S** (§4.1 R2's source-classed release / P-17(B): the five ratified conditions — the positive chat-source rule + the machine allow-list + the unclassified-fails-closed default, the `forwarded_from_predecessor=P` marker, original order preserved, the `forwarded_chat_rows` count) — **BEFORE any `message_queue` DELETE** (B6 ruling: a queued chat row must never be destroyed before it can be forwarded) | cross-subsystem | already fenced | §4.1 R2 (`:659`); P-17(B) (`:1690`) |
| **S5b** | P's status → `TERMINATED` (P-scoped teardown, §2.6 — its `message_queue` DELETE is now MACHINE-ORIGIN ROWS ONLY, the chat rows having been forwarded at S5b-pre) — **⇒ on the `/new` path R2's `message_queue` half is a NO-OP** (the machine-origin rows were deleted HERE); R2's `message_queue` release governs the OTHER entry surfaces and the reconcile's belt-and-braces (§4.2 step 3); if this throws, it is swallowed (`registry.py:1267-1268`) and P stays alive-but-fenced-and-unmapped | commit | already fenced | `daemon/sources/registry.py:1265-1268`; §2.6 |
| **S5c** | **PHASE 2 — the in-place CAS re-point:** re-point `instance_mappings` to S via `repoint_instance_mapping` (a **compare-and-set** `UPDATE` on the EXPECTED PREDECESSOR, no wholesale metadata replacement) | commit (mapper site or registry site — whichever holds the binding's current target) | already fenced | `daemon/sources/mapper.py:528-536` (the mapper's own upsert — **NOT** this one); NEW `repoint_instance_mapping` (a CAS, §2.2) |
| **S6** | **Release P's handles** (§4), idempotent, one receipt row per handle, **in the corrected order R5 → R13 → R2/R14** (§4.2) | cross-subsystem, each idempotent | already fenced | §4 |
| **S7** | **Settle** the record: the `instance_supersessions` row `status` pending → committed (or `error`), `released_handles` = the released-handles receipt (§4.5), plus the ledger act row `outcome` pending → committed | own txn | already fenced | `daemon/repositories/supersession/` (NEW — §8.5); `daemon/repositories/instance_ops/repository.py` (`settle_audit`, `daemon/tools/instance_ops.py:1715` precedent) |
| **S8** | **Confirm S**: the user confirmation + stamp S's opening-context note | — | — | `daemon/sources/registry.py:1342-1347`; §2.8 |

> **⚠ THE ORDERING IS NORMATIVE AND IT IS SHAPE A — stated ONCE here, and §2.2 / §2.3 / §2.10 now AGREE.**
>
> **S0 (read the kill switch) → S4 (mint S unbound) → S5a (tombstone + ledger act row, ONE transaction — MANDATORY) → S5b-pre (FORWARD the pre-T queued CHAT rows — B6) → S5b (P-scoped teardown → TERMINATED; machine-origin `message_queue` DELETE only) → S5c (the in-place CAS re-point of the binding to S) → S6 (the releases, R5 → R13 → R2/R14) → S7 (settle).**
>
> **Why S4 precedes S5a (three code-grounded reasons):** (i) **§8.5's table declares `successor_instance_id TEXT NOT NULL`** — a NOT NULL column can only be written if S's id already exists ⇒ Shape A is a **schema** requirement, not a preference (architect §1.7, §3.4); (ii) the record must carry the binding key as first-class columns so the **auto-heal at routing time (§3.7)** can match the binding and complete the re-point — the auto-heal is the **NORMAL** path, not a permanent loud-fallback; (iii) the orphan-S risk of a crash between S4 and S5a is **bounded** — an orphan S is a husk-class row (idle, v=1, no msg/task) that the husk lane already handles, and the `/new` simply did not happen (the user retries).
>
> **The earlier "D4 ordering (normative, unchanged): tombstone(P) → terminate(P) → spawn(S) → upsert re-point to S" line in §2.10 is STRUCK** — it contradicts this table (S4 before S5a) and it is the ordering this correction pass replaces.
>
> **⚠ S0 / THE KILL-SWITCH OFF PATH (B9 ruling — stated ONCE here; §7.1, §7.2 and §13.5 agree).** The switch is read at **S0, BEFORE S4's mint**. When it reads **OFF**, the supersession machinery is bypassed WHOLESALE and the LEGACY path runs in its entirety — **exactly today's behaviour: delete the binding, terminate the predecessor, mint the successor — with NO tombstone, no dedicated-table row, NO fence, no release, no reconcile row; the ledger's refused act row is the only write.** **OFF NEVER mints an orphan S**: the legacy path's own ordering (delete → terminate → spawn → upsert) is unchanged, so the only S is the legacy spawn that consumes the binding. An already-written record keeps fencing its target (the fence reads the RECORD, never the switch); a later ON does not retro-fence a legacy predecessor.

**S4 note (a required new seam).** `mapper.get_or_create_instance` spawns AND writes the mapping in one call (`daemon/sources/mapper.py:485-543`). The choreography needs the spawn **without** the mapping write, because the mapping write is now in Phase 2 (S5c). The plan requires a split — e.g. `mapper.spawn_unbound_instance(...)` returning the instance id, with `get_or_create_instance` refactored to call it and then write the mapping. The forbidden alternative (spawn, then DELETE the mapping row) re-opens the neither-bound window and is refused.

### 2.4 Idempotency

**No `/new` idempotency key exists.** The only dedup is the inbound external-message-id spool check (`daemon/sources/registry.py:1192-1220`); after the first `/new` the mapping table holds exactly one fresh row (new `mapping_id`, fresh `created_at`). A **second `/new` racing the first** finds nothing at `:1254`, **SKIPS the terminate leg entirely**, and two successors can spawn concurrently on a LAST-WRITER-WINS upsert. **Do not assume a key exists.**

- **Outer anchor:** the spool-row dedup (`mark_enqueued`, `daemon/sources/registry.py:1355-1365`) makes a redelivery a dedup, not a second `/new` (`:1349-1354`).
- **Inner anchor (the only one available): CAS-only, no row lock.** The re-point is a **compare-and-set** on the expected predecessor (`repoint_instance_mapping(..., expected_predecessor_instance_id)` — §2.2's NORMATIVE block). **No `SELECT … FOR UPDATE` row lock exists today** (`get_instance_mapping` at `daemon/repositories/source/repository.py:1282-1293` is a plain read), and **the CAS alone is sufficient for correctness** (architect §3.2): a second `/new` that arrives while the first is in flight resolves the binding's current instance = **S** (the first successor) via the CAS's 0-row result + re-read, then supersedes S — which is the correct semantic (the user asked for a new conversation again). Without the CAS, two concurrent `/new`s could both resolve P and both supersede P, leaving S1 orphaned — hence the CAS-on-expected-predecessor. **CAS alone suffices because the predicate is the EXPECTED PREDECESSOR, not a location: the loser re-reads the current target and either joins the in-flight supersede or refuses loudly; no lock is needed because the write's precondition is data, not a lock.** (S15 adjudication.)
- **Tombstone detection:** a retry of S5a must be a no-op — the transaction detects an existing `pending` tombstone for the same target P and does not mint a second successor. (The target index `idx_instance_ops_audit_target` makes this an indexed read.)
- **The releases are idempotent per handle** (§4) and are re-runnable by the reconcile.
- **The settle is idempotent** (a settled row is skipped).

**OPEN:** the concurrent-`/new` race where the first has not yet written Phase 1 (no tombstone, no lock held) and the second proceeds. The row lock on the mapping row is the only serialization available; whether it is sufficient under the two-phase record (where Phase 1 commits at the registry site before the lock is taken at the mapper site) needs a concurrent-`/new` test to settle. Flagged, not closed.

### 2.5 Restart-safety — the boot-time reconcile

**A superseded (TERMINATED) predecessor is INVISIBLE to the entire boot-recovery surface, and the binding row is INERT across restarts.** This is the strongest argument for keying the reconcile on the RECORD:

- `boot_consistency_reconciler` and `auto_continue_boot_pass` are `status='running'` only;
- `husk_recovery` candidates are `idle ∧ version==1 ∧ ¬∃message ∧ ¬∃task` (`daemon/repositories/instance/repository.py:184-204`);
- the stale-pause sweep is PAUSED+age;
- the message-queue retry re-drive skips TERMINAL.

Nothing re-binds `instance_mappings` at boot. The mapper's target resolution **FAILS OPEN** — existence-only, STATUS-BLIND (`daemon/sources/mapper.py:248-294`), returning `mapping["agent_instance_id"]` at `:477` — so a terminated instance keeps resolving as the delivery target. A superseded predecessor is therefore neither revived nor re-bound by any boot pass; the only thing that finds it is the reconcile sweeping the DEDICATED `instance_supersessions` table for `status='pending'` (§8.6's `list_pending`; the `instance_ops_audit` act row is its act-side mirror, NEVER the work list — §2.5/§9.1).

**The crash windows and their heals:**

| Crash point | State left behind | Heal |
|---|---|---|
| before S5a commits | no tombstone; the binding still points at P; P alive | nothing to heal — the `/new` did not happen; the user retries. **Acceptable** (no window where the binding is lost). |
| after S5a commits, before S5c | tombstone `outcome='pending'`; the binding still points at P; P fenced (possibly still RUNNING if terminate threw) | **the reconcile** re-runs Phase 2 for that target (re-point + release + settle) |
| after S5c, before S6 finishes | tombstone `outcome='pending'`; the binding points at S; some handles released, some not | **the reconcile** re-runs the release list for that target and settles the row |
| after S7 | tombstone `outcome='committed'`; all handles released | nothing |
| **the stale-pause sweep (`daemon/api.py:4316`) runs BEFORE the supersession boot half** | a **PAUSED-but-fenced** row in the crash window is acted on by the stale-pause sweep, whose release path **ENQUEUES A WAKE** (`question_pause_set.py:879-889`) — a turn could start on a fenced row before the boot half lands | **ADDED ROW (B-non-blocking-6):** the sweep must consult the fence (an ADDITIVE superseded exclusion, §3) BEFORE acting; the boot half's teardown then lands TERMINATED. The sweep's position relative to the boot half is NOT moved by this lane — REPORT-ONLY ordering note. |

**The reconcile (named, and it must exist) — B2-STALE ledger-keyed text REWRITTEN to §9.1's DEDICATED-TABLE four-step FIND:** sweep the **DEDICATED `instance_supersessions` table** for `status='pending'` via §8.6's `list_pending` (the `instance_ops_audit` act row is its act-side mirror, NOT the work list), then run §9.1's **FOUR steps — FIND → complete the P-scoped teardown (§2.6: status → TERMINATED; the crash-window heal) → step 2b (the idempotent CAS re-point from the record) + re-run the §4 release list → SETTLE**. Two placements are required:

- **a boot-time pass**, alongside the existing boot passes (`daemon/api.py:4231` `continue_running_instances_after_restart`; the boot-orphan sweep at `daemon/api.py:4236-4238`; `daemon/repositories/task/repository.py:1927-1962` candidate set) — a crash is a restart;
- **a periodic tick**, because the crash need not be a restart: the house's periodic sweepers are the RDRS sweep (`daemon/services/report_delivery_recovery.py`) and the upgrade-journal sweep (`daemon/services/upgrade_journal_sweep.py`).

**Why the sweep can find the target at all** (the structural fact the investigation flagged): the record NAMES the instance — `instance_supersessions.predecessor_instance_id` with `idx_instance_supersessions_pred` (§8.5's DDL), and `status='pending'` is indexed by `idx_instance_supersessions_pending` on `(status, created_at) WHERE status='pending'` (§8.5). Nothing in `instances` needs to change. (The ledger mirror's `instance_ops_audit.target` / `idx_instance_ops_audit_target` names it too, but the mirror is never the work list — B2.)

**The sweep must also heal the "row still RUNNING" case.** If P was `RUNNING` at T and the crash happened before P's status write, the boot auto-continue candidate set (`daemon/repositories/task/repository.py:1946-1959`, which excludes PAUSED/TERMINATED/COMPLETED/ERROR/FAILED/WAITING_CHILDREN but **not** RUNNING) would re-drive P's checkpoint. Under direction 2 the row ends up `TERMINATED`, so the selector excludes it — but only *after* the status write. Hence the fence must also exclude superseded instances from that selector (§3, site B12) — an ADD-AN-EXCLUSION, not a substitution (negative control C).

### 2.6 The terminate of P — a P-SCOPED teardown, NOT `terminate_instance`

**⚠ FINDING THAT CHANGES THE PLAN (code-verified):** `terminate_instance` **cascades to children** — "2. Cascades to children - terminates all child instances first" (`daemon/services/instance_lifecycle.py:2697`), implemented by snapshotting the complete permanent lineage (`repo.get_cascade_tree_ids(instance_id)`, `:2773-2783`).

**Therefore the supersession path must NOT call `terminate_instance` on P as-is**: that would kill the work P dispatched — which D8 forbids ("dispatched work is NOT killed — missions the predecessor dispatched are separate roots; they finish and their results stay recorded").

**Required shape:** a **P-scoped** teardown that reuses the terminate machinery but skips the child cascade:

- P's own in-flight turn is cancelled (the terminate path's own steps: request cancel `daemon/services/instance_lifecycle.py:2839`, graph cancel `:2879`, MCP `:2913`, proc `:2922`, bash `:2940`, JobWatchers `:2966`, hub `:3116`, lock `:3126`, DB `:5629+` — the teardown band documented at `:2684-2708`);
- the P-scoped DB band runs: `job_queue_items` UPDATE (`:5757-5774`), `job_locks` DELETE (`:5791-5794`), `message_queue` DELETE (`:5799-5805`) — **MACHINE-ORIGIN ROWS ONLY, and ONLY AFTER the S5b-pre forward of the pre-T chat rows (B6 ruling; §4.1 R2 / P-17(B))** —, `task` DELETE (`:5817-5823`, skipped in evidence-preserving mode at `:5814`), `instance_hierarchy` DELETE **WHERE parent_id = P** (`:5831-5834` — the LINK rows only; the children rows survive, and `instances.parent_id` is permanent so lineage survives);
- the child cascade is **skipped** — the children keep running and their results stay recorded.

The superseded path also **suppresses the dependency-bus UP side** (§4.4): the "P terminated" fire is a lie under supersession (P's children are still alive).

### 2.7 The standing-duty SKIP branch (P is armed)

When P carries an armed arm (§5), the leader's ruling applies: **NO tombstone, NO release, and the TERMINATE IS SKIPPED TOO.** The binding still moves to S; P stays ALIVE and ARMED as a **detached standing duty**.

The skip must be **LOUD** — three mandatory artefacts, each named once:

1. **Audit row** — **action `instance_supersede_skip` (DISTINCT from `instance_supersede` — the B5 ruling: a live armed instance must never be mistakable for a superseded one), target P, outcome = `committed`**, with a `before/after_snapshot` marking the skip. The skip has NO releases, so it is ONE row — no Tier-2 pair — and it writes **NO `instance_supersessions` row**, so `superseded_by`/`superseded_at` stay null for this LIVE instance.
2. **Counter** — `ensemble_instance_supersede_skipped_total{reason="standing_duty"}` (the record token is `supersede_skipped_standing_duty`; the metric name is owned by §6 M4).
3. **Successor opening-context line** — naming P and its arms, delivered by the seam specified ONCE in §2.8 (`[SYSTEM CONTEXT: …]` typed block in the turn-1 branch of `assemble_context_messages`, `daemon/services/context_messages.py:2608`, via the POK-seam pattern `daemon/services/pok_context.py:117-170`). Element (3) IS delivered by that seam: the successor's first turn traverses `assemble_context_messages` (`daemon/graph.py:959` / `daemon/services/instance_messaging.py:5773`), and the block is a plain `HumanMessage` prepended to `graph_input` — zero extra LLM calls (D9 holds). If that seam were rejected, no other seam could deliver it without altering the user's message — so the ruling is met ONLY because the seam is adopted.

**P is NOT re-pointed into S's tree and is NOT terminated** — its `instances.parent_id` lineage and its `instance_mappings` binding row (the SELF-ALARM row, keyed `(schedule_id, schedule_id)`) stay as they are.

**Consequence to state plainly:** the chat binding's row is re-pointed to S; the self-alarm binding row is a DIFFERENT row and is NOT re-pointed by the chat `/new` (`daemon/tools/self_alarm.py:968-982` binds `(source_id=schedule_id, external_user_id=schedule_id)`; the chat `/new` only touches `(source_id, external_user_id)` of the chat source — `daemon/sources/registry.py:1254`).

### 2.8 Where the successor's opening-context line is injected

**R1 (reconciliation) — RESOLVED: prefer the `[SYSTEM CONTEXT: …]` seam.** The successor's first turn passes through `assemble_context_messages` (`daemon/services/context_messages.py:2608`), reached via the graph node (`daemon/graph.py:959` / `daemon/services/instance_messaging.py:5773`). The line is therefore injected as a **NEW typed context block** in the turn-1 branch of `assemble_context_messages` (the POK seam, `daemon/services/pok_context.py:117-170`), zero LLM calls — D9 holds. **Rejected alternative:** riding the line on the **content** of the successor's first inbound chat message via the live-injection lane (`daemon/sources/registry.py:1496-1502`) or the durable lane (`:1607`) — also zero LLM calls, but it **alters the user's message content** and requires a one-shot consumption marker. The `[SYSTEM CONTEXT: …]` seam is preferred because it does not alter the user's message. Both seams work; the chosen one is the seam the successor's first turn actually passes through.

**The constraint:** the `/new` confirmation returns **without queueing a turn** (`daemon/sources/registry.py:1378`, `# Don't queue to agent`), so the line cannot ride the confirmation.

**The path the successor's FIRST TURN actually carries** (traced in code):

```
next inbound message (chat / event / schedule)
  → daemon/sources/registry.py:_handle_message        (def :1157)
  → enqueue_message_job(...)                          (:1607)
  → daemon/services/instance_messaging.py:_prepare_enqueued_message   (def :2931)
  → daemon/services/instance_messaging.py:_process_message_with_tracking  (def :4620)
  → graph agent node
  → daemon/graph.py:959  →  assemble_context_messages(...)
  → daemon/services/instance_messaging.py:5773  →  assemble_context_messages(...)   [the messaging-path call]
  → daemon/services/context_messages.py:2608  assemble_context_messages
```

`assemble_context_messages` returns `(persistent_msgs, ephemeral_msgs)` (`daemon/services/context_messages.py:2621`); the persistent half is the block carrier, and the ephemeral half is a documented no-op (`:2635-2638`). On the **turn-1 branch** it appends the typed `[SYSTEM CONTEXT: …]` blocks: shared-meta-KV (`:2769-2780`), auto-load skills (`:2782-2792`), skills (`:2793-2816`), the memoir briefing (`:2823-2829`), the memoir wake-refresh (`:2837-2844`), the POK refresh (`:2853-2862`), the joined-room block (`:2872`).

**So the opening-context line is injected as a NEW typed context block in the turn-1 branch of `assemble_context_messages`**, built by the shared primitives:

- the block factory: `daemon/services/context_block.py:_make_context_message` (`:37-89`) — forces `injected_message=True` + `context_kind` (`:79-84`) and the `[SYSTEM CONTEXT: <title>]` envelope (`:33-34`);
- the stable id: `daemon/services/context_block.py:_stable_id_for` (`:92-116`) — a new format `supersession_note:{instance_id}` (the id-format table of record is at `:106-116`);
- a new `CONTEXT_KIND_*` constant next to `daemon/services/context_messages.py:137-151` (the kind constants live there; `joined_room` and `pok` are re-exported from their own modules, `:104-125`).

**The seam to copy is the POK seam** (`daemon/services/pok_context.py:117-170`): a once-flag stored in the instance's metadata, read fresh at assembly time, the block built when the flag is absent, the consumer writing the flag after it confirms the block landed (`daemon/services/context_messages.py:2846-2862` documents the "BUILD ONLY — the consumer writes the flag" contract).

**Where the line's CONTENT comes from:** S's `instances.metadata` JSONB (`daemon/repositories/instance/models.py:64-67`), stamped in the **S5 transaction** with: the predecessor's instance id, the predecessor's former status, the arms that were DETACHED (skip branch) or RELEASED (release branch), and the binding key. The block reads it fresh at assembly time — the same read the `project_injected` flag uses (`daemon/services/instance_messaging.py:5009-5018`; `daemon/graph.py:971-1002`).

**D9 holds:** the block is a plain `HumanMessage` prepended to `graph_input` — **zero model calls** in the supersession path.

**Robustness note (honest):** the successor's first turn may be triggered by an *event* rather than a user message. Because the seam is built on **every** assembly (the POK model: "Runs on EVERY assembly (turn-1 AND the refresh branch)", `daemon/services/pok_context.py:126-130`), whichever turn comes first carries the line. The line is therefore not "the first user message" but "the first turn of S, whatever starts it".

### 2.9 D5 — mid-turn stop

**At T the predecessor's in-flight turn stops at the next safe CHECKPOINT BOUNDARY with ZERO LLM calls after T.**

**⛔ `pause_instance_cascade` is EXPLICITLY REJECTED as the mechanism.** It must NOT be called wholesale, because it (a) writes `status=PAUSED` via the batched UPDATE (`daemon/services/instance_lifecycle.py:6142-6160`); (b) **cascades to ROOT by default** (`cascade_to_root=True` at `:3632`, `:3750` — which would PAUSE P's descendants and violate D8); (c) records `pre_pause_status` **in an in-memory dict only** (`:3809`, `:3923` — persisted only into the question-pause-set metadata when `suspension_reason == AWAITING_ANSWER`, `:4053-4065`); and (d) leaves the row **RESUMABLE** — a later `resume_instance` (`daemon/tools/instance.py:6629`) → `resume_processing_job` → `_schedule_explicit_handle_resume` → `_resume_processing_background` → `_process_message_with_tracking` → `graph.astream` would start **a NEW LLM TURN** on the superseded instance, and HTTP POST /messages (`daemon/routers/messages.py:413-450`) auto-resumes a PAUSED target the same way. **⇒ The row must never rest at PAUSED.**

**⇒ THE MECHANISM (a NEW P-SCOPED PRIMITIVE).** The stop reuses **only the three cancel primitives** inside `pause_instance_cascade`'s per-node loop, and nothing else:

1. `cancel_by_instance(node_id, CancellationReason.USER_STOPPED)` — `daemon/services/instance_lifecycle.py:3868-3870` (the request registry's cancel; it cancels the asyncio task and signals the cancellation token);
2. the **graph-task cancel** — `:3875` (`self._manager._graph_tasks.pop(node_id, None)`) and `:3888` (`graph_task.cancel()`);
3. `clear_injection(node_id)` — `:3907` (drops the RAM FIFO of injected user messages).

**Then the P-scoped teardown (§2.6) writes `status=TERMINATED` directly** — the row never rests at PAUSED, so §3's B9 premise ("a superseded instance is TERMINATED, not PAUSED, so the resume path is mostly inert") holds **mechanically**, not by assumption.

**Belt-and-braces: the resume path is ALSO fenced.** Even with the row at TERMINATED, B9's guard must consult the fence (the F2 liveness gate at `daemon/manager.py:16346` refuses only TERMINATED/COMPLETED/ERROR/FAILED, so PAUSED passes through) and G2's read-error posture is the LEVER's **DEFAULT `fail_open`** (NEUTRAL = today's behaviour), with `fail_closed` ONLY as an audited operator OPT-IN (§7.6, D-52). **The three mechanisms together — the P-scoped stop, the TERMINATED write, and the fenced resume path — are what make "zero LLM calls after T" true.**

**The cost.** The in-flight turn dies at the **cooperative cancellation boundary** — LangGraph checkpoints at node boundaries, so work up to the last checkpoint survives but is **NOT carried to the successor**; the audit row's `before_snapshot` carries the cancelled turn's `work_id` + reason, a log line + a counter fire, and the successor's opening-context line (§2.8, `daemon/services/context_messages.py:2608`) names that the predecessor's in-flight turn was stopped at T. **⇒ Open item 6 ("cancel or allow to finish") is CLOSED: CANCEL is required.**

**S14 (adjudicated): the cancel-throws hole + its mutation leg.** If the cancel primitive RAISES (`cancel_by_instance` / the graph-task cancel / `clear_injection`), the row may rest **RUNNING with a `pending` tombstone**. **The fence still bites** — it reads the RECORD, not the status — so no new turn starts on the fenced predecessor; the reconcile (§9.1 step 2) **re-runs the P-scoped teardown** on the next tick (immediate, then bounded retry per the house's reconcile cadence). **Mutation leg added: "cancel primitive raises"** — the P-scoped stop wraps each cancel primitive so a raise leaves the tombstone `pending` (never `committed`) and the reconcile re-attempts; the row is fenced throughout; the refusal log fires once (rate-limited per §3 row B41's `(instance_id, surface)` 60 s window). The property: a raising cancel never un-fences the predecessor and never silently swallows the failure.

**CancellationReason choice: reuse `USER_STOPPED`** (the Emperor's action; `daemon/cancellation.py:10-17`) so NO new enum member is added and there is zero behaviour change; the finer reason is recorded in the audit row. Alternatives considered and rejected: `CancellationReason.WATCHDOG_RETRY` is DEAD per doc 01 defect D15 (it is never wired in the daemon); a new `SUPERSEDED` member would be an ADD-A-MEMBER with its own pin cost (metrics vocabulary + tool category + ari meta.json tail + regenerated `.agents/shared/metrics/tool-categories.json`, all in one commit). Reuse wins because it needs no new enum member, no pin ceremony, and no behaviour change — the audit row carries the precise cause.

**How the row reaches TERMINATED.** The P-scoped teardown writes `status=TERMINATED` after the task settles (§2.6) — **the row never rests at PAUSED** (see the rejection above). **The record is written (the `instance_supersessions` row at `status="pending"`, plus the ledger act row) BEFORE the cancel** (Phase 1, S5a) so a crash mid-cancel cannot leave a RUNNING row with no record — the fence reads the RECORD, not the status.

### 2.10 The two-phase window — and the binding user-facing property

**The property.** In the window "tombstone written, binding not yet re-pointed", the binding still names a FENCED predecessor, and an incoming CHAT MESSAGE routed to it **must never be swallowed**. EITHER the adapter/mapper **detects that the binding's current instance is superseded and COMPLETES THE RE-POINT** (to the successor if one exists) **BEFORE routing**, OR it **FAILS LOUD to the user** — **never silence**.

**The pin:** a message arriving inside that crash window **REACHES THE SUCCESSOR**, or the user sees an **EXPLICIT ERROR**; **the count of silently dropped user messages is EXACTLY ZERO.**

**The mirror case stands:** a SCHEDULE FIRE landing between tombstone and releases is refused by the fence and SWEPT by the reconcile, **including its deferred delivery** — machine-sourced, so drop + log + count is correct there.

**⇒ A TWO-MODE, SOURCE-CLASSED REFUSAL.** Four parts:

**(a) Typed reason carries the SOURCE CLASS.** The guard's refusal names whether the trigger was chat or machine: `superseded-target-refused` with a `source_class ∈ {chat, machine}` dimension inside the audited reason, reconciling with the invariant's example form `superseded-by:<S>` (which carries the successor id). Chat refusals carry `source_class=chat`; machine/schedule refusals carry `source_class=machine`.

**(b) The chat routing path has a DEFINED TRANSLATION** for "the session you are talking to has been superseded" — **including the case where the successor does not exist yet** (e.g. a crash before spawn). **The translation is a PRODUCT STRING, chosen by the leader and fixed here — it is user-visible text, not a technical constant (decisions.md D-47):**

> ⚠ This session has been superseded — its instance was stopped and replaced, so your message was not delivered. Please send it again; it will reach the current session. If the problem persists, start a new session with `/new`.

**The same string serves the no-successor-yet case** — the wording does not depend on whether a successor id exists, so there is exactly ONE user-visible string to maintain; the successor id, when known, is appended by the transport (§3.4) and is not part of the string. **Silence is forbidden; an unanswered message is a bug.** **⇒ THE CHAT PATH TRANSLATES THE TYPED REFUSAL; IT NEVER SWALLOWS IT** (the typed transport is specified ONCE in §3.4; the chat path's obligation to translate — not swallow — is what `daemon/sources/registry.py:1678-1683`'s generic `except Exception` arm makes load-bearing).

**(c) The PREFERRED path is the AUTO-HEAL of the re-point at routing time** — the mapper detects a superseded current instance and completes the re-point before routing (to S if S exists). The LOUD path is the fallback when auto-heal cannot complete (S's row hard-deleted, read failure, lock contention). The seam that must gain this check: the mapper's target resolution at `daemon/sources/mapper.py:248-294` — existence-only, status-blind, **fails open on read error** at `:284-294`. That function must (i) read the supersede record for the resolved instance, (ii) if fenced and a successor exists, complete the re-point and route to S, (iii) if fenced and no successor can be resolved (S's row hard-deleted), return the loud refusal (§3.7 item 3 — typed refusal, no mapping delete). Today it does none of this; the superseded check + re-point completion is a NAMED fence-adjacent behaviour, not an unstated hope. (S16 correction: "fenced AND no successor" is unreachable under Shape A; the only real case is S's row hard-deleted.)

**(d) The test suite pins "silently dropped user messages == 0"** — a named test property in §10, with its mutation: remove the auto-heal/loud path ⇒ the pin reddens.

**D4 ordering (normative, SHAPE A — the "unchanged" line is STRUCK):** **mint S unbound (S4) → tombstone(P), the record carrying S's id (S5a) → S5b-pre (FORWARD pre-T queued CHAT rows) → terminate(P) / the P-scoped teardown (S5b — the DELETE is machine-origin rows only) → the in-place CAS re-point of the binding to S (S5c) → the releases (S6, R5 → R13 → R2/R14) → settle (S7).** The successor's id exists **BEFORE** the tombstone is written, because §8.5's table declares `successor_instance_id TEXT NOT NULL` — **Shape A is a schema requirement, not a preference** (architect §1.7, §3.4). The successor consumes the binding only at the **LAST routing step** (S5c), and that step is a **compare-and-set on the expected predecessor** — so a concurrent second `/new` cannot overwrite a newer binding. **There is NO window where S holds the binding while P is unfenced.** §2.2 and §2.3 now state the SAME order; the earlier "tombstone → terminate → spawn → upsert re-point" ordering is **superseded** and must not be read anywhere in this plan.

**Reconcile on a crash between the phases (a fenced P still named by the mapping):** it reads the `pending` supersede record and COMPLETES it — re-point the mapping to S if S exists, else the typed `SupersededBindingRefusal` and NO delete (the S-row-hard-deleted branch) — then finishes the releases; idempotent; retried on the next tick (D11, §9). The auto-heal at routing time (part (c)) is the in-band version of the same reconcile.

### 2.11 The four race windows (re-stated under the two-phase record)

| # | Window | Status under the §2.3 choreography | Why |
|---|---|---|---|
| (i) | two `/new` | **CLOSED by the CAS on the expected predecessor; OPEN without it** | the second `/new` resolves the binding's current instance = **S** (the first successor) and supersedes S via the CAS's 0-row result + re-read. Without the CAS, two concurrent `/new`s could both resolve P and both supersede P, leaving S1 orphaned — hence the CAS-on-expected-predecessor. The concurrent-`/new` race where Phase 1 has not yet committed is flagged OPEN in §2.4 (P-14 exercises it). **S15: CAS alone is sufficient — the predicate is the expected predecessor, not a lock; the loser re-reads.** |
| (ii) | a message inside the Phase-1→Phase-2 window mints a THIRD unbound instance | **CLOSED** | the mapping row is never deleted; Phase 1 fences P, so a message resolving to P hits G1 and is refused. The mapper's create-new path (`daemon/sources/mapper.py:479-543`) is never reached for a bound chat key because the binding row stays present. |
| (iii) | `/new` mid-turn: the swallowed failure leaves the predecessor RUNNING-and-unmapped, and its late reply still resolves its own `original_source` | **PARTIALLY CLOSED — the residual is stated** | (a) the fence no longer depends on the terminate outcome: Phase 1 committed the tombstone, and the fence reads the RECORD, so a still-RUNNING predecessor is fenced from any NEW turn; (b) the late reply of an in-flight turn is **NOT** suppressed — `original_source` is a write-once copy stamped at first dispatch (`daemon/services/instance_messaging.py:4846-4855`), so an in-flight turn that finishes after T can still reply into the chat channel. The invariant is about NEW turns, so this is consistent — but it is user-visible and must be stated in the plan, not discovered in production. |
| (iv) | restart mid-sequence: no binding at all, or an orphan idle row | **CLOSED for the binding; the orphan row is bounded** | the mapping row is never absent (Phase 2 re-points it atomically with the Phase-1 fence already committed), so "no binding at all" cannot happen. A crash before S5a leaves the OLD binding intact and P alive (the `/new` simply did not happen). A crash after S5a leaves the tombstone `pending` → the reconcile (§2.5) heals Phase 2. |

---

## 3. The fence



### 3.1 What the fence reads

**One predicate, many call sites** (direction 4). The plan introduces a single shared guard module (`daemon/services/supersession.py` — the ONE canonical name, B-non-blocking-5; the `supersession_guard.py` variant is retired so the kill-switch pin `P-new-2`, which anchors `supersession.py`, stays valid) exposing:

- `async def is_superseded(instance_id) -> bool` — TRUE iff the **DEDICATED supersession table** (`instance_supersessions`, §8.5) holds **a row** with `predecessor_instance_id = instance_id` — **ROW EXISTENCE, whatever the status** (clarification 1's split: the dedicated table is the authoritative state machine; the `instance_ops_audit` act row is its act-side mirror — §8.2/§8.5). **All three statuses count:** `pending` is the in-flight tombstone (the fence must bite before the releases finish — otherwise the fire-in-the-gap window of §4.4 opens); `committed` is the settled act; **`error` STILL FENCES** — a permanently-failing release handle does NOT unfence the predecessor, because unfencing on a release failure would re-open the leak exactly when the operator is least able to see it (architect §1.4 refinement 2). **⇒ The fence's predicate is `EXISTS`, not `status ∈ {…}` — and `refused` is NOT a member of the state machine's vocabulary at all** (a refused act writes no tombstone; `refused` is a **ledger** outcome, `daemon/repositories/instance_ops/repository.py:59-64`).
- `async def refuse_if_superseded(instance_id, *, site, actor=...) -> SupersededRefusal | None` — the single entry point every site calls; it performs the read, and on a hit returns a typed refusal AND writes the audited refusal row.
- `SUPERSEDED_TOKEN = "superseded-target-refused"` — a new typed token in the house family of `daemon/tools/instance_ops.py:211-213` (`"protected-target-confirmation-required"`, `"confirmed-target-mismatch"`, `"no-user-provenance"`). The house rule is that the token is returned **STRUCTURALLY, never regex-recovered** (`daemon/tools/instance_ops.py:221-228`).
- **Source class (clarification 2):** the refusal carries a `source_class ∈ {chat, machine}` dimension inside the audited reason, so the typed reason names whether the trigger was chat or machine. Chat refusals carry `source_class=chat`; machine/schedule refusals carry `source_class=machine`. The audited reason reconciles with the invariant's example form `superseded-by:<S>` (which carries the successor id) — e.g. `superseded-target-refused source_class=chat superseded-by:<S>`.

**Fail-mode at the turn-start backstop — governed by the READ-ERROR LEVER (§7.6); the DEFAULT inverts NOTHING.** G2 is **fail-open today** ("Best-effort fail-open: a failed flip never blocks the turn", `daemon/services/instance_messaging.py:4705`, the try/except at `:4710-4719`), and the lever's ABSENT resolution is **NEUTRAL = `fail_open`** — today's behaviour (a DB read failure must not start refusing turns that used to run), with the read error logged + counted + audited. The operator's **OPT-IN `fail_closed`** refuses the turn (not started) with the typed reason `supersession-read-failed`. The house precedent for a fail-closed park/release decision is `daemon/services/question_pause_set.py:630-637` and `daemon/services/dependency_bus.py:470-491` (as cited by `01-investigation-turn-start-surfaces.md:2349-2353`). **⇒ ACCURATE WORDING (iteration 002): this is NOT "the ONE place the plan inverts a house default"** — the DEFAULT inverts nothing (fail_open IS today's posture); the `fail_closed` OPT-IN is the deliberate, bounded inversion, and §3.7 item 4 states the SAME lever's posture for the mapper seam. Both are bounded to the superseded check only — the rest of the funnel stays fail-open.

**⚠ THE READ-ERROR CONTRACT (ruling O-1) — "no record" and "read failed" are DIFFERENT OUTCOMES.** The fence's reader **must NOT** use the defensive safe-default convention (`daemon/repositories/instance_ops/repository.py:382-404` returns `0`/`None` on failure — a safe default would silently treat a DB blip as "not superseded"). **The reader returns a typed result or raises a dedicated `SupersessionReadError`; `refuse_if_superseded` maps a read error to a refusal carrying the DISTINCT token `supersession-read-failed`** — **never** `superseded-target-refused` — so a fence-read outage is attributable and countable by token (§6). **G2's posture is the LEVER's (§7.6): DEFAULT `fail_open` (NEUTRAL = today's behaviour); the `fail_closed` OPT-IN carries three bounds:** (a) a **short read timeout** (house precedent to copy at implementation); (b) the **distinct token** (countable per source class); (c) the **kill switch gains a documented read-error lever** (§7.6) — **default = `fail_open` (NEUTRAL = today's behaviour)**, and an operator may consciously OPT INTO `fail_closed` to trade availability for the invariant, **audited and counted**. **Honest statement of the amplification:** G1's path is already DB-dependent (the instance-row read at `daemon/services/instance_messaging.py:3359-3361` is fatal on a blip), so the marginal amplification is bounded; at G2 the `fail_closed` OPT-IN is the one deliberate inversion of a house default and is bounded to the superseded check only.

### 3.1.1 Fence-correctness does NOT depend on any terminal set (doc 04 MUST-STOP 1)

**Label convention (read first).** `B-n` = a fence-site row in §3.3 (41 of them — B1–B41, B41 added by the review-revision pass for the status-blind deferral resolver). `TS-n` = a terminal-set census site from doc 04 (36 of them: 1 canonical + 35 shadow/divergent). The two series are unrelated — never cross-read them. (TS-n corresponds to doc 04's own `B-n` numbering; this plan renames the census citations to avoid the collision.)

**No single "add `superseded` to the terminal set" edit fences the system.** Terminal membership **AUTHORISES A FLIP** at `is_terminal_revival` (`daemon/services/instance_messaging.py:3365-3375`) and at the manager revive write (`daemon/manager.py:13205-13235`), so adding a status member would **REVIVE** the fenced row, not fence it. Three distinct set shapes are needed, and the fence is a **REFUSAL PREDICATE evaluated BEFORE the flip**, never set membership:

- **SKIP-shaped sets** (refuse the action when `superseded` is present): TS-3, TS-5, TS-6, TS-7, TS-8, TS-9, TS-16, TS-17, TS-18, TS-19, TS-22, TS-23, TS-24, TS-26, TS-28, TS-31, TS-33, TS-35, TS-36 — adding `superseded` REFUSES the action. Correct for most.
- **FLIP-shaped sets** (terminal membership AUTHORISES a flip to RUNNING): TS-15 guard (`manager.py:13205-13212`), TS-20 (`instance_messaging.py:3365-3375`), TS-21 (`instance_messaging.py:3253-3258`) — adding `superseded` would RE-ANIMATE the row. Wrong; needs an explicit refusal upstream (G1/G3).
- **COUNTED-AS-ALIVE sets** (liveness computations): TS-2, TS-4, TS-11, TS-13, TS-14, TS-27, TS-30, TS-32 — adding `superseded` changes the row from "live" to "dead". Usually correct but must be ruled per site.

**Unclassified census sites (marked, not silently dropped).** Five of the 36 census sites are **not** assigned a shape by this plan: **`TS-10`, `TS-12`, `TS-25`, `TS-29`, `TS-34`**. This is deliberate and harmless to the design — the fence's correctness does not depend on ANY terminal set (§3.1.1's invariant above), so an unruled census site cannot change whether a superseded instance is fenced. It matters only to the **rejected** status-value design, which would need every one of the 36 ruled per site. **What would settle them:** the per-site expression and verdict in doc 04 §3.1/§3.2 (`04-investigation-probes-and-merge-surface.md`), read against the code — and, if the design ever moves to a status value, a per-site ruling for each of the five. Recorded OPEN.

**Fence-correctness invariant.** The fence reads the **record** (the dedicated `instance_supersessions` table by ROW EXISTENCE, §8.5), never `instances.status` and never any terminal-set membership. Adding or removing a member from any terminal set — canonical or any of the 35 shadow copies — must NOT change whether a superseded instance is fenced. The fence is evaluated before the enqueue prelude (G1) and before the manager revive write (G3). Terminal-set membership is a downstream classification concern, handled per-site by the census below.

**Corrected terminal-vocabulary census (doc 04 §3.0–§3.2).** The earlier "24-row" and "5 shadow + 1 divergent" counts were **DIFFERENT POPULATIONS** and are not comparable. The corrected census: **35 shadow/divergent sites (TS-2…TS-36) + 1 canonical (TS-1) + ~26 canonical-importing sites** (CLASS A, no edit needed; they follow TS-1). Reference the corrected census in doc 04 §3.1/§3.2 for the per-site expressions and verdicts. The plan's fence table (§3.3) is a separate, smaller population — the turn-start surfaces — and is enumerated there; the *test* that enumerates it is §3.6.

**Per-surface token grammar (doc 04 D-4).** The observer channel and the message-token parser have **OPPOSITE** grammars:

- Observer channel: `_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")` at `daemon/services/observer_channel/writer.py:352` (enforced `:705`) — **NO HYPHEN**; accepts the canonical underscore set `supersede_intent`, `supersede_skipped_standing_duty`, `supersede_release` (B8: ONE set everywhere; the short forms `superseded`/`supersede_skip` are deleted).
- Message-token parser: `extract_kind_token` (`scripts/maintenance/disk_inflight_detector.py:748-770`) — **ONLY lowercase+hyphens** (`kind=[a-z][a-z-]*`), rejects underscores.

A token legal on one surface is illegal on the other. Doc 03's proposed `kind=supersede-skip` / `kind=supersede-release` would be **REJECTED** by the observer channel. The token vocabulary is therefore **PER-SURFACE**: the observer-channel surface carries the ONE canonical underscore set (`supersede_intent`, `supersede_skipped_standing_duty`, `supersede_release`); the disk-inflight surface carries the hyphen form (`instance-supersede`, `instance-supersede-skip-standing-duty`, `instance-release` — the ONE canonical set, D-35/§12.2). §3.4 names which surface carries which form. This also constrains U17's "new kind?" question.

### 3.2 The three gates

| Gate | Site | Today | Change class |
|---|---|---|---|
| **G1** | `daemon/services/instance_messaging.py:3362-3377` (inside `_prepare_enqueued_message`, def `:2931`; called `:3663` from `enqueue_message` `:3601` and `:4085` from `enqueue_message_job` `:3794`) | flips idle/waiting_children/terminal → running; terminal test at `:3365-3370`, the flip at `:3375`; PAUSED deliberately excluded `:3346-3350` | **RESTRUCTURE** — the superseded check goes **BEFORE** the `MessageQueue`/`Task` INSERT (the inserts are at `:3165`+`:3193` and `:3297-3321`), so a refused message produces **no durable row at all** (the trigger artefact is dropped + logged). The status flip, the Task mint and the version/last_activity bump (`:3513-3516`) then never run for a superseded instance. |
| **G2** | `daemon/services/instance_messaging.py:4706-4719` (inside `_process_message_with_tracking`, def `:4620`) | top-of-turn re-flip via `_revive_terminal_instance`; fail-open | **RESTRUCTURE** — the superseded check runs BEFORE the revive call and **aborts the turn** (no `graph.astream` at `daemon/services/instance_messaging.py:6430`, the ONLY production `graph.astream` in the tree). |
| **G3** | `daemon/manager.py:13149-13262` (`_revive_terminal_instance`) | terminal test `:13205-13212` and `:13230-13236`; row write `:13237-13250`; **ROW WRITE ONLY** (no SSE, no Task row, no pool notify) | **RESTRUCTURE** — the superseded check runs before the write; a superseded instance is never flipped back to RUNNING. Because G3 is the manager seam, it also covers the two bypass families (RDRS parent revive, deferred-report leg). |

**Placement rationale (the code forces "both").** Enqueue-only would leave the resume/RDRS/deferred legs able to revive a terminal predecessor (the manager seam is reachable **without** enqueue — `daemon/services/report_delivery_recovery.py:1818-1823`; `daemon/manager.py:16206-16210`). Turn-start-only would leave durable queued rows sitting on a superseded instance and keep `get_queued_or_expected_wakeups` counting it live. **Both**, per direction 3.

### 3.3 The complete fence-site table

Change-class vocabulary: **RESTRUCTURE** = a new guard call reshapes the seam; **ADD-A-MEMBER** = a new member in an existing vocabulary (a token, a kind, a status); **ADD-AN-EXCLUSION** = a new exclusion term added to an existing selector/predicate (additive only — negative control C); **INHERIT** = no code change; the site is protected by G1/G3.

| # | file:line | what it does today | terminal-guard today? | change class | what a superseded instance gets there |
|---|---|---|---|---|---|
| **B1** | `daemon/services/work_notifier.py:1571` (def `:658`) | job-event delivery: the JobWatcher row is **CAS-DELETED** on the way in, then `enqueue_message` | **none** — the enqueue is unconditional on target status | **INHERIT** (refuse at G1) — **and NOT at this site** (see negative control A) | the enqueue raises → the notifier's `except` arm (`:1597-1602`) compensates the row back via the UPSERT (`:1643-1654`) → at-least-once, no silent loss. The event is dropped+logged, not silently swallowed. |
| **B2** | `daemon/tools/instance_ops.py:1603` (nudge; `would_revive` computed `:1653-1654` but NOT refused; live-graph injection `:1701`; durable enqueue `:1706`) | agent nudge | none (would_revive is computed but unused) | **RESTRUCTURE** | **refused** with the typed token; the audit row is written (Tier-2 write-ahead at `:1684-1691`, settled at `:1715`) and left at `pending` on refusal. |
| **B3** | `daemon/tools/instance_ops.py:1447` (reclaim; terminal-only gate `:1470-1500`; enqueue `:1539`) | revive a TERMINAL instance | yes — but only "is it terminal?" (`:1470-1471`) | **RESTRUCTURE** (the terminal test must ALSO exclude superseded) | **refused** — a superseded instance is TERMINATED, so the terminal-only gate alone would let reclaim revive it. |
| **B4** | `daemon/services/report_delivery_recovery.py:1744` (`_try_revive_terminal_parent`; root-terminal pre-check `:1795-1808`; manager seam `:1818-1823`) | revive a terminal parent so a deferred child report can deliver | tree-ROOT-terminal only | **RESTRUCTURE** | **refused** — the row is held DEFERRED (the house's existing disposition), NOT revived. |
| **B5** | `daemon/services/child_reports.py:1430-1431` (`_fire_terminal_child_and_deliver`; the delivery-marker claim at `:1403`) | deliver a child's completion to its parent | **none** (no parent-terminal check; the bus itself never enqueues — the caller does) | **RESTRUCTURE** | the enqueue is refused at G1 → the delivery is **refused, not deferred-and-retried**: the row stays FIRED/UNSTAMPED, which the house treats as DEFERRED (`:1441-1444`). The §4 release neutralises the `report_injections` row so the recovery sweep stops retrying. |
| **B6** | `daemon/tools/instance_ops.py:2089` → `daemon/routers/answer_helper.py:495-529` (410 TOCTOU refusal `:509-529`; the `reviving_error_target` carve-out `:511`/`:243`) | deliver a question answer to the asker | yes for COMPLETED/TERMINATED (410 `ANSWER_TARGET_TERMINAL`, `daemon/models/common.py:52`) — **but ERROR/FAILED are REVIVED** (the carve-out) | **RESTRUCTURE** | **refused** — the ERROR/FAILED carve-out must NOT revive a superseded asker. The HTTP shape is the existing 410 (`daemon/routers/answer_helper.py:48`). |
| **B7** | `daemon/manager.py:16346-16357` (F2 pending-redrive leg; the resume leg `:15975`) | re-drive a pending task | yes — refuses terminal (`:16346-16351`) | **INHERIT** (the terminal refusal already covers a superseded instance, whose row stays TERMINATED) | skipped with the existing log line (`:16352-16357`). |
| **B8** | `daemon/tools/job_queue.py:2092` (busy gate `:2290-2295`; **COMPLETED-continue GRANTED FREELY** `:2301-2304`; FAILED revive-once `:2333-2341`; enqueue `:2372`) | give a finished instance more work | no (COMPLETED is deliberately exempt from the revive-once guard) | **RESTRUCTURE** | **refused** — the COMPLETED-continue branch is a free revive and would re-open a superseded instance. |
| **B9** | `daemon/tools/instance.py:6629` (`resume_instance`; the refusals at `:6644-6676` are question-pack / write-paused / NOT-FOUND / project-access) | resume a paused instance | **none at the tool** | **INHERIT + RESTRUCTURE** | a superseded instance is TERMINATED, not PAUSED, so the resume path is mostly inert — but the deferred-leg revive at `daemon/manager.py:16206-16210` (B19) is reachable from it. Refused there. |
| **B10** | `daemon/routers/messages.py:762` (HTTP POST /messages; the comment at `:729-735` explicitly routes COMPLETED/ERROR/FAILED/TERMINATED into the enqueue branch; RUNNING → `set_injection` `:621`) | user API message | none | **INHERIT** (refused at G1) | the API returns the refusal envelope (the house's HTTP refusal precedent is `daemon/routers/answer_helper.py:48`). |
| **B11** | `daemon/tools/instance.py:1634` (`_route_send_message`; terminal → "enqueue-revive" `:1666-1672`; the in-memory revive-once counter `:5296-5302`; enqueue `:5310`) | agent-to-agent message | none (the route is status-only) | **RESTRUCTURE** | **refused** with the typed token; the result text follows the house's refusal shape (`daemon/tools/instance_ops.py:259-261`). |
| **B12** | `daemon/api.py:4231` → `daemon/services/auto_continue_boot_pass.py:461` (candidate set read from `daemon/repositories/task/repository.py:1927-1962`; **the fence lands in the CALLER post-filter** — `auto_continue_boot_pass.py` / `boot_consistency_reconciler.py` — the repository stays read-only, §11.3) | boot-time checkpoint re-drive | the candidate set excludes PAUSED/TERMINATED/COMPLETED/ERROR/FAILED/WAITING_CHILDREN (`:1946-1959`) — **INDEPENDENT of G1/G3** | **ADD-AN-EXCLUSION** | **excluded** — additive to the existing six-status exclusion (negative control C: the two selectors MUST stay different). Needed because a crash between the tombstone and P's status write leaves P RUNNING, which this selector would otherwise re-drive. |
| **B13** | `daemon/repositories/message_queue/repository.py:626` (`find_retry_ready_messages`), `:641` (`move_retry_ready_to_ready`), `:599-624` (`reset_stuck_message_to_ready`) | retry a stranded message | the stuck-reset path excludes terminal (`:620-621`); the retry path has no instance-status guard | **ADD-AN-EXCLUSION** (additive) | a retry-ready row for a superseded instance is **not** moved to ready (it is dropped by the §4 release of the `message_queue` rows). |
| **B14** | `daemon/services/waiting_children_watchdog.py:2319` (+ `:2367`, `:2417`, `:2936`) | watchdog release notice to a parent | none at the enqueue | **INHERIT** (refused at G1) | the release notice is refused + logged; the watchdog's own one-shot guard set (`:4046`-family) is unaffected. |
| **B15** | `daemon/services/report_delivery_recovery.py:4014` (`MISSION_SETTLED_WAKE_SOURCE`; busy-check skip `:4004-4006`; one-shot guard set `:4046`) | mission-settled wake | **not a status guard** | **INHERIT** (refused at G1) | refused; the mission-settled wake is dropped + logged. |
| **B16** | `daemon/sources/adapters/scheduler.py:2674` (deferred lane) and `:3620` (`_route_via_job_queue`, def `:3452`, call `:3240`); **plus the deferral resolver** `daemon/sources/adapters/scheduler.py:3052-3091` (B41) | scheduler fire → the bound instance | none (the scheduler's `_is_instance_active` treats `completed` as INACTIVE — the scheduler adapter's reuse-mode path); the resolver is STATUS-BLIND (B41) | **INHERIT + ADD-AN-EXCLUSION + RESOLVER-FENCED** | the fire is refused at G1 **or** disarmed by the §4 schedule release (the only reliable stopper: clearing the deferred marker does NOT stop the next fire — `daemon/sources/adapters/scheduler.py:2574-2596`, §4.6); **AND** the deferral resolver is fenced at resolution time (B41). **The loop is bounded by R5's DISARM, not by the release emptying the resolver's target:** the resolver still returns P via the schedule's OWN `(source_id, source_id)` binding row (`daemon/sources/adapters/scheduler.py:3066-3068`; R10 re-points a DIFFERENT row — the chat binding — and never touches the schedule row; R6 leaves it in place). B41 is the crash-window backstop, not the cure. |
| **B17** | `daemon/sources/registry.py:1157` (`_handle_message`; binding lookup `:1254`; enqueue `:1607`; the `/new` force_new branch `:1252-1268`) | chat ingress | none | **RESTRUCTURE** (the §2.3 choreography lives here) | **NOT "dropped + logged" — that is the never-swallow violation.** A chat message for a superseded instance is **AUTO-HEALED to the successor** where one exists (§3.7), and where none exists it is **TRANSLATED into the explicit user-visible refusal** (§2.10(b)'s product string — the same string either way). The chat path **never swallows** the refusal: `daemon/sources/registry.py:1678-1683`'s generic `except Exception` arm is the swallow site, and it MUST NOT catch the typed refusal — §3.4's transport makes the refusal a typed value the registry handles **explicitly, before** that arm. The `/new` branch is replaced by the §2.3 choreography (Shape A). |
| **B18** | `daemon/services/room_delivery.py:790`, `:866`, `:957`, `:1153` (`LANE_B_CAS_ALLOWED` def `:86`; used `:952`, `:997`; the terminal branch `:978-983`; paused `:967`) | agent group chat delivery | **YES — the one family that already refuses a terminal target** | **INHERIT** (the existing terminal refusal covers it) | the room lane already does the right thing: a terminal parent gets a **durable pending event** (`:979-983`), never an enqueue. **This is the model to copy for the refusal shape** (§3.4). |
| **B19** | `daemon/manager.py:16206-16210` (deferred-leg revive; `_is_parent_terminal` `:16194`; "parent missing → skip" `:16197-16205`) and `:16472` (cascade_resume enqueue) | deferred-report recovery | the missing-parent case is skipped; a TERMINAL parent is REVIVED | **RESTRUCTURE** (the guard at G3 covers the revive) | refused; the deferred row is not transitioned to PENDING (`:16227-16239` never runs). |
| **B20** | `daemon/services/long_tool_nudge.py:1471` (guard `:1443-1451` `_TERMINAL_PARENT_STATUSES`; TOCTOU `:1478-1504`) | advisory nudge to a parent | **YES — already refuses terminal** ("never revive a terminal parent for an advisory", `:1444`) | **INHERIT** | refused; the nudge never fires. **This is the cheapest model to copy** (a pre-enqueue status read + a skip + a warning log). |
| **B21** | `daemon/routers/instances.py:992` / `:1037` (`source="api_gate_supersede"`, `route="api_gate_supersede"`) | the QUESTION-gate supersession route | n/a | **ADD-A-MEMBER (vocabulary hygiene only)** | **a vocabulary collision, not a precedent**: this is question-gate supersession, not instance supersession. The new action token must not reuse it. |
| **B22** | ~30 further enqueue callers, all **inheriting G1/G3**: `daemon/services/error_reporting.py:1032`; `daemon/services/job_feedback_observer.py:5071`; `daemon/services/job_processor.py:1319`, `:1425`, `:1745`; `daemon/services/job_queue_service.py:535`, `:2745`; `daemon/services/memoir_keepserve…:1227`; `daemon/services/message_processing_pipeline.py:1221`; `daemon/services/report_integrity_guard.py:896`; `daemon/services/upgrade_journal_sweep.py:1408`, `:1834`, `:2115`; `daemon/services/watchover_service.py:695`, `:749`; `daemon/services/husk_recovery.py:1732`; `daemon/services/instance_lifecycle.py:484`, `:6376`; `daemon/routers/answer_helper.py:531`; `daemon/routers/messages.py:478`; `daemon/routers/instances.py:989`; `daemon/services/room_delivery.py:790`, `:866`, `:957`, `:1153`; `daemon/services/work_notifier.py:1571`; `daemon/services/child_reports.py:1430-1431`; `daemon/services/long_tool_nudge.py:1471`; `daemon/tools/instance_ops.py:1539`, `:1706`; `daemon/tools/instance.py:5310`; `daemon/sources/adapters/scheduler.py:2674`, `:3620`; `daemon/sources/registry.py:1607`; `daemon/services/waiting_children_watchdog.py:2319`, `:2367`, `:2417`, `:2936` | enqueue / revive callers | none of their own | **INHERIT** | refused at G1; the triggering artefact is handled per its type (event dropped + logged; schedule cancelled; nudge/reclaim/answer refused). |

| **B23** | `daemon/services/husk_recovery.py:1591-1613` (redispatch arm) → `daemon/sources/adapters/scheduler.py:1477-1534` (`_is_instance_active`) | the husk lane's redispatch never names an instance — it names a **schedule execution** (`execution_id = schedule_key`, `adapter.redrive_execution` at `:1610-1613`); the fire lands on an instance via REUSE-mode resolution where `is_active = instance.status in (RUNNING, WAITING, WAITING_CHILDREN)` | **none** (the candidate SQL is `never_dispatched_state_expr()` + age bound + actionable-intent filter — "NOTHING ELSE") | **RESTRUCTURE** (enforce the fence at the REUSE-RESOLUTION and ENQUEUE-PRELUDE sites, NOT at the husk lane) | a superseded row is NOT active ⇒ the reuse path treats it as **REUSABLE** ⇒ the fire is re-dispatched INTO the superseded row ⇒ the enqueue prelude (`instance_messaging.py:3365-3375`) flips it to RUNNING. Fence at G1 (enqueue) + exclude superseded from the reuse-mode "active" set. |
| **B24** | `daemon/services/scheduled_fire_supervisor.py:779-797` (dead-lineage veto; `_DEAD_INSTANCE_STATUSES = ("terminated","error","failed")` at `:86`); `daemon/manager.py:16346-16351` (F2 liveness gate); `daemon/sources/adapters/scheduler.py:1477-1534` (reuse-mode "active" set); selection `daemon/repositories/source/repository.py:2208-2223` (no `instances` join) | the schedule-fire supervisor REDRIVES (does not refuse) a superseded row through BOTH legs unless excluded at three places | **the dead-lineage veto ALREADY blocks a settled TERMINATED row** (`scheduled_fire_supervisor.py:86` — `_DEAD_INSTANCE_STATUSES` includes `terminated`); the gap is the **crash window only** (a RUNNING-but-fenced row passes the veto) | **ADD-AN-EXCLUSION** (at all three sites) | excluded as dead lineage + refused at F2 + not-active in reuse mode. The supervisor REDRIVES, it does not refuse — so all three exclusions are required; any one missing re-opens the path. **S11 correction:** the exclusion is required for the crash window (RUNNING-but-fenced) only — a settled TERMINATED row is already vetoed. |
| **B25** (LEAVE ALONE — but the "never selected" claim is FALSE in the crash window) | `daemon/services/job_queue_service.py:2379` (`_has_live_work`); the scan's selection `daemon/repositories/instance/repository.py:2664` (`status NOT IN (terminal_csv)`) + anti-join `:2677-2681`; the act `daemon/services/job_queue_service.py:2394` (`terminate_instance`); fail-open `:2836-2841` | the zombie reaper is **NOT a fence site** — it TERMINATES, never revives. **BUT "a superseded row is NEVER selected" is TRUE ONLY while the row is TERMINATED.** In the **crash window** (tombstone written, teardown not yet done) the row is still **RUNNING-but-fenced** ⇒ `status NOT IN (terminal_csv)` does **not** exclude it ⇒ the reaper **CAN** select it ⇒ `terminate_instance` ⇒ **child cascade ⇒ D8 violated**. | n/a | **PIN + the reconcile's teardown completion (primary) + an ADDITIVE scan exclusion consulting the record (belt)** — §9's four-step job re-runs the P-scoped teardown so the row reaches TERMINATED, **AND** the scan gains a superseded exclusion. The two reaper defects (the TOCTOU guard `_has_live_work` lacks the scan's self-shield exemption; it FAILS OPEN on probe error) are **REPORT-ONLY** defects that belong to another lane — see §15 (out-of-scope) and `## Disagreements`; they are **NOT fixed here**. | in the crash window the row is RUNNING-but-fenced and **IS selectable** ⇒ the protection is **TWO mechanisms, both required**: (i) the reconcile's teardown re-run (so the row is TERMINATED before the scan can select it), **and** (ii) the scan's selection **consulting the fence** (so a fenced row is never selected even if the reconcile has not run yet). The fence's protection does not depend on the reaper's guard (P-12). |
| **B26** | `daemon/services/husk_recovery.py:375` (terminalize gate: `instance_status not in ("terminated","failed","error","cancelled")`) | the husk lane's terminalize gate uses a NON-canonical 4-member set (`cancelled` instead of `completed`) | the set contains `terminated` (so a terminated/superseded row is NOT terminalized) | **INHERIT** (no change needed under the settled design) | **structurally unreachable**: because `"terminated" ∈` the set, the terminalize branch is NOT taken for a superseded row. **This is an unintended proof of leader direction 2** — under a new-status design (`superseded` not in the set) the hole OPENS and the husk lane would TERMINATE a fenced row. Must be edited only if the design moves to a new status value. |

**B27–B40 — THE ROWS THE ARCHITECTURE REVIEW ADDED.** The census is **52 real `enqueue_message*` call sites + 1 indirect + 1 parameter-passed** (architect §2.5); B1–B26 named ~30 of them, so **the fence table was materially incomplete**. The rows below are the architect's **E-labels**, carried here verbatim so the two documents can be diffed. The `E-n` label is the architect's; the `B-n` label is this plan's.

| # | file:line | what it does today | terminal-guard today? | change class | what a superseded instance gets there |
|---|---|---|---|---|---|
| **B27** (E9) | `daemon/api.py:717` | the schedule-fire supervisor's **instance-bearing redrive leg** → `resume_processing_job` | the supervisor REDRIVES, it does not refuse (§3 row B24) | **INHERIT + STATUS-EXCLUSION** | refused at the F2 liveness gate (`daemon/manager.py:16346-16351`) **and** the fence's audited refusal fires; the leg never delivers a turn onto a fenced row. **Absent from B1–B26.** |
| **B28** (E11) | `daemon/sources/adapters/scheduler.py:1477-1534` (the reuse-mode resolution; the `is_active` tuple `:1528-1532` **at base `8990fffde`** → `:1549-1553` **on `fc11e0aec`**) | reuse-mode resolution: reads the mapping, reads the instance, computes `is_active = status in (RUNNING, WAITING, WAITING_CHILDREN)` ⇒ **a TERMINATED (or superseded) target is "REUSABLE"** ⇒ the fire is dispatched INTO it | **NONE** — the active set is the *reuse* set, not a fence | **RESTRUCTURE (the REUSABLE trap)** | the resolution must **consult the fence**: a fenced target is NOT reusable ⇒ the fire is refused and swept, not dispatched into the superseded row. **The load-bearing fix for U2** (§9.5(a)). |
| **B29** (E13) | `daemon/services/schedule_fire_watch.py:277-280` (`arm_creator_watch`; the arm at `:277`–`:280`, the `_bump("armed")` at `:281`) | mints a **fresh `job_watchers` row on the CREATOR at every fire** | **NO status gate at all** ⇒ a TERMINATED (or superseded) creator keeps getting re-armed | **RESTRUCTURE — fence AT THE SITE** | the fence is consulted **between the cap check (`:256-274`) and the `add_watch` (`:276-280`)** ⇒ a superseded creator gets **NO new watch row** (`armed=False`, reason `superseded_creator`); the fire itself still proceeds (the scheduler swallows arming failures, `daemon/sources/adapters/scheduler.py:3611-3618`). **Purely additive for non-superseded creators.** This is the **unbounded refuse/compensate loop** the architect names — the arming site is where it starts. |
| **B30** (E16) | `daemon/services/work_notifier.py:1970` (the **non-claiming** mission-QA lane) | a second delivery lane that does NOT claim the watcher row; its except arm (`:1976-1986`) logs "row untouched" and performs **no compensation** | none | **RESTRUCTURE + the machine-sourced TERMINAL disposition** | on a typed superseded+machine refusal the lane must **DELETE the row** — otherwise it is re-attempted on every sweep. **The machine-sourced disposition is DROP, NO COMPENSATION** (§4.4). |
| **B31** (E17) | `daemon/repositories/task/repository.py:4802-4824` (the **`heartbeat_emit_stuck` disjunct**) + its caller `daemon/services/task_processor.py:1855` (`claim_pending_task`) | the disjunct **BYPASSES the PAUSED/TERMINATED status exclusion entirely** ⇒ a superseded row's Task is claimable through it | **NONE** — the exclusion is bypassed | **ADD-AN-EXCLUSION, IN THE CALLER** | the fence is consulted at that disjunct **in the caller** — `daemon/repositories/task/repository.py` stays **NO EDIT** (§11.3, C4). A superseded row's Task is never claimed ⇒ no turn. **This is the claim-gate bypass the plan named in C4 but never gave a row.** |
| **B32** (E47) | `daemon/services/question_pause_set.py:1078-1094`, `:1122-1138` | the park-tombstone release/clear paths | window-dependent | **STATUS (window-dependent)** | unreachable **once TERMINATED**, but **reachable during the record-before-terminate window** ⇒ the release must **consult the record**, and must **CLEAR, never RELEASE** (§9.4, §4.4(b)). |
| **B33** (E50) | `daemon/manager.py:16578` | the **promote-hold release handler** re-issues a deferred resume | none of its own | **INHERIT (G2)** | the handler's resume passes the turn funnel ⇒ **G2 refuses it** ⇒ no turn on a fenced row. **Absent from B1–B26.** |
| **B34** | `daemon/sources/registry.py:1496`; `daemon/routers/messages.py:621`; `daemon/tools/instance.py:5099`, `:5206`; `daemon/tools/instance_ops.py:1701`; `daemon/tools/job_queue.py:3748`; `daemon/services/room_delivery.py:546`, `:779`, `:851`, `:936`, `:1137`; `daemon/services/pok_ari_seam.py:209` | **the live-injection lane (`set_injection`)** — a **turn-feeding path**: a chat message to a still-**RUNNING** superseded predecessor (the crash-before-cancel window) is injected **inside P's live turn** | `INJECTION_ELIGIBLE_STATUSES = {"running"}` (`daemon/constants.py:960-962`) — the gate is **RUNNING-only**, so a RUNNING-but-fenced row **passes** it | **RESTRUCTURE (the injection gate must consult the fence)** | the injection gate must consult the fence ⇒ a fenced predecessor gets **no injection**. The mapper auto-heal closes it **iff** the auto-heal runs at the mapper's resolution return (`daemon/sources/mapper.py:471-477`), which precedes the injection decision (`daemon/sources/registry.py:1321` before `:1445`) — but the **gate itself must not rely on that ordering**; the enumeration test must collect `set_injection` or a regression ships un-fenced. |
| **B35** | `daemon/services/schedule_fire_notify.py:154` (the call), bound via `getattr` at `:142` | an **INDIRECT** dispatch — the enqueue name is resolved dynamically, so a name-based scan misses it | none | **RESTRUCTURE (INHERIT at G1)** | the indirect dispatch reaches G1 like every other enqueue; the **L2 indirect-dispatch census layer** (§3.6) is what proves it is fenced — a name-based scan alone would miss it. |
| **B36** | `daemon/services/watchover_service.py:1416` | a watchdog-driven enqueue | none of its own | **INHERIT (refused at G1)** | refused; the watchdog's own one-shot guard set is unaffected. **Absent from B1–B26.** |
| **B37** | `daemon/tools/chart_tools.py:544`; `daemon/tools/compare_tools.py:517` | two tool-driven enqueues (a chart tool and a compare tool) | none | **INHERIT (refused at G1)** | refused with the typed token; the tool surface writes the audited refusal row (§3.4's per-surface shape). **Absent from B1–B26.** |
| **B38** | `daemon/tools/instance.py:1074`, `:4589`, `:4803` | three agent-tool enqueue paths | none | **INHERIT (refused at G1)** | refused with the typed token and the house refusal envelope. **Absent from B1–B26.** |
| **B39** | `daemon/tools/job_queue.py:3678`, `:3735` | two job-queue-tool enqueue paths | none | **INHERIT (refused at G1)** | refused with the typed token. **Absent from B1–B26.** |
| **B40** | `daemon/utils.py:769` | a shared-helper enqueue | none | **INHERIT (refused at G1)** | refused with the typed token. **Absent from B1–B26.** |
| **B41** (S1) | `daemon/sources/adapters/scheduler.py:3052-3091` (the status-blind deferral resolver `_resolve_deferrable_target`, returns `(instance_id, status)` with **no liveness test** — base `8990fffde`; re-derive on `fc11e0aec`); inactive fall-through `:4068-4084` → `_execute_run` → B28 REUSABLE resolution → `enqueue_message_job` `:3641-3649`; busy branch `_defer_delivery` `:2504` → enqueue `:2695-2703` → except leg `:2726-2735` (FAILED + episode), re-arm `SCHEDULER_ERROR_RETRY_S=5.0` (`constants.py:687`) | scheduler deferral resolution → the bound instance | **none** — the resolver is STATUS-BLIND (returns the row's status verbatim) | **RESTRUCTURE** (fence at resolution time) + **ADD-AN-EXCLUSION** | the deferral bookkeeping is **RELEASED** (R5's DISARM is the cure, via the schedule's own `(source_id, source_id)` row (`daemon/sources/adapters/scheduler.py:3066-3068`); B41 is the crash-window backstop) **AND** the fence row is the **BACKSTOP**: a superseded target makes the resolution return a typed refusal (no turn, no re-arm). **Fire outcome (A2):** both consumers (`daemon/sources/adapters/scheduler.py:4026` and `:3416`) return **`FIRE_OUTCOME_REFUSED_PERMANENT`** — never `None` (None means RE-ARM, `scheduler.py:2984-2987`); the deferred-enqueue refusal leg is `scheduler.py:2726-2735`; B41's `fence_class` is **STATUS** (the resolver is STATUS-BLIND). Refusal logs rate-limited per `(instance_id, surface)` at 2 lines per `(instance_id, surface)` per 60 s window — one at first refusal, one at window close (counter increments on every refusal); the key is `(instance_id, surface)`. |

**Fence-site count: 41 rows (B1–B41).** B1–B22 are the original turn-start surfaces (B22 is the grouped ~30 inheriting callers); B23–B26 are new rows forced by doc 04 (B23 husk redispatch U2; B24 schedule-fire supervisor U4; B25 zombie-reaper TOCTOU D-7/D-8 — **corrected, see the row**; B26 husk terminalize gate D-3); **B27–B40 are the rows the ARCHITECTURE REVIEW added** (the census is **52 real `enqueue_message*` call sites + 1 indirect + 1 parameter-passed**, and B1–B26 named only ~30 of them — architect §2.5); **B41 is the S1 review-revision addition** (the status-blind deferral resolver). **The table is now a REGISTERED ENUMERATION, not a hand-maintained list** (see the paragraph below and §3.6) ⇒ **a new site cannot be added un-fenced**. The fence is the refusal predicate evaluated before the flip (G1/G3); terminal-set membership is downstream classification.

**⇒ THE ENUMERATION IS REGISTERED — the table above is CODE, not test data.** The rows live in a **registered map module** — `daemon/services/turn_start_surfaces.py` (the sibling of `supersession.py`), one row per entry: `surface_id, file, enclosing_symbol, method_name, family, fence_class, source_class, reason (non-empty), gate_ref`, with `fence_class ∈ {G1, G2, G3, SITE, STATUS, RECORD}` (a **closed vocabulary**). **The registry is CODE, not test data**, so the runtime can read it too (metric labels, the refusal-shape map) — a test-only list drifts from the implementation. **The enumerated-entries test reads THIS registry** (§3.6's three-layer census) ⇒ a new enqueue/revive/injection site that is not registered **fails at CI time**, before any runtime test — **the earliest detector**.

**⇒ TWO LABELS, TWO SERIES — the cross-document mapping.** This plan's fence rows are `B-n`; the **architect's** census labels are `E-n`; the **architect's** *binding carriers* (§5.2) are ALSO `B1/B2/B3` — **a collision with this plan's fence rows**. ⇒ **In §5.2 the carriers are this plan's `C1/C2/C3`**, and the mapping to the architect's labels is stated there. **Never cross-read the two `B` series.**

**Two families are NOT enqueue sites and must be listed separately:**

- the **manager revive seam** — `daemon/manager.py:13237-13250` (G3) — reached without an enqueue by B4 (`:1818-1823`), B19 (`:16206-16210`) and the G2 funnel (`daemon/services/instance_messaging.py:4706-4719`). G3's guard covers all three.
- the **scheduler fire path** (`daemon/sources/adapters/scheduler.py:3452`/`:3620`, `:2674`) — its target-side read is **STATUS-BLIND** (`daemon/sources/mapper.py:248-294`, the existence-only check and the status-blind return at `:477`), so a terminated instance keeps resolving as the delivery target. The fence at G1 is the only thing that stops the fire → the delivery. That is why the §4 schedule release is load-bearing, not optional.

### 3.4 The refusal shape — TYPED and AUDITED

**Typed token:** `superseded-target-refused`, in the house's `[a-z][a-z-]*` family, defined next to `daemon/tools/instance_ops.py:211-213`.

**⚠ THE TOKEN-SURFACE DISTINCTION — VERIFIED IN CODE (pointer 1).** Three grammars, three surfaces, **never conflated**:

| token | surface | grammar | verified at |
|---|---|---|---|
| the **observer-channel `$.kind`** (`supersede_intent`, `supersede_skipped_standing_duty`, `supersede_release` — the ONE observer-kind set, B8) | the observer channel's JSON event record | **UNDERSCORE — NO HYPHEN**: `_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")` (`daemon/services/observer_channel/writer.py:352`; the module comment says so at `:144`; enforced `:705-706`) | **a hyphenated kind is REFUSED at `:705-706`** — the enforcement is a runtime check, not a convention |
| the **wire / refusal-reason token** (`superseded-target-refused`, `supersession-read-failed`) | the house refusal envelope `reason=<token>` and the machine-facing refusal | **HYPHEN is legal** — the house's own reason tokens are hyphenated (`protected-target-confirmation-required`, `confirmed-target-mismatch`, `no-user-provenance`, `daemon/tools/instance_ops.py:211-213`) | these tokens are **NOT registered kinds** — they are refusal REASONS, and the observer channel's `KNOWN_KINDS` (`:148-153`) does not carry them ⇒ **a hyphenated token is legal here BECAUSE it is not a registered kind** |
| the **commission-message `kind=` token** | the FINAL non-empty line of a dispatch instruction | **HYPHEN-ONLY**: `r.fullmatch(r"kind=([a-z][a-z-]*)", final)` (`scripts/maintenance/disk_inflight_detector.py:767`) — underscores are rejected | a separate grammar again |

**⇒ The rule, stated once:** *an **observer-channel `kind`** must be **underscore**-compliant (`_KIND_RE`); a **wire / refusal-reason** token **may** be hyphenated **if and only if it is not a registered kind**.* `superseded-target-refused` and `supersession-read-failed` are refusal reasons ⇒ hyphenated is correct; `supersede_intent` and friends are registered observer-channel kinds ⇒ underscore is correct.

**⚠ THE TRANSPORT (the missing piece — there is NO typed refusal transport today).** `daemon/services/instance_messaging.py` raises only a generic `RuntimeError` (`:3019`) and a generic `ValueError` (`:3141`), and `daemon/services/work_notifier.py:1597` catches **bare `except Exception`** ⇒ **a machine caller cannot branch on the refusal today**, the refuse/compensate loop is unbounded, and a CHAT refusal can be silently swallowed by `daemon/sources/registry.py:1678-1683` (its generic `except Exception` arm does NOT re-raise unless the stage is `inject` or the error is a `TimeoutError`) — **which violates the never-swallow pin.**

**⇒ THE SPEC (normative, stated ONCE here and referenced from §2.10 and §10):**

1. **A typed exception `SupersededTargetRefused`** is raised at **G1** (the enqueue prelude), carrying `source_class ∈ {chat, machine}`, `superseded_by` (the successor id, when known), `act_id`, and `token`.
2. **Exactly two canonical wire tokens**: **`superseded-target-refused`** (the ordinary refusal) and **`supersession-read-failed`** (the read-error variant — §3.1's O-1 contract). **A machine caller branches on the TYPE, never on a string match** — and the token is returned **structurally**, never regex-recovered (`daemon/tools/instance_ops.py:221-228`).
3. **The machine callers branch — named, one per site:**
   - **the CAS-claim lane** (`daemon/services/work_notifier.py:1571`; the except arm `:1597-1602`, the compensation UPSERT `:1643-1654`): on a typed superseded+machine refusal ⇒ **drop the `job_watchers` row and DO NOT compensate** (skip the UPSERT). **Every other error class** (DB error, shutdown, transient) **must still reach the compensation** — at-least-once is preserved for every non-superseded target (§3.5 negative control A).
   - **the non-claiming mission-QA lane** (`daemon/services/work_notifier.py:1970`): on a typed superseded+machine refusal ⇒ **DELETE the row**, or it is re-attempted on every sweep (§3 row B30).
   - **the creator-watch arming site** (`daemon/services/schedule_fire_watch.py:277-280`): consult the fence **between the cap check and the `add_watch`** ⇒ **no new watch row** for a superseded creator (§3 row B29).
4. **The chat path TRANSLATES, never swallows.** The registry catches the typed refusal **explicitly, BEFORE** its generic `except Exception` arm (`daemon/sources/registry.py:1678-1683`) and performs an **explicit `adapter.send(...)`** — the same shape as the `/new` confirmation (`daemon/sources/registry.py:1342-1347`) — with the §2.10(b) product string, and marks the spool row `enqueued` afterwards so a redelivery is a **dedup**, not a repeated error. The mapper raises a **typed `SupersededBindingRefusal`** (house precedent: `BoundCallerRefusal`, `daemon/sources/mapper.py:90-130`) so the registry can catch it **by type**.
5. **The audit row is BOUNDED.** A refusal writes an audited row **only on the tool/HTTP surfaces** (low volume — `write_refusal`, `daemon/repositories/instance_ops/repository.py:284-318`); internal fan-out produces "no enqueue + a dropped record + a log line", **coalesced per `(instance, surface)` window**. **The bound must be PINNED** (§10) or a message flood writes a row per message.

**Per-surface token grammar (doc 04 D-4).** The observer channel and the disk-inflight parser have **opposite** grammars, so the token vocabulary is **per-surface**: the observer-channel surface (`daemon/services/observer_channel/writer.py:352`, `_KIND_RE = ^[a-z][a-z0-9_]{0,63}$`, no hyphen, enforced `:705`) carries the ONE canonical **underscore** set (`supersede_intent`, `supersede_skipped_standing_duty`, `supersede_release` — B8); the disk-inflight surface (`scripts/maintenance/disk_inflight_detector.py:748-770`, `kind=[a-z][a-z-]*`, hyphens only) carries the **hyphen** form (`instance-supersede`, `instance-supersede-skip-standing-duty`, `instance-release` — the ONE canonical set, D-35/§12.2). A token legal on one surface is illegal on the other. Doc 03's proposed `kind=supersede-skip`/`supersede-release` would be REJECTED by the observer channel. The agent-tool/HTTP/internal-fan-out refusal token `superseded-target-refused` (hyphen form) is used on the tool/HTTP surfaces, which follow the hyphen family (`daemon/tools/instance_ops.py:211-213`).

**Envelope:** the house refusal envelope `f"Error: {label} REFUSED — reason={token}: {message}"` (`daemon/tools/instance_ops.py:259-261`), returned **structurally** — never recovered by a regex (`daemon/tools/instance_ops.py:221-228`).

**Audit:** the refusal is written on the `instance_ops_audit` ledger with `outcome="refused"` and the refusal text in `error_message` — the existing `write_refusal` path (`daemon/repositories/instance_ops/repository.py:284-318`). For the non-tool surfaces the `action` column takes a surface-specific value (e.g. `enqueue_refusal`, `turn_start_refusal`); the column is free text (`daemon/repositories/instance_ops/models.py:128`), so no schema change is needed.

**Per-surface shape (the house has three incompatible precedents; the plan picks one per surface, following the investigation's OQ-5 framing):**

| Surface class | Refusal shape | Precedent |
|---|---|---|
| agent tools (B2, B3, B8, B11) | the `_refusal` envelope + a typed token + an audited row | `daemon/tools/instance_ops.py:259-261`, `daemon/repositories/instance_ops/repository.py:284-318` |
| HTTP (B6, B10) | `410` with a typed code (the house's terminal-target code) | `daemon/routers/answer_helper.py:48` (`ANSWER_TARGET_TERMINAL`), `daemon/models/common.py:52` |
| internal fan-out (B1, B5, B14, B15, B16) | **no enqueue + a durable pending/dropped record + a log line** | `daemon/services/room_delivery.py:978-983` (the one family that already refuses a terminal target) |

**⇒ B22 is dispositioned ONCE, here — not per caller (iteration 002).** B22 is the §3.3 GROUPED row of ~30 further enqueue callers, all of which **INHERIT G1/G3**; it is NOT a separate surface class in the table above. Its disposition is exactly this row's shape — **no enqueue + a dropped record + a log line** (machine) or the TRANSLATE path (chat) — asserted by G1/G3's own tests, never re-counted per caller.

**The refusal must NOT consume the revive budget.** The agent-tool revive-once counter (`daemon/tools/instance.py:5296-5302`) and the `job_continue` counter (`daemon/tools/job_queue.py:2333-2341`) count *revivals*, not refusals — a superseded refusal is not a revival and must leave the counter at zero (this is the same discipline as the busy-queue guard at `daemon/tools/instance.py:5288-5295`: "a busy queue must not consume the revive budget").

### 3.5 The three NEGATIVE CONTROLS — not optional

**Negative control A — the job-event notifier row (`daemon/services/work_notifier.py:1571`).**
*What it protects:* the **lost-parent-wake** class (board `wi-c888fc93`: an enqueued nudge DID wake an idle root ~1 min later). The watcher row is **CAS-DELETED on the way in** (the S15 comment at `:1556-1569`), so a superseded-target exclusion placed **AT THIS SITE** ("skip the watcher because the target is superseded") would **silently lose the delivery and never redeliver it**.
*Therefore:* the exclusion is **NOT** placed here. The enqueue at `:1571` proceeds and is refused **downstream at G1**; the raise lands in the `except` arm at `:1597-1602`, which (for a **non-superseded** target) accumulates the claimed watcher for the **compensation UPSERT** at `:1643-1654` — the at-least-once contract (`:1655-1669` logs the residual exactly-once edge case). The row survives until the §4 release drops it. **S13 correction (adjudicated):** the compensation is **CONDITIONAL ON THE REFUSAL CLASS** — **`superseded + machine ⇒ drop, no compensation`** (the row is dropped, not compensated — re-inserting it would re-attempt the delivery on every sweep and re-open the unbounded refuse/compensate loop §3.4 forbids); **every other error class (DB error, shutdown, transient) ⇒ compensate** (at-least-once preserved for every non-superseded target). The CAS-claim lane (`work_notifier.py:1571`) branches on the **typed refusal's `source_class`** — `source_class=machine` + `superseded-target-refused` ⇒ drop + skip the UPSERT; anything else ⇒ the compensation UPSERT runs. This is the same disposition §4.4(d) and §3.4 point 3 prescribe. **The CAS-claim lane never compensates a superseded+machine refusal.**
*Invariant to pin:* "a job-event delivery to a superseded target leaves the watcher row intact (compensated) ONLY for non-superseded error classes; a superseded+machine refusal drops the row with no compensation; the delivery is refused with the typed token".

**Negative control B — the graphless-husk bare new turn (`daemon/tools/instance_ops.py:1698-1709`).**
*What it protects:* the **CODE discriminator is "NO LIVE GRAPH TASK"**, not "status is terminal":
```python
graph_task = getattr(manager, "_graph_tasks", {}).get(target_id) …      # :1698-1699
if graph_task is not None and not graph_task.done():                      # :1700
    manager.set_injection(target_id, message, …)                         # :1701-1703  (no turn)
else:
    enqueue_result = await manager.enqueue_message(target_id, message, …) # :1706-1708  (a BARE NEW TURN)
```
Collapsing this into a status test would stop a **LIVE terminal-labelled instance** from receiving injections. Therefore the superseded guard is inserted **around** this branch, never **inside** the discriminator: a superseded instance is refused **before** either branch, and the live-graph-task test keeps its meaning for everything else.
*Invariant to pin:* "the live-graph-task discriminator is unchanged; a live terminal-labelled instance still receives `set_injection`".

**Negative control C — the two selectors must stay DIFFERENT (`daemon/repositories/task/repository.py:4822-4823` vs `:1946-1959`).**
*What it protects:* the claim gate excludes **only** PAUSED/TERMINATED:
```sql
SELECT instance_id FROM instances WHERE status IN (:status_paused, :status_terminated)   -- :4822-4823
```
so a **COMPLETED/ERROR/FAILED** instance's Task IS claimable — and the cross-system guard (`:4826-4845`) is scoped to `process_message` only, so a COMPLETED root's `PROCESS_REPORT` Task must stay claimable or the report **orphans**. The other selector (`find_auto_continue_candidates`, `:1946-1959`) excludes the wider six.
*Therefore:* the superseded exclusion is **ADDITIVE to both selectors** and never a substitution. The claim gate's predicate string stays `status IN (:status_paused, :status_terminated)` **plus** a superseded term — it is NOT widened to the six-status set.

> **C4 (additional hazard).** The claim gate's `heartbeat_emit_stuck` disjunct (`daemon/repositories/task/repository.py:4802-4824`) **BYPASSES the status exclusion entirely** — a superseded row's Task can be claimed through it even though the row is TERMINATED. The fence must therefore ALSO be consulted at that disjunct (an additive exclusion, never a substitution), and §11's ownership verdict keeps `daemon/repositories/task/repository.py` as **NO EDIT** — the fence is consulted in the caller, not in the repository SQL.
*Invariant to pin:* "the claim gate's terminal set is still exactly {paused, terminated}; the auto-continue selector's set is still the six; the superseded exclusion is a separate, additive term in each".

### 3.6 The test-enumeration requirement (direction 4) — now a REGISTERED enumeration

**The code had NO registry of turn-start entries, so "one predicate, many call sites" could not be enforced by construction — it was enforced by a test that ENUMERATES the entries.** **This pass makes the enumeration REGISTERED: the list becomes CODE, and the test reads the code.** That is the architect's matrix row 3 — *"one shared predicate + a registered enumeration"* — and it is what makes the census self-maintaining.

**THE REGISTRY (normative).** `daemon/services/turn_start_surfaces.py` — the sibling of `supersession.py` — one row per entry: `surface_id, file, enclosing_symbol, method_name, family, fence_class, source_class, reason (non-empty), gate_ref`, with `fence_class ∈ {G1, G2, G3, SITE, STATUS, RECORD}` (**a closed vocabulary**). **The registry is CODE, not test data** ⇒ the runtime can read it too (metric labels, the refusal-shape map) — a test-only list drifts from the implementation. §3.3's table (B1–B41) is the human-readable mirror of it.

**THE ENUMERATION TEST (normative) — a THREE-LAYER CENSUS in `tests/unit/test_supersession_enumeration.py`:**

- **L1 — AST call-site census.** Walk `daemon/` + `plugins/`; collect every `ast.Call` whose callee resolves to the **WATCH SET** = `{enqueue_message, enqueue_message_job, _revive_terminal_instance, resume_processing_job, _process_message_with_tracking, _schedule_explicit_handle_resume, _resume_processing_background, arm_creator_watch, notify_schedule_fire, redrive_execution, set_injection, transition_status_if, update_status, graph.astream}`. **The resolution rule = the LAST segment** of the attribute chain (it catches `manager.enqueue_message`, `self._manager.enqueue_message_job`). **The key is `(file, enclosing function/class NAME, method name)` — NEVER a line number** (POK `pin-01-cite-by-name-not-line`). **⇒ The watch set now includes `set_injection`, `transition_status_if` and `update_status`** — the three names the earlier draft omitted, and `set_injection` is the **live-injection turn-feeding lane** (§3 row B34). **S12 addition:** the L1 census ALSO collects every `ast.Call` whose callee resolves to a **TARGET-RESOLUTION function** — `_mapping_instance_exists` (`daemon/sources/mapper.py:248`), `get_instance_mapping` (`daemon/repositories/source/repository.py:1282`), and any function whose name matches `*_resolve_*target*` / `*_target_resolution*` — so a future resolver returning a routing target cannot pass CI un-fenced. These are tracked in a companion list `TARGET_RESOLUTION_NAMES` with an explicit `EXEMPT` row + reason for non-routing readers (e.g. the husk lane's existence probe). A resolver not registered and not exempted fails the enumeration test.
- **L2 — indirect-dispatch census.** Resolve (a) a local name bound to `getattr(<x>, "enqueue_message_job" | "enqueue_message")` (catches `daemon/services/schedule_fire_notify.py:142` → `:154`, §3 row B35); (b) a **function parameter** named `enqueue_message` / `enqueue_message_job` (catches `daemon/services/message_processing_pipeline.py:1221`).
- **L3 — literal-string net.** A text scan for the watch names across `daemon/` + `plugins/`; every hit must be in a file the registry names, **or** the registry carries an explicit `EXEMPT` row with a reason. This is the safety net for `**kwargs` dispatch and dynamically built names.

**THE ASSERTIONS (normative):** (1) every collected site is **registered**; (2) every registered row is **still present** (staleness ⇒ FAIL); (3) every row's `fence_class` is in the closed vocabulary and its `reason` is **non-empty** — *a row that cannot cite the exclusion/release that makes it safe is OPEN by definition*; (4) `graph.astream` resolves to **exactly ONE** site (`daemon/services/instance_messaging.py:6430`); (5) `STATUS`/`RECORD` rows MUST cite a **specific** exclusion/release token in `reason`.

**⇒ The enumeration is COMPLETE BY CONSTRUCTION, not by hand.** A new site that is not registered fails at CI time — the earliest detector, before any runtime test. **Known residual, stated honestly:** a call built by string concatenation across modules can evade the AST ⇒ the stated scope is **`daemon/` + `plugins/`** (`scripts/` never starts a daemon turn) — completeness is claimed for that scope, not globally. **The architect's `E31/E32/E37/E38/E39` labels are cited in its §10 delta list but are NOT expanded with a `file:line` in its §2.5 ⇒ they are recovered by this census at implementation time, not by hand** (Open item 43).

**THE RUNTIME TEST (normative):** for each of G1, G2, G3 and each B-site that calls the guard directly: a superseded instance produces a **refusal with the typed token** and **zero** new `message_queue`/`task` rows, **zero** status flips, and **one** audited refusal row — **and the machine callers branch on the TYPE** (§3.4's transport), not on a string.

**THE NEGATIVE-CONTROL TESTS (normative):** the three pins of §3.5, each RED at base / GREEN at head, each naming the mutation it pins (per the house's A/B rule: name the mutation, pin a stable identity — name + assertion text — not a drifting line position).

### 3.7 The mapper auto-heal seam — a NAMED fence-adjacent behaviour (clarification 2)

**The seam.** The mapper's target resolution has **TWO** parts and they must not be confused: `_mapping_instance_exists` (`daemon/sources/mapper.py:248-294`) is the **EXISTENCE CHECK** — a **bool** helper: **existence-only** (`instance_repo.get(instance_id) is not None`, `:293`), **status-blind** (it never reads `instances.status`), and it **FAILS OPEN on a read error** (`:284-294` — a verification failure logs and returns `True`, "trusting the mapping … so a transient DB hiccup doesn't accidentally cascade into a forced re-spawn"). **The RESOLUTION — the place that returns the target — is `daemon/sources/mapper.py:471-477` (`return mapping["agent_instance_id"]` at `:477`).** ⇒ **THE AUTO-HEAL LIVES AT THE RESOLUTION RETURN (`:471-477`), AFTER the existence check — NOT at `:248-294`.** The inbound chat path reads that mapping at `daemon/sources/registry.py:1254`.

**Why this seam is where the auto-heal lives.** The two-phase window (§2.10) leaves the binding naming a FENCED predecessor between the tombstone and the re-point. The mapper is the single place every inbound chat message resolves its target through — **the fence (G1/G3) can only REFUSE, because by the time a message is enqueued the target has already been chosen.** A superseded check here is therefore the ONLY place where a chat message can be RESCUED rather than refused.

**The required behaviour (normative).** At the mapper's target resolution (`:471-477`):
1. **READ** the supersede record for the resolved instance — the `instance_supersessions` row for `predecessor_instance_id = resolved_id` (§8.2/§8.5), the same read the fence uses. **A read failure is NOT "not superseded"** — it is the `supersession-read-failed` variant (§3.1's O-1).
2. **IF the target is superseded AND a successor exists AND the record's BINDING KEY MATCHES the `(source_id, external_user_id)` being resolved** → **COMPLETE THE RE-POINT** and **route to the successor**. **⇒ THE BINDING-KEY MATCH GUARD IS MANDATORY** — without it a **self-alarm** mapping row (`(schedule_id, schedule_id)`, `daemon/tools/self_alarm.py:968-982`) would be re-pointed to a chat successor. **The re-point MUST be the new in-place `repoint_instance_mapping` CAS UPDATE — NEVER `create_instance_mapping`** (`daemon/repositories/source/repository.py:1221-1280`), whose wholesale `mapping_metadata` replacement (`:1262-1270`) would drop `bound_to_caller`/`caller_instance_id`/`source` and re-open the E1 stranger-spawn door (`daemon/sources/mapper.py:442-462`). This in-band auto-heal is the **FAST path**.
3. **IF the target is superseded AND NO successor can be resolved** (S16 correction: under Shape A `successor_instance_id TEXT NOT NULL` and S4 precedes S5a, so a tombstone always carries a successor — "fenced AND no successor" is **UNREACHABLE** in the normal path; the only real case is **S's row hard-deleted** — a husk/retired row, observable via the instance repository) → **FAIL LOUD with a typed refusal (NO mapping delete)**: the mapper raises the **typed `SupersededBindingRefusal`** (house precedent: `BoundCallerRefusal`, `daemon/sources/mapper.py:90-130`) and the registry **catches it BY TYPE, explicitly, BEFORE** its generic `except Exception` arm (`daemon/sources/registry.py:1678-1683` — which would otherwise **swallow** it), then performs an **explicit `adapter.send(...)`** carrying §2.10(b)'s product string — the same shape as the `/new` confirmation (`daemon/sources/registry.py:1342-1347`) — with the spool row marked `enqueued` afterwards so a redelivery is a **dedup**, not a repeated error. **Never silence. Never delete the mapping** (`delete_instance_mapping` is refused on this path — §2.2; the re-point is a CAS, not a delete).
4. **IF the record read FAILS** → the mapper's existing fail-open posture still applies to the **EXISTENCE** check, and the superseded read follows the **READ-ERROR LEVER** (§7.6): **DEFAULT `fail_open`** — the read failure leaves the routing as it runs today (logged + counted + audited); under the operator's **OPT-IN `fail_closed`** the message is REFUSED LOUDLY (an explicit error reaches the user), never silently dropped, and a machine source takes the machine refusal path (§2.10's source-class split).

**CONCURRENCY WITH PHASE 2's OWN RE-POINT (the CAS loser re-reads).** Both paths use the same CAS on the expected predecessor: `UPDATE instance_mappings SET agent_instance_id=:S WHERE source_id=:sid AND external_user_id=:euid AND agent_instance_id=:expected_P`. If Phase 2 already re-pointed, the auto-heal's CAS matches **0 rows** ⇒ **re-read** and route to the current target. If the auto-heal wins, Phase 2's CAS matches **0 rows** ⇒ treat "already re-pointed to S" as success. **The loser re-reads, never overwrites.** (No `SELECT … FOR UPDATE` row lock exists today — `get_instance_mapping` at `daemon/repositories/source/repository.py:1282-1293` is a plain read; the CAS alone is sufficient for correctness.)

**The reconcile is the BACKSTOP; the auto-heal is the FAST path.** §9's reconcile re-points a stale mapping at boot (the durable repair); the mapper's auto-heal repairs it **in band, at the moment the next message arrives**, without waiting for the next tick. Both produce the same re-point; the auto-heal is simply earlier.

**The pin.** §10.2's **P-17** ("silently dropped user messages == 0") is the pin for this seam; §10.3's **P-NO-SILENT-DROP** mutation (remove the auto-heal AND the loud fallback) reddens it.

---

## 4. The release list (D6)

### 4.1 The normative list

**Everything that could wake I is released at T.** For each handle: the storage, the LIST function, the RELEASE function, whether the release is IDEMPOTENT, and whether it is WIRED TODAY or NEEDS-NEW.

| # | Handle | Storage | LIST function | RELEASE function | Idempotent? | Status |
|---|---|---|---|---|---|---|
| **R1** | job / mission watch rows | `job_watchers` (`daemon/repositories/job_queue/watcher_models.py:71`; unique `(job_id, instance_id)`) | `get_watches_for_instance` — `daemon/repositories/job_queue/watcher_repository.py:246-257` | `remove_all_watches_for_instance` — `watcher_repository.py:259-272` (DELETE WHERE instance_id) | **YES** | **WIRED — but BEST-EFFORT**: `daemon/services/instance_lifecycle.py:2963-2970` swallows the exception, so a DB failure leaves the watch LIVE. The supersession release must NOT be best-effort: a failure is recorded in the receipt and retried by the reconcile. |
| **R2** | pending message rows | `message_queue` (`daemon/repositories/message_queue/models.py`) | `DELETE FROM message_queue WHERE instance_id` is the release; the list is the same statement | `daemon/services/instance_lifecycle.py:5799-5805` | **YES** | **WIRED** (inside the terminate DB band, one txn with the other deletes). **AMENDED (S2): the release is SOURCE-CLASSED.** A `message_queue` row whose **true origin is a real chat adapter** is **FORWARDED / TRANSLATED to S** (P-17(B)) — NOT deleted — and carries the marker *"pre-supersession, from predecessor `<id>`, sent `<ts>`"*; the row's `forwarded_from_predecessor=<P>` metadata prevents drop/duplication on a second supersede. A row whose origin is **any machine source** (schedule fire, nudge, dependency-bus follow-up, room route, any machine source) is **DELETED (dropped, logged, counted)** per §4.4(d). **`role == "user"` is NOT a discriminator** — the scheduler adapter stamps alarm fires as `role=user`; the discriminator is the row's `source` column (`daemon/repositories/message_queue/models.py:64`), written UNCONDITIONALLY at the prelude (`daemon/services/instance_messaging.py:3169`): chat ingress stamps `f"{source_id}:{external_user_id}"` (`daemon/sources/registry.py:1381`); the scheduler stamps `"scheduler"` (`daemon/sources/adapters/scheduler.py:2698`, `:3644`) — unstamped machine lanes (chart_tools `internal_chart_reuse:`, compare_tools `internal_comparator_reuse:`, utils `internal_invoke_and_wait:`, `api_gate_supersede`) fall into the UNCLASSIFIED default and are treated as MACHINE. **The presentation enum `type` is NOT a discriminator either (alongside `role`).** **Rule: a POSITIVE chat rule** (source ∈ the chat-adapter sources) **+ a MACHINE allow-list** (scheduler, nudge, dependency-bus, room, job-event, the machine re-send) **+ an UNCLASSIFIED DEFAULT that fails closed** (unknown ⇒ drop + log + count — never forward on doubt). The count of forwarded rows lands in `instance_supersessions.forwarded_chat_rows`. |
| **R3** | dependency-bus deliveries (the DOWN side: I's own watches on its children) | `dependency_watchers` (`daemon/repositories/dependency_bus/models.py:139`) | `fetch_pending_for_target` — `daemon/repositories/dependency_bus/repository.py:183` | `DependencyBus.cancel_for_target` — `daemon/services/dependency_bus.py:1634-1707` (guarded PENDING→CANCELLED + in-memory cache purge at `:1683-1700`) | **YES** (guarded transition; already-terminal rows are not counted) | **WIRED** at `daemon/services/instance_lifecycle.py:576-589` — but the whole bus helper is best-effort (`:584-589` log+swallow). |
| **R4** | the dependency-bus UP side (**fires** watchers waiting on I) | the same table, the UP row set (`metadata.child_id` — `daemon/services/instance_lifecycle.py:356`) | `fire_for_terminated_target`'s own scan | `daemon/services/dependency_bus.py:1709+`, wired at `daemon/services/instance_lifecycle.py:396-399` | n/a | **MUST BE SUPPRESSED for a superseded instance** — see §4.4. |
| **R5** | armed schedules **BOUND to P via the C1 binding carrier — NEVER the creator key** (creator≠bound is the B1 over-reach) | `source_configs` (`daemon/repositories/source/models.py:99-119`; `config` JSONB at `:107-110`, `enabled` `:113`, `status` `:115`); the creator key `config["creator_instance_id"]` written at `daemon/services/scheduling_service.py:1179-1180` | **NONE EXISTS for the binding-keyed LIST** — the C1 carrier's reverse lookup (`get_instance_mapping_by_instance`, `daemon/repositories/source/repository.py:1295-1304`) returns only the FIRST row and is unfiltered; `list_source_configs` has no JSONB filter; `list_schedules` filters project/status/caller_agent_id only. **B1 RULING: the LIST is keyed on the C1 BINDING carrier (`instance_mappings` rows with `mapping_metadata['bound_to_caller']` truthy and `caller_instance_id == P`), NEVER on `config->>'creator_instance_id'`** | `cancel_schedule` — `daemon/services/scheduling_service.py:1234-1282` (evict + stop adapter `:1262`, then the atomic `repo.cancel_source_config` → `enabled=False` + `status='cancelled'` `:1263`) **⚠ TOCTOU RE-RESOLVE (B1 ruling, named explicitly): IMMEDIATELY BEFORE each cancel, re-resolve the arm's CURRENT bound instance from its C1 mapping row; if it is ≠ P (e.g. re-bound to a live Q via `_reuse_alarm`, `daemon/tools/self_alarm.py:1322`, `:1376-1385`), SKIP the cancel and record a `not_released_rebound_to_other` receipt entry + counter — NEVER cancel an arm now bound to another LIVE instance** | **YES at the repo layer; the SERVICE raises** `ValueError(f"Schedule already cancelled: {row.source_id}")` at `:1256-1257` → the release wrapper MUST treat that exact ValueError as success | **NEEDS-NEW**: the LIST enumerates arms whose **C1 binding maps to P** (NOT the creator key — B1), plus a release wrapper that (a) tolerates the already-cancelled ValueError and (b) performs the **TOCTOU re-resolve** before each cancel (skip + `not_released_rebound_to_other` when the arm is now bound to Q). |
| **R6** | self-alarm bound rows (the schedule's binding) | `instance_mappings` where `external_user_id == source_id` and `mapping_metadata["bound_to_caller"]` (stamped at `daemon/tools/self_alarm.py:968-982`) | **NONE EXISTS** — `get_instance_mapping_by_instance` (`daemon/repositories/source/repository.py:1295-1304`) returns only the FIRST row and is unfiltered | same as R5 (cancel the schedule) + the binding row is left in place (a cancelled schedule's binding is harmless — the E1 refusal path at `daemon/sources/mapper.py:442-462` already refuses a dead caller) | **YES** | **NEEDS-NEW** for the list (a per-instance list of ALL mapping rows). |
| **R7** | Ari-room membership | `chatroom_members` (the `ChatRoomMember` model — `daemon/repositories/room/models.py:15`; the `RoomMemberState` enum at `:114`; PK (room_id, instance_id); state active\|left) | **EXISTS — `list_member_rooms` — `daemon/repositories/room/repository.py:944-978`** (repo method; async service wrapper `daemon/repositories/room/service.py:520-541`): every room the instance holds a `chatroom_members` row in, filtered `ChatRoomMember.instance_id == instance_id` (`:976`, via `idx_chatroom_members_instance_id`); **ACTIVE-only by default** (`active_only=True` → `ChatRoomMember.state == RoomMemberState.ACTIVE.value`, `:978-981`); closed SYSTEM rooms excluded by default (`include_closed_rooms=False` → `:989-994`; a closed NORMAL room stays visible); ordered by `joined_at` (`:995`); `active_only=False` returns the LEFT rows too. **The OWNER row IS included** — the filter is membership-state + room-state only, never role/owner. **⇒ This is the SAME reader R16 names — the "rooms where this instance is a member" list R7 needs ALREADY EXISTS; R7 and R16 agree on the reader (R16's `daemon/repositories/room/repository.py:944-978` / `service.py:520-527` = this same function).** | `leave_room` — `daemon/repositories/room/repository.py:1155-1167` (state → `left`; the row is **NEVER deleted** — roster history + cursor substrate; the OWNER path raises `RoomLeaveOwnerError`) — **and the SERVICE-LEVEL leave the MEMBERSHIP ruling asks about EXISTS**: `RoomChatService.leave_room` — `daemon/repositories/room/service.py:401-416` (async; off-loads to the repo method at `:405-409` and adds the F-3 content-free `room_left` lifecycle broadcast at `:410-415`). **Service-level check (the ruling's condition) — SEARCHED AND SETTLED:** a whole-daemon census for a leave/depart/kick entry point returns exactly THREE definitions — `daemon/repositories/room/service.py:401` (the service), `daemon/repositories/room/membership.py:494` (the shared module-level helper the repo method delegates to at `repository.py:1165-1167`), `daemon/repositories/room/repository.py:1155` (the repo method) — and NOTHING else in `daemon/` (`daemon/services/room_delivery.py` / `room_gc.py` / `room_nudge.py` and `daemon/tools/room*.py` carry no other leave); the service-level leave's ONLY production caller today is `daemon/services/joined_room_context.py:1232` — nothing in `daemon/services/instance_lifecycle.py` terminate calls it. | **YES** (a second leave is a no-op on a `left` row) | **NEEDS-NEW — but NOT a reader**: the LIST already exists (`list_member_rooms`, this row's LIST cell); the owned work is the **owner-safe release sweep** `release_room_presence(instance_id)` (R16, §11 PHASE 5). **Branch taken (the MEMBERSHIP ruling's condition):** because a SERVICE-LEVEL leave EXISTS (`daemon/repositories/room/service.py:401-416`), the supersede release calls **THAT** service-level leave per ACTIVE membership (wired in as an additive act) — **NOT terminal blanking** — and **no new room machinery is needed for the leave itself** (the sweep, the owner-safe variant and the tags clear are the owned Phase-5 work). **In BOTH branches (the service-level leave, or terminal blanking had no service-level leave existed) the property that must hold is the SAME pin: P-ROSTER-INVISIBLE (§10.2) — "the superseded instance is rendered in NO room roster"**; the branch changes only HOW the property is reached, never WHETHER it is. **Note:** `leave_room` releases MEMBERSHIP only; the instance-global `working_tags` need the NEW `release_room_presence(instance_id)` (R16, §11 PHASE 5). |
| **R8** | pending question packs | **NOT a table** — `instances.metadata[QUESTION_PAUSED_SET_METADATA_KEY]` on the **ASKER's** row → `{pack_id: {instance_ids, paused_at, originator, pre_status}}` | write `daemon/services/question_pause_set.py:404-496` (`_merge_record_sync` `:301-334`); read `:499-532` | `release_question_paused_set` — `daemon/services/question_pause_set.py:1250-1349` → per-instance `unpause_instance_after_question_pause` (`:859`) + `clear_question_pause_marker` (`:757`) | **YES** — an already-released instance is skipped via `_RELEASED_OUTCOMES` (`daemon/services/question_pause_set.py:187`, checked at `:1303`) | **NEEDS-NEW** (not wired into terminate) — and **the supersession path does NOT call it at all**: the disposition is **CLEAR-ONLY** (`clear_question_pause_marker`, `daemon/services/question_pause_set.py:757`, wake-free) and the **wake-suppressed-mode parameter is DROPPED** (§4.4(b)). |
| **R9** | pending report injections (PENDING / DEFERRED) | `report_injections` (`daemon/repositories/report_injection/models.py:203-282`; `parent_instance_id` at `:282`; the unique `uq_report_injections_oblig_triple` is scoped to the open states) | `find_deferred_for_parent` — `daemon/repositories/report_injection/repository.py:978-1009`; `has_open_obligation_for_parent` — `:1011-1055` | **NO neutralise/delete function exists** — only `transition_deferred_to_pending` (`:1057-1089`) and the claim paths. **A CLAIM IS NOT A RELEASE.** | n/a | **NEEDS-NEW**: a release that moves the open obligation to a terminal state (so the recovery sweep stops re-delivering). |
| **R10** | the binding mapping (the routing row) | `instance_mappings` (`daemon/repositories/source/models.py:138-176`; UNIQUE `(source_id, external_user_id)` = `uq_instance_mappings_source_user` at `:142-146`) | `get_instance_mapping` — `daemon/repositories/source/repository.py:1282-1293` | **RE-POINT** (not a delete): `UPDATE instance_mappings SET agent_instance_id = :S WHERE source_id = :sid AND external_user_id = :euid` — the NEW `repoint_instance_mapping` of §2.2. **NOT** `create_instance_mapping` (the wholesale-mapping_metadata upsert, `daemon/repositories/source/repository.py:1221-1280`) and **NOT** `delete_instance_mapping` (`:1330-1342`). | **YES** | **NEEDS-NEW** (the method). The row's `mapping_id` and `created_at` are preserved (an in-place re-point), so the binding's identity is stable. |
| **R11** | mission epochs | `mission_records` (`daemon/repositories/mission_record/models.py:321` `anchor_instance_id`; the commission table in the same module) | by anchor | `supersede_open_epochs_for_anchor` — `daemon/repositories/mission_record/repository.py:889-922` (UPDATE … WHERE anchor=X AND status=OPEN → SUPERSEDED) | **YES** (the status guard makes a second run a no-op) | **NEEDS-NEW as a caller** — the function exists but its docstring scopes it to the job_continue lane (`:896`, `:903-906`). |
| **R12** | stored watches (the quarantined watch rows) | `stored_watches` (`daemon/repositories/job_queue/stored_watch_models.py:68-128`; `watcher_instance_id` FK instances at `:110`; status `armed\|released\|rehydrated` at `:63-65`, `:122`; index `idx_stored_watches_watcher_instance_id` at `:90-92`) | **NONE BY INSTANCE** — only `list_aged_armed` (`daemon/repositories/job_queue/stored_watch_repository.py:48-79`) and `get_by_original_work` (`:110-124`) | `transition_status` — `stored_watch_repository.py:81-108` (CAS `armed → to_status`, exactly-once) | **YES** (the CAS is exactly-once) | **NEEDS-NEW** (the per-instance list + the caller). **⚠ AND the GC RE-ARMS**: `reconcile_stored_watches` (`daemon/services/job_queue_service.py:1196-1232`) re-inserts a pure `mission_terminal` carrier row and THEN CASes `armed → rehydrated` (`:1200-1204`, `:1212-1216`) ⇒ **a superseded instance's watcher row can be revived into a fresh `job_watchers` row**. The release must therefore ALSO guard the carrier insert (or the GC's re-arm must exclude superseded watchers). |
| **R13** | deferred schedule deliveries + bookkeeping | the carrier in `source_configs.config` JSONB (`_defer_gen`/`_defer_message_id`/`_defer_count`/`_defer_since`; read `daemon/sources/adapters/scheduler.py:1572-1589`; atomic write `_apply_defer_state` `:1591-1651` → `apply_scheduler_defer_state`, `daemon/repositories/source/repository.py:541`); `schedule_executions.status='deferred'` (`daemon/repositories/source/models.py:234-246`, `ExecutionStatus.DEFERRED` `:48-55`); the pending delivery is a `message_queue` row + a `task` row with metadata `scheduler.deferred=True` (`daemon/sources/adapters/scheduler.py:1710-1733`) | the authoritative "a deferral is pending" indicator is the **generation marker inside the carrier** — explicitly NOT `_defer_count` ("it resets to 0 on the next DIRECT dispatch — so `deferred` + `deferred_count == 0` is the NORMAL post-delivery shape and must NOT be read as 'a deferral is pending' (the authoritative pending-delivery indicator is the generation marker, not this field)", `daemon/services/scheduling_service.py:235-243`); `schedule_executions.instance_id` is an index but **HISTORY-ONLY** | the carrier clear (`_clear_episode`, `daemon/sources/adapters/scheduler.py:2883`) + the pending message/task rows | **YES** at the guarded jsonb_set write (a second clear is a no-op) | **NEEDS-NEW** (no per-instance lister). **⚠ BUT the carrier clear alone does NOT stop the next fire** — see §4.6. |

> **C3 (belt-and-braces).** §4's release MUST clear the instance's `schedule_executions` rows (storage `schedule_executions`, `daemon/repositories/source/models.py:234-246`; `ExecutionStatus.DEFERRED` `:48-55`) **and** the schedule carrier's deferral bookkeeping (`_defer_gen`/`_defer_message_id`/`_defer_count`/`_defer_since` in `source_configs.config` JSONB, `daemon/sources/adapters/scheduler.py:1572-1589`). The fire/redrive path consults the fence (§3, rows B16/B24), but clearing is defence in depth: a fenced row's status stays TERMINATED so the reuse-mode `is_active` set (`scheduler.py:1528-1532`) treats it as REUSABLE ⇒ the mapping must be released (R10) and the reuse-resolution fenced (Phase 4).
| **R14** | the instance's own queue rows | `job_queue_items` (UPDATE `admission_state` → DONE, `terminal_reason`), `job_locks` (DELETE), `task` (DELETE), `instance_hierarchy` (DELETE WHERE parent_id = I) | the same statements | `daemon/services/instance_lifecycle.py:5757-5774`, `:5791-5794`, `:5817-5823` (skipped in evidence-preserving mode `:5814`), `:5831-5834`; COMMIT `:5851` | **YES** | **WIRED** (the terminate DB band) — but see §2.6: the band must be reached **without** the child cascade. |
| **R15** | scheduled tasks whose **wake target** is I — i.e. the arms **BOUND** to I by the **B1/C1 `instance_mappings` row** (`source_id=A.source_id, external_user_id=A.source_id → agent_instance_id`) | **the `instance_mappings` row** (`daemon/repositories/source/models.py:138-176`; `agent_instance_id` `:152`) — written by `daemon/tools/self_alarm.py:968-982` | the `instance_mappings` rows whose `agent_instance_id == I` (the reverse lookup is `get_instance_mapping_by_instance`, `daemon/repositories/source/repository.py:1295-1304` — it returns `.first()` and is **UNFILTERED**, so an instance can hold both a chat mapping and a self-alarm mapping under different unique keys) | `cancel_schedule` — `daemon/services/scheduling_service.py:1234-1282` (same as R5) | **YES** | **NEEDS-NEW**: the LIST (a per-instance reverse lookup that returns **ALL** rows, not `.first()`) plus a release wrapper that tolerates the already-cancelled ValueError. **⚠ `wake_target_instance_id` IS NOT A CONFIG KEY — it DOES NOT EXIST as one.** It is a **tool-RESPONSE** key only: `"wake_target_instance_id": wake_target` inside a `return {...}` (`daemon/tools/self_alarm.py:1286`, `:1437`) — a repo-wide grep finds it in exactly those two places and **nowhere in `source_configs.config`**. The earlier draft's "a JSONB filter on `config->>'wake_target_instance_id'`" was therefore a filter on a key that cannot exist ⇒ **the real binding to resolve is the B1/C1 `instance_mappings` row**, and the NEEDS-NEW list is that row's list. |
| **R16** | Ari-room working tags (instance-global) | instance-global working tags — stored on the **INSTANCE row's metadata** (`working_tags`), written by `daemon/repositories/room/service.py:500` (`instance_repo.set_metadata(instance_id, "working_tags", tags, session=s)`); there is NO per-room tag table, so the tags are instance-global, NOT room-scoped. The room-membership reader `list_member_rooms` **ALREADY EXISTS** (`daemon/repositories/room/repository.py:944-978`, `service.py:520-527`, added `b93726af4`, group-chat P5; ACTIVE-only default) — Phase 5's owned work is the **leave sweep + owner-safe variant + tags clear**, not the reader. | `list_member_rooms` (existing, ACTIVE-only default) for the membership list; `leave_room` (`RoomChatService.leave_room`, `daemon/repositories/room/service.py:401-416`) for the leave; tags clear via `release_room_presence` | **NEEDS-NEW — `release_room_presence(instance_id)`**: a NEW release function that (i) lists the instance's ACTIVE memberships and calls `leave_room` on each (`RoomChatService.leave_room`, `daemon/repositories/room/service.py:401-416` — the membership half of this release ALREADY EXISTS and is not owner-safe: it raises `RoomLeaveOwnerError`), and (ii) clears the instance-global `working_tags` key. `leave_room` ALONE cannot clear the tags — it only flips `chatroom_members.state` → `left`. **Owner-row semantics (C1/R3 amendments):** until the owner-safe variant lands, a superseded OWNER's **name** may still render (tags remain blanked either way). **C1 consequence:** after the membership release the instance leaves the room roster and the roster renders `working_tags` for live members only, so its stale tag set is invisible to the channel map; the residue is a stale `working_tags` field on the instance row — no misroute, no wake, no spend. | n/a | **NEEDS-NEW** — owned by §11 PHASE 5; **R3's working-tags element is OPEN until this function lands** — it is NOT silently unimplemented; `list_member_rooms` already exists, so the owned work is the leave sweep + owner-safe variant + tags clear, not the reader.

### 4.2 The release order — **CORRECTED: R5 → R13 → R2/R14** (the earlier order was BACKWARDS)

**⚠ THE ORDER IS NORMATIVE AND IT IS CORRECTED BY THIS PASS.** The earlier order (R2/R14 first, R5 last) left a window in which **a fire lands after the durable rows are deleted but before the disarm** — re-dirtying the carrier and re-creating a delivery for a fenced target. **The corrected order (architect §3.3, §3.4):**

1. **R5 — DISARM FIRST** (the arms whose C1 binding maps to P — B1 — NEVER the creator key: `enabled=False`, `status='cancelled'`). **No new fire can create a new deferral after this step.** R5 is also the load-bearing stopper for a schedule (§4.6).
2. **R13 — CLEAR THE CARRIER** (the `_defer_gen`/`_defer_message_id`/`_defer_count`/`_defer_since` bookkeeping in `source_configs.config` JSONB) **and terminalize the `schedule_executions` rows** with `instance_id = P` and `status ∈ {deferred, triggered, dispatched}` (`daemon/repositories/source/models.py:234-246`; the deferred lane does populate `instance_id` — `daemon/sources/adapters/scheduler.py:2605` — so the sweep CAN key on it).
3. **R2 + R14 — DELETE the stale durable delivery rows** (`message_queue` + `task` — the queued work and the instance's own queue rows). **Only now**, because the carrier is already clean, so the delete cannot leave a half-delivered delivery behind. **⇒ ON THE `/new` PATH the `message_queue` half of R2 is a NO-OP** — the machine-origin rows were already deleted by the P-scoped teardown at S5b (§2.6); **R2's `message_queue` release is the release for the OTHER entry surfaces** (the explicit retire act, §12.9; the reconcile's re-run for a row that lands after the teardown) — the two steps do NOT both claim the same delete on one path. The `task` half (R14) is live on every path.
4. **R3** (the bus DOWN side) and **R8** (the question packs) — **CLEAR-ONLY, never RELEASE** (§4.4(b), §9.4).
5. **R1** (job watches), **R12** (stored watches), **R9** (report injections) — the things that would wake I from outside.
6. **R7** (room membership) and **R11** (mission epochs) — the record-side cleanup.
7. **R10 (the re-point) already happened, in the S5c CAS step — it is NOT part of the release phase**; on the reconcile path the re-point is step 2b (the idempotent CAS re-point from the record, §9.1), also not the release phase.

**⇒ The order is stated ONCE, here.** Steps 1–3 are the **schedule-side** order (disarm → carrier → durable rows); steps 4–7 are the **rest** and carry no ordering constraint against each other. **The reconcile re-runs the whole list in the SAME order** (§9.1's four-step job) — an idempotent re-run in the same order is what makes a partial release safe to repeat.

### 4.3 D7 — released watches and schedules are DROPPED, not inherited

**The rule:** a released watch is **deleted**; a released schedule is **cancelled** (`enabled=False`, `status='cancelled'`). **Nothing is transferred to the successor.** The successor starts with no inherited arms, no inherited watches, and no inherited schedules. The successor's only knowledge of the predecessor is the §2.8 opening-context line (which names the predecessor and what was dropped/detached).

**THE SCHEDULE-RELEASE DISPOSITION IS CANCEL — stated ONCE here (front-door ruling, iteration 002; decisions.md D-14 is SUPERSEDED).** A released schedule is **cancelled**: `cancel_schedule` → `enabled=False` + `status='cancelled'` (`daemon/services/scheduling_service.py:1234-1282`; the repo write `daemon/repositories/source/repository.py:804-861`). **NO `released` state is introduced** (neither on the schedule row nor on the execution receipt). The four consequences, stated here and nowhere else: **(1) `is_armed(cancelled) = false`** — `is_armed` already excludes `{cancelled, stopped}` (`daemon/services/scheduling_service.py:690`) ⇒ a cancelled arm already reads UNARMED ⇒ **zero new semantics, zero new pins**; **(2) R5 is IDEMPOTENT** — a second cancel raises `ValueError("Schedule already cancelled")` (`:1256-1257`) and the release wrapper MUST treat that exact ValueError as SUCCESS ⇒ cancel twice = a no-op; **(3) NOT re-armable** — a cancelled row is terminal for the schedule plane; a successor creates a NEW arm (a new `source_configs` row) and never revives the cancelled row (D7: nothing is inherited); **(4) the `SourceStatus` / REST mirror is UNCHANGED** — `SourceStatus.CANCELLED` (`daemon/repositories/source/models.py:20-37`) and the lowercase Pydantic/REST member `cancelled` (`daemon/models/source.py:20`) already exist ⇒ **no new enum member, no mirror edit, no `is_valid()` change** ⇒ **Open 37 closes as "no new status"**. **The reason and the handle list live in the SUPERSESSION RECORD** (`instance_supersessions.released_handles` + the ledger act row's `after_snapshot`, §4.5) — that is where "nothing is silently lost" is satisfied; `cancel_source_config` writes no reason (`daemon/repositories/source/repository.py:804-861`) and `task_schedule_cancel` has no reason parameter (`daemon/tools/scheduling.py:113-117`).

**THE D7 EXCEPTION (S2 — ratified):** D7 governs **watches and schedules** — artefacts that would re-create an event flood on an instance with no context for them; those are **dropped, not inherited**. A **queued chat message is a user DELIVERY, not an event subscription**, so it is the **one** exception: P's pre-supersession queued CHAT rows are **FORWARDED / TRANSLATED to S** (P-17(B)), not dropped. D8 (dispatched work not killed) is orthogonal — this forwards delivery, not execution. **Machine-origin queued rows keep the drop disposition** (§4.4(d)).

**The standing-duty class that would be silently lost — REPORTED, not inherited:**

> **The one-shot-with-chain arm.** A schedule row that stores `recurrence="once"` but re-arms itself through the `chain` block (the chain is the only self-rescheduling marker for a one-shot: the chain marker is read at `daemon/sources/adapters/scheduler.py:808-813` **on `fc11e0aec`** (`:801-806` at base `8990fffde`) — **the anchor the earlier draft cited (`:538-545`) is a COMMENT BLOCK plus `self._chain_config = None`, not the detection**; the EFFECTIVE recurrence is derived read-side at `daemon/services/scheduling_service.py:977-982`; the re-arm path is `_handle_consumed_one_time` `daemon/sources/adapters/scheduler.py:1081-1141` → `_rearm_chain_row` `:1143-1269`, which rewrites the config and re-enables the row at `:1221-1228`). **⚠ THE CADENCE IS WEEKLY, NOT HOURLY — verified in code:** the chain marker is `CHAIN_MODE = "weekly-random"` (`daemon/repositories/source/maintenance_seed.py:147`) and the derived label is `DERIVED_CHAIN_RECURRENCE = "weekly (windowed)"` (`daemon/services/scheduling_service.py:584`, whose comment says the derived label exists because "a chain row STORES `recurrence="once"` … so echoing the stored value told the operator 'once' about a self-rescheduling **weekly** task"). Any classifier that infers "recurring" from the `recurrence` field would classify it as a plain one-shot — and a plain one-shot does NOT re-arm (`_is_one_time_executed = True`, `daemon/sources/adapters/scheduler.py:1133`) — so the inference would be **wrong in both directions** and would drop a live standing duty.

**The mitigation is the predicate, not inheritance:** the standing-duty test is **"any ARMED arm bound to the instance"** (§5), never "any recurring arm". An armed arm ⇒ the instance is standing-duty ⇒ the whole `/new` skips the tombstone, the release AND the terminate (§2.7) ⇒ nothing is dropped.

**The residual case that must be loud, not silent:** an arm whose creator is I but whose **binding row is gone** (so "armed AND bound" cannot be established). The release MUST NOT drop it. It is recorded as `not released — classification unknown` in the receipt (§4.5) and surfaced as a counter. **B1 residual — creator≠bound:** an arm whose creator key is P but whose C1 binding now names a DIFFERENT live instance Q (the `_reuse_alarm` re-bind, `daemon/tools/self_alarm.py:1322`, `:1376-1385`) MUST NOT be cancelled — R5's TOCTOU re-resolve (§4.1) SKIPs it and records `not_released_rebound_to_other` in the receipt + a counter; cancelling it would silently kill Q's standing duty (the B1 over-reach). **Never silently dropped.**

### 4.4 The two wake-shaped releases — SUPPRESSED, and the park tombstone is CLEAR-ONLY

**(a) The dependency-bus UP side FIRES.** `fire_for_terminated_target` (`daemon/services/dependency_bus.py:1709+`, wired at `daemon/services/instance_lifecycle.py:396-399`) fires the watchers whose child is the terminated instance and then **enqueues a FollowUp onto the waiting parent** (`daemon/services/instance_lifecycle.py:372-379`). Under supersession this must be **SUPPRESSED**, for two reasons: (i) the leader's brief requires it; (ii) it is semantically false — the supersession is a **routing** event, not a mission-terminal event (I's children keep running per D8, so "I terminated" is a lie). The DOWN side (`cancel_for_target`) is NOT suppressed — it is exactly right: I's own watches on its children are cancelled so no child can deliver into I.

**(c) The park tombstone on the superseded instance's own row.** A superseded instance can carry a STALE park tombstone (`instances.metadata["question_paused"]`, `daemon/services/question_pause_set.py:618-665`, key const `:125`, release predicate `is_deliberate_pause_override` `:697-699`). No code clears it at terminate or at `/new`. **⇒ THE DISPOSITION IS CLEAR-ONLY: the tombstone is CLEARED via `clear_question_pause_marker` (`daemon/services/question_pause_set.py:757`, wake-free) and NEVER RELEASED.** (The release path `release_question_paused_set` → `unpause_instance_after_question_pause` **ENQUEUES A WAKE** — see (b) — so releasing a superseded instance would start the very turn the fence forbids.) Clearing is idempotent (an already-cleared marker is a no-op). **⇒ The doc-04 "must §1 say" question is settled in favour of CLEAR-ONLY.**

**(b) `release_question_paused_set` ENQUEUES A WAKE.** `unpause_instance_after_question_pause` (`daemon/services/question_pause_set.py:859`) flips the status and then **wakes** the released instance: a `waiting_children` target goes through `resume_processing_job(silent=True)` whose WC branch enqueues a REAL wake turn; a target with a PAUSED turn is routed through `resume_processing_job`; a target with no live turn gets a SILENT checkpoint resume (`:879-889`). **A release can therefore wake the very instance it is releasing.** ⇒ **THE SUPERSESSION PATH MUST NOT CALL IT AT ALL — it CLEARS the marker via the wake-free `clear_question_pause_marker` (`:757`) instead.**

**⚠ R8 IS CLEAR-ONLY, AND THE WAKE-SUPPRESSED-MODE PARAMETER IS DROPPED.** The earlier draft carried a "wake-suppressed mode" parameter on R8 (`release_question_paused_set`) — **that parameter is DROPPED**: (i) it would change a **shared** function's behaviour for every other caller, and (ii) the reconcile's rule (§9.4) is **CLEAR, never RELEASE** — so the parameter has no caller left. **⇒ Clear-only, everywhere, one rule** (architect §8.2 item 4). **R8's row in §4.1 is amended accordingly.**

**(d) THE MACHINE-SOURCED TERMINAL DISPOSITION — DROP THE ROW, NO COMPENSATION.** When a **machine-sourced** trigger (a schedule fire, a job-event delivery, a watchdog notice, a report injection) meets a fenced target, the disposition is: **DROP the durable row, DO NOT compensate, log + count.** **No compensation** — the target is fenced for good, so re-inserting the row would re-attempt the delivery on every sweep and would re-open an unbounded refuse/compensate loop. **This is the disposition at §3 row B30 (the mission-QA lane: DELETE the row), at §3 row B29 (the creator-watch arming site: no new watch row), and at §3.4's CAS-claim lane (drop the `job_watchers` row, skip the compensation UPSERT).** **The CHAT path is the opposite and stays opposite: it TRANSLATES (§2.10(b)) — it never drops a user message.**

### 4.5 The receipt — nothing is silently lost

Every release attempt writes **one receipt entry per handle** into the supersession record's `after_snapshot` (JSONB, `daemon/repositories/instance_ops/models.py:71-73`), and the tombstone is settled `pending → committed` only after the whole list has run. The receipt entry shape:

```
{ "handle": "R5", "storage": "source_configs", "list_fn": "…",
  "release_fn": "…", "count": <n>, "status": "released|already_absent|not_released_classification_unknown|not_released_rebound_to_other|failed",
  "at": "<iso>" }
```

A `failed` entry leaves the tombstone at `outcome='pending'` so the reconcile (§2.5) retries it — the same "pending = unknown outcome" honesty the house already uses for a mid-act failure (`daemon/tools/instance_ops.py:1543-1549`: "the row is deliberately LEFT at `pending` — an unexpected mid-act failure has an UNKNOWN outcome"). **A `not_released_rebound_to_other` entry (the B1 TOCTOU re-resolve skip, §4.1 R5) is a DECIDED non-release, not a failure: it increments the counter `supersede_not_released_rebound_to_other` — the record-token naming pattern of `supersede_skipped_standing_duty` (§6.2 M4's name layering) — and does NOT leave the tombstone pending.**

### 4.6 The deferral marker-miss branch — the doc anchors are WRONG; use these

`daemon/services/instance_messaging.py:2582-2589` is **NOT** the deferral branch (it is compaction-escalation code, `:2583-2601`).

The real branch is `daemon/sources/adapters/scheduler.py:2574-2596`: on a marker-miss the fire enqueues under the **CURRENT** generation key (`key_gen = gen`, `bump_gen = False`, `reset_count = False`) ⇒ a **DEDUP HIT returns the KEPT `message_id`** ⇒ **NO loss, NO duplicate**. The comment at `:2583-2589` states it.

**Consequence: clearing the deferred marker does NOT stop the next fire.** Only **DISARM** or **RE-POINT** stops it. The 24h age cap `_handle_age_cap_breach` (`daemon/sources/adapters/scheduler.py:2152-2323`) terminates the **DEFERRAL EPISODE** (the carrier), never the schedule; the RETAIN branch (`:2165-2169`, `:2238-2241`) makes a leaky carrier persistent.

**Therefore R13 is NOT a stopper — R5 (the disarm) is.** R13 is bookkeeping hygiene; the load-bearing release for a schedule is the disarm.

### 4.7 D8 — dispatched work is NOT killed

**The rule:** missions and children that I dispatched are **separate roots**. They **finish**, and their results **stay recorded**. They simply **cannot wake I**.

**How the code guarantees it — and the one place it does not:**

- The children are separate instance rows; their lineage survives because `instances.parent_id` is permanent (only the transient `instance_hierarchy` rows are deleted by the teardown band, `daemon/services/instance_lifecycle.py:5831-5834`).
- The children's completion reports are recorded in `report_injections` (R9) and `mission_commissions`; the release neutralises the **open obligation** (so the recovery sweep stops re-delivering) but does not delete the record.
- **⚠ THE VIOLATION TO REPORT:** `terminate_instance` **cascades to children** — "2. Cascades to children - terminates all child instances first" (`daemon/services/instance_lifecycle.py:2697`; the lineage snapshot at `:2773-2783`). **If the supersession path called `terminate_instance` on I, D8 would be FALSE** — the dispatched children would be terminated. §2.6 therefore mandates a **P-scoped teardown** that skips the child cascade. This is a hard requirement, not a preference.
- The dependency-bus UP side is suppressed (§4.4) — the parent of I is not woken by a supersession.

---

## 5. The standing-duty classifier

### 5.1 The rule AS IT WORKS ON THE REAL ROW

**The predicate (the only one) — `is_armed` ALONE IS NOT THE TEST:**

```
STANDING_DUTY(I)  ⇔  ∃ an arm A such that:
      A is a schedule row (source_configs) AND
      A is ARMED  ⇔  is_armed(A.enabled, A.status)  AND
      A is LIVE   ⇔  LIVE(A)                        # the liveness conjunct — NOT implied by is_armed
      A is BOUND to I
```

**⚠ `is_armed` IS NOT "WILL FIRE AGAIN" — the `LIVE(A)` CONJUNCT IS REQUIRED.** `is_armed(enabled, status)` is `bool(enabled) and status not in {"cancelled", "stopped"}` (`daemon/services/scheduling_service.py:680-690`) — it does **not** look at `run_at`, at the chain, at the cron, or at the error status. **Three false positives follow, and each would wrongly SKIP a legitimate `/new`:** (d) a **fired-but-unconsumed** row, (e) a **wedged** row whose next run is in the past (the lateness cap skips it — `daemon/sources/adapters/scheduler.py:949-993`), and (g) an **ERRORED** row (`status='error'` ∉ `{cancelled, stopped}` ⇒ `is_armed` is True, but the adapter is dead). **⇒ The predicate carries the LIVE(A) conjunct, and the liveness signal is a PROXY, not a fact:**

```
LIVE(A) ⇔ A.status ∈ {'running','starting'}          # 'error' is NOT live (case g)
         AND ( A has a chain block                   # self-rescheduling ⇒ fires again
               OR A.config['schedule']               # cron ⇒ fires again
               OR A.config['run_at'] > now           # a future one-shot
               OR A.config['interval_seconds'] )     # interval ⇒ fires again
         AND NOT past-the-lateness-cap               # a wedged one-shot is dead
```

**The lateness cap needs NO new column:** `run_at <= now` ⇒ `cap = SchedulingConfig().one_shot_max_lateness_seconds` (`daemon/sources/adapters/scheduler.py:1348-1380`, the cap read at `:1354`; the field `daemon/config.py:4032-4037`, env `ENSEMBLE_SCHEDULING_ONE_SHOT_MAX_LATENESS_SECONDS`). **`cap is None` means UNLIMITED and the arm still fires** (`:1350-1351`, `:1362-1380`) ⇒ `LIVE = cap is None OR (now - run_at) <= cap`. **The liveness label is `liveness=proxy`** — matching the plan's `cadence=proxy` discipline (§5.6): it is a DERIVED signal, not a stored fact. **⇒ DO NOT read `recurrence`** — it cannot express a self-re-arming one-shot (§5.6).

**ARMED is DERIVED, never a column.** `daemon/repositories/source/models.py:99-119` has NO `armed` column, NO `recurrence` column, NO `chain` column, NO `creator_instance_id` column — `recurrence`, `chain`, `creator_instance_id`, `run_at`, `schedule`, `interval_seconds`, `timezone`, `local_time`, `agent`, `project_id`, `instance_mode`, `condition` and the `_defer_*` carrier are ALL `config` JSONB keys. `armed` is computed read-side:

```python
def is_armed(enabled: Any, status: Any) -> bool:                      # daemon/services/scheduling_service.py:680-690
    return bool(enabled) and getattr(status, "value", status) not in {"cancelled", "stopped"}
```

The status is compared BY VALUE, never by `str(status)` (a `SourceStatus` member stringifies to `"SourceStatus.cancelled"` — the MA-5 fix documented at `:683-688`). `row_next_run` (`:693-710`) gates the next fire on it, and the listing echoes `armed=is_armed(...)` (`daemon/services/scheduling_service.py:1024`).

### 5.2 The THREE binding carriers — the architect's B1/B2/B3 = this plan's C1/C2/C3

**⚠ SERIES MAPPING (the two `B` series collide).** The architect labels its three carriers **B1/B2/B3**; this plan labels its fence rows **B1–B41** (§3.3). **In this section the carriers are `C1/C2/C3`, and the architect's labels are given in brackets.** Never cross-read the two `B` series.

| Carrier | Where the binding is written | How to resolve I's arms from it | In the predicate? | Gap |
|---|---|---|---|---|
| **C1 — the reuse-mode mapping row** (architect **B1**) | `daemon/tools/self_alarm.py:968-982`: `create_instance_mapping(source_id=<schedule_id>, external_user_id=<schedule_id>, agent_instance_id=<caller>, metadata={"source":"self_alarm","bound_to_caller":True,"caller_instance_id":<caller>})` — the self-alarm row is **exactly** the key shape `(source_id=A.source_id, external_user_id=A.source_id)` that the reuse-mode resolution reads (`daemon/sources/adapters/scheduler.py:1503-1506` at base `8990fffde` → `:1524-1527` on `fc11e0aec`; the active set `:1528-1532` → `:1549-1553`) | the `instance_mappings` rows whose `mapping_metadata['bound_to_caller']` is truthy and whose `mapping_metadata['caller_instance_id'] == I` — **the `bound_to_caller`/`caller_instance_id` flags are metadata SUB-FLAGS of this row, not a separate carrier** | **YES — the ONLY carrier** | **NEEDS-NEW list** — `get_instance_mapping_by_instance` (`daemon/repositories/source/repository.py:1295-1304`) returns only the FIRST row and is unfiltered; an instance with BOTH a chat mapping and a self-alarm mapping is ambiguous under that call. |
| **C2 — the creator key** (architect **B2**) | `daemon/services/scheduling_service.py:1179-1180`: `config_json["creator_instance_id"] = caller_instance_id` (suppressed for the REST sentinel, `:1177-1178`); REST preserves an existing creator key on update (`daemon/routers/schedules.py:577-586`) | the `source_configs` rows whose `config->>'creator_instance_id' == I` | **NO — it is a NOTIFY carrier, not a fire carrier** (the creator is woken by the fire's terminal event, `daemon/services/schedule_fire_notify.py:142-160`) ⇒ **a wake-carrier whose creator/notify key is CLEARED — but NEVER the schedule-RELEASE key** (B1 ruling: R5's LIST is keyed on the C1 binding carrier, never on this creator key; a creator≠bound arm is NOT cancelled) | **NEEDS-NEW list** (for CLEARING the notify key only) — `list_source_configs` (`daemon/repositories/source/repository.py:722-748`) has no JSONB filter; `list_schedules` (`daemon/services/scheduling_service.py:1311-1343`) filters project/status/caller_agent_id only. |
| **C3 — the per-fire armed watch** (architect **B3**) | a `job_watchers` row minted **on the creator** at every fire (`daemon/services/schedule_fire_watch.py:277-280`) — **it re-arms on a TERMINATED creator (no status gate)** | the `job_watchers` rows whose `instance_id == I` | **NO — a wake-carrier to RELEASE** | **The re-arming is unbounded** ⇒ the **E13 arming-site fence** (§3 row B29) stops it at the source: a superseded creator gets **no new watch row**. |

**The agent-facing schedule listing does NOT expose ownership.** The listing returns source_id/label/status/recurrence/local_time/timezone/next_run_at_*/agent/project_id/last_run_at/last_execution_status/window — **no owner instance, no bound instance, no `bound_to_caller`** (`daemon/tools/scheduling.py:206`; the full doc `:353-379`), because it filters by AGENT. Arm ownership is therefore unreadable from the tool surface and must be read from C1/C2/C3.

### 5.3 The classification is ADVISORY-ONLY

**The classification NEVER drives a destructive decision.** It drives exactly two things:

1. the **skip branch** of `/new` (§2.7) — and the skip is the CONSERVATIVE direction (do less);
2. the **cost view** (§5.5) — an advisory label for the operator.

The destructive direction (dropping an arm) is governed by the predicate `∃ an ARMED arm bound to I` **only** — and when that predicate cannot be evaluated (a missing list, a DB error, an unresolvable binding), the correct behaviour is **NOT to drop**. The release records `not_released_classification_unknown` (§4.3).

### 5.4 The five-class read surface

| Class | Definition (the predicate) | Where the fact lives | How a second actor reads it |
|---|---|---|---|
| **current** | the binding's CURRENT instance: `instance_mappings.agent_instance_id` for `(source_id, external_user_id)` | `daemon/repositories/source/models.py:138-176` (the row; `:152` is the column) | `SQLModelSourceRepository.get_instance_mapping(source_id, external_user_id)` — `daemon/repositories/source/repository.py:1282-1293` (an exact unique-key read). **CAUTION:** the mapper's read is **STATUS-BLIND** (`daemon/sources/mapper.py:248-294` — existence only; the status-blind return at `:477`), so a terminated instance keeps resolving as the delivery target. |
| **superseded** | ∃ a row in the **dedicated `instance_supersessions` table** with `predecessor_instance_id = I` — **ROW EXISTENCE, any status** (`pending` / `committed` / `error`); `refused` is **not** a state-machine status | `daemon/repositories/supersession/` (NEW — §8.5); the ledger's act row is its act-side mirror | **NEW read**: the §8.5 indexed read (`WHERE predecessor_instance_id = :iid ORDER BY created_at DESC LIMIT 1`). **The fence reads the SAME row** — one predicate, one read. |
| **standing-duty** | `∃` an ARMED arm bound to I (§5.1, §5.2) | derived from `source_configs` + `instance_mappings` | **NEW list functions** (C1 + C2 above). Both are currently missing; the classifier cannot be evaluated without them. |
| **legacy zombie** | a chat-origin instance that is **not current**, **not standing-duty**, and **not superseded** | derived | a composition of the three reads above. |
| **husk** | `status == idle ∧ version == 1 ∧ ¬∃message ∧ ¬∃task` | `never_dispatched_state_expr()` — `daemon/repositories/instance/repository.py:184-204` (single-homed; the callers are `instance/repository.py:1076-1117` and `ChildReportsService._ghost_child_filter` at `daemon/services/child_reports.py:3999-4032`) | the husk lane's SQL is EXACTLY that expression plus an age bound plus the actionable-intent filter — `daemon/services/husk_recovery.py:688-723` (`:691-695`: "The lane's SQL is EXACTLY `never_dispatched_state_expr()` … NOTHING ELSE"). |

### 5.5 Precedence — standing-duty vs current, and husk vs standing-duty

**standing-duty and current are ORTHOGONAL — carry BOTH booleans; neither wins globally.**

| | current | not current |
|---|---|---|
| **standing-duty** | "the current session that also holds an armed arm" — the `/new` **skip branch** applies (P is armed ⇒ no tombstone, no release, no terminate; the binding still moves to S) | "a DETACHED standing duty" — the successor's opening-context line names it (§2.8); it keeps running and firing |
| **not standing-duty** | "the current session" — the normal `/new` case (the tombstone + re-point + release) | "a legacy zombie" — a cleanup census target |

- **For the COST view** (what is burning money for nobody?) → **standing-duty wins**: an armed arm is a live obligation even if the chat binding moved on.
- **For the ROUTING semantics** (where does the next chat message go?) → **current wins**: the binding row is the only routing authority (`daemon/sources/registry.py:1254`; `daemon/sources/mapper.py:296-323`).

**husk vs standing-duty — the edge, and the ruling.** A REUSE-mode bound instance with an armed arm and **zero delivered fires** satisfies BOTH classes: it is idle ∧ version=1 ∧ no messages ∧ no tasks (the husk expression) AND it holds an armed, bound arm (the standing-duty predicate).

**Ruling: standing-duty wins.** The instance is doing a job; a husk is a dead row.

**D-2 correction (doc 04) — the `dispatch_intent` stamp does NOT separate a chat instance from a husk.** Doc 03's premise (§Q1.y.4) that "a chat-created instance has no `dispatch_intent` stamp" appears WRONG: the registry mints an intent for EVERY inbound (`daemon/sources/registry.py:1308-1316`, `dispatch_intent=_mint_intent` at `:1328`), and the constructor (`daemon/services/dispatch_intent.py:114-159`) returns `kind="inbound-message"` for an ordinary inbound — only `force_new and command == "/new"` yields `"none-by-design"`. The husk detector's Gate 0 (`daemon/tools/instance_read.py:1739-1769`) returns `by_design="none"` for an actionable kind (`:1763-1764`) and the exclusion at `:1834-1835` is `if by_design != "none":` ⇒ **a never-dispatched CHAT instance is NOT excluded from the husk list today; only `/new` instances (`none-by-design`) are.** Consequence: the "dispatch_intent stamp separates a chat instance from a husk" separator DOES NOT EXIST. The only separator left is **`instance_mappings` presence** — a chat-created instance that was never dispatched has a binding row; a husk has none (or has a stale one). The §5 read surface's `husk` class and the husk lane's candidate SQL must be re-grounded on `instance_mappings` presence, not on the dispatch-intent stamp. Doc 02 owns the final adjudication of D-2; until it lands, this plan treats `instance_mappings` presence as the separator and keeps the dispatch-intent stamp out of the classifier.

**And the code shows why this ruling is load-bearing (a real hazard, not a hypothetical):** the husk lane's actionable-intent filter INCLUDES `"schedule-fire"` — `ACTIONABLE_INTENTS = {"inbound-message", "schedule-fire", "spawn-brief"}` (`daemon/services/husk_recovery.py:189`) — and the lane's candidate SQL has **NO standing-duty exclusion** (`:688-723`). So an armed, schedule-bound instance that has not yet delivered a fire is a **husk candidate today**, and the lane's "redispatch" act re-drives the schedule's durable prompt (`daemon/services/husk_recovery.py:1586-1599`). That is a live false-positive risk for exactly the class standing-duty is meant to protect.

**Therefore the plan requires an ADD-AN-EXCLUSION on the husk lane: exclude instances that hold an armed, bound arm** — added to the husk candidate SQL (`daemon/services/husk_recovery.py:707-717`) as an **additional** term, exactly as §3.5 negative control C requires (additive, never a substitution). The shared expression `never_dispatched_state_expr()` itself stays untouched (it is single-homed by design, `daemon/repositories/instance/repository.py:184-198`), so the exclusion is composed at the husk-lane call site — the same composition discipline the ghost-child filter already uses (`daemon/services/child_reports.py:4030-4032`).

### 5.5.1 U6 — project deletion liveness set (Emperor-facing decision)

`daemon/repositories/project/repository.py:1429-1436` defines a hand-written liveness set `non_terminal_statuses = {RUNNING, PAUSED, QUEUED, WAITING_CHILDREN}` that **omits `idle` and `waiting`**. A superseded (TERMINATED) row is therefore **not** in the set ⇒ it does NOT block project deletion — a superseded instance is treated as deletable. Whether that is wanted is a designer residual (doc 04 U6). **Recommendation:** keep the current behaviour (a superseded instance is a terminalised row and should not block project deletion), but make it an explicit, documented rule rather than an emergent property of an omitted member. If the Emperor wants superseded rows to block deletion (e.g. to force the reconcile to settle first), add `TERMINATED`... no — superseded is not a status; instead gate project deletion on the absence of `pending` `instance_ops_audit` rows for instances in that project. **OPEN until the Emperor decides;** the code change is one line either way.

### 5.6.1 The cadence derivation — honest labelling

**A rolling one-shot has NO persisted cadence.** The `recurrence` field is NOT a cadence: a chain row stores `recurrence="once"` and the EFFECTIVE recurrence is derived read-side (`daemon/services/scheduling_service.py:977-982`), and the Emperor's **weekly** disk watch is exactly that shape (a `recurrence="once"` row that re-arms itself through the `chain` block — the chain marker is `CHAIN_MODE = "weekly-random"`, `daemon/repositories/source/maintenance_seed.py:147`, and the derived label is `DERIVED_CHAIN_RECURRENCE = "weekly (windowed)"`, `daemon/services/scheduling_service.py:584`; the chain detection is `daemon/sources/adapters/scheduler.py:808-813` on `fc11e0aec`, `:801-806` at base `8990fffde`). **⇒ The cadence is WEEKLY, not hourly — corrected and verified in code.**

**Therefore:**

1. **`recurrence` MUST NEVER be used to infer "recurring".** It would misclassify the **weekly** disk watch as a plain one-shot — and the misclassification is not cosmetic: a plain one-shot does NOT re-arm (`_is_one_time_executed = True`, `daemon/sources/adapters/scheduler.py:1133`; the completion callback disables the row at `daemon/sources/registry.py:608-620`), whereas a chain row DOES re-arm (`_handle_consumed_one_time` `:1081-1141` → `_rearm_chain_row` `:1143-1269`). Recurrence is used only for the **re-arm** decision, never for the **standing-duty** decision.
2. **The cadence is DERIVED FROM THE FIRE HISTORY, and must be labelled a PROXY.** The history lives in the `schedule_executions` rows (`daemon/repositories/source/models.py:234-246`); the derived cadence is an observation over those rows (e.g. the median gap between consecutive executions, over a bounded window), **not** a persisted fact and **not** a promise.
3. **The label must say PROXY.** Any surface that shows a cadence for a standing-duty instance must label it `cadence=proxy` (or equivalent) so an operator never reads a derived observation as a configured schedule. The house has the same discipline for derived state: `armed` is derived and is echoed as derived (`daemon/services/scheduling_service.py:1024`), and the `row_next_run` docstring calls out the armed gate explicitly (`:693-710`).

---


### 5.6.2 Scope and eligibility (D2, D3)

**Scope = chat-created instances ONLY** — those with a chat binding. API-created, scheduler-only, internal and other agents' instances are UNCHANGED by this design; the fence, the release, and the supersession act do not touch them.

**The eligibility predicate is the BINDING MAPPING**, not the `instance_ops` protected-target predicate. Eligibility ⇔ an `instance_mappings` row exists for the binding key `(source_id, external_user_id)` (the key the adapter uses to route an incoming chat message; `daemon/sources/registry.py:1254`; `daemon/repositories/source/models.py:138-176`). The `instance_ops` protected-target predicate (`daemon/tools/instance_ops.py:357-394` → `daemon/tools/instance.py:3485-3516`) reads `agent_id` / `parent_id` / `metadata.source_type` / `metadata['instance_ops.protect']` — NOT `original_source`, NOT the binding. It is **too broad** (orphan rows with `source_type=discord` but no `original_source` and no `dispatch_intent` PASS) and **too narrow** (`parent_id`-based ⇒ chat-created CHILDREN are unprotected; and it has NO binding dimension at all). So the plan keys on the binding mapping, which is D3's requirement too.

The legacy-zombie class for the census is a SEPARATE advisory classification: chat-origin via `original_source` + no armed schedule + no binding row (§5.4).

## 6. Observability

**R2 (reconciliation) — RESOLVED: vocabularies imported by reference.** §6's `SUPERSEDE_HANDLE_KINDS` (16 values) and `SUPERSEDE_REFUSAL_SURFACES` (14 values — B7: the count is the enumerated length) are **imported from §4's release handles and §3's fence surfaces** by reference — §6 declares the ceiling; §4 (release set) and §3 (fence surfaces) own the normative lists. §6.2.1 names the cross-section dependency for each vocabulary.

### 6.1 Two registries, two jobs — the split is real and is not a choice

The house has **two independent registries** and they are not interchangeable.

**(a) EVENT REGISTRY — typed *event kinds*, not counters.** `daemon/services/event_registry/catalog.py`:
- `KindSpec` is a frozen dataclass with `kind_id`, `klass`, `service_tag`, `description`, `posture`, `consumers`, `module_info`, `metadata` (`catalog.py:65-83`).
- `CATALOG: tuple[KindSpec, ...]` (`catalog.py:134`), worked example `instance_terminalized` (`catalog.py:137`).
- `validate_catalog` (`catalog.py:399-420`) enforces posture, required fields, a non-empty description, and the honesty of `metadata.lag.measurable`; `assert_catalog()` runs **at module bottom** (`catalog.py:533`) ⇒ a malformed spec raises AT IMPORT — the catalog is self-policing.
- `KIND_INDEX` is derived (`catalog.py:432`).
- Emission **refuses an unregistered kind and COUNTS the refusal**: `daemon/services/event_registry/emit.py:121-130` — `record_refused_unknown_kind_total` (`:125`), `record_refused_deferred_kind_total` (`:129`); the counter dict is `emit.py:57-65`.
- **The event registry registers ZERO metric families** (`emit.py:11-17`). Publishing `ensemble_event_registry_*` requires the P6 ceremony; it is NEVER a side effect.

**(b) METRICS FAMILY — counters, registered through ONE helper.** `daemon/services/metrics_query/wiring/registry.py:74-150` `register_family_metric(...)` is the ONLY registration path. Its signature makes AM-2 and AM-3 structural: `source_idiom` (`:86`), `durability` (`:87`), `cardinality_weight` (`:88`) have **no defaults**; `label_keys` (`:82`) with a missing `allowed_values` entry raises `ValueError` (`:102-104`); an `allowed_values` entry for an undeclared key also raises (`:109-114`); `chart_role` is derived (`:116`); then `cm.register_counter` / `register_gauge` / `register_histogram` (`:117` / `:129` / `:141`).
**The module's import IS the registration** — `daemon/services/metrics_query/wiring/__init__.py:26-33` (the docstring) and `:60-72` (`register_w1_adapters()…register_w6_adapters()` called at import). **No door edit is needed** to add a family.

**⇒ §6's rule.** Anything that is a *count of occurrences* goes in **(b)**. Anything that is a *typed, queryable event with a posture and a consumer* goes in **(a)**. A supersession is BOTH: it is a countable act (b) and it is a typed state transition with a consumer (the fence, the reconcile). This plan registers it in **both**, in **separate registries**, with **no shared identifier**: the event's `kind_id` and the metric's `name` are independent strings, correlated only by the audit row.

### 6.2 The counters — names, registration path, tables, label vocabularies

**Family id: `F26`** (the next free id; `REGISTERED_FAMILIES` currently holds **20 members** — B-non-blocking-2 corrected from "22" — `F0.3, F1, F3, F4, F5, F6, F7, F8, F9, F10, F11, F12, F13, F17, F18, F21, F23, decision_overlay, F24, F25` — `adjudication.py:128-152`). **Unacknowledged PIN MOVES the registry additions must carry (B-non-blocking-2, stated now):** `tests/unit/services/event_registry/test_catalog.py:209` and `tests/unit/services/event_registry/test_bridges.py:183` assert `len(CATALOG)==24` → **26** (two new `KindSpec`s); `tests/unit/metrics/test_metrics_family_adjudication.py:575-576` assert **14/6 → 15/6** (the new `REGISTERED_FAMILIES` member). **Cluster: `W7`** (W1–W6 are taken — `wiring/__init__.py:60-65`; `w5.py:97-101` records that the file slot `w5.py` is free but the *cluster* label W5 was taken by the decision overlay, so the cluster is metadata-only and the labels stay distinct).

**New file: `daemon/services/metrics_query/wiring/w7.py`** — the F26 wave file (shape: `w5.py:95-157`). It registers at import; `wiring/__init__.py` gains `from daemon.services.metrics_query.wiring.w7 import register_w7_adapters` and a `register_w7_adapters()` call beside `:60-72`.

**F26 is WRITE-TIME, not pull-fed** — the counters are incremented at the supersession act and at the fence refusal sites, exactly like F24's write-time counter (`w5.py:73-81`; F24 has NO pull adapter). So `w7.py` has **no `register_pull_adapter` call** — only `register_family_metric`.

| # | metric `name` | `kind` | `label_keys` | `allowed_values` source | registration site |
|---|---|---|---|---|---|
| M1 | `ensemble_instance_supersessions_total` | counter | `("outcome",)` | `vocab.SUPERSEDE_OUTCOMES` | `w7.py` (new) |
| M2 | `ensemble_instance_supersede_handles_released_total` | counter | `("handle_kind",)` | `vocab.SUPERSEDE_HANDLE_KINDS` | `w7.py` (new) |
| M3 | `ensemble_instance_supersede_refusals_total` | counter | `("surface",)` | `vocab.SUPERSEDE_REFUSAL_SURFACES` | `w7.py` (new) |
| M4 | `ensemble_instance_supersede_skipped_total` | counter | `("reason",)` | `vocab.SUPERSEDE_SKIP_REASONS` | `w7.py` (new) |

**M1 — supersessions by outcome.** The label vocabulary is **the five ledger outcomes, verbatim, NOT a second vocabulary**: `previewed`, `pending`, `committed`, `refused`, `error` (`daemon/repositories/instance_ops/repository.py:59-64` — `OUTCOME_PREVIEWED`/`OUTCOME_PENDING`/`OUTCOME_COMMITTED`/`OUTCOME_REFUSED`/`OUTCOME_ERROR`). The `outcome` column is a plain `Text` with **NO CHECK** (`daemon/repositories/instance_ops/models.py:152`) — the five are a *writer convention*, so a metric label that re-derives them from a second source would be a second truth. `vocab.SUPERSEDE_OUTCOMES` therefore **imports** the five from `daemon/repositories/instance_ops/repository.py` (not a hand-copied tuple). `previewed` never fires for a supersede (the act has no dry-run preview path — `write_preview` `repository.py:244-282` is a different action family), but it stays in the vocabulary because the label space is a **ceiling**, not a measurement (`adjudication.py:195-201`).

**M2 — handles released BY KIND.** The vocabulary is the release-handle set from doc 01 §Q6.1's artefact inventory (the instance-keyed artefacts the supersession must release). Proposed `vocab.SUPERSEDE_HANDLE_KINDS` (16 values, each traceable to a doc 01 §Q6.1 row):

`message_queue` · `task` · `job_queue_items` · `job_locks` · `job_watchers` · `dependency_watchers_up` · `dependency_watchers_down` · `report_injections` · `instance_mappings` · `schedule_executions` · `schedule_configs` · `chatroom_members` · `mission_records` · `mission_commissions` · `stored_watches` · `instance_hierarchy`

Grounding (doc 01 §Q6.1 rows, `:1280-1297`): `message_queue` (`:1280`), `task` (`:1281`), `job_queue_items` (`:1282`), `job_locks` (`:1283`), `job_watchers` (`:1284`), the two dependency-bus sides (`:1285` UP / `:1286` DOWN), `report_injections` (`:1287`), `instance_mappings` (`:1288`), the scheduler reuse target (`:1289`), schedule rows / self-alarms (`:1290`), deferred alarm deliveries (`:1291`), room membership (`:1292`), mission epochs (`:1293`), mission commissions (`:1294`), stored watches (`:1295`), parent/child hierarchy (`:1297`). The `schedule_configs` / `schedule_executions` pair is the split of `:1290` (the SCHEDULE row, keyed by `source_configs.config.creator_instance_id`, `daemon/services/scheduling_service.py:1178-1180`) and `:1291` (the EXECUTION row, `schedule_executions.status='deferred'`, `daemon/repositories/source/models.py:48-55`).

**M3 — refused revivals BY SURFACE.** The vocabulary is the *surface* that refused, i.e. the entry point that tried to start a turn on a superseded target. Grounded in doc 01 §Q2.1's surface list (`:375-585`): `job_event` (surface 1, `:382`), `instance_nudge` (surface 2, `:399`), `instance_reclaim` (surface 3, `:418`), `child_report_parent_wake` (surface 5, `:427`), `dependency_bus_parent` (surface 6, `:441`), `answer` (surface 9, `:459`), `job_continue` (surface 10, `:476`), `resume_instance` (surface 11, `:494`), `http_messages` (surface 13, `:508`), plus the ADDED surfaces (`:522-585`): `agent_send_message`, `boot_auto_continue`, `retry_redrive`, `wc_watchdog`, `mission_settled_wake`. **14 values** — the ENTRY surfaces that can start a turn. **⇒ The relationship to §3.3's 41 fence rows, stated explicitly (iteration 002): the 41 rows are a DIFFERENT GRANULARITY — a SUPERSET population** (every site where the fence is consulted, including sites that never start a turn: the reuse-resolution, the arming site, the deferral resolver) **and a row may be a GROUP** (B22 = ~30 inheriting callers). **The mapping rule: ONE M3 label = ONE entry surface = the §3.6 REGISTRY's `surface_id`/`family` unit; the §3.3 row(s) are the fence-site(s) that implement that entry surface.** The vocabulary does NOT grow to 41; a NEW entry surface is added to `vocab.py` with the band re-declared in the same change (§6.2.1).

**M4 — `supersede_skipped_standing_duty`.** The counter's **record token** is exactly the fixed name from the brief (`supersede_skipped_standing_duty`); the **exported metric** is `ensemble_instance_supersede_skipped_total` (name layering below). The *label* is `reason`, and the vocabulary is the single value `standing_duty` — but the **durable record name is `supersede_skipped_standing_duty`** (underscores) while the **label value is `standing_duty`** (the label space is a machine vocabulary, not a message token). Proposed `vocab.SUPERSEDE_SKIP_REASONS = ("standing_duty",)`. **A skipped standing-duty supersession is NOT a refusal and NOT an error** — it is a *decided, audited, non-act* — so it gets its OWN counter rather than a sixth value on M1. **CORRECTED (B5):** the SKIP's ledger row carries the DISTINCT action `instance_supersede_skip` and `outcome="committed"` (a decided non-act with no in-flight window — U-22), NOT `refused`; the M4 counter makes the *reason* legible and the two together say "committed non-act, because standing duty". No dedicated `instance_supersessions` row is written, so `superseded_by` stays null.

> **Name layering (mandatory — do not conflate).** The ruling names the *counter* `supersede_skipped_standing_duty`; that is the **durable record / action token** (underscore form, `_KIND_RE`-compliant, §6.4's durable-record row). The **exported metric name** is `ensemble_instance_supersede_skipped_total` with the label `reason="standing_duty"` — the family-prefixed form shared with M1–M3. Both names refer to the SAME signal; only the metric name is registered with `register_family_metric`, and §10's pins assert the metric name, never the record token.

### 6.2.1 The label vocabularies are CROSS-SECTION DEPENDENCIES — stated explicitly

**None of the three non-derived vocabularies is this section's to fix.** They are placeholders pinned to the §-numbers that own them, and the plan's ledger MUST name the dependency (POK `plan-body-ledger-agreement`: the ledger must not assert a value the body does not carry; the body wins, predicate strings match character-for-character):

| vocabulary | the value it must carry | **owned by** | cross-section dependency |
|---|---|---|---|
| `SUPERSEDE_OUTCOMES` | the five ledger outcomes | **§8** (this plan) — imported from `daemon/repositories/instance_ops/repository.py:59-64` | none — derived from code, not a list |
| `SUPERSEDE_HANDLE_KINDS` | the released-handle kinds | **§4** (the release set) | §6 declares the CEILING (16 candidates from doc 01 §Q6.1); §4's released set may be narrower. The vocabulary does NOT shrink (it is what the metric can ever label); if §4 adds a kind, `vocab.py` gains a value **and `FAMILY_SERIES_BANDS["F26"]` is re-declared in the SAME change** (F23's rule, `adjudication.py:226-231`) |
| `SUPERSEDE_REFUSAL_SURFACES` | the entry surfaces that can be refused | **§3.3/§3.6** (the surface list) | **THE MAPPING (iteration 002, stated explicitly): the 14 candidates are the ENTRY surfaces (doc 01 §Q2.1, B7's enumerated length); §3.3's 41 fence rows are a SUPERSET population at a different granularity** (they also cover non-turn-start sites — the reuse-resolution, the arming site, the deferral resolver — and grouped rows, B22 = ~30 callers). **The mapping rule: ONE label = ONE entry surface = the §3.6 registry's `surface_id`; the §3.3 row(s) implement it.** The vocabulary does NOT grow to 41; the band moves if the vocabulary grows |
| `SUPERSEDE_SKIP_REASONS` | the standing-duty skip reason | **§5** (the standing-duty predicate) + **§3** (the five-class vocabulary) | the LABEL is `standing_duty`; if §3/§5 name the reason differently, the label MUST change to match character-for-character |
| the **five classes** (current / superseded / standing-duty / legacy zombie / husk) | the read-surface class labels | **§3** | §6 does NOT name a class-label vocabulary; §12's census owns the five-class read surface |

**§6's rule for the reconciler:** §6's M4 reason label is only as good as §5's standing-duty predicate. If §5's predicate yields a different reason string, the label changes and the band is re-declared in the same change. **This is tracked as O-6.**

### 6.3 The typed tokens — a PER-SURFACE vocabulary (doc 04 D-4, RESOLVED)

**There are TWO token grammars and they are OPPOSITE. A token legal on one surface is ILLEGAL on the other.**

| surface | grammar | source | rejects |
|---|---|---|---|
| **the observer channel's `$.kind` field** (a JSON event-record field) | `^[a-z][a-z0-9_]{0,63}$` — **underscores, NO hyphens** | `daemon/services/observer_channel/writer.py:352` (`_KIND_RE`); enforced at `:705-706` (`if not isinstance(kind, str) or not _KIND_RE.match(kind): return _Violation(REASON_INVALID_TYPE, "$.kind", "kind-slug")`); the module comment says so explicitly at `:144` | hyphens, uppercase, leading digits |
| **the dispatch-instruction message token** (`kind=<token>` on the FINAL non-empty line) | `^kind=([a-z][a-z-]*)$` — **hyphens, NO underscores** | `scripts/maintenance/disk_inflight_detector.py:767` (`re.fullmatch`); the grammar is stated in the docstring `:751-757` ("lowercase letters and hyphens ONLY (no digits, no underscores)") | underscores, digits, dots, uppercase |
| **the house refusal reason token** (`reason=<token>` in the refusal envelope) | lowercase-hyphen | `daemon/tools/instance_ops.py:259-261` (`_refusal` → `f"Error: {label} REFUSED — reason={token}: {message}"`); the house's reason tokens are `protected-target-confirmation-required`, `confirmed-target-mismatch`, `no-user-provenance` (`:211-213`) | — |

**⇒ THE TOKEN VOCABULARY IS PER-SURFACE. This plan fixes all three:**

| what | token | surface | written where |
|---|---|---|---|
| the **durable record / action / column names** | `instance_supersede`, `instance_supersede_skip`, `supersede_intent`, `supersede_skipped_standing_duty`, `supersede_release` | the DB + the Python API | `daemon/repositories/instance_ops/repository.py` (the `ACTION_SUPERSEDE` constant, beside `ACTION_TERMINATE` `:68`); the `before_snapshot`/`after_snapshot` JSON keys |
| the **observer-channel event `$.kind`** | `supersede_intent` · `supersede_skipped_standing_duty` · `supersede_release` — **UNDERSCORE** | `daemon/services/observer_channel/writer.py`'s record | the observer-channel writer call site. **A hyphenated form would be REFUSED at `:705-706`** ⇒ doc 03's proposed `kind=supersede-skip` / `kind=supersede-release` (doc 04 D-4) are **NOT usable on this surface**. `KNOWN_KINDS` currently holds 4 entries (`daemon/services/observer_channel/writer.py:148-153`) ⇒ **the members to ADD are named here (B8): `supersede_intent`, `supersede_skipped_standing_duty`, `supersede_release` — the ONE canonical observer-kind set, added character-identically at every site in this plan.** |
| the **dispatch-instruction message token** | `instance-supersede` · `instance-supersede-skip-standing-duty` · `instance-release` — **HYPHEN** (the ONE canonical set — D-35, §12.2) | the FINAL non-empty line of a dispatch instruction | the dispatch-instruction template the supersession act emits. **An underscore form would be a permanent miss** (`extract_kind_token` returns `None`). **The token must be deliberately NON-cleanup** — i.e. NOT in `CLEANUP_KIND_TOKENS` (`disk_inflight_detector.py:736`) — so it is SEEN by the detector but EXCLUDED from the disk verdict (`classify()`'s precedence, `:1495-1536`) |
| the **refusal reason token** | `superseded-target-refused` — **HYPHEN** (and the read-error variant `supersession-read-failed`) | the house refusal envelope | the fence's refusal site; `daemon/tools/instance_ops.py:259-261`. **This row REPLACES the earlier `instance-superseded` — ONE canonical token (architect §10 item 19).** |

**THE SECOND ACTOR CANNOT PARSE THE OBSERVER-CHANNEL TOKEN.** `daemon/` imports `disk_inflight_detector` NOWHERE — the only mentions are string literals at `daemon/tools/upgrade_journal.py:6032`/`:6042` (verified: a repo-wide `daemon/**` grep for `disk_inflight_detector|extract_kind_token` returns exactly those two string hits). ⇒ **the parser module lives OUTSIDE the daemon package.** **The RULE for where the token is written so the second actor can parse it must therefore be written in the DISPATCH-INSTRUCTION template the supersession act emits** (not in the observer channel), and the observer channel's `$.kind` remains the daemon-internal, underscore-shaped classification.

**⇒ The two surfaces' vocabularies are NOT interchangeable and must never be conflated:**

```
DAEMON-INTERNAL (observer channel)   : supersede_intent | supersede_skipped_standing_duty | supersede_release   ← underscores
DISPATCH MESSAGE (second actor)      : instance-supersede | instance-supersede-skip-standing-duty | instance-release   ← hyphens
REFUSAL REASON (agent-visible)       : superseded-target-refused | supersession-read-failed          ← hyphen
DURABLE RECORD / ACTION / COLUMN     : instance_supersede | instance_supersede_skip | supersede_intent | supersede_skipped_standing_duty | supersede_release   ← underscores
```

**This is tracked as O-9.**

### 6.4 The structured log events (event registry)

Two typed kinds are registered in `daemon/services/event_registry/catalog.py`'s `CATALOG` tuple:

| `kind_id` | `klass` | `service_tag` | `posture` | meaning |
|---|---|---|---|---|
| `instance_superseded` | `EventClass.TERMINALIZATION` | the supersession service | `FailurePosture.FAIL_MISS` | a supersession was committed: `I` is fenced, `S` is the successor |
| `instance_supersede_skipped` | `EventClass.TERMINALIZATION` | the supersession service | `FailurePosture.FAIL_MISS` | a supersession was DECIDED and deliberately NOT performed (standing duty) |

- `EventClass` / `FailurePosture` members must be read from the enum before use — `validate_catalog` (`catalog.py:399-420`) checks posture and required fields, and `assert_catalog()` runs at import (`catalog.py:533`), so a wrong enum member is an import-time failure, not a runtime surprise.
- `module_info` names the emitting file + function (the worked example's shape: `catalog.py:141-145`).
- `metadata.lag.measurable` must be **honest**: this family's `lag_seconds` is NOT measurable ⇒ the dim is stripped and counted (`emit.py:110-116`).
- `consumers` names the two consumers: the fence module and the reconcile.
- The catalog tuple is **append-only** — a new kind is appended; existing specs are not rewritten (the catalog is the query surface for a kind the maintainer can attribute to a service).

### 6.5 The READ ROUTE — the gap to close, and its model

**The only second-actor reader that exists today is an AGGREGATE.** `InstanceOpsAuditRepository.count_pending()` (`daemon/repositories/instance_ops/repository.py:374-388`) and `oldest_pending_age_seconds()` (`:390-407`). Both have **no other caller in the tree**. They are consumed by `daemon/tools/instance_read.py:2580-2593` → payload key `"audit_pending"` (`:2609`), inside the fleet-capacity summary. **A second actor can COUNT in-flight rows but cannot enumerate WHICH act is in flight** — there is **no get-by-id and no list-by-outcome reader** on `instance_ops_audit`.

**⇒ §6/§8/§9 all need a per-target / per-action reader, and §8 owns adding it.** The house model for that addition is the `notify_audit` per-target readers:
- `last_accepted_class_created_at` (`daemon/repositories/notify_audit/repository.py:177-196`),
- `count_accepted_for_target` (`:198-229`),
- `sweep_stale_accepted` (`:231-…`).

**`instance_ops_audit` already carries the index that makes this a ONE-FUNCTION addition**: `Index("idx_instance_ops_audit_target", "target")` (`daemon/repositories/instance_ops/models.py:100-103`), plus `(action, created_at)` (`:95-99`) and `(outcome, created_at)` (`:104-108`).

**Readers to add (owned by §8's phase; consumed by §6 and §9):**

| reader | signature | answers |
|---|---|---|
| `list_pending_for_action` | `(self, *, action: str) -> list[InstanceOpsAudit]` | which supersede acts are still in flight (the reconcile's work list) |
| `latest_for_target` | `(self, *, target: str, action: str) -> InstanceOpsAudit \| None` | the ACT-SIDE MIRROR ONLY — backs the per-instance audit trail / provenance surface (§6.5.1), NOT the fence predicate's read (the fence reads the dedicated table, §8.6) |
| `list_for_target` | `(self, *, target: str, limit: int = 50) -> list[InstanceOpsAudit]` | the full audit trail for one instance (the per-instance read surface) |

**Read route exposure.** The fence predicate reads through the **DEDICATED supersession table's `get_for_predecessor`** (§8.6) — ONE indexed SELECT on `idx_instance_supersessions_pred` per check, by `predecessor_instance_id`. **No in-process cache by default** (S17 correction): the earlier "POSITIVE-ONLY in-process cache" (bounded LRU + TTL on a positive verdict; never cache a negative) is **DROPPED** — the fence reads the dedicated table directly on every turn-start, so a stale positive can never refuse a turn for an instance that was fenced-then-unfenced, and a stale negative can never let a turn start on a superseded instance. The ledger's `latest_for_target` reader is the **ACT-SIDE MIRROR ONLY** (§6.5, §8.6) — it backs the per-instance audit trail / provenance surface (§6.5.1), not the fence's hot path. The per-instance audit trail is exposed on the existing `instance_read` family next to `"audit_pending"` (`instance_read.py:2609`) as a NEW payload key (e.g. `"supersession"`), with the same defensive posture (`try/except` → `logger.debug`, `instance_read.py:2592-2593`). **O-3 (denormalised marker in `instances.instance_metadata`) stays OPEN** — it may only ever be considered as a stale-positive cache, never as the source of truth.

### 6.5.1 D12 per-instance read surface

The READ surface (D12) must expose, per instance: **its chat binding**, **`superseded_by`**, **`superseded_at`**, and **`supersession_status`**. Carrier = the **`instance_get` PER-INSTANCE payload** (`daemon/tools/instance_read.py:1130-1167`) — **NOT the global `_build_capacity_summary` `"audit_pending"` key at `:2609`** (that key is the whole-daemon capacity summary, not a per-instance record — the architecture-review delta #20; B11). Field names: `chat_binding` (the `(source_id, external_user_id)` resolved from the mapping row, or null when none), `superseded_by` (the successor instance id, or null), `superseded_at` (ISO timestamp of the committed supersession — for a `pending` row with no `settled_at`, fall back to the row's `created_at` so the timestamp is never null when a supersession exists; surface both `created_at` and `settled_at` when both are present), `supersession_status` (the dedicated table's `status` — `pending` | `committed` | `error` — or null when no row). **S18 correction:** a `pending` row shows `superseded_by=S`, `superseded_at=null` (no `settled_at`) — expose `supersession_status` so callers can distinguish "in flight" from "done", and use `created_at` as `superseded_at` (or surface both) so the timestamp is never null for a superseded instance.

These fields are **DERIVED**, never persisted as a second source of truth: `chat_binding` from the `instance_mappings` row for the instance (R10), `superseded_by`/`superseded_at` from the **DEDICATED supersession table's first-class columns** (`successor_instance_id` / `settled_at`, §8.2/§8.5) — with the ledger's act row (`latest_for_target`, §6.5) as the act-side mirror. **The standing-duty SKIP is EXCLUDED from this derivation (B5): it writes NO dedicated row and carries the DISTINCT ledger action `instance_supersede_skip` (§2.7), so a live armed instance renders `superseded_by=null` — never `superseded_by=S`.** A denormalised marker in `instances.instance_metadata` is rejected as the source of truth (it may only ever be a stale-positive cache, per O-3).

### 6.6 `VOCABULARY_VERSION` — bumped 12 → 13 by this lane (the census's new privileged category, §12.2); the PRE-EXISTING drift is NOT ours

**`VOCABULARY_VERSION: int = 12`** (`daemon/checkpoint_metrics.py:301`). The bump contract is documented at `tests/unit/metrics/test_metrics_family_adjudication.py:1013-1056` and is explicitly **"THE MARKER MOVED — ON THE TOOL-CATEGORY AXIS ONLY"** — each sanctioned bump adds one new `@register_tool_category` **privileged** category (the docstring history at `:1041-1055` enumerates bumps 7→8→9→10→11→12, each a privileged category joining the tool-category label set). The derived artifact `.agents/shared/metrics/tool-categories.json` is REGENERATED via `ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT` and **never hand-edited** (`checkpoint_metrics.py:295-300`).

**⇒ A new metric family / new counters / new label vocabularies do NOT require a vocabulary bump.** F26 needs: a verdict row + a `REGISTERED_FAMILIES` member + a band + `vocab.py` `allowed_values`. **F26 alone does not bump the marker and does not regenerate the artifact. The bump DOES happen in this lane** — because §12's census tool registers a NEW PRIVILEGED tool category (D-46, §12.2): `VOCABULARY_VERSION` **12 → 13** and the regenerated `.agents/shared/metrics/tool-categories.json` **67 → 68** land in the census phase's ONE ceremony commit (§11.2 PHASE 9) — not in phase 7.**

**What the bump WOULD cost, if §12's census tool registers a NEW PRIVILEGED TOOL CATEGORY.** It would be **ONE commit** carrying: (i) the four registry entries — the `@register_tool_category` call site, the `agents/ari/meta.json` tail entry, the metrics vocabulary entry, and the regenerated `.agents/shared/metrics/tool-categories.json`; (ii) the `VOCABULARY_VERSION` constant moving **in the same change**; and (iii) the grep-derived pin files re-pinned (the cross-check test is `tests/unit/persistence/test_checkpoint_metrics_vocabulary.py`). **§12's census tool DOES register a new privileged category (D-46, ruled) ⇒ the bump IS required, and its cost is the census phase's ONE ceremony commit (§11.2 PHASE 9, §12.2).**

**PRE-EXISTING DRIFT AT THIS TIP — NOT THIS LANE'S.** Three pins assert `11` while the code says `12` ⇒ **all three are RED at `8990fffde`**, before this lane touches anything:
- `tests/unit/metrics/test_metrics_family_adjudication.py:1056` — `assert cm.VOCABULARY_VERSION == 11`
- `tests/unit/metrics/test_metrics_vocabulary_amendment.py:49` — `assert cm.VOCABULARY_VERSION == 11`
- `tests/unit/test_pok_grant_pins.py:323` — `assert VOCABULARY_VERSION == 11` (and `:325-341` asserts the artifact pair: `data["count"] == 66` and `data["vocabulary_version"] == VOCABULARY_VERSION`)

**State this plainly in the plan's ledger and in the pack's "Known pre-existing" cell** so the lane is not blamed for it, and **do not plan a bump the contract does not require**. Whether this lane FIXES the drift is O-12.

---

## 7. The kill switch

### 7.1 The row

**Registry:** `MANAGED_KEYS` (`daemon/services/settings_service.py:315`). **Shape:** the `wedge_notice_emission_enabled` worked example (`settings_service.py:949-966`) — a DB/ENV-ONLY key (`config_path=None`), `value_type="bool"`, `default=True`, `requires_restart=False`, `sensitive=False`, with a description that states the absent-key meaning.

| field | value | why |
|---|---|---|
| `key` | `instance_supersession_enabled` | the durable knob name (underscores) |
| `env_var` | `INSTANCE_SUPERSESSION_ENABLED` | the env tier's name (the house uses SCREAMING_SNAKE for env vars, e.g. `WEDGE_NOTICE_EMISSION_ENABLED` `:952`) |
| `value_type` | `"bool"` | `ManagedKeySpec.value_type` is `"int" \| "float" \| "bool" \| "str"` (`settings_service.py:211`) |
| `default` | `True` | **D14 ships default-ON** (see §7.4) |
| `requires_restart` | `False` | the read is per-act (live), like the wedge row (`:955`) |
| `sensitive` | `False` | it is a boolean |
| `config_path` | `None` | **DB/ENV-ONLY — no backing `Config` field.** This is what makes the row legal **without touching `daemon/config.py`** (`config_path=None` skips the yaml tier and the boot-time Config mutation — `settings_service.py:252-255`). **`daemon/config.py` is owned by another lane (§11) and is NOT touched.** |
| `description` | see below | |

**Description (verbatim draft, the wedge row's shape at `:957-965`):**
> "Supersession kill-switch (chat-bound instance lifecycle). OFF selects the LEGACY `/new` path WHOLESALE — the supersession machinery is bypassed entirely: the binding is deleted, the predecessor is terminated, the successor is minted — with NO supersession record and NO fence (B9 ruling; stated ONCE in §2.3 and here; §13.5 agrees). OFF NEVER mints an orphan S. The switch is read at S0, BEFORE the successor's mint (§2.3's S0). Detection and the fence's READ path are untouched: an already-written supersession record keeps fencing its target. DEFAULT ON: the absence of the key means supersession is performed. Takes effect on the next `/new` WITHOUT a restart (the read happens per act — the registry key alone is void)."

**Resolution ladder** (unchanged by this lane): DB override > env var > yaml literal > registry default — the house guideline row 11 and `settings_service.py:1560-1579` (`_raw_yaml_leaf`; an absent yaml literal is distinguishable from a field default). Because `config_path=None`, the **yaml tier is skipped** for this key: the ladder is DB > env > **registry default**. The registry default MUST mirror the backing pydantic Field default — `settings_service.py:292-294` — **but there is no backing Field** (DB/ENV-ONLY), so the registry default IS the source of truth, which is exactly the wedge row's situation.

### 7.2 Where it is read — and how "every non-superseded row is byte-identical" is guaranteed

**The switch is read ONCE, at S0 — inside the `/new` path and nowhere else — BEFORE S4's mint (B9 ruling).** The read site is the `/new` choreography's first step: the point at which the system decides whether the supersession machinery runs at all. OFF selects the LEGACY path WHOLESALE (§2.3). The shape is:

```
supersession_enabled()                       # S0 — the switch read, BEFORE S4's mint (B9 ruling)
if not enabled:                              # OFF = the LEGACY PATH WHOLESALE
    <delete the binding → terminate the predecessor → mint the successor — EXACTLY today's behaviour>
    <NO tombstone, no dedicated-table row, NO fence, no release, no reconcile row; the ledger's refused act row is the only write>
    <OFF NEVER mints an orphan S — the legacy ordering is unchanged>
    <write an audit row: action="instance_supersede", outcome="refused",
     error_message="supersession disabled by operator">
    <counter: M4? no — a DISABLED switch is not a standing-duty skip; see §7.5>
    return
if <the predecessor is a supersession candidate>:      # ONLY a candidate reaches this
    <Tier-2 write-ahead: action="instance_supersede", outcome="pending">
    <release the handles>
    <settle the row: outcome="committed">
```

**The guarantee is structural, not incidental:** the fence's refusal sites read the **RECORD** (a committed/pending `instance_supersede` row for the target), **never the switch**. The switch is read at exactly one place — **S0, before the mint (§2.3)**; OFF bypasses the machinery WHOLESALE and NEVER mints an orphan S. Therefore:

- For an instance that is **never a supersession candidate**, the switch is never read and the supersession code path is never entered ⇒ **byte-identical behaviour** by construction (no branch, no DB read, no counter, no log line) — **READ AS "ABSENT A FENCE-READ ERROR"**: the fence's read-error posture DEFAULTS TO `fail_open` (§7.6) — NEUTRAL = today's behaviour — so an unreadable record lets the would-be-identical turn PROCEED (logged + counted + audited); ONLY the operator's audited OPT-IN `fail_closed` turns it into a typed `supersession-read-failed` refusal, and that deviation exists only when the operator opts in (D-52).
- For an instance that **was** superseded (record written) and then the operator turns the switch OFF, the fence **keeps firing** — the record is the fence, not the switch. This is deliberate: the switch is an *opt-out of the act*, not an *opt-out of the fence*. An operator who wants the fence off has no lever, and that is intended (a lever that re-admits cost-incurring turns is the Emperor's defect).

**How the negative control PROVES it (§10's contract):** doc 01's baseline column (doc 01 §Q2.0's choke-point observable legend `C1`–`C10`, `:360-373`, plus the per-surface baseline column at `:375-585`) is the contract. The negative-control test asserts, for a **non-superseded** instance, that **every** baseline observable is unchanged: the status flip set and its PAUSED exclusion (`C2`, `instance_messaging.py:3362-3377`), the revive log line (`C3`, `:3378-3383`), the unconditional `last_activity_at`/`version` bump (`C4`, `:3513-3516`), the return payload shape (`C6`, `:3752-3772`), the post-commit side-effect ORDER (`C7`, `:3700-3703`/`:3707-3709`/`:3729-3732`), the turn-start backstop (`C8`, `:4706-4719`), the `_revive_terminal_instance` row write (`C9`, `daemon/manager.py:13230-13250`), `original_source` write-once (`C10`, `:4845-4864`), and the claim gate's exclusion of only PAUSED/TERMINATED (`doc 01 §Q2.0` un-numbered row, `daemon/repositories/task/repository.py:4822-4823`).

**The switch read's own shape (the house's fail-open, per-act read).** The wedge precedent memoises **per tick** (one DB read per tick, not per parent) and fails OPEN on a read error (`daemon/services/waiting_children_watchdog.py:1117-1152` — `overrides = svc.get_overrides()` `:1137`, `except Exception: overrides = None` `:1138-1139`, `None` ⇒ the default `:1141-1142`, memoised `:1151`). **The supersession read follows the same shape but memoises per ACT, not per tick**: one `svc.get_overrides()` call per supersession act. `get_overrides()` is `settings_service.py:1478-1483` → `_read_managed_rows(session)`, whose posture is **fail-open per row**.

**Fail-OPEN vs fail-CLOSED — stated explicitly:**
- **The switch's failure posture is fail-OPEN ⇒ the DEFAULT (True).** A DB read error, an absent row, or an unreadable override resolves to **True** ⇒ supersession still happens ⇒ the Emperor's cost defect stays closed. This is the same direction as the wedge row (`:1138` "fail-OPEN (notices on)") and the same direction as `snapshot_create_enabled`'s absent resolution (guideline row 3, `guideline-absent-config-neutral.md:93`).
- **The FENCE's failure posture is the LEVER's (§7.6): DEFAULT `fail_open` (NEUTRAL = today's behaviour), `fail_closed` = the operator OPT-IN.** Under `fail_closed`, if the fence cannot determine whether a target is superseded, it **refuses the turn** with the typed reason `supersession-read-failed` (the ONE canonical read-error token — §3.4/§6.3; the stray `instance-supersede-state-unknown` form is deleted, B8). A fence that fails OPEN admits turns on a superseded instance — the exact defect — which is precisely what the `fail_closed` OPT-IN exists to restore, and why every refusal taken under either mode is counted and audited.

### 7.3 The Clause-1 exception row (absent ⇒ ON is not neutral)

The criterion of record, verbatim (`docs/guidelines/guideline-absent-config-neutral.md:17`):

> EVERY ABSENT CONFIGURATION RESOLVES TO NEUTRAL, EXCEPT WHERE FAILING CLOSED PREVENTS DESTRUCTIVE ACTION — AND EACH SUCH EXCEPTION IS DOCUMENTED AND EXPOSED.

An **absent** `instance_supersession_enabled` resolves to **ON** ⇒ the supersession act is performed ⇒ that is NOT neutral (the neutral resolution would be "do not supersede" = today's behaviour). ⇒ **TWO Clause-1 exception rows are required — ONE PER KEY (iteration 002): row 12 (the act switch) and row 13 (the read-error lever).** **The lever's ABSENT resolution is NEUTRAL (`fail_open` = today's behaviour)** — a database read failure must not start refusing turns that used to run — **so row 13's purpose is the DOCUMENTATION + EXPOSURE of the lever and of its `fail_closed` OPT-IN as the declared deviation** (the deviation exists only when the operator opts in; the row declares it, it does not introduce it).

**The table** is `guideline-absent-config-neutral.md` §3 (`:89-101`), currently rows **1–11**; this lane adds **rows 12 AND 13**. The table is "PARTIAL BY CONSTRUCTION" (`:84`). **The 5 columns, with their values:**

| # | Knob | ABSENT => | Direction | Code site (pinned) | DOCUMENTED + EXPOSED by |
|---|---|---|---|---|---|
| 12 | `INSTANCE_SUPERSESSION_ENABLED` | ON (True) — the supersession ACT is ARMED: a `/new` predecessor is superseded, its wake handles are released and its turns are fenced | **PROTECTIVE** — absent, the Emperor's cost defect (the hidden predecessor keeps consuming event/watch/schedule work) persists; the row is the exposure of that deliberate default. NOT a behaviour change by itself: the row DECLARES the shipped default, it does not introduce one | `daemon/services/settings_service.py` — **TOKEN-pinned** at the stable text `key="instance_supersession_enabled"` (this file is edited by sibling modules in this merge, so a LINE/RANGE pin would rot) · the read site `daemon/services/supersession.py` — **TOKEN-pinned** at its stable function anchor | the `ManagedKeySpec.description` itself (the "DEFAULT ON: the absence of the key means supersession is performed" sentence) — token-pinned; this table |
| 13 | `INSTANCE_SUPERSESSION_READ_ERROR_MODE` | `fail_open` (NEUTRAL — today's behaviour: a DB read failure must not start refusing turns that used to run); the `fail_closed` OPT-IN is the declared deviation | **NEUTRAL by default**; the OPT-IN deviation is PROTECTIVE (refusing is the safer posture for a superseded target), audited + counted | `daemon/services/settings_service.py` — **TOKEN-pinned** at the stable text `key="instance_supersession_read_error_mode"` (sibling-edited in this merge) · the fence's read site `daemon/services/supersession.py` — **TOKEN-pinned** at its stable function anchor | the `ManagedKeySpec.description` itself (the "DEFAULT fail_open: the absence of the key means the fence fails open" sentence) — token-pinned; this table |

**Direction rationale, with the house precedent:** the house classifies "absent ⇒ the system does something the operator never explicitly asked for" as **PROTECTIVE** — row 1 (`RAM_GUARD_ADMISSION_GATE` absent ⇒ the pre-spawn refusal is ARMED, `:91`), row 2 (`ENSEMBLE_BOOT_AUTO_CONTINUED_PRESERVE` absent ⇒ the preserve arm is ARMED, `:92`), row 6 (`BLUEPRINT_PEAK_HOURS_WINDOW` absent ⇒ the default window is ACTIVE, `:96`). The supersession default is the same shape: an **arm** that is on unless the operator disarms it. **The row is never a behaviour change by itself** (the §3 framing, `:83-84`).

**What an exception row COSTS (the guideline's own five-part rule, `:85-87`):**
1. a §3 row with the 5 columns (above);
2. the code site must be **PINNED** — "LINE/RANGE pins ONLY for files NO sibling module edits in the same merge; TOKEN pins for every other cited file" (`:85-86`). `daemon/services/settings_service.py` **IS** edited by sibling modules in this merge (guideline row 11's own comment at `:254` says so) ⇒ **TOKEN pin**. The new module `daemon/services/supersession.py` is **new in this merge** ⇒ a LINE/RANGE pin is permitted for it, but a **TOKEN** pin is chosen anyway because a new file's line numbers are not yet stable (the house's "write the pin only AFTER the target's last edit" discipline);
3. the direction is a declared deviation from NEUTRAL (PROTECTIVE) — declared above;
4. exposure must exist in code (docstring / description) — the `ManagedKeySpec.description` + the module docstring;
5. **adding a row changes the register ⇒ the pin count/expectations must move with it** — see §7.4.

### 7.4 The PIN that proves the exception row

**The pin register lives in the GUIDELINE, not in the test file:** `<!-- pin-register: begin -->` … `<!-- pin-register: end -->` at `docs/guidelines/guideline-absent-config-neutral.md:243-295` (36 shipped pins: 4 line/range + 32 token — `:297`).

**Pin forms** (the test's own parser, `tests/unit/test_guideline_absent_config_neutral_pins.py:173-178`): `<path>:<line> :: <anchor>` (LINE), `<path>:<start>-<end> :: <anchor>` (RANGE), `<path> :: <token>` (TOKEN). The separator is `" :: "` (`:171`). The register is parsed from the guideline; the paths resolve against `REPO_ROOT = Path(__file__).resolve().parents[2]` (`:120`) — never an absolute path, never a `..` path.

**Pins this lane adds to the register (4 — TWO per exception row, one pair per key):**

| # | pin form | anchor | what it proves |
|---|---|---|---|
| P-new-1 | `daemon/services/settings_service.py :: key="instance_supersession_enabled"` | TOKEN | the registry row EXISTS with that exact key name (the token is unique in the file) |
| P-new-2 | `daemon/services/supersession.py :: DEFAULT ON: the absence of the key means supersession is performed` | TOKEN | the ABSENT-resolution is EXPOSED in code (guideline §3's "DOCUMENTED + EXPOSED by" column, item 4) — and the anchor is a whole sentence, so a rewrite of the wording REDs the pin |
| P-new-3 | `daemon/services/settings_service.py :: key="instance_supersession_read_error_mode"` | TOKEN | the lever's registry row EXISTS with that exact key name (the token is unique in the file) |
| P-new-4 | `daemon/services/supersession.py :: DEFAULT fail_open: the absence of the key means the fence fails open` | TOKEN | the lever's ABSENT-resolution is EXPOSED in code (guideline §3's "DOCUMENTED + EXPOSED by" column, item 4) — a whole sentence, so a rewrite REDs the pin |

**All four are TOKEN pins** — chosen because `settings_service.py` is sibling-edited in this merge and because `supersession.py` is new (its line numbers are not stable until its last edit). **No line/range pin is added by this lane**, so the register's line/range count stays at 4.

**The count constants MUST move with the register.** `EXPECTED_PIN_COUNT = 36` (`test_guideline_absent_config_neutral_pins.py:160`) and `MIN_PINS = 36` (`:167`) become **40** — **36 + 4 new pins (two per exception row: P-new-1/P-new-2 for row 12, P-new-3/P-new-4 for row 13)** — asserted with `==`, not `>=` (`:155-159`): "DELETING any pin REDs the suite, and ADDING any pin REDs it too. If the count ever legitimately changes, this constant changes WITH the register — never silently loosened." The M5 mutation leg deletes any single pin and breaks the exact-count control (`:92-93`) ⇒ the constants are load-bearing for the mutation legs, not bookkeeping.

**The criterion and the carve-out sentence stay byte-for-byte** — `CRITERION` at `:130-134` and `CARVE_OUT_SENTENCE` at `:148-153`; the mutation legs M6 and M8 perturb them (`:93`, `:95`).

**The pack registration:** the guideline pin suite is registered in `.agents/tester/PACKS.md` as `guideline_absent_config_neutral_pins_unit_test` (guideline `:8-9`).

### 7.5 How the operator turns it OFF, and Clause 2 (reported as overridden)

**Operator OFF, tier by tier:**
1. **DB tier (recommended, audited):** `POST /api/settings` (or the settings router's override write) with `key="instance_supersession_enabled"`, `value=false`. The router writes an audit line `[Settings] db override set key=%s value=%r subject=%s` (`daemon/routers/settings.py:1035-1040`, per doc 03 §Q3.5) ⇒ the operator gets an **audit trail** that the env-only options do not. The write is registry-gated and validated (404/422, `daemon/routers/settings.py:1010-1027`).
2. **Env tier:** `INSTANCE_SUPERSESSION_ENABLED=0` on the daemon's environment (this tier is BEATEN by a DB override).

**Clause 2 — "a configuration overridden by a higher precedence tier is REPORTED AS OVERRIDDEN"** (`guideline-absent-config-neutral.md:36-38`): the settings surface's own ladder report (`get_last_applied_resolution`, per the row-11 register pins at `:261`; the published `source` vocabulary is `db|env|yaml|default`, `:257`) already names the winning tier. **When a DB override is set, the reported `source` MUST read `db` — never the losing env value** — so the operator reading the surface sees the tier that is actually in force.

**Clause 3 — "a reported value must describe the system's behaviour"** (`:40-43`): the reported `false` must mean *the supersession act does not happen*. Since the switch gates the ACT and the fence reads the RECORD, the reported value describes the ACT's behaviour exactly — the surface must NOT be read as "the fence is off". **The `ManagedKeySpec.description` states this explicitly** ("OFF suppresses the SUPERSESSION ACT only … an already-written supersession record keeps fencing its target") so a reader of the settings surface cannot misread it. **This sentence is the exposure Clause 3 requires** and it is also the docstring §7.2's guarantee.

**A disabled switch is NOT a standing-duty skip.** The two are different outcomes:
- `supersede_skipped_standing_duty` (the fixed counter name, §6.2 M4) = the system DECIDED the predecessor is a standing duty (armed schedule / recurring duty) and deliberately did not supersede it.
- The operator-disabled switch = the operator turned the feature off.
These MUST NOT share a counter. **Proposal:** the operator-disabled case writes an audit row with `outcome="refused"` and `error_message="supersession disabled by operator"`, and increments **M1 with `outcome="refused"`** — but **M4 is NOT incremented** (the reason is not a standing-duty skip). A distinct label value for the operator-disabled case on M1 would require a sixth ledger outcome, which the five-vocabulary forbids (`repository.py:59-64`); the discriminated detail rides the **audit row's `error_message`** (free-text, `models.py:175-178`) and the per-instance read surface. **This is O-4.**

### 7.6 THE READ-ERROR LEVER — **fail_open by default (NEUTRAL = today's behaviour)**; `fail_closed` is the operator OPT-IN, audited + counted (ruling O-1, iteration 002)

**The kill switch is ENDORSED as the architect recommends, PLUS one documented lever.** The fence's **read-error** behaviour (§3.1's O-1 contract) is a SEPARATE decision from the act's on/off switch, and it must be operator-visible:

| lever | default | meaning | audit |
|---|---|---|---|
| **the act switch** (`instance_supersession_enabled`, §7.1) | **ON** (absent ⇒ ON) | whether the supersession ACT runs | the settings surface's own ladder report (§7.5's Clause 2) |
| **the read-error lever** (a second `MANAGED_KEYS` row, `instance_supersession_read_error_mode`) | **FAIL-OPEN** (absent ⇒ `fail_open` — NEUTRAL = today's behaviour) | what the fence does when the supersession-record read itself FAILS: `fail_open` (allow the turn — the DEFAULT, NEUTRAL: a DB read failure must not start refusing turns that used to run) or `fail_closed` (refuse the turn — the operator OPT-IN, the invariant knowingly restored) | **the lever flip is AUDITED** — the same `POST /api/settings` write path (`daemon/routers/settings.py:1035-1040`) logs the audit line, and the fence's own `supersession-read-failed` counter (§6) counts every refusal taken under either mode |

**⇒ DEFAULT FAIL-OPEN (NEUTRAL): an ABSENT config resolves NEUTRAL = `fail_open` — today's behaviour** (`daemon/services/instance_messaging.py:4705` "Best-effort fail-open" stays the default): a database read failure must NOT start refusing turns that used to run — that would invert the house default for EVERY non-superseded instance. **`fail_closed` is the operator OPT-IN** — the DELIBERATE inversion (PROTECTIVE: refusing is the safer posture for a superseded target), audited (the `POST /api/settings` write path, §7.5) and counted (the `supersession-read-failed` counter, §6). **The lever's blast radius is bounded to the superseded check only** (§3.1) and **the act switch does NOT gate the fence** — turning the act off does not un-fence an already-superseded instance (§7.2's asymmetry). **The lever's key shape is the §7.1 row's shape** (`config_path=None`, DB/ENV-only, `default="fail_open"`, `requires_restart=False`) ⇒ **no `daemon/config.py` edit** (§11.3).

---

## 8. Schema

### 8.1 Q-A is SETTLED BY RULING — and the consequence is a different EDIT SHAPE at every site

**Doc 04 §Q-A ("must be decided before any code moves") is CLOSED by the front door's leader directions 1 + 2:**
1. a **dedicated durable record** in the **instance-ops audit family** (Tier-2 write-ahead); **NOT** a new `InstanceStatus` member;
2. the **instance row stays TERMINATED** — the fence reads the RECORD, never the status.

⇒ That is the **ORTHOGONAL-DURABLE-FLAG** option (doc 03's D-19 position), and doc 04's own §3.4 states the consequence verbatim: *"a flag means the 30+ sets need a SECOND conjunct (and the CLASS-A canonical set stays untouched); a status value means CLASS A flips for free but the FLIP-shaped sites need new refusal arms."*

**The concrete consequence for this plan:**

| | a STATUS value (`superseded`) | **THIS PLAN (a durable record + the row stays TERMINATED)** |
|---|---|---|
| the canonical set `daemon/constants.py:1061-1066` (doc 04 B1 (TS-1)) | flips — every CLASS-A importer follows for free | **UNTOUCHED** — the canonical set keeps exactly its 4 members |
| the 35 shadow/divergent sites (doc 04 B2–B36 (TS-2…TS-36)) + ~26 canonical-importing sites | each needs a per-site classification (SKIP / FLIP / COUNTED-AS-ALIVE) | **untouched too** — the fence is a SEPARATE predicate, so no status set is edited at all |
| the FLIP-shaped sites (doc 04 B15-guard, B20, B21 (TS-15, TS-20, TS-21)) | need new refusal arms upstream, because terminal membership AUTHORISES the flip | **the refusal IS the upstream arm** — the fence refuses before the flip |
| the COUNTED-AS-ALIVE sites (TS-2, TS-4, TS-11, TS-13, TS-14, TS-27, TS-30, TS-32) | the status value changes liveness computations | unchanged — a fenced row is still TERMINATED, which every liveness computation already reads as dead |

**⇒ THE FENCE'S CORRECTNESS MUST NOT DEPEND ON ANY TERMINAL SET.** This is doc 04's **MUST-STOP finding 1** (`:244`): *"No single 'add `superseded` to the terminal set' edit fences the system. Terminal membership AUTHORISES A FLIP at `is_terminal_revival` (`instance_messaging.py:3365-3375`) / the manager revive write (`manager.py:13205-13235`), so adding it REVIVES the fenced row; three distinct set shapes are needed (SKIP / FLIP / COUNTED-AS-ALIVE)."* And doc 04's §3.4 spells out the trap at the code level: the SAME predicate both identifies a terminal row AND authorises the flip to RUNNING (`:95-99`) — *"Adding `superseded` to this tuple would REVIVE the fenced row, not fence it. The fence requires a SEPARATE, EARLIER predicate that REFUSES the enqueue before the prelude runs."*

**The three set shapes doc 04 names** (`:102`), carried here as the reason the fence is NOT a set edit: see §3.1.1 above — that is the single home for the SKIP-shaped / FLIP-shaped / COUNTED-AS-ALIVE classification (census sites are labelled `TS-n` there). **This plan's fence needs NONE of the three edits, because the fence is not a status.**

**The corrected census (doc 04 §3.0–§3.2, U7):** **35 shadow/divergent sites (TS-2…TS-36) + 1 canonical (TS-1) + ~26 canonical-importing sites** — the earlier "24-row" and "5 shadow + 1 divergent" counts were **different populations and are NOT comparable**. Doc 04 §D-9 adds six further instance-status sets absent from the earlier census (`message_processing_pipeline.py:119-125`, `midflight_qa.py:85-100` (two), `report_delivery_recovery.py:491-498`, `job_queue_service.py:162-167`, `scheduler.py:1528-1532`, and the FE `instance-node.model.ts:80-92`). **This census is the hazard inventory for a STATUS-based design; under this plan it is the inventory of places the fence must be CONSULTED, not edited.** (Doc 04 §B22's (TS-22) `_TERMINAL_REARM_STATUSES` at `daemon/services/child_reports.py:517-521` is one that this plan's fence must cover by consultation — the report-rearm path would otherwise treat a fenced root as non-terminal and re-arm its report Task.)

### 8.2 Verdict: **ADDITIVE + REVERSIBLE, record shape chosen on CAPACITY** (clarification 1)

**Verified: `instance_ops_audit` CANNOT carry the FULL record as first-class columns.** The capacity evaluation below reports, for each of the seven fields the design needs, whether the ledger carries it cleanly, only-in-JSONB, or not at all.

| # | field the design needs | ledger column | fits? | notes |
|---|---|---|---|---|
| (a) | act kind | `action` (free Text) | **CLEAN** | free text, no enum; `ACTION_TERMINATE` is a constant (`repository.py:66-68`) |
| (b) | predecessor instance id | `target` (Text, NOT NULL) | **CLEAN** | single column, indexed (`idx_instance_ops_audit_target`) |
| (b) | successor instance id | — (no column) | **MISSING — only-in-JSONB** | no first-class home; must ride `after_snapshot`/`before_snapshot` JSONB, or misuse `confirmed_target_id` (which means named-target confirmation, a different concept) |
| (c) | binding key (`source_id`, `external_user_id`) | — (no column) | **MISSING — only-in-JSONB** | no first-class home; must ride JSONB |
| (d) | LIST of released handles | `after_snapshot` (JSONB) | **JSONB only** | a list is a natural JSONB payload, never a column |
| (e) | in-flight vs done | `outcome` (free Text, 5-value convention) | **CLEAN** | `pending`/`committed`/`refused`/`error`/`previewed` |
| (f) | user-origin provenance | `provenance_class`/`provenance_depth`/`root_source`/`root_message_id`/`confirmed_target_id` | **CLEAN** | all present (`models.py:154-173`) |
| (g) | typed refusal reason | `error_message` (free Text) | **JSONB/free-text only** | no typed-reason column; the token rides `error_message` + JSONB |

**⇒ The ledger's capacity is PARTIAL.** It carries (a), (b-predecessor), (e), (f) cleanly; (d) and (g) are legitimately JSONB payloads; but (b-successor) and (c) have **no first-class home at all**. Forcing them into JSONB would make the two most important routing facts (who replaced whom, on which binding) un-indexable and un-queryable — exactly the blind spot this feature exists to close.

**⇒ THE CLEAN SPLIT (explicitly sanctioned by clarification 1).** Two tables, each owning what it is good at:

- **`instance_ops_audit` (the LEDGER) keeps the ACT rows** — who / when / provenance / verdict / refusal text: `created_by_instance_id`, `created_by_agent_id`, `created_at`, `action`, `target` (= predecessor), `reason`, `dry_run`, `outcome`, `provenance_class`/`provenance_depth`/`root_source`/`root_message_id`/`confirmed_target_id`, `error_message`, `preview_run_id`, `before_snapshot`/`after_snapshot`. It answers "was an act performed, by whom, with what verdict".
- **A DEDICATED supersession table (the STATE MACHINE + HANDLE LIST)** keeps the two ids, the binding key, the released-handle list, in-flight-vs-done: `predecessor_instance_id`, `successor_instance_id`, `binding_source_id`, `binding_external_user_id`, `released_handles` (JSONB list), `status`, plus `created_at`/`settled_at`. **⇒ THE TABLE IS NAMED `instance_supersessions` (§8.5).** **⇒ THE STATUS VOCABULARY IS THREE VALUES: `pending` | `committed` | `error`** — **not four.** A **refused** act writes **no tombstone** (the refusal — kill switch OFF, protected target, no provenance — is decided *before* the tombstone write, and the standing-duty skip writes no row in this table at all: it is a **ledger-only** act) ⇒ keeping an unwritable member inside a CHECK-enforced vocabulary is a bug magnet; **`refused` belongs to the LEDGER's act row (`outcome="refused"`), never to the state machine.** **⇒ THE FENCE IS ROW EXISTENCE, NOT STATUS MEMBERSHIP** — `error` MUST fence, because if the reconcile settles a supersession to `error` (a permanently-failing handle) the tombstone is still durable: the predecessor is still superseded, and unfencing on a release failure would re-open the leak exactly when the operator is least able to see it. It answers "which instance replaced which, on which binding, with which handles released, and is it still in flight".

**Who reads what:** the fence reads the DEDICATED table (by `predecessor_instance_id`, indexed) for the fenced predicate and the successor id; the reconcile reads it (by `status='pending'`) for its work list; the per-instance read surface (§6.5.1) joins the ledger (act/provenance/verdict) with the dedicated table (the two ids + binding + handles). The ledger's `target` stays the predecessor for backwards compatibility with the existing readers (`count_pending`, `latest_for_target`).

**RECOMMENDATION: the SPLIT.** Reasons, in order:
1. **Capacity, not migration count, is the deciding criterion** (clarification 1). The ledger cannot carry (b-successor) and (c) as first-class columns; JSONB-only would defeat the feature's whole point (queryable routing facts).
2. **The split is clean and auditable** — each table has one job; the ledger already has the act/provenance/verdict machinery; the dedicated table gets the state machine + handle list without contorting either.
3. **Additive + reversible** (D15) — one new `daemon/migrations/versions/*.sql` file, PG migrates at boot via `SQLModel.metadata.create_all` (the maintenance-console precedent, `manager.py:530-546`); no edits to `instances`, no edits to `instance_ops_audit`.
4. **No record completeness is traded for a clean line** — the dedicated table carries the full record as first-class columns.

**⇒ The earlier draft's no-migration conclusion is SUPERSEDED.** The live recommendation reads: **additive + reversible, with the record shape chosen on capacity**. The migration count is not a constraint; record completeness is.

The record's JSON shape (the `before_snapshot`/`after_snapshot` contract on the LEDGER, for the act/provenance/verdict side — the house precedent is `_row_is_protected` reading `snapshot.get("protected")`, `repository.py:412-417`):

```
before_snapshot (ledger) = {
  "status": "<the predecessor's status at T>",
  "protected": true|false,
  "binding_key": "<the chat binding>",          # mirror of the dedicated table's binding cols
  "successor_instance_id": "<S>",                # mirror of the dedicated table's successor col
  "released_handles": [ "<handle_kind>", ... ],  # mirror of the dedicated table's handle list
  "skipped": false,
  "skip_reason": null
}
```

The dedicated table carries the same fields as **first-class columns** (the authoritative copy); the JSON mirrors are the ledger's audit view.

### 8.3 The Tier-2 write-ahead, against the house precedent

The house's Tier-2 contract is DECLARED, not silently de-coupled (`daemon/repositories/instance_ops/models.py:9-27`):
- **Tier 1 — true same-transaction**: `write_audit_and_act(session, …, act=Callable[[Session], None])` (`repository.py:88-152`) — the caller owns the session, so the act and the row commit together or neither (`:112-116`).
- **Tier 2 — write-ahead**: INSERT the row FIRST with `outcome="pending"` and the full intent, run the act, then UPDATE to `"committed"`/`"error"`; a crash mid-act leaves a durable `pending` row (`models.py:18-24`; the writer `repository.py:157-203`).

**⇒ The supersession act is Tier-2, NOT Tier-1.** Rationale, from the code: the supersession act spans **several subsystems** (the instance row, the source/mapping tables, the dependency bus, the job queue) — it has **no single transaction to join**, exactly the case `models.py:18-21` names for `instance_nudge`/`instance_answer`/`instance_dismiss`/`instance_reclaim`/`instance_mark(park)`. A Tier-1 implementation would be impossible without one transaction spanning all of them.

**The precedent to copy verbatim** — `daemon/tools/instance_ops.py:1527-1551`:
```
row_id = audit.write_audit_ahead(action=..., target=..., reason=..., before={...})   # :1530
try:
    result = await <the act>                                                              # :1539
except Exception as exc:                                                                  # :1543
    # AC-9b: the row is deliberately LEFT at "pending" — an unexpected mid-act
    # failure has an UNKNOWN outcome (the act may have partially happened), and
    # "pending" is the honest unknown-outcome state the reconciliation surface
    # surfaces.                                                          # :1544-1547
    return _error(...)
audit.settle_audit(row_id, "committed", after={...})                                     # :1551
```
**The `except` arm's discipline is the whole point** (`:1544-1547`): a mid-act failure leaves the row at `pending` — the honest unknown-outcome state — and **§9's reconcile is what heals it**. `settle_audit` itself is best-effort and never raises (`repository.py:205-239`: a settle failure is logged and the row stays `pending`, `:233-239`).

**A `pending` row IS expressible in-flight** — `outcome="pending"` is one of the five (`repository.py:62`), and the model docstring names it: "`pending` (Tier-2 write-ahead)" (`models.py:74-75`).

### 8.4 The husk-ledger alternative — and why it is REJECTED (a new-kind ask, not reuse)

The design caution's "reuse the husk-ledger convention" is **NOT reuse**. The husk ledger's `kind` vocabulary is **CLOSED and CHECK-ENFORCED IN TWO PLACES**:
1. `HUSK_LEDGER_KINDS: tuple[str, ...]` — 8 values (`observed, loss, redispatched, nudged, notified, retired, refused, terminalized`) at `daemon/repositories/husk_recovery/models.py:62-71`, with the header comment "Closed vocabulary — module-local … Keep byte-equivalent to the two CHECK constraints in the migration" (`:58-61`);
2. the model's `CheckConstraint` `ck_husk_recovery_kind` (`models.py:115-118`);
3. **the mirrored DDL CHECK** in `daemon/migrations/versions/20261128_132500_create_husk_recovery_ledger.sql:52`.

The file header states the vocabulary is "FAIL-CLOSED at the storage layer and both sides must be kept in sync" (`.sql:11-14`).

**⇒ A supersede kind on that ledger is a NEW-KIND ASK requiring THREE edits in ONE change:** (i) the tuple `HUSK_LEDGER_KINDS` (`models.py:62-71`), (ii) the model `CheckConstraint` (`models.py:115-118`), (iii) the `.sql` file's mirrored CHECK (`20261128_132500_create_husk_recovery_ledger.sql:52`).

**And it still does not fit.** The husk ledger is **EVENT-shaped** ("One row per event", `.sql:9`) and has **NO in-flight state machine**: there is deliberately **no update or delete method** (`daemon/repositories/husk_recovery/repository.py:19-20`). An intent-with-no-terminal-row is expressible only by (a) adding a new kind and using the free-text `outcome`/`action`/`detail` columns (no CHECK; `intent_kind` exists to carry a typed reason on the row — `models.py:164-167`), or (b) losing the intent/terminal pairing the reconcile needs.

**⇒ THIS PLAN CHOOSES THE INSTANCE-OPS AUDIT FAMILY — the ledger (`instance_ops_audit`) for the ACT rows plus a DEDICATED supersession table for the state machine + handle list (§8.2/§8.5) — and REJECTS the husk ledger.** Reasons, in order:
1. **The leader's direction is explicit** — the instance-ops audit family, Tier-2 write-ahead, **not a new `InstanceStatus` member** (this also CLOSES doc 04's Q-E, whose wording offered the ledger ALONE versus a new husk-shaped ledger; clarification 1's answer is the ledger PLUS a dedicated table).
2. `instance_ops_audit` **already has the in-flight state machine** (`pending` is one of the five outcomes, `repository.py:62`) and the settle path (`:205-239`); the husk ledger has neither.
3. The husk ledger's vocabulary is CLOSED and CHECK-enforced ⇒ a supersede kind is a 3-edit vocabulary change to a table whose header says the vocabulary is "FAIL-CLOSED at the storage layer" — a far larger blast radius than an additive row in an already-open-vocabulary table.
4. `instance_ops_audit` already carries the actor, the target, the reason, the provenance and the JSON snapshots — the supersede record needs all of them, all present (`models.py:111-178`).
5. **The action name is free text** (`repository.py:66-68`), so the supersede act row needs **no schema change to the ledger at all** (the dedicated table's own columns are the additive surface, §8.5).

**The tension the design caution flagged is therefore RESOLVED IN FAVOUR OF THE THIRD SURFACE.** (The three surfaces the front door named — instance-ops audit ledger / board / mission-job row — are the *board-facing* surfaces; the husk ledger was a fourth. This plan lands on the instance-ops audit ledger, which is the front door's FIRST option. **No board row and no mission-job row is created.**)

### 8.5 The DEDICATED supersession table — the chosen shape: **`instance_supersessions`** (NOW proposed)

**Because `instance_ops_audit` was found NOT to carry the FULL record (§8.2's capacity evaluation: the SUCCESSOR instance id and the BINDING KEY have no first-class home), the dedicated table IS the chosen shape — and its name, its status vocabulary, its fence rule and its indexes are now FIXED:**

```sql
CREATE TABLE IF NOT EXISTS instance_supersessions (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    settled_at TEXT,
    predecessor_instance_id TEXT NOT NULL,
    successor_instance_id TEXT NOT NULL,     -- Shape A: S is minted BEFORE the tombstone
    binding_source_id TEXT NOT NULL,
    binding_external_user_id TEXT NOT NULL,
    released_handles TEXT,                    -- JSON list on SQLite / JSONB on PG (JSONBType)
    forwarded_chat_rows INTEGER NOT NULL DEFAULT 0,  -- count of pre-T queued CHAT rows forwarded to S (P-17(B)/(C))
    status TEXT NOT NULL,                     -- pending | committed | error   (THREE values)
    CHECK (status IN ('pending','committed','error'))
);
CREATE INDEX IF NOT EXISTS idx_instance_supersessions_pred
    ON instance_supersessions (predecessor_instance_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_instance_supersessions_pred_pending
    ON instance_supersessions (predecessor_instance_id) WHERE status='pending';
CREATE INDEX IF NOT EXISTS idx_instance_supersessions_pending
    ON instance_supersessions (status, created_at) WHERE status='pending';
```

**THE THREE RULES THIS SHAPE ENCODES:**
1. **THE FENCE IS ROW EXISTENCE** — a row for the predecessor fences it, whatever the status (`pending` = in flight, `committed` = happened, `error` = happened with a permanently-failing handle named in the ledger's `error_message` — **still fenced**).
2. **THE PARTIAL UNIQUE INDEX `(predecessor_instance_id) WHERE status='pending'` IS THE IDEMPOTENCY + CONCURRENCY GUARD** (§2.4, D-28): two in-flight tombstones for one predecessor are impossible; a concurrent second `/new` hits the violation and must **re-read** (join the in-flight supersede or refuse loudly) — **the loser re-reads, never overwrites** (§2.2's CAS).
3. **THE STATUS CHECK IS MIRRORED MODEL-SIDE, BYTE-IDENTICALLY** (`CheckConstraint` in the SQLModel — the husk-ledger precedent `daemon/repositories/husk_recovery/models.py:115-118` + its `.sql:52`, **with the model↔DDL equivalence pin**).

**Model file:** `daemon/repositories/supersession/models.py` — one SQLModel class per table, `__tablename__`, TEXT columns, `JSONBType` for JSON, `CheckConstraint` for closed vocabularies mirrored byte-for-byte into the `.sql` CHECK, explicit `Index(...)` declarations, an `__all__` export list (the model template is `daemon/repositories/husk_recovery/models.py:50-55`; the audit template is `daemon/repositories/instance_ops/models.py:50-182`); **registered in the manager's late-import block** (precedent `daemon/manager.py:1276-1281`) **before** `SQLModel.metadata.create_all` at `:1291`. **The mirrored model carries `forwarded_chat_rows` too** (DDL `:1278`, `INTEGER NOT NULL DEFAULT 0` — the P-17(B)/(C) count written by `settle`/`write_ahead`, `:1348-1349`).
- **Migration file shape** (two accepted naming forms — `YYYYMMDD_NNNNNN_<verb>_<object>.sql` with a 6-digit sequence, e.g. `20261212_000001_create_live_view_interactive_views.sql`, and `YYYYMMDD_HHMMSS_<verb>_<object>.sql`, e.g. `20261128_132500_create_husk_recovery_ledger.sql`; doc 03 §Q5.2):

```
-- Migration: create the <table> table
--           (what lives here, in prose)
-- Created: <YYYY-MM-DD>
--
-- DUAL-DRIVER NOTES: SQLite (this file) is the canonical DDL;
-- PostgreSQL gets the table from SQLModel.metadata.create_all with
-- the model as the canonical source. Every string column is TEXT
-- (never VARCHAR); JSON-shaped columns are TEXT on SQLite and JSONB
-- on PG via the shared JSONBType. No FOREIGN KEY (rollback-inert).
--
-- EVERY CREATE CARRIES IF NOT EXISTS (mandatory).
--
-- ROLLBACK POSTURE: additive only. DOWN drops the indexes and then
-- the table, in reverse order. No semicolon in any TRAILING
-- (inline) comment: the runner strips only full-line comments.

-- UP

CREATE TABLE IF NOT EXISTS <table> (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    ... TEXT columns ...
    ... TEXT for JSON on SQLite / JSONB on PG ...
    ... CHECK (<closed vocabulary>) ...
);
CREATE INDEX IF NOT EXISTS ... ON <table> (...);

-- DOWN

DROP INDEX IF EXISTS ...;
DROP TABLE IF EXISTS <table>;
```

  (the file shape above is copied from the husk ledger file, `20261128_132500_create_husk_recovery_ledger.sql:1-86`, the fullest recent new-table example per doc 03 §Q5.2)
- **Additive-only rules:** every CREATE carries `IF NOT EXISTS` (mandatory — `create_all` may have run first); every string column is `TEXT` (never `VARCHAR`); ISO-8601 `TEXT` timestamps; JSON-shaped columns `TEXT` on SQLite / `JSONB` on PG via `JSONBType`; **no FOREIGN KEY** (rollback-inert); additive-only; a `DOWN` section that drops the indexes then the table; **no semicolon in any trailing inline comment** (the runner strips only full-line comments — `.sql:42-43`).
- **Version-prefix uniqueness:** `daemon/migrations/runner.py:29-46` raises `DuplicateMigrationVersionError` when two files claim the same version prefix — "two files sharing one version prefix contend for the same ledger row … each pair deadlocking a fresh SQLite boot on the ledger's PRIMARY KEY" (`:35-45`). The check runs inside `discover_migrations`, **before any migration is applied** (`:36-39`), so a broken tree can never leave a half-applied schema. The plan picks a non-colliding prefix by construction: `YYYYMMDD_HHMMSS` to the second (the husk ledger's shape), which cannot collide with a 6-digit-sequence prefix because the two shapes differ at the underscore position.

**⇒ §8's outcome: ONE new `.sql` migration file is created by this feature** (additive + reversible), carrying the dedicated supersession table. The ledger keeps the act rows; the dedicated table keeps the state machine + handle list. No edits to `instances`. No edits to `instance_ops_audit`. No `daemon/config.py` edit. The migration file count moves from 152 to 153.

**⇒ Q-D (doc 04's migration naming/ordering hazard) — AND WHAT IT MEANS HERE.** Q-D asks: "Will this lane add a migration file? If yes, naming/ordering vs the 3 in-flight ones (langgraph-checkpoint-perf, learning-engine ×3, sync-subagent-starvation-phase1) — all NEW files, CONFLICT-LIKELY on ordering/filenames" (`04-…:262`; the merge-surface row `R8 daemon/migrations/versions/**` = CONFLICT-LIKELY, `:203`). **This lane now adds ONE migration file ⇒ the hazard DOES materialise for this lane.** The prefix must be checked against those three refs' filenames before committing; the `R8` region becomes CONFLICT-LIKELY for this lane's diff. **If the dedicated table is dropped (capacity re-evaluation favours the ledger-only shape), the hazard does not materialise.**

### 8.6 Repository readers and the dedicated table's repository (schema + readers)

The schema addition is the dedicated table (§8.5). The repository additions are: **the dedicated table's readers** (by `predecessor_instance_id`, by `status='pending'`) **AND** the existing ledger readers — no other table, no other column, no migration beyond §8.5's single `.sql`:

| function | file | purpose |
|---|---|---|
| `get_for_predecessor(*, predecessor_instance_id)` | `daemon/repositories/supersession/repository.py` (NEW) | **the fence's read** (§3.1) — the indexed point read by `predecessor_instance_id`; returns the row (or `None`) |
| `list_pending(*, limit)` | same | the reconcile's work list (§9.1) — the `status='pending'` scan (the partial index covers it) |
| `settle(*, id, status, released_handles, forwarded_chat_rows, settled_at)` | same | the settle write (`pending → committed`/`error`) |
| `write_ahead(*, predecessor, successor, binding_source_id, binding_external_user_id, forwarded_chat_rows)` | same | the Tier-2 write-ahead insert (`status='pending'`) |
| `list_pending_for_action(*, action)` | `daemon/repositories/instance_ops/repository.py` (NEW methods) | the ledger's reconcile-side read (§9) |
| `latest_for_target(*, target, action)` | same | the ledger's act-side mirror of the fence read (§6.5) |
| `list_for_target(*, target, limit)` | same | the per-instance audit trail (§6.5) |
| `ACTION_SUPERSEDE = "instance_supersede"` | same (module constant beside `ACTION_TERMINATE` `:68`) | the action name — a constant, not an enum |
| `forwarded_chat_rows` | same (a column on every reader's returned row; written by `settle` / `write_ahead` `:1348-1349`) | the P-17(B)/(C) forwarded-rows count (DDL `:1278`) — part of the read surface so the reconcile and the audit can report it |

**The house reader style to copy:** the `notify_audit` per-target readers (`daemon/repositories/notify_audit/repository.py:177-196`, `:198-229`) — a `select(...)` with an explicit predicate, a `with Session(self._engine)` block, and `session.exec(stmt)`. The `instance_ops_audit` readers that already exist are **defensive and return safe defaults** (`repository.py:382-388` — a read failure logs and returns `0`; `:399-404` — returns `None`). **The new readers MUST be defensive in the same way** — **but note the asymmetry the fence needs: the *fence's* read must NOT fail open** ⇒ the fence's caller distinguishes "no record" from "read failed" — the `SupersessionReadError` of §3.1's O-1 contract, carrying the `supersession-read-failed` token. **This is O-1 — now CLOSED by §3.1 + §7.6.**

---

## 9. The reconcile

### 9.1 The JOB

The reconcile heals a **crash between the tombstone and the releases**: the Tier-2 `pending` row is written (the tombstone — the durable record that the predecessor IS superseded), then the daemon dies **before** the release handles are released and before the row is settled. On restart, the predecessor is **fenced** (the record is there) but its **wake handles are still live** (the message queue rows, the mapping row, the job watches, the bus watchers, the deferred schedule rows are still armed) ⇒ the Emperor's cost defect survives a crash.

**The reconcile's job, precisely — FOUR STEPS, not three:**

1. **FIND** every row in the **DEDICATED supersession table** (`instance_supersessions`, §8.5) with `status="pending"` (the authoritative work list — the `instance_ops_audit` act row is its act-side mirror; via §8.6's `list_pending`).
2. **Complete the P-SCOPED TEARDOWN** for its `predecessor_instance_id` — **status → `TERMINATED` + the cancel** (§2.9's P-scoped stop; §2.6's P-scoped teardown, WITHOUT the child cascade). **⚠ THIS STEP WAS MISSING AND IT IS THE CRASH-WINDOW HEAL: without it a crash between the tombstone and the teardown leaves P **RUNNING-but-fenced** — and the zombie reaper's scan (`daemon/repositories/instance/repository.py:2664`, `status NOT IN (terminal_csv)`) **CAN** then select it ⇒ `terminate_instance` ⇒ **child cascade ⇒ D8 violated** (§3 row B25; architect §4.3).
2b. **IDEMPOTENT CAS RE-POINT from the record** — read `successor_instance_id` + the binding key from the `instance_supersessions` row; if a successor exists, re-point `instance_mappings` to S via `repoint_instance_mapping(source_id=binding_source_id, external_user_id=binding_external_user_id, new_agent_instance_id=successor_instance_id, expected_predecessor_instance_id=predecessor_instance_id)` (the CAS on the expected predecessor — §2.2). If the CAS matches 0 rows (Phase 2 already re-pointed, or the auto-heal won) ⇒ **re-read** and treat "already re-pointed to S" as success; **the loser re-reads, never overwrites**. If NO successor exists — the only reachable case is **S's row hard-deleted** (husk/retired row, observable via the instance repository) — ⇒ **FAIL LOUD with the §3.7 typed refusal `SupersededBindingRefusal`** (house precedent `BoundCallerRefusal`, `daemon/sources/mapper.py:90-130`): the registry catches it by type and performs an explicit `adapter.send(...)` with §2.10(b)'s product string; **NO mapping delete** (`delete_instance_mapping` is refused on this path — §2.2; the re-point is a CAS, not a delete). THEN settle. **Crash window pinned both ways (S3):** (a) **crash BEFORE the re-point** — the binding still names the fenced predecessor; the reconcile re-runs step 2b and re-points (or clears) it; **the user sees an explicit refusal / loud error until the reconcile lands, never silence**; (b) **crash BEFORE the releases** — the predecessor is fenced but its handles are still armed; the reconcile re-runs step 2b (idempotent no-op if already re-pointed) then step 3; **the user sees the refusal (no turn) but no wake, no spend, no LLM call**. **One test per direction**, each naming what the reconcile does and what the user sees.
3. **Re-run the release set** for its `predecessor_instance_id` — **idempotently** (D11: retried by the boot reconcile / next tick, **never silent**) — **in the corrected order R5 → R13 → R2/R14** (§4.2).
4. **SETTLE** the row: `"committed"` if the release completed; `"error"` if it cannot complete (with `error_message` naming the failing handle kind). **A `pending` row is never left pending forever** (§9.10).

**⇒ THE FOURTH STEP IS NOT OPTIONAL.** §9.3's "completes the termination + the release" and P-13(c) both promise it; **the body wins** (POK `plan-body-ledger-agreement`) — and the earlier three-step job is **SUPERSEDED**. **P-4's property ("after the boot half, the released-handle receipt is complete") does NOT require the row to be TERMINATED — so P-4 passes even with P left RUNNING. That was a real hole; the four-step job closes it, and B25's "never selected" claim is corrected with it (§3 row B25).**

### 9.2 The STRUCTURAL FACT — the reconcile MUST key on the RECORD (three independent reasons)

**Reason 1 — NO boot pass touches a TERMINATED instance.** The predecessor's row stays TERMINATED (leader direction 2), and the entire boot-recovery surface is status-scoped to NON-terminal states:
- `boot_consistency_reconciler` and `auto_continue_boot_pass` select **`status='running'` only**;
- the husk lane's candidates are `idle ∧ version == 1 ∧ ¬∃message ∧ ¬∃task` (`daemon/repositories/instance/repository.py:184-204`, `never_dispatched_state_expr()`);
- the stale-pause sweep is **PAUSED + age**;
- the message-queue retry re-drive **skips TERMINAL**.

⇒ **A superseded (TERMINATED) predecessor is INVISIBLE to the entire boot-recovery surface.** **No boot pass will ever find a superseded instance by status.** This is the strongest argument for the record-keyed reconcile: the only durable thing that names a superseded instance is the audit row.

**Reason 2 — NOTHING re-binds `instance_mappings` at boot.** The mapping row is **INERT across restarts** — no boot pass re-points it, and the mapper's target resolution is **existence-only, STATUS-BLIND, and FAILS OPEN** on a read error (`daemon/sources/mapper.py:248-294`, `_mapping_instance_exists` at `:248`; the resolution returns `mapping["agent_instance_id"]` at `:477`). ⇒ **after a restart a mapping can still point at a superseded instance.** The mapping's release (§4's released set) is therefore part of the reconcile's job, not a one-shot.

**Reason 3 — there is no supersession column and no supersession vocabulary anywhere.** The `Instance` model (`daemon/repositories/instance/models.py:47-126`) has **no supersession column** — the full field list is `instance_id, project_id, agent_id, agent_dir, agent_name, agent_tag, parent_id, status, instance_metadata, version, last_activity_at, boot_re_drive_at, created_at, updated_at, paused_at, attestation_denied_count, completion_gate_escalated` (doc 01 §Q3.11(c), `:911-917`, VERIFIED at this tip). The `dispatch_intent` vocabulary has no supersession kind/reason (`daemon/services/dispatch_intent.py:42-62`).

**⇒ The reconcile's key is: `instance_supersessions` rows with `status="pending"`** (§8.5's dedicated table — the authoritative work list, indexed by the partial index `(status, created_at) WHERE status='pending'`). **The `instance_ops_audit` act row is its act-side MIRROR** (`action="instance_supersede"`, `target=P`, `outcome="pending"`) — the ledger answers "who did this act, with what provenance and verdict"; the dedicated table answers "which instance replaced which, on which binding, and is it still in flight". **⇒ §8.6's `list_pending` on the dedicated table is a prerequisite** — the ledger's existing `count_pending()` (`daemon/repositories/instance_ops/repository.py:374-388`) can only COUNT pending rows, never ENUMERATE the work list.

**⇒ AND THE FENCE'S CORRECTNESS MUST NOT DEPEND ON ANY TERMINAL SET** (doc 04's MUST-STOP finding 1, `:244`; §8.1 above). The fence is a **REFUSAL PREDICATE evaluated BEFORE the flip** at `daemon/services/instance_messaging.py:3362-3377` (doc 04 B21 (TS-21) — the FLIP-shaped trap: `is_terminal_revival` at `:3365-3370` AUTHORISES `instance.status = RUNNING.value` at `:3375`) and before the manager's revive write at `daemon/manager.py:13230-13250` (doc 04 B15 (TS-15) — the same guard-tuple/write-tuple trap at `:13205-13212` vs `:13230-13235`). **No terminal set is edited anywhere by this lane.**

### 9.3 The swallowed-terminate-failure case — the record must be written BEFORE the terminate

**The `/new` choreography, as the code actually orders it** (`daemon/sources/registry.py`):
1. `force_new` is read from the message metadata (`:1249`) and the command (`:1250`);
2. `existing_mapping = get_instance_mapping(source_id, msg.external_user_id)` (`:1254`);
3. if a mapping exists: **`delete_instance_mapping(mapping_id)` FIRST** (`:1258`) — the log line is "🗑️ Deleted existing mapping for /new" (`:1259-1262`);
4. **THEN** `await self._manager.terminate_instance(old_instance_id)` (`:1265`), wrapped in a `try/except` whose failure is **SWALLOWED** into a `logger.warning` (`:1267-1268`);
5. **LATER** the successor is created and mapped: `mapper.get_or_create_instance(...)` (`:1321`).

**⇒ The ordering is: delete mapping → terminate → create successor mapping.** Therefore:

- **There is NO window in which the successor consumes the binding while the predecessor is still alive** (the mapping is deleted *before* the terminate, and the successor's mapping is written *after* it). That half of the sibling's finding is **confirmed by the code**.
- **BUT the inverse window is REAL and WORSE: the predecessor can be ALIVE and UN-MAPPED.** If `terminate_instance` throws at `:1265`, the exception is swallowed at `:1267-1268`, the predecessor is **never terminated**, and it is **already unmapped** (`:1258` ran first) ⇒ it becomes an **orphan that is still consuming resources and is invisible to the binding**, and **no record exists** to fence it.

**⇒ THE PLAN'S ORDERING CONSEQUENCE (normative):** the supersession record is written **BEFORE** the terminate, and the terminate itself becomes a step of the supersession ACT (inside the Tier-2 write-ahead), so that:
- a terminate that throws ⇒ the act raises ⇒ the row stays `pending` (`daemon/tools/instance_ops.py:1544-1547`) ⇒ **the reconcile finds it and completes the termination + the release**;
- the predecessor is **fenced** the moment the record is written, so even an unfinished release cannot admit a turn.

**This is the strongest single argument for the record-first (Tier-2) design** — stronger than "the record is the fence", because it is the difference between "the failure is invisible" and "the failure is a durable `pending` row a reconcile heals".

**⇒ The concurrent `/new` case (no idempotency key).** The ONLY duplicate-suppression on the inbound path is the **external-message-id spool check** (`daemon/sources/registry.py:1192-1220`: `spool_inbound` returns `"dedup"` for an already-committed delivery `:1203-1214`). Two DIFFERENT `/new` commands carry different message ids ⇒ **both proceed.** And critically: **a second `/new` that races the first finds NO mapping at `:1254`** (the first already deleted it at `:1258`) ⇒ **the entire `if existing_mapping:` block at `:1255-1268` is SKIPPED ⇒ the terminate leg NEVER RUNS for the second `/new`** ⇒ the first `/new`'s successor is created, mapped, and **never terminated by the racing `/new`**, while two successors race on a **last-writer-wins upsert** of the mapping.

**⇒ Consequence: a racing `/new` can leave a predecessor ALIVE, UN-MAPPED and UN-TERMINATED, with NO record.** The plan's answer has two halves:
1. **the supersession act must not depend on finding a mapping** — it must also cover the case "the binding's current instance was already re-pointed but never terminated" ⇒ the act must be **reconcilable from the record**, and the record must be written **before** the terminate;
2. **the release set must include "the predecessor that the racing `/new` skipped"** — which the reconcile can only find via the RECORD ⇒ **the record is the only handle.** ⇒ **§9's P-13/P-14 properties (§10) are the proof.**

**⇒ §9's obligation to §2:** the `/new` choreography's stamp-site adjudication is **§2's** scope (a sibling). §9 states only the consequence §9 depends on: **the supersession act writes the record BEFORE the terminate, and the terminate is a step of that act.**

### 9.4 The stale park tombstone — the reconcile must CLEAR it, never RELEASE it

**Park is ORTHOGONAL to supersession, and nothing clears the tombstone at terminate or at `/new`.** The question-pause tombstone is `instances.metadata["question_paused"] = {"deliberate": true, "cleared_at": "<iso>"}` — the key constant is `QUESTION_PAUSED_MARKER_METADATA_KEY = "question_paused"` (`daemon/services/question_pause_set.py:125`; the writer `mark_deliberate_pause_override` `:618-665`, payload at `:645-648`). It is **metadata + the `paused` status + the `paused_at` column — never its own status value** (`:621-629`). The **TOMBSTONE, not absence, is what the release defers on** (`:630-637`): a tombstone means "a deliberate pause owns this instance" ⇒ the release leaves it parked and does NOT re-arm its turn; an ABSENT marker means "the marker write failed" ⇒ the release stays FAIL-OPEN. The release predicate is `is_deliberate_pause_override` (`:697-699`).

**⇒ A superseded instance can carry a STALE PARK TOMBSTONE today.** That matters because the release path is a **WAKE**: `release_question_paused_set` (`:1250`) → `unpause_instance_after_question_pause` (`:859`) — whose docstring states the wake step plainly: *"**Wake** — the status flip alone never completes a turn: a `waiting_children` target goes through `resume_processing_job(silent=True)`, whose WC branch enqueues a REAL wake turn (`route_outcome=b2_wc_wake`); a target that owns a PAUSED turn is routed through `resume_processing_job` (PAUSED → PENDING + the graph re-arm)"* (`:879-888`).

**⇒ THE RECONCILE'S RULE ON THE TOMBSTONE — two-part and precise:**
1. **The reconcile MUST CLEAR the tombstone** on a superseded instance (`set_metadata` with the tombstone removed / `cleared_at` stamped) — because a stale tombstone keeps the instance "deliberately parked", which suppresses its own release path and leaves a wake-shaped artefact attached to a dead instance.
2. **The reconcile MUST NOT RELEASE it** — releasing it (`release_question_paused_set` → `unpause_instance_after_question_pause`) **ENQUEUES A WAKE** (`:879-888`) ⇒ releasing a superseded instance would **start the very turn the fence forbids**. The reconcile **clears**, it never **releases**.

**⇒ There is a SECOND, unrelated "park"** — the derived S3 predicate `PARK(parent) = count_fulfillable_pending_for_target(parent) > 0` (`daemon/services/dependency_bus.py:454`), which is **service-layer only, no row**. The reconcile MUST NOT touch it (there is nothing to touch) — but it MUST NOT confuse it with the tombstone. **Two vocabularies, one word.** (Doc 01 §Q4.1 already separates them; the reconcile follows that separation.)

**⇒ Why the tombstone matters to the reconcile's KEY.** The tombstone lives in `instances.metadata` — a JSON blob, not a queryable column. It is NOT how the reconcile finds pending rows (the record does). But it IS a release-side artefact the release set must clear, and it is a **wake-shaped** one, so it must be on the reconcile's release list (with the cleared-receipt counted under the `instance_metadata` handle kind, or a new handle kind — **O-15**).

### 9.5 The holes the reconcile must NOT step into — four named hazards

**These are NOT the reconcile's to fix (each belongs to §4's released set or to a sibling lane), but the reconcile's RELEASE must not assume the world is safe, and §10 must test each.**

**(a) U2 — the husk lane's redispatch never names an instance.** `daemon/services/husk_recovery.py:1591-1597` (the redispatch arm) names a **schedule execution** (`execution_id = schedule_key`), calling `adapter.redrive_execution(execution_id)` at `:1610-1613`. The fire lands on an instance via the adapter's **REUSE-mode resolution**: `_is_instance_active` (`daemon/sources/adapters/scheduler.py:1477-1534`) reads the mapping (`:1503-1506`), reads the instance (`:1517`), and computes `is_active = instance.status in (RUNNING, WAITING, WAITING_CHILDREN)` (`:1528-1532`) ⇒ **a superseded row is NOT active ⇒ the reuse path treats it as REUSABLE ⇒ the fire is re-dispatched INTO the superseded row ⇒ the enqueue prelude flips it to RUNNING** (`instance_messaging.py:3365-3377`). ⇒ **THE FENCE MUST BE ENFORCED AT THE REUSE-RESOLUTION AND THE ENQUEUE-PRELUDE SITES, NOT AT THE HUSK LANE.** (A `/new`-superseded chat instance whose mapping was DELETED is not reachable this way — **the re-point/delete matters**, which is why `instance_mappings` is in the release set.)

**(b) U4 — the schedule-fire supervisor re-drives through BOTH legs.** The selection (`daemon/repositories/source/repository.py:2208-2223`) is keyed on `ScheduleExecution` with **NO `instances` join**; the ONLY instance-status gate is the dead-lineage veto `_DEAD_INSTANCE_STATUSES = ("terminated", "error", "failed")` at `daemon/services/scheduled_fire_supervisor.py:86` (used `:779-797`; note `completed` is deliberately absent). The re-drive's instance leg hits the **F2 liveness gate** at `daemon/manager.py:16346-16351` (`if live_status is not None and live_status in (TERMINATED, COMPLETED, ERROR, FAILED)`) — a fenced row is TERMINATED ⇒ **the F2 gate DOES fire** under this plan (unlike doc 04's status-based scenario). The instance-less leg hits the scheduler's deferrable-target busy set. ⇒ **THE SUPERVISOR REDRIVES; IT DOES NOT REFUSE.** **The fence must be consulted at the re-drive's dispatch point, and the release set must cancel the deferred execution rows** (§5's `schedule_executions` handle kind).

**(c) D-3 — the husk lane's terminalize gate, and the CORRECTION to doc 04.** `daemon/services/husk_recovery.py:375` reads `instance_status not in ("terminated", "failed", "error", "cancelled")` — a **non-canonical 4-member set** with **`cancelled` INSTEAD OF `completed`** — and it gates the class-4 classification `ZOMBIE_TERMINALIZE_TO_MATCH` (`:376-378`), whose act is `terminalize` (the lane's declared `acts` include it, `daemon/services/husk_recovery.py:295`).
**Doc 04's D-3 (`:229`) states: "a fenced row is not in it ⇒ the husk lane may TERMINATE a fenced row."** **Under THIS PLAN that reasoning does NOT hold, and the correction is load-bearing:** the fence **keeps the row TERMINATED** (leader direction 2), and **`"terminated"` IS in that tuple** ⇒ the condition `instance_status not in ("terminated", …)` is **FALSE** for a fenced row ⇒ the class-4 terminalize classification is **REFUSED** ⇒ **the husk lane cannot terminalize a fenced row.**
**⇒ The residual is NOT the terminalize gate; it is (i) the tuple's non-canonical shape (it omits `completed`) and (ii) the CANDIDATE selection, which is `idle ∧ version == 1 ∧ ¬∃message ∧ ¬∃task` (`daemon/repositories/instance/repository.py:184-204`) — a fenced row is TERMINATED ⇒ not `idle` ⇒ never a candidate.** **⇒ Under this plan the husk lane structurally CANNOT reach a fenced row.** The plan still must **TEST** that (P-11), because the safety is a consequence of two facts (status stays TERMINATED + the candidate predicate) and either could change.

**(d) D-7 / D-8 — the zombie reaper's TOCTOU guard is broader than the scan it guards, and it FAILS OPEN.** `daemon/services/job_queue_service.py:2379` calls `self._has_live_work(zid)` as a "C3: TOCTOU re-check" (`:2375-2378`). Its docstring says the JobItem probe is `find_jobs_by_instance`, "which already filters on `ACTIVE_ADMISSION_STATES`" (`:2805-2811`) — i.e. it has **NO defer-lane self-shield exemption**, whereas the scan's anti-join (`daemon/repositories/instance/repository.py:2677-2681`: `jqi.admission_state = 'active' OR jq.queue_type IS NULL OR jq.queue_type != 'defer'`) **explicitly exempts** the instance's OWN queued defer-lane rows (the WS4 self-shield). ⇒ **an instance with ONLY a queued defer-lane row is SELECTED by the scan but SKIPPED by the TOCTOU guard — the two predicates disagree.** And `_has_live_work` **fails OPEN** on probe error: *"if the instance manager or any required repository is unavailable, returns `False` so the reaper falls through to `terminate_instance`"* (`:2836-2841`) ⇒ **a transient DB error during the TOCTOU re-check turns a shielded instance into a TERMINATED one.**
**⇒ This is a "leave a superseded instance alone" hazard AND a D11 (failure-visibility) case.** **The reconcile MUST NOT rely on the reaper to leave a fenced row alone** — the reaper can terminate a row it should have shielded. The plan's stance: **the fenced row's protection comes from the FENCE (the record), not from the reaper's guard** — and P-12 must test that the fence still refuses a turn on a row the reaper terminated, i.e. **the fence's protection survives the reaper's fail-open.**

### 9.6 U6 — a superseded row does not block project deletion (Emperor-facing)

`daemon/repositories/project/repository.py:1431-1436` builds the **non-terminal set that blocks deletion**: `{RUNNING, PAUSED, QUEUED, WAITING_CHILDREN}` — it **omits `idle` and `waiting`** (doc 04 §U6 / §B32's (TS-32) hand-written set). ⇒ **a superseded row does NOT block project deletion; it is treated as deletable.** That is **UNAFFECTED** by this plan's fence (the row is TERMINATED ⇒ not in the set ⇒ deletable — the same as any TERMINATED row today).

**⇒ RAISE AS AN EMPEROR-FACING DECISION with a recommendation.** The question is not technical: **should a superseded-but-not-yet-released instance block a project deletion?** Today the answer is "no" (it is TERMINATED), and the fence's release may not have run yet (§9.1's `pending` window). **RECOMMENDATION: leave the behaviour UNCHANGED (a superseded row does not block deletion) — because (i) the row is TERMINATED and the instance is genuinely dead from the user's perspective; (ii) blocking deletion on a `pending` release would make a crashed release a project-deletion lockout; (iii) the released handles are keyed by instance, not by project, so project deletion does not resurrect a superseded instance.** **The residual to state plainly: a project deletion during the `pending` window leaves the release's handles to be released by the reconcile, which keys on the record — so the handles still get released after the project is gone.** ⇒ **This is an OPEN for the Emperor's ruling (O-16), and the plan does NOT change `project/repository.py`.**

### 9.7 Registration on the P4 engine

**The P4 block** — `daemon/api.py:4417-4620` — is ONE contiguous try/except-guarded block whose header states: "DORMANT POSTURE (CS-1): N observer specs registered (execute_fn withheld), zero executables … Off the readyz-green critical path (D4.3: after init_dependency_bus and the readiness refresher task creation). A failure logs WARNING and boot CONTINUES." (`:4418-4425`).

**The exact sequence in the block (verified anchors):**

| anchor | what |
|---|---|
| `daemon/api.py:4429` | `try:` — the whole P4 block |
| `:4430-4447` | imports (`build_observer_specs`, `describe_use_engine_flags`, `run_boot_pass`; `EngineService`; `DependencyRef`, `assert_dependencies_resolvable`; `EngineSwitchResolver`; `EngineRegistry`; `EngineWatchdog`, `make_direct_db_rearm`; `EngineRepository`; `set_event_sink`) |
| `:4449-4464` | `_engine_cfg = config.engine` + `EngineRepository(manager.engine)` + `EngineRegistry(_engine_repo)` + `EngineSwitchResolver(resolver=os.environ.get)` + `EngineService(..., switch_resolver=_engine_switch)` |
| `:4467` | `_observer_specs = build_observer_specs(config)` (N dormant observer specs — `daemon/services/engine/boot.py:188-243`; `execute_fn` withheld, "dispatch is structurally impossible" `:193-194`) |
| `:4471-4481` | `_native_specs: list = []`; husk import `{build_husk_recovery_spec, compose_boot_specs, build_husk_recovery_executor}`; `_native_specs = build_husk_recovery_spec(config)`; `_all_specs = compose_boot_specs(_observer_specs, _native_specs)` |
| `:4483-4491` | `async def _husk_registration_pass(): for _spec in _native_specs: await _engine_registry.aregister(_spec)` then `await run_boot_pass(_husk_registration_pass(), float(_engine_cfg.boot_pass_deadline_seconds), "husk_recovery_registration")` — **the pass is DEADLINED** |
| `:4495-4512` | `def _get_manager(): return manager` (**the manager is LATE-BOUND via a getter, never captured at wiring time**, `:4502-4506`); `_engine_svc.set_executor("husk-recovery", build_husk_recovery_executor(main_loop=asyncio.get_running_loop(), manager_getter=_get_manager))`; `_engine_svc.set_dependencies("husk-recovery", [DependencyRef(label="manager", getter=_get_manager)])` |
| `:4517-4520` | `except Exception` — **fail-soft**: logs ERROR, resets `_native_specs = []`, `_all_specs = _observer_specs` |
| `:4524-4533` | the observer registration pass, ALSO deadlined via `run_boot_pass(..., "engine_registration")` |
| `:4544-4568` | the orphan-watcher PILOT (executor + dependency, late-bound `get_dependency_bus`) |
| `:4570-4587` | `assert_dependencies_resolvable([(_spec, _engine_svc.get_dependencies(_spec.id)) for _spec in _all_specs])` |
| `:4590` | `set_event_sink(_engine_svc.ingest_event)` |
| `:4594-4600` | `await _engine_svc.start()` + `EngineWatchdog(...).start()` |
| `:4603-4604` | `app.state.engine_service = ...` |

`EngineRegistry.aregister` is the NATIVE coroutine (`daemon/services/engine/registry.py:176`; the docstring `:196-213`).

**⇒ The supersession reconcile registers INSIDE the P4 block, as a SIBLING of the husk lane's fail-soft try/except.** It does **not** create a second engine block, does **not** create a second `EngineService`, and does **not** add an observer row to `CONTINUITY_JOBS` (`daemon/services/engine/estate.py:67`, 12 frozen rows) — a genuinely NEW lane is engine-native (`daemon/services/engine/boot.py:197-198`'s rule; doc 03 §Q2.5's verdict).

**The spec builder's module path and the two exported functions** (the house shape — `daemon/services/husk_recovery.py:272` `build_husk_recovery_spec(config) -> list[Any]` and its executor builder; the runbook gate G3's rule, `docs/runbooks/husk-recovery-lane.md:123`):

```
daemon/services/supersession_reconcile.py          # NEW — engine-native lane
    build_supersession_reconcile_spec(config) -> list[JobSpec]
    build_supersession_reconcile_executor(*, main_loop, manager_getter) -> Callable
```

**`build_supersession_reconcile_spec` — the shape, copied from `daemon/services/husk_recovery.py:272-315`:**
- `ServiceMeta(service_tag="supersession-reconcile", category="reconciler", module_info="daemon.services.supersession_reconcile", description=..., metadata={...})` — the husk shape `:285-298`.
- `JobSpec(id="supersession-reconcile", meta=meta, trigger=IntervalTrigger(seconds=..., jitter_seconds=30, first_tick_kind="delayed", first_tick_offset_seconds=120), max_runtime_s=..., timeout_policy="cancel", concurrency_class="DB_OFFLOAD", priority=6, retry_max=0, kill_switch_key="SERVICES_SUPERSESSION_RECONCILE_USE_ENGINE")` — the husk shape `:299-314`.
- **The cadence knob MUST come from `config.services` WITHOUT editing `daemon/config.py`.** The husk precedent reads it defensively: `getattr(getattr(config, "services", None), "husk_recovery_interval_seconds", None)` then a `config["services"][...]` fallback then the recorded default `300` (`husk_recovery.py:277-283`). **The supersession lane uses the same defensive read with a DIFFERENT attribute name** — which will not exist ⇒ it resolves to the recorded default.
- **`kill_switch_key` naming:** the engine's per-job kill switch is env-based and tick-time (`daemon/services/engine/killswitch.py:98-110` `job_killed`; the resolver is injected at `daemon/api.py:4452` as `os.environ.get` and consulted at tick time with no caching — `daemon/api.py:4458-4462`). The house naming convention is derived from the service tag: `f"SERVICES_{row.service_tag.upper().replace('-', '_')}_USE_ENGINE"` (`daemon/services/engine/boot.py:210-212`). ⇒ **`kill_switch_key="SERVICES_SUPERSESSION_RECONCILE_USE_ENGINE"`.**
- **ABSENT POLARITY, stated explicitly (doc 03 §Q3.5's warning):** absent per-job key ⇒ **"not killed"** — `killswitch.py:100-105` (`if not kill_switch_key: return False`; `raw = self.resolver(...)`; `if raw is None: # absent per-job key => no switch active => not killed; return False`) ⇒ **the reconcile is ACTIVE when the key is absent.** (Note the contrast with the §7 switch: an unreadable env value is `KILL_SWITCHED` — `killswitch.py:107-109` — whereas an ABSENT one is not. The spec's docstring must declare which polarity the supersession reconcile uses.)

**The registration call sequence (this lane's addition to `daemon/api.py`), mirroring `:4471-4520` exactly:**

```
# inside the P4 block's try, immediately after the husk lane's block
_supersede_specs: list = []
try:
    from daemon.services.supersession_reconcile import (
        build_supersession_reconcile_spec,
        build_supersession_reconcile_executor,
    )
    _supersede_specs = build_supersession_reconcile_spec(config)
    _all_specs = compose_boot_specs(_all_specs, _supersede_specs)

    async def _supersede_registration_pass():
        for _spec in _supersede_specs:
            await _engine_registry.aregister(_spec)

    await run_boot_pass(                      # DEADLINED — same wrapper as :4487-4491
        _supersede_registration_pass(),
        float(_engine_cfg.boot_pass_deadline_seconds),
        "supersession_reconcile_registration",
    )

    def _get_manager_for_supersede():        # LATE-BOUND getter — same shape as :4495-4496
        return manager

    _engine_svc.set_executor(
        "supersession-reconcile",
        build_supersession_reconcile_executor(
            main_loop=asyncio.get_running_loop(),
            manager_getter=_get_manager_for_supersede,
        ),
    )
    _engine_svc.set_dependencies(
        "supersession-reconcile",
        [DependencyRef(label="manager", getter=_get_manager_for_supersede)],
    )
except Exception as _exc:                   # fail-soft — the house's W-6 posture (:4517-4520)
    logger.error("supersession-reconcile registration failed: %s", _exc)
    _supersede_specs = []
```

**The `daemon/api.py` touch is ONE registration block** — it stays inside the P4 block, so `assert_dependencies_resolvable` (`:4570-4587`) covers the new spec automatically (it iterates `_all_specs`, which this block extends).

### 9.8 The BOOT HALF — a sibling try/except-guarded awaited lifespan block

The reconcile needs **two** halves:
- the **engine half** (the periodic tick, §9.7) — inside the P4 block;
- the **boot half** (a ONE-SHOT at startup) — a sibling try/except-guarded **awaited** lifespan block.

**Placement (verified anchors):** the boot order is `load_config` → settings boot-apply → manager → `setup_worker_pool` → upgrade-journal sweep boot reconcile → **BootConsistency reconciler** (`daemon/api.py:4300-4315`) → **STALE-PAUSE SWEEP** (`daemon/api.py:4316-4350`, awaited DIRECTLY on the lifespan loop — "never bridges a coroutine onto the loop it is running on" `:4321-4324`; skipped when `config.services.stale_pause_sweep_enabled` is false `:4328-4331`; never raises ⇒ the periodic tick retries `:4345-4350`) → `upgrade_journal_sweep.start()` (`:4357`) → **wedge-capture watchdog start** (`:4377-4404`) → `app.state.upgrade_journal_sweep` (`:4405`) → **P4 ENGINE BLOCK** (`:4417`).

⇒ **The boot half is placed in the `:4357-:4416` window** — AFTER the stale-pause pass (`:4316-4350`) and BEFORE the P4 block (`:4417`). Its shape is the stale-pause shape:

```
try:
    from daemon.services.supersession_reconcile import sweep_pending_supersessions
    result = await sweep_pending_supersessions(manager, boot_epoch=get_boot_epoch())
    logger.info("Supersession reconcile boot sweep: %s", result)
except Exception as supersede_exc:   # noqa: BLE001 — never wedge; the periodic tick retries
    logger.warning(
        "Supersession reconcile boot sweep failed (the periodic tick will retry): %s",
        supersede_exc,
    )
```

**It never raises** — a failure here leaves the pending rows to the periodic tick (the stale-pause precedent, `:4345-4350`).

**Why the boot half is NEEDED, not optional.** §9.2 Reason 1: **no boot pass will ever find a superseded instance by status** (they are all `running`-scoped or `idle`-scoped or `PAUSED`-scoped). ⇒ the ONLY thing that can heal a crashed supersession at boot is the **record-keyed** sweep. Without it, a crashed supersession is healed only at the next periodic tick — and if the daemon never restarts again, that is up to the cadence away. **The boot half is the mechanism that makes the invariant "no turn on a superseded instance" hold from the first moment after a crash**, because the fence reads the record and the record is written before the act (§9.3).

**⇒ THE CADENCE — CONCRETE: 300 s.** The proposal is **300 s**, the husk lane's recorded default (`daemon/services/husk_recovery.py:277-283`). **The rationale that settles it:** every crash of the daemon is followed by a boot, and the boot half runs **before the engine starts** ⇒ **the crash-recovery latency is zero, not 300 s.** The cadence therefore governs only a **mid-life** reconcile failure (the tick itself erroring), and 300 s is the house's recorded default for a sibling recovery lane. **The knob stays a defensive `config.services` read with the recorded default, so §3/§4 can later expose a real config field WITHOUT editing `daemon/config.py` in this lane.** (Whether the knob SHOULD become a real `ServicesConfig` field is §3/§4's call — the shape here does not foreclose it.)

### 9.9 Off-limits — the two old shapes

**By convention + POK (not by a code prohibition), a NEW service does NOT use:** hand-wired `asyncio.create_task` sweep services, and `MaintenanceService.register`.

- POK rule `polling-core-01-new-services-on-the-new-core` (audience: both, active): "New services go on the NEW central polling/event core, never the old architecture. When an old service is updated, move it to the new core if that can be done safely. If a root cause involves the new core, report it by name."
- **OLD A** — `daemon/services/watch_reconcile_sweep.py:186-209` `start()` → `self._task = asyncio.create_task(self._run(), name="WatchReconcileSweepService")` (`:202-204`). The reviewer-recognizable tell is the `asyncio.create_task` in a `start()`.
- **OLD B** — `daemon/services/maintenance.py:522-539` `class MaintenanceService` → `service.register("my_job", min_interval_hours=1.0, execute_fn=my_coro)` (`:537`). The tell is the `min_interval_hours` + `execute_fn` registration.
- Both are **LIVE today as legacy owners**, not banned APIs.
- **⇒ The engine-native shape is mandatory for this lane:** `JobSpec` from `build_supersession_reconcile_spec(config)` → `await EngineRegistry.aregister(spec)` → `EngineService.set_executor(job_id, fn)` → `set_dependencies(job_id, [DependencyRef(...)])`.

### 9.10 What the reconcile does with a `pending` row that never settles — and idempotent release

**The three outcomes of a `pending` row at reconcile time:**

| case | detection | reconcile action | the row becomes |
|---|---|---|---|
| **the act never ran** (crash before the release) | `status="pending"`, `created_at` older than the tick, and the release receipt (`released_handles`) shows **no** released handles | **complete the P-scoped teardown** (step 2, §9.1) **then** re-run the release set **idempotently** (every releaser is idempotent by construction — the house's wired releasers are `DELETE ... WHERE instance_id` / a guarded state CAS) | `committed` |
| **the act partially ran** | `status="pending"` and the receipt shows **some** handles released | **complete the P-scoped teardown** (idempotent: an already-TERMINATED row is a no-op) **then** re-run the release set — the already-released handles are no-ops | `committed` |
| **the target is gone / the release cannot complete** | the instance row is absent, or a releaser raises on every attempt | log ERROR naming the failing handle kind; set `error_message` | `error` — **and the row STILL FENCES** (the fence is row existence, §8.2/§8.5) |

**A `pending` row that never settles is NOT left pending forever.** The reconcile settles it on every pass: `committed` (the release completed) or `error` (it cannot). The `pending` row is therefore bounded in life by the reconcile's cadence — plus the house's existing aggregate surface (`audit_pending` `instance_read.py:2580-2593`) which would show a rising count if the reconcile were broken.

**Idempotency (D11: "retried by the boot reconcile / next tick, never silent").** The release set is re-run on **every** reconcile pass for every `pending` row. Each releaser must be idempotent:
- `message_queue` → `delete_by_instance` (`daemon/repositories/message_queue/repository.py:1342-1348`, a `sql_delete(...).where(MessageQueue.instance_id == instance_id)`) — idempotent.
- `task` → `DELETE FROM task WHERE instance_id` (`daemon/services/instance_lifecycle.py:5817-5820`) — idempotent.
- `job_queue_items` → `UPDATE job_queue_items SET admission_state='done', ...` (`:5757-5774`) — idempotent (a terminal `done` stays `done`).
- `job_locks` → `DELETE FROM job_locks WHERE instance_id` (`:5791-5794`) — idempotent.
- `job_watchers` → `remove_all_watches_for_instance` (`daemon/repositories/job_queue/watcher_repository.py:259-272`) — idempotent.
- `dependency_watchers` UP → `bus.fire_for_terminated_target` (`daemon/services/instance_lifecycle.py:397`) — a guarded `PENDING → FIRED` transition (the bus's `transition_state` is a WHERE-guarded CAS, `daemon/services/dependency_bus.py:1634-1699`) — idempotent (a `FIRED` row is not re-fired).
- `dependency_watchers` DOWN → `bus.cancel_for_target` (`:577`) — a guarded `PENDING → CANCELLED` CAS — idempotent.
- the **NOT-WIRED** releasers (`report_injections`, `instance_mappings`, the schedule rows, `chatroom_members`, `stored_watches`, the mission rows, and **the park tombstone**, §9.4 — doc 01 §Q6.1's "NO" / "EXISTS, NOT WIRED" rows) need **new** releaser functions. **Those functions are §5's / §3's scope; this plan names them as the reconcile's dependency list, not as its own files** (§11).

**"Never silent" is a testable property:** every reconcile pass that touches a `pending` row writes **one** audit-visible receipt — the row's `after_snapshot` gains the released-handle list, and the released-handle counter (M2) is incremented **per handle kind**. A pass that releases nothing and changes nothing is a no-op and is not logged at INFO.

### 9.11 D15 standing constraints

- **New periodic reconcile runs on the NEW central polling/event core** (POK rule `polling-core-01-new-services-on-the-new-core`, wi-942c1844), never the old architecture — §9.7/§9.9 confirm the P4-engine placement (`daemon/api.py:4417-4620`) is the engine-native shape (`JobSpec` → `EngineRegistry.aregister` → `EngineService.set_executor` → `set_dependencies`), NOT hand-wired `asyncio.create_task` (OLD A) or `MaintenanceService.register` (OLD B). §9's P4-engine placement satisfies the polling-core rule.
- **No new Linux/systemd/`/proc` assumptions in daemon logic** (wi-5eff5f84) — the reconcile reads no `/proc`, no systemd state, no platform-specific paths; it keys on Postgres rows only.
- **Schema additive + reversible only** — the only schema touch is **§8.5's ONE new migration** (the DEDICATED supersession table; additive + reversible, no destructive DDL); neither `instances` nor `instance_ops_audit` is edited.
- **Postgres is the durable tier** — the `pending` supersede record lives in Postgres (the DEDICATED supersession table, with its `instance_ops_audit` act-row mirror); RAM is never the source of truth (D1).

## 10. Tests

### 10.1 The house conventions this section inherits (cited by NAME, never by a drifting line)

| convention | source | what it binds here |
|---|---|---|
| **A/B regression** | doc 03 §Q7.6 | a pin is **RED at base, GREEN at head** |
| **mutation evidence** | doc 03 §Q7.5's "Mutation → test table" + doc 03 §Q7.6 | mutation legs run on a **throwaway clone** (`git clone --shared <worktree> "$(mktemp -d)"/repo`), **line-level edits only**, restored with `git checkout --`, proven by `git status --porcelain` EMPTY **and** `git hash-object` == `git rev-parse HEAD:<path>` |
| **disk fence** | doc 03 §Q7.6.0 (verbatim, binding) | the tester's A/B legs need throwaway trees; the fences are **carried in-script** |
| **registered-test-pack regime** | doc 03 §Q7.5 | `.agents/tester/PACKS.md` is **append-only**; "a pack that is not registered is not gate-verifiable"; "a dir-glob is NOT a registration" |
| **pack script contract** | doc 03 §Q7.5 | per-variable DB/env scrub (**never** the `env -u POSTGRES_*` glob), `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` **pinned explicitly** (never `env -u`d), `PYTHONDONTWRITEBYTECODE=1`, a **non-volatile** scratch root, `PYTHONPATH="$PWD"`, `PYTHON_BIN` overridable, **SERIAL** run mode, printed `RESULT: PASS` + rc=0 |
| **pin a stable identity** | POK `pin-01-cite-by-name-not-line` | cite by **NAME + assertion text**, never a drifting position; pin a shared artefact by its **BLOB id**, never a commit id; **WRITE the pin only AFTER the target's last edit**; state the **PROPERTY**, not a count |
| **no tautologies** | POK `pin-01-no-tautological-assert` | an always-true assert (`X or True`) is **dead code** — it cannot cause a false RED but misleads the next reader. **Scan the new pin file for tautologies pre-ship; delete, do not substitute.** |
| **forbidden-token pins** | POK `pin-02-forbidden-token-whole` | a pin proving "the forbidden token must never appear" must keep it **WHOLE** in the fixture (limit ≥ token length) **AND scan its prefix** — a smaller cap makes the full-pattern assertion vacuous |
| **body vs ledger** | POK `plan-body-ledger-agreement` | a plan's ledger can assert FIXED while the **BODY** still gates on the old predicate. **Diff body vs ledger every cycle: body wins**; predicate strings must match **character-for-character** — no marker-grep check detects this mismatch |
| **pytest layout** | doc 03 §Q7.1 | `tests/unit/test_<area>_<subject>.py`; the default `addopts` excludes integration + postgres + slow + conformance (`pyproject.toml:105`) |
| **SQLite lane** | doc 03 §Q7.2 | the default lane is SQLite; PACKS rows state *"In-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT"*; the PG lane is opt-in via `-m postgres` |
| **SQLite vs PG note for THIS lane** | — | the supersede record is JSONB-on-PG / JSON-on-SQLite (`JSONBType`) ⇒ the **PG lane is where the JSONB round-trip is proven**; the SQLite lane proves the rest |
| **restart simulation** | doc 03 §Q7.4 | the house's patterns: `repo.clear_all(preserve_in_flight=True, boot_epoch=EPOCH)` etc. (`tests/unit/test_boot_discard_epoch_refusal.py:123`); the canonical reset seam is `daemon/checkpoint_metrics.py:1635 def reset_for_tests()` |

### 10.2 The PROPERTIES (not the relations)

**P-1 — Every entry surface refuses a superseded instance with a TYPED reason AND an audit row.**
For each surface in §3.3/§3.6's normative list (and each of the **14** `SUPERSEDE_REFUSAL_SURFACES` values, §6.2 — the vocabulary's ACTUAL enumerated length, B7): driving the surface at a superseded target produces (a) a refusal carrying the house envelope shape `Error: <label> REFUSED — reason=<token>: <message>` (`daemon/tools/instance_ops.py:259-261`) with the token `superseded-target-refused` (a **hyphen** token — the house's reason tokens are lowercase-hyphen: `protected-target-confirmation-required`, `confirmed-target-mismatch`, `no-user-provenance` at `instance_ops.py:211-213`; the read-error variant is `supersession-read-failed`, §3.4), and (b) **exactly one** `instance_ops_audit` row **ON THE TOOL/HTTP SURFACES ONLY** (§3.4 item 5) with the refusal recorded in the ledger's `refused` outcome (`write_refusal` `repository.py:284-323`); **internal fan-out produces NO row — a dropped record + a log line, COALESCED per `(instance, surface)` window, the bound pinned by `P-LOG-BOUND`** (§3.4 item 5). **The machine callers branch on the TYPE (`SupersededTargetRefused`), not on the string** (§3.4).
**The property is "no turn started AND a typed refusal AND (tool/HTTP only) an audit row"** — not "the right row count", which is a relation.

**P-2 — The NEGATIVE CONTROL: the same entry on a NON-superseded instance behaves EXACTLY as before.**
The contract is **doc 01's baseline column** — §Q2.0's choke-point observable legend `C1`–`C10` (`01-investigation-turn-start-surfaces.md:360-373`) plus the per-surface baseline column at `:375-585`. The test asserts every baseline observable is unchanged for a non-superseded instance:
`C1` the atomic trio (a `MessageQueue` row unconditionally, a `Task` row conditionally, a `MESSAGE_RECEIVED` event) · `C2` the status flip set and its **PAUSED exclusion** (`instance_messaging.py:3362-3377`) · `C3` the revive log line (`:3378-3383`) · `C4` the **unconditional** `last_activity_at`/`version` bump (`:3513-3516`) · `C5` the fresh-episode reset (`:3416-3452`, `:3504-3512`) · `C6` the return payload (`AsyncMessageResult(..., status="queued", ...)` — status is ALWAYS `"queued"`, `:3752-3772`) · `C7` the post-commit side-effect ORDER (SSE → title-gen → pool wake, `:3700-3703`/`:3707-3709`/`:3729-3732`) · `C8` the turn-start backstop (`:4706-4719`) · `C9` the `_revive_terminal_instance` row write (`daemon/manager.py:13230-13250`) · `C10` `original_source` write-once (`:4845-4864`) · and the **claim gate's exclusion of only PAUSED/TERMINATED** (`daemon/repositories/task/repository.py:4822-4823`).
**The negative control is mandatory and non-vacuous:** the same test must pass on the BASE tree (with the fence absent) — that is what makes it a control and not a restatement of the fence.

**P-3 — `/new` end-to-end.** Predecessor superseded ⇒ the binding routes **ONLY** to the successor ⇒ an event addressed to the predecessor produces **NO turn** ⇒ **after a daemon restart** still **NO turn**. (The restart leg uses the house's restart-simulation patterns — doc 03 §Q7.4; the durable record is what survives the restart, because `instance_ops_audit` is a DB table. §9.3's ordering makes the "still NO turn" leg meaningful even if the release never completed: the RECORD fences the target regardless.) **P-13 covers the failure variant.**

**P-4 — The boot reconcile heals a crash between the tombstone and the releases.** Simulate: write the `pending` row (Tier-2), release NOTHING, restart, run the boot half ⇒ the release set is applied and the row settles to `committed`; the property is **"after the boot half, the released-handle receipt is complete"** — not "the row says committed". **The boot half must run even though the instance is TERMINATED and therefore invisible to every other boot pass** (§9.2 Reason 1) — that is the point of the property. **P-4 now ALSO requires step 2b** (the idempotent CAS re-point from the record, §9.1): after the boot half, the binding names the successor (or is cleared), not the fenced predecessor — "the released-handle receipt is complete AND the binding is re-pointed" (S3).

**P-5 — The healers leave a superseded instance ALONE.** The husk-recovery lane, the zombie scan (`daemon/repositories/instance/repository.py:2555-2560`, `_build_zombie_scan_sql` — whose `NOT IN` terminal CSV would otherwise SELECT a fenced row, doc 04 §B3 (TS-3)), the boot-consistency reconciler, the stale-pause sweep, the report-delivery-recovery lane, the mission-strand healer: **none** may repair, re-dispatch, nudge, notify or flag a superseded instance as a wedge. The property is **"no healer acted on it"** — measured by the absence of any healer-side effect on the target. **P-11 and P-12 are the two specific holes inside this property.**
**⚠ THE STANDING-DUTY-vs-HUSK PRECEDENCE (explorer D / doc 04 D-2).** Doc 03's premise "a chat-created instance has no `dispatch_intent` stamp" appears **WRONG**: the registry mints an intent for EVERY inbound (`daemon/sources/registry.py:1308-1316`, `dispatch_intent=_mint_intent` at `:1328`), and `daemon/services/dispatch_intent.py:114-159` returns `kind="inbound-message"` for an ordinary inbound (only `force_new and command == "/new"` yields `"none-by-design"`); the husk detector's Gate 0 (`daemon/tools/instance_read.py:1739-1769`) returns `by_design="none"` for an ACTIONABLE kind (`:1763-1764`) and the exclusion at `:1834-1835` is `if by_design != "none":` ⇒ **a never-dispatched CHAT instance is NOT excluded from the husk list today; only `/new` instances are.** ⇒ **A `/new`-superseded CHAT instance IS eligible for the husk lane today.** ⇒ **The "dispatch_intent stamp separates a chat instance from a husk" separator DOES NOT EXIST — the only separator left is `instance_mappings` presence.** **This is the standing-duty-vs-husk precedence question and it belongs to §5** — but P-5 MUST cover it: the fence must hold for a chat instance that is ALSO husk-eligible, and the husk lane must not terminalize it (P-11).

**P-6 — N successive `/new` in one day all succeed, and the fleet terminate budget is untouched.** The budget rail: `count_committed_terminates` (`repository.py:328-345`, 3/24 h) and `count_committed_protected_terminates` (`:347-372`, 1/24 h for protected targets) count rows with `action == ACTION_TERMINATE` (`repository.py:68`). **⇒ The supersession must NOT use `action="instance_terminate"`, or it would consume the terminate budget.** The property: **N supersessions leave the terminate counters unchanged.** (This is a *reason* the action name is a distinct free-text constant, not the terminate action.) **P-6 MUST ALSO cover the CONCURRENT case** — see P-14.

**P-7 — The rolling one-shot + double-deferral fixture.** The schedule `c0b4320c-6184-486d-a4d6-ec10c498e176` — a re-armed `once` arm (the chain shape; its derived cadence is **weekly**, see §5.6 — the earlier draft's "hourly" was wrong) — was DEFERRED twice in two consecutive fires while the caller was busy (doc 01 §Q6.4's live fixture, `:1414-1415`; the deferral carrier is the SCHEDULE row's `source_configs.config` JSON keys `_defer_gen`/`_defer_message_id`/`_defer_count`/`_defer_since`, `daemon/sources/adapters/scheduler.py:1572-1589`, and the deferral branch is `scheduler.py:4048-4063`). The property: the fixture's **`deferred_count` is 1 then 2 on two consecutive fires**, and **a superseded instance's deferred delivery is released** (the deferred fire must not land on a fenced target). The deferral bookkeeping is NOT on the execution row — it is on the SCHEDULE row's JSON — so the release must touch the SCHEDULE row, not just `schedule_executions`.

**P-8 — The fence-ENUMERATION test (leader direction 4) — against the REGISTERED enumeration.** The test **enumerates** the entry surfaces from the CODE, so a new entry surface cannot be added un-fenced. **Shape (normative, per §3.6):** the test reads the **registered map module** `daemon/services/turn_start_surfaces.py` — the registry IS code, so the runtime and the test read the SAME list — and runs the **three-layer census** (L1 AST call-site census over `daemon/` + `plugins/`; L2 indirect-dispatch census — `getattr`-bound names and parameter-passed enqueues; L3 literal-string net). **Assertions:** every collected site is registered; every registered row is still present; every row's `fence_class` is in the closed vocabulary and its `reason` is non-empty; `graph.astream` resolves to exactly ONE site; `STATUS`/`RECORD` rows cite a specific exclusion/release token. **The property is "the enumeration is complete"** — a new surface that is neither registered nor exempted makes the test RED. **The exemption list must be part of the plan's ledger** (an exemption that is not tested is a silent hole).
**⇒ AND the enumeration test must assert the fence's INDEPENDENCE FROM EVERY TERMINAL SET (doc 04's MUST-STOP finding 1, `:244`).** Concretely, two properties:
- **(i) the fence predicate is a SEPARATE predicate, evaluated BEFORE the flip** — asserted structurally at `daemon/services/instance_messaging.py:3362-3377` (the refusal precedes the `is_terminal_revival` branch at `:3365-3375`) and at `daemon/manager.py:13230-13250` (the refusal precedes the row write);
- **(ii) NO terminal set is edited by this lane** — the test asserts that the canonical set (`daemon/constants.py:1061-1066`) still has exactly its 4 members, that the shadow sets doc 04 B2–B36 (TS-2…TS-36) enumerate are **unchanged**, and that a **mutation** which adds a member to any of those sets does **NOT** change the fence's behaviour (because the fence does not consult them). **This is the anti-tautology guard for the whole design**: if the fence ever starts depending on a terminal set, the property REDs.

**P-9 — The three NEGATIVE CONTROLS that must NOT break.**

| # | what must not change | where it is | why it is a control |
|---|---|---|---|
| N-1 | the **job-event notifier's CAS-claim** and the **lost-parent-wake** class | the board item `wi-c888fc93` (the enqueued nudge DID wake an idle root ~1 min later) | the fence must not change the CAS-claim's semantics or the lost-parent-wake behaviour |
| N-2 | the **`instance_ops.py:1698-1709` "no live graph task" discriminator** | `graph_task = getattr(manager, "_graph_tasks", {}).get(target_id)`; `if graph_task is not None and not graph_task.done():` ⇒ inject; `else:` ⇒ enqueue | the discriminator is **"is there a live graph task"**, **NOT "is the status terminal"** — a fence that keys on status would break this and vice-versa. The two must stay SEPARATE. |
| N-3 | the **claim gate**'s exclusion of **ONLY** PAUSED/TERMINATED | `daemon/repositories/task/repository.py:4822-4823` — `SELECT instance_id FROM instances WHERE status IN (:status_paused, :status_terminated)` | it must stay **DIFFERENT** from the wider auto-continue selector (`task/repository.py:1946-1959`, a 6-member set). If the fence widens the claim gate, the gate's own contract (a `COMPLETED` instance's Task IS claimable) changes — a behaviour change on non-superseded instances. |

**P-10 — The BOOT auto-continue surface passes G2, and must ALSO be fenced on its own.** `daemon/api.py:4231` → `continue_running_instances_after_restart(manager=manager, boot_epoch=get_boot_epoch())` → `daemon/services/auto_continue_boot_pass.py:461`; its candidate set is `daemon/repositories/task/repository.py:1927-1962` (the `Task.status == RUNNING` + `task_type.in_([PROCESS_MESSAGE, PROCESS_REPORT])` + `auto_continued_at` CAS + the **6-member** `Instance.status.in_([PAUSED, TERMINATED, COMPLETED, ERROR, FAILED, WAITING_CHILDREN])` exclusion at `:1946-1959`). **⚠ CORRECTION (the earlier draft's claim that this surface "does NOT pass through G1/G2/G3" was WRONG):** the pass schedules `_schedule_explicit_handle_resume` → `daemon/manager.py:16578`/`:17154` → `:17285` → `_process_message_with_tracking` ⇒ **IT DOES PASS G2** (the G2 funnel is the universal backstop — `cascade_resume` calls the funnel directly, bypassing enqueue, so G1 does not apply but **G2 does**). **⇒ It still needs its OWN fence on the CLAIMABILITY half** (the candidate set excludes PAUSED/TERMINATED but **not** RUNNING ⇒ a crash between the tombstone and P's status write leaves P RUNNING, which the selector would re-drive): the property is **"a superseded instance's RUNNING task is not auto-continued at boot"**. **The exclusion lands in the CALLER** (`auto_continue_boot_pass.py` / `boot_consistency_reconciler.py`) — `daemon/repositories/task/repository.py` stays **NO EDIT** (§11.3, C4).
**Note the tension with N-3**: the auto-continue selector is the WIDER 6-member set (`:1946-1959`); the claim gate is the NARROW 2-member set (`:4822-4823`). **They must stay different** — P-9/N-3 protects the claim gate; P-10 fences the auto-continue selector. **Neither edit may widen the other.**

**P-11 — The husk lane leaves a superseded instance ALONE (doc 04 D-3).** Assert two facts: (a) the husk lane's **candidate selection** never selects a fenced row — the predicate is `idle ∧ version == 1 ∧ ¬∃message ∧ ¬∃task` (`daemon/repositories/instance/repository.py:184-204`), and a fenced row is TERMINATED ⇒ not `idle`; and (b) the husk lane's **class-4 terminalize gate** (`daemon/services/husk_recovery.py:375`) refuses a fenced row — the tuple `("terminated", "failed", "error", "cancelled")` **contains `"terminated"`** ⇒ `instance_status not in (...)` is FALSE ⇒ the `ZOMBIE_TERMINALIZE_TO_MATCH` classification (`:376-378`) is not reached. **The property is "the husk lane produced NO act on the fenced row"** — and it must hold for a chat instance that is ALSO husk-eligible (P-5's D-2 precedence note). **The test must ALSO pin the row's status is TERMINATED** — because that is the fact both (a) and (b) rest on, and the fact the leader's direction 2 fixes.

**P-12 — The zombie reaper cannot terminate a superseded instance (doc 04 D-7 / D-8) — and the reaper's SELECTION consults the fence.** The reaper's guard `_has_live_work` (`daemon/services/job_queue_service.py:2379`) is **BROADER** than the scan it guards (no defer-lane self-shield, vs the scan's anti-join at `daemon/repositories/instance/repository.py:2677-2681`) and **FAILS OPEN** on a probe error (`:2836-2841`). ⇒ Assert: (a) **a fenced row is never selected by the zombie scan** — **two mechanisms, both required**: (i) the **reconcile's teardown re-run** (§9.1 step 2) puts the row at TERMINATED, so the scan's terminal CSV — doc 04 B3's `_TERMINAL_STATUSES_FOR_ZOMBIE_SCAN` at `daemon/repositories/instance/repository.py:2555-2560` — excludes it; **and** (ii) the **scan's selection consults the fence** (an ADDITIVE superseded exclusion, §3 row B25) so a row that is still **RUNNING-but-fenced** (the crash window) is never selected either; (b) **even if the reaper terminates the row** (the fail-open path), the **fence still refuses a turn on it** — the protection is the RECORD, not the reaper's guard; and (c) — **QUALIFIED (B-non-blocking-6): the reaper's own fix is OUT OF SCOPE (§15 item 8), so (c) is asserted as REPORTED-ONLY** — a transient probe error during the re-check does not turn a shielded instance into a terminated one, and the reaper's fail-open is **logged and counted**, not silent; (c) is a statement about what the FENCE guarantees on a still-terminated row, not a promise to fix the reaper's guard. **⚠ The two reaper defects (no self-shield exemption; fails OPEN on probe error) are REPORT-ONLY and OUT OF SCOPE for this lane (§15 item 8) — they are reported, NOT fixed here.**

**P-13 — The swallowed-terminate-failure path leaves a healable, fenced predecessor.** Drive `/new` with the terminate raising (the swallowed path, `daemon/sources/registry.py:1264-1268`). Assert: (a) the supersession record **exists** and is `pending` (written BEFORE the terminate — §9.3); (b) the predecessor is **fenced** (a turn attempt on it is refused with the typed reason); (c) the reconcile's boot half **heals it** — **the FOUR-step job (§9.1): FIND → complete the P-scoped teardown (the row reaches TERMINATED) → step 2b (idempotent CAS re-point from the record — the binding names the successor or the typed `SupersededBindingRefusal` (no delete — the S-row-hard-deleted branch)) → re-run the releases → SETTLE**; (d) the predecessor is **not left alive-and-unmapped-and-unfenced** — the failure is never silent; and (e) **the crash window is healed both ways (S3)**: (i) **crash BEFORE the re-point** — the binding still names the fenced predecessor; the reconcile re-runs step 2b and re-points it (no successor ⇒ the typed `SupersededBindingRefusal`, no delete); **the user sees an explicit refusal / loud error until the reconcile lands, never silence**; (ii) **crash BEFORE the releases** — the predecessor is fenced but its handles are still armed; the reconcile re-runs step 2b (idempotent no-op if already re-pointed) then step 3; **the user sees the refusal (no turn) but no wake, no spend, no LLM call**. **One test per direction.** **The property is "every failure mode leaves a durable, discoverable, healable state".**

**P-14 — The CONCURRENT `/new` (no idempotency key).** Assert: (a) two `/new` commands with DIFFERENT external message ids both proceed (the spool check at `registry.py:1192-1220` dedups only the same message id); (b) the second `/new`, finding **no mapping** at `:1254`, **skips the terminate leg entirely** — and the plan's supersession act still records the supersession of the instance it superseded, so that the skipped predecessor is **not** left alive-and-unfenced; (c) the two successors' mapping write is **last-writer-wins** and the fence holds for BOTH predecessors. **The property is "no racing `/new` leaves a predecessor alive, unfenced, and undiscoverable".** ⇒ **This property is the one that forces the record to be written BEFORE the terminate and to be reconcilable from the record alone** (§9.3).

**P-15 — The stale park tombstone is CLEARED, never RELEASED.** Assert: (a) a superseded instance carrying `instances.metadata["question_paused"] = {"deliberate": true, ...}` (`question_pause_set.py:125`, the writer `:618-665`) has the tombstone **cleared** by the supersession act / the reconcile; (b) the reconcile **never** calls `release_question_paused_set` (`:1250`) → `unpause_instance_after_question_pause` (`:859`) on a superseded instance — because that path **ENQUEUES A WAKE** (the docstring's wake step, `:879-888`) ⇒ **a release would start the very turn the fence forbids**; (c) the S3 derived park predicate (`daemon/services/dependency_bus.py:454`, service-layer only, no row) is **not** touched and **not confused** with the tombstone.

**P-16 — The two-leg schedule-fire redrive is refused (doc 04 U4).** Assert: (a) a scheduled fire whose reuse-mode resolution lands on a superseded row is **refused** at the **reuse-resolution** site (`daemon/sources/adapters/scheduler.py:1477-1534`, `is_active` at `:1528-1532`) — **not** at the husk lane (U2: the husk lane never names an instance; it names a schedule execution, `daemon/services/husk_recovery.py:1591-1613`); (b) the schedule-fire supervisor's **instance leg** is stopped by the **F2 liveness gate** (`daemon/manager.py:16346-16351`, which fires because a fenced row is TERMINATED) **and** the fence's own refusal is audited; (c) the **instance-less leg** does not deliver a deferred execution onto a fenced target (the `schedule_executions` release in §5's set). **The property is "no leg of the schedule-fire path delivers a turn onto a superseded row".**

**P-LOG-BOUND — the refusal log is BOUNDED (A3).** Property: on N consecutive refusals for one `(instance_id, surface)`, **at most 2 log lines per 60 s window — one at first refusal, one at window close** (the counter increments on EVERY refusal; a lazy close summary fires on the next refusal after expiry). Key construction is at the refusal site (not the audit writer); the clock is **monotonic, injectable**; the window is **tumbling 60 s anchored at the first refusal of each window**; the store is a **process-local (in-memory per-daemon) map — acceptable FOR LOG RATE-LIMITING ONLY and never a source of truth for the fence** (the fence reads the `instance_supersessions` record, never this store). **A3 settled: 2 lines per `(instance_id, surface)` per 60 s window — one at first refusal, one at window close.**

**P-ROSTER-INVISIBLE — the superseded instance is rendered in NO room roster and carries no working tag in any channel map.** (R3 amendments, C3.) Applies to both `/new`-superseded and explicitly retired instances. Property: after release, `list_members(room_id, active_only=True, include_working_tags=True)` has no row for P and `expand_tag_tokens(roster, ["tag:<t>"])` resolves zero carriers. **Reuse the existing `list_members` read — no new production surface.** **Three mutations (each RED at base / GREEN at head):**
- **leave_room no-op** → RED (membership never flips to `left`);
- **drop the ACTIVE filter** → RED (the roster still renders the superseded member);
- **drop the terminal blanking** → RED (the roster still renders its stale `working_tags`).
**Pins:** P-ROSTER-INVISIBLE (§10.2) + the mutation row in §10.3. **C1 consequence (§16 R3, Open 38, R16, CLARIFICATION 3):** the residue is a stale `working_tags` field on the instance row — no misroute, no wake, no spend. **Boundaries hold:** no new tags reader; `release_room_presence(instance_id)` stays Phase 5 (§11); the element stays OPEN until that function lands.

**P-17 — SILENTLY DROPPED USER MESSAGES == 0.** (WIDENED by the S2 review-revision — see binding conditions.) (A) A chat message arriving inside the two-phase window (tombstone written, binding not yet re-pointed) either REACHES THE SUCCESSOR (auto-heal) or surfaces an EXPLICIT ERROR to the user (loud fallback); the count of silently dropped user messages is EXACTLY ZERO. (B) **Pre-T queued CHAT rows** — durable `message_queue` rows that landed on P before T and were never consumed — are **FORWARDED / TRANSLATED to S** (the D7 exception: a queued chat message is a user DELIVERY, not an event subscription; D7 governs watches and schedules). They carry an explicit marker *"pre-supersession, from predecessor `<id>`, sent `<ts>`"* and keep their original order; the successor can ASK the user instead of assuming a stale request is live. **Zero extra LLM calls** — the marker rides the message's own context. (C) **The count of forwarded rows is part of the supersession record** (`forwarded_chat_rows` in `instance_supersessions`). (D) **Idempotent under repeated supersession**: a forwarded row is marked `forwarded_from_predecessor=<P>` (in the row's metadata) so a second supersede of S travels the rows on ONCE — never dropped, never duplicated. (E) **Machine-origin queued rows** (schedule fires, nudges, dependency-bus follow-ups, room routes, any machine source) are **RELEASED (dropped, logged, counted)** — NOT forwarded — per the source-classed refusal (§3.4, §4.4(d)). **Source class is by TRUE ORIGIN, never by `role`**: `role == "user"` is NOT a discriminator (the scheduler adapter stamps alarm fires as `role=user` — "source=scheduler ⇒ HUMAN"); the discriminator is the row's `source` column (`daemon/repositories/message_queue/models.py:64`), written unconditionally at the prelude (`daemon/services/instance_messaging.py:3169`), with chat ingress stamping `f"{source_id}:{external_user_id}"` (`daemon/sources/registry.py:1381`) and the scheduler stamping `"scheduler"` (`daemon/sources/adapters/scheduler.py:2698`, `:3644`). `injected_message`/`context_kind` are HumanMessage kwargs, not carriers. **The presentation enum `type` is NOT a discriminator either (alongside `role`).** **Rule: POSITIVE chat rule (source ∈ chat-adapter sources) + MACHINE allow-list (scheduler, nudge, dependency-bus, room, job-event, machine re-send) + UNCLASSIFIED DEFAULT that fails closed (unknown ⇒ drop + log + count — never forward on doubt).** **Test name:** `test_supersession_forward_source_class_by_origin` — a scheduler-stamped `role=user` row is DROPPED while a real chat row is FORWARDED. **Mutation:** remove the auto-heal-at-routing path (§2.10(c)) and the loud fallback (§2.10(b)) ⇒ the pin reddens (a message is swallowed); remove the forward step ⇒ pre-T chat messages are dropped ⇒ the pin reddens. The mirror case — a SCHEDULE FIRE landing in the same window — is REFUSED by the fence and SWEPT by the reconcile (drop + log + count is correct for machine-sourced triggers); that is a SEPARATE property, not this one. **The seam under test is §3.7's mapper auto-heal (`daemon/sources/mapper.py:248-294`; the resolution's return at `:477`) plus the §4 forward step.**

**P-18 — An arm re-bound to Q SURVIVES P's `/new` (B1).** An armed arm whose C1 binding names a DIFFERENT live instance Q (re-bound via `_reuse_alarm`, `daemon/tools/self_alarm.py:1322`, `:1376-1385`) is NOT cancelled by P's `/new`: R5's LIST is keyed on the C1 binding carrier (never the creator key) and each cancel is preceded by a **TOCTOU RE-RESOLVE** — if the arm's current bound instance ≠ P, the cancel is SKIPPED and a `not_released_rebound_to_other` receipt entry + counter is recorded (§4.1, §4.3). The property: **after P's `/new`, Q's arm is still armed and Q's standing duty is intact.** Assigned: `tests/unit/test_supersession_release.py` (§10.4, B10) + the `chat_bound_supersession_reconcile_unit_test` pack row.

**P-READ-LEVER — the read-error lever's behavioural pin (approver iteration 003).** With `INSTANCE_SUPERSESSION_READ_ERROR_MODE` **ABSENT** (the default), a fence-read error (a forced `SupersessionReadError`) **lets the turn proceed** — today's behaviour — and the read error is **COUNTED** (the `supersession-read-failed` counter fires) and audited; with `fail_closed` set (the operator OPT-IN), the same read error yields the **typed refusal** `supersession-read-failed` (never `superseded-target-refused`). The property: **the ABSENT resolution is NEUTRAL = `fail_open` (§7.6; D-52) — a DB read failure must not start refusing turns that used to run.** Assigned: `tests/unit/test_supersession_kill_switch.py` (§10.4) + the `chat_bound_supersession_switch_unit_test` pack row.

### 10.3 The MUTATION EVIDENCE — one named mutation per pin

Every pin must be RED-able, and the mutation must be **named** in the pack's "Mutation → test table". The house's method: a **throwaway clone**, line-level edits only, restored with `git checkout --`, proven by `git status --porcelain` EMPTY **and** `git hash-object` == `git rev-parse HEAD:<path>` (doc 03 §Q7.5).

| pin (by NAME) | the named mutation | the expected RED |
|---|---|---|
| **P-FENCE-G1** — the enqueue-prelude fence (G1) | **remove the fence call** from the G1 site (`instance_messaging.py:3362-3377`) | P-1 (the surface refuses) goes RED for the enqueue-prelude surface |
| **P-FENCE-G2** — the turn-funnel fence (G2) | **remove the fence call** from G2 (`:4706-4719`) | P-1 goes RED for the turn-funnel surface |
| **P-FENCE-G3** — the manager revive fence (G3) | **remove the fence check** from `_revive_terminal_instance` (`daemon/manager.py:13230-13250`) | P-1 goes RED for the terminal-revive surface |
| **P-FENCE-BOOT** — the boot auto-continue fence | **remove the CALLER post-filter** from `daemon/services/auto_continue_boot_pass.py` (the EDITABLE caller — B10; `daemon/repositories/task/repository.py:1946-1959` is **NO EDIT** and cannot host the mutation) | P-10 goes RED |
| **P-FENCE-INDEPENDENCE** — the fence does NOT depend on a terminal set (P-8 (ii)) | **add a member to the canonical terminal set** (`daemon/constants.py:1061-1066`) | the "the fence's behaviour is unchanged" assertion goes RED — **this is the anti-tautology guard for the whole design** |
| **P-TERMINAL-SET-UNTOUCHED** — no terminal set is edited | **add `"superseded"` to any of the doc 04 B2–B36 (TS-2…TS-36) shadow sets** | P-8's "no terminal set is edited" assertion goes RED |
| **P-NEG-CONTROL** — the negative control | **remove the entire fence** (all three gates) | P-2 goes RED — the control is *non-vacuous*. **Two distinct assertions in one file, each with its own mutation.** |
| **P-SWITCH** — the kill-switch read | **flip the registry `default` to `False`** (`settings_service.py` `MANAGED_KEYS`) | the "absent ⇒ ON" property test goes RED |
| **P-GUIDELINE-PIN** — the guideline exception row | **delete ONE pin** from the register (`guideline-absent-config-neutral.md:243-295`) | the guideline pin suite goes RED — the house's **M5** leg (`:92-93`) |
| **P-GUIDELINE-COUNT** — the count constants | **change `EXPECTED_PIN_COUNT` to 37** | the guideline pin suite goes RED (the exact-count control) |
| **P-RECORD-PENDING** — the Tier-2 pending state | **settle the row to `"committed"` immediately** (skip the `pending` state) | P-4 (the boot reconcile heals a crash) goes RED — the reconcile has nothing to find |
| **P-RECORD-ACTION** — the action name | **change the action to `instance_terminate`** | P-6 (the terminate budget untouched) goes RED — the supersession would consume the budget |
| **P-RECORD-BEFORE-TERMINATE** — the record precedes the terminate | **move the record write AFTER the terminate** | P-13 and P-14 go RED — a swallowed terminate failure becomes invisible |
| **P-ENUM** — the fence enumeration | **add a new entry surface** to the code without registering/fencing it | P-8 goes RED — the three-layer census collects it and the registry does not carry it |
| **P-ENUM-ADD** — the registry's presence check | **delete a row** from `daemon/services/turn_start_surfaces.py` | P-8's "every collected site is registered" assertion goes RED (a collected site with no registry row) |
| **P-ENUM-DEL** — the registry's staleness check | **delete a call site** from the code but leave its registry row | P-8's "every registered row is still present" assertion goes RED (a stale row) |
| **P-ENUM-FLIP** — the closed `fence_class` vocabulary | **set a row's `fence_class` to a value outside `{G1, G2, G3, SITE, STATUS, RECORD}`** | P-8's vocabulary assertion goes RED |
| **P-ENUM-INDIRECT** — the L2 indirect-dispatch layer | **remove the `getattr`-bound enqueue** from the L2 resolver (so the indirect site at `daemon/services/schedule_fire_notify.py:154` is no longer collected) | P-8's L2 assertion goes RED — the indirect site is unregistered ⇒ an un-fenced site |
| **P-FENCE-ARM** — the creator-watch arming-site fence (E13) | **remove the fence consult** from `daemon/services/schedule_fire_watch.py:277-280` | the arming-site assertion goes RED — a superseded creator gets a fresh `job_watchers` row (the unbounded re-arm) |
| **P-FENCE-CLAIM** — the claim-gate `heartbeat_emit_stuck` bypass (E17) | **remove the fence consult** at the caller's disjunct (`daemon/services/task_processor.py:1855` → `daemon/repositories/task/repository.py:4802-4824`) | the claim-gate assertion goes RED — a fenced row's Task is claimed through the bypass |
| **P-FENCE-INJECTION** — the live-injection lane (B34) | **remove the fence consult** from the injection gate | the injection-gate assertion goes RED — a chat message lands inside a fenced predecessor's live turn |
| **P-REFUSAL-TYPE** — the typed refusal transport | **replace the typed `SupersededTargetRefused` with a generic `RuntimeError`** at G1 | the machine-caller assertion goes RED — the callers can no longer branch on the refusal (they fall into the bare `except Exception` arm at `daemon/services/work_notifier.py:1597`) |
| **P-READ-FAILED** — the read-error contract (O-1) | **make the fence's reader return the defensive safe default** on a read error | the read-error assertion goes RED — a DB blip is treated as "not superseded" |
| **P-READ-LEVER** — the read-error lever's two-mode behaviour (approver iteration 003) | **flip the lever's registry `default` to `"fail_closed"`** (`settings_service.py` `MANAGED_KEYS`, `instance_supersession_read_error_mode`) | the ABSENT-key leg goes RED — a fence-read error refuses the turn where it must let it proceed (the `fail_closed` leg stays GREEN) |
| **P-CAS-REPOINT** — the re-point is a CAS, never the wholesale upsert | **re-point via `create_instance_mapping`** (the wholesale `mapping_metadata` replacement) | the re-point assertion goes RED — `bound_to_caller`/`caller_instance_id`/`source` are dropped and the E1 stranger-spawn door re-opens |
| **P-SHAPE-A** — the successor is minted BEFORE the tombstone | **move the spawn back after the tombstone** | the ordering assertion goes RED — the record's NOT NULL `successor_instance_id` can no longer be written |
| **P-HUSK-CLASS4** — the husk class-4 gate | **change the tuple at `husk_recovery.py:375` to omit `"terminated"`** | P-11's assertion (b) goes RED — this is the mutation that proves the plan's D-3 correction is load-bearing |
| **P-ZOMBIE-SHIELD** — the reaper's self-shield | **remove the defer-lane self-shield from the scan's anti-join** (`instance/repository.py:2677-2681`) | P-12 goes RED — the scan and the guard disagree |
| **P-NO-SILENT-DROP** — the chat path never swallows a message (P-17) | **remove the mapper's auto-heal AND its loud-fallback refusal** (`daemon/sources/mapper.py:248-294`, the resolution's return at `:477`) | P-17 goes RED — a chat message in the two-phase window is dropped with no outcome; the "silently dropped user messages == 0" counter goes above zero |
| **P-FORWARD-STEP** — the forward/translate step (P-17(B)) | **remove the forward/translate step** from the release (delete the pre-T queued CHAT rows instead of forwarding) | P-17 goes RED — a pre-T queued chat row is silently dropped |
| **P-REBIND-SKIP** — R5's TOCTOU re-resolve (B1) | **re-bind an armed arm's C1 mapping to a live Q before P's `/new`** (or remove the re-resolve from the R5 release wrapper) | P-18 goes RED — P's `/new` cancels an arm now bound to live Q, silently killing Q's standing duty |
| **P-S5BPRE-ORDER** — the forward precedes the teardown delete (B6) | **move the `message_queue` DELETE ahead of the S5b-pre forward** (or delete the chat rows) | P-17(B) goes RED — a queued chat row is destroyed before it can be forwarded |
| **P-ROSTER-INVISIBLE** — the superseded instance renders in no room roster | **leave_room no-op / drop the ACTIVE filter / drop terminal blanking** (§10.2) | P-ROSTER-INVISIBLE goes RED |
| **P-FENCE-B41** — the deferral resolver fence | **remove the fence consult** from the resolver (`daemon/sources/adapters/scheduler.py:3052-3091`) | the deferral re-arm loop runs forever on a superseded target |
| **P-LOG-BOUND** — the refusal log bound | **remove the rate-limit** (log every refusal) | the log-flood assertion goes RED |

**⇒ THE MUTATION CONTRACT IS PER-CLASS AND PER-FAMILY, NOT PER-ROW — and the pack's Mutation→test table MUST SAY SO.** A per-entry mutation is not achievable at 41 registered rows (52 call sites). **The defensible contract: one mutation per fence CLASS (`G1`, `G2`, `G3`, `SITE`, `STATUS`, `RECORD`) plus one PRESENCE mutation per registered row family** (the enumeration legs: `P-ENUM-ADD`, `P-ENUM-DEL`, `P-ENUM-FLIP`, `P-ENUM-INDIRECT`). **The pack row must not imply 52 mutations** — it must name the class/family mutations it actually runs.

**No tautologies.** Every pin file is scanned pre-ship for an always-true assert (`X or True`) — POK `pin-01-no-tautological-assert`: delete, do not substitute. **No forbidden-token pin may use a truncated fixture** — POK `pin-02-forbidden-token-whole`: the token stays WHOLE in the fixture (limit ≥ token length) AND its prefix is scanned.

**The "forbidden token" in this feature, if one is used:** the *unsupervised* revival — i.e. a turn starting on a superseded instance. If a pin asserts "the string `superseded-target-refused` never appears on the non-superseded path", the fixture must keep the token **whole** and scan its prefix (`superseded-target-refuse`) — otherwise the assertion is vacuous.

**Body vs ledger.** The plan's ledger must not assert a fence is in place while the BODY still gates on the old predicate. **Diff body vs ledger every cycle; body wins; predicate strings must match character-for-character** (POK `plan-body-ledger-agreement`). Concretely: the predicate string the plan names and the predicate string the code implements must be **identical characters** — and the §6.3 token table's four rows are the most likely place for a ledger/body drift (hyphen vs underscore), so the ledger MUST carry all four rows verbatim.

### 10.4 The test files and the registered pack names

**New test files (owned by §11's test phase):**

| file | covers |
|---|---|
| `tests/unit/test_supersession_fence.py` | P-1 (per-surface refusal + audit row), P-2 (the negative control against doc 01's baseline column), P-8 (the enumeration + terminal-set independence), **P-9 (the three negative controls)** |
| `tests/unit/test_supersession_enumeration.py` | **the three-layer census against the REGISTERED enumeration** (§3.6): L1 AST, L2 indirect/parameter-passed, L3 literal-string net; the five assertions; the four enumeration mutations (`P-ENUM-ADD`/`DEL`/`FLIP`/`INDIRECT`) |
| `tests/unit/test_supersession_refusal.py` | the typed refusal transport (§3.4): the typed exception at G1, the machine callers' branch (drop-no-compensate / delete-row / don't-arm), the chat path's TRANSLATE-not-swallow obligation, the audit-row BOUND (§3.4's coalescing), `P-REFUSAL-TYPE`, **P-LOG-BOUND** (the 2-line/60 s log bound) |
| `tests/unit/test_supersession_standing_duty.py` | the classifier: the `LIVE(A)` conjunct + `liveness=proxy` label, the three false positives (fired one-shot / wedged / **errored**), the three carriers (C1/C2/C3) and the B1-only predicate ruling, **P-7** (the rolling one-shot + double-deferral fixture) |
| `tests/unit/test_supersession_model_ddl.py` | the model↔DDL equivalence pin (§8.5): the `status` CHECK mirrored byte-identically, the partial unique index on pending tombstones, the three indexes |
| `tests/unit/test_supersession_record.py` | the Tier-2 write-ahead, the `pending` state, the settle paths, the JSON snapshot shape, the action name, the record-before-terminate ordering, **P-6** (the terminate budget untouched) |
| `tests/unit/test_supersession_release.py` | the release set (per handle kind), idempotency (P-4, D11), the park tombstone clear (P-15), **P-17** (silently-dropped == 0 + the S5b-pre forward), **P-ROSTER-INVISIBLE**, **P-18** (the re-bind survival, B1) |
| `tests/unit/test_supersession_reconcile.py` | P-4 (the boot half heals), the `pending`-row never-settles case, the periodic tick, P-13, **P-10** (the boot auto-continue fence — the RELEASE-GATE property, §13.6) |
| `tests/unit/test_supersession_new_race.py` | P-14 (the concurrent `/new`), the swallowed-terminate path (P-13), the mapping delete/terminate order, **P-3** (`/new` end-to-end + the restart leg) |
| `tests/unit/test_supersession_healer_isolation.py` | P-11 (the husk class-4 gate + candidate predicate), P-12 (the zombie reaper's TOCTOU guard), P-16 (the schedule-fire two-leg redrive), **P-5** (no healer repairs a superseded instance) |
| `tests/unit/test_supersession_kill_switch.py` | P-SWITCH, the absent ⇒ ON resolution, the "read only inside the supersession branch" property, the fail-open posture, **P-READ-LEVER** (the read-error lever's two-mode pin: ABSENT ⇒ the turn proceeds COUNTED; `fail_closed` ⇒ the typed refusal) |
| `tests/unit/test_supersession_metrics.py` | the F26 registration (the four counters, their `allowed_values`, the verdict row, the `REGISTERED_FAMILIES` member, the band) |

**New pack script:** `test/packs/chat_bound_supersession_fence.sh` — the fences **carried in-script** (per-variable DB/env scrub, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly, `PYTHONDONTWRITEBYTECODE=1`, a non-volatile scratch root, `PYTHONPATH="$PWD"`, `PYTHON_BIN` overridable, SERIAL, printed `RESULT: PASS` + rc=0) — doc 03 §Q7.5's contract.

**Registered pack names** (the rows to append to `.agents/tester/PACKS.md` — **append-only**, one block per lane):

| pack name | legs |
|---|---|
| `chat_bound_supersession_fence_unit_test` | `tests/unit/test_supersession_fence.py` (+ `test_supersession_record.py`) — **P-9, P-6** |
| `chat_bound_supersession_enumeration_unit_test` | `tests/unit/test_supersession_enumeration.py` (+ `test_supersession_refusal.py`) — **P-LOG-BOUND** |
| `chat_bound_supersession_classifier_unit_test` | `tests/unit/test_supersession_standing_duty.py` (+ `test_supersession_model_ddl.py`) — **P-7** |
| `chat_bound_supersession_reconcile_unit_test` | `tests/unit/test_supersession_reconcile.py` (+ `test_supersession_release.py`) — **P-10, P-17, P-ROSTER-INVISIBLE, P-18** |
| `chat_bound_supersession_new_race_unit_test` | `tests/unit/test_supersession_new_race.py` — **P-3** |
| `chat_bound_supersession_healer_isolation_unit_test` | `tests/unit/test_supersession_healer_isolation.py` — **P-5** |
| `chat_bound_supersession_switch_unit_test` | `tests/unit/test_supersession_kill_switch.py` (+ `test_supersession_metrics.py`) — **P-READ-LEVER** |

**The pack rows carry the "Mutation → test table"** (doc 03 §Q7.5's contract) — one row per named mutation in §10.3. **B10 ASSIGNMENT NOTE: every property now has a file + a pack row** — P-3→new_race, P-5→healer_isolation, P-6→record, P-7→standing_duty, P-9→fence, P-10→reconcile (the RELEASE-GATE property, §13.6), P-17→release, P-LOG-BOUND→refusal, P-ROSTER-INVISIBLE→release, P-18→release, P-READ-LEVER→switch. **P-10's mutation is the CALLER post-filter in `daemon/services/auto_continue_boot_pass.py` (an EDITABLE file) — NOT `daemon/repositories/task/repository.py:1946-1959` (NO EDIT), so the pin is RED-able.**

**The PACKS.md conflict is an APPEND-TAIL conflict, not a semantic one** — 35 unmerged refs append rows to the same trailing region (doc 04 §MERGE SURFACE, `:169` and `:211`). The mitigation is **serialized append** (doc 04's defect #3, `:217`) — see §11.2's Q-C.

---

## 11. Phases and file ownership

### 11.1 The hot-file conflict verdicts (doc 04's MERGE SURFACE, verbatim in substance)

**Verdict sources:** doc 04's MERGE SURFACE (`.agents/shared/planning/chat-bound-instance-lifecycle/04-investigation-probes-and-merge-surface.md:147-219`) and the giter's sweep.

**Doc 04's fence regions (`:151`):** R1 `instance_messaging.py` enqueue prelude flip ~3297-3383 · R2 `instance_messaging.py` turn funnel ~4706-4719 · R3 `manager.py` terminal revive write ~13205-13237 · R4 `instance_lifecycle.py` terminate/release machinery ~5450-5830 · R5 `tools/instance.py` send_message revive ~1634-1672, ~5261-5281 · R6 `api.py` boot auto-continue/registration ~1300-1340, ~4209-4240 · R7 `daemon/repositories/instance/**` · R8 `daemon/migrations/versions/**` (new files only) · R9 `.agents/tester/PACKS.md` (append-only rows) · R10 `docs/guidelines/guideline-absent-config-neutral.md`.

| file | **doc 04's verdict** | the deciding refs | **THIS PLAN'S VERDICT** |
|---|---|---|---|
| `daemon/services/instance_messaging.py` | **CONFLICT-LIKELY** (`:197`) | `feature/langgraph-checkpoint-perf` inserts @3393 (+37) immediately **BELOW** the R1 flip — adjacent, so **line drift** for this lane's edits; `fix/boot-recovery-stranded-lanes` @2359/@5665 | **EDIT** (both fence sites G1 `:3362-3377` and G2 `:4706-4719`), MINIMALLY. The `+37` insertion below R1 is **adjacent, not a textual conflict** (doc 04 `:161`, `:216`) ⇒ the edits survive textually but the **line numbers drift** ⇒ pin by **NAME + assertion text**, never by line (POK `pin-01-cite-by-name-not-line`) |
| `daemon/manager.py` | **CONFLICT-LIKELY** (`:198`) | **10 refs touch it; none touch the R3 region** | **EDIT** (G3 — the fence check in `_revive_terminal_instance`, `daemon/manager.py:13149-13262`, row write `:13237-13250`). Doc 04's qualification applies verbatim: *"high collision surface, no hunk inside the fence region" ⇒ **ADJACENT, not overlapping*** (`:212`). The edit is a **guard before the row write**, not a change to the write's shape ⇒ doc 01 `C9`'s observable is preserved |
| `daemon/services/instance_lifecycle.py` | **CONFLICT-LIKELY** (`:199`) | `fix/boot-recovery-stranded-lanes` — **R4 OVERLAP** at `@5475/@5749/@5781` | **DO NOT TOUCH the band `5756-5869`.** The sweep's verified band: `job_queue_items` UPDATE `:5757-5774` · `job_locks` DELETE `:5791-5794` · `message_queue` DELETE `:5799-5805` · `task` DELETE `:5814-5823` · `instance_hierarchy` DELETE `:5831-5834` · `audit_sink` `:5845-5846` · COMMIT `:5851` · return `:5860-5869`. **The supersession release set REUSES these wired releasers by CALLING them, not by editing them** ⇒ zero edits in that band. **Q-B STOP CONDITION (below) applies.** |
| `daemon/tools/instance.py` | **MERGE-CLEAN** (`:200`) | `feature/done-marker` @183 (imports/docstring only) | **EDIT is permitted and cheap** (the agent `send_message` revive path — R5, `daemon/tools/instance.py:1634-1672`/`:5261-5281` — is one of §5's surfaces). The verdict means the ref is trivial, not that the file is frozen |
| `daemon/api.py` | **CONFLICT-LIKELY** (`:201`) | **8 refs touch lifespan/registration blocks (none in R6)** | **MINIMAL — ONE registration block** (inside the P4 try, mirroring `api.py:4471-4520`) **+ ONE boot-half block** (the `:4357-:4416` window). **The spec builder lives in its OWN module** (`daemon/services/supersession_reconcile.py`) so `api.py` carries only wiring. Runbook gate G3's rule: "no module-registration seam (a new engine-native service must edit `api.py`)" (`docs/runbooks/husk-recovery-lane.md:123`) — so the `api.py` edit is UNAVOIDABLE; it is kept to ONE block by construction. Doc 04's qualification applies: *"high collision surface, no hunk inside the fence region" ⇒ ADJACENT* (`:212`) |
| `daemon/repositories/instance/**` | **MERGE-CLEAN** (`:202`) | no ref touches it | **NO EDIT.** The fence's key is the AUDIT row, not the instance row; the candidate predicate and the zombie scan stay as they are (§9.5 (c), P-11/P-12) |
| `daemon/migrations/versions/**` | **CONFLICT-LIKELY** (`:203`) | **3 refs add new SQL files** (ordering/filenames) | **ONE FILE ADDED** — the `instance_supersessions` table (§8.5, §11.3, D-38); the worktree has 152 `.sql` files → 153. **This lane DOES contribute one row to the R8 conflict** (a new SQL file): the version prefix must be checked against the three refs' filenames before committing (§8.5's naming rule). Plus the NEW `daemon/repositories/supersession/models.py` + `repository.py`. |
| `.agents/tester/PACKS.md` | **CONFLICT-LIKELY** (`:204`) | **35 refs append rows** | **APPEND-TAIL, MANUAL, NOT SEMANTIC** (doc 04 `:211`). **Q-C decision: APPEND AT END + accept manual conflict resolution** — see §11.2 |
| `docs/guidelines/guideline-absent-config-neutral.md` | **MERGE-CLEAN** (`:205`) | `feature/live-views-standalone-public-surface` only | **EDIT** — the §3 row 12 + 2 register pins. **MERGE-CLEAN ⇒ the exception row and the pin-count movement (§7.4) carry NO conflict risk.** The register is append-only within the fenced block (`:243-295`); the new pins go at the END of the block. **The count constants in `tests/unit/test_guideline_absent_config_neutral_pins.py` MUST move in the SAME change** |

**⇒ THE VERDICT QUALIFICATIONS ARE NOT FLATTENED** (doc 04 `:210-212`): PACKS.md is an **APPEND-TAIL** conflict (manual, not semantic); `daemon/manager.py` and `daemon/api.py` are **"high collision surface, no hunk inside the fence region" ⇒ ADJACENT, not overlapping**. Neither is a textual conflict inside this lane's edit regions.

**Q-B — THE STOP CONDITION (verbatim in substance, doc 04 `:258`).** `fix/boot-recovery-stranded-lanes` is **LIVE and DIVERGENT** — **638 commits behind `origin/latest`, 11 ahead**; its `CheckpointProbeResult` appears **0 times** in `origin/latest` ⇒ its content is **absent** from `origin/latest` ⇒ it is NOT stale, despite the old base (doc 04 `:208`, defect #1 `:215`). Its `daemon/services/instance_lifecycle.py` hunks **@5475/@5749/@5781 sit INSIDE the wired-releasers region R4**. **STOP CONDITION: this lane MUST coordinate with `fix/boot-recovery-stranded-lanes` before editing `daemon/services/instance_lifecycle.py` terminate/release machinery, or rebase onto a merged version of that branch.** **Its R1/R2/R3 hunks do NOT overlap the fence regions** (doc 04 `:208` — the ref touches `instance_messaging.py` @2359/@2368/@2380/@5665/@5707 and `manager.py` @1873/@1947/@15516/@15529/@17230, none of which is R1 `:3297-3383`, R2 `:4706-4719`, or R3 `:13205-13237`).
**⇒ THIS PLAN'S POSTURE:** the lane edits **NO** terminate/release machinery (the release set CALLS the wired releasers) ⇒ **the stop condition does NOT fire for the current phase set.** It fires ONLY IF §4's released set turns out to require an edit inside `instance_lifecycle.py:5756-5869` — **O-11**.

**Q-C — THE PACKS.md APPEND STRATEGY: APPEND AT END + ACCEPT MANUAL RESOLUTION.** Doc 04 `:260` asks: "Append at end and accept manual conflict resolution, or defer row appends to a single consolidated commit?" **⇒ THIS LANE APPENDS AT END and accepts manual conflict resolution.** Reasons: (i) "a pack that is not registered is not gate-verifiable" (doc 03 §Q7.5) ⇒ deferring the rows leaves the lane's tests **ungate-verifiable**, which is worse than a merge conflict; (ii) the conflict is **APPEND-TAIL and NOT SEMANTIC** (doc 04 `:211`) ⇒ manual resolution is mechanical (keep both blocks — the file's own convention is "NEWEST-FIRST, keep-both, supersedes NOTHING"); (iii) doc 04's defect #3's mitigation is **serialized append** (`:217`), not deferral. **⇒ The lane's pack rows go in ONE new block appended at the END of `.agents/tester/PACKS.md`, and the merge is expected to need one manual keep-both resolution.** (The "one consolidated commit" option is rejected for the reason in (i).)

**Q-D — THE MIGRATION ORDERING HAZARD DOES MATERIALISE (one file).** Doc 04 `:262` asks whether this lane adds a migration file. **It does — ONE** (§8.2, §8.5, §11.3, D-38): the `instance_supersessions` table's `.sql` (152 → 153), alongside the NEW `daemon/repositories/supersession/{models,repository}.py`. ⇒ the `R8` CONFLICT-LIKELY verdict (3 refs adding new SQL files: `feature/langgraph-checkpoint-perf`, `feature/learning-engine` ×3, `fix/sync-subagent-starvation-phase1`) **DOES involve this lane's diff** — the version prefix MUST be checked against those three refs' filenames before committing (§8.5's naming rule).

### 11.2 The phases

Each phase lists **its files**, its **acceptance criteria**, and **which phase owns which file**. Phases are ordered by dependency; phase N+1 may not start until phase N's acceptance is met.

---

**PHASE 1 — The durable record + the readers (no fence, no behaviour change yet)**

*Files (owned by this phase):*
- `daemon/repositories/instance_ops/repository.py` — **EDIT**: add `ACTION_SUPERSEDE = "instance_supersede"` (beside `ACTION_TERMINATE` `:68`), `list_pending_for_action`, `latest_for_target`, `list_for_target`.
- `daemon/repositories/instance_ops/models.py` — **NO CHANGE** (no column; the JSON snapshots already carry the payload — §8.2).
- `daemon/services/supersession.py` — **NEW**: the fence module. Owns (a) the **fence predicate** (reads the record), (b) the **Tier-2 write-ahead act** (the supersession act), (c) the **release-set invocation** (delegating to the wired + newly-added releasers), (d) the **refusal envelope** (the house shape, `daemon/tools/instance_ops.py:259-261`), (e) the **counter increments** (M1–M4).
- `daemon/repositories/supersession/models.py` + `daemon/repositories/supersession/repository.py` — **NEW**: the `instance_supersessions` SQLModel (+ the mirrored `status` CHECK) and its readers (`list_pending`, `get_for_predecessor`; §8.5/§8.6).
- `daemon/migrations/versions/` — **ONE FILE ADDED** (B3): the `instance_supersessions` table (§8.5), additive + reversible; the `.sql` count moves 152 → 153.

*Acceptance:*
1. A supersede act writes a Tier-2 row (`pending` → `committed`) whose `after_snapshot` carries `successor_instance_id` and the released-handle receipt.
2. `latest_for_target(target, "instance_supersede")` returns the row for a fenced target and `None` for an unfenced one.
3. A mid-act failure leaves the row at `pending` (the house's honest unknown-outcome state, `daemon/tools/instance_ops.py:1544-1547`).
4. **The record is written BEFORE the terminate** (§9.3) — the act's order is record → terminate → release → settle.
5. **Schema: additive + reversible, with the record shape chosen on CAPACITY** — clarification 1's capacity evaluation (§8.2) found the ledger cannot carry the successor instance id or the binding key as first-class columns ⇒ the feature adds **ONE** migration (the DEDICATED supersession table, §8.5), additive + reversible. The `.sql` count moves 152 → 153.
6. **Zero behaviour change — READ AS "ABSENT A FENCE-READ ERROR"** (the head-of-plan reading rule): no gate is touched; every existing test that touches `instance_ops_audit` still passes byte-identically — the fence's read-error posture DEFAULTS TO `fail_open` (§7.6), so a fence-read error ADMITS the turn (logged + counted + audited) and changes no behaviour; ONLY the operator's audited `fail_closed` OPT-IN can turn it into a typed refusal (D-52).

---

**PHASE 2 — The kill switch + the guideline exception row**

*Files (owned by this phase):*
- `daemon/services/settings_service.py` — **EDIT**: **TWO** `MANAGED_KEYS` rows (`:315`), shape `:949-966` — the act switch `instance_supersession_enabled` (§7.1) **and** the read-error lever `instance_supersession_read_error_mode` (§7.6).
- `docs/guidelines/guideline-absent-config-neutral.md` — **EDIT**: §3 **rows 12 AND 13** (the 5 columns each, `:89-101`) + **4 register pins** inside the fenced block (`:243-295` — TWO per exception row). **MERGE-CLEAN per doc 04 ⇒ no conflict risk.**
- `tests/unit/test_guideline_absent_config_neutral_pins.py` — **EDIT**: `EXPECTED_PIN_COUNT` 36 → **40** (`:160`) and `MIN_PINS` 36 → **40** (`:167`) — **36 shipped pins + 4 new pins (TWO per exception row: the registry-row token + the exposure sentence) = 40** — **in the same change as the register**.
- `daemon/services/supersession.py` — **EDIT**: the switch read, **inside the supersession branch only** (Phase 1's module).

*Acceptance:*
1. The absent key resolves to ON (the registry default), and the guideline declares it as **row 12, PROTECTIVE**; **the read-error lever's row 13** declares absent ⇒ **`fail_open`** = NEUTRAL (today's behaviour), with the `fail_closed` OPT-IN exposed as the declared deviation (§7.3).
2. The switch read is reachable **only** from the supersession branch (a structural property — assertable by an AST or a call-graph check; see `## Open items`).
3. The **four** new register pins resolve GREEN; the guideline pin suite passes with `EXPECTED_PIN_COUNT == MIN_PINS == 40` (**36 + 4**: two exception rows × 2 pins each).
4. **The mutation legs M1–M8 + R1 still pass** (`:85-97`) — the new pins do not weaken the existing register.
5. **The three pre-existing `VOCABULARY_VERSION` drift pins are NOT touched by this phase** (they are unrelated to the guideline register; §6.6).
6. **THE READ-ERROR LEVER — its own acceptance (iteration 002):** an ABSENT `instance_supersession_read_error_mode` resolves **NEUTRAL = `fail_open`** — today's behaviour (a database read failure must NOT start refusing turns that used to run, which would invert the house default for every non-superseded instance); **`fail_closed` is an operator OPT-IN**, audited and counted — every refusal taken under either mode increments the `supersession-read-failed` counter and is audited (§7.6). The lever's Clause-1 row (**row 13**) and its two pins are GREEN.

---

**PHASE 3 — The three gates (the fence)**

*Files (owned by this phase):*
- `daemon/services/instance_messaging.py` — **EDIT**: **G1** the enqueue-prelude fence (`:3362-3377`) and **G2** the turn-funnel fence (`:4706-4719`).
- `daemon/manager.py` — **EDIT**: **G3** the fence check in `_revive_terminal_instance` (guard before the row write at `:13230-13250`).
- `daemon/services/supersession.py` — **EDIT**: the predicate's read (Phase 1) + the refusal envelope (Phase 1).

*Acceptance:*
1. A superseded target is refused at G1, G2 and G3 with the typed token `superseded-target-refused` in the house envelope, and each refusal writes an audit row.
2. **The refusal is a SEPARATE predicate evaluated BEFORE the flip** — not a terminal-set membership (doc 04 MUST-STOP finding 1, §8.1). **NO terminal set is edited by this phase.**
3. **The negative control is GREEN**: for a non-superseded instance, every doc 01 §Q2.0 baseline observable (`C1`–`C10` + the claim-gate row) is unchanged — asserted as a property, and the assertion must be **non-vacuous** (its mutation is "remove the fence").
4. The **claim gate** (`task/repository.py:4822-4823`) and the **auto-continue selector** (`:1946-1959`) are **UNCHANGED** — this phase edits neither file (P-9/N-3).
5. The `PAUSED` exclusion (doc 01 `C2`) is preserved — the fence refuses a superseded target **before** the flip, it does not extend the terminal set.

---

**PHASE 4 — The remaining entry surfaces (the enumeration)**

*Files (owned by this phase):* — the surface modules §3.3/§3.6's list names, PLUS the two NEW fence sites this revision adds:
- **`daemon/sources/adapters/scheduler.py`** — the **reuse-mode resolution** (`_is_instance_active` `:1477-1534`, `is_active` `:1528-1532`) — the fence must be consulted here, **not** at the husk lane (doc 04 U2). **This file is NOT in doc 04's measured merge surface ⇒ its conflict verdict is UNKNOWN (O-17).**
- **`daemon/services/scheduled_fire_supervisor.py`** — the **dead-lineage veto** (`_DEAD_INSTANCE_STATUSES` `:86`, used `:779-797`) and the re-drive's dispatch point — the supervisor **REDRIVES** (doc 04 U4), so the fence must be consulted at the re-drive. **Also NOT in doc 04's measured merge surface (O-17).**
- `daemon/tools/instance.py` — **MERGE-CLEAN** per doc 04 ⇒ the agent `send_message` revive path (R5, `:1634-1672`/`:5261-5281`) is cheap to fence.
- the remaining §5 surfaces.

*Acceptance:*
1. Every surface in §3.3/§3.6's list refuses a superseded target with the typed reason + an audit row.
2. **The two new sites are fenced**: a reuse-mode resolution onto a fenced row is refused; a schedule-fire re-drive onto a fenced row is refused (P-16).
3. The **enumeration test** (P-8) is GREEN — a new surface that is neither fenced nor on the explicit exemption list makes it RED; and the test asserts the fence's **independence from every terminal set** (P-8 (i)–(ii)).
4. The exemption list is in the plan's ledger and each exemption has its own test.

---

**PHASE 5 — The release set at T**

*Files (owned by this phase):* — the **releaser functions** for the NOT-WIRED artefacts (doc 01 §Q6.1's "NO" / "EXISTS, NOT WIRED" rows): `daemon/repositories/source/repository.py` (the mapping delete — `delete_instance_mapping` `:1330-1336` exists; the **schedule** rows' release is NEW), `daemon/repositories/room/repository.py` (`leave_room` `:1155-1156` exists, never called; **NEW `release_room_presence(instance_id)` — the Ari-room release: sweeps the instance's ACTIVE memberships via `leave_room` AND clears the instance-global `working_tags` metadata key (§4 R16 — the working-tags half has NO releaser today)**, plus the "rooms where this instance is a member" reader it needs — `list_active_member_instance_ids` `:1661-1669` is the REVERSE direction), `daemon/repositories/dependency_bus/repository.py` (the bus drain — `fire_for_terminated_target` / `cancel_for_target`), `daemon/repositories/report_injection/repository.py`, `daemon/repositories/job_queue/stored_watch_models.py` (the stored-watch release), the mission repositories, and **the park tombstone clear** (`daemon/services/question_pause_set.py` — §9.4). **§5 owns which of these are in scope; this phase owns the functions it does not already have.**

*Acceptance:*
1. After T, **every handle in the released set is released** — asserted per handle kind.
2. Each releaser is **idempotent** (D11) — the double-release assertion.
3. **NO edit inside `daemon/services/instance_lifecycle.py:5756-5869`** — the wired releasers are CALLED, not edited (the sweep's constraint + doc 04's R4 OVERLAP + Q-B's stop condition).
4. The `schedule_executions` DEFERRED rows AND the SCHEDULE row's deferral bookkeeping (`_defer_count` etc., `daemon/sources/adapters/scheduler.py:1572-1589`) are both released — P-7's double-deferral fixture.
5. **The park tombstone is CLEARED and never RELEASED** (P-15) — a release would ENQUEUE A WAKE (`question_pause_set.py:879-888`).
6. **The Ari-room release is COMPLETE, not half-done** (clarification 3) — after T, `release_room_presence(instance_id)` has (i) left every ACTIVE membership of the instance (`leave_room`, `daemon/repositories/room/repository.py:1155-1167`; the owner-safe variant is required — `RoomLeaveOwnerError`) and (ii) **cleared the instance-global `working_tags` key** (the tags live on the INSTANCE row's metadata — `daemon/repositories/room/service.py:500`). The membership half exists today; **the working-tags half is the NEW work this phase owns** — until it lands, R3's working-tags element is OPEN (§16).

---

**PHASE 6 — The reconcile (engine-native)**

*Files (owned by this phase):*
- `daemon/services/supersession_reconcile.py` — **NEW**: `build_supersession_reconcile_spec(config)`, `build_supersession_reconcile_executor(...)`, `sweep_pending_supersessions(...)` (the boot half).
- `daemon/api.py` — **EDIT**: **ONE registration block** inside the P4 try (mirroring `:4471-4520`) + **ONE boot-half block** in the `:4357-:4416` window.
- `daemon/repositories/instance_ops/repository.py` — **no further edit** (Phase 1's readers suffice).

*Acceptance:*
1. The engine spec registers (`EngineRegistry.aregister` is the native coroutine, `daemon/services/engine/registry.py:176`), the executor is attached, the dependency is late-bound via a getter, and the registration pass is **deadlined** via `run_boot_pass`.
2. The boot half is **awaited directly on the lifespan loop** (never bridging a coroutine onto the loop it is running on — the stale-pause precedent, `daemon/api.py:4321-4324`), **never raises**, and sits AFTER the stale-pause pass and BEFORE the P4 block.
3. A `pending` row is healed at boot (P-4) **even though the instance is TERMINATED and therefore invisible to every other boot pass** (§9.2 Reason 1) — the row settles.
4. **No `asyncio.create_task` sweep service and no `MaintenanceService.register`** — the off-limits shapes (§9.9).
5. `daemon/api.py`'s diff is **ONE registration block + ONE boot-half block** and nothing else.
6. The cadence is **300 s** with the recorded-default fallback and the defensive `config.services` read (§9.8).

---

**PHASE 7 — The observability**

*Files (owned by this phase):*
- `daemon/services/metrics_query/wiring/w7.py` — **NEW**: the F26 registration (four `register_family_metric` calls) + `register_w7_adapters()`.
- `daemon/services/metrics_query/wiring/__init__.py` — **EDIT**: import + call `register_w7_adapters()` (`:60-72`).
- `daemon/services/metrics_query/wiring/vocab.py` — **EDIT**: `SUPERSEDE_OUTCOMES` (imported from the instance-ops repository), `SUPERSEDE_HANDLE_KINDS`, `SUPERSEDE_REFUSAL_SURFACES`, `SUPERSEDE_SKIP_REASONS`.
- `daemon/services/metrics_query/wiring/adjudication.py` — **EDIT**: `CATALOG_FAMILY_VERDICTS["F26"]`, `REGISTERED_FAMILIES` += `"F26"`, `FAMILY_SERIES_BANDS["F26"] = 256`.
- `daemon/services/event_registry/catalog.py` — **EDIT**: two `KindSpec` entries appended to `CATALOG` (`instance_superseded`, `instance_supersede_skipped`).
- `daemon/tools/instance_read.py` — **EDIT**: the per-instance supersession payload key on the `instance_get` PER-INSTANCE payload (`:1130-1167`) — **NOT** the global `_build_capacity_summary` `"audit_pending"` key at `:2609` (B11 — the architecture-review delta #20).
- the observer-channel writer site — **EDIT/NEW** only if §3/§5 decide the supersession emits observer-channel events (the `KNOWN_KINDS` entry, `daemon/services/observer_channel/writer.py:148-153`) — **the kind name MUST be the underscore form** (`supersede_intent` etc.), because `_KIND_RE` (`:352`) rejects hyphens (doc 04 D-4).

*Acceptance:*
1. Importing `wiring` registers the four F26 counters (the module's import IS the registration, `wiring/__init__.py:26-33`); **no door edit**.
2. Every declared label key has an `allowed_values` entry (else `register_family_metric` raises, `registry.py:102-104`) — the registration does not raise at import.
3. The family's measured closed space (40) is ≤ the declared band (256) — the band assertion (`tests/unit/metrics/test_metrics_family_adjudication.py:1058-1066`) is GREEN.
4. `assert_catalog()` passes at import (the catalog is self-policing, `catalog.py:533`) — the two new `KindSpec`s are well-formed.
5. **Every label vocabulary that depends on another section is reconciled with it** (§6.2.1) and, where the vocabulary grows, the band is re-declared in the SAME change.
6. **`VOCABULARY_VERSION` is NOT bumped by THIS phase** and `.agents/shared/metrics/tool-categories.json` is NOT regenerated by this phase — §12's census tool DOES register a new privileged tool category (D-46), so the bump **12 → 13** and the regenerated artifact (67 → 68) land in the census phase's **ONE ceremony commit** (§11.2 PHASE 9; §6.6; §12.2).

---

**PHASE 8 — The tests + the pack registration**

*Files (owned by this phase):*
- `tests/unit/test_supersession_fence.py` — **NEW**
- `tests/unit/test_supersession_enumeration.py` — **NEW**
- `tests/unit/test_supersession_refusal.py` — **NEW**
- `tests/unit/test_supersession_standing_duty.py` — **NEW**
- `tests/unit/test_supersession_model_ddl.py` — **NEW**
- `tests/unit/test_supersession_record.py` — **NEW**
- `tests/unit/test_supersession_release.py` — **NEW**
- `tests/unit/test_supersession_reconcile.py` — **NEW**
- `tests/unit/test_supersession_new_race.py` — **NEW**
- `tests/unit/test_supersession_healer_isolation.py` — **NEW**
- `tests/unit/test_supersession_kill_switch.py` — **NEW**
- `tests/unit/test_supersession_metrics.py` — **NEW**
- `test/packs/chat_bound_supersession_fence.sh` — **NEW**
- `.agents/tester/PACKS.md` — **EDIT (APPEND-ONLY)**: one new block with **SEVEN** rows (§10.4), **appended at the END of the file**, accepting a manual keep-both resolution (Q-C). **ALL SEVEN are registered** — "a pack that is not registered is not gate-verifiable" — including `chat_bound_supersession_healer_isolation_unit_test` and `chat_bound_supersession_switch_unit_test`. (The census's own pack row is appended by **PHASE 9** — §12.2's ONE ceremony commit — also at the END of the file.)

*Acceptance:*
1. Every property P-1…P-18 (including P-LOG-BOUND and P-ROSTER-INVISIBLE — B10: every property assigned) is GREEN at head and RED at base (the A/B convention).
2. Every named mutation in §10.3 produces the named RED, on a **throwaway clone**, with `git status --porcelain` EMPTY and `git hash-object` == `git rev-parse HEAD:<path>` after restore.
3. The negative control is **non-vacuous** (its own mutation is "remove the fence").
4. The pack rows are registered — "a pack that is not registered is not gate-verifiable" (doc 03 §Q7.5) — **all SEVEN** (§10.4), appended at the END of `PACKS.md`.
5. **No tautological assert** in any new pin file; **no truncated forbidden-token fixture**.
6. The plan's ledger and body agree **character-for-character** on every predicate string (POK `plan-body-ledger-agreement`) — **including the four token rows of §6.3** (the most likely hyphen/underscore drift site).

---

**PHASE 9 — The one-time cleanup census (D13) — the detector, the audited act, the ari-only ceremony**

*Files (owned by this phase — the OWNER is PHASE 9, per §11.3's rows):*
- `daemon/tools/instance_read.py` — **EDIT**: the census DETECTOR, beside `never-dispatched-husk` (`daemon/tools/instance_read.py:1284-1298`), reported inside the `instance_health` payload's `detectors` list (`:1240-1258`).
- `daemon/tools/instance_ops.py` — **EDIT**: the explicit, audited RETIRE ACT (the `instance_ops` family signature precedent `:1448`; `dry_run: bool = True`).
- `daemon/tools/_tool_registry.py` — **EDIT**: the NEW PRIVILEGED tool category — the 4 registry entries (`PRIVILEGED_TOOL_CATEGORIES` 24 → 25 at `:494-969`; `CATEGORY_MODULES` `:1350`; `DYNAMIC_TOOL_NAMES` `:26`; `KNOWN_TOOL_NAMES` `:1783`).
- `agents/ari/meta.json` — **EDIT**: the ari `tools.allow` tail entry (`:11-55`; the array-ORDER pin `tests/unit/test_board_registration.py`). Nothing in any other agent's meta.json (ari-EXACTLY).
- `daemon/checkpoint_metrics.py` — **EDIT**: `VOCABULARY_VERSION` **12 → 13** (`:301`), in the SAME change as the artifact.
- `.agents/shared/metrics/tool-categories.json` — **REGENERATED** **67 → 68** (via `ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT`; never hand-edited).
- the 20 grep-derived pin files (19 test files + `test/packs/metrics_read_mutation_matrix_test.py`) — **RE-PINNED**; the count assertions move **24 → 25** across **15 sites in 14 files**.
- `tests/unit/tools/test_supersession_census.py` — **NEW**: the census's own pin file (§12.6's P1–P7) + a registration test (copy `tests/unit/tools/test_live_view_qa_registration.py`).
- `.agents/tester/PACKS.md` — **EDIT (APPEND-ONLY)**: the census's pack row, appended at the END of the file (Q-C).

*Acceptance:*
1. **The census SHIPS** (front-door ruling, iteration 002): the detector is registered in the `instance_read` family and the act in the `instance_ops` family, under the NEW privileged category held by `ari` EXACTLY (§12.2) — it is the ONLY coverage for the pre-ship superseded class (§12.1, §12.5, §12.9).
2. **Dry-run by default** — `dry_run: bool = True`; the census writes NO row (P2) and its output carries NO `kind=` token (§12.3).
3. **The act is audited and bounded** — one audit row per act, the per-act cap **25 / rolling 24 h / caller instance** (§12.2), the `kind=instance-supersede` token as the FINAL non-empty, unindented line (P4).
4. **The pin ceremony is ONE commit** — the FIVE ordinals move together (§12.2): the 4 registry entries, the ari `meta.json` tail entry, `VOCABULARY_VERSION` 12 → 13, the regenerated artifact 67 → 68, and the 20 re-pinned pin files.
5. **§12.6's P1–P7 are GREEN at head and RED at base**, and the census's pack row is registered (§12.6's P7).
6. **`VOCABULARY_VERSION` == 13 and the artifact `count == 68` at head** (§6.6, §12.2) — asserted in the census's own pin file.

---

### 11.3 The file-ownership map (one owner per file)

| file | owning phase | edit class |
|---|---|---|
| `daemon/services/supersession.py` (NEW) | 1 (created) → 2, 3, 5 (edited) | the fence module (the shared predicate; §3.1 names it by this ONE name — B-non-blocking-5) |
| `daemon/services/turn_start_surfaces.py` (NEW) | 4 | **the REGISTERED enumeration** — one row per entry surface (§3.3, §3.6) |
| `daemon/repositories/supersession/models.py` + `repository.py` (NEW) | 1 | the `instance_supersessions` model (+ the model-side `CheckConstraint`) and its readers (§8.5, §8.6) |
| `daemon/repositories/instance_ops/repository.py` | 1 | +3 readers, +1 constant |
| `daemon/repositories/instance_ops/models.py` | — | **NO CHANGE** |
| `daemon/migrations/versions/*` | 1 | **ONE FILE ADDED** — the `instance_supersessions` table (§8.5) — additive + reversible, the version prefix checked for uniqueness at stage time (`daemon/migrations/runner.py:29-46`) |
| `daemon/services/settings_service.py` | 2 | +2 `MANAGED_KEYS` rows (the act switch + the read-error lever, §7.6) |
| `docs/guidelines/guideline-absent-config-neutral.md` | 2 | +2 rows (12 + 13), +4 pins (MERGE-CLEAN) |
| `tests/unit/test_guideline_absent_config_neutral_pins.py` | 2 | +2 count constants (36 → 40) |
| `daemon/services/instance_messaging.py` | 3 | G1, G2 fences |
| `daemon/manager.py` | 3 | G3 fence |
| `daemon/tools/instance.py` | 4 | +1 fence call (MERGE-CLEAN) |
| `daemon/sources/registry.py` | 4 | the `/new` choreography (Shape A — §2.3) + the **explicit catch of the typed refusal BEFORE the generic `except Exception` arm** (`:1678-1683`) ⇒ the chat TRANSLATES, never swallows (§2.10(b), §3.4) |
| `daemon/sources/mapper.py` | 4 | the auto-heal at the resolution return (`:471-477`) + the binding-key match guard + the typed `SupersededBindingRefusal` (§3.7) |
| `daemon/repositories/source/repository.py` | 4 | the NEW `repoint_instance_mapping` **CAS** (§2.2) |
| `daemon/services/schedule_fire_watch.py` | 4 | the E13 arming-site fence (§3 row B29) — a superseded creator gets no new watch row |
| `daemon/services/work_notifier.py` | 4 | the E15/E16 machine dispositions — drop the row, **no compensation** (§3.4, §4.4(d)) |
| `daemon/services/auto_continue_boot_pass.py` | 4 | the boot auto-continue exclusion (§3 row B12, P-10) — **the caller, not the repository** (C4) |
| `daemon/services/boot_consistency_reconciler.py` | 4 | the additive superseded exclusion on the boot-recovery candidate set (a fenced RUNNING row is a boot-recovery candidate) |
| `daemon/sources/adapters/scheduler.py` | 4 | the reuse-resolution fence (U2) |
| `daemon/services/scheduled_fire_supervisor.py` | 4 | the re-drive refusal (U4) |
| the remaining §5 surface modules | 4 | +1 fence call each |
| the NOT-WIRED releaser modules + `question_pause_set.py` | 5 | +1 releaser fn / the tombstone clear |
| `daemon/services/instance_lifecycle.py` | — | **NO EDIT in `5756-5869`**; elsewhere only with Q-B's coordination |
| `daemon/repositories/task/repository.py` | — | **NO EDIT** (the claim gate + the auto-continue selector are both fenced elsewhere). **C4:** its `heartbeat_emit_stuck` disjunct (`:4802-4824`) bypasses the status exclusion entirely, so a superseded row's Task can be claimed through it — the fence is consulted at that disjunct in the caller, not by editing this file. |
| `daemon/repositories/instance/**` | — | **NO EDIT** (MERGE-CLEAN) |
| `daemon/repositories/project/repository.py` | — | **NO EDIT** (U6 — Emperor-facing, O-16) |
| `daemon/config.py` | — | **NO EDIT** (owned by another lane) |
| `daemon/services/supersession_reconcile.py` (NEW) | 6 | the spec builder + the executor + the boot sweep |
| `daemon/api.py` | 6 | ONE registration block + ONE boot-half block |
| `daemon/services/metrics_query/wiring/w7.py` (NEW) | 7 | the F26 registration |
| `daemon/services/metrics_query/wiring/__init__.py` | 7 | +1 import, +1 call |
| `daemon/services/metrics_query/wiring/vocab.py` | 7 | +4 label vocabularies |
| `daemon/services/metrics_query/wiring/adjudication.py` | 7 | +3 rows (verdict, family, band) |
| `daemon/services/event_registry/catalog.py` | 7 | +2 `KindSpec`s |
| `daemon/tools/instance_read.py` | 7 (own) · **9 (the census DETECTOR — §12.2; the census's ONE ceremony commit lands AFTER phase 7's commit — same file, sequential commits)** | +1 payload key · the census detector beside `never-dispatched-husk` |
| `daemon/services/observer_channel/writer.py` | 7 | **ONLY** if §3/§5 decide on observer-channel events — the kind MUST be underscore-shaped |
| the `tests/unit/test_supersession_*.py` (NEW — **twelve** after the architecture-review pass; B10 reconciled: the Phase-8 list and §10.4 agree on 12) | 8 | the property tests |
| `test/packs/chat_bound_supersession_fence.sh` (NEW) | 8 | the pack script |
| `.agents/tester/PACKS.md` | 8 (own) · **9 (the census's pack row — §12.2's ONE ceremony commit)** | APPEND-ONLY, at the END of the file (Q-C) · the census's row |
| `daemon/tools/instance_ops.py` | 9 | the explicit, audited RETIRE ACT (dry-run by default, §12.2) |
| `daemon/tools/_tool_registry.py` | 9 | the NEW PRIVILEGED tool category — the 4 registry entries (`PRIVILEGED_TOOL_CATEGORIES` 24 → 25) |
| `agents/ari/meta.json` | 9 | the ari `tools.allow` tail entry (ari-EXACTLY; §12.2) |
| `daemon/checkpoint_metrics.py` | 9 | `VOCABULARY_VERSION` **12 → 13** (the census's ONE ceremony commit; §6.6) |
| `.agents/shared/metrics/tool-categories.json` | 9 | **REGENERATED 67 → 68** (never hand-edited; §12.2) |
| the 20 grep-derived pin files (19 test files + `test/packs/metrics_read_mutation_matrix_test.py`) | 9 | **RE-PINNED** — the count assertions move 24 → 25 across 15 sites in 14 files |
| `tests/unit/tools/test_supersession_census.py` (NEW) | 9 | the census's own pins (§12.6's P1–P7) + the registration test |
| `daemon/services/task_processor.py` | 4 | the claim-gate fence consult at the `heartbeat_emit_stuck` disjunct's CALLER (`claim_pending_task`, `:1855`; §3 row B31) — `daemon/repositories/task/repository.py` stays NO EDIT (C4) |

---


## 12. The one-time cleanup census (D13)

> This section owns the census. §5 owns the classifier; §4 owns the release list; §6 owns observability; §7 owns the kill switch; §8 owns schema; §9 owns the reconcile; §10 owns the tests. Nothing normative from those sections is restated here — they are referenced by number.

### 12.1 What the census is

A **dry-run census TOOL** that lists **legacy zombies** and **standing-duty sessions WITH THEIR ARMS**. It executes nothing by default. An explicit, audited act applies. The census is the only coverage for classes the fence cannot reach (a binding-keyed fence has nothing to bind to — see §15).

**THE CENSUS GAP (front door, binding):** the live per-instance counts (watch rows, arms, room memberships, pending questions, queued messages) are **OUT OF REACH from this lane** — the live DB is remote and credential-gated and `/api` answers `302 → /api/auth/login` (doc 02 §Q-rows 17–18, tagged NOT FOUND). ⇒ **The census is a TOOL THE PLAN SHIPS, dry-run by default. Do not plan around numbers you do not have.** The front door has been asked for the live numbers separately.

### 12.2 The tool surface — and the exact cost of an ari-only grant

The census is **read-only**, so it is a detector in the existing `instance_read` family, beside `never-dispatched-husk` (`daemon/tools/instance_read.py:1284-1298`), reported inside the `instance_health` payload's `detectors` list (`daemon/tools/instance_read.py:1240-1258`). The **act** is a separate tool in the existing `instance_ops` family — the protected-target audited-act family whose ladder, confirmation/provenance split, dry-run fork, audit rows and budget rails already exist (`daemon/tools/instance_ops.py:1448` is the family signature precedent: `id: str, message: str = "", reason: str = "", dry_run: bool = True`).

**⇒ THE ROUTE IS RULED: A NEW PRIVILEGED CATEGORY, HELD BY `ari` ONLY (front-door default), DRY-RUN BY DEFAULT.** (decisions.md D-46 — this supersedes the earlier "RECOMMENDATION — NO new privileged category" reading.) **The census's read surface and its act move under a NEW privileged tool category whose holder set is `ari` EXACTLY.** **The explicit, audited retire act is the ONLY way this feature changes state** — the census itself executes nothing (dry-run by default: the tool's `dry_run` default is `True`, `daemon/tools/instance_ops.py:1448`'s family signature precedent), and the apply path is an audited act with a receipt. **PER-ACT CAP (B-non-blocking-4): `25` acts per rolling 24 h per caller instance — ari-only + dry-run default + audit-row-only already hold; the cap is the numeric bound, exceeded ⇒ a typed refusal, NO act, ONE audit row, ONE counter fire.**

**The body-gate route (recorded, NOT taken).** The front-door default is **ari only**, and that was reachable without a new category:

| Layer | Mechanism | Cost |
|---|---|---|
| READ side (the census) | the census detector's tool body carries an **ari-only body gate** | the house's two-layer rule: *"a literal tool name in an allow list bypasses the category gate entirely — so every tool body ALSO calls the one shared module-level helper"* (`daemon/tools/instance.py:3004-3008`); `instance_read` has 2 holders (ari + maintenancer) per doc 03 §Q6.3's holder census, so a body gate is what narrows it to ari |
| WRITE side (the act) | the existing `instance_ops` body gate `_is_instance_ops_authorized` (`daemon/tools/instance_ops.py:231-244`, fail-closed, ONE shared helper called by ALL SIX bodies) with `INSTANCE_OPS_AUTHORIZED_AGENTS = frozenset({"ari", "maintenancer"})` (`daemon/tools/instance_ops.py:172`) | narrow the frozenset, or add a second gate — either way **zero ceremony ordinals move** |

**⇒ THE PIN CEREMONY COST OF THE RULED ROUTE — ONE COMMIT, FIVE ORDINALS (doc 03 §A.2.4 variant (ii), cross-checked against §Q6.3).** **ALL FIVE of the following land in ONE commit** — they are not separable, because the category count, the vocabulary version, the regenerated artifact and the pin files move together:

1. **4 registry entries** — the `PRIVILEGED_TOOL_CATEGORIES` member (`daemon/tools/_tool_registry.py:494-969`, **24 → 25**); the `CATEGORY_MODULES` entry (`:1350`); the names in `DYNAMIC_TOOL_NAMES` (`:26`) and `KNOWN_TOOL_NAMES` (`:1783`); plus the construction extend in `daemon/tools/instance.py`.
2. **The ari meta.json tail entry** — `agents/ari/meta.json:11-55`, the `tools.allow` array in **tail position** (the array-ORDER pin `tests/unit/test_board_registration.py`; the prose at `daemon/tools/_tool_registry.py:481-485`). Nothing in any other agent's meta.json (ari-EXACTLY).
3. **Metrics vocabulary** — `daemon/checkpoint_metrics.py:301` `VOCABULARY_VERSION` **12 → 13**, with the constant and the artifact moving in the SAME change (`:280-300`).
4. **The regenerated artifact** — `.agents/shared/metrics/tool-categories.json` **67 → 68**, via `ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=<path>` (`tests/unit/tools/test_tool_category_artifact.py:18-24`).
5. **The grep-derived pin files** — **20 pin files** re-pinned (19 test files + `test/packs/metrics_read_mutation_matrix_test.py`); the count assertions move **24 → 25** across **15 sites in 14 files**; a new mutation target in the matrix pack (*"a category with no mutation target is not covered by the matrix"*, `daemon/tools/_tool_registry.py:470-475`); a new registration test (copy `tests/unit/tools/test_live_view_qa_registration.py`); a `.agents/tester/PACKS.md` append-only row.

⇒ **5 ceremony ordinals moved, in ONE commit.** **This is the price of "ari only" via a new category, and it is now PAID — the body-gate route is NOT taken.** (decisions.md D-46; §11.3's ownership map names the files.)

### 12.3 THE HOUSE RULE — the census carries NO `kind=` token

**The rule (binding):** *a read-only measurement lane carries NO `kind=` token — only disk-cleanup and worktree-reclaim exist, so stamping a read-only run with one makes every token-consuming census read it as a writer; the consumer discounts the token by author.*

**Code:** the token vocabulary is `KIND_TOKEN_RECLAIM = "worktree-reclaim"` and `KIND_TOKEN_DISK = "disk-cleanup"`, with `CLEANUP_KIND_TOKENS = frozenset({…})` (`scripts/maintenance/disk_inflight_detector.py:732-733`, `:736` — doc 03 §C.5, re-read by the assembler). The parser is `extract_kind_token` (`scripts/maintenance/disk_inflight_detector.py:748-770`): the FINAL NON-EMPTY line only (`:761-765`), `rstrip()` with **no `lstrip`** (`:766`), `re.fullmatch(r"kind=([a-z][a-z-]*)", final)` (`:767`) ⇒ an indented token is invisible forever and a mid-string mention returns `None`.

**⇒ CONSEQUENCE 1 (the rule as applied):** the **DRY-RUN census carries no token**; the explicit **APPLY act carries one**. The act's tokens are `kind=instance-supersede`, `kind=instance-supersede-skip-standing-duty`, `kind=instance-release` — each as the FINAL non-empty, unindented line of whatever text the second actor reads.

**⇒ CONSEQUENCE 2 (a trap the plan must not walk into):** the three supersede tokens **must NOT be added to `CLEANUP_KIND_TOKENS`**. That frozenset is the *disk* detector's vocabulary; widening it would make a cross-project disk census read a supersession act as a disk-cleanup writer — the exact false-in-flight the house rule forbids. The supersede act needs **its own consumer**, not a widened one.

**⇒OPEN-1 (where the second actor's parser comes from):** `daemon/` imports the parser **NOWHERE** — the only in-repo consumer reaches it through an explicit `sys.path.insert` in `tests/unit/test_skill_dispatch_grammar.py:179` (doc 01 §Q7.6 (1)). A daemon-side census reading the supersession record therefore has no parser today. **What would settle it:** either the parser is re-homed into the daemon package (a new import site, no behaviour change) or the record carries the token in a structured column (`action`/`reason`) and the rule is restated in daemon code at the read site. Until then the token is *authored* correctly but *not machine-parsed* by any daemon consumer. ⇒ the plan's read surface (§5) MUST restate the grammar where the second actor reads it (doc 03 §C.5 / doc 01 §Q7.6).

### 12.4 The census's own surface — the five classes, and the arms

§5 owns the classifier and the five-class read surface (current · superseded · standing-duty · legacy-zombie · husk). The census is **one projection of §5**, and it must add exactly one thing §5 does not have:

**An OWNER-LEVEL arms view.** Arm ownership is **not readable from the agent-facing schedule listing at all**: `task_schedule_list` (`daemon/tools/scheduling.py:206`) returns, per its own `_full_doc_` (`:353-379`), only `source_id, label, status, recurrence, local_time, timezone, next_run_at_local, next_run_at_utc, agent, project_id, last_run_at, last_execution_status, window` — **no owner instance, no bound instance, no `bound_to_caller`** — and it filters by **AGENT** (doc 03 §C.9). The owner facts are `instance_mappings.mapping_metadata["bound_to_caller"]` (`daemon/tools/self_alarm.py:979`) and `source_configs.config["creator_instance_id"]` (`daemon/services/scheduling_service.py:1180`).

**The census's per-row payload** (the census's OWN surface, distinct from §5's per-instance projection):

| Field | Carried because |
|---|---|
| `instance_id`, `class` | the five-class label (§5), provenance-tagged |
| `binding` = `{source_id, external_user_id}` | the binding key is `(source_id, external_user_id)`, unique in `instance_mappings` (`daemon/repositories/source/models.py:141-147`) |
| `arms[]` = `{label, recurrence, next_run_at_utc, armed}` | `armed` is **DERIVED** — `is_armed(enabled, status)` (`daemon/services/scheduling_service.py:680-690`) over the `enabled`/`status` **columns** (`daemon/repositories/source/models.py:113`, `:115`); `next_run_at_*` is derived by `row_next_run` (`:693-710`). **Neither is ever persisted.** |
| `evidence` + `advisory: true` | (d′): the classification is ADVISORY until an explicit act runs (§12.5) |
| `eligible_act` | which act, if any, the census would permit (§12.7) |

### 12.5 The advisory-only classification rule

**(d′) is binding:** LEGACY ZOMBIE = a detached chat-origin instance with no armed schedule; it is **out of `/new`'s reach**; its classification is **ADVISORY until an explicit act runs**.

**The house's own shape for an advisory read** — the husk detector's own words: *"This NEVER repairs anything. It reports what looks sick so you can decide what to do; the acts are separate tools"* (`daemon/tools/instance_read.py:1278-1280`). ⇒

1. **No automatic release, no automatic supersede.** The census is read-only; the only writer remains the explicit act.
2. **The advisory label survives INTO the act's preview** — the act's dry-run preview reports the same classification it would act on (the `act_gate` / `act_gate_would_pass` precedent, `daemon/tools/instance_ops.py:52-58`), so the operator confirms on evidence, not on the label's authority.
3. **The armed predicate OVERCOUNTS, by design.** An ARMED row can be **WEDGED**, not standing-duty: a one-shot skipped by the boot lateness cap stays `enabled` + non-terminal with nothing dispatching (`daemon/tools/self_alarm.py:600-607`) ⇒ `enabled ∧ armed ∧ bound` counts wedged rows. **The classification is ADVISORY and must never release anything by itself** (doc 02 §Q-rows 25, 32; doc 03 §B.2).

**⇒IMPLEMENTATION CONSEQUENCE (flagged, load-bearing):** the schedule-release disposition is **CANCEL** (stated ONCE in §4.3; decisions.md D-14 is SUPERSEDED) ⇒ a released arm is a **cancelled** row ⇒ `is_armed` ALREADY excludes it (`{cancelled, stopped}`, `daemon/services/scheduling_service.py:690`) ⇒ **the census never lists it as ARMED, and NO new `is_armed` exclusion, NO new `SourceStatus` member and NO REST-mirror edit are needed.**

### 12.6 The PIN SET for the census

Each pin is **RED at base and GREEN at head**, with the mutation named (the house's A/B convention). Pin by NAME + assertion text, never by a drifting position; write the pin only AFTER the target's last edit.

| # | Pin asserts | Mutation that must redden it |
|---|---|---|
| P1 | the census tool is registered and its dry-run default is **True** (family precedent `daemon/tools/instance_ops.py:1448`) | flip the default to False |
| P2 | the census **mutates nothing** — no instance row, no audit row, no schedule row is written | make the census call the release path |
| P3 | the census's output text contains **no `kind=` line** — the forbidden token kept WHOLE in the fixture (limit ≥ token length) **and its prefix scanned** | stamp the census output with `kind=instance-supersede` |
| P4 | the act's output carries `kind=instance-supersede` as the **FINAL non-empty, unindented** line | indent it (the parser's `rstrip()` without `lstrip` ⇒ invisible forever, `scripts/maintenance/disk_inflight_detector.py:766`); move it mid-string; delete it |
| P5 | the census's classification is **advisory**: the census writes no row, and the act's preview reports the same class it would act on | make the census auto-release a legacy zombie |
| P6 | the census is **ari-only** (the body gate refuses a non-ari agent) | widen the gate set |
| P7 | a registration pin in the house shape + an append-only `.agents/tester/PACKS.md` row | — (registration, not mutation) |

**Pre-ship hygiene (house rules, applied to the new pin file):** scan for **tautological asserts** (`X or True` is dead code — delete, do not substitute); a pin proving *"the forbidden token must never appear"* must keep the token **WHOLE** in the fixture and scan its **prefix**; never cite a drifting line — cite the assertion text.

### 12.7 The un-supersede — NOT safe for the first ship

The brief asks for "a user-origin-only un-supersede **if the design makes it safe**". **It does not, for the first ship**, and the plan says so rather than deferring it:

1. **The released handles are DROPPED, not inherited** (D7) ⇒ an un-supersede cannot restore them: the instance would come back **armless**, and the arms it lost are exactly the cost the Emperor complained about. An un-supersede would have to re-mint the arms — that is a *re-arm* act, not a reversal.
2. **The fence's predicate** would need a third state (ALIVE / SUPERSEDED / SUPERSEDED-THEN-REVERSED), and the record would need a reversal row — the `outcome` vocabulary is FIVE values (`daemon/repositories/instance_ops/repository.py:59-64`) on a plain TEXT column with **no CHECK** (`daemon/repositories/instance_ops/models.py:152`), so a new `action` string is free, but the in-flight/done distinction for a reversal needs its own action + counter.
3. **The user-origin restriction** would ride the provenance columns (`provenance_class`, `provenance_depth`, `root_source`, `root_message_id` — `daemon/repositories/instance_ops/models.py:158-172`) — available, but only meaningful once the supersede row itself carries user-origin provenance (decisions.md D-03).

⇒ **The census reports the candidates; the act is a separate, explicit, audited decision.** If the Emperor wants the un-supersede, it is a **second ship with its own ruling** — not a flag on this one.

### 12.9 D13 explicit invocation

The supersede act is **ALSO explicitly invocable** — audited, **dry-run by default** — for (a) cleaning up already-superseded-but-alive instances ONCE and (b) any replacement path that is not the chat command. This is the SAME tool surface as the census's act (§12.2's `instance_ops` family tool, `daemon/tools/instance_ops.py:1448` precedent with `dry_run: bool = True`), NOT a sibling family — one tool, two call sites (implicit via `/new` and explicit via the act). **THE ROUTE IS RULED (D-46): a NEW PRIVILEGED ari-only category — the body-gate route is RECORDED, NOT TAKEN (§12.2), and is NOT the default.** The act sits under the new category with `dry_run: bool = True` inherited from the `instance_ops` family signature (`daemon/tools/instance_ops.py:1448`); the body-gate alternative (`_is_instance_ops_authorized`, `daemon/tools/instance_ops.py:231-244`, narrowed to ari) remains recorded only as the rejected zero-ceremony option. The pin ceremony cost of the RULED route is one commit: 4 registry entries (`PRIVILEGED_TOOL_CATEGORIES` 24→25, `CATEGORY_MODULES`, `DYNAMIC_TOOL_NAMES`, `KNOWN_TOOL_NAMES`), the ari `meta.json` tail entry (`agents/ari/meta.json:11-55`), metrics vocabulary `VOCABULARY_VERSION` 12→13, regenerated `.agents/shared/metrics/tool-categories.json` 67→68, plus 20 grep-derived pin files re-pinned — all in ONE commit. **Who may hold it: ari only** (front-door default).

**C2 (R3 amendments):** the EXPLICIT retire act runs the **SAME release set at T**, including **`release_room_presence(instance_id)`** (membership leave + instance-global `working_tags` clear) — a retired session leaves **no tag set behind**. (The membership half already exists via `leave_room`, `daemon/repositories/room/repository.py:1155-1167`; the tags half is the new `release_room_presence`.) **C1 consequence:** after the membership release the instance leaves the room roster and the roster renders `working_tags` for live members only, so its stale tag set is invisible to the channel map; the residue is a stale `working_tags` field on the instance row — no misroute, no wake, no spend. **Branch taken (membership):** membership release at T via the existing **SERVICE-LEVEL** `leave_room` (`daemon/repositories/room/service.py:401-416` — it off-loads to the data layer `daemon/repositories/room/repository.py:1155-1167` and adds the F-3 content-free `room_left` lifecycle broadcast), wired into the supersede release as an additive act — NOT terminal blanking — **because the MEMBERSHIP ruling's service-level check WAS MADE and it FOUND one**: a whole-daemon census for a leave/depart/kick entry point returns exactly three definitions (`daemon/repositories/room/service.py:401` the service, `daemon/repositories/room/membership.py:494` the shared module-level helper, `daemon/repositories/room/repository.py:1155` the repo method) and NOTHING else in `daemon/`; the service leave's ONLY production caller today is `daemon/services/joined_room_context.py:1232`. **So no new room machinery is needed for the leave itself** — the sweep, the owner-safe variant and the tags clear are the owned Phase-5 work. The owner-safe variant (`RoomLeaveOwnerError`) is still required for owner rows; until it lands, an owner's **name** may still render (tags blanked either way). The roster-reading pin ("the superseded instance is rendered in no roster") — **P-ROSTER-INVISIBLE (§10.2)** — holds for non-owner rows now and for all rows once the owner-safe variant lands; **that pin is the property that must hold in BOTH branches** (the service-level leave, or terminal blanking had no service-level leave existed) — the branch changes only HOW the property is reached, never WHETHER it is.

## 13. Rollout

### 13.1 What this rollout is — and is not

- **Stage only.** **NO live promote, NO daemon restart, NO live config flip.** The ceremony is the Emperor's.
- **The version slot is derived LIVE at stage time. NEVER re-cut a pushed tag.** `scripts/upgrade/stage.sh:195` requires an explicit `VERSION` (no default, no auto pull) and exits `78` without it; `:199-201` rejects any value that is not a plain version token.
- **Do NOT touch the ceremony queue.**
- No live DB write, no live instance touched (no pause / terminate / nudge / message), no prod credential in this plan's scope.
- **REPORT ITEM (B-non-blocking-3 — DO NOT FIX here):** on a binary rollback the tombstones survive as an orphan table while the OLD binary has no fence ⇒ pending/committed predecessors become revivable again; the new migration's DOWN block matches `stage.sh`'s destructive-DDL grep ⇒ an explicit **`ENSEMBLE_ROLLBACK_SAFE`** adjudication is required at stage time. Flagged for the stage-time adjudication and the final report (Open item 45).

### 13.2 The promote-restart interaction — auto-resume is a REQUIREMENT, and it is a FENCE site

**House rule (binding):** *Promote restarts the daemon: the ceremony MUST carry in-flight work across the restart with NO operator pause.* Auto-resume is a requirement, not a nicety.

**⇒ THE ROLLOUT-RELEVANT FINDING:** the boot auto-continue pass re-drives instances that were `status='running'` at the restart — *"The pass continues every instance that was `status='running'`"* (`daemon/services/auto_continue_boot_pass.py:9`), *"**RUNNING-only (D7 / G3):** strict `status='running'` task"* (`:27`), entry point `continue_running_instances_after_restart` (`:461`; invoked once at lifespan startup, after the wake sweep and before the upgrade journal sweep's periodic tick, `:467-472`).

⇒ **A superseded instance that was RUNNING at T would be re-driven by the next boot** unless the supersession fence is consulted inside that pass. **This is the one place the rollout touches the auto-resume path, and it touches it by ADDING A REFUSAL — never by pausing or delaying work.** The auto-resume requirement is therefore not weakened by the fence; the fence makes the resumed turn refuse.

### 13.3 The schema surface at stage time

- **The supersession record adds ONE migration** — the DEDICATED supersession table (§8.5), additive + reversible; the ledger (`instance_ops_audit`) keeps the ACT rows and is NOT edited (clarification 1: the record shape is chosen on CAPACITY — the successor id and the binding key have no first-class home in the ledger). ⇒ one new `daemon/migrations/versions/*.sql` file for the record; PG migrates at boot via `SQLModel.metadata.create_all`.
- **The schedule-release disposition is CANCEL** — `cancel_schedule` → `enabled=False` + `status='cancelled'` (stated ONCE in §4.3; decisions.md D-14 SUPERSEDED) ⇒ **NO new `SourceStatus` member and NO REST-mirror edit** (`SourceStatus.CANCELLED`, `daemon/repositories/source/models.py:20-37`, and the lowercase Pydantic/REST member `cancelled`, `daemon/models/source.py:20`, both already exist; `is_valid()` is untouched) ⇒ **no `.sql` file**.
- **The deferred-delivery receipt row is PRESERVED and closed with an EXISTING `ExecutionStatus` member** — `ExecutionStatus.SKIPPED` (`daemon/repositories/source/models.py:40-62`; the member already exists and is written today for a skipped delivery, `daemon/sources/adapters/scheduler.py:4097`) — **NO new `ExecutionStatus` member is added**; `schedule_executions.status` is a plain `str` column (`:246`) ⇒ **NO migration**.
- **Migrations are never in the pipeline scripts** (PostgreSQL is migrated at boot).

### 13.4 The rollout order

1. Merge the branch to the tip; the pin set (§10) is green at head and red at base.
2. **Stage** — the version slot is derived live at stage time; the stage freshness guard (L1 tip-identity / L2 provenance) and the provenance re-hash run inside the stage script, not here.
3. The fence ships **default-ON** behind the kill switch (§7, §13.5); the census ships **dry-run by default** (§12).
4. The ceremony — the Emperor's, with the auto-resume constraint of §13.2 honoured.

### 13.5 The kill switch at rollout time (D14)

- **Default-ON with a documented kill switch** (D14); **an absent config resolves to NEUTRAL** for everything else this plan touches (`docs/guidelines/guideline-absent-config-neutral.md:17`). **THE OFF PATH (B9 ruling, stated ONCE in §2.3): the switch is read at S0, BEFORE S4's mint; OFF selects the LEGACY `/new` path WHOLESALE — delete the binding, terminate the predecessor, mint the successor — with NO supersession record and NO fence; OFF NEVER mints an orphan S.**
- **Shape:** `ManagedKeySpec` (`daemon/services/settings_service.py:200-255`), the `MANAGED_KEYS` registry (`:315`), the worked example `wedge_notice_emission_enabled` (`:949-966` — `config_path=None` ⇒ DB/ENV-only, default True, `requires_restart=False`); runtime read `svc.get_overrides().get(KEY)` (`:1478-1483`) wrapped **fail-open**; absent ⇒ the registry default.
- **The pin that proves it:** `tests/unit/test_guideline_absent_config_neutral_pins.py` — `EXPECTED_PIN_COUNT` + `MIN_PINS` floor, the criterion byte-for-byte (`:127-131`), mutation legs M1–M8 + restore R1 (`:85-97`), registered in `PACKS.md`. An exception row costs **5 columns + a PINNED code site** (LINE/RANGE pins ONLY for files no sibling module edits in the same merge; TOKEN otherwise) + in-code exposure.

### 13.6 The rollout's own risk statement (one line)

The rollout's only live-side exposure is the **boot auto-continue pass** (§13.2): if the fence is not reachable from that pass, a superseded instance that was RUNNING at T is re-driven on the next daemon start. The fence's reachability from the boot pass is therefore a **release-gate item**, not a follow-up. **ASSIGNED (B10): `tests/unit/test_supersession_reconcile.py` (P-10) + the `chat_bound_supersession_reconcile_unit_test` pack row; the mutation is the caller post-filter in `daemon/services/auto_continue_boot_pass.py`, never `task/repository.py`.**

---

## 14. The Emperor's decisions

These are the decisions that are **HIS**. Each is one line of recommendation plus what changes if he rules otherwise. Nothing here is a request, and nothing here is a risk being carried open.

**E1 — THE BINDING UNIT.**
*Recommendation: keep the implemented channel-scoped key* — a Discord guild message binds `{guild}:{channel}` with **no user component** (`daemon/sources/adapters/discord/adapter.py:1030` DM `dm:{user}`, `:1038` thread, `:1041-1042` regular channel), and the unique constraint is on `(source_id, external_user_id)` (`daemon/repositories/source/models.py:141-147`) — *because the Emperor's words are "bind the instance lifecycle to the chat channel".*
**What changes if he rules per-user:** the binding key becomes `(guild, channel, user)` — a **new unique constraint (a migration)**, a **new dispatch resolution in the mapper**, a **new mapping write at the ingress**, and **different test fixtures**; and `/new` stops evicting other users' sessions. **The cost of keeping the channel-scoped key, stated plainly: one user's `/new` supersedes everyone else's session in that channel.**

**E2 — DOES A SUPERSEDED ASKER STILL GET ITS ANSWER?**
*Recommendation: REDIRECT the pack to the successor* — only a redirect preserves the human's answer; today a terminal asker gets a hard `410 ANSWER_TARGET_TERMINAL` (`daemon/routers/answer_helper.py:226-236`) and an error/failed asker is **revived** to deliver (`resume_route="revived_error_target"`, `:237-249`).
**What changes if he rules REFUSE 410:** the human's answer is lost and the successor never sees it — cheapest to build, worst for the human. **If he rules DELIVER-WITHOUT-A-TURN:** the answer lands as an SSE/HTTP response but no agent turn runs, so the successor's context does not advance — a third delivery path.

**E3 — THE STANDING-DUTY DEFAULT.**
*Recommendation: a standing duty SURVIVES `/new`* — the binding moves to the successor; the predecessor stays **ALIVE and ARMED** as a detached standing duty; **no tombstone, no release**; and the skip is **LOUD** (an audit row, the counter `ensemble_instance_supersede_skipped_total`, and a line in the successor's opening context naming the predecessor and its arms).
**What changes if he rules "standing duties die on `/new` too":** the skip path disappears entirely — every `/new` terminates the predecessor and releases its arms, the `supersede_skipped_standing_duty` counter never fires, the census (§12) becomes the only coverage for armed sessions, and **the Emperor's own weekly disk-watch is disarmed and dropped by an ordinary chat `/new`** — precisely the class of loss the (b′) predicate exists to prevent.

**E4 — DOES THE STANDING-DUTY SKIP ALSO SKIP THE TERMINATE?**
*Recommendation: YES — the skip skips the terminate too* (the leader's resolution: P stays alive **and** armed); today's `/new` terminates the predecessor best-effort at `daemon/sources/registry.py:1265` with the failure **swallowed** at `:1267-1268`.
**What changes if he rules "terminate P, withhold only the supersession semantics":** P dies but its arms are **not** released and **no tombstone** is written — a dead instance with live arms, which is the cost problem the Emperor complained about; the arms then fire into a TERMINATED row and the **free revive** at `daemon/services/instance_messaging.py:3362-3377` brings it back.

**E5 — THE CADENCE LABEL IN THE SUCCESSOR'S OPENING CONTEXT.**
*Recommendation: label a re-arming one-shot with a PROXY cadence derived from the FIRE HISTORY* (`schedule_executions` rows for that `schedule_id` — `daemon/repositories/source/models.py:234-248`) and mark the label as a proxy — because **no persisted cadence exists**: the stored `recurrence` is `"once"` for both a one-off and a rolling row, the stored-vs-effective derivation exists only for CMS chain rows (`daemon/services/scheduling_service.py:977-982`), and no persisted self-re-arm counter or series id exists anywhere.
**What changes if he rules NO PROXY:** the arms line reads `cadence="once"` for his weekly disk-watch — a label that is literally false, and that he will read.

**NOTE (not a decision — a fact the plan must state). WHERE the opening-context line is injected.**
The successor's confirmation returns **without queueing a turn** (`daemon/sources/registry.py:1378` — `return  # Don't queue to agent`). The successor's **first turn** is therefore the user's **next chat message**, delivered by one of two lanes in the same ingress handler: the **live-injection lane** — `set_injection(instance_id, msg.content, source=…, echo_id=…)` (`daemon/sources/registry.py:1496-1502`) — or the **durable lane** — `self._manager.enqueue_message_job(...)` at `daemon/sources/registry.py:1607` (the durable dispatch block of the same handler; the callee's signature is `daemon/services/instance_messaging.py:3794-3812`). **Neither** `enqueue_message` (`daemon/services/instance_messaging.py:3601-3616`) **nor** `enqueue_message_job` (`:3794-3812`) **accepts a `context` parameter** ⇒ the agent-facing task-context seam (`daemon/tools/instance.py:130` `_TASK_CONTEXT_MAX_CHARS`, `:133` `_format_task_context`, stamped `context_kind="task_context"` at `daemon/services/instance_messaging.py:6044-6045`) is **not reachable from the chat ingress**.
**⇒ THE SEAM:** specified once, in §2.8 — the `[SYSTEM CONTEXT: …]` block in the turn-1 branch of `assemble_context_messages` (`daemon/services/context_messages.py:2608`). **Zero extra LLM calls ⇒ D9 holds.**
**The wording of the line is the designer's** (doc 03 §U24) — it is the `label · cadence · next fire` triple from E5 plus the predecessor's id.

---

## 15. An honest OUT-OF-SCOPE list

What this change does **NOT** cover. Each item names what would be needed instead.

1. **Instances superseded BEFORE this ships.** The fence is forward-only: it reads the **record**, and a pre-ship supersession wrote no record (nothing anywhere records "instance I was superseded by S at T"). ⇒ **the one-time census (§12) is the coverage**, and its classification is ADVISORY until an explicit act runs.
2. **Standing duties OUTSIDE the binding's reach.** An armed session bound to an instance that is **not** the binding's **current** instance is not reachable by `/new` at all ((a′) reads the binding's own mapping). ⇒ census territory, ADVISORY (d′).
3. **The husk class.** `797c93b3-cab3-47c4-b251-6f9dc0395d87` (schedule-fired, never dispatched), `4ae353b5-6bc8-4aaa-8b13-cc8e881812ab` and `af3dfb0b-396e-4a60-a409-0d81b0eab7dd` (chat-born, never dispatched) — **a binding-keyed fence has nothing to bind to**: a schedule-fired row carries no `original_source` and its arm binds to the **caller/creator**, not to the instance it spawns (`daemon/tools/self_alarm.py:969-982`; the non-reuse branch spawns a fresh instance per fire, `daemon/sources/adapters/scheduler.py:1490`, `:3040`). ⇒ **the census covers husks**; no fence, no sweeper (no sweeper targets an IDLE row with no Task today — doc 02 §Q-rows 10).
4. **`one_shot_max_lateness_seconds`.** Defaults to `None` = unlimited (`daemon/config.py:4032-4038`), so a pre-supersession one-shot can fire arbitrarily late into a superseded instance. **OUT OF SCOPE: `daemon/config.py` is OWNED BY ANOTHER LANE — do not touch it.** The gap is noted here and owned by that lane; a default cap would shrink the leak window without touching the fence.
5. **The un-supersede.** §12.7 — not safe for the first ship; a second ship with its own ruling.
6. **The late-reply wart.** See race window (iii) below — the invariant holds, the cosmetic wart does not.
7. **Anything I could not verify** is listed under `## Open items` in `decisions.md`, with the probe that would settle it.
8. **The zombie reaper's two defects (REPORT-ONLY, owned by another lane).** (C1.) (a) the TOCTOU guard `_has_live_work` (`daemon/services/job_queue_service.py:2379`) lacks the scan's self-shield exemption (the scan exempts the instance's OWN queued defer-lane rows via `daemon/repositories/instance/repository.py:2677-2681`; the probe does not); (b) the guard **FAILS OPEN** on probe error (`:2836-2841`) ⇒ a transient DB error during the re-check can turn a shielded (or superseded) instance into a TERMINATED one. **These two defects are REPORT-ONLY and are NOT fixed by this lane** — they are reported here and in `## Disagreements` (D-25). **⚠ CORRECTION to the earlier text in this item:** the claim "a superseded row is TERMINATED ⇒ the scan excludes it ⇒ **the reaper never selects it**" is true **only while the row is TERMINATED**; in the **crash window** the row is **RUNNING-but-fenced** and the reaper **CAN** select it ⇒ **this lane's protection is TWO mechanisms** (§3 row B25, §9.1 step 2, P-12): **the reconcile re-runs the P-scoped teardown so the row reaches TERMINATED, AND the scan's selection consults the fence.** The fence's protection still does not depend on the reaper's guard.
9. **Front-door rulings D1–D5, D15, D16 and R1–R4 are now SOURCED** via the amendment pass (see the §16 coverage table and the AMENDMENT entry in `## CHANGES`). They are no longer out-of-scope or unsourced; the only remaining unsourced items are the genuinely open ones in `## Open items`.

### 15.1 The four race windows doc 02 names — which this change closes and which remain

Doc 02 §"Transaction boundary and the four race windows" (`:139-152`); today's `/new` is **four independent commits** (delete mapping `daemon/repositories/source/repository.py:1330-1344` → terminate `daemon/services/instance_lifecycle.py:2701-2708` → spawn `:6024` → mapping UPSERT `daemon/repositories/source/repository.py:1244-1277`), with a guaranteed NEITHER-bound window.

| Window | Verdict | Why |
|---|---|---|
| **(i) Two `/new` in quick succession** | **CLOSED — with one addition this plan must make** | The leader's choreography re-points the binding **in place** in a **later CAS step** (two-phase Shape A: the tombstone + the ledger act row commit first, the CAS re-point follows — §2.2/§2.3; D-05's single-transaction claim is SUPERSEDED). For that to close (i) the re-point must be a **compare-and-swap on the expected predecessor id** — otherwise two concurrent `/new`s still race. **The leader's text says "in-place UPDATE" and does NOT name a CAS ⇒ the plan must add it.** With a CAS, the loser re-reads and re-runs against the winner's successor. |
| **(ii) A message inside the delete→upsert window minting a THIRD unbound instance** | **CLOSED** | The delete+insert is replaced by an in-place CAS re-point that runs after the tombstone (two-phase Shape A) ⇒ there is **no NEITHER-bound window** ⇒ a concurrent message resolves the binding to the current instance (P before commit, S after) and never mints a third. **One trap:** the mapping UPSERT **overwrites `mapping_metadata` wholesale** (`daemon/repositories/source/repository.py:1262-1270`) ⇒ the in-place UPDATE must **merge/preserve** `mapping_metadata`, or `bound_to_caller` is silently dropped and the stranger-spawn door re-opens (`daemon/sources/mapper.py:425-434`). |
| **(iii) `/new` mid-turn → predecessor RUNNING-and-unbound, late reply resolves its own `original_source`** | **THE INVARIANT HOLDS; THE WART REMAINS** | The tombstone (written BEFORE the re-point — Phase 1) means **no code path may start a NEW turn** on P after T. But P's **in-flight** turn is not cancelled by the tombstone alone — the terminate must still cancel the graph task (`daemon/services/instance_lifecycle.py:2684-2698`) — and P's **late final response** still resolves its delivery target from its own `original_source` (`daemon/services/message_processing_pipeline.py:834-836`, `daemon/services/instance_messaging.py:4825`) ⇒ **a message can land in the chat AFTER `/new`**. The invariant is not violated (that is the tail of a turn that *started* before T), but the Emperor will see it. **Out of the invariant's scope; recorded honestly.** |
| **(iv) Restart mid-sequence leaving no binding or an orphan idle row** | **CLOSED** | With the tombstone + re-point in **two phases (Shape A)**, a crash before the CAS re-point leaves the binding pointing at **P** (fenced — no NEITHER-bound state) and a crash after the CAS re-point leaves it pointing at **S**. The orphan-idle-row class (a crash between spawn and mapping write) disappears because there is no delete-then-upsert. **Condition:** S's mint and the re-point are one transaction, **or** the re-point is idempotent and retried by the reconcile (§9). |

---

## 16. A ruling-coverage table

**Disambiguation (read first).** Two DIFFERENT D-series exist in this feature's artefacts and they collide:
- **The front-door RULING series** — D6…D14, (a′), (b′), (d′) — the Emperor's binding rulings. **These are the plan's D-numbers.**
- **Doc 01's DEFECT series** — D1…D16 — the investigation's own defect IDs (`01-investigation-turn-start-surfaces.md:2151-2231`), e.g. doc 01's "D6" is *"Nudge on a graphless idle husk"* and has **nothing** to do with the ruling "D6 release list at T".

⇒ **Every citation below that names a D-number means the RULING series.** When a doc-01 defect is meant, it is written "doc 01 defect D-n". A normative list duplicated across two artefacts drifts silently; this table is the single disambiguation point.

**⚠ LABEL CONVENTION (B-non-blocking-1) — THREE series now named, one collision stated:** a bare **`D-n`** (single digit, e.g. D9) = the **RULING** series; a **`D-nn`** (two digits, e.g. D-22, D-38) = the **LEDGER** series in decisions.md; **"ruling D9" ≠ "ledger D-9"** — the two series collide by construction and must never be cross-read. **Full ledger renumber to `DEC-nn` is DEFERRED**: it would break every existing `D-nn` cross-reference across plan.md/decisions.md/docs — recorded as Open item 46 with the reason.

**POINTER CORRECTIONS APPLIED (B-non-blocking-1):** ruling D1→ledger D-38/D-22 · D2→D-39 · D3→D-17 · D4→D-22 · D5→D-40 · **D9→U-24 (was the WRONG D-36)** · **D10→U-14 (was the WRONG D-03)** · **D12→D-38/D-41 (was the WRONG D-03/D-35)** · D13→D-46/D-42 · **D14→D-51 (NEW — the kill switch had NO ledger decision at all)** · D15→D-43 · D16→D-44.

**⚠ THE CITATIONS IN THIS TABLE AND IN THE WHOLE PLAN ARE BASE-RELATIVE TO `8990fffde` — RE-VERIFY ON `fc11e0aec`.** The lane's base has advanced two commits; **do NOT mass-rewrite the line numbers** — they are base-relative by design and the one known shift is `daemon/sources/adapters/scheduler.py` (**+21** in the reuse-mode region, **+7** in the chain-detection region — see the head-of-plan note). **⇒ The "Anchor" column below is a re-verification checklist, not a set of facts to trust.**

| Ruling | Where this plan satisfies it | Anchor |
|---|---|---|
| **D1** — new terminal semantic `superseded` (durable tombstone) | §8 · ledger D-38 (D1 evaluation) · ledger D-22 (the two-phase ordering) | §8 — CLEAN SPLIT: `instance_ops_audit` keeps the ACT rows (who/when/provenance/verdict); a DEDICATED supersession table keeps the STATE MACHINE + HANDLE LIST (two ids, binding key, released handles, in-flight-vs-done); one new `.sql` (additive + reversible); capacity, not migration count, decided it |
| **D2** — scope = chat-created instances only | §5.6.2 · ledger D-39 | §5.6.2 — binding mapping eligibility; `instance_ops` protected predicate NOT reused (too broad / too narrow) |
| **D3** — keyed on the BINDING | §2 · §5.6.2 · ledger D-17 | §2/§5 — `instance_mappings` row for `(source_id, external_user_id)`; never "any new Ari instance" |
| **D4** — ordering: supersede predecessor BEFORE successor consumes binding | §2.2 · §2.3 · §2.10 · §9 · ledger D-22 | §2 — **Shape A**: mint S → tombstone (carrying S) → P-scoped teardown → in-place CAS re-point → releases → settle (§2.2/§2.3/§2.10) |
| **D5** — mid-turn stop at checkpoint boundary | §2.9 · ledger D-40 | §2.9 — **P-scoped cancel primitives** (`cancel_by_instance` `daemon/services/instance_lifecycle.py:3868-3870`, graph-task cancel `:3875`/`:3888`, `clear_injection` `:3907`) + the P-scoped teardown writing **TERMINATED** with the record already written; `pause_instance_cascade` is **REJECTED** (writes PAUSED, cascades to ROOT, leaves the row RESUMABLE) |
| **D6** — release list at T | §4 (the list) · §12.4 (the census renders the arms it releases) | §4 — every handle that could wake I is released at T; the census shows the same arms so the operator can see what a release would drop |
| **D7** — release, do not inherit | §4 · §12.7 | §4 — released handles are **DROPPED**, never auto-transferred to S; the census reports the loss rather than hiding it |
| **D8** — dispatched work is NOT killed | §4 · §4.7 · §3 row B25 · §9.1 | §4.7 — the P-scoped teardown skips the child cascade; **B25 corrected**: in the crash window the row is **RUNNING-but-fenced** and the zombie reaper **CAN** select it ⇒ **TWO mechanisms required** (reconcile re-runs the P-scoped teardown **AND** the scan consults the fence) |
| **D9** — cost: no farewell turn, no extra LLM call | §2.8 · ledger U-24 (the context line's wording; **NOT D-36**, which is the census's kind-token rule) | §2.8 — the skip's opening-context line is a typed `[SYSTEM CONTEXT: …]` block in turn-1 context assembly (`daemon/services/context_messages.py:2608`) — no model call anywhere in the supersession path |
| **D10** — budget: `/new` IS the authorisation | §3 · §4 · ledger U-14 (the budget rail; **NOT D-03**, which is the record home) | §3 — the supersede path composes with the `instance_ops` protected-target gate and **does not consume the shared terminate budget** (3/24h; 1/24h protected) — otherwise the second `/new` of a day would be refused; the audit row carries **user-origin** provenance |
| **D11** — failure visibility: loud + retried | §6 · §9 · §12.2 | §6 — a failed release emits a loud log + a counter; §9 — the boot reconcile retries it; the user is **never blocked** from starting the new session by a failed RELEASE |
| **D12** — the durable record of **what was released** | §8.2 · §8.5 · §12.3 · ledger D-38, D-41 (the read-surface fields) | **CLEAN SPLIT**: the ledger (`instance_ops_audit`) keeps the **ACT rows**; the **`instance_supersessions`** table keeps the **state machine + handle list**; **the fence is ROW EXISTENCE** (§8.2/§8.5) |
| **D13** — the one-time cleanup census | §12 · §12.2 · ledger D-46, D-42 | §12.2 — **a NEW PRIVILEGED TOOL CATEGORY held by `ari` ONLY** (front-door default), **dry-run by default**, with the explicit audited retire act as the ONLY way it changes state |
| **D14** — ships default-ON with a documented kill switch | §7 · §7.6 · §13.5 · **ledger D-51 (the kill-switch decision) · D-52 (NEW — the read-error lever)** | §7 — the act switch (ENDORSED) **plus the read-error lever** (§7.6): the fence's read-error default is **`fail_open`** (NEUTRAL = today's behaviour — a fence-read error ADMITS the turn, logged + counted + audited), and `fail_closed` is ONLY the operator's audited OPT-IN to trade availability for the invariant (D-52) |
| **D15** — standing constraints (portability, polling-core, additive+reversible, PG durable tier) | §9.11 · §8.5 · ledger D-43 | §9.11 — the reconcile on the P4 engine; no /proc or systemd assumptions; **ONE new table** (`instance_supersessions`), additive + reversible; Postgres durable tier |
| **D16** — prompt / shipped-skill surface | §12 · §11 (none for prompts) · ledger D-44 | §12/§11 — NO prompt-artifact edit (tool `_full_doc_` is the rule; opening-context line is a runtime context block); registration artifact `.agents/shared/metrics/tool-categories.json` only if a new privileged category is added; ari `meta.json` tail |
| **R1** — lifecycle bound to the chat | §5.6 · §12.binding | §5/§12 — an instance created from a chat channel has its lifecycle bound to that chat binding |
| **R2** — new instance for same binding ⇒ predecessor truly stopped | §2 · §2.10 · §3.7 | §2 — `/new` supersedes the predecessor; §2.10 — a CHAT message landing in the two-phase window is AUTO-HEALED to the successor or refused **LOUDLY** (`source_class=chat`), never swallowed; §3.7 — the mapper's target resolution is the named auto-heal seam |
| **R3** — "truly stopped" = system-enforced release of watches/triggers/schedules | §4 · §11 | §4 — R1–R16 release list; **Ari-room MEMBERSHIP: `leave_room` EXISTS but is NOT WIRED into terminate today** (S8 — its only caller is `joined_room_context.py:1232`; nothing in `instance_lifecycle.py` terminate) — **the supersede path WIRES the release explicitly**: the release act calls the **SERVICE-LEVEL** `leave_room` (`daemon/repositories/room/service.py:401-416`) per ACTIVE membership (additive; the service wrapper off-loads to the data layer `daemon/repositories/room/repository.py:1155-1167` and adds the F-3 content-free `room_left` lifecycle broadcast) rather than relying on the roster's ACTIVE filter + terminal blanking alone — **the MEMBERSHIP ruling's service-level check WAS MADE and it FOUND one** (whole-daemon census: the only leave/depart/kick definitions are `service.py:401` (the service), `membership.py:494` (the shared module-level helper), `repository.py:1155` (the repo method); the service leave's ONLY production caller today is `daemon/services/joined_room_context.py:1232` — nothing in `daemon/services/instance_lifecycle.py` terminate calls it), **so the branch taken is the SERVICE-LEVEL leave, NOT terminal blanking** — and **in BOTH branches the property that must hold is the SAME pin: P-ROSTER-INVISIBLE (§10.2) — "the superseded instance is rendered in NO room roster"** (the branch changes only HOW the property is reached, never WHETHER it is); **Ari-room WORKING TAGS are NOT released today** — they live on the INSTANCE (instance-global `working_tags` metadata, `daemon/repositories/room/service.py:500`) and need the NEW release function `release_room_presence(instance_id)` (§4 R16; owned by §11 PHASE 5). **⇒ R3 is PARTIALLY met: the working-tags element is OPEN until that function lands — it is not silently unimplemented.** **C1 (R3 amendments):** after the membership release the instance leaves the room roster and the roster renders `working_tags` for live members only, so its stale tag set is invisible to the channel map; the residue is a stale `working_tags` field on the instance row — **no misroute, no wake, no spend.** (Owner-row caveat: a superseded OWNER's **name** may still render until the owner-safe variant lands; tags remain blanked either way.) **Evidence:** `room/repository.py:1155-1167` (state → `left`, never deletes; OWNER raises `RoomLeaveOwnerError`), `room/service.py:401-416` (the SERVICE-LEVEL leave — the MEMBERSHIP ruling's service-level check, settled), `room/repository.py:944-978` (the membership reader `list_member_rooms` — R7's LIST cell, the SAME function R16 names), `:891` (the ACTIVE filter), `:896-921` (terminal blanking).
| **R4** — no revival (durable, restart-safe, checked inside the action's own path) | §3 · §9 · §10 · §10.2 (P-17) | §3/§9/§10 — fence reads the record; reconcile; tests; **P-17** — the two-phase window never swallows a user message (auto-heal → successor, else LOUD refusal), while the machine-source mirror (a schedule fire) is refused by the fence and SWEPT by the reconcile, including its deferred delivery |
| **(a′)** — `/new` supersedes AT MOST ONE instance (the binding's CURRENT one) | §3 · decisions.md D-18 | decisions.md D-18 — the binding's current instance is read **from the binding's own mapping**, never inferred from "has a chat origin" |
| **(b′)** — standing-duty = armed ∧ LIVE ∧ bound (ANY recurrence) | §5 · §14 E3 · §12.4 | §5 — the predicate is `is_armed(enabled, status)` ∧ `LIVE(A)` ∧ bound (§5.1: LIVE = status ∈ {running, starting} AND a future-fire signal AND not past the lateness cap); **`recurrence` is never read**; a rolling one-shot that re-arms itself IS standing-duty. **S9 (adjudicated): body wins — the coverage row now matches §5.1's `is_armed ∧ LIVE ∧ bound`; the LIVE narrowing is door-facing (three false positives excluded: fired-but-unconsumed, wedged past the lateness cap, errored adapter).** |
| **(d′)** — legacy zombie is ADVISORY until an explicit act runs | §12.5 | §12.5 — the census renders it with no authority; no automatic release; the act's preview reports the same class it would act on |
| **refinement #2** (front door, 2026-12-12) | §5 · §12.4 · §12.7 | §5 — the five-class read surface; §12.4 — the owner-level arms view the census must add; §12.7 — the explicit-act separation |
| **ruling update 23:10Z** | §5 · §12.5 · §14 E3 | §5 — the literal armed predicate (b′); §12.5 — legacy zombie advisory (d′); §14 E3 — the three loudness channels (audit row + counter + opening-context line) |
| **design caution 00:15Z** | §12.3 · decisions.md D-03, D-35 | decisions.md D-03 — every lifecycle act writes an auditable record **with a typed reason at the moment of the act**, including its in-flight state; §12.3 — *who else can see that a supersede is in flight?* ⇒ **the read surface**: `count_pending` (`daemon/repositories/instance_ops/repository.py:374`) + the per-target read (a **new** function — the ledger's readers are aggregate today) |
| **pointer 00:25Z** | §12.3 · decisions.md D-03, D-35, D-37 | decisions.md D-03 — the record lands on a **two-surface arrangement**: the **instance-ops ledger keeps the ACT rows** (who/when/provenance/verdict — one of the three named surfaces) and the **dedicated `instance_supersessions` table keeps the state machine + handle list** (two ids, binding key, released handles, in-flight-vs-done); the fence is **ROW EXISTENCE** in that dedicated table (§8.5). D-35 — the token rule must be stated **where the second actor reads it**; D-37 — the two-layer convention declared together |
| Ruling changed by the architecture review | Where the change is recorded |
|---|---|
| D4 (ordering) | §2.2 · §2.3 · §2.10 (Shape A) · `## CHANGES` (ARCHITECTURE REVIEW FIX 2) · decisions.md D-46/D-47 |
| D5 (mid-turn stop) | §2.9 (P-scoped primitive; `pause_instance_cascade` rejected) · `## CHANGES` (ARCHITECTURE REVIEW — Mid-turn stop amendment) · decisions.md D-46/D-47 |
| D8 (dispatched work not killed) | §4.7 · §3 row B25 · §9.1 (two mechanisms) · `## CHANGES` (ARCHITECTURE REVIEW FIX 2) · decisions.md D-49 |
| D12 (the durable record) | §8.2 · §8.5 (`instance_supersessions`; fence = row existence) · `## CHANGES` (ARCHITECTURE REVIEW — Record home amendment) · decisions.md D-46 |
| D13 (the census) | §12.2 (privileged `ari`-only category, dry-run by default) · **§11.2 PHASE 9 (the census SHIPS: phase + owner + files + AC + pack row)** · `## CHANGES` (ARCHITECTURE REVIEW — decision 1) · decisions.md D-46 |
| D14 (the kill switch) | §7 · §7.6 (read-error lever, **fail_open default**, `fail_closed` opt-in) · `## CHANGES` (ARCHITECTURE REVIEW — Kill switch amendment) · decisions.md D-46 |
| D15 (standing constraints) | §9.11 · §8.5 (one new table) · `## CHANGES` (CLARIFICATION 1) · decisions.md D-38/D-46 |
| (b′) (standing-duty predicate) | §5.1 · §5.2 (LIVE(A) conjunct; proxy liveness) · `## CHANGES` (ARCHITECTURE REVIEW FIX 3) · decisions.md D-46 |

### 16.1 The D-numbers that could NOT be sourced

**One-line note:** the front-door amendment and the architecture review supplied the remaining ruling numbers (D1–D5, D15, D16 and R1–R4); D12 remains sourced from doc 03's phrase "the D6/D12 record of what was released" (`03-investigation-healers-conventions-ownership.md:2453`, `:2473`, `:2505`). Anything genuinely still open (live DB counts, unknown merge verdicts) lives in `## Open items` and would be settled by the items listed there.

### 16.2 The rulings this plan satisfies that the brief did **not** number

These are recorded here so the coverage table is complete; each is carried by `decisions.md` under its own D-number, and each is traceable to a named source.

| Ruling | Where | Source |
|---|---|---|
| The tombstone is the fence; the binding move is the routing — **two-phase Shape A: tombstone + ledger act row = one txn; re-point = a later CAS; the reconcile heals** | §3 · decisions.md D-22 (D-05 SUPERSEDED) | leader's resolution (binding) |
| The armed skip **skips the terminate too** | §14 E4 · decisions.md D-18 | leader's resolution (binding) |
| The supersession record is a **dedicated record in the instance-ops audit family**, Tier-2 write-ahead, **not** a new `InstanceStatus` member — **as amended by the architecture review**: the state machine + handle list live in the dedicated `instance_supersessions` table (§8.5); the ledger keeps the act rows | decisions.md D-23 | leader direction 1 (amended by the architecture review) |
| The instance row stays **TERMINATED** | decisions.md D-24 | leader direction 2 |
| The fence sits at **both** gates plus the terminal revive write | decisions.md D-25 | leader direction 3 |
| **One predicate, many call sites**, with an enumeration test | decisions.md D-26 | leader direction 4 |
| Release the handles, **do not inherit** them | §4 · decisions.md D-27 | leader direction 5 |
| The read-only census carries **no** `kind=` token; the act does | §12.3 · decisions.md D-36 | front-door house rule |
| The three **negative controls** must not break | §10 · decisions.md D-32, D-33, D-34 | doc 01/doc 03 negative-control baseline |

---

## A15 — MessageQueue direct-insert sites: `source=` verification

The A4 discriminator fails open if any direct-insert path leaves `source` unset. Enumeration of every `MessageQueue(...)` construction site in the daemon (verified on `fc11e0aec`):

| # | File:line | Writes `source=`? | Value | Note |
|---|---|---|---|---|
| 1 | `daemon/manager.py:13840` | YES | `f"internal_report:{child}:{msg}"` | machine (internal_report) |
| 2 | `daemon/manager.py:13868` | YES | same | machine |
| 3 | `daemon/manager.py:14298` | YES | same | machine |
| 4 | `daemon/manager.py:14314` | YES | same | machine |
| 5 | `daemon/manager.py:14663` | YES | same | machine |
| 6 | `daemon/manager.py:14691` | YES | same | machine |
| 7 | `daemon/services/instance_messaging.py:3165` (the prelude) | YES | `source` (param) | chat/machine per caller stamp |
| 8 | `daemon/repositories/message_queue/repository.py:261` | YES | `source` (param) | chat/machine per caller stamp |
| 9 | `daemon/repositories/message_queue/repository.py:754` | YES | `mapping["source"]` | copied from the retried row |
| 10 | `daemon/services/child_reports.py:5621` | YES | `f"internal_report:{instance}:{msg}"` | machine |
| 11 | `daemon/repositories/task/repository.py:2765` | CONDITIONAL | `source = payload.get("source")` (may be `None`) | **LEADER RULING (cycle-3): NO EDIT to this file in this commission** (contested by an unmerged lane). The `None` case is handled AT THE DISCRIMINATOR — unclassified → drop + log + count, fail-closed with an audit trail (§3.4/§4.4(d)). The writer-side fallback stamp is a **FOLLOW-UP** (additive, once the file is free), NOT work in this commission. |

**Result:** 10 of 11 sites write `source=` unconditionally; 1 site writes it conditionally and may write `None`. **Leader ruling (cycle-3):** this commission does NOT edit `daemon/repositories/task/repository.py` (merge-contested lane); the `None` case is handled AT THE DISCRIMINATOR (unclassified → drop + log + count, fail-closed with an audit trail); the writer-side source stamp is a FOLLOW-UP (additive, once the file is free), not work in this commission.


## Open items

Consolidated from part-a1r (§Open items), part-a2r (§Open items O-1…O-17), part-b (§15.1 notes), and decisions-draft (§Open items OPEN-1…OPEN-8). Deduplicated. Each states what would settle it.

| # | Open item | What would settle it |
|---|---|---|
| 1 | Successor's first-turn context carrier — audit every `CONTEXT_KIND_` consumer for an exhaustive switch (compaction re-append `daemon/services/compact_executor.py:1557`, child-report filters `daemon/services/child_reports.py:1616-1618`/`:2521-2523`) | grep for `CONTEXT_KIND_` consumers + one compaction round-trip test |
| 2 | ~~Binding key the record carries — instance id only~~ — **CLOSED by the architecture review.** The record carries the binding key as **first-class columns** on the dedicated table: `binding_source_id` + `binding_external_user_id` (§8.5's DDL), alongside `predecessor_instance_id` + `successor_instance_id`. The fence keys on the **predecessor id**; the re-point (R10) and the auto-heal (§3.7) use the binding key. | **CLOSED** — §8.5's table shape (the binding key is a first-class column pair) |
| 3 | ~~Lock mechanism for the S5 transaction — no locked-read helper exists~~ — **CLOSED by the architecture review.** The mechanism is the **compare-and-set** on the expected predecessor (`repoint_instance_mapping(..., expected_predecessor_instance_id)`) — no `SELECT … FOR UPDATE` row lock is needed, and the CAS alone is sufficient for correctness (architect §3.2). The loser re-reads, never overwrites. | **CLOSED** — §2.2's NORMATIVE block; the concurrent-`/new` test (P-14) still exercises it |
| 4 | ~~`outcome` vocabulary for the supersession record — `pending→committed` vs a distinct action for the standing-duty skip~~ — **CLOSED by the architecture review.** The state machine's vocabulary is **THREE values**: `pending` \| `committed` \| `error` (§8.2/§8.5). **A refused act writes no tombstone** (the refusal is decided before the write) and **the standing-duty skip writes no row in this table at all** — it is a **ledger-only** act (`outcome="committed"` on the ledger). `refused` is LEDGER-ONLY, never a state-machine status. | **CLOSED** — §8.2's CLEAN SPLIT bullet + §8.5's DDL |
| 5 | ~~Refuse-vs-drop split for internal fan-out (B1/B5/B14/B15/B16 — B22 is the GROUPED inheriting row, dispositioned ONCE in §3.4, never per caller) — dropped + logged vs re-routed to successor~~ — **CLOSED by the architecture review.** **The split is SOURCE-CLASSED:** a **machine**-sourced trigger ⇒ **drop the row, NO compensation, log + count** (§4.4(d)); a **chat**-sourced trigger ⇒ **auto-heal to the successor, else TRANSLATE the typed refusal** — **never dropped, never swallowed** (§2.10(b), §3.4). The chat path is the only surface that must not drop. | **CLOSED** — §3.4's transport spec (items 3 and 4) + §4.4(d) |
| 6 | ~~Whether an in-flight turn of P at T is cancelled or allowed to finish~~ — **CLOSED by the architecture review.** **CANCEL is REQUIRED**: the invariant ("no new LLM turn after T") plus §2.9's P-scoped stop (the three cancel primitives + the TERMINATED write) decide it. The late reply is not recallable and stays a stated wart (race window (iii), §15.1). | **CLOSED** — §2.9's cost paragraph; decisions.md D-40 |
| 7 | P-scoped teardown's seam — new flag on terminate vs sibling entry point | implementer; acceptance test: children of P still alive after supersession |
| 8 | `report_injections` release's terminal state — `FAILED` vs a new `SUPERSEDED` | read `daemon/repositories/report_injection/models.py:203-269` state vocabulary + the migration |
| 9 | Schedule list-by-creator query — JSONB filter (`config->>'creator_instance_id'`) in both dialects — **C2 notify-key clearing only** (B1: C2 is NEVER the release key) | implementer + SQLite/PG parity test |
| 10 | Stored-watch GC re-arm guard (R12) — guard in GC vs mark in release | read GC's carrier-insert condition; acceptance test: no fresh `job_watchers` row for a superseded watcher |
| 11 | Boot-reconcile placement and cadence — RDRS vs upgrade-journal sweep; new function in `daemon/api.py` vs step in auto-continue | implementer; acceptance: `pending` tombstone settled after restart |
| 12 | Whether the fence's read is cached (hot path) — short-lived in-process cache vs exact DB read | measurement; house precedent `daemon/services/instance_messaging.py:5009-5018` |
| 13 | `schedule_executions` per-instance history for the cadence proxy — column is history-only | read `daemon/repositories/source/models.py:234-246`; derive from another source if not populated |
| 14 | ~~Doc-derived citation clusters not individually re-read (see part-a1r OPEN 14 clusters)~~ — **CLOSED (struck, not deleted) per the review.** Re-measure at merge per OPEN 14's own rule: `git diff --name-only origin/latest...R -- <pathspecs>` over unmerged refs. | **RE-MEASURE AT MERGE** — citations corrected in place where cheap; the binding rule is re-derive-by-content, not line number. |
| 15 | Concurrent-`/new` race under the two-phase record — row lock taken at Phase 2, Phase 1 commits at registry site | concurrent-`/new` test; possibly acquire the lock at the registry site too |
| 16 | D-2 dispatch-intent stamp premise — adjudicated by doc 02 (this plan treats `instance_mappings` presence as the separator) | doc 02's ruling; swap to the stamp if it lands differently |
| 17 | ~~U6 — should a superseded-but-not-yet-released instance block project deletion?~~ — **CLOSED (decision 3 of the architecture-review pass).** The prior adjudication **STANDS**: a superseded row does **NOT** block project deletion — `daemon/repositories/project/repository.py:1429-1436`'s liveness set omits `idle` and `waiting`, and a superseded row is TERMINATED ⇒ **the same as any TERMINATED row today** — unchanged, with the residual noted (the released handles are keyed by instance, not by project, so a deletion during the `pending` window does not resurrect anything). | **CLOSED** — decisions.md D-48; §9.6 and §5.5.1 state the rule explicitly |
| 18 | U28 — observer-channel CLEANUP kind registration; underscore (observer) vs hyphen (disk-inflight) | designer ruling |
| 19 | ~~Fence read-failure semantics — tri-state reader vs fail-open vs try/except in the fence~~ — **CLOSED by the architecture review.** The read-error contract (ruling O-1): the reader returns a typed result or raises `SupersessionReadError`; the fence maps it to the **distinct token `supersession-read-failed`** (never `superseded-target-refused`); **G2 follows the READ-ERROR LEVER** (§7.6): **absent ⇒ `fail_open`** (NEUTRAL = today's behaviour); the operator's **OPT-IN `fail_closed`** is bounded by a short read timeout, the distinct token, and the audited + counted lever. | **CLOSED** — §3.1's O-1 paragraph + §7.6 |
| 20 | ~~Positive-only cache TTL and home (proposed 60 s, module-level in `daemon/services/supersession.py`)~~ — **CLOSED by the architecture review.** **NO cache by default.** A stale "not superseded" cache lets a superseded instance run a turn — a correctness violation, not a latency trade. If profiling ever demands it: a process-local **TTL negative cache** (1–5 s) keyed by predecessor id, invalidated on the local supersede write and on the reconcile, **never caching positive** (the house's invalidation-explicit patterns: `checkpoint_read_cache.py`; `plane_workspace.py:529-577` with `reset_resolution_cache`). Defer until measured. | **CLOSED** — architect §2.1's cache strategy; §3.1's hot-path cost note |
| 21 | Denormalised marker alternative in `instances.instance_metadata` (rejected by default) | ruling; if chosen, record is authoritative, marker may only be stale-positive |
| 22 | Operator-disabled refusal counter — M1 `outcome="refused"` vs a separate counter | ruling |
| 23 | Reconcile cadence knob's eventual home (`config.services` read vs real `ServicesConfig` field) | §3/§4 later; this lane does not edit `daemon/config.py` |
| 24 | Standing-duty determination label must match §5's predicate character-for-character | §5's normative predicate + §3's class vocabulary |
| 25 | `SUPERSEDE_HANDLE_KINDS` (16 candidates) vs §4's released set (ceiling; grows, never shrinks) | §4's list reconciled against §6.2's 16, then one edit to `vocab.py` + band |
| 26 | ~~`SUPERSEDE_REFUSAL_SURFACES` (14 candidates — B7 corrected from 18) vs §3.3/§3.6's surface list~~ — **RECONCILED (iteration 002): the mapping is stated explicitly** — 14 entry-surface labels vs §3.3's 41 fence rows (a SUPERSET population at a different granularity, incl. grouped B22); the mapping rule is ONE label = ONE entry surface = the §3.6 registry's `surface_id`; see §6.2 M3 + §6.2.1 | **RESOLVED** — §6.2 M3's mapping note + §6.2.1's row (an optional mechanical check — a registry-row↔vocab-label assertion — remains available to the implementer) |
| 27 | Where the `kind=` token rule must live so the second actor can parse it (daemon has no parser) | decision: emit in the dispatch-instruction template, or re-home the parser; token must be deliberately NON-cleanup |
| 28 | ~~Merge verdicts must be re-measured at merge time (doc 04's verdicts are at `8990fffde`)~~ — **CLOSED (struck, not deleted) per the review.** Bounded to the 40 most recent refs; giter merge-clean measurement confirmed. | **CLOSED** — re-measure at merge per OPEN 14's rule. |
| 29 | ~~`fix/boot-recovery-stranded-lanes` coordination stop-condition (Q-B) — fires only if §4's release set requires an edit in `instance_lifecycle.py:5756-5869`~~ — **CLOSED (struck, not deleted) per the review.** The release set CALLS the wired releasers; it does NOT edit inside `instance_lifecycle.py:5756-5869` ⇒ the stop condition does NOT fire. Re-check only if that changes. | **CLOSED** — §4's release set calls the wired releasers; no edit inside the protected region. |
| 30 | Pre-existing `VOCABULARY_VERSION` drift (11 vs 12, three RED pins) — not this lane's | separate lane decision |
| 31 | "No turn was started" has no canonical house fixture — adopt the state-assertion pattern | pack owner names it |
| 32 | PG lane for the JSONB round-trip (opt-in `-m postgres`) | tester lane (this lane has no DB access) |
| 33 | Park tombstone's handle kind — existing (`instance_metadata`) vs new | §4's released-set owner; new kind ⇒ `vocab.py` + band re-declared |
| 34 | ~~Rulings D1–D5, D15, D16 of the front-door series could not be sourced (grep returns only doc 01's defect series)~~ — **CLOSED by the amendment pass** (front door supplied them; see §16 coverage table) | front-door Discord transcript of 2026-12-12 or the leader's brief |
| 35 | Stage freshness guard exact line anchors (L1/L2) not re-read | read `scripts/upgrade/stage.sh` L1/L2 blocks |
| 36 | Live per-instance counts out of reach (`/api` 302) — census ships as a tool, dry-run by default | SELECT-only session against live DB with `ensemble_prod` credential |
| 37 | ~~`released` schedule state mirroring into lowercase Pydantic/REST enum + `is_armed` exclusion set~~ — **CLOSED (iteration 002): NO new status is introduced.** The schedule-release disposition is **CANCEL** (§4.3) ⇒ `SourceStatus.CANCELLED` + the lowercase REST member already exist and `is_armed` already excludes `{cancelled, stopped}` ⇒ **no mirror edit, no exclusion-set change, no new enum member**. | **CLOSED** — §4.3's CANCEL disposition + its four consequences; `daemon/repositories/source/models.py:20-37`, `daemon/models/source.py:20`, `daemon/services/scheduling_service.py:690` |
| 38 | Room-membership release primitive does not exist | design + implement `release_room_presence(instance_id)`. **C1:** after the membership release the instance leaves the room roster and the roster renders `working_tags` for live members only, so its stale tag set is invisible to the channel map; the residue is a stale `working_tags` field on the instance row — no misroute, no wake, no spend. (Owner-row caveat: a superseded OWNER's name may still render until the owner-safe variant lands; tags remain blanked either way.) |
| 39 | Husk-vs-standing-duty precedence edge (REUSE-mode bound instance with armed arm + zero fires satisfies both) | run the standing-duty predicate over the husk detector's flagged rows |
| 40 | Late one-shot cap owned by another lane (`daemon/config.py`) | owning lane's change |
| 41 | ~~Merge verdict for the two new fence files (`scheduler.py`, `scheduled_fire_supervisor.py`) is UNKNOWN~~ — **CLOSED (struck, not deleted) per the review.** Held giter merge-clean evidence; re-measure at merge per OPEN 14. | **CLOSED** — re-measure at merge per OPEN 14's rule. |
| 42 | A census site's shape is unruled for **`TS-10`, `TS-12`, `TS-25`, `TS-29`, `TS-34`** (§3.1.1). Harmless to the fence, which consults no terminal set; it bears only on the rejected status-value design. | doc 04 §3.1/§3.2's per-site expression + a per-site ruling if the design ever moves to a status value |
| 43 | **The architect's `E31` / `E32` / `E37` / `E38` / `E39` census labels are cited in its §10 delta list but are NOT expanded with a `file:line` in its §2.5** — the section this pass was told to reconcile against. **⇒ They are recovered by the REGISTERED enumeration's L1 AST census at implementation time, not by hand** — which is exactly why the enumeration had to become code (§3.6). | the L1 AST census pass over `daemon/` + `plugins/` with the §3.6 watch set — it names every site, including these five; **then** each named site gets a registry row with a `fence_class` and a non-empty `reason` |
| 44 | **The live-injection lane's site list (§3 row B34) is the architect's census of `set_injection` callers — 11 sites — and each must be re-verified on `fc11e0aec`** before it is treated as the complete lane. | the L1 AST census (the watch set includes `set_injection`) + one direct read of each named site; **the injection gate's fence consult** is then pinned by `P-FENCE-INJECTION` |
| 45 | **REPORT ITEM ONLY — DO NOT FIX (B-non-blocking-3): the binary-rollback consequence.** On a binary rollback the `instance_supersessions` tombstones SURVIVE as an orphan table while the OLD binary has no fence ⇒ pending/committed predecessors become REVIVABLE again; and the new migration's DOWN block matches `stage.sh`'s destructive-DDL grep ⇒ an explicit **`ENSEMBLE_ROLLBACK_SAFE`** adjudication is required at stage time. | Flag it for the STAGE-TIME adjudication and the final report. NO fix attempted in this lane. |
| 46 | **The full ledger renumber (`DEC-nn`) is DEFERRED** (B-non-blocking-1): the two D-series collide (`D-n` ruling vs `D-nn` ledger) and the label convention now names them, but a renumber would break every existing `D-nn` cross-reference across plan.md/decisions.md/docs. | A dedicated renumber pass (one commit, all cross-references rewritten), or the next approver iteration ruling it unnecessary. |

---

## Disagreements with the investigation docs

Renumbered into ONE series (deduplicated). Every entry is a place where the code at `8990fffde` contradicts a document statement; the code wins. The six front-door corrections (C1–C6) are included as REPORT-ONLY / correction entries.

| # | Document statement | What the code says | Citation |
|---|---|---|---|
| **D-1** | Task brief / doc 01 locate the question-gate supersession token at `daemon/repositories/instances.py:989` | There is no such file; the token lives in the router | `daemon/routers/instances.py:992`, `:1037` |
| **D-2** | Brief names the deferred-leg parent's liveness helper `_is_parent_alive` at `daemon/manager.py:16194-16205` | Helper is `_is_parent_terminal` (`:16194`); "parent missing → skip" `:16197-16205`; terminal→revive `:16206-16210` | `daemon/manager.py:16194-16210` |
| **D-3** | Brief cites `daemon/services/question_pause_set.py:849` as the "release ENQUEUES A WAKE" site | `:849` is a log line inside the un-pause write's `except` arm; the wake contract is in the docstring of `unpause_instance_after_question_pause` (def `:859`), at `:879-889` | `daemon/services/question_pause_set.py:849`, `:859`, `:879-889` |
| **D-4** | Doc 01 OQ-4 leaves open whether the fence's record is written in the same transaction as the mapping change | Leader's resolution, AMENDED to two-phase Shape A (B4): the tombstone + the ledger act row commit in ONE transaction at the `/new` site; the binding re-point is a LATER in-place CAS, and the reconcile heals the window (D-22/D-05 SUPERSEDED) | `daemon/sources/registry.py:1252-1268`; doc 01 `:2338-2342` |
| **D-5** | Brief (and blueprint) calls the husk detector's standing-duty exclusion "explicit" | **No such exclusion exists at this HEAD** — the husk lane's SQL is EXACTLY `never_dispatched_state_expr()` + age bound + actionable-intent filter; "NOTHING ELSE"; `ACTIONABLE_INTENTS` INCLUDES `"schedule-fire"` | `daemon/services/husk_recovery.py:189`, `:688-723`; `daemon/repositories/instance/repository.py:184-204` |
| **D-6** | Brief describes the auto-continue candidate set as "RUNNING-only" | The TASK status must be RUNNING (`:1929`), but the INSTANCE filter excludes only PAUSED/TERMINATED/COMPLETED/ERROR/FAILED/WAITING_CHILDREN (`:1946-1959`) — an IDLE instance with a stuck RUNNING task IS a candidate | `daemon/repositories/task/repository.py:1927-1962` |
| **D-7** | Brief (and blueprint "Reuse, Revive, Scoping") attributes the revive carve-out to `instance_messaging.py:2432` and "dependency watchers re-arm for the revived child" | The revive carve-out is at `:3362-3377` (the enqueue prelude); `:2432` is a docstring. "Dependency watchers re-arm for the revived child" is NOT true — the bus re-arm is RESUME-side (`instance_lifecycle.py:4179`), not revive-side | `daemon/services/instance_messaging.py:3362-3377`, `:2432`; `daemon/services/instance_lifecycle.py:4179` |
| **D-8** | Doc 01 Q8.2 lists `/new` ordering options (a)/(b)/(c) | The code settles (c): the mapping's write path is an atomic upsert (`daemon/repositories/source/repository.py:1221-1280`), so the re-point is possible without a delete — but it must NOT use that upsert (it replaces `mapping_metadata` wholesale, `daemon/sources/mapper.py:502-511`). A NEW in-place `UPDATE` is required | `daemon/repositories/source/repository.py:1221-1280`; `daemon/sources/mapper.py:502-511` |
| **D-9** | Brief states the release of `job_watchers` is "WIRED" in the terminate path | WIRED but BEST-EFFORT — the exception is swallowed (`daemon/services/instance_lifecycle.py:2969-2970`); same for the dependency-bus pair (`:559-564`, `:584-589`) | `daemon/services/instance_lifecycle.py:2963-2970`, `:559-564`, `:584-589` |
| **D-10** | Brief lists "dependency-bus fire+cancel" as the terminate's UP/DOWN wiring without noting direction | UP side fires the rows whose CHILD is the terminated instance (the waiting PARENT is woken, `instance_lifecycle.py:372-379`, UP row set keyed on `metadata.child_id`, `:356`); DOWN side cancels the rows whose TARGET is the terminated instance (its own watches on its children, `:566-572`). Supersession suppresses UP, keeps DOWN | `daemon/services/instance_lifecycle.py:352-379`, `:566-589` |
| **D-11** | Doc 03 §Q3.5 / design caution "reuse the husk-ledger convention" framing | Husk ledger's `kind` vocabulary is CLOSED and CHECK-ENFORCED in TWO places (tuple `HUSK_LEDGER_KINDS` `daemon/repositories/husk_recovery/models.py:62-71`, `CheckConstraint` `:115-118`, mirrored DDL CHECK `daemon/migrations/versions/20261128_132500_create_husk_recovery_ledger.sql:52`); no update/delete method ⇒ no in-flight state machine | `daemon/repositories/husk_recovery/models.py:62-71`, `:115-118`; `.sql:11-14`, `:52` |
| **D-12** | Doc 03 §Q4.1 / shared KV says a `VOCABULARY_VERSION` bump is needed | Bump contract (`tests/unit/metrics/test_metrics_family_adjudication.py:1013-1056`): each sanctioned bump adds one privileged tool category; `VOCABULARY_VERSION = 12` at `daemon/checkpoint_metrics.py:301`. F26 needs no bump | `daemon/checkpoint_metrics.py:301`; `tests/…/test_metrics_family_adjudication.py:1013-1056` |
| **D-13** | Doc 03 §Q4.5 frames counter addition as a `daemon/checkpoint_metrics.py` edit | Enforced registration path is `register_family_metric` (`daemon/services/metrics_query/wiring/registry.py:74-150`); "the module's import is the registration" (`wiring/__init__.py:26-33`) ⇒ no door edit | `daemon/services/metrics_query/wiring/registry.py:74-150`; `wiring/__init__.py:26-33` |
| **D-14** | Doc 04 §B6/B7 (TS-6/TS-7) frame the boot auto-continue selector and claim gate as "MUST be edited" for a `superseded` status | This lane introduces NO `superseded` status (leader directions 1+2); claim gate must stay DIFFERENT from auto-continue selector | `daemon/repositories/task/repository.py:4822-4823`, `:1946-1959` |
| **D-15** | Doc 04 MUST-STOP finding 1 / D-1: "add `superseded` to the terminal set" framing under-specified at flip sites | Agreed, and this plan is built on it — but structurally there is no `superseded` status, so no terminal set is edited at all; fence is a refusal predicate BEFORE the flip | `daemon/services/instance_messaging.py:3362-3377`; `daemon/manager.py:13205-13250` |
| **D-16** | Doc 04 §U4: schedule-fire supervisor redrives a superseded row through BOTH legs unless `superseded` added to `_DEAD_INSTANCE_STATUSES`, F2 gate, reuse-mode active set | Those are status-keyed gates; this lane's fence is record-keyed. P-16 asserts the two legs are refused — instance leg by F2 gate (fires because fenced row is TERMINATED) + fence's audited refusal; instance-less leg by `schedule_executions` release. Consequence doc 04 did not spell out: a superseded row's status stays TERMINATED ⇒ reuse-mode active set may still RESOLVE to the superseded instance ⇒ mapping must be released (Phase 5) AND reuse-resolution fenced (Phase 4) | `daemon/services/scheduled_fire_supervisor.py:86`, `:779-797`; `daemon/manager.py:16346-16351`; `daemon/sources/adapters/scheduler.py:1477-1534`, `:1528-1532` |
| **D-17** | Doc 01 §Q7.5: "Can the §Q7.4 pattern represent an IN-FLIGHT state a SECOND ACTOR can READ BACK?" answered "YES, but only in aggregate" | Confirmed; this plan closes the gap: `count_pending()` + `oldest_pending_age_seconds()` are the only readers; §8.6 adds `list_pending_for_action` / `latest_for_target` / `list_for_target` modelled on `notify_audit` per-target readers | `daemon/repositories/instance_ops/repository.py:374-388`, `:390-407`; `daemon/repositories/notify_audit/repository.py:177`, `:198`, `:231` |
| **D-18** | Shared KV: "kill switch MUST be read ONLY inside the supersession branch so every non-superseded row is byte-identical" | Confirmed and satisfied structurally (§7.2): switch read at exactly one place — the supersession ACT; fence reads the RECORD, never the switch. Asymmetry stated: turning the switch OFF does not un-fence an already-superseded instance | `daemon/services/settings_service.py:1478-1483` |
| **D-19** | Doc 03 §Q3.5 Option C — "reuse the engine's per-job kill_switch_key (env, tick-time) with NO new flag at all" | True, but it governs the RECONCILE's execution, not the supersession ACT (user-initiated `/new` has no engine job) | §7.1 (`MANAGED_KEYS` row for the act) vs §9.7 (`SERVICES_SUPERSESSION_RECONCILE_USE_ENGINE` for the reconcile) |
| **D-20** | Doc 04 D-3: `husk_recovery.py:375` uses a NON-canonical 4-member set; a fenced row is not in it ⇒ the husk lane may TERMINATE a fenced row | **The premise does not hold under the settled design.** The tuple is `("terminated", "failed", "error", "cancelled")` (verified) and the guard is `instance_status not in (...)` — and the leader's direction 2 keeps the fenced row TERMINATED, and `"terminated"` IS in that tuple ⇒ the condition is FALSE ⇒ `ZOMBIE_TERMINALIZE_TO_MATCH` (`:376-378`) is never reached. Independently the husk lane's candidate predicate is `idle ∧ version == 1 ∧ ¬∃message ∧ ¬∃task` ⇒ a TERMINATED row is never a candidate. Residual: tuple omits `completed`; safety still tested (P-11) | `daemon/services/husk_recovery.py:375-378`; `daemon/repositories/instance/repository.py:184-204` |
| **D-21** | Explorer D / doc 04 D-2: doc 03 §Q1.y.4's premise "a chat-created instance has no `dispatch_intent` stamp" appears WRONG | Confirmed. Registry mints an intent for EVERY inbound (`daemon/sources/registry.py:1308-1316`, `_mint_intent` at `:1328`); `daemon/services/dispatch_intent.py:114-159` returns `kind="inbound-message"` for an ordinary inbound (only `force_new and command == "/new"` yields `"none-by-design"`); husk detector Gate 0 (`daemon/tools/instance_read.py:1739-1769`) returns `by_design="none"` for an ACTIONABLE kind (`:1763-1764`) and exclusion at `:1834-1835` is `if by_design != "none":` ⇒ a never-dispatched CHAT instance is NOT excluded | `daemon/sources/registry.py:1308-1328`; `daemon/services/dispatch_intent.py:114-159`; `daemon/tools/instance_read.py:1739-1771`, `:1834-1835` |
| **D-22** | Doc 04 Q-A: "Q-A is open — one new status vs an orthogonal durable flag" | Q-A IS SETTLED by leader directions 1+2: dedicated durable record in instance-ops audit family, instance row stays TERMINATED — the ORTHOGONAL-DURABLE-FLAG option. ⇒ no terminal set edited by this lane | leader directions 1+2; doc 04 §3.4 |
| **D-23** | Explorer D: "predecessor is marked TERMINATED strictly BEFORE successor's mapping write ⇒ NO window … EXCEPT when terminate throws" | The delete precedes the terminate (`daemon/sources/registry.py:1258` then `:1265`, swallowed `:1267-1268`) ⇒ when terminate throws, predecessor is ALIVE and UN-MAPPED (not double-bound). §9.3 makes it normative: record written BEFORE terminate, so a swallowed failure leaves a durable `pending` row the reconcile heals | `daemon/sources/registry.py:1258`, `:1265`, `:1267-1268`, `:1321` |
| **D-24** | Blueprint "119 migration files, zero exceptions" / "12 tool vocabulary / 60 artifact / 181 prompt baseline" counts | Measured count at HEAD `8990fffde` is **152** `daemon/migrations/versions/*.sql` files; prompt-artifact manifest carries **217** rows (`agents/.prompt-artifacts.sha256`). The blueprint rule (every new SQLModel table requires its own `*.sql`) still holds; only the count is wrong | measured at `8990fffde` |
| **D-25** | (C1 — REPORT-ONLY) Zombie reaper's TOCTOU guard `_has_live_work` (`daemon/services/job_queue_service.py:2379`) lacks the scan's self-shield exemption (scan exempts own queued defer-lane rows via `daemon/repositories/instance/repository.py:2677-2681`; probe does not) and FAILS OPEN on probe error (`:2836-2841`) ⇒ a transient DB error can turn a shielded (or superseded) instance into TERMINATED | **REPORT-ONLY — owned by another lane.** **S19 correction (amended B25):** the "never selected by the reaper" claim is **TRUE ONLY while the row is TERMINATED**; in the **crash window** (tombstone written, teardown not yet done) the row is still **RUNNING-but-fenced** ⇒ `status NOT IN (terminal_csv)` does **not** exclude it ⇒ the reaper **CAN** select it ⇒ the protection is **TWO mechanisms, both required**: (i) the reconcile's teardown re-run (§9.1 step 2) puts the row at TERMINATED, **and** (ii) the scan's selection consults the fence (an ADDITIVE superseded exclusion, §3 row B25) so a fenced row is never selected even if the reconcile has not run. The fence's protection does not depend on the reaper's guard (P-12): even if the reaper terminates the row, the fence still refuses a turn on it. Defects (a)+(b) moved to §15 item 8. | `daemon/services/job_queue_service.py:2379`, `:2805-2811`, `:2836-2841`; `daemon/repositories/instance/repository.py:2677-2681` |

---

## CHANGES

The six front-door corrections (C1–C6) applied to this plan, each recorded:

- **C1 (zombie reaper is NOT a fence row).** §3 row B25 replaced with "LEAVE ALONE + PIN" (a superseded instance is not repaired, not terminated, not flagged); the two reaper defects (TOCTOU guard lacks self-shield exemption; fails OPEN on probe error) moved to §15 item 8 and recorded here as D-25 REPORT-ONLY — they are NOT this lane's to fix. **S19 (review-revision):** B25's "never selected by the reaper" claim is TRUE ONLY while the row is TERMINATED; in the crash window the row is RUNNING-but-fenced and IS selectable; protection is TWO mechanisms (reconcile teardown re-run + scan's additive superseded exclusion). D-25 updated to state the amended B25.
- **C2 (token names are underscore forms).** `_KIND_RE` at `daemon/services/observer_channel/writer.py:352` is `^[a-z][a-z0-9_]{0,63}$` (NO HYPHEN), enforced `:705`. Record/observer kinds were historically listed as `supersede_intent`, `superseded`, `supersede_skip`, `supersede_release` (underscore) — **SUPERSEDED in iteration 001 (B8) by the ONE canonical set `supersede_intent`, `supersede_skipped_standing_duty`, `supersede_release`; the short forms are deleted everywhere**; the counter `supersede_skipped_standing_duty` is already compliant. Stated next to the final-non-empty-line rule. Separately, the commission-message token is governed by `extract_kind_token` (`scripts/maintenance/disk_inflight_detector.py:767`, `re.fullmatch(r"kind=([a-z][a-z-]*)", final)` — hyphens only, NO underscores). Two vocabularies, per-surface; never conflated.
- **C3 (release must clear `schedule_executions`).** §4 R13 belt-and-braces note added: the release MUST clear the instance's `schedule_executions` rows (storage `schedule_executions`, `daemon/repositories/source/models.py:234-246`) AND the schedule carrier's deferral bookkeeping (`_defer_gen`/`_defer_message_id`/`_defer_count`/`_defer_since` in `source_configs.config` JSONB). The fire/redrive path consults the fence (§3 rows B16/B24), but clearing is defence in depth.
- **C4 (claim-gate fence avoids editing `daemon/repositories/task/repository.py`; `heartbeat_emit_stuck` bypasses the status exclusion).** Stated in §3 negative control C and §11's ownership verdict: the `heartbeat_emit_stuck` disjunct (`daemon/repositories/task/repository.py:4802-4824`) bypasses the status exclusion entirely, so a superseded row's Task can be claimed through it — the fence is consulted at that disjunct in the caller, not by editing the repository file. `daemon/repositories/task/repository.py` stays NO EDIT.
- **C5 (D-2 confirmed: chat-born instances DO carry `dispatch_intent`).** Doc 02 owns the adjudication; this plan follows doc 02. Consequence stated in §5.5: the dispatch-intent stamp CANNOT separate a chat instance from a husk — only `instance_mappings` presence can. §5 re-grounded on `instance_mappings` presence; the dispatch-intent stamp kept out of the classifier.
- **C6 (merge-surface refinement).** `fix/boot-recovery-stranded-lanes` is NOT in active use (zero processes, untouched since 2026-12-09) but its work is UNMERGED (`CheckpointProbeResult` appears 0× in `origin/latest`) and its `instance_lifecycle.py` block overlaps the terminate/release region ⇒ treated as a MERGE-ORDER CONSTRAINT, not a blocker; this lane's `instance_lifecycle.py` edits stay OUT of the ~5450-5862 band. §11 verdicts: CONFLICT-LIKELY (adjacent hunks, none inside fence regions) for `instance_messaging.py`, `manager.py`, `instance_lifecycle.py`, `api.py`, `migrations/versions/**`; MERGE-CLEAN for `tools/instance.py`, `repositories/instance/**`, `docs/guidelines/guideline-absent-config-neutral.md`; `PACKS.md` append-tail only. `manager.py` and `api.py` are ADJACENT (high collision surface, no hunk inside the fence region), not overlapping.

R1 (successor's opening-context injection seam) resolved: prefer the `[SYSTEM CONTEXT: …]` seam (`daemon/services/context_messages.py:2608`), zero LLM calls, D9 holds. (Rejected alternative named in §2.8.)
R2 (handle vocabulary) resolved: §6's `SUPERSEDE_HANDLE_KINDS` (16 values) and `SUPERSEDE_REFUSAL_SURFACES` (14 values — B7) are imported from §4's release handles and §3's fence surfaces by reference; §6 declares the ceiling, §4/§3 own the normative lists.
R3 (D-number namespaces) resolved: §16 disambiguates the front-door RULING series (D6–D14, (a′),(b′),(d′)) from doc 01's DEFECT series (D1–D16); D12 = durable record of what was released (sourced); D1–D5/D15/D16 are NOT front-door rulings and are not invented.

### CLARIFICATIONS 1–3 (the correction pass)

Three binding corrections applied to this plan set. Each names the correction and the sections it touched.

- **CLARIFICATION 1 — the record shape is chosen on CAPACITY; the constraint is additive + reversible + Postgres-durable, and the migration COUNT is NOT a requirement.** The earlier draft's "no new table" line is **SUPERSEDED**. The live text reads: **additive + reversible, with the record shape chosen on capacity.** Sections touched: **§8.2** (the verdict + the seven-field capacity evaluation of `instance_ops_audit` + the CLEAN SPLIT: the ledger keeps the ACT rows, a DEDICATED supersession table keeps the STATE MACHINE + HANDLE LIST, and who reads what), **§8.4** (the instance-ops audit FAMILY is chosen; the husk ledger is still rejected), **§8.5** (the dedicated table is now the chosen shape — its migration file shape, the two accepted naming forms, and the version-prefix uniqueness rule at `daemon/migrations/runner.py:29-46`), **§8.6** (the dedicated table's repository + readers), **§3.1** (the fence predicate reads the dedicated table; the ledger row is its act-side mirror), **§6.5.1** (the per-instance read surface reads the dedicated table's first-class columns), **§9.1** (the reconcile's work list), **§9.11** (D15 — additive + reversible, ONE new table, Postgres durable tier), **§11.2 PHASE 1** (acceptance 5) and **PHASE 5** (the new room-presence releaser), **§13.3** (the schema surface at stage time), **§16** (the D1 and D15 rows), and **decisions.md** (D-03, D-38, U-24b/U-25 — all now capacity-driven, each recording the seven-field finding).

- **CLARIFICATION 2 — a CHAT MESSAGE MUST NEVER BE SWALLOWED BY THE FENCE.** The two-phase window's answer is no longer "drop + log + count". Sections touched: **§2.10** (rewritten — the property, the pin, the mirror case, and the four-part TWO-MODE, SOURCE-CLASSED refusal: (a) the typed reason carries `source_class ∈ {chat, machine}`, (b) the chat path has a defined translation, (c) the PREFERRED path is the auto-heal of the re-point at routing time with the loud path as the fallback, (d) the test suite pins "silently dropped user messages == 0"), **§3.1** (the `source_class` dimension inside the audited reason), **§3.7** (NEW — the mapper's target resolution as the NAMED fence-adjacent auto-heal seam: `daemon/sources/mapper.py:248-294`, existence-only, status-blind, fail-open on a read error at `:284-294`, returning `mapping["agent_instance_id"]` at `:477`), **§10.2** (P-17) and **§10.3** (the P-NO-SILENT-DROP mutation), **§16** (the R2 and R4 coverage rows), and **decisions.md** (D-45).

- **CLARIFICATION 3 — Ari-room WORKING TAGS are NOT released today, so R3 is PARTIALLY met.** Sections touched: **§4** (R7's note + **R16** — MEMBERSHIP is released by `leave_room` (`daemon/repositories/room/repository.py:1155-1167`), but the instance-global `working_tags` live on the INSTANCE row's metadata (`daemon/repositories/room/service.py:500`) and need the NEW release function **`release_room_presence(instance_id)`**), **§11.2 PHASE 5** (the new function is owned work + its acceptance item), **§16** (the R3 row now states the true PARTIAL status and names what would settle the working-tags element), and the Open-items row. **C1 consequence (R3 amendments):** after the membership release the instance leaves the room roster and the roster renders `working_tags` for live members only, so its stale tag set is invisible to the channel map; the residue is a stale `working_tags` field on the instance row — no misroute, no wake, no spend. `list_member_rooms` ALREADY EXISTS (`daemon/repositories/room/repository.py:944-978`) — the owned Phase-5 work is the leave sweep + owner-safe variant + tags clear, not the reader.

### DE-DUPLICATION PASS (surgical)

- **What was duplicated:** in §16 the main coverage table's block (D7–D14 + (a′),(b′),(d′), refinement #2, ruling update 23:10Z, design caution 00:15Z, pointer 00:25Z — 15 consecutive lines) appeared a second time, byte-identical to the first copy.
- **What was deleted:** the second copy (15 lines) so each ruling/row appears exactly once in §16.
- **Which surviving rows were brought up to date:** D4 (Shape A: mint S → tombstone → P-scoped teardown → in-place CAS re-point → releases → settle), D5 (P-scoped cancel primitives + TERMINATED write; `pause_instance_cascade` rejected), D8 (P-scoped teardown skipping child cascade; corrected B25 two-mechanism requirement), D12 (clean split: ledger keeps ACT rows, `instance_supersessions` keeps state machine + handle list, fence = row existence), D13 (privileged `ari`-only tool category, dry-run by default), D14 (act switch endorsed + read-error lever, fail-closed, audited), D15 (one new table, additive + reversible).
- **Where the architecture-review detail was preserved:** the architecture-review delta table was replaced by a short HISTORY table pointing at `## ARCHITECTURE REVIEW` (FIX 1/2/3, the four amendments, the four decisions, the two pointers) and the corresponding `decisions.md` entries (D-46…D-49 and the amended earlier entries); no detail was lost.
- **Whole-artefact duplicate audit:** beyond §16, no other verbatim repeated table block or repeated first cell was found (legitimate repeats labelled HISTORY/CROSS-REFERENCE are retained).

## REVIEW REVISION (S1–S3 criticals + R3 amendments + S8–S25 sweep + S9/S13/S14/S15 adjudications)

Appended by the review-revision pass (plan-review.md, 2026-12-13). All edits land in plan.md and decisions.md only.

- **S1 (status-blind deferral resolver).** Added **B41** to the fence table (`daemon/sources/adapters/scheduler.py:3052-3091`); extended **B16**; the busy-leg disposition is **BOUNDED** — **R5's DISARM is the cure** (the resolver still returns P via the schedule's OWN `(source_id, source_id)` row, which R10 never re-points and R6 leaves in place); B41 is the crash-window backstop, not the cure. Refusal logs rate-limited per `(instance_id, surface)` at 1 line / 60 s (counter increments on every refusal). Sections touched: §3.3, §3.1.1 (label convention 26→41), §4, §4.2, decisions.md.
- **S2 (pre-T queued chat rows).** Widened **P-17** to cover pre-T queued CHAT rows forwarded/translated to S (the D7 exception: a queued chat message is a user DELIVERY, not an event subscription); machine-origin rows keep drop. Added the source-class-by-true-origin rule (role=user is NOT a discriminator), the forwarded marker, the count in the record, idempotency under repeated supersession, and the test name `test_supersession_forward_source_class_by_origin`. Updated §4 R2 (source-classed release) and §4.3 (D7 exception). decisions.md records the D7 exception + five binding conditions.
- **S3 (reconcile re-point).** Added **step 2b** (idempotent CAS re-point from the record) to §9.1, THEN settle; qualified §4.2 step 7; extended P-4 and P-13 (crash window pinned both ways, one test per direction). decisions.md records the adjudication.
- **R3 amendments (C1–C4).** P-ROSTER-INVISIBLE pin added (three mutations); §12.9 retire act now runs `release_room_presence`; §16 R3, Open 38, R16, CLARIFICATION 3 carry C1's consequence (stale `working_tags` field on the instance row — no misroute, no wake, no spend); `list_member_rooms` ALREADY EXISTS (owned work is the leave sweep + owner-safe variant + tags clear). decisions.md R3 coverage updated.
- **Correction sweep (S8, S10, S11, S12, S16, S17, S18, S19, S20, S21, R16).** Each fixed in plan.md with the citation/wording corrected; one line per finding in decisions.md.
- **Adjudications (S9, S13, S14, S15).** Recorded in decisions.md (one line each) and reflected in plan.md where noted.
- **Open items:** OPENs 28, 29, 41 struck-closed; OPEN 14 marked re-measure-at-merge.
- **Stale-fact sweep:** table-row first-cell duplicates (R1–R4) left as intentional cross-reference; superseded B25 wording qualified; "membership released today" corrected; `NONE EXISTS` for `list_member_rooms` corrected; 26-row count → 41; no "zero migrations" live claim found.

## AMENDMENT (front-door rulings supplied)

The front door supplied the previously-unsourced rulings D1–D5, D15, D16 (and R1–R4). This pass closes them:

- **§2** gained §2.9 (D5 mid-turn stop) and §2.10 (the two-phase window); the §2.7 skip branch now names the three loudness elements once each (audit row, counter, successor opening-context line delivered by the §2.8 seam with zero extra LLM calls).
- **§4** gained R15 (scheduled tasks whose wake target is I via `reuse_instance`/`wake_target_instance_id`) and R16 (Ari-room working tags, NEEDS-NEW release primitive).
- **§5** gained §5.6 (D2 scope = chat-created only; D3 binding-keyed predicate; `instance_ops` protected predicate NOT reused).
- **§6** gained §6.5.1 (D12 per-instance read surface: chat binding, `superseded_by`, `superseded_at`, derived not persisted).
- **§9** gained §9.11 (D15 standing constraints: polling-core, portability, additive+reversible, PG durable tier).
- **§12** gained §12.9 (D13 explicit invocation, audited, dry-run by default, same `instance_ops` tool surface, ari-only).
- **§15** gained item 9 (D1–D5/D15/D16 and R1–R4 now sourced).
- **§16** coverage table now carries D1–D16 and R1–R4; §16.1 replaced by a one-line note; Open items #34 closed.

## AMENDMENT 2 (two binding clarifications, ~07:00Z)

**Clarification 1 — the migration count is NOT a requirement.** §8.2 rewritten as a capacity evaluation: `instance_ops_audit` carries (a) act kind, (b-predecessor), (e) in-flight-vs-done, (f) provenance CLEANLY; (d) handles + (g) refusal reason as JSONB/free-text; (b-successor) and (c) binding key have NO first-class home (single `target` column). Recommendation: CLEAN SPLIT — ledger keeps act rows, a DEDICATED supersession table keeps the state machine + handle list (two ids, binding key, released handles, in-flight-vs-done); one new `.sql` (additive + reversible, PG migrates at boot via `create_all`); version-prefix uniqueness per `runner.py:29-46`. §8.5 is now the chosen shape (not a counterfactual); §8.6 covers the dedicated table's repository + readers; §15 item 5 + §16 D1/D15 rows amended; decisions.md D-03 + D-38 amended. Every claim of a no-migration shape is now either a historical note or replaced by "additive + reversible, record shape chosen on capacity".

**Clarification 2 — the two-phase window has a binding user-facing property.** §2.10 rewritten: a chat message in the window must never be swallowed — auto-heal the re-point at routing time (preferred) or fail loud to the user (fallback); silently dropped user messages == 0. Source-classed refusal: `superseded-target-refused` with `source_class ∈ {chat, machine}` (§3.1). §2.10(c) names the mapper seam `daemon/sources/mapper.py:248-294` (existence-only, status-blind, fails open on read error at `:284-294`) as the place that must gain the superseded check + re-point completion. §10.2 gained P-17 (the silent-drop pin) + §10.3 gained its mutation P-NO-SILENT-DROP. decisions.md gained D-45; §16 R2/R4 coverage updated. Schedule fires in the same window remain refused + swept (drop+log+count correct for machine-sourced).

### STALE-ROW SWEEP

- **Two §16 rows corrected (Fix A / Fix B):** the **"pointer 00:25Z"** row now states the two-surface arrangement (instance-ops ledger keeps the ACT rows; the dedicated `instance_supersessions` table keeps the state machine + handle list; the fence is ROW EXISTENCE in that table — §8.5); the **§16.2 row "dedicated record in the instance-ops audit family"** keeps the leader-direction attribution (leader direction 1) and adds the amendment (state machine + handle list in `instance_supersessions`, ledger keeps the act rows).
- **Sweep hits (loose patterns, backtick-tolerant):**
  - Pattern 1 (old Shape B ordering "tombstone → terminate → spawn → re-point"): hits at lines 252, 405, 2415 — all labelled STRUCK/history; **0 fixed, 3 history**.
  - Pattern 2 (pause-cancel / `reuse USER_STOPPED` as adopted mechanism): hit at line 379 (`USER_STOPPED` reused as the `CancellationReason` enum value inside the adopted P-scoped primitive — still current; not stale); **0 fixed, 1 current-not-stale**.
  - Pattern 3 ("the record lands on … `instance_ops_audit`" as THE record location): hit at line 2228 — **fixed** (Fix A).
  - Pattern 4 (fence reads the AUDIT ledger rather than the dedicated table by row existence): hits at lines 178, 188 (§1.5, pre-split carrier description) and 449 (§3.1.1) — **1 fixed (line 449)**; lines 178/188 left as foundational §1.5 design rationale (the clean split in §8/CHANGES amended the carrier; the ledger still keeps the act rows; not in the §3.1/§3.4/§5/§9 fence-definition list).
- **Fence defined by ROW EXISTENCE in the dedicated table:** §3.1 (line 428, `is_superseded`), §5 (:808-813), §8.5 (line 1287); §3.4/§9 carry the refusal/reconcile shapes keyed on the dedicated table.

## ARCHITECTURE REVIEW (three wrong things + amendments + decisions)

**The 501-line architecture review (`architecture-recommendation.md`) endorses the core design and returns three substantive ways the plan was wrong, plus four amendments, four decisions and two pointers. Each is applied IN PLACE — the plan is NOT rewritten — and `plan.md` remains the SINGLE NORMATIVE SOURCE.**

### FIX 1 — the fence-site census was materially incomplete, and there was no typed refusal transport

- **§3.3 — the fence table: 40 rows → 41 rows (B1–B41).** The census is **52 real `enqueue_message*` call sites + 1 indirect + 1 parameter-passed**; B1–B26 named only ~30. **B27–B40 added** (the architect's `E`-labels carried verbatim: **E9** `api.py:717` · **E11** the reuse-mode REUSABLE trap `daemon/sources/adapters/scheduler.py:1477-1534` · **E13** the creator-watch re-arm `daemon/services/schedule_fire_watch.py:277-280` · **E16** the non-claiming mission-QA lane `daemon/services/work_notifier.py:1970` · **E17** the claim-gate `heartbeat_emit_stuck` bypass `daemon/repositories/task/repository.py:4802-4824` + its caller `daemon/services/task_processor.py:1855` · **E47** the park paths `question_pause_set.py:1078-1094`/`:1122-1138` · **E50** the promote-hold handler `daemon/manager.py:16578`; plus the **live-injection lane** (`set_injection`, 11 named sites) · the **indirect** dispatch `schedule_fire_notify.py:154` · and the ten sites absent from the old B22 (`watchover_service.py:1416`, `chart_tools.py:544`, `compare_tools.py:517`, `instance.py:1074`/`:4589`/`:4803`, `job_queue.py:3678`/`:3735`, `utils.py:769`)). **B41 added** by the S1 review-revision (the status-blind deferral resolver, `scheduler.py:3052-3091`).
- **§3.3/§3.6 — the enumeration is now REGISTERED.** The rows live in a **code** module (`daemon/services/turn_start_surfaces.py`), and the enumerated-entries test reads that module through a **three-layer census** (L1 AST · L2 indirect/parameter-passed · L3 literal-string net) ⇒ **a new site cannot be added un-fenced.**
- **§3.4 — THE TYPED REFUSAL TRANSPORT (it did not exist).** A typed `SupersededTargetRefused` is raised at G1; **two canonical wire tokens** — **`superseded-target-refused`** and **`supersession-read-failed`**; the machine callers **branch by TYPE** (the CAS-claim lane drops the row with **no compensation**, the mission-QA lane **deletes** the row, the arming site **does not arm**); the chat path **TRANSLATES, never swallows** (`daemon/sources/registry.py:1678-1683`'s generic `except Exception` arm is the swallow site). The audit-row write is **bounded** per `(instance, surface)` window.
- **§3.3 B17 — CORRECTED.** "dropped + logged" was the never-swallow violation; it is now **auto-heal → successor, else TRANSLATE** (§2.10(b)'s product string).
- **§3.3 B25 — CORRECTED.** "a fenced row is NEVER selected by the reaper" is **false in the crash window** (RUNNING-but-fenced); the row now states the **two required mechanisms** (the reconcile's teardown re-run + a scan exclusion consulting the fence). The reaper's TOCTOU defects remain **REPORT-ONLY / OUT OF SCOPE** (§15 item 8, D-25).

### FIX 2 — the two-phase ordering contradicted itself, and the reconcile could not heal the crash window

- **§2.2 · §2.3 · §2.10 — SHAPE A, stated ONCE and now AGREEING.** **S4 (mint S unbound) → S5a (the tombstone, carrying S's id) → S5b (the P-scoped teardown → TERMINATED) → S5c (the in-place CAS re-point) → S6 (the releases) → S7 (settle).** §2.10's earlier "tombstone → terminate → spawn → upsert re-point (normative, unchanged)" line is **STRUCK**. Shape A is also a **schema** requirement: `successor_instance_id TEXT NOT NULL`.
- **§2.2 — the re-point is a COMPARE-AND-SET**, never the wholesale upsert (`daemon/repositories/source/repository.py:1262-1270` would drop `bound_to_caller`/`caller_instance_id`/`source` and re-open the E1 stranger-spawn door). **The loser re-reads, never overwrites.**
- **§9.1 — the reconcile is FOUR steps: FIND → complete the P-scoped teardown → releases → SETTLE.** The teardown re-run is what heals the crash window.
- **§4.2 — the release order is CORRECTED to R5 → R13 → R2/R14** (the earlier order was BACKWARDS: a fire could land after the durable rows were deleted but before the disarm).

### FIX 3 — the standing-duty classifier was unstable on the real row, and three facts were wrong

- **§5.1 — the predicate carries the `LIVE(A)` CONJUNCT, and the liveness signal is a PROXY (`liveness=proxy`), not a fact.** `is_armed` alone false-positives on **fired one-shots**, **wedged** rows and **errored** rows — each of which would wrongly skip a legitimate `/new`.
- **§5.6 / §4.3 — the chain row is WEEKLY, not hourly** (`daemon/repositories/source/maintenance_seed.py:147` `CHAIN_MODE = "weekly-random"`; `daemon/services/scheduling_service.py:584` `DERIVED_CHAIN_RECURRENCE = "weekly (windowed)"`), and the cited anchor `scheduler.py:538-545` was a **comment block** (the chain detection is `:808-813` on `fc11e0aec`).
- **§4 R15 — `wake_target_instance_id` DOES NOT EXIST as a config key.** It is a **tool-response** key only (`daemon/tools/self_alarm.py:1286`, `:1437`); the real binding is the **B1/C1 `instance_mappings` row**.

### THE FOUR AMENDMENTS

- **Record home → the CLEAN SPLIT, named.** §8.2/§8.5 now name the table **`instance_supersessions`** with `status ∈ {pending, committed, error}` (three values; `refused` is ledger-only), **the fence is ROW EXISTENCE**, a **partial unique index on pending tombstones**, and the `status` CHECK **mirrored model-side byte-identically** + a model↔DDL pin. §8.6 names the dedicated table's repository readers; §11.3's `daemon/migrations/versions/*` row changes from "NO FILE ADDED" to **ONE FILE ADDED**.
- **Mid-turn stop — `pause_instance_cascade` is REJECTED.** §2.9 replaced: a **NEW P-SCOPED primitive** using only the three cancel primitives (`daemon/services/instance_lifecycle.py:3868-3870`, `:3875`/`:3888`, `:3907`) + the P-scoped teardown writing **TERMINATED** (the row never rests at PAUSED), **plus** the resume path fenced as belt-and-braces.
- **Kill switch — ENDORSED, plus a read-error lever.** §7.6: the act switch is endorsed and a **second, audited lever** governs the fence's read-error behaviour, **default `fail_open`** (NEUTRAL = today's behaviour; `fail_closed` is the operator's audited OPT-IN — §7.6 as amended by iteration 002; D-52).
- **Machine-sourced TERMINAL disposition — DROP the row, NO compensation.** §4.4(d). **R8 is CLEAR-ONLY**: the wake-suppressed-mode parameter is **DROPPED** (§4.4(b), §4.4(c), §9.4) — one rule everywhere.

### THE FOUR DECISIONS (adjudicated in `decisions.md`)

1. **The census category route → a NEW PRIVILEGED CATEGORY held by `ari` ONLY** (front-door default), **dry-run by default**, with the explicit audited retire act as the ONLY way it changes state. **The pin ceremony cost is 5 ordinals in ONE commit** (4 registry entries + the ari `meta.json` tail + the metrics vocabulary bump 12→13 + the regenerated `tool-categories.json` + the grep-derived pin files). §12.2 rewritten; decisions.md **D-46**.
2. **The loud-path wording — the leader's exact string.** §2.10(b) now carries it verbatim, **including the no-successor-yet case**; it is flagged in decisions.md **D-47** as a **PRODUCT STRING the Emperor may want to see** (user-visible text, not a technical constant).
3. **U6 (project deletion) — the prior adjudication STANDS** (the architecture doc did not raise it). decisions.md **D-48**; §9.6 and §5.5.1 state the rule explicitly, with the residual noted.
4. **The reaper hole — BOTH mechanisms must be true** (the reconcile re-runs the P-scoped teardown **AND** the scan consults the fence). decisions.md **D-49**; §3 row B25, §9.1 step 2, P-12.

### THE TWO POINTERS

- **Token naming — VERIFIED IN CODE.** §3.4 now carries the verification: the observer channel's `$.kind` must satisfy `_KIND_RE = ^[a-z][a-z0-9_]{0,63}$` (`daemon/services/observer_channel/writer.py:352`, enforced `:705-706` — **no hyphen**), while a **wire / refusal-reason** token **may** be hyphenated **iff it is not a registered kind** — `superseded-target-refused` / `supersession-read-failed` are refusal reasons (the house's own reason tokens are hyphenated, `daemon/tools/instance_ops.py:211-213`) and are **not** in the observer channel's `KNOWN_KINDS` (`:148-153`).
- **Citations are base-relative.** A prominent note at the **head of `plan.md`** and in **§16** states that every citation was verified against **`8990fffde`**, that the base is now **`fc11e0aec`**, that the line numbers are **NOT mass-rewritten** (they are re-verification hints), and that `daemon/sources/adapters/scheduler.py` shifts **+21** in the reuse-mode region (`:1503-1506` → `:1524-1527`; `:1528-1532` → `:1549-1553`) and **+7** in the chain-detection region (`:801-806` → `:808-813`).

## FINAL DELTA (A1–A15)

Applied per the review verdict APPROVE (cross-model, 0 critical). Plan.md and decisions.md only; no commits.

- **A1** — B16 row (`:493`), B41 row (`:524`), the S1 summary (`:2398`) and decisions.md (`:1005`/`:1007`) now state: R5's DISARM is the cure (the resolver still returns P via the schedule's OWN `(source_id, source_id)` row, which R10 never re-points and R6 leaves in place); B41 is the crash-window backstop, not the cure.
- **A2** — B41 row names `FIRE_OUTCOME_REFUSED_PERMANENT` at both consumers (`scheduler.py:4026`, `:3416`) and the deferred-enqueue refusal leg (`:2726-2735`); never `None` (None means RE-ARM); B41's `fence_class` is STATUS.
- **A3** — B41 log note + decisions.md S1 section specify key-construction site, monotonic injectable clock, tumbling 60 s window anchored at first refusal with lazy close summary, and an in-memory per-daemon store that is LOG-only (never a fence source of truth); limit reconciled to 1 line per `(instance_id, surface)` per window.
- **A4** — R2 row (`:659`) and P-17 (`:1686`) name `message_queue.source` (`models.py:64`) written unconditionally at the prelude (`instance_messaging.py:3169`); positive chat rule + machine allow-list + unclassified fail-closed default; `injected_message`/`context_kind` no longer named as carriers.
- **A4b** — decisions.md gained D-50 recording the `source="api"` split (forward the user-POST lane; split the machine re-send), with the reason.
- **A5** — `forwarded_chat_rows` added to the `instance_supersessions` DDL and to `settle`/`write_ahead`.
- **A6** — §10.3 gained mutation rows P-FORWARD-STEP, P-ROSTER-INVISIBLE, P-FENCE-B41, P-LOG-BOUND.
- **A7** — §9.1 step 2b relabelled: the only reachable "no successor" case is S's row hard-deleted; typed refusal `SupersededBindingRefusal`, no delete.
- **A8** — leave-layer citations already use `daemon/repositories/room/service.py:401-416`; no `daemon/services/room/` citation remains.
- **A9** — decisions.md D-10 gained the C1 consequence sentence.
- **A10** — "40 rows" → "41" at `:6`, `:614`, `:790`, `:1723` (line `:2447` left as history).
- **A11** — duplicated count paragraph at `:526` de-duplicated.
- **A12** — `:178`/`:188` marker relabelled to `instance_supersessions` (ledger keeps act rows).
- **A13** — chain-detection shift `+8` → `+7`; endpoints re-derived to `:801-806` → `:808-813`.
- **A14** — B41 citations dual-labelled as base `8990fffde` (re-derive on `fc11e0aec`).
- **A15** — eleven direct-insert sites enumerated in the new §A15; 10 write `source=` unconditionally; `task/repository.py:2765` writes it conditionally (`source = payload.get("source")`) — flagged as a required implementation fix (stamp a fallback).

Stale-sweep: "40 rows" live claims → 0 (line 2447 left as history "40 → 41"); "+8" → 0; cure sentence → 0 (line 2447/2398 history qualified); marker table name → instance_supersessions; leave path → repositories/room/service.py. Verified: `grep -cE "^## [0-9]+\. "` == 16; §3.3 fence rows == 41; §16 uniqueness holds; no live "40 rows" claim.

**§3.1** (the fence predicate is row existence + the read-error contract O-1) · **§3.7** (the auto-heal moves to the resolution return `:471-477`, gains the **binding-key match guard**, the CAS re-point, the typed `SupersededBindingRefusal` and the CAS-loser-re-reads rule) · **§5.2** (three carriers C1/C2/C3 = the architect's B1/B2/B3; **B1 only** in the predicate) · **§5.4** (the `superseded` class reads the dedicated table) · **§6.3** (one canonical refusal token — the old `instance-superseded` is replaced) · **§10.2** (P-8 registered enumeration · **P-10 CORRECTED** — the boot auto-continue surface **does** pass G2 · P-12 two mechanisms · P-13 the four-step heal) · **§10.3** (twelve new mutations: P-ENUM-ADD/DEL/FLIP/INDIRECT, P-FENCE-ARM, P-FENCE-CLAIM, P-FENCE-INJECTION, P-REFUSAL-TYPE, P-READ-FAILED, P-CAS-REPOINT, P-SHAPE-A — and the **per-class / per-family** mutation contract, stated so the pack cannot imply 52 mutations) · **§10.4** (three new test files + two new pack rows) · **§11.3** (nine new owned files, incl. `auto_continue_boot_pass.py` and `boot_consistency_reconciler.py`) · **§15 item 8** (the reaper's "never selects it" claim corrected) · **§16** (twelve new coverage rows; the R1–R4 / D1–D16 tables kept complete and current) · **Open items** (8 CLOSED — #2, #3, #4, #5, #6, #17, #19, #20 — and 2 added: #43 the architect's unexpanded `E31/E32/E37–E39` labels, #44 the live-injection lane's site list; **the OPEN count 41 → 35**; the TABLE grows 42 → 44 rows because a closed item is retained with its resolution — struck — exactly as row 34 already does, not deleted).


## RESIDUAL FIX PASS (two residuals: the R7/R16 reader contradiction + the unrecorded service-level check)

Applied in place; no restructure; `plan.md` only.

- **Residual 1 — §4's R7 LIST cell contradicted §4's R16 inside the same table.** R7 claimed no list function existed; R16 claimed the reader `list_member_rooms` **ALREADY EXISTS** (`daemon/repositories/room/repository.py:944-978`). **Verified in code:** `list_member_rooms(instance_id, *, active_only=True, include_closed_rooms=False)` returns every room the instance holds a `chatroom_members` row in — filtered `ChatRoomMember.instance_id == instance_id` (`:976`), **ACTIVE-only by default** (`:978-981`), closed SYSTEM rooms excluded by default (`:989-994`; a closed NORMAL room stays visible), ordered by `joined_at` (`:995`), `active_only=False` returns the LEFT rows too, and **the OWNER row IS included** (the filter is membership-state + room-state, never role/owner). **⇒ R7's LIST cell now names it with those semantics** and states that it is the SAME reader R16 names; **R7's STATUS cell drops "list by instance" from the NEEDS-NEW work** (the owned work is the owner-safe release sweep `release_room_presence`, §11 PHASE 5). R7 and R16 now agree on the reader.
- **Residual 2 — the MEMBERSHIP ruling's required SERVICE-LEVEL CHECK was never recorded.** The ruling: *prefer a data-layer membership release at T **if a service-level function already exists** — check whether a service-level leave exists above `daemon/repositories/room/repository.py:1155`, and wire THAT into the supersede release; if it would need new room machinery, fall back to terminal blanking.* **The check WAS made and it FOUND one: a service-level leave EXISTS** — `RoomChatService.leave_room` (`daemon/repositories/room/service.py:401-416`; the class is at `:106`), which off-loads to the repo method (`:405-409`) and adds the F-3 content-free `room_left` lifecycle broadcast (`:410-415`). **Search performed:** a whole-daemon census for a leave/depart/kick entry point returns exactly THREE definitions — `daemon/repositories/room/service.py:401` (the service), `daemon/repositories/room/membership.py:494` (the shared module-level helper the repo method delegates to at `repository.py:1165-1167`), `daemon/repositories/room/repository.py:1155` (the repo method) — and **nothing else in `daemon/`** (`daemon/services/room_delivery.py` / `room_gc.py` / `room_nudge.py` and `daemon/tools/room*.py` carry no other leave); the service-level leave's ONLY production caller today is `daemon/services/joined_room_context.py:1232` — nothing in `daemon/services/instance_lifecycle.py` terminate calls it. **⇒ (b) the branch taken is the SERVICE-LEVEL leave, NOT terminal blanking**, and **no new room machinery is needed for the leave itself** (the sweep, the owner-safe variant and the tags clear are the owned Phase-5 work). **⇒ (c) in BOTH branches the property that must hold is the SAME pin: P-ROSTER-INVISIBLE (§10.2) — "the superseded instance is rendered in NO room roster"**; the branch changes only HOW the property is reached, never WHETHER it is. Recorded in **§4's R7 row** (LIST + RELEASE + STATUS cells), **§12.9's branch-taken statement**, and **§16's R3 row** (whose Evidence line now also cites `room/service.py:401-416` and `room/repository.py:944-978`).


## CYCLE-3 SPOT-CHECK FIXES (2026-12-13)

Applied in place; `plan.md` + `decisions.md` only; no other file, no restructure. Seven partial-FAIL amendments, one cosmetic, one leader ruling (sites as named by `plan-review.md`'s cycle-3 spot-check).

- **A1** — B41 row (`:524`): both stale claims ("the resolver's target is emptied — §4, R13"; "cannot run forever because the target is gone") replaced with the corrected sentence already at `:493`/`:2426`/`decisions.md:1013` — R5's DISARM is the cure, via the schedule's own `(source_id, source_id)` row (`daemon/sources/adapters/scheduler.py:3066-3068`); B41 is the crash-window backstop.
- **A3** — the 1-vs-2 budget settled in P-LOG-BOUND (`:1681`) and decisions.md's S1 policy: 2 lines per `(instance_id, surface)` per 60 s window — one at first refusal, one at window close.
- **A4** — the presentation enum `type` is NOT a discriminator either (alongside `role`) in both discriminator statements (R2 `:659`, P-17 `:1689`); decisions.md:1018 rewritten to name `message_queue.source` (`daemon/repositories/message_queue/models.py:64`, stamped unconditionally at `instance_messaging.py:3169`).
- **A5** — `forwarded_chat_rows` added to the mirrored model (§8.5 `:1295`) and to the read surface (§8.6 table `:1344-1353`), alongside DDL `:1278` and `settle`/`write_ahead` `:1348-1349`.
- **A7** — "clear the mapping" replaced by the typed `SupersededBindingRefusal` and NO delete (the S-row-hard-deleted branch): `:409`, `:1673` (both clear-forms), decisions.md:1025-1026.
- **A8** — the leave citation re-pointed to `RoomChatService.leave_room` (`daemon/repositories/room/service.py:401-416`) in R16's two cells (`:675`) and decisions.md:1029-1030.
- **A13** — three stale chain-detection endpoints (`:699`, `:847`, `:2486`) corrected `:809-813` → `:808-813` (+7 at head `fc11e0aec`).
- **Cosmetic** — `:2527` "six (eleven)" → "eleven".
- **A15 — LEADER RULING.** Census stands: 11 `MessageQueue(` construction sites, 10 stamping `source=` unconditionally, 1 conditional — `daemon/repositories/task/repository.py:2765` (`source = payload.get("source")` at `:2728`), which may write `None`. This commission does NOT edit that file (contested by an unmerged lane). The `None` case is handled AT THE DISCRIMINATOR — unclassified → drop + log + count, fail-closed with an audit trail. The writer-side stamp is a FOLLOW-UP (additive, once the file is free), NOT work in this commission (`:2297`/`:2299`; recorded as a decision in decisions.md).
- **Log-budget reconciliation** — the refusal-log budget's stale "1 line" statements corrected to the ruled 2 lines (one at first refusal, one at window close) at three sites: plan.md B41 row (`:524`), P-LOG-BOUND (`:1682`), decisions.md S1 policy (`:1014`); the two CHANGES/history lines (plan.md `:2548`, decisions.md `:1070`) already record the 2-line resolution and were left unchanged.

**Loose-pattern stale sweep (post-edit; current line numbers, +1 after the §8.6 table-row insertion; this changelog entry itself quotes the old strings as history and is excluded):**
- "the resolver's target is emptied": 0 hits (fixed `:524`). "target is gone": 1 hit — `:1590`, the unrelated `error`-status table label "the target is gone / the release cannot complete" — left as a legitimate distinct context, not the B41 claim.
- "809-813": 0 hits (fixed `:699`, `:847`, `:2487`; label sites `:16`, `:2218`, `:2507`, `:2526` already read `:808-813`).
- "1155-1167" (leave-site): fixed at `:675` ×2 + decisions.md:1029-1030; left as history/other context — plan.md `:664`, `:1890`, `:2107`, `:2240`, `:2413`, and decisions.md `:133`, `:147`, `:717` (code-evidence lists and the R3 coverage summary, not the R16/R3 ruling cells named in A8).
- "injected_message"/"context_kind" as DISCRIMINATOR: 0 live — decisions.md:1018 rewritten; plan.md `:1690` labels them HumanMessage kwargs, not carriers; `:349` is the context-block factory; `:2516` is the FINAL DELTA record.
- "clear the mapping": 0 hits (fixed `:409`, `:1674`, decisions.md:1025-1026). Near-miss loose forms left OUT of the named scope: plan.md `:1370` "(or clears) it" (canonical step 2b) and `:1645` "(or is cleared)" (P-4) — both lines already carry the typed-refusal/no-delete ruling in their own text.
- "six (eleven)": 0 hits (fixed `:2528`).
- "required implementation fix"/"required fix": 0 live hits (`:2298`/`:2300` now carry the leader ruling); plan.md `:2528` retains "flagged as a required implementation fix (stamp a fallback)" as the historical FINAL-DELTA record of the earlier pass, superseded by the A15 ruling above.


## CHANGES — APPROVER ITERATION 001 — B1–B11 + non-blocking

**THE ELEVEN BLOCKERS (all fixed):**

- **B1 (safety — schedule release over-reach).** §4.1 R5 re-keyed on the **C1 BINDING carrier, NEVER the creator key**; the **TOCTOU re-resolve** named explicitly (re-resolve the arm's current bound instance immediately before each cancel; if ≠ P → SKIP + a `not_released_rebound_to_other` receipt entry + counter); §5.2 C2 marked **never-the-release-key** (clear the notify key only); §4.3 gains the **creator≠bound residual** + counter; **NEW §10 property P-18** ("an arm re-bound to Q survives P's `/new`") + **mutation P-REBIND-SKIP**. Touched: §4.1 R5, §4.3, §5.2, §10.2, §10.3, §10.4.
- **B2 (consistency — record home).** §1.5's Carrier bullet rewritten to **`instance_supersessions`** (the ledger = the **act-side mirror**); §2.5 rewritten to the **§9.1 dedicated-table FOUR-step FIND**; the §2.5 structural-fact paragraph re-anchored to `idx_instance_supersessions_pred` / `idx_instance_supersessions_pending`. Touched: §1.5, §2.5.
- **B3 (consistency — migration footprint).** §11.1's R8 row rewritten to **ONE FILE ADDED** (152 → 153) **+ the NEW `daemon/repositories/supersession/{models,repository}.py`**; **Q-D re-answered** (the hazard DOES materialise for this lane's diff; the version prefix must be checked against the three refs); Phase 1's file list carries both. Touched: §11.1 R8, §11.1 Q-D, §11.2 Phase 1, §8.6.
- **B4 (consistency — atomicity).** **decisions.md D-05 marked SUPERSEDED**; **D-22 retitled** to the two-phase Shape A; plan.md §2.2, §15.1 (i)/(ii)/(iii)/(iv), the §16-R16 row and the §"Disagreements" D-4 row retitled; **S5a's "one transaction where feasible" made MANDATORY** (plan §2.2 + §2.3 + decisions D-22); **the atomicity boundary stated ONCE** (tombstone + ledger act row = one txn; re-point = a later CAS; the reconcile heals — decisions D-22). Touched: decisions D-05/D-22/D-29/D-31, plan §2.2/§2.3/§15.1/§16.
- **B5 (correctness — D-41 mislabels a live standing-duty session).** **D-41 rewritten to the dedicated-table source** (`successor_instance_id`/`settled_at`/`status`), **the SKIP excluded**, `supersession_status` added, the pending/`created_at` fallback stated; **the SKIP given the DISTINCT ledger action `instance_supersede_skip`** (§2.7, U-21, U-22, D-38, §6.2 M4, §6.3's durable-record lists) — a live armed instance renders `superseded_by=null`. Touched: decisions D-41/U-21/U-22/D-38, plan §2.7, §6.2, §6.3, §6.5.1.
- **B6 (safety/ordering — chat rows deleted before the forward).** **NEW `S5b-pre` step inserted** — the forward of the pre-T queued CHAT rows (the five ratified conditions) runs BEFORE the teardown's `message_queue` DELETE; the DELETE is now **machine-origin rows only**; the normative ordering line, §2.6's delete bullet, §4.1 R2, §9.1 step 2 and the **P-S5BPRE-ORDER mutation** all agree. Touched: §2.3 (S-table + ordering), §2.6, §4.1 R2, §9.1, §10.3, §10.4.
- **B7 (consistency — P-1 vs §3.4 item 5).** **P-1 now asserts the audit row on tool/HTTP only** (log + count + coalescing for internal fan-out, the bound pinned by `P-LOG-BOUND`); **the surface count corrected 18 → 14** (the vocabulary's actual enumerated length) at §6 head, §6.2 M3, §6.2.1, P-1, Open item 26 and the R2 line. Touched: §6, §6.2, §6.2.1, §10.2 P-1, Open item 26.
- **B8 (consistency — token vocabulary).** The stray **`instance-supersede-state-unknown` deleted** (the canonical read-error token is `supersession-read-failed`); **ONE observer-kind set named** — `supersede_intent` / `supersede_skipped_standing_duty` / `supersede_release` — with the **`KNOWN_KINDS` members to add** (writer.py:148-153); every list character-identical (§3.4 ×2, §3.1 §O-1 note, §6.3 ×2). Touched: §3.1, §3.4, §6.2, §6.3.
- **B9 (safety — kill-switch OFF path).** **The switch read moved to S0, BEFORE S4's mint**; **OFF selects the LEGACY path WHOLESALE** (delete the binding → terminate the predecessor → mint the successor; NO record, NO fence) and **OFF NEVER mints an orphan S**; stated ONCE in §2.3 and carried in §7.1/§7.2/§13.5. Touched: §2.3 (S0 row + OFF statement), §7.1, §7.2, §13.5.
- **B10 (completeness — P-10 cannot ship).** **Every previously-unassigned property assigned a file + pack row**: P-3→new_race, P-5→healer_isolation, P-6→record, P-7→standing_duty, P-9→fence, **P-10→reconcile (the RELEASE-GATE property, §13.6)**, P-17→release, P-LOG-BOUND→refusal, P-ROSTER-INVISIBLE→release, P-18→release; **P-10's mutation retargeted at the CALLER post-filter in `daemon/services/auto_continue_boot_pass.py`** (an EDITABLE file; `task/repository.py:1946-1959` stays NO EDIT — the pin is RED-able); Phase 8's test-file list completed to **twelve** ("eleven" corrected) and Phase-8 AC 1 extended to P-18. Touched: §10.2, §10.3, §10.4, §11.2 Phase 8, §11.3, §13.6.
- **B11 (completeness — architecture delta #20).** The D12 fields moved to the **`instance_get` PER-INSTANCE payload** (`daemon/tools/instance_read.py:1130-1167`), **NOT** the global `_build_capacity_summary` `"audit_pending"` key at `:2609`; §6.5.1, §11.3's ownership row and decisions D-41 agree. Touched: §6.5.1, §11.3, decisions D-41.

**NON-BLOCKING:**

1. **§16 pointers FIXED** (ruling D1→D-38/D-22 · D2→D-39 · D3→D-17 · D4→D-22 · D5→D-40 · **D9→U-24, was the WRONG D-36** · **D10→U-14, was the WRONG D-03** · **D12→D-38/D-41, was the WRONG D-03/D-35** · D13→D-46/D-42 · D15→D-43 · D16→D-44); **ruling D14 given its missing ledger decision (NEW D-51)**; the **label convention stated** (`D-n` = ruling, `D-nn` = ledger); **the full ledger renumber DEFERRED** and recorded as Open item 46 (it would break every existing `D-nn` cross-reference).
2. **Pin moves corrected**: `REGISTERED_FAMILIES` **22 → 20 members** (§6.2, decisions U-23); the unacknowledged pin moves stated — `len(CATALOG)==24 → 26` (`tests/unit/services/event_registry/test_catalog.py:209`, `test_bridges.py:183`) and **14/6 → 15/6** (`tests/unit/metrics/test_metrics_family_adjudication.py:575-576`).
3. **RECORDED, NOT FIXED** — the **binary-rollback consequence**: on a binary rollback the tombstones survive as an orphan table while the OLD binary has no fence ⇒ pending/committed predecessors become revivable again, and the migration's DOWN block matches `stage.sh`'s destructive-DDL grep ⇒ an explicit **`ENSEMBLE_ROLLBACK_SAFE`** adjudication is required at stage time. Recorded as **Open item 45** and a **§13.1 report item**; flagged for the stage-time adjudication and the final report. No fix attempted.
4. **The census act's numeric per-act cap added**: **25 acts per rolling 24 h per caller instance** (ari-only + dry-run default + audit-row-only already held) — §12.2 and decisions D-42/D-46.
5. **ONE fence-module name**: **`daemon/services/supersession.py`** (the `supersession_guard.py` variant retired at §3.1, §3.6 ×2, §11.3 — the kill-switch pin `P-new-2` anchors the survivor, so it is the choice that needs no re-adjudication).
6. **Cheap §-level corrections**: §5.6 split into **§5.6.1** (cadence) / **§5.6.2** (scope + eligibility); §12.9's rejected body-gate route **demoted** (the ruled ari-only category is the default); Phase 8's test-file count reconciled (12); S5a's transaction made **MANDATORY**; **P-12(c) qualified** (REPORT-ONLY — the reaper's fix is out of scope); the **"zero behaviour change / byte-identical" reading rule added** (head of plan + §7.2 + Phase-1 AC 6: **"ABSENT A FENCE-READ ERROR"**); the **stale-pause-sweep crash-matrix row added** (§2.5 — `daemon/api.py:4316` runs before the supersession boot half and can act on a PAUSED-but-fenced row).

**ABSENCE SWEEP (old claim → hits fixed vs left as history):**
- "single transaction" / "same transaction" / "one transaction where feasible": **0 live** in both files (D-05's text survives only under a SUPERSEDED heading; D-22 carries the two-phase boundary; the §"Disagreements" D-4 row corrected).
- "NO FILE ADDED": **0 live** (one hit remains in the CHANGES history line stating the change FROM "NO FILE ADDED" TO "ONE FILE ADDED" — history, not a claim). "It does not" (migration): **0**; Q-D re-answered.
- `instance-supersede-state-unknown`: **0 live** (one hit is the B8 note naming the deleted stray form).
- The three disagreeing observer-kind sets: **0 live** (two hits are deletion notes — §3.1's "the short forms are deleted" and CHANGES C2's superseded history row). The ONE canonical set is at §3.1, §3.4 (×2), §6.3 (×2).
- "Carrier: the `instance_ops_audit` table": **0**. The ledger is named the act-side mirror at §1.5, §2.5, §6.5, §8.2/§8.5/§8.6.
- "creator's arms" as the release key: **0 live in normative text — TRUE result of the CYCLE-4 re-run**: §4.2 step 1 still carried "the creator's armed schedules" as the disarm object and was REWORDED this pass to the binding-keyed form ("the arms whose C1 binding maps to P — B1 — NEVER the creator key"); the literal string now survives ONLY as history — in this sweep line itself (the prior sweep was literally accurate — 0 live in normative text — but semantically incomplete: the accuracy was TRUE only because the reword happened this same pass). R5 is keyed on the C1 binding carrier (§4.1 R5, §4.2, §5.2 C1, decisions.md D-07 AMENDED).
- `superseded_by` derived from the ledger: **0** — D-41 and §6.5.1 both read the dedicated table with the SKIP excluded.
- The two module names: **ONE** (`supersession.py`); the single `supersession_guard.py` hit is the retirement note itself. (`plan-review.md` and `architecture-recommendation.md` still carry it — they are NOT in this pass's edit scope.)
- "22" for `REGISTERED_FAMILIES`: **0 live** (20 members; §6.2 and decisions U-23). Surface count "18": **0 live** (14, with one "corrected from 18" note).
- Structure: **16 numbered sections in order; 41 fence rows; `git status --porcelain` shows only the untracked planning dir; `01`–`04` (234188/290837/442142/52860 B), `architecture-recommendation.md` (72459 B), `plan-review.md` (31920 B) and the approver tracking file (14999 B) byte-identical. Final: plan.md 2630 lines, decisions.md 1107 lines.**


## CHANGES — CYCLE-4 DELTA — B1/B6/B4 residuals + fresh contradictions

**B1 residuals (four fixed).** (a) §4.2 step 1 — R5 DISARM is now keyed on the arms whose C1 binding maps to P (B1), NEVER the creator key; it matches §4.1 R5's binding-keyed ruling verbatim. (b) decisions.md D-07 AMENDED at both its DECISION and WHAT-WOULD-CHANGE-THE-ANSWER: the RELEASE key is the C1 binding carrier ALONE (TOCTOU re-resolve + `not_released_rebound_to_other` on a rebind); the creator key is a NOTIFY carrier, cleared only, never a release key — the "both must be released" condition is recorded as MET. (c) Open item 9 qualified "C2 notify-key clearing only". (d) §4.5's skip-receipt enum gains `not_released_rebound_to_other` and the counter is NAMED `supersede_not_released_rebound_to_other` (the `supersede_skipped_standing_duty` record-token pattern; a decided non-release, not a failure).

**B6 (one site).** §2.10's D4 ordering now carries S5b-pre (FORWARD pre-T queued CHAT rows) between S5a and S5b and states the DELETE is machine-origin rows only — the same order §2.3 already carried.

**B4 (two stragglers).** §1.2's mermaid edge and §1.5's Tier bullet now state the two-phase shape: tombstone + ledger act row in ONE txn (D-22); the binding re-point is a SEPARATE, LATER CAS. The canonical §2.2 statement and D-05's SUPERSEDED marking were already correct and were left untouched.

**Fresh 🔴 (one).** §2.5's boot-invisibility paragraph now names the DEDICATED-table sweep as the FIND (§8.6 `list_pending`, `status='pending'`); the `instance_ops_audit` row is its act-side mirror, never the work list.

**Fresh 🟡 (five).** (1) §2.3's OFF-path paragraph and §7.2's OFF skeleton now say "no tombstone, no dedicated-table row, no release, no reconcile row; the ledger's refused act row is the only write" — qualifying the OFF path's own audit row. (2) §16's absence-sweep claim re-run: the creator-key-as-release-key string is gone from normative text after the §4.2 reword; it survives only as the disclosed history in the sweep line itself. (3) §6.5's `latest_for_target` row retitled to the ACT-SIDE MIRROR ONLY (per-instance audit trail / provenance), not the fence's read. (4) ONE canonical dispatch-token set declared — `instance-supersede`, `instance-supersede-skip-standing-duty`, `instance-release` (D-35, §12.2) — and made character-identical at every mention (§3.1 ×2, §6.3 ×2). (5) The §5 cross-reference defect corrected at all named sites: release set → §4 (§6 head, §6.2.1's HANDLE_KINDS row, Open 25/29, R2 line); surface list → §3.3/§3.6 (§6.2.1's REFUSAL_SURFACES row, P-1, Phase 4 files + AC, Open 26). The cheap §16 "line 809" drift fixed to :808-813.

**Scope.** Edits confined to plan.md and decisions.md. `01`–`04`, `architecture-recommendation.md`, `plan-review.md` byte-identical; the approver tracking file is under `.agents/approver/` (outside the planning dir) and untouched. No commits, no git state changes, no DB, no env printing, no pytest, no `todo_*`.

**Absence sweep (old claim → gone at every named site).** :688 creator-key disarm object — 0; D-07's two-carrier release requirement — 0 (both sites amended to the binding carrier); :414's missing S5b-pre — 0 (present, with the machine-origin-only DELETE qualifier); :97's and :167's single-txn re-point phrasing — 0 (both carry the D-22 two-phase shape); :283's ledger-record-as-FIND — 0 (the dedicated-table sweep is the FIND); :1000's fence-read label — 0 (retitled to the act-side mirror); :258/:1058's bare OFF-path record claim — 0 (both qualified: the ledger's refused act row is the only write); :2626's sweep claim — re-run TRUE: 0 live in normative text (the sole hit is that sweep line's own disclosed history record); the two-token dispatch set — 0 live (one canonical three-token set everywhere). Structure: 16 numbered sections in order, 41 fence rows, `git status --porcelain` shows only the untracked planning dir.

## CHANGES — CYCLE-5 MICRO-PASS — D-07 heading/reasoning, :2626 attribution, §5→§4 release-set refs

**D-07 (two sites, decisions.md).** The heading no longer says "released idempotently across both"; it now names the two carriers explicitly — the `instance_mappings` row is the BINDING and RELEASE key, `creator_instance_id` is the NOTIFY key only and never a release key. The REASONING's stale "a release that touches only one leaves a live arm ⇒ idempotent across both" conclusion was reconciled to the same two-carrier distinction (two ROLES, not two release keys; release keyed on the single binding carrier, idempotent on that one carrier). The DECISION (:101) and WHAT-WOULD-CHANGE-THE-ANSWER (:107) were already amended in CYCLE-4 and were left untouched.

**:2626 (one site, plan.md).** Dropped the false "and in the CHANGES note that records the reword" attribution — the literal survives only in this sweep line itself. The honest disclosure is intact and now explicit: the prior sweep was literally accurate (0 live in normative text) and semantically incomplete — the accuracy was TRUE only because the reword happened that same pass.

**§5→§4 release-set refs (three sites, plan.md).** :1449, :1816, and Open-item 33 (:2366) now say §4's released set / released-set owner — §4 owns the release list; §5 is the standing-duty classifier. The :1397 and Open-item 29 (:2362) occurrences were NOT named by this pass and were left as they are.

**Two additional §5→§4 sites (completing the pass).** The reviewer's twelve-site scope did not name :1397 (Reason 2's closing sentence — the mapping-release reference) and Open-item 29 (:2362 — the struck stop-condition text and the CLOSED resolution cell); the §5→§4 edit above had left them, and both carried the identical defect. Both now read §4's released set / §4's release set — aligned with the three sites the reviewer named. The struck-through history and the CLOSED status are kept intact; only the section reference changed. Absence re-swept after this completion: both old phrasings have 0 live (normative) occurrences in plan.md — the only textual survivor is this entry's own Scope/absence line quoting the literal as history.

**Scope/absence.** Only plan.md and decisions.md edited; markdown only — no commits, no git state changes, no DB, no env printing, no pytest, no `todo_*`. Absence: "released idempotently across both" → 0 in decisions.md; "CHANGES note" as the literal's home → 0 at :2626; "§5's released set" → 0 at :1449/:1816/:2366. Structure: 16 numbered sections in order, 41 §3.3 fence rows (B1–B41), `git status --porcelain` shows only the untracked planning dir; `01`–`04`, `architecture-recommendation.md`, `plan-review.md` and the approver tracking file were not touched by this pass.

## CHANGES — APPROVER ITERATION 002 — five blockers + non-blockers

**THE FIVE BLOCKERS (all fixed):**

- **B-002-1 (schedule-release disposition — CANCEL, front-door DECISION).** The disposition is **CANCEL** — `cancel_schedule` → `enabled=False` + `status='cancelled'` — stated ONCE, normatively, at **§4.3** with its four consequences: `is_armed(cancelled)=false` (zero new semantics, zero new pins — `scheduling_service.py:690` already excludes `{cancelled, stopped}`); **R5 idempotent** (the already-cancelled `ValueError` is treated as SUCCESS); **not re-armable** (a successor creates a NEW arm; nothing is inherited — D7); **the `SourceStatus`/REST mirror unchanged** (`SourceStatus.CANCELLED` + the lowercase `cancelled` member already exist) ⇒ **Open 37 closed as "no new status"**. **decisions.md D-14 marked SUPERSEDED** (the amendment block + the struck DECISION text kept as history); **NO `released` state is introduced** — §12.5, §13.3 (both bullets), Open 37 and decisions D-20/U-13/OPEN-5 rewritten to the existing-member dispositions (the deferred-delivery receipt closes with the EXISTING `ExecutionStatus.SKIPPED`; `SourceStatus`/`ExecutionStatus`/REST mirror untouched; no new pins). Touched: §4.3, §12.5, §13.3, Open 37, decisions D-14/D-20/U-13/OPEN-5.
- **B-002-2 (the D13 census has no phase/owner — front-door RULING: it SHIPS).** **NEW §11.2 PHASE 9** — "The one-time cleanup census (D13)": the detector (beside `never-dispatched-husk`), the audited act (`instance_ops` family, dry-run by default), the ari-only privileged category, **its files, its six acceptance criteria and its pack row**; **§11.3 gains the census's ownership rows** (instance_read/instance_ops/_tool_registry/ari meta.json/checkpoint_metrics/tool-categories.json/the 20 re-pinned pin files/the new pin test/PACKS.md) and **§12.2's "ownership map names the files" claim is now TRUE**; **§6.6 fixed to 12 → 13** (heading + the "does not bump" sentence + the cost conditional) and Phase-7 AC 6 + the §16 D13 row agree. Touched: §6.6, §11.2, §11.3, §16, decisions n/a.
- **B-002-3 (managed keys — TWO keys; the lever absent ⇒ NEUTRAL = fail_open).** Phase 2 says **TWO `MANAGED_KEYS` rows** (the act switch + `instance_supersession_read_error_mode`); **the lever's ABSENT config resolves NEUTRAL = `fail_open`** (today's behaviour — a DB read failure must not start refusing turns that used to run) and **`fail_closed` is the operator OPT-IN**, audited + counted (§7.6 rewritten; §7.2/§3.1/§3.7/Open 19 reconciled to the lever); **the lever's acceptance criterion added** (Phase-2 AC 6); **a Clause-1 exception row for EACH key** (row 12 absent ⇒ ON; row 13 absent ⇒ fail_open with the `fail_closed` opt-in exposed); **a pin for both** (P-new-1…P-new-4 — two per row); **the exact-pin arithmetic redone: 36 + 4 = 40** (`EXPECTED_PIN_COUNT`/`MIN_PINS` 36 → 40). Touched: §7.2, §7.3, §7.4, §7.6, §3.1, §3.7, Phase 2, §11.3, Open 19, §16 D14.
- **B-002-4 (five vs seven pack rows).** Phase 8 now says **SEVEN rows (§10.4)**, all registered, appended at the END of `PACKS.md` (Phase-8 AC 4 states "all SEVEN"). Touched: §11.2 Phase 8, §11.3.
- **B-002-5 (§1.1 wake-suppressed).** §1.1 now rules **CLEAR-ONLY (R8)** and the wake-suppressed rule is DELETED — the supersession path never releases a park; it clears the tombstone via the wake-free `clear_question_pause_marker` (§4.4(b)/(c), §9.4, P-15 unchanged). Touched: §1.1.

**NON-BLOCKING (each fixed):**

1. **M3's 14-value `SUPERSEDE_REFUSAL_SURFACES`** — the mapping is stated explicitly (§6.2 M3 + §6.2.1 + Open 26 RESOLVED): 14 entry-surface labels vs §3.3's 41 fence rows (a SUPERSET population at a different granularity, incl. grouped B22); ONE label = ONE entry surface = the §3.6 registry's `surface_id`; the vocabulary does not grow to 41.
2. **S5a's shared-session seam NAMED** — ONE `Session`/transaction shared by both repository modules (the `instance_supersessions` INSERT + the `instance_ops_audit` INSERT), committed once (§2.3 S5a).
3. **"The ONE place the plan inverts a house default" corrected** (§3.1) — the DEFAULT inverts nothing (the lever's absent resolution is `fail_open` = today's posture); the `fail_closed` OPT-IN is the deliberate, bounded inversion, and §3.7 item 4 states the same lever's posture for the mapper seam.
4. **B22 double-count fixed** — B22 (the grouped ~30 inheriting callers) is removed from §3.4's surface-class list and dispositioned ONCE there; Open 5's parenthetical agrees.
5. **`daemon/services/task_processor.py` NAMED in §11.3** — phase 4 owns the claim-gate fence consult at its `claim_pending_task` caller (§3 row B31; `task/repository.py` stays NO EDIT).
6. **S5b vs S6's R2** — the no-op relationship stated once on each side (§2.3 S5b + §4.2 step 3): on the `/new` path R2's `message_queue` half is a no-op; it governs the other entry surfaces and the reconcile's belt-and-braces; the `task` half is live on every path.
7. **decisions.md stale line ref corrected** (:1073 → "plan.md §1.1's migration-count note") and **D-19/U-10's "hourly" example corrected to WEEKLY**.

**ABSENCE SWEEP (old claim → hits fixed vs left as history):**

- **cancel-vs-released**: "Do NOT reuse `cancel`" — **0 live** (the sole hit is D-14's struck history line, disclosed); "`released` schedule state" / "`released` receipt state" as an introduced state — **0 live** (survivors: D-14/D-20/U-13 struck history + Open 37/OPEN-5 struck text + §4.5's receipt-status enum value `released`, which is the RELEASE-RECEIPT status, not a schedule state — left, it is a different artifact); the four consequences stated ONCE at §4.3.
- **one-vs-two managed keys**: "one `MANAGED_KEYS` row" — **0 live** (TWO everywhere: Phase 2, §7.3 rows 12+13, §7.4 pins, §11.3).
- **five-vs-seven packs**: "FIVE rows" — **0 live** (SEVEN at Phase 8 + AC 4 + §10.4 unchanged).
- **wake-suppressed**: "wake-suppressed mode" — **0 live in normative text** (survivors: §4.4(b)'s DROP note — "the parameter is DROPPED" — and the CHANGES history; both state the deletion); §1.1 is CLEAR-ONLY.
- **the 12→13 bump**: "NOT bumped by this lane" — **0 live** (§6.6's heading + body now carry 12 → 13; the three pre-existing drift pins remain labelled NOT this lane's).
- Structure: **16 numbered sections in order; 41 §3.3 fence rows (B1–B41); `git status --porcelain` shows only the untracked planning dir; `01`–`04`, `architecture-recommendation.md`, `plan-review.md` and the approver tracking file were not touched by this pass.**

**Scope.** Edits confined to plan.md and decisions.md — markdown only; no commits, no git state changes, no DB, no live instances, no env printing, no pytest, no `todo_*`.

## CHANGES — APPROVER ITERATION 003 — the read-error default's dependents

**THE BLOCKER (mechanical): the read-error lever's default was stated BOTH ways in live normative text.** The decided default is **`fail_open` when the lever key is ABSENT (NEUTRAL — today's behaviour), `fail_closed` ONLY as an audited operator OPT-IN** — canonical at §7.6 (with §3.1 O-1, §7.3's row 13, Phase-2 AC 6, §16's D14-amendment row and B-002-3 already correct). Fail-closed-by-default still survived at six plan.md sites + D-40; an implementer following §2.9, the architecture document or the D14 coverage row would have built fail-closed-by-default — refusing turns for every non-superseded instance during a fence-read DB blip, the exact inversion §7.6 forbids.

**Fixed (measured):**
- **Six plan.md sites rewritten to the decided default:** the head-of-file READING RULE (`:8`), §2.9 (`:382`), §7.2's byte-identical bullet (`:1076` — the one sentence asserting both), Phase-1 AC 6 (`:1850`), the §16 D14 coverage row (`:2299` — evidence cell now cites **D-51 · D-52**), and the ARCHITECTURE REVIEW bullet's stale "default FAIL-CLOSED" (`:2560`). The two most-read — the head-of-file rule and the D14 row — are unambiguous.
- **decisions.md D-40 (`:572`)** rewritten the same way.
- **Ledger decision D-52 added** (decisions.md, after D-51) carrying all five elements: the ABSENT-config resolution (`fail_open` = NEUTRAL = today's behaviour), the reason (a read failure must not start refusing turns that used to run — G2 is fail-open today, `daemon/services/instance_messaging.py:4705`), the opt-in (`fail_closed`), the audit (the `POST /api/settings` flip is audited at `daemon/routers/settings.py:1035-1040`; every refusal taken under either mode increments the `supersession-read-failed` counter), and the ACCEPTED CONSEQUENCE — under the default posture a fence-read DB error admits one turn on a superseded instance (today's behaviour) **and it is COUNTED**.
- **architecture-recommendation.md — CONTROLLED EDIT (authorized this pass):** a head banner marks §2.2 and §2.4 SUPERSEDED by plan §7.6, plus a one-line note at each of the two sections naming plan §7.6 as canonical. The architecture doc is NO LONGER byte-identical: new measured size **73371 B** (507 lines; was 72459 B / 501 lines).
- **The behavioural pin added (approver-named):** **P-READ-LEVER** (§10.2) — with the key ABSENT, a fence-read error lets the turn proceed (COUNTED + audited); with `fail_closed` set, the same read error yields the typed refusal `supersession-read-failed`. Test file `tests/unit/test_supersession_kill_switch.py` (§10.4 row) + pack row `chat_bound_supersession_switch_unit_test` (§10.4); named mutation added to §10.3 (flip the lever's registry `default` to `"fail_closed"` ⇒ the ABSENT-key leg REDs) and the §10.4 B10 assignment note extended (P-READ-LEVER→switch).
- **Non-blockers fixed in the same pass:** decisions.md's R3 coverage now names the **SERVICE-LEVEL** `leave_room` (`daemon/repositories/room/service.py:401-416`) — matching the plan (the repo-level `repository.py:1155-1167` is the data layer the service off-loads to, plus the F-3 `room_left` broadcast); §9.4's park-predicate citation corrected to `daemon/services/dependency_bus.py:454` (was `daemon/repositories/dependency_bus/repository.py:442-455`), and the SAME stale citation in §10.2's P-15(c) corrected with it (disclosed here — same predicate, same wrong path); decisions.md D-28 now states the CAS closes the re-point half while the concurrent-`/new` Phase-1 sub-case **STAYS OPEN**, agreeing with plan.md §2.4's OPEN flag (the open sub-case stays open).

**ABSENCE SWEEP (measured; survivors classified, not counted blindly):** the three literal phrasings "fail-closed by default", "fail_closed by default", "defaults to fail_closed" occur in the planning directory **ONLY inside this entry's own quotation (this line)** — zero hits in any live normative or history site (they had zero hits before this pass too; the surviving sites used variants — exactly the six plan.md sites + D-40 cleared above). Remaining `fail-closed` mentions in plan.md are classified: **left as history** — the REVIEW-REVISION-era D14 record inside the `## CHANGES` band (`:2488`), a CHANGES quote permitted to survive; **not read-error-lever statements** — `:442` (a house-precedent citation), `:1083` (a section heading), `:1267`/`:1276` (the husk ledger's storage-layer vocabulary; decisions.md `:51` the same), `:2087` (the instance_ops body gate; decisions.md `:600` the same), `:2365`/`:2367`/`:2585`/`:2624` (the source discriminator's unclassified default; decisions.md `:1096` the same); every other hit names `fail_closed` as the OPT-IN. In decisions.md the lever's default now appears ONLY as the decided fail_open (D-40 `:572`, D-52 `:728`/`:730`). The architecture doc's post-edit state: its eight FAIL-CLOSED sites (`:28`, `:30`, `:156`, `:162`, `:181`, `:288`, `:441`, `:483` — post-edit numbering) remain inside §2.2/§2.4 text now explicitly SUPERSEDED-marked (head banner `:9` + per-section notes `:158`/`:176`) — classified **superseded, not live normative**; plan §7.6 is canonical.

**Scope.** Edits confined to plan.md, decisions.md and architecture-recommendation.md (authorized this pass) — markdown only; no commits, no git state changes, no DB, no live instances, no env printing, no pytest, no `todo_*`. `01`–`04` and `plan-review.md` byte-identical (234188/290837/442142/52860/42264 B). Structure unchanged: **16 numbered sections in order; 41 §3.3 fence rows (B1–B41); `git status --porcelain` shows only the untracked planning dir.** Final: plan.md 2748 lines, decisions.md 1120 lines; architecture-recommendation.md 507 lines / 73371 B.
