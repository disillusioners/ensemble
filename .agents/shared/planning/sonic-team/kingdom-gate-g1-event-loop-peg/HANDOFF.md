# HANDOFF — kingdom gate G1: the CANCEL PATH of the off-loop wake compensation (repair round 2)

**Commission.** kingdom-gate G1 cancel-path REPAIR. The prior lane (work item `26bf7f9b-f031-467a-9e48-f02ba71dd172`, leader instance `dc555c1f`) spent its single re-dispatch on tip `dec56cfde` and ended `SONIC-VERDICT: FAIL` with THREE new blocking defects on the cancel path. Nothing shipped. The staged `v0.32.60` payload does NOT contain the fix and stays DO-NOT-PROMOTE.

**Repair base.** `dec56cfdeff6ba750a333a42c833f34563b463f5` (the round-1 cancel-safety fix). Deliberately NOT `origin/latest`: a concurrent lane was live-staging from that tree, and a merge would drag its work into the repair diff. The repair diff is surgical — base `dec56cfde` -> tip.

**Integration tip.** `84c0b890b` on branch **`sonic/kg1-fix2`** — PUSHED to origin (`refs/heads/sonic/kg1-fix2` = `84c0b890bcb00d90ddcae5871b10569461386c36`). No tag, no stage, no promote, and `origin/latest` was NOT touched by this lane.

(The code tip is `18af96386`; `84c0b890b` is that tip plus this handoff commit.)

**Module commits merged (slot order, each `merge --no-ff`):**

| slot | module | branch | module commits | merge commit |
|---|---|---|---|---|
| 1 | kg1-fix2-lease-orphan | `sonic/kg1-fix2-m1` | `19e09417a` | `ab1d49555` |
| 2 | kg1-fix2-exactly-once | `sonic/kg1-fix2-m2` | `b74614a3e` + `f0cce4749` (re-revision) | `3ae93fcb7`, `18af96386` |
| 3 | kg1-fix2-usage-count | `sonic/kg1-fix2-m3` | `c6cc6d722` + `a4b4fd5f8` | `75b93ab11` |

**No release.** No tag, no stage, no promote, no version bump, no CHANGELOG edit, no config/setting change, no env knob, no live-daemon action, no DB write outside a test DB.

**Next free release slot: `v0.32.65`** (measured on origin at the end of this lane: `v0.32.60` -> peeled `12b7fb724` — STAGED, DO-NOT-PROMOTE; `v0.32.61` -> peeled `7ab478609` — EXISTS, the "no v0.32.61" text is stale; `v0.32.62` -> peeled `04e1e575c`; `v0.32.63` -> peeled `7af7ddfe6` — TAKEN while this lane worked; `v0.32.64` -> peeled `ff618dd7e` — TAKEN while this lane worked; `v0.32.65` — ABSENT). **SLOTS ARE MOVING UNDER US** — the release lane must re-derive the slot at its own landing time, not trust this number. The release lane takes that slot with its own stage. This lane did not.

**Integration note the release lane MUST honour.** `origin/latest` has moved TWICE under this lane: `430dfe3b1` when the plan was written, `ff618dd7e` (= the v0.32.64 release) at the end (it is 72+ commits ahead of the repair base), and this tip's tree still carries the ROUND-1's version bump (0.32.60). Landing this tip on `origin/latest` as-is would REGRESS the live version. The release lane must take the slot on the CURRENT release base (rebase / cherry-pick the four module commits), not merge this branch wholesale.

---

## Files touched across modules

Disjoint by construction — three modules, three source files, no file owned by two modules, no merge conflicted.

**kg1-fix2-lease-orphan (slot 1)** — the journal-lock half
- `daemon/tools/upgrade_journal.py` — `PendingWake.delivering_at`; `WAKE_DELIVERING_LEASE_S = 120.0`; the lease stamp on the delivering CAS and the lease release on the rollback; `_WakeLockHandle` (per-operation ownership proof); `_WakeOrphanAcquire` (the orphan-release done-callback); `_wake_release_if_owned`; `_wake_cancel_complete`; `_wake_cancel_release_owned`; the four async twins (`mark_wake_delivering_async`, `mark_wake_pending_async`, `mark_wake_delivered_async`, `mark_wake_abandoned_async`) and `_wake_lock_acquire_async`
- `tests/unit/test_journal_lock_lease_and_orphan.py` (NEW — 6 cases)

