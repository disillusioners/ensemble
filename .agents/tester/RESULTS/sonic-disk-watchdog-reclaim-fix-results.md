# sonic tester RESULTS — commission `disk-watchdog-reclaim-fix` (v0.32.146, stage-only)

**VERDICT: TEST: FAIL** — the merged BEHAVIOUR is correct on every named clause of the
surface; the FAIL is an EVIDENCE gap: one of T3's five named credit-split clauses
(`bytes_archived` ALONE → 0) has NO acceptance node anywhere in the tree, so the
mutant the brief requires (M3) does not redden. The brief's standard is explicit —
"a green leg that cannot distinguish broken from working is not a pass".

| field | value |
|---|---|
| base | `f3a8cb931` (= origin/latest at dispatch, v0.32.145 tip) |
| tip (code) | `1f8d2a39c` |
| tip (doc) | `dac9308ba` — the measured tree |
| diff range | `f3a8cb931..dac9308ba` (23 files, +1090/−78) |
| tester worktrees | `/tmp/sonic-tester-dwr-i706OU/wt-{tip,base,mut,mut3}` (all detached, all removed) |
| stage tree | `/home/nea/ensemble-src-wt-stage-v032146-dwr` — READ ONLY (HANDOFF read; never ran tests, never wrote) |
| venv | `/home/nea/ensemble-src/.venv/bin/python` (Python 3.13.15, pytest 9.0.2, pytest-timeout present) — reused, not rebuilt |

## Fences applied (every command)

`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` + `ENSEMBLE_RAM_GUARD=0` on EVERY command;
`env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT`
(per-VARIABLE — `env -u POSTGRES_*` is a silent no-op) plus `ENSEMBLE_SELF_ENV=dev`,
`PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH="$PWD"`; import guard proved
`daemon.__file__` = the worktree under test; pytest `--basetemp` OUT OF REPO (a mktemp
dir), `-p no:cacheprovider`; `timeout`-wrapped legs; per-leg `timeout 300`/`240`/`120`;
no daemon touched, no live path, no `/tmp/_MEI*`, no `/home/nea/reclaim-archive`,
no `/home/nea/agents-ensemble`.

## T4 — base-vs-tip delta (INDEPENDENTLY re-measured, same scope as the HANDOFF)

| leg | counts | failure-set digest |
|---|---|---|
| BASE `f3a8cb931` | **17 failed / 807 passed** (157.11 s) | `bbafe39711e6644d10001b16ae8974e12e4beb5475a84a85b8c707c165cff1af` |
| TIP `dac9308ba` | **16 failed / 821 passed** (158.45 s) | `dfc08b7d0c621eed8e55d66846e0e04ee4541d51d5fa81faccba3789a3546676` |

Digest form = **FAILED-prefixed, sorted node ids, newline-joined, no trailing newline**;
this is the form that reproduces BOTH of the developer's published digests exactly, so the
failure SETS are byte-identical to the developer's, not merely the counts.
COMMON **16**, FIXED **1** (`tests/unit/test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity`),
**NET-NEW 0**. The 16 inherited reds are documented quarantine families: 14
`tests/test_api.py` stale-expectation / AsyncMock-rot ids + the 2 `test_terminal_write_census` ids
(QUARANTINE.md rows 18/45/57/115/118/129/196). Out-of-repo `--basetemp` was used on BOTH
legs (Known risk 8 reproduced as described: with the default in-repo scratch root the fence
suite shows 21 ENVIRONMENTAL failures at base AND tip).

## Sensitivity (mutants planted in a SCRATCH detached worktree, reverted after each)

| mutant | mutation | targeted node | result |
|---|---|---|---|
| M1 | `owner_tap.py::_entry_record` → `if size_exact and size < floor_bytes:` | `test_owner_tap_floor.py::test_budget_exhausted_below_floor_does_not_qualify` | **RED** — `assert [{'size_bytes': 200, 'size_exact': False}] == []` (the truncated 200 B walk qualified under a 1000 B floor) |
| M2 | `fences.py::FENCE_TEXT` → restore the retired `- Archive-first: … archived to /home/nea/reclaim-archive …` line | `test_reclaim_same_fs_retired.py::test_fence_text_has_no_same_fs_archive_instruction` | **RED** — `FENCE_TEXT still carries a same-filesystem archive instruction` |
| M3 | `lane_state.py::_credit_from_values` → archived-only branch returns `int(archived)` | (no shipped node covers this clause) | **SURVIVES — the shipped scoped suite is BLIND to it** (see below) |
| M4 | `lane_state.py::_credit_from_values` → `bytes_reclaimed` ignores the archived subtraction | `test_lane_state.py::test_parse_reclaimed_minus_archived_credited` | **RED** — `assert (1000, ['archive']) == (600, ['archive'])` |
| M5a | `test_disk_sweep_fence.py` → the 2026-12-10 strip step removed (the inherited-red repair undone) | `test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity` | **RED** — `assert 25089 == 23563` (exactly the base-leg value) |
| M5b | `test_disk_sweep_fence.py` → the 2026-12-25 strip step removed | `test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity` | **RED** — `assert 24386 == 23563` |
| M5c | `disk_class_tmp_unattended.py` → `shutil.move` restored into the archive branch | `test_reclaim_same_fs_retired.py::test_class_script_has_no_same_fs_move_into_archive` | **RED** — `'shutil.move' is contained here` |

