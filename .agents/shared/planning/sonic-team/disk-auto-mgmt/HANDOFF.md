# HANDOFF — AUTOMATIC DISK MANAGEMENT (commission `disk-auto-mgmt`)

Release **v0.32.26** (annotated tag `8e4fad3d2…` -> peeled `49411714d`), pushed to `origin latest`
(fast-forward from `5a4fc688b`) and to the tag ref. **STAGED, NOT PROMOTED** — the flip is the
Emperor's. Base moved mid-lane (`780d467e6` -> `5a4fc688b`, the cross-tree-ari-room lane, 51 files);
zero file overlap with any module, measured file-by-file.

## Files touched across modules

Union of every module's file list (per-module grouping preserved). 39 files, +10,844 / -25.

- **M1 — daemon head-resolution + stale-injection guard**
  `daemon/services/skill_lineage_head.py` (NEW, 603) · `daemon/repositories/skill/repository.py` (+43) ·
  `daemon/services/context_messages.py` (+53) · `tests/unit/services/test_skill_lineage_head.py` (NEW, 358) ·
  `tests/unit/services/test_skill_stale_injection_guard.py` (NEW, 474)
- **M2 — skill revision v1.3.0**
  `agents/ari/skills-template/resource-threshold-response.md` (+237/-6) · `agents/ari/skill-set.yaml` ·
  `tests/fixtures/resource_threshold_response/v1.2.2.md` (NEW, 135) · `tests/unit/test_resource_threshold_response_revision.py` (NEW, 370)
- **M3 — velocity detector**
  `scripts/maintenance/disk_inflight_detector.py` (+453/-4) · `scripts/maintenance/disk_velocity.py` (NEW, 919) ·
  `tests/unit/test_disk_velocity.py` (NEW, 986) · `tests/unit/test_disk_inflight_detector.py` (+17)
- **M4 — reclaim-eligibility core + ownership vocabulary**
  `scripts/maintenance/disk_reclaim_eligibility.py` (NEW, 1,957) · `tests/unit/test_disk_reclaim_eligibility.py` (NEW, 1,265) ·
  `tests/unit/test_disk_reclaim_regressions.py` (NEW, 725)
- **M5 — per-class budget table + ownership gate**
  `scripts/maintenance/disk_class_budget.py` (NEW, 763) · `tests/unit/test_disk_class_budget.py` (NEW, 325)
- **M6 — stage-tree retire path + leak fix + owning-lane handoff**
  `scripts/maintenance/retire_stage_trees.sh` (NEW, 248, mode 100755) · `scripts/maintenance/promote_outcome.py` (NEW, 188) ·
  `tests/unit/test_retire_stage_trees.py` (NEW, 273) · `tests/unit/test_promote_outcome_terminal_event.py` (NEW, 53) ·
  `tests/unit/test_instance_read_shakedown_defects.py` (+50/-2) · `docs/runbooks/disk-stage-tree-retire.md` (NEW, 119) ·
  `.agents/shared/planning/sonic-team/disk-auto-mgmt/owning-lane-handoff.md` (NEW, 33)
- **M7 — release plumbing**
  `scripts/upgrade/executor_family.sh` (+6) · `daemon/tools/upgrade_journal.py` (+5) · `tests/unit/test_packs_row_citations.py` (+11/-1) ·
  `.agents/tester/PACKS.md` (+19) · `tests/unit/test_disk_executor_family_declaration.py` (NEW, 127)
- **M8 — wrapper blob re-pin**
  `scripts/maintenance/run_disk_inflight_detector.sh` (+2/-2) · `tests/unit/test_run_disk_inflight_detector_wrapper.py` (+2/-2)
- **M9 — release notes**: `CHANGELOG.md` (+17)
- **release choreography**: `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` (bump 0.32.25 -> 0.32.26) ·
  `scripts/upgrade/lib.sh`, `daemon/tools/upgrade_tools.py` (floor pair re-pin, single-writer)

## What changed

