# HANDOFF-v2 — disk-urgent6-repair-head-guard (URGENT #6-REPAIR)

**Commission:** "URGENT #6-REPAIR: close the one fail-open in the disk fix" (sonic-leader, 2026-12-26). Standard path.
**Lane:** sonic-developer. **Integration branch:** `sonic/disk6-repair-head-guard` (task tree `/home/nea/ensemble-src-wt-disk6-repair`).
**Base:** `450d12577c54ea0edcb8b9dabaa3276ec793389e` (= origin/latest at commission; re-checked by `git fetch origin latest` + `git ls-remote origin refs/heads/latest` immediately before the push: TRUNK UNMOVED — no trunk merge was needed).
**Integration tip before this HANDOFF commit:** `f04e979138d1330915f736b6f21df262efd771dd`; this commit is the tip. Pushed with the explicit refspec `sonic/disk6-repair-head-guard:latest`.
**No tag, no stage, no promote** (fenced).
**Prior commission (read-only input):** `.agents/shared/planning/sonic-team/disk-urgent6-watchdog-timer/HANDOFF.md` (lane 26578784, terminal REVIEW: FAIL — none of its instances were revived or messaged).
**Defect re-verified on the base BEFORE any edit:** all three sites exactly as the leader described (`skill_lineage_head.py` :437/:447/:475 → None; `skill_head_guard.py` :234-242 swallow + :247-258 OK before :260-274 STALE; `actuation.py` :804-805 `is not None and`).

## Files touched across modules

**M1 — disk6-m1-head-guard** (coder `5705a951`, branch `sonic/disk6-m1-head-guard` @ `b09237148`, merged `--no-ff` as `f20ed3544`)
- `daemon/services/skill_lineage_head.py` (+79/−19)
- `daemon/services/disk_watchdog/skill_head_guard.py` (+35/−7)
- `tests/unit/services/test_skill_lineage_head.py` (+63/−3)
- `tests/unit/services/test_skill_stale_injection_guard.py` (+47/−0)
- `tests/unit/services/disk_watchdog/test_skill_head_guard.py` (+194/−0)

**M2 — disk6-m2-actuation** (coder `39217c00`, branch `sonic/disk6-m2-actuation` @ `d1d763c1f`, merged `--no-ff` as `78967895b`)
- `daemon/services/disk_watchdog/actuation.py` (+27/−0)
- `tests/unit/services/disk_watchdog/test_guard_fail_closed.py` (+65/−0)

