# HANDOFF — house-reliability-pack (sonic-team)

Commission: front door 2293e729, 2026-12-27 22:35Z · project 83da04de
Base sha (origin/latest at plan-open): a1a090204a2e3464205e093c0e44645df91a4043
First landed tip (the commission's initial landing): ff044144b15a9c46b260650ef5ee36186bed69ee
**FIX-ROUND tip (this handoff; landed ON TOP of ff044144b as NEW commits): 39abf3691a124a1dc5a9bd0109563390d1f43ba9**
Integration branch: `sonic/house-reliability-pack`
Route: STANDARD sonic — NO version bump, NO tag, NO stage, NO promote, NO restart (the cut lane owns v0.33.2+)
Evidence dir (read-only, named in the commission): the forensics set — FORENSICS-REPORT.md, A-findings.md, B-findings.md, A2-daemon-unit-props.txt, B7c-systemctl-show.txt, B7d-git-doc.txt, C-partB-verb.md.

## Files touched across modules

### M1 — drain-gate (item A) · branch `sonic/hrp-drain` @ `130a4ec9e`
- `daemon/services/ram_guard/reasons.py` — new `REASON_DAEMON_DRAINING = "daemon_draining"` (deliberately NOT in `REASON_SET` — the kill-lattice vocabulary pinned by `tests/unit/services/test_ram_guard_ladder.py`)
- `daemon/services/ram_guard/__init__.py` — the process-global drain latch (`set_spawn_draining` / `is_spawn_draining`)
- `daemon/services/ram_guard/spawn.py` — the gate sites in `prepare_spawn()`
- `daemon/api.py` — arms the latch as the FIRST action of the lifespan shutdown
- `daemon/manager.py` — arms it first in `shutdown()`, owner-gated (`_drain_latch_owner`)
- `tests/unit/test_bash_drain_gate.py` (new, 13 nodes)

### M3 — stage-create-claim (item B creation + authority text) · branch `sonic/hrp-stagecreate` @ `e830364bd`
- `scripts/maintenance/create_stage_tree.sh` (new) — the creation helper
- `docs/runbooks/stage-tree-lifecycle.md` — ONE AUTHORITY PER TREE, machine-checkable S2-O1, S2-O3, the two retire shapes
- `docs/runbooks/disk-stage-tree-retire.md` — the same authority statement + both shapes
- `tests/unit/test_stage_tree_creation_claim.py` (new)

### M2 — stage-close-executor (item B code) · branch `sonic/hrp-closeexec` @ `e0321606f`
- `scripts/maintenance/retire_stage_trees.sh` — the S2-O3 leg + the `--close <path>` single-tree close
- `daemon/services/disk_watchdog/stage_tree_leg.py` — the rendered S1–S6 commission
- `tests/unit/test_stage_tree_s2o3_leg.py` (new)

### M4 — retention-surfaces (items C + D) · branch `sonic/hrp-retention` @ `38ae7e2db`
- `scripts/upgrade/lib.sh` — the gated eviction + the stale `.staging.*` reaper (inside `retention_evict`)
- `tests/unit/test_release_retention_gated_eviction.py` (new)

### F1 — fix round: close-path KV/receipt (BLOCKING-1, BLOCKING-2, NIT-8) · branch `sonic/hrp-fix1` @ `133414ede` + `d7af528a5`
- `scripts/maintenance/retire_stage_trees.sh` — SHAPE B predicate on the row's OWN id + the named verb/seat/gates/receipt + the post-close verification leg + `ownership-leg=` on the receipt line
- `daemon/services/disk_watchdog/stage_tree_leg.py` — the rendered commission names the verb/seat/receipt; S2-O1 is an operator check
- `docs/runbooks/stage-tree-lifecycle.md` — the receipt claims made true; S2-O1 struck as an executor-emitted leg; NIT-8 precision
- `docs/runbooks/disk-stage-tree-retire.md` — the SHAPE B section aligned (verb/seat/gates/receipt/pending-executor/overdue/UNVERIFIED)
- `tests/unit/test_stage_tree_s2o3_leg.py` (+8 nodes) · `tests/unit/test_stage_tree_creation_claim.py` (+9 nodes)

### F2 — fix round: retention lib.sh (SHOULD-3, SHOULD-5, SHOULD-6, NIT-9) · branch `sonic/hrp-fix2` @ `a9945d9cc`
- `scripts/upgrade/lib.sh` — the provenance block reordered before the journal append; the numeric pid guard; the btime-proven proc root
- `tests/unit/test_release_retention_gated_eviction.py` (+8 nodes; the test pid computed from `/proc/sys/kernel/pid_max`)

## What changed

**(A) THE DRAIN-KILL HAZARD — the un-contained fallback now FAILS CLOSED while the daemon drains.** The incident mechanism, confirmed at the base: `daemon/api.py`'s lifespan shutdown clears the ram guard (`set_ram_guard(None)`, api.py:5943-5948) BEFORE `manager.shutdown()` drains in-flight turns (api.py:6288), so a turn's spawn took the `if guard is None: return PreparedSpawn(admitted=True, containment="none")` branch (spawn.py:1760-1763) and `daemon/tools/bash.py` spawned an UN-CONTAINED direct child inside the daemon cgroup; the launcher's 70 s "SIGKILL last resort" plus the daemon unit's `KillMode=mixed` then took that cgroup down, so `git worktree remove` died 0.985 s after its spawn (2,919 tracked files deleted, no git verb in any log). The fix: `prepare_spawn()` refuses any spawn that would run as a DIRECT CHILD of the daemon — the guard-OFF fallback (containment `none`) AND the `tracked` lane (its payload is spawned inside the daemon's cgroup; its reservation is returned by id so the next spawn is not masked) — with the typed reason `daemon_draining` and an actionable hint. The `service` transient-unit lane (a SIBLING unit that survives the daemon's death) is deliberately NOT refused. Both bash and proc lanes inherit it.

**(B) STAGE-TREE OWNERSHIP + CLOSE AUTHORITY.** (1) Ownership by construction: the new helper creates the release-stage worktree, captures `head_sha`, and PRINTS the exact `wt.claim.<slug>` payload (`state=active` — the house LIVE vocabulary; staged-ness rides the `stage_tag` FIELD, never `state`) for the lane's OWN `shared_meta_kv` call BEFORE `stage.sh` runs; it fails CLOSED rc=78 with a named reason and NO payload, refuses a repo behind `origin/latest` unless `--allow-behind`, and every post-create refusal names the tree it left behind (`removal=BY-HAND`). (2) **S2-O3 — the creator-gone ownership leg** (registry attribution by the EXACT registered path + creator instance TERMINAL via whichever owner-bearing census row names that path + S1 done-purpose + S4 unoccupied), consulted ONLY on the `OWNERSHIP_UNKNOWN` verdict, so a live lane is never overridden. (3) §5 reconciled with S2-O1 into ONE written authority per tree; S2-O1 demoted to a FALLBACK of S2-O2. (4) The `--close <path>` path: S1–S6 → fresh re-decision → S4 gate → **S6 PRE-APPLY attestation** (unwritable ⇒ rc=4, nothing removed) → `git worktree remove` WITHOUT `--force` → the house `wt-stage-close:` receipt → a machine-written `close-receipt.json`.

**(B — FIX ROUND, BLOCKING-1/2):** the close path no longer prints a bare `jsonb_set`. Every KV action carries **`executor=ens_db_repair_execute`** (`daemon/tools/ens_db_tools.py:939` — the ONLY in-house DML verb that can reach a FOREIGN partition) **+ `seat=maintenancer`** (the only seat holding `ens-db`) **+ its three gates** (kill-switch `ENSEMBLE_REPAIR_ENABLED`; input validation — no `.sql` filename, no non-idempotent DML, no self-surgery; the single-use confirm nonce, 5-min TTL, action-bound — the dry-run mints it, the confirm consumes it) **+ the `repair_log` receipt** (every dry-run AND every committed repair writes a row in the SAME BEGIN/COMMIT — that row IS the receipt), and stays **`status=pending-executor`** with `receipt=null` until one exists. The printed predicate is the runbook's **SHAPE B on the row's OWN id with the state-before**; a census row without an `id` emits the **resolution SELECT** + `id=unresolved`, never a predicate that is not the runbook's shape. A **post-close verification leg** flags a still-`active` row as `wt-stage-kv-overdue: … reason=kv-retire-overdue` and records `kv_retire_overdue` in the receipt (**`null` = UNVERIFIED, never "clean"**). The `wt-stage-close:` line carries **`ownership-leg=S2-O2`** or **`S2-O3(owner=<instance[:8]>,registry=<path>)`** — never `-`/null; a legless close refuses before removal. **S2-O1 is STRUCK as an executor-emitted leg**: the executor never performs a journal read and never emits `creation-receipt=`; S2-O1 is an **OPERATOR/HUMAN check**, stated plainly in both runbooks and in the rendered commission. NIT-8 precision rides the same edit: a helper-created tree run through the bash tool **DOES** leave a `Started ensemble-exec-*` line (carrying `create_stage_tree.sh`, not `worktree add`), and a non-empty journal match is an **INDICATOR, not proof**.

**(C) STALE `.staging.<ver>.<pid>` ASSEMBLIES.** Reaped by the retention sweep under an explicit opt-in: age threshold, NO `manifest.json`, NO holder (the fail-closed liveness probe), and a **PID-IDENTITY gate** (the pid's `/proc` start time vs the dir's kernel-owned ctime creator bound) so a **RECYCLED** pid no longer blocks the reap. Dry-run default, distinct `retention_staging_reap` journal event.

**(C/D — FIX ROUND, SHOULD-5/6):** `_hrp_pstart` is guarded **numerically** before the creator-bound comparison — a non-numeric start epoch now **HOLDS** with `retention_refuse reason=pid-identity-unreadable` instead of falling through to the reap, and the `2>/dev/null` suppression is gone from the comparison (the "recycled" verdict stays explicit: a numeric start strictly greater than the bound). `_retention_pid_start_epoch` **proves `<proc_root>/stat`'s `btime` BEFORE the pid-dir absence path can return rc 1**, so an empty or btime-less proc root **fails CLOSED** instead of reporting every pid dead.

**(D) RELEASE PAYLOAD RETENTION — the inert leg named and gated.** The inert leg is `retention_evict` (`scripts/upgrade/lib.sh`): it evicts ONLY a release the journal affirmatively shows superseded; every other candidate is HELD with a frozen reason token, and the 33 old payloads are held as **`no-journal-evidence`** — the sweep prefers holding to guessing. NOT the cause: the P2.1 `stat -f '%m'` GNU debt was already closed by the uname dispatch. Eviction is now a GATED action: the fail-closed hold stays the DEFAULT, and an explicit opt-in (`ENSEMBLE_RETENTION_APPLY=1`, or `retention_evict --evict-no-journal-evidence` / `--reap-staging` — no other env enables anything) may evict a release whose ONLY hold reason is `no-journal-evidence`, NEVER current / previous / in_flight target / pending_op target / pointer target / staged-awaiting-ceremony / rollback target / a QUARANTINED version / a live-held dir. Provenance outlives the payload: the evicted `manifest.json` is copied to `<install_root>/data/evidence/retention-evict-<YYYYMMDD>/<version>.manifest.json` before removal, and a missing or uncopyable manifest REFUSES the eviction.

**(D — FIX ROUND, SHOULD-3):** the provenance (manifest-copy) block was moved **BETWEEN the liveness probe and the `retention_evict` journal append**, so a REFUSED eviction (manifest-missing / manifest-copy-failed / evidence-root-unwritable) emits **ONLY its `retention_refuse` row** — never a FALSE `retention_evict` row beside it (`promote.sh:414` tells operators to read those rows to learn whether retention removed a dir).

**NOT DONE — PART B (the three stale KV rows ids 11495 / 10839 / 10876):** resolved at the leader seat. `shared_meta_kv`'s `context_key` auto-resolves to the caller's tree root and our partition reads `{}` for those keys, so any `delete_keys` from a sonic seat is a silent no-op whose `{}` read-back would falsely read as success. This commission ran NO delete on those keys.

## What is UNTESTED

- **M1:** the whole `tests/unit/` tree was NOT run to completion (a `-n 2` run was killed on the wall clock; the targeted regression sets WERE compared against the base tree and are identical). The daemon's REAL lifespan shutdown was not exercised live (no restart / no promote, per the fences). The tracked-lane refusal is asserted at the `prepare_spawn` seam with a double, not with a real cgroup.
- **M3:** no live run of `create_stage_tree.sh` against the real canonical checkout (no live contact; no stage tree created); no end-to-end write of the printed `shared_meta_kv` call (that call is the lane's own); the journal-derived S2-O1 check was NOT executed against a live systemd user journal (and is now an OPERATOR check, not executor code); the `PARTIAL-DIR-EXISTS` variant of the left-behind notice is pinned statically only.
- **M2/F1:** the `--close` path was never run against a real registered stage tree with a live census (fixtures only); the daemon service-cycle / trigger-matrix reds are pre-existing and environment-dependent; **the `kv-retire-unverified` error path (a failing census re-read) is not exercised by a test**; **the `--kv-receipt` flag was exercised with a SYNTHETIC token only, never a real `repair_log` id** (the executor is DB-free by design — the real receipt is the maintenancer seat's `repair_log` row).
- **M4/F2:** no live promote-lane invocation of the gated env (no promote run); genuinely unreadable `/proc` and a genuinely read-only filesystem are exercised through the test seams only; **the SHOULD-3 reorder leaves an ORPHAN manifest copy in the evidence root when the journal append subsequently fails** (fix-contract b: the copy is now made before the receipt is durable — the dir is still held, no `rm -rf`; only an extra evidence file); **the manifest-copy-failure leg simulates the copy failure with a shell `cp` wrapper** (the manifest copy is the only `cp` in the sweep — a chmod-based simulation is void as root).
- **PRE-EXISTING, left for the leader's ruling (F2 risk 2):** SHOULD-6 was scoped to `_retention_pid_start_epoch` (the NEW identity probe). The **pre-existing** `_retention_liveness_holder` still passes VACUOUSLY on an empty proc root (rc 1, no holder) — the staging reap is now refused by the identity probe, but the RELEASE-eviction path still relies on that liveness probe alone. `ENSEMBLE_RETENTION_PROC_ROOT` is a TEST SEAM (production is `/proc`), so the exposure is a scratch-harness one; changing it would have flipped a pre-existing test's refusal reason (`pid-identity-unreadable` → `proc-root-unreadable`), so it was NOT changed.
- **Integration seams (unexercised):** (i) M1's drain gate has never run in the same live daemon as M2/M4's paths; (ii) the gated eviction has never run against the real 33-release install (fenced); (iii) the creation helper and the lane's own `shared_meta_kv` call have never been exercised end-to-end into a live partition; (iv) `scripts/upgrade/lib.sh` changed, so the **pipeline-scripts pin pair** (`PIPELINE_SCRIPTS_FLOOR_COMMIT` / `STAMP_REV`) must be re-pinned to the final merge sha by the cut lane — NOT done here (no stage).

## Known risks

- **A — residual exposure (stated, not fixed):** children spawned BEFORE the drain began are NOT gated (the gate is prospective); the launcher's 70 s hard cgroup SIGKILL is untouched; lanes that bypass the unit path entirely remain exposed.
- **A — the service lane's own client is exposed (reviewer SHOULD-4a):** the service lane's transient-unit CLIENT (the `--user --wait --pipe` invocation, `daemon/services/ram_guard/platform/linux_cgroup.py:1806-1811`, `start_new_session=True`) is itself a long-lived DIRECT CHILD of the daemon that dies at the launcher kill — the PAYLOAD survives in the sibling unit, but its stdio pipe breaks and the RESULT IS LOST TO THE TURN.
- **A — the latch arms AFTER uvicorn's bounded task-drain (reviewer SHOULD-4b):** the latch arms at `lifespan.shutdown`, which uvicorn runs AFTER its bounded task-drain — **tracked-lane spawns in that earlier window are ungated**. An earlier arming hook (before the task drain) was NOT added in the fix round: it touches the lifespan's drain ordering (a larger change than the finding), so it is DOCUMENTED here instead of half-landed.
- **A — the tracked-lane spawn site (citation corrected, reviewer NIT-7):** the tracked lane spawns its payload at `daemon/services/ram_guard/platform/linux_tracked.py:123-135` — NOT `linux_cgroup.py:1806-1811` (that is the transient-unit CLIENT).
- **A — SendSIGKILL (citation corrected, reviewer NIT-7):** the daemon unit's `SendSIGKILL=yes` is recorded in `B7c-systemctl-show.txt` (with `KillMode=mixed`, `TimeoutStopUSec=1min 30s`, `KillSignal=15`); `A2-daemon-unit-props.txt` carries the unit's `KillMode=mixed` / `TimeoutStopUSec` but NOT `SendSIGKILL`.
- **A — the KillMode / PartOf / own-scope route is STILL ruled out** (re-checked): a direct child can only survive by LEAVING the daemon's cgroup (its own scope/unit), which IS the contained path; `KillMode=process` on the daemon unit would change EVERY stop's orphan semantics and that unit file is operator-owned in the fenced live install; `PartOf`/`BindsTo` would make units die WITH the daemon — the opposite of survival — and the exec units are already unbound and already survive (B3).
- **A — ORANGE alternatives NOT taken (recorded for a follow-up):** keep the unit spawn path alive until turns drain (`daemon/manager.py` shutdown ordering); the lane-side Close Gate S0 ("never run `git worktree remove` while a promote/restart is armed") and interruption-tolerant removal (a two-step rename-then-delete of the tree).
- **A — a documented DEVIATION from the brief:** `manager.shutdown()` arms the latch ONLY when the manager carries `_drain_latch_owner` (set by `api.py`'s composition root). The latch is PROCESS-WIDE, so ungated arming would refuse every later bash spawn in the same pytest session. Production behaviour is unchanged; the deviation is pinned by `test_a_bare_manager_does_not_arm_the_process_global_latch`.
- **B — the KV retire is PENDING-EXECUTOR by design:** the executor never runs the verb, so a retired row needs the maintenancer seat to execute `ens_db_repair_execute` and produce the `repair_log` receipt. Until then the close receipt carries `status=pending-executor` and `kv_receipt=null`, and the post-close leg flags a still-`active` row as `kv-retire-overdue` — **the debt is VISIBLE, not silent, but it is NOT closed by this commission**. `kv_retire_overdue: null` means UNVERIFIED (the census re-read could not be performed), never "clean".
- **B:** `agents/**/workflow.md` still describe the TWO-leg S2 and never mention S2-O3 — editing them needs the `agents/.prompt-artifacts.sha256` re-stamp, which this lane's fences forbid. The claim-row key remains `wt.claim.<slug>` while POK `giter-02` describes `wt.claim.<lane>__<tree>` — unreconciled, flagged for a curator.
- **C/D:** the manifest-preservation rule also applies to the PRE-EXISTING journal-evidenced superseded-eviction path (a missing `manifest.json` refuses that eviction too — deliberate, journaled `reason=manifest-missing`). The SHOULD-3 reorder's orphan-manifest-copy case is stated above.
- **D — the pack is REGRESSION-ONLY for C/D (tester's D1 note):** `tests/packs/release_retention_eviction_pack.sh` (73 cases) pins the OLDER AMEND-1 contract and does **NOT** cover the new provenance-preservation rule — under the "manifest copy removed" mutant the pack stayed GREEN (`PASS=73 FAIL=0`) while `test_release_retention_gated_eviction.py` went RED (2 failed). **The pytest suite is the mutation-sensitive leg for C/D; the pack is the regression leg.**
- **Merge/integration:** the initial landing merged slot 1 (drain-gate) LAST (its coder ran the broadest regression); the four file sets were disjoint, so the order carried no conflict risk. The fix round merged slot 1 (`hrp-fix1`) then slot 2 (`hrp-fix2`) — both clean `--no-ff`, zero conflicts. `scripts/upgrade/lib.sh` is a release-lane file in the executor family: **the pipeline-scripts pin pair must be re-pinned by the cut lane before the next stage.**
- **Pre-existing reds, NOT ours (verified identical at the clean base):** `tests/unit/test_stage_tree_lifecycle_docs.py::test_prompt_artifact_baseline_row_pins_the_current_ari_tools_note_bytes` (ari `tools_note.md` baseline row 60 vs 44); `tests/unit/services/disk_watchdog/test_timer_path.py` (3 host-facts nodes); `tests/test_release_journal.sh` (4 FAILs in cap/cooldown/quarantine math + the BSD `date -j` family — verified pre-existing at `ff044144b` with the base lib.sh); the ram_guard events / bash spawn-stamp / manager-shutdown / api sets M1 enumerated.

## How to verify

```bash
cd /home/nea/ensemble-src-wt-house-reliability          # REAL tip: 39abf3691a124a1dc5a9bd0109563390d1f43ba9
S=$(mktemp -d)
# (A) the drain gate + the REASON_SET pin (the new reason must NOT be in the kill-lattice set)
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$S" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_bash_drain_gate.py \
  tests/unit/services/test_ram_guard_ladder.py \
  tests/unit/services/test_ram_guard_errors.py \
  tests/unit/services/test_ram_guard_fix_cycle_c1.py -q -p no:cacheprovider
# (B) creation + close authority (incl. the fix round's SHAPE B / verb+seat / ownership-leg pins)
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$S" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_stage_tree_creation_claim.py tests/unit/test_stage_tree_s2o3_leg.py \
  tests/unit/test_retire_stage_trees.py \
  tests/unit/services/disk_watchdog/test_stage_tree_leg.py -q -p no:cacheprovider
# (C/D) the retention surfaces (the MUTATION-SENSITIVE leg for C/D)
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$S" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_release_retention_gated_eviction.py -q -p no:cacheprovider
# the REGRESSION leg for C/D (it does NOT cover the provenance rule - see Known risks)
bash tests/packs/release_retention_eviction_pack.sh
```

Measured on the fix-round tip `39abf3691`: **306 passed, 0 failed** for the pytest set above (9 files) and **RESULT: PASS=73 FAIL=0 ALL PASS** for the pack. The pre-existing red is reproducible with `tests/unit/test_stage_tree_lifecycle_docs.py` (35 passed + 1 pre-existing).

Runtime shapes an operator/verifier can observe: the drain refusal envelope carries `reason: "daemon_draining"` with the hint "Wait for the daemon to come back and re-run the command; a contained execution (the transient-unit lane) is unaffected." · the gated eviction is `ENSEMBLE_RETENTION_APPLY=1` (or `retention_evict --evict-no-journal-evidence` / `--reap-staging`) · the single-tree close is `scripts/maintenance/retire_stage_trees.sh --close <path>` (same gate, same receipt vocabulary; `ownership-leg=` on the receipt line) · the creation helper is `scripts/maintenance/create_stage_tree.sh --version <v> --owner-instance <id>`.

## Bash-raises used

none — every command ran under the 600 s bash rule; the long suites and the merge verification ran under `proc` (background), not a blocking call.

## Complexity self-assessment

`complexity: high` — four items across three coupled surfaces (the daemon spawn path, the 2.3k-line stage-tree retire executor, and the release lane's `lib.sh` retention sweep), each with a fail-closed design bar and a mutation-meaningful test bar, plus a live-release blast radius.
`override: user` — the standing "sonic team only, for speed" override applied; the commission was PROCEEDED with a NARROWER split (4 modules, disjoint file sets) and more decomposition. The verdict is recorded verbatim and is NOT softened.
