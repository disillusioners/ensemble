# HANDOFF — house-reliability-pack (sonic-team)

Commission: front door 2293e729, 2026-12-27 22:35Z · project 83da04de
Base sha (origin/latest at plan-open): a1a090204a2e3464205e093c0e44645df91a4043
Integration branch: `sonic/house-reliability-pack`
Integration tip (all four modules merged): `8fe51e8d6de4f2089508cc6a360e12100e2cf4b9`
Route: STANDARD sonic — NO version bump, NO tag, NO stage, NO promote, NO restart (the cut lane owns v0.33.2+)
Evidence dir (read-only, named in the commission): the forensics set — FORENSICS-REPORT.md, A-findings.md, B-findings.md, A2-daemon-unit-props.txt, B7c/B7d, C-partB-verb.md.

## Files touched across modules

### M1 — drain-gate (item A) · branch `sonic/hrp-drain` @ `130a4ec9e848f0001a4b53171ae75d84c426df0c`
- `daemon/services/ram_guard/reasons.py` — new `REASON_DAEMON_DRAINING = "daemon_draining"` (deliberately NOT in `REASON_SET` — that set is the kill-lattice vocabulary pinned by `tests/unit/services/test_ram_guard_ladder.py`)
- `daemon/services/ram_guard/__init__.py` — the process-global drain latch (`set_spawn_draining` / `is_spawn_draining`)
- `daemon/services/ram_guard/spawn.py` — the gate sites in `prepare_spawn()`
- `daemon/api.py` — arms the latch as the FIRST action of the lifespan shutdown
- `daemon/manager.py` — arms it first in `shutdown()`, owner-gated (`_drain_latch_owner`)
- `tests/unit/test_bash_drain_gate.py` (new, 13 nodes)

### M3 — stage-create-claim (item B creation + authority text) · branch `sonic/hrp-stagecreate` @ `e830364bd5bc0e3ea75e1077f9311f180f4b8a4e`
- `scripts/maintenance/create_stage_tree.sh` (new) — the creation helper
- `docs/runbooks/stage-tree-lifecycle.md` — ONE AUTHORITY PER TREE, machine-checkable S2-O1, S2-O3, the two retire shapes
- `docs/runbooks/disk-stage-tree-retire.md` — the same authority statement + both shapes
- `tests/unit/test_stage_tree_creation_claim.py` (new, 27 nodes)

### M2 — stage-close-executor (item B code) · branch `sonic/hrp-closeexec` @ `e0321606fece7a32741214345d7e07fac8c0bd06`
- `scripts/maintenance/retire_stage_trees.sh` — the S2-O3 leg + the `--close <path>` single-tree close
- `daemon/services/disk_watchdog/stage_tree_leg.py` — the rendered S1–S6 commission now matches the runbook
- `tests/unit/test_stage_tree_s2o3_leg.py` (new, 16 nodes)

### M4 — retention-surfaces (items C + D) · branch `sonic/hrp-retention` @ `38ae7e2dbbcaf5318b8e8e673d99eef1adb8fc6a`
- `scripts/upgrade/lib.sh` — the gated eviction + the stale `.staging.*` reaper (inside `retention_evict`)
- `tests/unit/test_release_retention_gated_eviction.py` (new, 12 nodes)

## What changed

**(A) THE DRAIN-KILL HAZARD — the un-contained fallback now FAILS CLOSED while the daemon drains.** The incident mechanism, confirmed at the base: `daemon/api.py`'s lifespan shutdown clears the ram guard (`set_ram_guard(None)`, api.py:5943-5948) BEFORE `manager.shutdown()` drains in-flight turns (api.py:6288), so a turn's spawn took the `if guard is None: return PreparedSpawn(admitted=True, containment="none")` branch (spawn.py:1760-1763) and `daemon/tools/bash.py` spawned an UN-CONTAINED direct child inside the daemon cgroup; the launcher's 70 s "SIGKILL last resort" plus the daemon unit's `KillMode=mixed` then took that cgroup down, so `git worktree remove` died 0.985 s after its spawn (2,919 tracked files deleted, no git verb in any log). The fix: `prepare_spawn()` refuses any spawn that would run as a DIRECT CHILD of the daemon — the guard-OFF fallback (containment `none`) AND the `tracked` lane (its payload is spawned with `create_subprocess_exec` inside the daemon's cgroup, linux_cgroup.py:1806-1811; its reservation is returned by id so the next spawn is not masked) — with the typed reason `daemon_draining` and an actionable hint. The `service` transient-unit lane (a SIBLING unit that survives the daemon's death) is deliberately NOT refused. Both bash and proc lanes inherit it (they share `prepare_spawn` + `_build_refusal_envelope`).