**Docs — disk6-docs-receipt-pack** (coder `e688acea`, branch `sonic/disk6-docs` @ `ae614c1b7`, merged `--no-ff` as `f04e97913`)
- `.agents/tester/RESULTS/sonic-urgent6-disk-reverify-results.md` (NEW, +220: a 14-line provenance header + the tester lane's 206-line body VERBATIM — body sha256 `f28c8805310c685faf90133f52da78b1afd65d0652317e5a63bf03543eb6a0ed` == the original in the verify tree)
- NOT landed: `test/packs/sonic_disk6_m7_verification.sh`, `.agents/tester/PACKS.md` — pack DROPPED (§What changed 9).

**Union:** 8 files, +730/−29 over 450d12577 (7 code/test files + the receipt). Fenced files touched: NONE (`agents/.prompt-artifacts.sha256`, `agents/**`, `daemon/tools/**`, `.agents/tester/PACKS.md`, `scripts/upgrade/**`, `scripts/maintenance/retire_stage_trees.sh`, `scripts/maintenance/worktree_retire.py`, `daemon/services/context_messages.py` — all untouched). The previous tester's verify tree `/home/nea/ensemble-src-wt-sonic-verify-disk6` is untouched — its status is byte-identical to the brief's listing.

## What changed

1. **The head lookup no longer lies.** `resolve_head_for_name` raises a closed, importable `HeadResolutionError(RuntimeError)` (`.reason` ∈ {`no_repository`, `no_cross_scope_lister`, `read_failed`}; class + constants in `__all__`) instead of swallowing into `None`; it returns `None` ONLY when the lookup RAN and found zero candidates. Three-site classification (decided — all three are FAILED lookups, never "no head"): (a) `skill_repo is None` → `no_repository`; (b) no `list_by_name_all_scopes` → `no_cross_scope_lister`; (c) any read exception (lister / bank getter raised, non-iterable rows) → `read_failed`, raised `from` the cause (a `HeadResolutionError` is re-raised unwrapped). The bank side stays OPTIONAL (a missing bank repo / getter is NOT a failure). Docstrings + the module header's HARD FENCES updated (the RESOLVER raises; the GUARD `check_injected_skill_staleness` still never raises).
2. **The injection staleness marker path keeps its observable.** `check_injected_skill_staleness` still NEVER raises and still returns `stale=False` on failure; the typed error lands in the EXISTING `except Exception` → `reason="guard_failure"` (its `pragma: no cover` removed — now LIVE and covered). `reason="no_head"` now means ONLY a genuine zero-candidate lookup — a failed lookup is no longer misreported as "no head". The 4 pre-existing failure tests in `test_skill_stale_injection_guard.py` are byte-unchanged and green.
3. **The dispatch-time guard fails closed on a failed read and no longer shadows STALE with OK.** `check_skill_head`: the `except Exception: head = None` swallow is REMOVED; a failed head lookup (the typed error OR any exception) → `SKILL_HEAD_UNKNOWN` carrying the loadable fields and a reason naming `HeadResolutionError(<code>)` / the exception; THEN `loadable_version is None → STALE_SKILL_HEAD`; THEN `head is None → OK` (reached ONLY when the lookup ran with zero candidates AND the loadable body has a parseable version — its reason text says exactly that). The public entry point still never raises.
4. **The dispatch seam refuses an unreadable verdict object.** `actuation.py` step 1.5: a verdict object whose `.verdict` is MISSING or `None` → `DispatchResult(dispatched=False, refused_reason="refused: SKILL_HEAD_UNKNOWN — skill-head guard returned an object with no usable verdict (type <T>)", detail={"skill_head_guard": {"verdict": "SKILL_HEAD_UNKNOWN", "skill_name": …}})` — the same shape as the existing None-object refusal; nothing burned, no anchor. The `!= "OK"` block is byte-unchanged.
5. **Pins shipped.**
   - The three guard outcomes on fixtures — **fresh head → OK**: `test_main` (loadable 1.12.0 == head 1.12.0) and `test_genuine_no_head_ok_carries_loadable_version` (pin 4b, below). **Stale head → STALE_SKILL_HEAD + refusal**: `test_before` (verdict) and `test_actuator_hook_no_spend` (dispatch refused, 0 burns, 0 anchors). **Failed lookup → SKILL_HEAD_UNKNOWN + refusal**: `test_raising_lister_repo_unknown_carries_loadable_version` (RaisingListerRepo: the loadable resolution WORKS, `list_by_name_all_scopes` RAISES; `loadable_version == "1.3.0"` carried), `test_no_lister_repo_unknown` (lister ABSENT), `test_raising_lister_unparseable_body_unknown`, and `test_dispatch_seam_pin_raising_lister` (the REAL guard through `Actuator._run_skill_head_guard` via `skill_repo_provider` → dispatch REFUSED with SKILL_HEAD_UNKNOWN, 0 burns, 0 anchors).
   - **Pin 4(b) — the genuine "no head" → OK case, STATED:** the lookup RAN and returned ZERO rows across all scopes, the bank had NO template, and the loadable gen0 body (lineage `evolved`) HAS a parseable version (1.2.0) — nothing newer exists to compare against → OK. **The leader's reading is CONFIRMED.** Discriminators: the same repo with the lister RAISING → UNKNOWN; the same zero-candidate repo with an UNPARSEABLE loadable body → `STALE_SKILL_HEAD` (`test_zero_candidate_unparseable_body_is_stale`, the shadowing pin).
   - Actuation seam: `test_verdict_object_without_verdict_attr_refuses_at_dispatch`, `test_verdict_object_with_none_verdict_refuses_at_dispatch`, `test_checker_returning_a_bare_object_refuses_at_dispatch` (through the real `_run_skill_head_guard`).
   - Lineage side: `test_resolve_head_for_name_without_the_lister_raises_typed_error` (REWRITES `test_resolve_head_for_name_degrades_gracefully`, which pinned the DEFECT — it asserted `result is None` for a repo without the lister), `…_no_repository_raises`, `…_raising_lister_raises_read_failed`, `…_raising_bank_getter_raises_read_failed`, `test_no_candidates_means_no_head`; injection guard: `test_a_raising_lister_repo_degrades_to_guard_failure`, `test_a_repo_without_the_lister_degrades_to_guard_failure`, `test_a_none_skill_repo_degrades_to_guard_failure_not_no_head`, `test_a_zero_candidate_repo_reports_no_head`. `test_resolve_head_importable` green and untouched.
6. **Mutations — all RED at the FINAL integrated bytes.** Re-run by the developer in a partial scratch copy of the integration tree (real `daemon/` + `tests/`, symlinks for the rest; `daemon.__file__` printed the SCRATCH path); each file restored from the integration tree and sha256-compared to its pre-mutation value:
   - **MU-1 reintroduce the module swallow** (the strict function wrapped in catch-`HeadResolutionError` → warning + `return None`): `test_skill_lineage_head.py` + `test_skill_stale_injection_guard.py` + `test_skill_head_guard.py` → **11 failed / 63 passed** (ids: the 4 typed-error tests, the 3 guard_failure pins, `test_raising_lister_repo_unknown_carries_loadable_version`, `test_no_lister_repo_unknown`, `test_raising_lister_unparseable_body_unknown`, `test_dispatch_seam_pin_raising_lister`). `skill_lineage_head.py` sha256 `36c0bd83b19c80477822e05ecebf81fb6bc3d4d28a2c0d1b0ceee21036cc3ebd` before == after restore.
   - **MU-2 reintroduce the branch shadowing** (the `if head is None → OK` block literally moved AHEAD of the `if loadable_version is None → STALE` block): `test_skill_head_guard.py` → **1 failed / 18 passed** (`test_zero_candidate_unparseable_body_is_stale`). `skill_head_guard.py` sha256 `dadb17416c32fa9de567e486b25615b34c0ec68dd0156b17c1e2ee4acd9c0662` before == after.
   - **MU-3 remove the `.verdict` check** (`if _gv is None:` → `if False and _gv is None:`): `test_guard_fail_closed.py` → **3 failed / 14 passed** (the three seam pins). `actuation.py` sha256 `d66ed32860bec4974de9f1fce11cdef29adf159eca4b0caf86418f86692d1961` before == after.
   - The coders' own runs agree (M1: the same 11 + 1 ids RED; M2: 3 ids RED, restore hash MATCH). M1's "before" hashes were taken on pre-final bytes — which is why the developer re-ran all three at the final bytes; the developer's run is the evidence of record.
7. **Gate numbers at the integrated tip** (`78967895b`; identical test bytes at `f04e97913`): the 12-path disk-watchdog scope **863 passed / 0 failed in 82.68 s** (= 854 + the 9 new in-scope pins; the two zzz probes never existed in this tree); the two lineage-side files + `test_guard_fail_closed.py` **72 passed** (34 + 21 + 17); the retire surfaces (`tests/unit/test_retire_stage_trees.py` + `tests/unit/test_worktree_retire.py` + `tests/unit/scripts/maintenance/test_stage_tree_retention.py`, 212 collected) **210 passed / 1 failed / 1 skipped in 273.5 s** — the ONE red is the PRE-EXISTING live-inventory canary `tests/unit/test_retire_stage_trees.py::test_real_inventory_partition_canary` (`assert 'rollback-target' == 'staged-release'` on `/home/nea/ensemble-src-wt-stage-v032145 role=rollback-target`), first observed RED at base `897467dcf8b138acd004c0e2489e4facf3efe69d` by the previous lane, RED at `450d12577` and here; this lane touches no retire script. **Net-new reds: 0.**
8. **The dry-pass receipt is committed as evidence** (leader ITEM 6): `.agents/tester/RESULTS/sonic-urgent6-disk-reverify-results.md` — the previous tester lane's record (TEST: PASS @ 450d12577; LEG-D RETIRE={.139,.141} / DRAINABLE=2 / KEEP 5 + LEG-E) under a provenance header stating the authorship (lane 26578784, its verify tree, uncommitted there) and that that lane's REVIEW verdict was FAIL. The dead-lane results file and the two `test_zzz_sonic_*` probes were NOT copied and NOT deleted.
9. **Pack decision (ITEM 7): DROPPED, not carried.** The docs module read the script (352 L), brought it in, re-measured P1 (**863 passed / 0 failed in 80.50 s** at the integration tip; `daemon.__file__` inside the tree), applied the tester's PACKS.md block, and ran the pack in the background: **10 PASS / 2 FAIL, exit 1 (~2.3 min)** — P5 (counter-mutation) did NOT go RED and P7 (cleanliness) failed. P5's mutant disables only the `None` verdict-OBJECT check (`if _guard_verdict is None:`); the repair's `.verdict` guard now BACKSTOPS that case (the mutant's `None` flows into `getattr(None, "verdict", None)` → the NEW `if _gv is None:` refusal), so `test_guard_fail_closed.py` stays 17 passed and the mutant is no longer load-bearing — a pack whose counter-mutation cannot go red fails its own doctrine. **The leader's premise ("its P5 covers the seam under repair") is corrected:** P5 covers the None-object seam, NOT the `.verdict`-attribute seam. Refreshing P5 (mutate BOTH seams so the three new pins go RED) is tester-owned logic beyond the four carry steps → DROP per the leader's rule; the script was deleted and PACKS.md reverted (diff 0 lines). P7's failure was an ordering artefact (PACKS.md modified-but-uncommitted at run time), not the blocker. To make the pack carriable: a tester-lane P5 refresh, run with the row committed first.

