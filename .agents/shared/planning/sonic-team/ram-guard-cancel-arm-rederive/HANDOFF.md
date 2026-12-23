# HANDOFF — ram-guard-cancel-arm-rederive (PHASE 1: branch-first, gate-before-merge)

Task slug: `ram-guard-cancel-arm-rederive` · Board: `wi-ce8a05ad` · Anomaly: `94205b1f`
Lane: sonic-developer · Requested by: the front door (Ari) under the Emperor's standing ruling
("broken instruments get fixed, not reported upward").

| fact | value |
|---|---|
| Feature branch | `fix/ram-guard-cancel-arm-rederive` |
| Base (origin/latest at branch time) | `2e45d516bdc88265c8db96a4d95e6b4f8572abf5` (v0.32.139) |
| Module A branch | `sonic/ram-guard-rederive-a` @ `7b1f4e90d7379dae2bd1e08025c51c0870ed1ac8` (merged as `ef851e908`) |
| Module B branch | `sonic/ram-guard-rederive-b` @ `26c65bd6b89f3d10ef417f828fb3466134d85fee` (merged as `ff2a2d1d8`) |
| Merge order | A (slot 1, foundational) → B (slot 2), both `git merge --no-ff` into the feature branch |
| Merged tree | 13 files, +3009 / −35 vs the base |
| Merged to origin/latest? | **NO** — the branch carries its own gate first (front-door correction 2026-12-23 ~09:5xZ) |
| Tag / stage / promote | **NONE** (Phase 2 only, after an explicit "GATE PASSED") |
| Task worktree | `/home/nea/ensemble-src-wt-ram-guard-cancel-arm-rederive` (OPEN, census rows intact) |

## Files touched across modules

Module A — `sonic/ram-guard-rederive-a` (ram_guard/ side: (e) + spawn-point cancel)
- `daemon/services/ram_guard/reasons.py`
- `daemon/services/ram_guard/errors.py`
- `daemon/services/ram_guard/spawn.py`
- `docs/runbooks/ram-guard-and-unit-bounds.md`
- `tests/unit/services/test_ram_guard_root_scan.py` (NEW)
- `tests/unit/services/test_ram_guard_platform_gate.py`
- `tests/unit/services/test_ram_guard_fake_cgroup_release.py` (NEW)
- `tests/unit/services/test_ram_guard_spawn_point_cancel.py` (NEW)
- `tests/unit/services/test_ram_guard_ladder.py`

Module B — `sonic/ram-guard-rederive-b` (tools/ side: (a) + (a1))
- `daemon/tools/bash.py`
- `daemon/tools/proc_tools.py`
- `tests/tools/test_bash_ram_guard.py`
- `tests/tools/test_bash_ram_guard_cancel_confirmation.py` (NEW)

The two file sets are DISJOINT (0 overlaps) — verified at integration (`git diff --stat 2e45d516b HEAD`).

## What changed

The RAM guard's CANCEL ARM — previously existing only on two side-branch commits — is re-derived onto
the current main line by CONTENT (never `git merge` / `git cherry-pick` of the source branch).