**kg1-fix2-exactly-once (slot 2)** — the sweep half
- `daemon/services/upgrade_journal_sweep.py` — the per-group `except asyncio.CancelledError` arm; `_recover_stranded_delivering` (raw-record read, the SPLIT lease gate, the off-loop evidence SELECT)
- `tests/unit/test_wake_delivery_exactly_once.py` (NEW — 12 cases)

**kg1-fix2-usage-count (slot 3)** — the usage-count contract
- `daemon/services/instance_messaging.py` — `_usage_history_tokens` (contract docstring restored+adapted; the off-load SNAPSHOT)
- `tests/unit/test_usage_history_count_contract.py` (NEW — 10 cases)
- `tests/unit/test_usage_path_tier_a_dedup.py` (ADAPTED — 2 parametrized cases only; the prior-wave contract was DELIBERATELY changed, see "What changed")

**The developer (this lane)** — `.agents/shared/planning/sonic-team/kingdom-gate-g1-event-loop-peg/HANDOFF.md` (this file).

**NOT in this tip:** the tester leg's pack (`test/packs/kg1_cancel_during_wait_unit_test.sh` + its `.agents/tester/PACKS.md` registration) lives on branch **`sonic/kg1-tester-pack` @ `59fbafd75`** and was NOT merged here — it is another lane's record, and merging it would put a second lane's diff inside the repair diff. It was RUN against this tip (see "How to verify").

---

## What changed

### The reviewer's block, quoted VERBATIM (it remains the authority)

> **1. BLOCKING** — `daemon/services/upgrade_journal_sweep.py:2118-2136`: the group `except asyncio.CancelledError` arm rolls the wakes back to `pending` whenever `message_id is None`. But the enqueue commits in a thread (`daemon/services/instance_messaging.py:3584` `await asyncio.to_thread(self._prepare_enqueued_message…)`, `session.commit()` at `:3471` — I verified both) — cancelling the awaiting task does NOT stop the thread, so the MessageQueue/Task rows land while the caller sees `CancelledError` with no message_id. Record → `pending` → next tick re-claims → a SECOND wake notification. The reviewer's prescribed fix: on cancel with `message_id is None`, LEAVE the record `delivering` and let this round's own `_recover_stranded_delivering` arbitrate on its MessageQueue evidence (`system_context.run_id` is stored verbatim — `instance_messaging.py:3111`).

> **2. BLOCKING** — `daemon/services/upgrade_journal_sweep.py:1651-1712`: `_recover_stranded_delivering` re-pends EVERY `delivering` record with no lease/age gate. The CAS gate (`status=="pending"`, `upgrade_journal.py:4422`) is the ONLY thing stopping two sweeps delivering one group, and the boot sweep (`daemon/api.py:4181`) and the periodic tick (`upgrade_journal_sweep.py:3555`) have NO mutual exclusion -> two messages per wake. The reviewer's prescribed fix: stamp `delivering_at` in `_mark_wake_delivering_locked` and re-pend only EXPIRED leases.

