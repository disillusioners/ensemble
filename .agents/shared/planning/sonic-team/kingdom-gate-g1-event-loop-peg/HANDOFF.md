# HANDOFF — kingdom gate G1: the CANCEL PATH of the off-loop wake compensation (repair round 2 → LANDED as v0.32.66)

> **STAGE RECORD — READ THIS FIRST.** (Written by the landing lane, 2026-12-12.)
>
> **INHERITED DEFECT — READ BEFORE PROMOTING.** This release is cut from `origin/latest` at `a2347b4e9` (the v0.32.65 release). That base closes only the PERCENT-ENCODING arm of the prod-DSN fence bypass (`0099592ba` / `d78d8a743`: `resolved_postgres_db_name` percent-decodes the POSTGRES_URL path segment). The QUERY-STRING arm is still OPEN: `daemon/ensemble_config.py::resolved_postgres_db_name` reads `urlparse(url).path` and never reads `.query`, while libpq honours a `dbname` in the URI query and gives it precedence over the path — so `POSTGRES_URL=postgresql://u:p@h:5432/safe?dbname=ensemble_prod` fences as `safe` and connects to `ensemble_prod`. **This staged release is therefore NOT promote-ready** until the F2 query-arm repair (job `d63d0b9f`) lands on top of it and passes its own gate.
>
> *Verified by the landing lane before it was copied here — not merely copied:* `daemon/ensemble_config.py:372-384` reads `urlparse(direct).path`, strips it and percent-decodes it, and never touches `.query`; `0099592ba` and `d78d8a743` are ancestors of `a2347b4e9` and are the percent-encoding fix; libpq's URI parser — exercised client-side through psycopg's `conninfo_to_dict`, a PARSE ONLY, no connection and no live-database read — resolves `postgresql://u:p@h:5432/safe?dbname=ensemble_prod` to `dbname=ensemble_prod` (and `…/safe?dbname=ensemble%5Fprod` to `dbname=ensemble_prod` as well). NOT verified here: the precedence inside the driver the daemon's pool uses at runtime (that needs a live-shaped boot, which this lane was forbidden), and the job id `d63d0b9f` itself (carried as the commission stated it).
>
> *Where this record lives, and where it cannot:* the release manifest has NO free-text field and the live release tree is never hand-edited, so the record's homes are this file and the `CHANGELOG.md` section for `v0.32.66` at the tag.
>
> **POST-STAGE REVISION (side branch `sonic/kg1-stage-record`, OFF the tag — `origin/latest` and the tag are NOT moved; the copy of this file AT the tag necessarily predates the stage).** v0.32.66 is **STAGED, NOT PROMOTED** — `stage.sh live` exit 0, finished 2026-12-12T09:12:15Z, run as the install owner `nea`, no sudo, with `ENSEMBLE_ROLLBACK_SAFE=1`:
> - stage path: `/home/nea/agents-ensemble/releases/v0.32.66` (no `.env` inside; owner `nea`)
> - `manifest.source_commit` = `bf3fec8d78acff7980e9d0053b368d82d5c4099d` = the landed tip = `origin/latest` = the peeled tag `v0.32.66` (`^{}`); tag object `3e097aae32133fc92e4bf2ec349f87be90ec7278`
> - `git_dirty` = **false** on BOTH legs. BE: `git_head` `bf3fec8d78acff7980e9d0053b368d82d5c4099d`, `build_at` 2026-12-12T09:09:15Z, `build_tool` `pyinstaller:ensemble.spec`, `artifact_sha256` `83ff323ecd2f1e77e94b2de4afce3cb0697ddbc3f2529e32b376fda4f5503845`. FE: `git_head` `bf3fec8d78acff7980e9d0053b368d82d5c4099d`, `build_at` 2026-12-12T09:06:20Z, `build_tool` `npm run build:frontend`, FE manifest sha (index.html) `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7`
> - `rollback_safe` = **true**, basis `source=explicit=true`: the migration history contains destructive DDL (`contains_contract_phase=true`), so stage.sh refuses to DERIVE and demands an explicit choice; `=1` is legitimate ONLY because the whole-scan migration delta `git diff --name-only v0.32.65 v0.32.66 -- daemon/migrations/versions/` is **EMPTY** (0 paths — measured before the stage). `known_schema_gen` `20261212_000004_create_live_view_interactive_commits.sql`
> - the staged binary's sha256 was RE-MEASURED and equals `manifest.binary_sha256` and the BE sidecar (`83ff323e...3845`)
> - **NO PROMOTE:** `current -> releases/v0.32.57` before AND after; `releases/state.json` `current` = `v0.32.57`, `pending_op` = none, no pending action; the live daemon answered `version 0.32.57` with an unbroken uptime; the install `.env` is byte-identical before/after (same sha256, `nea:nea`, mode `600` — only mtime moved: the stage's value-neutral marker rewrite)
> - side effects that are stage.sh's OWN: the scripts pin advanced `a2347b4e9 -> bf3fec8d7`; `state.json` history gained `stage-scripts-advance` + `staged` rows (journal wording: `release v0.32.66 staged at /home/nea/agents-ensemble/releases/v0.32.66 (rollback_safe=true source=explicit=true) — awaiting ceremony (promote.sh owns current)`) and was rotated under its byte ceiling; the stage worktree `/home/nea/ensemble-src-wt-stage-v0.32.66` is LEFT IN PLACE for the ceremony lane
> - no partial release directory of this lane exists; the only `.staging.*` entry (`.staging.v0.32.53.2708416`) pre-dates this lane and was not touched
>
> **A successful stage does NOT change promote-readiness: this release is NOT promote-ready** (the INHERITED DEFECT above). v0.32.66 is not journal-quarantined — the hold on it is this record, the CHANGELOG section and the tag message.
>
> *Release state (intended, and now MEASURED — see the post-stage revision below):* `v0.32.66` STAGED, STAGE ONLY — no promote, no config/setting change, no credential work. The DO-NOT-PROMOTE hold on the staged `v0.32.60` (`12b7fb724`) stands: that payload contains neither the round-1 fix nor this repair.

**Commission.** kingdom-gate G1 cancel-path REPAIR, then LANDING + STAGE (front-door mandate, job `a2e09f45` follow-on). The prior repair lane (work item `26bf7f9b-f031-467a-9e48-f02ba71dd172`, leader instance `dc555c1f`) spent its single re-dispatch on tip `dec56cfde` and ended `SONIC-VERDICT: FAIL` with THREE new blocking defects on the cancel path. The repair lane closed them (gated: reviewer `998c09b5` `REVIEW: PASS`, tester `7cce3288` `TEST: PASS` on `dec56cfde..9c31a55f0`) and shipped nothing; the landing lane is the lane that brings the repair onto the release base (this revision) and that pushes, tags and stages it.

**Repair base (repair-lane fact, kept as history).** `dec56cfdeff6ba750a333a42c833f34563b463f5` (the round-1 cancel-safety fix). Deliberately NOT `origin/latest` at the time: a concurrent lane was live-staging from that tree, and a merge would drag its work into the repair diff. The repair diff is surgical — base `dec56cfde` -> tip.

**Integration tip (LANDED).** `ba9a73497dffe24979776186aef42d544b66d661` — the landing merge (`merge --no-ff`) of `sonic/kg1-fix2` @ `9c31a55f00c6eefa0733dc783ff5e6aaadd3252a` onto `origin/latest` @ `a2347b4e93bdfb0072b71b63c63fdeea7d8c83b6` (the v0.32.65 release). Merge-base `8fdbaa1ad6052be630d8e6c805ed374bc897d220`; the landed range is the WHOLE lane, `8fdbaa1ad..9c31a55f0` (18 commits: round 1 + round 2), landed by MERGE and NOT by cherry-pick. The landed branch then continues with `7c8ccef87fb0f98727d4da075e40ca075044deba` (the release-bump module's merge, `0.32.65 -> 0.32.66`) and THIS handoff commit; **the release tag `v0.32.66` is cut at the branch tip, i.e. at this commit.** `7c8ccef87` is the CODE tip of the landed branch (`git diff --stat 7c8ccef87 v0.32.66` lists this file only).

(Repair-lane refs, so the older shas stay resolvable: the code tip of the repair lane is `18af96386`; `84c0b890b` is that tip plus the round-2 handoff commit; `9c31a55f0` is `84c0b890b` plus the slot-arithmetic handoff commit. `refs/heads/sonic/kg1-fix2` on origin = `9c31a55f0`.)

**The landing is byte-faithful (measured).** The landing merge changes exactly 12 files relative to `a2347b4e9`, and every one of the 12 is byte-identical to its content at `9c31a55f0` (empty diff); after the bump merge the 11 code/test files are still byte-identical to `9c31a55f0`. The merged tree equals the pre-merge probe tree `abb37696e1dd4350226df877edb04f0ff71bb2a6` (`git merge-tree --write-tree origin/latest 9c31a55f0`).

**The version-file hazard — resolved by the merge, not by hand.** The landing commission forecast that the five version files (`pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md`) would conflict and must be taken from upstream. Measured: the range `8fdbaa1ad..9c31a55f0` touches NONE of the five (the merge-base `8fdbaa1ad` already carries the round-1 `0.32.60`); the merge produced ZERO conflicts; the merged tree carries upstream's `0.32.65` in all five. No conflict was hand-resolved. The bump module then applied `0.32.66`.

**Release slot: `v0.32.66` — TAKEN by this landing.** Re-derived at landing time (2026-12-12, ~08:35Z): the highest tag on origin was `v0.32.65` (tag object `2e9eb424e`, peeled `a2347b4e9` = `origin/latest`); `v0.32.60`..`v0.32.65` all exist and are immutable; `v0.32.66` had zero refs on origin. History, as a warning: the repair lane measured `v0.32.63` and later `v0.32.65` as the next free slot — both were taken by other lanes within the hour. A slot number in a document is never current; re-derive it.

**The landing lane's release sequence (this commit precedes every step of it):** push `sonic/kg1-land` -> `origin/latest` (explicit refspec), then the annotated tag `v0.32.66` (explicit refspec), then the stage (live install, as the install owner, no sudo), no promote. The repair lane itself cut no tag, ran no stage, ran no promote, made no version bump and no CHANGELOG edit, and did not touch `origin/latest`.

**Module commits merged in the REPAIR lane (slot order, each `merge --no-ff`):**


| slot | module | branch | module commits | merge commit |
|---|---|---|---|---|
| 1 | kg1-fix2-lease-orphan | `sonic/kg1-fix2-m1` | `19e09417a` | `ab1d49555` |
| 2 | kg1-fix2-exactly-once | `sonic/kg1-fix2-m2` | `b74614a3e` + `f0cce4749` (re-revision) | `3ae93fcb7`, `18af96386` |
| 3 | kg1-fix2-usage-count | `sonic/kg1-fix2-m3` | `c6cc6d722` + `a4b4fd5f8` | `75b93ab11` |

**Module commit merged in the LANDING lane (slot 1/1, `merge --no-ff`):** `kg1-landing-bump` — branch `sonic/kg1-bump` @ `824bb67f3c662f833830684ee49b6b1ec451762b` (ONE commit, exactly five files: `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` — the own-package version line only — and the `CHANGELOG.md` `v0.32.66` section), merge commit `7c8ccef87`. Module report: `uv sync` RAN (exit 0, uv 0.12.5) and left `uv.lock` byte-identical apart from that one line; `import daemon; daemon.__version__` -> `0.32.66`; tree clean. The landing lane independently diffed the committed CHANGELOG section against the brief attachment: byte-identical (sha256 `d89136ea6301c531…`).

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

**kg1-landing-bump (landing lane, slot 1/1)** — the release slot
- `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` — `0.32.65 -> 0.32.66`
- `CHANGELOG.md` — the `## [v0.32.66]` section (the stage record's second home; byte-identical to the brief attachment)

**The landing merge (the landing lane's developer)** — `.agents/shared/planning/sonic-team/kingdom-gate-g1-event-loop-peg/HANDOFF.md` (this file) is the ONLY file the landing lane's developer authored. The merge `ba9a73497` brings exactly 12 files relative to `a2347b4e9`: the three round-2 modules' files itemised above, the round-1 files (`tests/benchmarks/bench_event_loop_peg.py`, `tests/unit/test_bench_event_loop_peg.py`, `tests/unit/test_journal_lock_offloop.py`, `tests/unit/test_context_usage_gate_swallow.py`) and this handoff — every one byte-identical to its content at `9c31a55f0`.

**The tester leg's pack is NOT in this tip, and its branch is LOCAL-ONLY.** `test/packs/kg1_cancel_during_wait_unit_test.sh` (+ its `.agents/tester/PACKS.md` registration) lives on `sonic/kg1-tester-pack` @ `59fbafd75`, which exists ONLY in the local repository at `/home/nea/ensemble-src`: it has NO ref on origin, so `git fetch origin sonic/kg1-tester-pack` FAILS. It was NOT merged here (another lane's record). It WAS run against the landed tree (see "How to verify").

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

**(b) A wake is delivered AT MOST ONCE on the paths this repair OWNS — this is NOT a global exactly-once property.** The earlier wording of this property ("on every path") was overbroad and is withdrawn. Proven, by test, on exactly these paths:
- Cancel-with-`message_id`: the record is not rolled back; the delivered-marking twin removes it.
- Cancel-without-`message_id` (the enqueue's worker thread outlived the cancel): the record stays `delivering`; the recovery leg finds the committed MessageQueue row (`system_context.run_id`) and marks the record DELIVERED (structural removal) — no second delivery. The evidence branch is LEASE-INDEPENDENT precisely so this arbitration is not deferred.
- The concurrent-tick race (boot sweep + periodic tick, no mutual exclusion): the only branch that can produce a SECOND delivery — the re-pend — stays LEASE-GATED, so a live in-flight delivery is never re-pended.
- The recovery leg's evidence SELECT is now OFF the event loop (`asyncio.to_thread`), so arbitrating a wake can no longer stall the sweep's loop.

**DECLARED, PRE-EXISTING, OWED — two at-least-once seams that this repair neither introduced nor closes** (line numbers read on the landed tree `7c8ccef87`):
1. **An evidence-read failure in the recovery leg falls back to re-pend.** `daemon/services/upgrade_journal_sweep.py:1748-1749` — `except Exception: already_delivered = False`; the record is then re-pended and re-delivered. If the enqueue had in fact committed, that is a SECOND delivery: at-least-once. The fallback is pinned as *intended* by `tests/unit/test_wake_delivery_exactly_once.py::test_broken_repository_falls_back_to_the_rollback_path` (a broken repository must not wedge the sweep) — that test documents the choice; it does not make the seam exactly-once.
2. **A cancel inside the ari-fallback enqueue leaves the head `delivering` with its evidence row under `ari_instance_id`, which the lookup never finds.** The fallback enqueue is at `upgrade_journal_sweep.py:1408` (`instance_id=ari_instance_id`, metadata kind `post_restart_arm_notify_ari_fallback`; cited range `:1400-1420`); the record is consequently re-pended and the ari fallback can deliver again. The enqueue site was read by the landing lane; the stranded-record consequence is carried as the reviewer and the landing commission stated it — it was NOT re-derived by a test in either lane.

Both are owed work for a follow-up with its own gate. Until they close, the honest statement is: at-most-once on the owned paths, at-least-once on these two.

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
- The merged tree was NOT exercised against the current release base — **CLOSED by the landing lane** (see "How to verify"): the landed tree WAS exercised against the release base `a2347b4e9` — the regression set at base and at the landed code tip `7c8ccef87` (identical 15-name failure set), the lane's own 43 cases (43 passed) and the independent tester pack (`RESULT: PASS`). Limits of that exercise: ONE run per tree; the 16-file regression list only (NOT the whole-tree D2 scope, NOT the postgres-marked leg, NOT x3 repeats); and the runs were at `7c8ccef87` — the handoff commit on top of it is doc-only.

**New seams the LANDING introduces (all volunteered, none silently green):**
- The stage's read-back is NOT in this commit (see the top of this file). A stage that fails or is refused after this commit is pushed leaves `origin/latest` and the tag valid but the release UNSTAGED, and the handoff on the tag cannot say so. **(Post-stage: it SUCCEEDED — read-back at the top of this revision.)**
- The inherited prod-DSN query-string defect is verified at CODE level and at libpq-PARSE level only. No boot, no connection and no live-database read was made (the commission forbade it).
- `uv sync` ran in the bump module's worktree only. The stage worktree's own `uv run` (PyInstaller) is a separate environment and is not covered by any test here.
- ONE regression run per tree can miss a flaky red that happens to coincide on both sides. The 15 reds are the same named set the repair lane reported (4 pins + 11 in `tests/test_api.py`), which is corroborating, not proof against flakiness.

---

## Known risks

1. **LANDED — the repair is now ON the release base.** The repair diff was based on `dec56cfde`, not on a release base; the LANDING lane merged the whole lane (`8fdbaa1ad..9c31a55f0`) onto `origin/latest` @ **`a2347b4e9`** (the v0.32.65 release — the actual base merged onto; the `430dfe3b1` and `ff618dd7e` readings that stood here were earlier, stale positions of `origin/latest`). Result: 0 conflicts; the landing delta is 12 files, all kg1; the five version files were untouched by the range and left at upstream's `0.32.65`, then bumped to `0.32.66`. **WITHDRAWN:** the earlier advice here ("merging this branch wholesale would REGRESS the live version and drag the concurrent `iqlv-fix60` lane's work into the diff; rebase / cherry-pick the module commits"). A cherry-pick would have CONFLICTED — the module commits modify round-1 code that is absent on `origin/latest` — and the wholesale merge regressed nothing and dragged in nothing.
2. **The staged `v0.32.60` (peeled `12b7fb724`) does NOT contain this fix and MUST NOT be promoted.** This repair LANDED as **`v0.32.66`** — NOT `v0.32.63` (that slot, like `v0.32.64` and `v0.32.65`, was taken by other lanes before the landing).
3. **Liveness cost, stated as it is: a cancelled wake whose enqueue did NOT commit waits ~120 s PLUS up to a 90 s tick — roughly 120–210 s — before it is re-pended and re-delivered.** The lease (`WAKE_DELIVERING_LEASE_S = 120.0`) must expire first, and the re-pend happens on a LATER sweep tick (`DEFAULT_UPGRADE_JOURNAL_SWEEP_INTERVAL_SECONDS = 90`, `upgrade_journal_sweep.py:105`), which can arrive up to one interval after expiry. "Up to 120 s" is wrong: that is the lease alone. The wait is inside the 600 s wake-grace window, and the re-pend is the only branch that can duplicate. **REJECTED DESIGN ALTERNATIVE — "clear the lease on cancel" (recorded, NOT adopted; the reviewer's ruling stands):** clearing the lease on cancel would let the next tick arbitrate immediately, but at that moment the enqueue's worker thread may still be UNCOMMITTED (cancelling the awaiting task does not stop the thread) — immediate arbitration then finds no MessageQueue evidence and re-pends, and the late commit delivers a SECOND time. That is the original duplicate-delivery defect, re-opened. Not adopted.
4. **The 120 s lease is a design value, not a measured bound** (see "What is UNTESTED"). A duplicate is possible if a real in-flight delivery outlives it.
5. **The prior-wave F3-mirror contract was DELIBERATELY changed** (2 cases in `tests/unit/test_usage_path_tier_a_dedup.py`). The adapted cases are RED at `dec56cfde`, so the change is a discriminator, not a fudge — but a reviewer MUST read that diff and accept the contract change (it is reviewer finding #6 made executable).
6. **The pre-existing reds are base-attributable and unchanged — now MEASURED on the release base by the landing lane, not self-reported.** Regression set at the release base `a2347b4e9`: **15 failed / 659 passed** (674 collected); at the landed code tip `7c8ccef87`: **15 failed / 661 passed** (676 collected); the sorted `FAILED` node ids are byte-equal and there are 0 collection errors at both trees => **net-new reds = 0**. The +2 passed are two kg1-added nodes that are absent at base (both green). The 15-name set: `test_post_restart_arm_notify_journal.py::TestLatestMatchingEvent::test_returns_none_on_garbage_history`, `test_post_restart_arm_notify_no_parallel.py::TestNoNewHttpEndpoint::test_no_new_http_endpoint_in_api_router`, `test_upgrade_refusal_vocabulary_census.py::test_census_provenance_shape`, `::test_shape_scanner_clean`, plus 11 in `tests/test_api.py` (`test_create_instance_success`, `test_project_id_roundtrip`, `test_list_instances_no_project_id_filter`, `test_list_instances_filter_by_project_id`, `test_list_instances_filter_by_nonexistent_project_id`, `test_list_instances_project_id_with_status_filter`, `test_get_instance_success`, `test_get_instance_not_found`, `test_send_message_success`, `test_send_message_instance_not_found`, `test_global_exception_handler`). The repair lane's own figures (15 failed / 661 passed at `dec56cfde` and at `18af96386`) were a self-report against a DIFFERENT base; the release-base measurement above supersedes them. (The failed lane's handoff had listed SIX named reds; the two `tests/unit/tools/test_upgrade_tools.py` entries PASS — that correction stands.)
7. **The orphan-release path depends on the event loop still running.** In a daemon shutdown the callback may never fire; the lock is then only freed by the stale-break (needs the owner pid to die).
8. **The tester pack is NOT in this tip and its branch is LOCAL-ONLY** (`sonic/kg1-tester-pack` @ `59fbafd75` exists only in the local repository at `/home/nea/ensemble-src`; origin has no such ref, so `git fetch origin sonic/kg1-tester-pack` FAILS). Read it from that local repository's object store (read-only `git show`) and run it FROM INSIDE the tree under test (see "How to verify" and the trap below). If that local branch is ever pruned the pack is gone; it was run once against the landed tree (`RESULT: PASS`) while it existed.
9. **PACK TRAP (a false result, not a flake)**: a pack copied to `/tmp` resolves `REPO_ROOT` to `/` and SILENTLY TESTS THE MAIN CHECKOUT (the stale detached HEAD) — reporting a false `RESULT: FAIL`. A symlinked scratch root does the same. Always read the `Repo:` line the pack prints. Also set `PYTHON_BIN` explicitly, or the pack falls back to a pytest-less `/usr/bin/python3` and prints `RESULT: FAIL` with "No module named pytest" — a missing-interpreter artefact, not a result.
10. **The wake record can sit in `delivering` for the lease TTL after a cancellation, and is arbitrated only on a later tick** — a liveness cost of roughly 120–210 s (the 120 s lease PLUS up to one 90 s tick), bounded, and the record is arbitrated thereafter.
11. The repair touches the upgrade-journal lock protocol. The journal's own predicate refuses a locked write when the live history grew => the CAS fails LOUDLY and the next tick retries (no loss, no duplicate) — unchanged from the prior round.
12. **Exactly-once is NOT a property of this code.** Property (b) is narrowed to the paths the repair owns; two at-least-once seams are DECLARED, PRE-EXISTING and OWED (see "What changed", property (b)). Do not let a reader carry away "exactly once on every path".
13. **The post-stage receipts are NOT on the tagged tip.** They are in the landing lane's report and in the post-stage revision of this file on side branch `sonic/kg1-stage-record` (OFF the tag) — which now EXISTS: v0.32.66 is STAGED, NOT promoted (read-back at the top of that revision).
14. **`rollback_safe` for `v0.32.66` rests on ONE measurement:** the whole-scan migration delta `git diff --name-only v0.32.65 v0.32.66 -- daemon/migrations/versions/` must be EMPTY (the landing touches no migration). **Measured before the stage: EMPTY — 0 paths.** `ENSEMBLE_ROLLBACK_SAFE=1` is legitimate ONLY on that measurement; if the delta is non-empty the stage is left to refuse and the refusal is reported — the flag is never used to buy a stage.

---

## How to verify

**On a CLEAN worktree at the LANDED TIP — the release tag `v0.32.66`** (its code tip is `7c8ccef87`; `git diff --stat 7c8ccef87 v0.32.66` lists this file only) — NOT at v0.32.60 (which lacks the fix), NOT at the prior `dec56cfde` (which lacks round 2), and NOT at `18af96386`: that tree carries the ROUND-1 handoff (sha256 `a43b9f5bc942f4c465c27c0bb647d6f1d35f86a65e116ac5cab7d6a5c832128a`, measured), which is exactly the misdirection this revision removes.

```
git -C /home/nea/ensemble-src worktree add --detach <your-path> v0.32.66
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
# -> 43 passed (repair lane at 18af96386; re-measured by the landing lane at 7c8ccef87 on the release base: 43 passed in 7.22s)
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
# -> landing lane, 2026-12-12: tip 7c8ccef87 -> 15 failed, 661 passed (147.96s); release base a2347b4e9 (identical command) -> 15 failed, 659 passed (149.97s); sorted FAILED node ids byte-equal => net-new reds = 0
```

**The INDEPENDENT tester pack** (the tester leg's record — it is NOT in this tip; its branch `sonic/kg1-tester-pack` is LOCAL-ONLY, so do NOT `fetch` it — read it from the local repository's object store, and run it FROM INSIDE the tree under test):

```
git -C /home/nea/ensemble-src show sonic/kg1-tester-pack:test/packs/kg1_cancel_during_wait_unit_test.sh \
  > <your-path>/test/packs/kg1_cancel_during_wait_unit_test.sh
cd <your-path>
PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python timeout 300s bash test/packs/kg1_cancel_during_wait_unit_test.sh
rm -f <your-path>/test/packs/kg1_cancel_during_wait_unit_test.sh   # keep the tree clean
# -> "Repo: <your-path>"  AND  "RESULT: PASS"   (landing lane, measured on the landed tree 7c8ccef87: 1 passed in 9.03s)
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

**Repair-lane receipts, measured at `18af96386`** (a tree whose HANDOFF.md is the ROUND-1 text, sha256 `a43b9f5b…`; its CODE is byte-identical to the landed merge for every file the landing carries — so the CODE receipts below transfer by byte-identity, and the handoff text does not):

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

**Landing-lane receipts, measured on the release base and the landed tree (2026-12-12, 08:43–08:52Z; ONE run each):**

| receipt | value |
|---|---|
| regression set @ release base `a2347b4e9` | **15 failed, 659 passed** (674 collected), 149.97 s |
| regression set @ landed code tip `7c8ccef87` | **15 failed, 661 passed** (676 collected), 147.96 s |
| **net-new reds** | **0** (sorted `FAILED` node ids byte-equal; 0 collection `ERROR`s at both trees) |
| the +2 passed | two kg1-added nodes, absent at base, both green: `test_bench_event_loop_peg.py::test_loadavg_tolerance_refuses_when_drift_exceeds`; `test_journal_lock_offloop.py::TestCancelMidRollbackLockWait::test_cancel_mid_rollback_lock_wait_leaves_pending_and_delivers_once` |
| the lane's own 43 cases @ `7c8ccef87` | **43 passed** (7.22 s) |
| independent tester pack @ `7c8ccef87` | **RESULT: PASS** (1 passed, 9.03 s), `Repo:` = the tree under test |
| where `daemon` resolved | the tree under test at BOTH legs (`daemon/__init__.py` under the worktree; versions `0.32.65` at base, `0.32.66` at tip) — not the main checkout's editable install |
| trees after the runs | clean (`git status --porcelain` empty at both; no `.pytest_cache`, no bytecode) |

**The house's fence, carried:** `env -u POSTGRES_*` is a silent NO-OP (bash does not glob env names) — scrub PER VARIABLE, as above. `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` must be pinned EXPLICITLY (a `-u` on it strips the ambient guard and the boot sweep then kills LIVE processes). Scratch install dirs under a `mktemp` OUTSIDE the repo; never a live install dir, never the live journal. `PYTHONDONTWRITEBYTECODE=1`; `PYTHONPATH="$PWD"` so `daemon` resolves to the tree under test — the main checkout's `.venv` has an EDITABLE install pinning the main checkout, so `PYTHONPATH="$PWD"` is what makes the run test the right tree (verified: imports resolve to the worktree). Use the `tmp_path` fixture; never resolve a live-shaped path.

---

## Bash-raises used

**None — in either lane.** No bash command consumed a raise from sonic-leader; every command stayed inside the 600 s default.

*Repair lane:* every long operation ran OUTSIDE the blocking-bash budget as a background process (`proc`): the regression suites at base and at tip (~170 s and ~148 s), the tester-pack runs, and the RED runs. The fleet RAM guard refused a number of commands during that commission (including two `git worktree add` invocations and several of the module coders' commands); every refusal was re-shaped and re-run, and no result in this file is derived from a refused command.

*Landing lane:* the regression legs (149.97 s and 147.96 s), the two `--collect-only` legs (~9 s each), the own-tests leg (7.22 s) and the tester-pack run (9.03 s) each ran as ONE blocking call inside the 600 s default — deliberately NOT in `proc`: a background proc's completion wakes nothing, and with "ONE leg at a time" plus a single-turn budget a bounded blocking call was the only way to sequence base -> tip without a wait loop. They ran one at a time, never concurrently. The stage's builds are the exception and run under `proc` (see the landing lane's report).

*Tool-layer refusals in the landing lane (each refused BEFORE execution, so each is UNKNOWN-then-re-run, never a result):* (1) a `git worktree add` command that also `cd`-ed into the not-yet-existing worktree was refused by the root probe — nothing was created; re-shaped into a single-purpose command, which succeeded; (2) a `git add … && git commit …` pairing was refused (`commit intent paired with an index-mutating verb — stage in a separate call`) — nothing ran; re-shaped into two calls. (3) One further defect was caught BEFORE anything ran, by `bash -n` and by reading the script back: the bash tool layer expands dollar-brace forms before bash sees them (an array expansion arrived as `""`), so the regression runner was rewritten with no dollar-brace form at all before its first use. Any refusal that occurs AFTER this commit is push- or stage-side and is recorded in the landing lane's report, not here. (4) One operator slip, not a tool refusal: a heredoc was closed with the wrong terminator, so the tail of a READ-ONLY command was fed to Python (SyntaxError; nothing ran) — re-run correctly. (5) NO fleet-RAM-guard refusal occurred during this lane's builds: `npm ci` exit 0, the FE build exit 0, `stage.sh` exit 0; each ran alone, under `proc`, behind bounded waits of at most 285 s.
---

## Complexity self-assessment

**`medium`** — the verdict assessed after the explore + plan and BEFORE the first dispatch; it was not softened at any point, and it was not raised as a handover (no `handover suggestion` was issued).

Reasons from the plan: the commission partitioned into **three modules with DISJOINT file sets** (three source files, four test files, no file owned by two modules, and **no merge conflicted** — all three merges were clean `merge --no-ff`); there was **no schema change and no migration**; the risk concentrated in **two** modules (the journal-lock ownership/orphan semantics and the exactly-once arbitration), while the third (the usage-count contract) was contained. What pushed it above `low`: the repair touched a daemon-lifetime-wedging path (an orphaned acquire on the journal lock), the three properties had to be PROVEN rather than asserted (RED evidence on the pre-fix tree, mutants red in BOTH directions, a REAL foreign-PID subprocess holder — the gap the reviewer named), and the repair was ordered in slots with a real cross-module contract (`delivering_at` + the lease constant) and ONE genuine integration seam that the first merge exposed and the re-revision closed. What kept it below `high`: the reviewer's block PRESCRIBED the fix for all three blocking defects (the design was not mine to invent), every module had an existing seam to hook into, the failure semantics were specifiable in advance, and the fences ruled out the release/ceremony surface entirely.

**What would have made this `high`:** changing the journal's on-disk format, changing the upgrade/pending_op path's semantics, a schema migration, or touching the release/promote path. NONE of those was made.

**What this lane did NOT do, deliberately:** the reviewer's JUDGMENT ITEM (the default-policy TTFT measurement — >=3 repetitions per leg, the enforced loadavg gate with a stated tolerance, the off-load counters in the receipt) is a RECORDED RESIDUAL and was carried forward verbatim, NOT attempted. No re-measurement of the peg itself was performed — this commission was the cancel path only.

**Landing lane (2026-12-12) — `medium`**, assessed after the explore + plan and BEFORE the single dispatch; not softened, not raised as a handover. Reasons from the plan: the landing authored NO source (one five-file bump module, one coder wave); the landing merge probed and landed clean (0 conflicts — the forecast version-file hazard dissolved because the range touches no version file); the regression leg was a prescribed re-run of an existing recipe; the weight is procedural, not design — a push to `origin/latest`, a tag that must never be re-cut, a live-install stage under a RAM guard that is killing builds, and a payload that is NOT promote-ready. What would have made it `high`: a conflict outside the version files, a non-empty migration delta, any need to edit `stage.sh`/`lib.sh`, or a promote. NONE of those happened.