**The Part-1 trap is closed in code, and the fix cannot be silent again.** The body an auto-loaded
lane actually received was generation 0 (v1.1.0, 4,457 B) while the lineage head was generation 3
(v1.2.2, 15,603 B) in another project scope: `skill_clone_service` resolved generation 0 by
construction and refreshed it from the bank template, so an evolved head could never reach the
auto-load block. `skill_lineage_head.py` resolves the head by **MAX VERSION across all scopes plus
the bank template** — not max generation, so the inversion case (a newer revision seeded into gen 0)
is handled — and the auto-load seam renders a visible `[STALE SKILL VERSION]` marker with an ERROR
log and a counter. The guard never raises and never blocks message assembly (0 DB reads per message
in steady state).

**Three integration decisions I made as the integrator, and why:**

1. **One specification, one truth.** Two modules left to author one spec disagreed on EVERY value —
   the budget table (7/7 budgets + all class keys) and the velocity trigger (window, floor, rate,
   horizon). The code is truth; the policy mirrors it; two drift tripwires compare the class-key set,
   the byte-budget mapping and the velocity constants, and RED on drift. Recorded in POK as
   `integration-01-one-spec-one-truth`.
2. **Budgets live in the code, the retire RULE lives in the policy, the retire MECHANICS in the
   script.** `disk_class_budget.py` owns the enforced bytes; the policy body states the same table
   for the operator; `retire_stage_trees.sh` is the executable form. Neither duplicates the other's
   numbers, so the detector and the executor cannot disagree.
3. **The Emperor's 2026-12-05 class rulings are standing policy in both places** (see the table below).

**The class table as it now stands** (verified row-by-row on the merged tree):

| class | measured (B) | budget (B) | guard / unblock |
|---|---|---|---|
| `journald-vacuum-keep-1GiB` | 4,664,066,048 | 1,073,741,824 | none — standing authorization granted |
| `orphaned-run-dir-scratch` | 10,737,418,240 | 0 | none — needs Emperor + lane owner |
| `shakedown-fleet-tmp` | 1,761,275,904 | 1,073,741,824 | 48h floor **OVERRIDDEN**; authorized |
| `superseded-release-stage-trees` | 17,792,544,033 | 2,688,968,489 (= the keep set) | **D4-protect ABSOLUTE + unpushed**; **released from G3** |
| `pytest-scratch-residue` | 704,530,663 | 536,870,912 | live-commission + evidence protect |
| `user-caches` | 4,607,347,866 | 0 | **never fenced — the fence decides** |
| `tmp-test-clones` | 24,588,687,769 | 2,147,483,648 | registration fence; 9 with Tier-1/Tier-2 hits |
| `leak-detection` | UNMEASURED | 0 | n/a |
| `xdg-state-share` | 1,728,574,879 | 0 | may hold state — **not** folded into user-caches |
| `ephemeral-dir` | UNMEASURED | 0 | **reserved** for commission 5f863964; no budget/rule invented |

Budgets come from growth rate, not one-time yield (~1.07 GiB/promote for stage trees; ~0.4 GiB/h for
the leak class; journald recurring).

**The janitor rule is encoded and load-bearing:** THE OWNER'S LIFECYCLE IS THE TAP. The ownership gate
is independent, and the budget path **fails closed** without it — proven: no ownership evidence ->
`selected=[]`; `LIVE_LANE` -> refused; `UNKNOWN` -> refused; `NOT_APPLICABLE` -> cleared.

**The velocity trigger** (a level trigger is blind to a burst that starts and finishes between
samples): free-bytes sampling from the SAME `statvfs` call (`DiskUsagePct` is a **float subclass**, so
every existing comparison and JSON encoding is unchanged — one sampler), a low..high **rate band**
over a 6 h window with a 4-sample floor and a 2-adjacent-interval floor, and a projected
time-to-threshold **band**. The `in_flight == []` conjunct is preserved. Rate 6.95 GiB/h = half the
13.9 GiB/h reference peak, because a trigger pinned AT the peak would not have fired on the event it
was derived from.