**(a) The cancel arm stops the UNIT before the client** (`daemon/tools/bash.py`, `except asyncio.CancelledError:`).
After `task.uncancel()` and BEFORE `_kill_process(proc, pgid=pgid)`: `_terminate_armed(_armed, force=True)`
then `_release_armed(_armed)`. ORDER MATTERS — stopping the unit while the client is alive avoids the
"not loaded" race; killing the client first lets the unit's cgroup persist and strands the reservation.
The stop CONFIRMATION is derived from the RELEASE ALONE (`_release_armed`'s return): the kill REQUEST
(`systemctl kill` ⇒ rc 0) must never stand in for a stop CONFIRMATION (`systemctl stop` ⇒ the cgroup is
empty ⇒ the payload is dead) — the old `or _stopped` shape is GONE (the reviewer's C-1; pinned by the
C-6 AST pin + two behavioural legs). The stop/release guards are `except BaseException` (CancelledError
derives from BaseException — it must never skip the release). On a confirmed stop the lane sets
`ram_unit_stopped=True` / `ram_stopped_unit=<unit>` so the T8 finally-shaped release sees the stop. The
cancellation is ALWAYS re-propagated (bare `raise`).

**(a1) The registry carries the armed handle** (`daemon/tools/bash.py`). `BashProcessEntry.armed:
Optional["ArmedExecution"] = None` (TYPE_CHECKING-only import — the runtime import never leaks), the
`register(...)` call passes `armed=_armed`, and `cleanup_instance` stops the unit THROUGH the enforcer
(`_terminate_armed(armed, force=True)`, guarded) BEFORE the existing pgid kill, then RELEASES it
(`_release_armed(armed)`, guarded) after the counted killpg and OUTSIDE the killpg try/except. Without
the release the paper does not come back on that path (the record survives to the 25-tick sweep). An
unarmed entry never reaches the enforcer.

**(e) The root-fs recursive-scan REFUSAL** (`daemon/services/ram_guard/`). `REASON_ROOT_FS_SCAN_REFUSED =
"root-fs-scan-refused"` joins `REASON_SET` (now 23) / `__all__` / `PRE_SPAWN_REFUSAL_REASONS`. The
detector (`command_is_root_fs_scan` — the ONE public name; no alias cluster) refuses a recursive scan
whose ROOT OPERAND is `/`: `rg` / `ag` / `find` / `du` traverse BY DEFAULT (the root operand alone is
the offence), `grep` needs `-r` / `-R` / `--recursive` / `-d` (its argv is walked letter by letter: `-er`
is `-e r`, `-drecurse` is recursion); `find`'s leading `-H`/`-L`/`-P` (no value) and `-D`/`-O` (value)
options are skipped; `du` has its own operand walker (`--time` is OPTIONAL-attached-only, `--time-style`
requires a value; `-B`/`-d`/`-t`/`-X` require values); operands normalise (`//`, `/./`, trailing slash →
`/`); interpreter scripts and command substitutions are recursed to `TRIPWIRE_MAX_DEPTH`; wrapper/env
assignments are skipped via the existing tripwire helpers, and the wrapper scan's CANDIDATE POSITIONS are
now CARRIED (a clustered attached flag — `nice -n5` — no longer hides the payload). The ROOT SET is `/`
ONLY (`/proc`, `/sys`, `/home/...` stay ALLOWED — the port_holder occupancy probe walks `/proc/*/fd`).
The refusal fires in `prepare_spawn` right AFTER the unit-spawn tripwire and BEFORE the admission (a
guard whose admit raises is never reached); operator ruling: REFUSE, never scope-down. The refusal is
NAMEABLE: the log names the reason + the tool + the scoped alternative, and `PreparedSpawn.refusal_hint`
carries the alternative into the agent-visible envelope (the `hint` kwarg rides the envelope's MESSAGE
tail — the 38-key envelope shape and its ORDER are untouched).

**The spawn-point cancel** (`daemon/services/ram_guard/spawn.py`, `arm_prepared`). A cancellation landing
INSIDE `enforcer.arm()` used to strand the unit the enforcer had already minted (CancelledError derives
from BaseException, so `arm_prepared`'s `except Exception` never saw it; the lane's cancel arm skips its
cleanup because `proc` was never bound; the lane's finally returned the ledger grant — paper back, payload
alive, unaccounted). `_abandon_arm` now builds a UNIT-ONLY handle from the unit NAME already in hand
(`prepared.unit`), stops it, releases it and returns the ledger grant — and the paper is returned ONLY on
a CONFIRMED stop (an unconfirmed stop HOLDS the paper and is logged at ERROR with the unit named). A
tracked-shaped preparation (no unit) takes the no-unit path.

**Preserved from latest (not duplicated)**: `terminate_armed(armed, *, force=True)` at
`daemon/services/ram_guard/spawn.py:1051` ("kill THROUGH the enforcer — never a raw signal") and its three
call sites (the timeout arms at `bash.py:2030`/`:2078`, the containment verdict's `_release_armed` at
`bash.py:2070`, the T8 finally release at `bash.py:2315`).

**Provenance / fidelity.** The ported files are byte-identical to the reviewed source content
(`origin/feature/ram-guard-cancel-unit-stop` @ `7b50b5f98`): all 9 Module-A files, `proc_tools.py`,
`tests/tools/test_bash_ram_guard.py` and `tests/tools/test_bash_ram_guard_cancel_confirmation.py` compare
`cmp`-identical; `daemon/tools/bash.py` is byte-identical to (latest's `bash.py` + the source branch's
patch applied with a +48-line offset), i.e. latest's newer `_ephemeral_post_call_reconcile_offloop` block
is PRESERVED and the reviewed hunks sit on top of it. The source branch's release-bump artifacts
(`CHANGELOG.md`, `daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`) are EXCLUDED.

## What is UNTESTED

- **No whole-tree / full-suite run** (deliberate: the fleet RAM budget — a 2 GiB baseline is what ate the
  fleet budget at 2026-12-23 03:21Z). Only the targeted sets below were run.
- **No LIVE systemd unit.** The cancel arm's real-unit path (a live transient unit stopped through
  `systemctl stop`) was NOT exercised: the ported legs use a fake-cgroup-dir double and the REAL
  `LinuxCgroupEnforcer` against a fake cgroup tree under `tmp_path`. The opt-in pack
  `test/packs/ram_guard_scope_real_test.sh` (the one leg that mints a transient unit on the SYSTEM bus)
  was NOT run — it runs once, in a quiet window, on the tester's schedule.
