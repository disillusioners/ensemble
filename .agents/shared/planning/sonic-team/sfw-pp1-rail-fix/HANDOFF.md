# SONIC-HANDOFF — sfw-pp1-rail-fix (the v0.32.4 verdict lane's review blocker)

**Commission.** RE-DISPATCH (the leader's one permitted re-dispatch) of `sched-fire-watch-settle-fix`: the v0.32.4 fix merged and shipped as v0.32.4/v0.32.5 (v0.32.5 LIVE); the verification wave returned **TEST: PASS** + **REVIEW: NEEDS-REVISION** with ONE blocking regression. This lane fixes that blocker, adds the missing pins, corrects the stale records, and lands the next free slot. **No promote.**

**Release identity.** Tag **v0.32.10** (annotated object `ed67c53cfcc291eba83cc89e305a168d21125f54` → peeled `6aaa2bb89bb0fb2fa707609d04065385dc2e6e1b`), staged at `/home/nea/agents-ensemble/releases/v0.32.10` (manifest `version=v0.32.10`, `binary_version=0.32.10`, `staged_at=2026-12-02T18:00:10Z`, `source_commit=6aaa2bb89bb0fb2fa707609d04065385dc2e6e1b`, `rollback_safe=true source=explicit=true`, `contains_contract_phase=true`, `known_schema_gen=20261128_142000_add_processed_message_payload.sql`, `binary_sha256=73afabac5811027627eb0c9d0dadeff378c0bae619dd15927964aa4d8e409d20`). `current` still → **v0.32.5** (no promote; `releases/state.json` `in_flight=null`).

**Range.** lane base `14d07f8e9` → sync-merged `85a983350` (onto `fd4acbaf1`) → stamp re-pin `744a7e86c` → bump/tag `6aaa2bb89`. Lane-owned diff `fd4acbaf1..6aaa2bb89` = **11 files, +497/−34**; plus this HANDOFF.md (the 12th file, +108 lines) ⇒ **12 files, +605/−34**.

## Files touched across modules

- **M1 — `sfw-rail-fix-src`** (branch `feature/sfw-rail-fix-src` @ `fa90c2db1`):
  - `daemon/services/work_notifier.py` (+117/−12)
  - `tests/unit/services/test_zero_watcher_verdict_truthfulness.py` (+361/−15)
- **M2 — `sfw-rail-record-fix`** (branch `feature/sfw-rail-record-fix` @ `ab33ad3ac`):
  - `.agents/tester/PACKS.md` (1 line: the `sched_fire_watch_verdict_observation` row)
  - `.agents/shared/planning/sonic-team/sched-fire-watch-verdict/HANDOFF.md` (+1, additive correction bullet)
- **Integration / release (the integrator, declared — NOT module authorship)**:
  - `CHANGELOG.md` (+11 — the v0.32.10 release notes, folded into the bump commit by `scripts/bump_version.py`'s 5-file convention)
  - `daemon/__init__.py`, `pyproject.toml`, `tests/test_api.py`, `uv.lock` (+1/−1 each — the version fileset; `uv.lock` delta = the version line only)
  - `scripts/upgrade/lib.sh`, `daemon/tools/upgrade_tools.py` (+1/−1 each — the house single-writer stamp re-pin, `scripts/bump-pipeline-floor.sh`; see `## Known risks`)
  - `.agents/shared/planning/sonic-team/sfw-pp1-rail-fix/HANDOFF.md` (this file)

## What changed

**The blocker (reviewer finding 1) — the rail announced a gap it closed in the same call.** v0.32.4's `_warn_on_outstanding_gap` ran at `work_notifier.py:818`, BEFORE the notify loop: carrier A claims W → the enqueue throws → the S15 compensation restores the row → carrier B finds `[W]`, sees `claimed={W} ⊄ delivered={}` and emits the pinned `PP1 zero-watcher terminal fire … the terminal report is NOT being delivered` — then claims and DELIVERS W in the very same call (:1510-1511). The false WARN also burned the once-per-`work_id` slot and stamped `verdict="warned"`, so the observer twin stayed silent and the false WARN was the only PP1 line for a work that WAS delivered. The base warned only on an empty watcher list, so this false verdict did not exist before v0.32.4.

**The fix (observability only).** The announcement now runs AFTER the carrier's own delivery attempt (after the notify loop AND the S15 compensation, immediately before `return notified`), and fires only when a gap that existed at that carrier's **ENTRY** — captured before its own CAS claim via the new read-only `_outstanding_watchers()` helper — still holds one of the **same** watcher ids. A gap the carrier closes by delivering is never announced; a gap that persists (the retry fails again, or the compensation lost the row) still warns EXACTLY ONCE across both carriers with the observer twin silent (`verdict="warned"`). The pinned literal, the once-per-`work_id` slot, `record_work_verdict(..., "warned")` and `undelivered_watchers=N` are unchanged. On a ledger overflow the helper returns a conservative sentinel (the gap still reads outstanding — the same direction as `undelivered_watcher_count`).

**The pins.** `tests/unit/services/test_zero_watcher_verdict_truthfulness.py` 20 → **25** nodes: pin **(f)** now RESETS `enqueue_message` before the second carrier, so the compensated retry DELIVERS → **zero PP1, one delivery, `was_work_delivered` True, slot not burned**; new **(j)** the blocker regression (carrier A claims → enqueue raises → compensation restores → carrier B delivers → **zero PP1 across both carriers**, exactly one delivery, no duplicate-carrier record, `work_verdict is None`); new **(k)** the genuine-gap counterpart (the compensation UPSERT also throws ⇒ the row is genuinely gone ⇒ **exactly one** PP1 naming `undelivered_watchers=1`, twin silent under its real `_notified_count == 0` precondition); new **(l)** the persistent-gap counterpart at the MOVED emit site (both carriers fail ⇒ the rail fires once, twin silent); two **(m)** documentation pins for the read-only asymmetry.

**Finding 4 (read-only rows) — DOCUMENTED, behaviour unchanged.** The ledger's INVARIANT docstring claimed read-only (`matching_readonly`) rows "are not recorded"; that is FALSE for the `delivered` set: :1510-1511 records a successful TERMINAL enqueue for EVERY notify-list row, while `claimed` only ever holds CAS winners, and `was_work_delivered` (:390) requires a non-empty `claimed` ⇒ a read-only-ONLY delivery is never recognised as delivered. Both docstrings were corrected and the asymmetry is pinned; the recording behaviour, the `claimed ⊆ delivered` criterion and `was_work_delivered` semantics are UNCHANGED (narrow multi-kind/mission residual — the read-only row survives by design).

**The stale records.** `.agents/tester/PACKS.md`: the `sched_fire_watch_verdict_observation` row now records the merged-tree result (**RESULT: PASS, rc=0, PASS=14 FAIL=0** — LEG A GREEN, LEG B EXACTLY ONE line, the two carrier sites agree) with its red-by-design pre-revision history (`10d983cd3`: FAIL rc=1, PASS=13 FAIL=1, LEG B = 2 lines) kept visible. The prior lane's handoff gained one additive correction bullet carrying the accurate read-only statement.

**ROOT CAUSE (as the reviewer established it).** The arm path (`schedule_fire_watch.py`), the **job_id-scoped** settle lookup (`job_queue_service.py:377` → `get_watchers_for_job`, **no instance-tree filter**) and the PostgreSQL `add_watch` dialect were **NOT** the fault: the out-of-tree creator was always resolvable (the settle lookup finds it by `job_id` equality). The defect was in the **VERDICT** — the PP1 literal asserted a delivery it could not know about. This lane's blocker was one level down: v0.32.4's fix for that verdict introduced a rail that announced the gap at ENTRY, before the same carrier could close it.

**What the original lane's 23 pins missed.** `tests/unit/services/test_schedule_fire_watch.py` (23 nodes) has **zero** caplog / PP1 / log assertions — every pin is row-level or message-level. Pin D fired **ONE** carrier (completed) and asserted the `[JOB_EVENT]` reached the creator; it never fired the SECOND carrier (settled) and never asserted the **ABSENCE** of a false PP1 WARN. The live defect was a **LOG VERDICT** at the second carrier — invisible to a row/message pin. (The v0.32.4 lane's own `test_zero_watcher_verdict_truthfulness.py` DID add log assertions — but its pin (f) never reset the transport, so the second carrier failed again and the WARN was genuine; the pin could not catch this blocker. It is now fixed, and (j) is the pin that would have.)

## What is UNTESTED

- **No live-daemon run of the new build.** v0.32.10 is **STAGED, NOT PROMOTED**; the live daemon still runs **v0.32.5** and keeps the v0.32.4 rail (the false-PP1 path) until the Emperor's ceremony. The certification below ran on a REAL daemon built from the merged tree (mock LLM, dev/scratch PG, boot sweep pinned 0) — never on the live daemon.
- **The compensated-retry path is unit-pinned, not daemon-observed** — no daemon scenario produced a compensated enqueue; its proof is pins (f)/(j)/(k)/(l).
- **The observer twin is pinned through the extracted helper**, not through a full `_finalize_job` stack.
- **The read-only-ONLY delivery shape** (multi-kind / mission) is documented + source-pinned only; it is NOT exercised end-to-end.
- **The ledger-overflow sentinel** (`<ledger-overflow>`) was micro-checked at the helper level by the coder; it is NOT pinned at the rail level and is unreachable below 256 watchers/work.
- **The staged frozen binary was NOT booted** (no smoke) — the stage leg only.
- **The stamp re-pin (`744a7e86c`) was never exercised by a live daemon**; its coverage is the stage's own stamp-coverage validation plus the house stamp pins.
- **No stored experience was consulted.** The commission's single plan-open `explore()` (its one permitted knowledge read) **timed out at 300 s**; no retry was made, so both module briefs were built from source + the reviewer/tester verdict blocks alone.
- **The mid-lane `origin/latest` movement** (the disk-safety composition `fd4acbaf1`) was merged, not gated by this lane beyond re-running this lane's battery + the stamp/family gates.
- The `tests/e2e/` tree-wide collection abort (pre-existing) was not re-verified; only the 4-node PG leg was run.

## Known risks

- **ADJACENT, NOT FIXED (own commission):** the sibling `PP1 zero-claimed terminal fire` branch (`work_notifier.py:1300` at base; the line moved after this lane's edit) still calls a CAS loss a gap when a concurrent winner delivered — the same false-verdict class, narrower race. Deliberately untouched (the brief forbids the scope expansion).
- **TWIN-SITE residual (same class, deliberately NOT changed — the single-witness verdict was kept exactly as it is):** the observer-outbox twin emits its pinned PP1 when `notify_watchers` returned 0 **without** a verdict. If an **observer-fired** carrier's enqueue fails (compensated) and a LATER carrier delivers, the twin has already warned at the failing carrier; the notifier-side fix does not retract it. Narrow: it needs the failing carrier to be the observer's per-kind fan-out, not the `child_reports` "completed" carrier — the live shape (completed carrier fails → settled carrier delivers) is silent at BOTH sites.
- **WARN-count wording:** the rail's `undelivered_watchers=N` names the TOTAL outstanding set (the persisting earlier gap **plus** this carrier's own new failures) — never fewer than the persisting earlier gap — while the text says "were CLAIMED by an earlier carrier". Slight over-count in the mixed case; the pre-fix rail used the same counter, so this is not a regression.
- **Slot drift + a burned slot (disclosed):** the brief said the next free slot was v0.32.6, but v0.32.6/7/8 were already cut AND staged at plan-open (re-derived per `release-03`). v0.32.9 was taken and pushed — and then **refused at the stage leg** (below), so its slot is consumed; the staged release is **v0.32.10**. No tag was re-cut.
- **The inherited stage refusal (and the fix-forward):** `stage.sh live` refused **rc=78** on the scripts-family coverage guard — the stamp on `latest` (`PIPELINE_SCRIPTS_REV`/`PIPELINE_SCRIPTS_FLOOR_COMMIT` = `a21c6e2b0`, inherited from the disk-safety composition `fd4acbaf1`) did not contain `scripts/maintenance/disk_inflight_detector.py` and `run_disk_inflight_detector.sh`, which that lane declared into the shipped executor family ⇒ **`origin/latest` was unstageable for any release**. Fixed forward with the house single-writer bumper (`bash scripts/bump-pipeline-floor.sh fd4acbaf16ac59…` → one verified commit `744a7e86c`, both constants, fail-closed verification: sha shape, resolvable, ancestor of HEAD, whole-family coverage EMPTY). **The choice of pin sha is a release-lane decision** — if the disk-safety lane prefers another sha that contains the whole family, it is one command away and the pair travels together (D6-8). Anomaly reported (`3616cd4e`).
- **The sync merge pulled the disk-safety composition into this release** ⇒ v0.32.10 ships the widened executor family (`scripts/maintenance/disk_inflight_detector.py`, `disk_sweep_fence.sh`); the stage validated that the stamp covers every shipped family path.
- **`rollback_safe=true` was set EXPLICITLY** (`source=explicit=true`) — the migration delta v0.32.8 → v0.32.10 is EMPTY (0 files), so the =1 adjudication is legitimate; **disclose it at the ceremony** (`contains_contract_phase=true` is EXPECTED for this tree).
- **Pre-existing reds, unchanged:** `tests/job_queue/` 19F/2288P (full-suite run at `85a983350`; the red set is IDENTICAL to the pre-sync tip run and a strict SUBSET of base's 20F — base picked up the order-dependent `test_tier1_sibling_owned_row_skipped` flake). At the final sha the same suite was measured in three chunks (16F/2291P): the three `test_f1_killswitch_tz_matrix` nodes are order-dependent and PASS in a chunked context while being RED in every full-suite run (base and tip alike). `tests/test_api.py` 11F/36P — identical to base.
- **The lane fence `test_promote_shell_untouched_by_this_lane`** measures the lane's UNPUSHED range (`merge-base HEAD origin/latest..HEAD`): it goes red while the stamp re-pin is unpushed and green after the push — measured both ways (red pre-push, `1 passed` post-push).
- **The explore timeout** cost this lane its stored-experience input (see `## What is UNTESTED`).

## How to verify

Hermetic fence (per-variable scrub — `env -u POSTGRES_*` is a SILENT NO-OP; `mktemp` FAKE_HOME; boot sweep pinned). Measure at the sha you land; the worktree has no `.venv` of its own — use the canonical venv and assert `daemon.__file__` resolves under the tree under test.

```bash
cd /home/nea/ensemble-src-wt-sfw-rail        # or any worktree at v0.32.10
V=/home/nea/ensemble-src/.venv/bin/python
FENCE="env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_SELF_ENV=dev ENSEMBLE_AUTH_ENABLED=false ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 HOME=$(mktemp -d) PYTHONPATH=$PWD"
$FENCE $V -c "import daemon; print(daemon.__file__)"    # MUST resolve under the tree under test
$FENCE timeout 600 $V -m pytest tests/unit/services/test_zero_watcher_verdict_truthfulness.py -q            # 25 passed
$FENCE timeout 600 $V -m pytest tests/unit/services/test_log_noise_demotions.py tests/job_queue/test_report_delivery_bug_family_pins.py -q   # 34 passed
$FENCE timeout 600 $V -m pytest tests/unit/services/test_schedule_fire_watch.py -q                          # 23 passed
$FENCE PYTHON_BIN=$V timeout 400 bash tests/packs/sched_fire_watch_acceptance.sh                             # RESULT: PASS (23)
$FENCE PYTHON_BIN=$V timeout 500 bash tests/packs/sched_fire_watch_pg_acceptance.sh                          # RESULT: PASS (4, real PG: ensemble_dev_app@127.0.0.1:5432/ensemble_dev)
$FENCE PYTHON_BIN=$V timeout 600 bash tests/packs/sched_fire_watch_verdict_observation.sh                    # RESULT: PASS (PASS=14 FAIL=0) — THE OBSERVATION
$FENCE timeout 600 $V -m pytest tests/unit/services/test_schedule_fire_notify.py tests/test_scheduler_adapter.py tests/test_scheduler_instance_mode.py tests/unit/sources/test_scheduler_stamp_key.py tests/test_message_job_bridge.py -q   # 168 passed
$FENCE timeout 600 $V -m pytest tests/integration/test_scheduled_tasks_e2e.py -q -m "integration or not integration"   # 8 passed
$FENCE timeout 600 $V -m pytest tests/unit/test_scheduler_deferred_delivery_pin.py -q                          # 31 passed
$FENCE timeout 600 bash tests/test_pipeline_scripts_floor_stamp.sh                                           # PASS=48 FAIL=0
$FENCE timeout 600 bash tests/test_executor_family_payload.sh                                               # ALL PASS
$FENCE timeout 900 $V -m pytest tests/job_queue/ -q --tb=line -rf                                            # 19F/2288P == base (run under proc)
```

**Release identity / receipt (read-only).**
```bash
git ls-remote --tags origin refs/tags/v0.32.10 'refs/tags/v0.32.10^{}'   # BOTH the annotated object AND the peeled ref
python3 -c "import json;d=json.load(open('/home/nea/agents-ensemble/releases/v0.32.10/manifest.json'));print(d['version'],d['binary_version'],d['staged_at'],d['source_commit'],d['rollback_safe'])"
readlink -f /home/nea/agents-ensemble/current        # v0.32.5 — NO promote by this lane
```
**Tag → staged receipt (stdout-only; from the stage run):** `upgrade-stage[live]: staged release v0.32.10 at /home/nea/agents-ensemble/releases/v0.32.10 (rollback_safe=true source=explicit=true known_schema_gen=20261128_142000_add_processed_message_payload.sql contains_contract_phase=true) — NO flip performed (promote.sh owns current)` with `stamp coverage validated: PIPELINE_SCRIPTS_REV=fd4acbaf16ac59ed19e95f9adddd5628a61c4dc2 contains every shipped executor-family path` and `scripts pin advanced: T_old=14d07f8e9 T_new=6aaa2bb89bb0fb2fa707609d04065385dc2e6e1b`.

**Live re-verification recipe (read-only, NO live DB writes) — AFTER the ceremony.** The next hourly fire at `:07` must show **NO** `PP1 zero-watcher` line for its work id, and its second carrier must read `duplicate terminal carrier after delivery`. A genuinely unwatched work must still show **exactly one** PP1 line.
```bash
J=$(journalctl -u ensemble-main.service --since "-70 min" --no-pager | grep -oP "armed watch job=\K[0-9a-f]{8}" | tail -1)
journalctl -u ensemble-main.service --since "-70 min" --no-pager | grep "$J" | grep -E "PP1 zero-watcher|duplicate terminal carrier|JOB_EVENT"
```

## Bash-raises used

**none** — every foreground command stayed inside the default 600 s budget. The long runs ran as background `proc` processes, never as blocking bash calls: three `tests/job_queue/` sweeps (tip `1150141a1`, base `14d07f8e9`, tip `85a983350`; ~12 min each), the real-daemon certification pack (×3), both frontend builds and the stage build. The final-sha `tests/job_queue/` measurement was split into three chunks because the proc slot cap was exhausted by the already-exited runs.

## Complexity self-assessment

**medium** — assessed at plan-open, proceeded (no handover; no user/Ari override; no verdict softening). The code change is a single call-site relocation plus an entry/exit gap measurement inside an observability-only ledger (+117/−12 in one file); the test work is additive unit pins in an existing harness (+361/−15); the record work is two doc edits; there is no schema change, no new service wiring and **no delivery-semantics change**. Two modules with disjoint file sets merged clean (`--no-ff`, merge-order slots 1→2). The genuinely expensive parts were (a) the release leg, which surfaced an INHERITED unstageable-`latest` defect that cost a slot and forced a fix-forward re-pin (the one unplanned event of this lane), and (b) the real-PG / real-daemon gate battery — all of it mine, none of it coder complexity. The one prior-lane lesson that shaped the split: the fix and its pins must ship TOGETHER (one module), because a pin written against post-fix behaviour cannot be validated in isolation.