**The retire path is self-retiring.** Keep-set by ROLE (current v0.32.25 + rollback v0.32.23,
auto-detected); two ABSOLUTE non-overridable refusals (D4-protect: content exists nowhere else;
unpushed commits: per-tree `origin/latest..HEAD`); four-axis per-tree verdicts (clean/dirty,
pushed/unpushed, held/unheld, D4); dirty refused by default; `--ceremony-closed` demoted to a legacy
no-op (the **held** check is the real hazard, re-run immediately before removal); one non-interactive
whole-class pass driven by the promote-success event. `git worktree remove` only — never `rm -rf`,
never `--force`, never `prune`.

## What is UNTESTED

- **M1's guard was never exercised against a live daemon.** It ran only against fake managers and
  duck-typed repos. The real `InstanceManager` wiring (`_skill_repo`, `_skill_bank_repo`,
  `_skill_clone_service`) and the `GET /messages` read path never rendered a marker against a real DB.
  The BEFORE (LOUD) state is **reasoned** from verified DB facts, not measured live; the AFTER
  (SILENT) state is unit-level only. **Today the live state is the LOUD one** — the bank still holds
  v1.1.0 until this release is promoted, so the guard will fire on the first auto-load build after
  the promote and then go silent as the seed lands.
- **M1's per-turn cost is reasoned, not benchmarked**: the auto-load block is built on first turn and
  on REPLACE invalidation, not per message; `list_by_name_all_scopes` is a full scan of a small,
  unindexed table (no migration added).
- **M3's velocity trigger never ran against a real host disk** — the sampler is patched in every test.
  The DB fence's post-connect `current_database()` mismatch branch has no unit pin (unchanged by this
  lane). Event-channel idempotence is tested against a synthetic boundary, not a real multi-run sequence.
- **M3's production envelope path**: the wrapper extracts ONE file, so `disk_velocity.py` is resolved
  by search and degrades to `module_unavailable` with a warning if absent. It is declared in all three
  family sites so it ships, but the resolution was not exercised on an installed release.
- **M4's core never touched the live trees.** Every fixture is synthetic (the nine pytest-basetemp-tap
  worktrees no longer exist). The `/proc` collector was exercised only against this host's own `/proc`;
  the `partial`->UNKNOWN path is proven by injected evidence, not by a live root-owned probe. On a live
  host the process leg is usually UNKNOWN, not DEAD — 224 of 283 `/proc/*/cwd` links are unreadable to
  `nea`, so the core refuses rather than clears (correct direction, but a reclaim lane needs the
  root-side read-only probe to ever reach DEAD).
- **M5's tripwire compares the class-key set and the byte-budget mapping (both binding, 10/10). Its
  measured-size leg is INERT** — the policy's "Measured size" cells are composite strings that parse to
  None, so measured sizes are not machine-compared, by construction on both sides. Stated by M2, not
  fixed: changing it means changing the pinned table format.
- **M6's `--apply` never ran against the real trees** (the NO-host-cleanup fence). All 15 stage trees
  were verified standing after every run. D4 fires only in the synthetic fixture because every real
  tree's HEAD is covered by a tag (`d4=elsewhere` on all 15).
- **The `.ephemeral/` reservation is a name and a guard only** — no budget and no janitor rule, by
  design, because that commission owns them.
- **No end-to-end promote of this release.** The guard's silent state, the seeded bank and the
  installed-copy behaviour are all unverified until the ceremony promotes v0.32.26.

## Known risks

- **THE TOKEN COST IS REAL AND IT IS THE COMMISSION'S.** The ari auto-load skill measures **8,482
  o200k tokens**, injected into EVERY ari turn. It grew 5,638 -> 5,984 -> 6,648 -> 8,482 across this
  commission, every step mandated (the v1.2.2 superset alone is 3,830). `ARI_SKILL_TOKEN_CAP` was
  raised 1,200 -> 8,600 **deliberately**, in three measured steps, and the body was never shrunk to
  fit. The cap is now 1.39% above the body, so it is coupled to every future revision.