**(B) STAGE-TREE OWNERSHIP + CLOSE AUTHORITY.** (1) Ownership by construction: the new helper creates the release-stage worktree, captures `head_sha`, and PRINTS the exact `wt.claim.<slug>` payload (`path`, `slug`, `branch`, **`state=active`** — the house LIVE vocabulary; staged-ness rides the `stage_tag` FIELD, never `state` — `role=release-stage`, `release_version`, `stage_tag`, `head_sha`, `owner_instance`) for the lane's OWN `shared_meta_kv` call BEFORE `stage.sh` runs; it never writes the row itself because the KV store is partitioned by the caller's `context_key` (only the lane's own call lands in its partition). It fails CLOSED rc=78 with a named reason and NO payload, refuses a repo behind `origin/latest` unless `--allow-behind`, and every post-create refusal names the tree it left behind (`removal=BY-HAND`, never `--force`, never `rm -rf` by the script). (2) **S2-O3 — the creator-gone ownership leg**, in the executor: registry attribution by the tree's EXACT registered path (never by name) + creator instance TERMINAL (the creator identity comes from WHICHEVER owner-bearing census row names that path — the `wt.claim.<slug>` row OR the `wt.active.<branch>.<task-id>` row for the tree's registered branch) + S1 done-purpose + S4 unoccupied; consulted ONLY on the `OWNERSHIP_UNKNOWN` verdict, so a live lane is never overridden; distinct tokens (`creator-not-terminal` / `registry-attribution-absent` / `purpose-not-done` / occupancy tokens) ride BESIDE the canonical refusal, never replacing it. (3) §5 reconciled with S2-O1 into ONE written authority per tree (creator / ceremony-lane closer / S2-O3 creator-gone closer / non-closer); S2-O1 is now MACHINE-CHECKABLE (the creation receipt IS the systemd USER JOURNAL's `ensemble-exec-*` argv line — the daemon log records neither the add nor the remove) and demoted to a FALLBACK of S2-O2; the two retire shapes are written down (SHAPE A git-lane `delete_keys` one-key-per-call read-back `{}`; SHAPE B `jsonb_set(meta_value,'{state}','"retired"')` row KEPT for audit — never a bulk delete). (4) **Every close emits the attestation**: the new `--close <path>` path runs S1–S6 → fresh re-decision → S4 occupancy gate → **S6 PRE-APPLY attestation** (unwritable ⇒ `REFUSE(now-attestation-unwritable)` rc=4, nothing removed) → `git worktree remove` WITHOUT `--force` → the house `wt-stage-close:` receipt with a RESOLVED symbolic `git_head` + `registry: before=N after=M` → the `jsonb_set` KV action PRINTED (row KEPT) → a machine-written `close-receipt.json` (never a hand-written RECEIPT.md).

**(C) STALE `.staging.<ver>.<pid>` ASSEMBLIES.** The retention sweep now reaps them (they were skipped outright at lib.sh:13931): age threshold (default 3 days, `ENSEMBLE_RETENTION_STAGING_MAX_AGE_DAYS`), NO `manifest.json`, NO holder (the existing fail-closed liveness probe; an unreadable `/proc` refuses), and a **PID-IDENTITY gate** — the pid's `/proc` start time is compared against the dir's kernel-owned ctime creator bound, so a **RECYCLED** pid no longer blocks the reap (that is exactly the Dec-11 dir's situation). Dry-run default, distinct `retention_staging_reap` journal event, `|| _warn` on every refusal append.

**(D) RELEASE PAYLOAD RETENTION — the inert leg named and gated.** The inert leg is `retention_evict` (`scripts/upgrade/lib.sh:13813-14088`): it evicts ONLY a release the journal affirmatively shows superseded (a later `commit` row for a version-greater W); every other candidate is HELD with a frozen reason token, and the 33 old payloads are held as **`no-journal-evidence`** (lib.sh:13968-13970) — the sweep prefers holding to guessing. NOT the cause: the P2.1 `stat -f '%m'` GNU debt is already closed by the uname dispatch at lib.sh:13951-13961. Eviction is now a GATED action: the fail-closed hold stays the DEFAULT, and an explicit opt-in (`ENSEMBLE_RETENTION_APPLY=1`, or `retention_evict --evict-no-journal-evidence` / `--reap-staging` — no other env enables anything) may evict a release whose ONLY hold reason is `no-journal-evidence`, NEVER current / previous / in_flight target / pending_op target / pointer target / staged-awaiting-ceremony / rollback target / a QUARANTINED version / a live-held dir. Provenance outlives the payload: the evicted `manifest.json` is copied to `<install_root>/data/evidence/retention-evict-<YYYYMMDD>/<version>.manifest.json` (derived from `INSTALL_DIR`, computed once per sweep) before removal, and a missing or uncopyable manifest REFUSES the eviction.

**NOT DONE — PART B (the three stale KV rows ids 11495 / 10839 / 10876):** resolved at the leader seat. `shared_meta_kv`'s `context_key` auto-resolves to the caller's tree root and our partition reads `{}` for those keys, so any `delete_keys` from a sonic seat is a silent no-op whose `{}` read-back would falsely read as success. This commission ran NO delete on those keys.

## What is UNTESTED

- **M1:** the whole `tests/unit/` tree was NOT run to completion (a `-n 2` run was killed on the wall clock; the targeted regression sets WERE compared against the base tree and are identical). The daemon's REAL lifespan shutdown was not exercised live (no restart / no promote, per the fences). The tracked-lane refusal is asserted at the `prepare_spawn` seam with a double, not with a real cgroup.
- **M3:** no live run of `create_stage_tree.sh` against the real canonical checkout (no live contact; no stage tree created); no end-to-end write of the printed `shared_meta_kv` call (that call is the lane's own); the journal-derived S2-O1 check was NOT executed against a live systemd user journal; the `PARTIAL-DIR-EXISTS` variant of the left-behind notice is pinned statically only (no fixture could make `git worktree add` fail after creating the dir).
- **M2:** the daemon service-cycle / trigger-matrix reds are pre-existing and environment-dependent (host facts / statvfs), not exercised here; the `--close` path was never run against a real registered stage tree with a live census (fixtures only).
- **M4:** no live promote-lane invocation of the gated env (no promote run); genuinely unreadable `/proc` is exercised through the test hook only; the manifest-copy failure under a genuinely read-only filesystem is not exercised.
- **Integration seams (unexercised):** (i) M1's drain gate has never run in the same live daemon as M2/M4's paths; (ii) the gated eviction has never run against the real 33-release install (fenced — the live install's `releases/**` untouched); (iii) the creation helper and the lane's own `shared_meta_kv` call have never been exercised end-to-end into a live partition; (iv) `scripts/upgrade/lib.sh` changed, so the **pipeline-scripts pin pair** (`PIPELINE_SCRIPTS_FLOOR_COMMIT` / `STAMP_REV`) must be re-pinned to the final merge sha by the cut lane — NOT done here (no stage).

## Known risks

- **A — residual exposure (stated, not fixed):** children spawned BEFORE the drain began are NOT gated (the gate is prospective); the launcher's 70 s hard cgroup SIGKILL is untouched; the `service` lane is deliberately not refused (a sibling unit survives the daemon's death, but a unit torn down with the daemon's user session is still exposed); lanes that bypass the unit path entirely remain exposed.
- **A — the KillMode / PartOf / own-scope route is STILL ruled out** (re-checked against `A2-daemon-unit-props.txt`: the daemon unit carries `KillMode=mixed`, `TimeoutStopUSec=1min 30s`, `SendSIGKILL=yes`): a direct child can only survive by LEAVING the daemon's cgroup (its own scope/unit), which IS the contained path — building it inside the fallback is the ORANGE structural change; `KillMode=process` on the daemon unit would change EVERY stop's orphan semantics (all direct children, including proc background processes, would survive every stop) and that unit file is operator-owned in the fenced live install; `PartOf`/`BindsTo` would make units die WITH the daemon — the opposite of survival — and the exec units are already unbound and already survive (B3). The exposed class is ONLY direct children.
- **A — ORANGE alternatives NOT taken (recorded for a follow-up):** keep the unit spawn path alive until turns drain (`daemon/manager.py` shutdown ordering); the lane-side Close Gate S0 ("never run `git worktree remove` while a promote/restart is armed") and interruption-tolerant removal (`mv <tree> <tree>.removing && rm -rf <tree>.removing`).
- **A — a documented DEVIATION from the brief:** `manager.shutdown()` arms the latch ONLY when the manager carries `_drain_latch_owner` (set by `api.py`'s composition root). The latch is PROCESS-WIDE, so ungated arming would make every later bash spawn in the same pytest session refused (cross-test pollution). Production behaviour is unchanged (the lifespan handler arms it first, and the daemon's manager is the owner); the deviation is pinned by `test_a_bare_manager_does_not_arm_the_process_global_latch`.
- **B:** `agents/**/workflow.md` still describe the TWO-leg S2 and never mention S2-O3 — editing them needs the `agents/.prompt-artifacts.sha256` re-stamp, which this lane's fences forbid (prompt-vs-runbook drift persists there). The claim-row key remains `wt.claim.<slug>` (slug default `stage-<version>`) while POK `giter-02` describes `wt.claim.<lane>__<tree>` — unreconciled, flagged for a curator. The S2-O3 leg relies on the canonical module's `claim_owner_from_row` / `TERMINAL_INSTANCE_STATUSES` (imported, never re-declared; the vocabulary was NOT widened).
- **C/D:** the manifest-preservation rule now also applies to the PRE-EXISTING journal-evidenced superseded-eviction path — a missing `manifest.json` refuses that eviction too (a deliberate fail-closed change to the existing path, journaled `reason=manifest-missing`).
- **Merge/integration:** slot 1 (drain-gate) landed LAST in the integration branch (its coder ran the broadest regression); the four file sets are disjoint, so the order carried no conflict risk — all four merges were clean `--no-ff` with zero conflicts. `scripts/upgrade/lib.sh` is a release-lane file in the executor family: the pipeline-scripts pin pair must be re-pinned by the cut lane before the next stage.
- **Pre-existing reds, NOT ours (verified identical at the clean base):** `tests/unit/test_stage_tree_lifecycle_docs.py::test_prompt_artifact_baseline_row_pins_the_current_ari_tools_note_bytes` (ari `tools_note.md` baseline row 60 vs 44); `tests/unit/services/disk_watchdog/test_timer_path.py` (3 host-facts nodes); the ram_guard events / bash spawn-stamp / manager-shutdown / api sets M1 enumerated (each compared against the base tree).

## How to verify

```bash
cd /home/nea/ensemble-src-wt-house-reliability          # integration tip 8fe51e8d6de4f2089508cc6a360e12100e2cf4b9
S=$(mktemp -d)
# (A) the drain gate + the REASON_SET pin (the new reason must NOT be in the kill-lattice set)
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$S" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_bash_drain_gate.py \
  tests/unit/services/test_ram_guard_ladder.py \
  tests/unit/services/test_ram_guard_errors.py \
  tests/unit/services/test_ram_guard_fix_cycle_c1.py -q -p no:cacheprovider
# (B) creation + close authority
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$S" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_stage_tree_creation_claim.py tests/unit/test_stage_tree_s2o3_leg.py \
  tests/unit/test_retire_stage_trees.py \
  tests/unit/services/disk_watchdog/test_stage_tree_leg.py -q -p no:cacheprovider
# (C/D) the retention surfaces
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$S" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_release_retention_gated_eviction.py -q -p no:cacheprovider
bash tests/packs/release_retention_eviction_pack.sh
```
Measured on the merged tip: **281 passed, 0 failed** for the pytest set above (9 files) and **RESULT: PASS=73 FAIL=0 ALL PASS** for the pack. The pre-existing red is reproducible with `tests/unit/test_stage_tree_lifecycle_docs.py` (35 passed + 1 pre-existing).

Runtime shapes an operator/verifier can observe: the drain refusal envelope carries `reason: "daemon_draining"` with the hint "Wait for the daemon to come back and re-run the command; a contained execution (the transient-unit lane) is unaffected." · the gated eviction is `ENSEMBLE_RETENTION_APPLY=1` (or `retention_evict --evict-no-journal-evidence` / `--reap-staging`) · the single-tree close is `scripts/maintenance/retire_stage_trees.sh --close <path>` (same gate, same receipt vocabulary) · the creation helper is `scripts/maintenance/create_stage_tree.sh --version <v> --owner-instance <id>`.

## Bash-raises used

none — every command ran under the 600 s bash rule; the long suites and the merge verification ran under `proc` (background), not a blocking call.

## Complexity self-assessment

`complexity: high` — four items across three coupled surfaces (the daemon spawn path, the 2.3k-line stage-tree retire executor, and the release lane's `lib.sh` retention sweep), each with a fail-closed design bar and a mutation-meaningful test bar, plus a live-release blast radius.
`override: user` — the standing "sonic team only, for speed" override applied; the commission was PROCEEDED with a NARROWER split (4 modules, disjoint file sets) and more decomposition. The verdict is recorded verbatim and is NOT softened.