- **No live agent-command surface.** The root-scan refusal was exercised at the `prepare_spawn` seam only;
  no live `bash` call was actually refused.
- **No live `cleanup_instance` / `instance_lifecycle` / `job_feedback_observer` exercise.** Those three
  call sites (`daemon/services/instance_lifecycle.py:2940`, `daemon/services/job_feedback_observer.py:3553`
  and `:3581`) were READ and confirmed compatible (they pass only the instance id; the signature is
  unchanged) but were not run.
- **No live proc-lane refusal.** `proc_tools.py`'s `hint=` passthrough was unit-tested only.
- **Partial-merge configurations are UNTESTED.** The A↔B seam was proven green only in the MERGED tree.
  A branch cut with Module B alone would raise `TypeError: unexpected keyword argument 'hint'` on the
  refusal path; Module A alone is harmless (the cancel arm would simply be absent).
- **The staged-release / promote path** — nothing staged, no tag, no promote (Phase 2 only).
- **The foreign structural guards were run, not fixed** — see "Known risks" (3 of them are RED on the BASE
  as well; this branch changes nothing there).

## Known risks

1. **THREE FOREIGN GUARDS ARE RED ON THIS BRANCH — AND ON THE BASE.** Same failure set on the base tree
   (`2e45d516b`) with the identical command ⇒ pre-existing on `origin/latest` v0.32.139, NOT caused by
   this branch; identical set under `-n 8` ⇒ ORDER-INDEPENDENT (proven, not asserted):
   - `tests/unit/test_maintenance_no_idle_trigger.py::TestR2NoIdleStructuralAST::test_no_idle_references_in_the_four_br6_files`
     — the known v0.32.139 red (`daemon/manager.py` carries `idle_policy=IdlePolicy.UN_GATED`, introduced
     by another lane's `aa3679c43` on latest).
   - `tests/unit/services/test_rag_health_delivery.py::{test_ari_room_post_lands_in_the_system_room,
     test_ari_room_without_a_system_room_degrades, test_the_notify_kill_switch_gates_the_chat_leg_only}`
     — the known RAG-probe delivery-contract breaks (the refusal gate wants `RAG_HEALTH_ALLOW_PROD_ROOM=1`
     or capture mode).
   - `tests/unit/services/test_checkpoint_retention_lane_pins.py::TestUuid6OrderingDependency::test_the_uuid6_layout_puts_the_timestamp_in_the_high_bits`
     — a Python-3.13 `uuid.UUID.time` layout expectation; unrelated to the RAM guard.
   - The two `ERROR`s in `test_checkpoint_retention_lane_pins.py` (blob anti-join) are DB-dependent under
     the per-variable POSTGRES scrub — also identical on the base.
   A gate that expects these green is looking at another lane's debt; this branch must not carry it.
2. **SCOPE NOTE — the derivation ports MORE than the two named source commits.** The brief named
   `76ccd400c` + `b64478829`; the source branch head `7b50b5f98` carries EIGHT further commits refining the
   same three features (C-1/C-6 release-only confirmation, C-3 cleanup release side, C-4 `du` walker +
   nameable refusal, the `du --time` misclassification, the spawn-point cancel, the clustered wrapper flag,
   the typing, the approver's five notes). The FINAL state was ported so the lane's own reviewed precision
   fixes are not re-regressed. TWO of those refinements WIDEN the brief's literal wording and are separable
   if the gate wants them out: (a) **`du` joins the root-scan tool set** (the brief listed
   grep/rg/ag/find) — one frozenset + its tests; (b) the **spawn-point cancel** (`_abandon_arm`) — one
   function + its test file. Both were reviewer/approver-accepted on the source branch.
3. **The cross-module seam must land as ONE unit.** `daemon/tools/bash.py` and `daemon/tools/proc_tools.py`
   pass `hint=` to `build_refusal_envelope`; the kwarg is added by Module A (`errors.py`). A cherry-pick of
   either module alone breaks the refusal path (TypeError). This branch carries both.
4. **`register(..., armed=...)` is optional and only `bash.py` calls it** — a registry entry created by
   any other caller would carry `armed=None`, and `cleanup_instance` would NOT stop a unit for it. No such
   caller exists today (verified: the only `register` call is in `bash.py`).
5. **Two known limits of the spawn-point stop confirmation** (stated in the source branch's docstring, NOT
   fixed here): the D-Bus in-flight window (`StartTransientUnit` still in flight ⇒ the unit can start after
   the stop attempt) and `_stop_ok` counting rc=5 "not loaded" as a successful stop.
6. **The root-scan detector's contract is TEXTUAL** — it refuses a command that NAMES the root (`/`); a
   symlink to `/` is NOT resolved and NOT refused (runbook §K.3.d.1).
7. **RAM COST OF THE PROOF LEGS.** The 8-worker (`-n 8`) foreign-guard comparison peaked at 2.69 GiB of this
   exec unit's 3.86 GiB cap — the single heaviest leg of the lane. MemAvailable never fell below ~8.9 GB.
   Do not repeat the 8-worker pattern on a heavy file set.
8. **The killed-module hazard that caused the original incidents** (the RAM wall refusing every execution
   three times) is NOT touched by this branch: it stops a stranded UNIT on cancel, it does not change the
   RAM budget algebra. The refusal of a root-fs scan is NEW behaviour for the agent surface — it is a
   refusal, so an agent that legitimately needed `/`-rooted recursion now gets a typed refusal with a
   targeted-path alternative instead of an OOM.

## How to verify

Run from the worktree root (so `daemon` resolves to the tree under test). Python: the canonical venv
(`/home/nea/ensemble-src/.venv/bin/python`) — the worktree has no `.venv`. Fence prefix (PER-VARIABLE —
`env -u POSTGRES_*` is a SILENT NO-OP; never put a `#` inside a backslash-continued command; never a bare
`env`):

```
cd <worktree> && rm -rf daemon/services/ram_guard/__pycache__ && \
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
    -u DATABASE_URL -u DATABASE_URL_POSTGRES -u PG_TEST_USER -u PG_TEST_PASSWORD \
    PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONPATH="$PWD" \
    <the commands below>
```

1. Ported + leader-named test files (expected: 208 passed):
   `/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/test_ram_guard_root_scan.py tests/unit/services/test_ram_guard_ladder.py tests/unit/services/test_ram_guard_platform_gate.py tests/unit/services/test_ram_guard_fake_cgroup_release.py tests/unit/services/test_ram_guard_spawn_point_cancel.py tests/tools/test_bash_ram_guard_cancel_confirmation.py -q -p no:randomly --tb=short --timeout=120`
2. The real-ballooning bash file (expected: 93 passed) — MiB-scale injected ceilings only, ONE ballooning
   run at a time:
   `... -m pytest tests/tools/test_bash_ram_guard.py -q -p no:randomly --tb=short --timeout=150`
3. Registered packs (expected: RESULT: PASS each):
   `bash test/packs/ram_guard_kill_ordering_unit_test.sh` (fences in-script) ·
   `bash test/packs/ram_guard_fix_cycle_unit_test.sh` (fences NOT carried — run under the prefix) ·
   `bash test/packs/ram_guard_platform_gate_unit_test.sh` (fences NOT carried — run under the prefix)
4. Foreign structural guards (expected: 5 failed + 2 errors + 205 passed — IDENTICAL to the base tree;
   these are pre-existing on v0.32.139, see "Known risks" 1):
   `... -m pytest tests/unit/test_maintenance_no_idle_trigger.py tests/unit/services/test_rag_health_delivery.py tests/unit/test_maintenance_idle_starvation.py tests/unit/services/test_maintenance_fast_tick.py tests/unit/services/test_checkpoint_retention_lane_pins.py tests/job_queue/test_idle_gate_recency.py tests/unit/services/test_pok_librarian_unit.py -q -p no:randomly --tb=no --timeout=120`
   (and the same with `-n 8` — the failure set must be IDENTICAL, i.e. order-independent)

**THE THREE MUTANTS THAT MUST GO RED** (plant, run, restore EXACTLY — `git checkout -- <file>`; sha256
before/after must match; the unmutated tree is the POSITIVE CONTROL and must be GREEN):

| # | mutation | file / site | expected RED | observed on the merged tree |
|---|---|---|---|---|
| 1 | remove the unit-stop in the CancelledError handler | `daemon/tools/bash.py` — the `_terminate_armed(_armed, force=True)` inside `except asyncio.CancelledError:` (line ~2345) | the cancel tests | **4 RED / 93 passed** — `TestSixExitPaths::test_the_cancellation_arm_requests_the_release`, `TestTheCancelPathStopsTheUnit::test_cancel_stops_the_unit_and_the_existing_leg_releases`, `TestTheCancelArmsPaperDisposition::test_leg_1_a_withheld_stop_confirmation_holds_the_paper`, `…::test_leg_2_a_confirmed_stop_returns_the_paper_in_the_same_call` |
| 2 | drop `armed` from the registry entry | `daemon/tools/bash.py` — `BashProcessEntry(pid=pid, pgid=pgid, armed=armed)` → `BashProcessEntry(pid=pid, pgid=pgid)` | the cleanup-releases-handle test | **1 RED / 1 passed (control green) / 91 deselected** — `TestCleanupInstanceStopsTheUnit::test_the_ram_tier_terminates_the_armed_unit_before_kill_group` |
| 3 | disable the root-scan refusal | `daemon/services/ram_guard/spawn.py` — `if _root_scan:` → `if False and _root_scan:` | the root-scan test | **2 RED / 119 passed** — `TestTheRefusalIsWiredIntoPrepareSpawn::test_a_root_scan_is_refused_before_the_admission`, `TestTheDuOperandWalker::test_the_refusal_is_nameable_and_carries_the_scoped_alternative` |

Positive control: the unmutated merged tree is GREEN on every leg above (208 + 93 + 12 + 181 + 27 passed).

**RAM COST (measured; each leg's peak = the exec unit's `memory.peak`, read in the SAME shell call as the
run; MemAvailable before/after from `/proc/meminfo`)**:

| leg | peak | MemAvailable before → after |
|---|---|---|
| ported unit files (208 passed, 7.93 s) | 298 MiB | 9 045 884 kB → 9 141 588 kB |
| `tests/tools/test_bash_ram_guard.py` (93 passed, 21.34 s) | 351 MiB | 9 068 820 kB → 8 977 720 kB |
| the three packs (12 + 181 + 27 passed) | 260 MiB | 8 991 516 kB → 8 983 252 kB |
| foreign guards, serial (205 passed, 5 failed, 2 errors) | 1026 MiB | 9 050 372 kB → 9 435 016 kB |
| foreign guards, `-n 8` (order-dependence proof) | 2749 MiB | 9 304 128 kB → 9 860 024 kB |
| base-tree foreign-guard baseline (same command, `2e45d516b`) | 1070 MiB | 9 329 760 kB → 9 165 948 kB |

(No 2 GiB baseline and no whole-tree run was performed — the house's budget rule for this commission.)

## Bash-raises used

none — every command ran inside the default limit (the heaviest single command was the 7-file foreign-guard
serial run at 141 s and the `-n 8` proof at 57 s).

## Complexity self-assessment

**medium** — the verdict assessed at plan-open (§2.5) and UNCHANGED at integration; no handover was raised
and no override was sought. The reasons from the plan: two modules with DISJOINT file sets (0 overlaps);
the source content is pre-reviewed and mutation-proven on its own branch; every in-scope per-file diff was
verified to apply cleanly onto the base by `git apply --check` (latest had not touched `spawn.py`,
`errors.py`, `reasons.py`, `proc_tools.py` or the ram-guard tests since merge-base `502e7eac6`; `bash.py`
moved +51/−3 in non-overlapping regions); the integration risk is confined to one cross-module kwarg seam
(`hint=`), which was proven green only after the merge and is disclosed above. It did NOT reach
high/extremely-high: no new design, no architectural change, no migration, no daemon/live surface, and every
behaviour was pinned by mutation-sensitive tests.