- **A cross-lane hazard (anomaly `12bb4990`)**: the same two test files — `test_prompt_approval_service.py`
  and `test_prompt_version_resolution.py` — sit **uncommitted in FIVE stage trees plus the canonical
  checkout**. The change removes a hardcoded `"ensemble_dev"` password literal. Consequences: ~6.7 GiB
  of superseded stage trees cannot be retired while dirty; the edit exists in six places with no
  authoritative copy; a `git checkout --` anywhere silently discards a security fix. No disk-auto-mgmt
  module touches either file.
- **The host drifted DURING this commission**: `v0.32.15` measured `dirty=0` at ~12:00Z and `dirty=2`
  by ~12:40Z. The retire path therefore treats the inventory as a live-truth canary rather than a
  frozen fixture — which means its canary test can red on host drift by design.
- **The 29-red baseline is pre-existing and base-attributable** — fence 21 (worktree-scoped basetemp;
  83/83 with `ENSEMBLE_PYTEST_SCRATCH_ROOT`), `TestF12StatusForwardSeam` 4 (a mock missing
  `list_child_ids_for_parents`; `instance_lifecycle.py` is byte-identical base->tip), the
  context-messages line ceiling 1 (its own docstring: the breach pre-dates P5; M1 grew it 3,269->3,322
  without changing a red that was already red), idle-starvation 1, `TestPromptComposition` 2.
- **A flaky test we introduced and fixed**: M3's `free_bytes` made
  `test_identical_json_modulo_transport_with_pinned_now` intermittent (base 4/4 pass; tip 4-fail/1-pass;
  key = `free_bytes`). Fixed by patching the sampler so both transports see identical bytes, keeping
  the field IN the comparison. 6/6 passing.
- **The retire rule's keep-set wording is deliberately WIDER than the enforced budget keep set**
  (current + rollback + staged vs current + rollback); reconciliation is stated in the body, and M6's
  mechanics must not tighten or widen it silently.
- **A ceremony-lane race remains possible**: the retire path can now retire a superseded stage tree by
  rule while the ceremony lane may also close stage trees. The `held` check (re-run immediately before
  removal) is the mitigation; it is not a lock.
- **`ownership_applies=False` is caller-supplied.** A caller that wrongly declares a lane-owned class
  inapplicable clears the ownership gate for it; the live-lane veto still refuses a LIVE claim, and
  rule 2 (NOT_APPLICABLE) outranks rule 3 (UNKNOWN) by design.

## How to verify

Run on the MERGED tree (`49411714d` or later). Use a scratch root — the 21 fence reds are a
worktree-basetemp artefact, not a regression.

```bash
cd <worktree-at-49411714d>
export ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"

# the commission's suites + the four release gates (expect 510 passed, 1 skipped)
/home/nea/ensemble-src/.venv/bin/python -m pytest -q -p no:cacheprovider \
  --basetemp "$ENSEMBLE_PYTEST_SCRATCH_ROOT/base" \
  tests/unit/services/test_skill_lineage_head.py \
  tests/unit/services/test_skill_stale_injection_guard.py \
  tests/unit/test_resource_threshold_response_revision.py \
  tests/unit/test_disk_velocity.py \
  tests/unit/test_disk_reclaim_eligibility.py \
  tests/unit/test_disk_reclaim_regressions.py \
  tests/unit/test_disk_class_budget.py \
  tests/unit/test_retire_stage_trees.py \
  tests/unit/test_promote_outcome_terminal_event.py \
  tests/unit/test_disk_inflight_detector.py \
  tests/unit/test_run_disk_inflight_detector_wrapper.py \
  tests/unit/test_executor_family_declarations.py \
  tests/unit/test_disk_executor_family_declaration.py \
  tests/unit/test_executor_family_retention_elements.py \
  tests/unit/test_packs_row_citations.py

# the strict scripts/maintenance/ census (expect 122 passed, 0 failed)
bash tests/test_executor_family_payload.sh

# the drift tripwires MUST RUN (not skip) on the merged tree
/home/nea/ensemble-src/.venv/bin/python -m pytest -q -rs -p no:cacheprovider \
  tests/unit/test_disk_class_budget.py tests/unit/test_resource_threshold_response_revision.py

# the flake is dead: 6/6, not 4/5
for i in 1 2 3 4 5 6; do /home/nea/ensemble-src/.venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/unit/test_disk_inflight_detector.py::test_identical_json_modulo_transport_with_pinned_now; done

# the leak is closed: count must be UNCHANGED across a full run
ls -d /tmp/shakedown-fleet-* 2>/dev/null | wc -l   # before
/home/nea/ensemble-src/.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_instance_read_shakedown_defects.py
ls -d /tmp/shakedown-fleet-* 2>/dev/null | wc -l   # after — must equal "before"

# the retire path against the real class, DRY-RUN (removes nothing)
bash scripts/maintenance/retire_stage_trees.sh

# the pin-honesty gate (the wrapper executes the blob the release ships)
/home/nea/ensemble-src/.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_run_disk_inflight_detector_wrapper.py

# the guard's loudness marker and counter
grep -R "[STALE SKILL VERSION]" daemon/ tests/
grep -R "skill_injection_stale_version_served_total" daemon/
```