M2 side-effect, measured: the k4a containment pin
(`test_k4a_behavioral_pins.py`, incl. `test_commission_ends_with_bare_kind_token`) stays
**GREEN** under M2 (9 passed) — it guards the protected-path RETENTION, not the absence of
the archive instruction. The two pins are orthogonal; only the new acceptance pin reddens.

## THE FAILING ITEM (named)

**M3 survives.** The commission's T3 surface names FIVE credit-split clauses. The shipped
`tests/unit/services/disk_watchdog/test_lane_state.py` pins FOUR of them. The FIFTH —
`bytes_archived` ALONE must credit 0 — is exercised by **NO test anywhere in the tree**
(`grep -rn "bytes_archived" tests/` → 3 hits, all in combination with `bytes_reclaimed` or
`bytes_deleted`; `_credit_from_values` is referenced by no test at all).

* Behaviourally LIVE: `parse_reclaimed_bytes('{"metrics": {"bytes_archived": 500}}')` → `(0, [])`
  at the tip, `(500, [])` under M3. A lane that only MOVED files would be credited 500 bytes
  and clear the no-op threshold — the exact failure mode this commission exists to remove.
* Blindness MEASURED: the ENTIRE scoped suite run with M3 applied returns **16 failed /
  821 passed** with the failure-set digest `f1e57d28612fc8a715f97c2edab1c6c9dfee2e139e2cb80a986e08af82ca3cf8`
  (BARE-ID form) — byte-identical to the pristine tip's. The suite cannot see it.
* The shipped PRODUCT CODE is CORRECT on all five clauses (direct call at the tip):
  `bytes_deleted` wins → 1234; `reclaimed − archived` → 600; floor at 0 → 0;
  **archived-only → 0**; legacy-only → 42. The defect is in the delivered ACCEPTANCE PIN,
  not in the behaviour.

FIX for the coders (not applied — the tester never edits code): add one node to
`tests/unit/services/disk_watchdog/test_lane_state.py` asserting
`parse_reclaimed_bytes(json.dumps({"metrics": {"bytes_archived": 500}})) == (0, [])`
(and the bare-regex tier). The registered pack now carries that clause as its OWN node.

## Positive controls (all GREEN)

* a budget-exhausted walk that measured ≥ the floor still returns the entry with
  `size_exact=False` — `test_budget_exhausted_above_floor_qualifies_with_inexact` GREEN
  (it stayed GREEN under M1 — the negative went red alone).
* the FENCE_TEXT containment pin passes — `test_k4a_behavioral_pins.py` 9 passed, plus
  `test_fence_text_still_names_protected_path` (the protected path is still named).
* the restored 2026-12-10 ADDED block is byte-identical to base — computed at BASE and TIP:
  `sha256 6b14bbc33458499790bb427a9a2f9f78b994c24f505871fd0283ebca2b6406e8` at base lines
  269-279 and at tip lines 269-279, `cmp` exit 0 (1525 B each).

## Behavioural check (mktemp sandbox, FAKE HOME, never a live-shaped path)

`scripts/maintenance/disk_class_tmp_unattended.py` HAS a safe dry-run (the default; removal
happens only under `--apply`). Run against a synthetic candidate tree under
`mktemp -d` with `HOME=<sandbox>/fakehome` and `--root <sandbox>/candidates`:

* dry-run → exit 0, 1 candidate enumerated, **no mention of `/home/nea/reclaim-archive`** in
  stdout, stderr or the evidence dir; no removals (all 5 candidate files survived).
* `--apply --confirm-tmp-sweep --allow-non-tmp-root --archive-dir <sandbox>/fake-archive` →
  **named refusal on stderr** ("refused: --archive-dir is RETIRED (a same-filesystem move frees
  ZERO bytes …)"), **exit 2** (`EXIT_USAGE_REFUSED`), **zero removals**, the archive dir was
  **never created** — the refusal precedes any actuation.
* `grep -rn "Archive-first\|archived to\|archived into"` over `fences.py`,
  `resource-threshold-response.md`, `lane-disk-sweep.md` → **no matches**.

## Pack registered (gate-verifiable = registered)

`test/packs/sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh`
(sha256 `d7c9c80ebafc388dd0d74e81da784676e2f13114d61920c60b671aed808a97ab`) — ONE row added
to `.agents/tester/PACKS.md` (block `sonic-dwr-reclaim-mutation-20261226`), tag `sonic`,
mutation namespace `P1-M1`…`P1-M6` (the bare `M1-M4` labels collided across phases once).
Measured at tip: **`RESULT: PASS`** — LEG 1 = 118 shipped acceptance nodes GREEN; LEG 3 (the
pack-owned archived-only node) GREEN unmutated; all SIX mutants DISCRIMINATE. The pack closes
the M3 gap in the gate; the shipped suite alone does not.

## NOT-VERIFIABLES (named)

1. The live skill re-seed (needs a daemon boot — out of this lane).
2. End-to-end reclaim-lane behaviour on the real volume (no reclaim was executed).
3. The (c) credit split at the settle call site (parser-level only; the service call site is
   not exercised) — and, for the archived-only clause, not even at the parser level by the
   shipped suite.
4. The owner-tap interruption path end-to-end (unit-pinned only).
5. The stage build and the promote (operator ceremony).
6. `daemon/services/disk_watchdog/deleted_open.py` — deliberately untouched; no leg exercises it.
7. The known integration seams the HANDOFF lists (13a/13b/13c): no cross-artifact parity pin
   exists between the two skill bodies and `FENCE_TEXT`, and none between the lane skill's
   metrics grammar and the classifier's credit rule.