> **3. BLOCKING** — `daemon/tools/upgrade_journal.py:3999-4008`: the second-cancellation branch returns while the SHIELDED `_wake_lock_acquire_async` keeps running orphaned; if it then acquires, nobody releases it (only the CAS body's `finally` releases — `:3835`/`:4430`/`:4497`) -> the lock sits owned by a LIVE pid -> `lock_acquire`'s stale-break cannot fire (`:3295-3319` needs a dead owner) -> the journal lock is wedged for the daemon's lifetime, blocking every wake marking (30 s/tick) and the upgrade/pending_op path (`upgrade_tools.py:3230/3292/4099`). The reviewer's prescribed fix: keep the shielded handle and release the lock if it acquired without the body running.

> **4. non-blocking, same file** — `upgrade_journal.py:3971-3987` + `:4031-4046`: the "owner == our pid" branch assumes our pid => our acquisition, but the only await inside `_wake_lock_acquire_async` is in the NOT-acquired branch (`:4208-4215`), so at a cancellation point the twin holds nothing; the branch therefore fires when a DIFFERENT in-process operation holds the same lock → the CAS body runs and releases ANOTHER operation's lock. Track our own acquisition instead of inferring it from the pid.

> **5. non-blocking** — `upgrade_journal_sweep.py:1687-1706`: the recovery leg calls the SYNCHRONOUS `repo.get_by_instance(...)` (unbounded SELECT per stranded record) directly on the sweep's event loop — the exact blocking class this commission closes. Offload it or query by run_id.

> **6. non-blocking** — `daemon/services/instance_messaging.py:1901-1942`: `_usage_history_tokens` lost its contract docstring this round (TIER-A dedup / closed-swallow / F3-fingerprint contract now lives only in the test), and the count now runs in a worker thread over a list the loop thread may mutate — the post-count fingerprint re-check protects the CACHE, not the COUNT (a torn count can be emitted).

> **7. handoff, one line** — `.agents/shared/planning/sonic-team/kingdom-gate-g1-event-loop-peg/HANDOFF.md:151-174`: "How to verify" still builds a worktree at v0.32.60 = 12b7fb724, which does NOT contain this round's fix (the new `TestCancelMidRollbackLockWait` is absent there; the "294 passed" receipt is the pre-fix tree). Point the recipe at dec56cfde / the future v0.32.62.

(Full block: `/tmp/kg1-final-reviewer.txt`, 7727 chars, first line `REVIEW: NEEDS-REVISION`, written by the leader from the live DB task row of reviewer instance `6a0435c5-a9aa-4203-96ce-a041c33e0af8`. The prior round's HANDOFF artifact: `/home/nea/.ens-scratch/sonic-kg1-rereview/.agents/shared/planning/sonic-team/kingdom-gate-g1-event-loop-peg/HANDOFF.md`, sha256 `a43b9f5bc942f4c465c27c0bb647d6f1d35f86a65e116ac5cab7d6a5c832128a` — NOTE: that scratch tree was RECLAIMED by a concurrent disk-cleanup lane mid-commission; the artifact's content is preserved on branch `sonic/kg1-fix1` @ `dec56cfde`.)

### The three properties, as PROOFS

**(a) A cancellation during the compensation can never strand a wake in `delivering` WITHOUT a re-delivery path.**
- The four async twins now COMPLETE their transition on `CancelledError` (round 1) and, in this round, complete it correctly: `_wake_cancel_complete` no longer infers ownership from the owner pid. It runs the locked body when THIS operation holds the lock; otherwise it ACQUIRES the lock itself (the same bounded async wait) and then runs the body. On timeout it logs loudly and leaves the record as-is — the recovery leg re-pends it on a later tick.
- The sweep's group cancel arm no longer rolls the record back to `pending` (which re-delivered an already-enqueued wake). It LEAVES the record `delivering` and the recovery leg arbitrates it on the MessageQueue evidence.
- The recovery leg is therefore the standing re-delivery path, and it is no longer untested: `_recover_stranded_delivering` has 12 covering cases in `tests/unit/test_wake_delivery_exactly_once.py` (it had ZERO test references in the failed lane — that was the reviewer's M7 gap).

**(b) A wake is delivered AT MOST ONCE on every path.**
- Cancel-with-`message_id`: the record is not rolled back; the delivered-marking twin removes it.
- Cancel-without-`message_id` (the enqueue's worker thread outlived the cancel): the record stays `delivering`; the recovery leg finds the committed MessageQueue row (`system_context.run_id`) and marks the record DELIVERED (structural removal) — no second delivery. The evidence branch is LEASE-INDEPENDENT precisely so this arbitration is not deferred.
- The concurrent-tick race (boot sweep + periodic tick, no mutual exclusion): the only branch that can produce a SECOND delivery — the re-pend — stays LEASE-GATED, so a live in-flight delivery is never re-pended.
- The recovery leg's evidence SELECT is now OFF the event loop (`asyncio.to_thread`), so arbitrating a wake can no longer stall the sweep's loop.

**(c) Every shielded lock acquire is released on EVERY exit.**
- The orphan path is closed: the acquire runs as an EXPLICIT task; on a second cancellation the handle is NOT dropped — a done-callback releases the journal lock when the orphan acquired it and no CAS body ran (ownership-guarded by pid AND run_id). Without this the lock sat owned by a LIVE pid, `lock_acquire`'s stale-break could never fire, and the journal lock was wedged for the daemon's lifetime.

### The three blocking defects, closed

1. **DUPLICATE DELIVERY** (sweep group cancel arm) — on cancel with `message_id is None` the record is now LEFT in `delivering`; the recovery leg arbitrates it on the MessageQueue evidence. Proven RED at `dec56cfde` (`test_cancelled_delivery_leaves_the_record_delivering`, `test_cancelled_delivery_is_not_redelivered_on_the_next_tick`).
2. **MISSING LEASE GATE** — `delivering_at` is stamped by the SAME journal write that sets `status="delivering"` and cleared by the SAME write that returns the record to `pending`. The lease TTL is `WAKE_DELIVERING_LEASE_S = 120.0` (documented in the source: it must exceed the longest legitimate in-flight delivery window — the enqueue's DB commit plus the 30 s delivered-lock wait — or a live delivery's lease would expire and the record would be re-pended under it, i.e. a DUPLICATE).
3. **ORPHANED SHIELDED ACQUIRE** — closed as described above.

### The four non-blocking findings, closed

4. The owner-pid inference is GONE. Ownership is tracked per operation by `_WakeLockHandle`, set INSIDE the acquire (immediately after the non-blocking `lock_acquire` returned True and BEFORE any await), so it stays accurate across the acquire-return seam. `_wake_cancel_release_owned` releases only on the handle's word.
5. The evidence SELECT is off the loop (`asyncio.to_thread`), the same pattern `instance_messaging.py` uses for its DB prelude.
6. `_usage_history_tokens` carries its contract docstring again (TIER-A de-dup / closed swallow / F3 fingerprint) PLUS the new off-load snapshot rule. The off-load path now takes a SHALLOW SNAPSHOT of the message list ON THE EVENT-LOOP THREAD and counts the snapshot, with the pre-count fingerprint computed over that same snapshot — so a list mutated inside the count window can no longer yield a count that belongs to no fingerprint. The non-off-load path is unchanged (synchronous on the loop thread, so it cannot be torn).
7. This handoff points at THIS tip and THIS lane's test names (see "How to verify"). The stale v0.32.60 recipe is gone.

### ONE contract was DELIBERATELY changed (not a fudge)

`tests/unit/test_usage_path_tier_a_dedup.py::TestF3MirroredWindow::test_mutation_in_count_window_discards_cache_write[append]` and `[replace_content]` pinned the OLD contract: the mutation landed on the list HANDED TO THE ESTIMATOR and the assertion required the emitted value to equal the count of the LIVE list — which IS the torn count that reviewer finding #6 names as the defect. The two cases now mutate the LIVE list from OUTSIDE the estimator (the true race) and assert against the PRE-mutation content; the cache-write half of the case (the pre-mutation fingerprint must not be cached) is unchanged. **The adapted cases are RED at `dec56cfde`** (`assert 9 == 5` at `:518`, both params) — so the adaptation is a discriminator, not a green.

### The integration seam that the first merge exposed (recorded, not hidden)

M2's cancel-path test was first written against the PRE-slot-1 behaviour (no lease on the record => "absent lease => expired" => arbitrated on the next tick). Once slot 1 merged, the delivering CAS stamped a FRESH lease, so the recovery leg correctly LEFT THE RECORD ALONE and the test's "structurally removed on the next tick" assertion went RED on the merged tree. Two corrections were made and re-merged as `f0cce4749` / `18af96386`: (i) the lease state is now seeded DIRECTLY in the raw record by every lease-dependent case, so the tests no longer depend on whether slot 1 is merged; (ii) the lease gate was SPLIT — the already-delivered branch arbitrates IMMEDIATELY (it can only remove a demonstrably-delivered record, so it can never duplicate), while ONLY the re-pend branch stays lease-gated (that is the branch that can deliver twice). This is also what makes the reviewer's defect-1 prescription hold literally: the recovery leg arbitrates the cancelled record on the next tick, on the MessageQueue evidence.

---

## What is UNTESTED

**Carried forward from the failed lane, still open (the leader's list — NOT inherited as closed):**
- The 9–14 min queued-agent envelope is UNREPRODUCED: the harness is loop-granular (~0.3 s vs 540–840 s). The reviewer ruled this a RECORDED RESIDUAL, not a blocker; it is carried forward verbatim for the release lane.
- The live daemon, live Postgres, real embeddings, the promote ceremony, fork/multi-proc behaviour, the real 30 s lock window and the stage build were NOT exercised.
- The tester RESULTS file was NOT written (the failed lane).

**Closed by this repair (and proven):**
- The recovery leg's wiring is no longer unpinned — `_recover_stranded_delivering` now has 12 covering cases, including the M7-discriminating one (`test_fresh_lease_is_not_re_pended`: a live record with a FRESH lease must NOT be re-pended; the "no lease gate" mutant turns it RED).
- The foreign-PID branch of the cancel test IS now covered: the orphan test holds the journal lock with a REAL, ALIVE FOREIGN PID (a live `subprocess.Popen` taking the lock in another run's name), where the prior suite's `_hold_lock_as_foreign_run` shared the TEST PROCESS's pid (`owner_pid=os.getpid()`) and therefore never reached that branch.

**New seams this repair introduces (all volunteered, none silently green):**
- The lease TTL (120 s) is a DESIGNED value: the longest legitimate in-flight delivery window was NOT measured on a live install. If a real delivery can exceed 120 s (a very slow DB commit), its lease expires while it is still in flight and the record can be re-pended under it — a duplicate. The margin is ~4x the estimated window; it is NOT a measured bound.
- The orphan-release done-callback runs ON THE EVENT LOOP: if the loop never runs again, the orphan lock stays held until `lock_acquire`'s stale-break frees it (which needs the owner pid to die).
- The torn-count window is simulated deterministically (a patched estimator), NOT by a real concurrent mutation; no stress/soak run.
- In the race window the emitted count can be one emit stale versus the grown history (self-correcting: the next emit re-counts, the fingerprint changed).
- The snapshot is SHALLOW: in-place mutation of a message OBJECT is still visible to the counter (unchanged from the pre-fix behaviour).
- The extra snapshot fingerprint re-read's CPU cost is ARGUED, not measured.
- The multi-member coalesced-group cancel residual: group-mates may still re-deliver once (same count as pre-fix), and the `except Exception` (enqueue-raised) arm shares the thread-commit hazard but is OUT OF THE BRIEF'S SCOPE.
- The evidence SELECT now also runs for fresh-lease records (once per tick per `delivering` record, off-loaded). Not load-measured.
- The merged tree was NOT exercised against the current release base: `origin/latest` has moved to `430dfe3b1` and this diff is deliberately NOT rebased onto it.

---

## Known risks

1. **The repair diff is based on `dec56cfde`, not on the current release base.** `origin/latest` = `ff618dd7e` (the v0.32.64 release) at the end of this lane; this tip's tree still carries the round-1's 0.32.60 version bump. Merging this branch onto `origin/latest` wholesale would REGRESS the live version and drag the concurrent `iqlv-fix60` lane's work into the diff. The release lane must take the slot on the CURRENT base (rebase / cherry-pick `19e09417a`, `b74614a3e`, `f0cce4749`, `c6cc6d722`, `a4b4fd5f8`).
2. **The staged `v0.32.60` (peeled `12b7fb724`) does NOT contain this fix and MUST NOT be promoted.** The next free slot is `v0.32.63`.
3. **A cancelled wake whose enqueue did NOT commit waits up to 120 s before it is re-pended and re-delivered** (the lease must expire first; the re-pend is the only branch that can duplicate). The wait is inside the 600 s wake-grace window. The DESIGN ALTERNATIVE, recorded for the release lane/reviewer: have the cancel path CLEAR the lease (the cancelled task proves no live holder exists), which would let the next tick arbitrate immediately; that needs one more journal operation in `daemon/tools/upgrade_journal.py` and was NOT done here (it is outside the surgical scope of this repair).
4. **The 120 s lease is a design value, not a measured bound** (see "What is UNTESTED"). A duplicate is possible if a real in-flight delivery outlives it.
5. **The prior-wave F3-mirror contract was DELIBERATELY changed** (2 cases in `tests/unit/test_usage_path_tier_a_dedup.py`). The adapted cases are RED at `dec56cfde`, so the change is a discriminator, not a fudge — but a reviewer MUST read that diff and accept the contract change (it is reviewer finding #6 made executable).
6. **The pre-existing reds are base-attributable and unchanged**: 15 failed / 661 passed, the IDENTICAL set at `dec56cfde` and at this tip (net-new reds = 0). The set is 4 named pins (`test_post_restart_arm_notify_journal.py::TestLatestMatchingEvent::test_returns_none_on_garbage_history`, `test_post_restart_arm_notify_no_parallel.py::TestNoNewHttpEndpoint::test_no_new_http_endpoint_in_api_router`, `test_upgrade_refusal_vocabulary_census.py::test_census_provenance_shape`, `::test_shape_scanner_clean`) plus 11 mock-shape mismatches in `tests/test_api.py`. NOTE: the failed lane's handoff listed SIX named reds — the two `tests/unit/tools/test_upgrade_tools.py` entries actually PASS at both tips; that stale list was not copied here.
7. **The orphan-release path depends on the event loop still running.** In a daemon shutdown the callback may never fire; the lock is then only freed by the stale-break (needs the owner pid to die).
8. **The tester pack is NOT in this tip** (it lives on `sonic/kg1-tester-pack` @ `59fbafd75`). The next lane must fetch that branch to run it — the pack's script derives its own REPO_ROOT from its own path, so it MUST be run FROM INSIDE the tree under test (see "How to verify" and the trap below).
9. **PACK TRAP (a false result, not a flake)**: a pack copied to `/tmp` resolves `REPO_ROOT` to `/` and SILENTLY TESTS THE MAIN CHECKOUT (the stale detached HEAD) — reporting a false `RESULT: FAIL`. A symlinked scratch root does the same. Always read the `Repo:` line the pack prints. Also set `PYTHON_BIN` explicitly, or the pack falls back to a pytest-less `/usr/bin/python3` and prints `RESULT: FAIL` with "No module named pytest" — a missing-interpreter artefact, not a result.
10. **The wake record can sit in `delivering` for up to the lease TTL after a cancellation** — a liveness cost, bounded, and the record is arbitrated thereafter.
11. The repair touches the upgrade-journal lock protocol. The journal's own predicate refuses a locked write when the live history grew => the CAS fails LOUDLY and the next tick retries (no loss, no duplicate) — unchanged from the prior round.

---

## How to verify

**On a CLEAN worktree at THIS TIP** (`18af96386`, branch `sonic/kg1-fix2`) — NOT at v0.32.60 (which lacks the fix) and NOT at the prior `dec56cfde` (which lacks it too):

```
git -C /home/nea/ensemble-src worktree add --detach <your-path> 18af96386
cd <your-path>
```

**This lane's own tests (43 cases — the new files + the adapted prior-wave file):**

```
cd <your-path>
env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT \
  -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG -u PGHOST -u PGPORT -u PGUSER \
  -u PGPASSWORD -u PGDATABASE -u PLANE_MCP_URL -u PLANE_MCP_API_KEY -u PORT \
  ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_journal_lock_lease_and_orphan.py \
  tests/unit/test_wake_delivery_exactly_once.py \
  tests/unit/test_usage_history_count_contract.py \
  tests/unit/test_usage_path_tier_a_dedup.py \
  --tb=short -q -rfE -p no:cacheprovider --timeout=300
# -> 43 passed (measured on this tip)
```

**The prior wave's suite + the regression set (identical command at base and tip, to compute net-new reds):**

```
cd <your-path>
env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT \
  -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG -u PGHOST -u PGPORT -u PGUSER \
  -u PGPASSWORD -u PGDATABASE -u PLANE_MCP_URL -u PLANE_MCP_API_KEY -u PORT \
  ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_blueprint_match_cache.py tests/unit/test_blueprint_matcher.py \
  tests/unit/test_token_estimate_cap.py tests/unit/test_bench_event_loop_peg.py \
  tests/unit/test_loop_offload.py tests/unit/test_journal_lock_offloop.py \
  tests/unit/test_precall_estimate_offloop.py tests/unit/test_context_usage_gate_swallow.py \
  tests/unit/test_loader_chunked_counting.py tests/unit/test_compaction.py \
  tests/unit/test_usage_path_tier_a_dedup.py \
  tests/unit/tools/test_post_restart_arm_notify_journal.py \
  tests/unit/test_post_restart_arm_notify_no_parallel.py \
  tests/test_upgrade_refusal_vocabulary_census.py tests/unit/tools/test_upgrade_tools.py \
  tests/test_api.py --tb=line -q -rfE -p no:cacheprovider --timeout=300
# -> 15 failed, 661 passed  (IDENTICAL to the base dec56cfde => net-new reds = 0)
```

**The INDEPENDENT tester pack** (the tester leg's record — it is NOT in this tip; fetch the branch, and run it FROM INSIDE the tree under test):

```
git -C /home/nea/ensemble-src fetch origin sonic/kg1-tester-pack
git -C /home/nea/ensemble-src show sonic/kg1-tester-pack:test/packs/kg1_cancel_during_wait_unit_test.sh \
  > <your-path>/test/packs/kg1_cancel_during_wait_unit_test.sh
cd <your-path>
PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python timeout 300s bash test/packs/kg1_cancel_during_wait_unit_test.sh
rm -f <your-path>/test/packs/kg1_cancel_during_wait_unit_test.sh   # keep the tree clean
# -> "Repo: <your-path>"  AND  "RESULT: PASS"   (measured on this tip)
```

**The RED proofs (each new test file is RED at the pre-fix tree `dec56cfde`):**

```
git -C /home/nea/ensemble-src worktree add --detach <scratch> dec56cfde
cp <your-path>/tests/unit/test_journal_lock_lease_and_orphan.py <scratch>/tests/unit/
cp <your-path>/tests/unit/test_wake_delivery_exactly_once.py    <scratch>/tests/unit/
cp <your-path>/tests/unit/test_usage_history_count_contract.py  <scratch>/tests/unit/
cp <your-path>/tests/unit/test_usage_path_tier_a_dedup.py       <scratch>/tests/unit/
cd <scratch> && env -u POSTGRES_DB ... PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python \
  -m pytest tests/unit/test_journal_lock_lease_and_orphan.py tests/unit/test_wake_delivery_exactly_once.py \
  tests/unit/test_usage_history_count_contract.py tests/unit/test_usage_path_tier_a_dedup.py \
  --tb=short -q -rfE -p no:cacheprovider --timeout=300
# -> the three new files + the 2 adapted cases FAIL at dec56cfde (see the receipts below)
git -C /home/nea/ensemble-src worktree remove <scratch>
```

**Measured receipts on THIS tip (`18af96386`):**

| receipt | value |
|---|---|
| this lane's new + adapted tests | **43 passed** (6 + 12 + 10 + 15) |
| regression set @ tip | **15 failed, 661 passed** |
| regression set @ base `dec56cfde` (identical command) | **15 failed, 661 passed** |
| **net-new reds** | **0** (identical failure sets) |
| independent tester pack | **RESULT: PASS** (1 passed), `Repo:` = the tree under test |
| RED @ `dec56cfde` — `test_journal_lock_lease_and_orphan.py` | 5 failed, 1 passed |
| RED @ `dec56cfde` — `test_wake_delivery_exactly_once.py` | 5 failed, 7 passed |
| RED @ `dec56cfde` — `test_usage_history_count_contract.py` | 3 failed, 7 passed |
| RED @ `dec56cfde` — adapted `test_usage_path_tier_a_dedup.py` cases | 2 failed (`assert 9 == 5` @ :518, both params) |
| mutants, each RED then reverted to GREEN | M1 lease stamp removed; M2 owner-pid branch restored; M3 orphan callback dropped; M4 cancel-arm rollback restored; M5 the M7 "no lease gate"; M6 blocking DB read restored; M7 docstring dropped; M8 count reads the LIVE list again |

**The house's fence, carried:** `env -u POSTGRES_*` is a silent NO-OP (bash does not glob env names) — scrub PER VARIABLE, as above. `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` must be pinned EXPLICITLY (a `-u` on it strips the ambient guard and the boot sweep then kills LIVE processes). Scratch install dirs under a `mktemp` OUTSIDE the repo; never a live install dir, never the live journal. `PYTHONDONTWRITEBYTECODE=1`; `PYTHONPATH="$PWD"` so `daemon` resolves to the tree under test — the main checkout's `.venv` has an EDITABLE install pinning the main checkout, so `PYTHONPATH="$PWD"` is what makes the run test the right tree (verified: imports resolve to the worktree). Use the `tmp_path` fixture; never resolve a live-shaped path.

---

## Bash-raises used

**None.** No bash command in this lane exceeded the 600 s default, so no raise was consumed from sonic-leader. Every long operation ran OUTSIDE the blocking-bash budget as a background process (`proc`), never as a blocking call: the regression suites at base and at tip (~170 s and ~148 s), the tester-pack runs, and the RED runs.

**Refusals are UNKNOWN, not results.** The fleet RAM guard refused a number of commands during this commission (including two of this lane's own `git worktree add` invocations and several of the module coders' commands). Every refusal was re-shaped and re-run; **no result in this handoff is derived from a refused command.** Two refusals are named here because they changed how a command was run: the `git worktree add` refusal (re-shaped, then succeeded) and the tester pack's missing-interpreter fallback (`PYTHON_BIN` now pinned explicitly).

---

## Complexity self-assessment

**`medium`** — the verdict assessed after the explore + plan and BEFORE the first dispatch; it was not softened at any point, and it was not raised as a handover (no `handover suggestion` was issued).

Reasons from the plan: the commission partitioned into **three modules with DISJOINT file sets** (three source files, four test files, no file owned by two modules, and **no merge conflicted** — all three merges were clean `merge --no-ff`); there was **no schema change and no migration**; the risk concentrated in **two** modules (the journal-lock ownership/orphan semantics and the exactly-once arbitration), while the third (the usage-count contract) was contained. What pushed it above `low`: the repair touched a daemon-lifetime-wedging path (an orphaned acquire on the journal lock), the three properties had to be PROVEN rather than asserted (RED evidence on the pre-fix tree, mutants red in BOTH directions, a REAL foreign-PID subprocess holder — the gap the reviewer named), and the repair was ordered in slots with a real cross-module contract (`delivering_at` + the lease constant) and ONE genuine integration seam that the first merge exposed and the re-revision closed. What kept it below `high`: the reviewer's block PRESCRIBED the fix for all three blocking defects (the design was not mine to invent), every module had an existing seam to hook into, the failure semantics were specifiable in advance, and the fences ruled out the release/ceremony surface entirely.

**What would have made this `high`:** changing the journal's on-disk format, changing the upgrade/pending_op path's semantics, a schema migration, or touching the release/promote path. NONE of those was made.

**What this lane did NOT do, deliberately:** the reviewer's JUDGMENT ITEM (the default-policy TTFT measurement — >=3 repetitions per leg, the enforced loadavg gate with a stated tolerance, the off-load counters in the receipt) is a RECORDED RESIDUAL and was carried forward verbatim, NOT attempted. No re-measurement of the peg itself was performed — this commission was the cancel path only.