Push receipts: `git ls-remote origin refs/heads/latest refs/tags/v0.32.26 'refs/tags/v0.32.26^{}'`
must show latest at `49411714d`, the annotated object, AND the peeled ref.

## Bash-raises used

**none.** No command exceeded the 600 s default. The full-suite probe and the stage build both ran
under `proc` (background) rather than as a raised blocking call. The probe was **killed** at ~90 min
projected: a rigorous full-suite verdict needs a BASE run to diff against, and the base's `fleet_db`
fixture leaks a directory per test — buying that comparison would have grown the very leak this
commission closes. It was replaced by a 32-file targeted sweep over every consumer of the modules the
commission touched (1,177 tests).

## Complexity self-assessment

**medium** — assessed before dispatch and unchanged at landing.

Why medium and not high: every module fit one sonic-coder one-shot turn; the file partition was
disjoint (39 files, zero overlaps, nine clean merges, zero conflicts); and the four architectural
decisions were pre-resolved by the integrator before any coder was dispatched (the head-resolution
rule, the loudness mechanism, the budget/retire truth split, the class-key vocabulary). The dominant
cost was **volume**, which is what the parallel split absorbs.

What the verdict does NOT hide: the base moved mid-lane and forced a re-derivation of the release slot
at the cut; the Emperor's class rulings arrived mid-flight and forced three re-merges; two cross-module
seams and one self-inflicted flaky test were found by running one module's artifact against another's
rather than by trusting a report. Each was resolved by pre-deciding which side is truth, not by
escalating. No handover was raised.

---

# RE-DISPATCH #1 — v0.32.27 (both blockers fixed)

Release **v0.32.27** (annotated `018d2fd8b` -> peeled `0f0438d8a`), pushed to `origin latest`
(fast-forward from `772d1e8cb`) and to the tag ref. **STAGED, NOT PROMOTED.** v0.32.26
(`8e4fad3d2` -> `49411714d`) was never re-cut or moved.

## What the review found, and what fixed it

**BLOCKER 1 — the retire path could delete the STAGED, unpromoted release.** It recognised
only `current-release` and `rollback-target`, and had no successor-promoted test, so a clean,
pushed, unheld staged tree classified RETIRE. The live proof was this commission's own
`wt-stage-v0.32.26`. The keep-set is now THREE roles — `staged-release` added, established by a
repeatable `--staged` flag and/or auto-detected from `releases/state.json` — and every
retirement requires POSITIVE PROOF that a later release was promoted (a successful-promote
journal event naming a newer version). Absence is a named refusal.

**BLOCKER 2 — the destructive executor failed OPEN on the axis that protects live lanes.** It
never consulted the ownership census and treated an unreadable `/proc/<pid>/cwd` as UNHELD
while 233 of 259 links are unreadable to `nea`. It now gates on the census using the vocabulary
IMPORTED from the core, treats an unreadable cwd as UNKNOWN-HELD, refuses on a partial census,
is itself fail-closed if the vocabulary import fails, and re-computes the full decision
immediately before each removal.