## What is UNTESTED

- NO live daemon / live DB leg for anything — hermetic SQLite only; the code takes effect only with the next release.
- The real job-queue dispatch path BEYOND a guard refusal (unchanged by this lane).
- `context_messages._stale_skill_marker` is exercised only through the EXISTING guard-failure seam test (`test_a_guard_failure_does_not_block_message_assembly`), not with the typed error specifically (the wrapper's `except Exception` is the same path).
- A verdict object whose `.verdict` PROPERTY raises on access (non-`AttributeError`) — pre-existing, not covered; `getattr` would propagate it out of `dispatch_reclaim_lane` (a crash BEFORE dispatch, not a silent proceed). Out of this lane's scope.
- No concurrency / race coverage (none claimed).
- The dropped pack's P2–P4 legs passed in its run, but the pack is NOT in the repo — after this lane the disk fix has NO registered in-tree integration gate (Known risks).
- The receipt's own untested list is inherited unchanged (live apply path, full-repo sweep).

## Known risks

- **CONTRACT CHANGE on `resolve_head_for_name`:** it now RAISES `HeadResolutionError` when the lookup cannot run or fails. In-repo consumers are exactly two and both handled; any EXTERNAL caller (plugin / extension) that relied on "never raises" would now see the exception.
- **REASON-CODE CHANGE in `check_injected_skill_staleness`:** a failed lookup now reports `guard_failure` instead of `no_head`; `stale` is unchanged (False) in every scenario. Nothing in-repo keys on `reason == "no_head"` for a failed lookup.
- **BEHAVIOUR CHANGE (intended, stricter):** an UNPARSEABLE loadable body with ZERO head candidates was OK (the `head is None → OK` branch shadowed the STALE check) and is now `STALE_SKILL_HEAD` → the dispatch REFUSES. The repo template carries `version: 1.12.0`, so the normal path is unaffected.
- **BEHAVIOUR CHANGE (intended, stricter):** a `skill_head_checker` returning an object without a usable `.verdict` now refuses; extensions must return a verdict-bearing object or `None`.
- **Deliberately unchanged residual:** a bank repo that lacks `get_by_name_any_agent` is silently skipped (the bank template is OPTIONAL) — it cannot then contribute a head candidate. Pre-existing; "nothing wider" held; flagged for the leader.
- **The pack is NOT carried** — the leader's CARRY lean is NOT fulfilled (reason: §What changed 9). The disk fix has no registered in-tree gate until a tester-lane P5 refresh.
- Cosmetic: three alias names per reason constant (`NO_REPOSITORY` / `REASON_NO_REPOSITORY` / `HEAD_RESOLUTION_NO_REPOSITORY`, …) — closed and harmless.
- The retire canary red is PRE-EXISTING (live inventory; the release state advanced past v0.32.145) and not this lane's.
- The previous handoff's retire count "246 passed" was a wider tester scope whose paths are not recorded; this lane's 212-collected scope (3 named files) carries the same single red with the same assertion.
- The M1 coder's mutation "before" sha256s were taken on pre-final bytes; the developer's re-run at the final bytes is the evidence of record.
- The previous tester's verify tree remains uncommitted and untouched (its PACKS.md edit, script, probes and dead-lane results stay there; it is not a close-candidate of this lane).

## How to verify

On any clean checkout at this tip (every leg: per-variable POSTGRES_*/DATABASE_URL scrub — the `env -u POSTGRES_*` glob form is a SILENT NO-OP; `ENSEMBLE_SELF_ENV=dev`; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`; `ENSEMBLE_RAM_GUARD=0`; `PYTHONDONTWRITEBYTECODE=1`; `PYTHONPATH="$PWD"` + the shared venv's absolute python; SERIAL; `-p no:cacheprovider`; `--basetemp` outside the tree):

```bash
# 0. import identity (must print THIS tree, not the main checkout)
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -c "import daemon; print(daemon.__file__)"
# 1. the 12-path disk-watchdog scope — EXPECT 863 passed, 0 failed (~83 s)
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/disk_watchdog/ tests/unit/services/test_disk_watchdog_liveness_metric.py tests/unit/services/test_system_schedules_registry.py tests/unit/services/test_system_locked_settings_unit.py tests/unit/routers/test_schedules_system_row.py tests/unit/routers/test_sources_system_owned_guard.py tests/unit/services/test_gc_system_row_exemption.py tests/unit/services/test_retention_never_touches_system_row.py tests/unit/services/test_schedule_row_class_unit.py tests/unit/services/test_schedule_run_now_service.py tests/unit/test_disk_executor_family_declaration.py tests/unit/test_executor_family_declarations.py -q -p no:cacheprovider --basetemp "$(mktemp -d)/bt"
# 2. the lineage-side files + the seam pins — EXPECT 72 passed
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/test_skill_lineage_head.py tests/unit/services/test_skill_stale_injection_guard.py tests/unit/services/disk_watchdog/test_guard_fail_closed.py -q -p no:cacheprovider --basetemp "$(mktemp -d)/bt"
# 3. the retire surfaces — EXPECT 210 passed, 1 failed (the pre-existing canary), 1 skipped (~275 s)
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_retire_stage_trees.py tests/unit/test_worktree_retire.py tests/unit/scripts/maintenance/test_stage_tree_retention.py -q -p no:cacheprovider --basetemp "$(mktemp -d)/bt"
# 4. the three guard outcomes, by name (tests/unit/services/disk_watchdog/test_skill_head_guard.py)
#    fresh head -> OK ................. ::test_main, ::test_genuine_no_head_ok_carries_loadable_version
#    stale head -> STALE + refusal ..... ::test_before, ::test_actuator_hook_no_spend
#    failed lookup -> UNKNOWN + refusal  ::test_raising_lister_repo_unknown_carries_loadable_version, ::test_no_lister_repo_unknown, ::test_dispatch_seam_pin_raising_lister
# 5. the mutations (in a SCRATCH COPY, never the tree):
#    MU-1 wrap resolve_head_for_name in catch-HeadResolutionError -> return None  => 11 failed across the three lineage/guard files
#    MU-2 move the `if head is None:` OK block ahead of the `if loadable_version is None:` STALE block => test_zero_candidate_unparseable_body_is_stale fails
#    MU-3 `if _gv is None:` -> `if False and _gv is None:`  => the three *_refuses_at_dispatch pins fail
# 6. the receipt's provenance
tail -n +15 .agents/tester/RESULTS/sonic-urgent6-disk-reverify-results.md | sha256sum   # => f28c8805310c685faf90133f52da78b1afd65d0652317e5a63bf03543eb6a0ed
# 7. the pushed tip: git ls-remote origin refs/heads/latest  => this commit's sha (or a descendant)
```

## Bash-raises used

none — no command exceeded the 600 s default. The longest were the retire-surface leg (273.5 s) and the 12-path scope (82.7 s), both run in background procs inside the rule; the docs module's pack run (~2.3 min) was also backgrounded.

## Complexity self-assessment

**MEDIUM** — assessed after the ONE explore + the plan, BEFORE any dispatch (the fixed order). No handover was raised; no override was needed. Not LOW because: a shared resolver's contract changed for a SECOND consumer (the advisory injection-marker path, whose `stale` behaviour had to be preserved while its reason semantics were corrected), the dispatch seam's behaviour changed in the stricter direction, and the proof burden was three mutations with byte-exact restores plus a pack decision that turned on reading a 352-line tester script against the repaired bytes. Not HIGH because: every edit was surgical and fully specified, every change runs fail-closed, both consumers are hermetically pinned, and the module partitions were disjoint (zero merge conflicts).