**MAJOR 1** — the v0.32.26 release notes asserted a safety interlock the code did not have
(`--apply` requires `--ceremony-closed` — that flag is a legacy no-op), carried stale token
figures, said seven classes where the policy has ten, and mis-described the leak fixture's
"before". Corrected in place; a v0.32.27 section records the correction.
**MAJOR 2** — the executability dimension (`executable-now` / `needs-one-time-step` /
`not-executable`) added to code and policy, with ranking encoded and a tripwire leg. journald's
row now carries its ONE-TIME EXECUTION STEP — `SystemMaxUse=1G` in `/etc/systemd/journald.conf`
plus a journald restart — instead of presenting authorization as execution.
**MAJOR 3** — the live-inventory canary asserts the PARTITION BY ROLE, never a count.
**MINORS** — the ownership gate's class short-circuit fixed (a supplied verdict governs, even
for classes with no lane-ownership concept); a D4 leg added to the core (pure — reachability is
an input); the stale SHIP NOTE corrected; the floor pair re-bumped to the integration-tip merge
sha `239dce4ff` in one commit.

## The acceptance proof (dry-run, nothing removed)

```
current=v0.32.25 rollback=v0.32.23 staged=v0.32.26 staged-source=journal apply=False candidates=16 keep=3 refuse=13 retire=0
KEEP   /home/nea/ensemble-src-wt-stage-v0.32.26 role=staged-release tag=v0.32.26 ... reasons=staged-release
REFUSE /home/nea/ensemble-src-wt-stage-v0.32.17 ... ownership=OWNED_BY_LIVE_LANE reasons=...,ownership=OWNED_BY_LIVE_LANE(live_lane_owns_candidate:kv_census:wt.claim.live)
REFUSE /home/nea/ensemble-src-wt-stage-v0.32.17 ... ownership=OWNERSHIP_UNKNOWN reasons=...,ownership=OWNERSHIP_UNKNOWN(lane_ownership_unknown)
```

## What is UNTESTED (added by this re-dispatch)

- `--apply` was never run against the real repo (forbidden); apply is exercised only on
  synthetic fixtures with disposable trees.
- The promote-success event chain (`promote_outcome.py` -> the retire pass) end-to-end on the
  host — the caller wiring lives outside the module's files.
- The D4 leg against a real git repository: the core is pure by design and takes reachability
  as an INPUT, so it is exercised synthetically.
- The retire path's census source is a FILE seam (`--census` / `$ENSEMBLE_WT_CENSUS`), not a
  direct daemon-KV read; the runbook documents the ceremony lane's `wt.claim.*` row as the
  authority a caller must read to pass `--staged`.
- The seam-probes pack is now HERMETIC (it no longer inherits the host's partial `/proc`
  census or the host's real release journal); its fixture was exercised only on this host/uid.

## Known risks (added by this re-dispatch)

- **NOTHING CLASSIFIES RETIRE ON THIS HOST TODAY (`retire=0`)** — the `/proc` census is partial
  (233 of 259 links unreadable to `nea`) and there is no ownership-census source, so every
  non-keep tree refuses. That is the fail-closed intent, not a regression. The operational
  unblock is the root-side read-only probe or a census source.
- **`decide_reclaim_eligibility`'s D4 leg defaults to `None` => UNKNOWN => REFUSED**, so a caller
  that omits it now gets a refusal where it previously got `RECLAIMABLE`. Deliberate: a fail-open
  default would let a future predicate edit silently drop the protection. No in-repo caller is
  affected today.
- **`executability` defaults to `not-executable`** on `BudgetEntry`; a future entry that forgets
  the field silently lands there (validation refuses unknown values, not omission).
- **A registered worktree whose directory was deleted** crashes the whole pass at `git status` —
  a pre-existing shape, fail-closed (nothing removed, non-zero exit) but it would redden the
  dry-run canary on such host state.
- **Journal rotation** could retire old promote events; fail-closed (trees become unretirable
  until the next promote), and rotation preserves the newest events so the newest promotion
  always proves.
- The policy's class ORDER pins the machine's current `sort_by_executability` order; a table
  reorder in the code needs a re-sync.
