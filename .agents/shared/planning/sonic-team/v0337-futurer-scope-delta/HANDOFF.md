# HANDOFF — v0.33.7 futurer-sweep delta pass (the F1/F6 fold + the room-b census re-stamp)

**Branch:** `feature/v0.33.7-futurer-scope` — tip `3be7065342cf490b58d515c0bb1ddf4ebce885e3`
**Base:** `5078968882e7194702d89fde6a661a259f1e5225` (origin/latest, v0.33.5)
**Tree:** `/home/nea/ensemble-src-wt-v0337`
**Scope:** a DELTA PASS on a reviewed, green cut — two new pins (A9, A10), one source change
(the tick names the census reason), and the room-b pack's census surfaces re-stamped.
NOT pushed, NOT tagged, NOT staged, NOT promoted. CHANGELOG.md and the version files are UNTOUCHED
(the release lane owns them).

## Files touched across modules

**Module `delta-tests-census`** (branch `v0337-delta-tests`, commit `2723f0224`, merged as `c7f97efd4`):
- `tests/unit/services/futurer_sweep/test_subjects.py` — +36 (node **A9** + its `_ProbeRaisingBoard` stand-in)
- `tests/unit/services/futurer_sweep/test_sweep_tick.py` — +24 (node **A10**)
- `test/packs/ari_room_rebuild_b_delivery_tools_unit_test.sh` — 3 +/3 − (the census surfaces, below)
- `.agents/tester/PACKS.md` — 1 +/1 − (the room-b row's count pins only)

**Module `delta-tick-detail`** (branch `v0337-delta-src`, commit `62b910961`, merged as `3be706534`):
- `daemon/services/futurer_sweep/sweep.py` — +36/−0 (add-only; no existing line changed)

**Union vs base:** 6 files, +668/−24 (includes the prior lane's `subjects.py` +66/−1).

## What changed

1. **A9 pins the probe's RAISE branch** (review F1). `BoardItemSource._probe_scope_capability`
   catches a failed probe and returns a typed error, but that branch was correct-by-reading only.
   A9 drives a board stand-in that raises ONLY on the `status=None` probe call and pins the
   contract: `read.unreadable is True`, `read.complete is False`, `read.eligible is None`, and the
   error NAMES the probe (`"probe" in read.error.lower()`).
2. **A10 pins that the tick NAMES the census reason** (review F6). The disposition
   (`DISPOSITION_UNREADABLE(joins_or_overflow)`) names the CLASS of unknown; the per-source reason
   (`board list capped at 200`, `board scope holds no rows of any status`, a failed probe) lived
   only on `SourceRead.error` inside `selection.census` and was UNREACHABLE by an operator. A10
   drives a capped board page (201 open items) and pins that the tick's `detail` carries
   `"board list capped at 200"`.
3. **The source change** (`sweep.py`): a new `_census_reasons(census)` helper collects the
   per-source `read.error` strings (deduped, order-preserving, whitespace-collapsed, bounded to
   `MAX_CENSUS_REASONS = 3` × `MAX_CENSUS_REASON_CHARS = 120`) and a short `"; reasons=..."` clause
   is appended to the `detail` on BOTH paths — `NO_SUBJECTS` and `DISPATCH_SCHEDULED`. The
   disposition stays VERBATIM in the detail, the bare `"no subjects selected"` stays reserved for
   `disposition is None`, and the `"consult=<status>"` prefix is untouched. A capped board page now
   reads: `no subjects selected; disposition=DISPOSITION_UNREADABLE(joins_or_overflow); reasons=board list capped at 200`.
   The write scope (`write_project_id`), the status values, the field names, the board read binding
   and the probe are UNCHANGED.
4. **The room-b pack's census surfaces re-stamped** (D3, widened by the house rule
   `packs-01-node-census-restamp-rule` + `pack-01-census-pin-breaks-on-node-add`):
   `EXPECTED_NODES` 168 → **174**; the header prose `Total: 168 nodes (…contributes 168 of its 169…)`
   → `Total: 174 nodes (…contributes 19 of its 20…)` (the old parenthetical was stale prose that
   contradicted the row — that file holds 20 nodes, 19 collected after the `-k` deselect); and the
   PACKS.md room-b row `(168 nodes collected)` → `(174 nodes collected)` and `(168 of 169 — …)` →
   `(19 of 20 — …)`. The row's DATED receipt (`168 passed, 1 deselected, 166.02 s`, run 2026-12-27
   at `feature/ari-room-m5-pack-integration`) is a historical measurement record and was
   deliberately NOT rewritten. The empress pack carries NO count-pinning surface (no
   `--collect-only`, no `EXPECTED_*` constant) — its `PASSED -eq 0` guard is a floor, not a census.

## What is UNTESTED

- **The `DISPATCH_SCHEDULED` path's `reasons=` clause with a NON-EMPTY value.** With today's single
  live source (the board), an unreadable census always routes to `NO_SUBJECTS`, so the dispatch
  path's clause is currently exercised only in its EMPTY form. The mixed-source case (one
  unreadable + one good source) is UNPINNED — that is review finding **F2**, pre-existing
  `select_subjects` behaviour, unchanged by this diff.
- **The probe's raise branch is proven against a TEST STAND-IN only** (`FakeBoardService`), never
  against the live `BoardService`. The live board read is UNBOUND, so the probe does not run in
  production at all — it is a code path that only a bound scope exercises.
- **The LIVE sweep behaviour is not exercised.** The live board was measured SELECT-only
  (161 open items) in a read-only transaction; no sweep tick was run against the live DB, and the
  200+ open-item dark mode is NOT reproduced end-to-end (no live board holds 200 open items).
- **Lint is NOT run.** ruff / flake8 / pyflakes are NOT installed in the venv and nothing was
  installed. `py_compile` on both source files exits 0. (Pre-existing: `field` and
  `read_batch_consults` were ALREADY unused at the base commit — untouched by this diff.)
- **The two module branches were verified in their own trees**, not in the integration tree; the
  integration tree's own verification is the RED proof + the two GREEN runs + both packs below.

## Known risks

- **The merged branch carries SIX commits since the base**, not two: the two prior-lane commits
  (`c8b739ca0`, `c2d80cf31`), the two module commits (`2723f0224`, `62b910961`) and the two
  `merge --no-ff` commits. **The two DESIGNATED commits are the merge commits**: `c7f97efd4`
  ("test(futurer-sweep): pin the probe's raise branch + name the census reason in the tick +
  re-stamp the room-b node count") and `3be706534` ("fix(futurer-sweep): the tick names the census
  reason, so an unreadable read is diagnosable"). The merge commits carry the leader's exact
  messages; the module commits carry the coders' own.
- **`sweep.py` is add-only** (+36/−0): the change cannot have altered an existing line's behaviour,
  but it does add a module-level helper and two constants to a file other code imports.
- **The 200-cap dark mode is now DIAGNOSABLE, not FIXED.** Past 200 open items the sweep still
  selects ZERO subjects (the cap drops the whole page). This delta makes the tick say WHY; the
  fix is pagination, which is the next cut (review F3, already in the prepared CHANGELOG).
- **The PACKS.md row's dated receipt still reads "168 passed"** — a historical run record at the
  2026-12-27 tip. It is NOT a census pin, but a reader skimming the row will see both 174 and 168.
- **The read scope is unchanged (F5)**: subjects still span every project, including the 49
  NULL-project rows, while the write/idempotency scope stays project-scoped. Inert today (the
  dispatch fails closed before staging, so no agent sees a subject) — carried for the staged-root cut.
- **The consult dispatch stays dead-by-design** (`staged_root=None` → `CONSULT_BUNDLE_UNSTAGED`).
  Unchanged by this delta; the sweep now selects truthfully but delivers no advice.
- **The house's "one stale prose surface contradicts the row" rule was applied to the room-b pack's
  header prose** — that prose was factually wrong before this delta ("168 of its 169" for a file
  holding 20 nodes). It is now measured truth, but it is a SECOND kind of change to that file
  (besides the constant) and a reviewer should read that hunk deliberately.

## How to verify

On the merged tree (`/home/nea/ensemble-src-wt-v0337`, `feature/v0.33.7-futurer-scope` @ `3be706534`):

```
# the two target files — 42 passed (40 prior + A9 + A10)
cd /home/nea/ensemble-src-wt-v0337 && mkdir -p /tmp/v0337-delta/run1 && \
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
ENSEMBLE_PYTEST_SCRATCH_ROOT=/tmp/v0337-delta/scratch /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/futurer_sweep/test_subjects.py tests/unit/services/futurer_sweep/test_sweep_tick.py \
  -q --tb=short -rs -p no:cacheprovider --basetemp=/tmp/v0337-delta/run1

# the sweep suite + the two futurer agent files — 149 passed
… --basetemp=/tmp/v0337-delta/run2   (tests/unit/services/futurer_sweep/ tests/unit/agents/test_futurer_consult_profile.py tests/unit/agents/test_futurer_agent.py)

# the packs (both need a tree-local .venv: ln -s /home/nea/ensemble-src/.venv <tree>/.venv)
timeout 320s bash test/packs/ari_room_rebuild_b_delivery_tools_unit_test.sh   # SLICING PROOF: OK (174 nodes collected, expected 174) → 174 passed, 1 deselected → RESULT: PASS, exit 0
timeout 360s bash test/packs/empress_lovely_care_unit_test.sh                  # 7 failed, 904 passed, 1 skipped → RESULT: FAIL, exit 1 (the 7 are the REGISTERED base reds; NET-NEW = 0)

# static
/home/nea/ensemble-src/.venv/bin/python -m py_compile daemon/services/futurer_sweep/sweep.py daemon/services/futurer_sweep/subjects.py   # exit 0
# RED proof (the pre-fix source against the FINAL test bytes) — 7 failed, 35 passed, exit 1
git worktree add --detach /home/nea/ensemble-src-wt-v0337-pre 5078968882e7194702d89fde6a661a259f1e5225
git -C /home/nea/ensemble-src-wt-v0337-pre checkout feature/v0.33.7-futurer-scope -- tests/unit/services/futurer_sweep/test_subjects.py tests/unit/services/futurer_sweep/test_sweep_tick.py
# then the two-file pytest run in that tree  (RED on exactly A1, A3, A4, A6, A8, A9, A10)
```

Evidence: `.ephemeral/v0.33.7-futurer-scope/RESULTS/evidence/delta/` — `pre-fix-red.txt`,
`pre-fix-red-verbose.txt`, `red-summary.md`, `green-run1.txt`, `green-run2.txt`, `pack-empress.txt`,
`pack-room-b.txt`.

## Bash-raises used

**none** — every command ran inside the default ≤600 s budget (the longest were the two packs at
143.29 s and 170.48 s, each under its own inner timeout). Three tool-layer REFUSALS were absorbed,
not raised: (1) `git add` + `git commit` paired in ONE bash call (refused — split into two calls);
(2) a `git -C $var` path with an unexpanded shell variable (refused — literal paths used instead);
(3) a `git worktree add` + `checkout` chain whose probe resolved to a not-yet-created tree
(refused — split, with an explicit `workdir`). No timeout was exceeded; nothing was retried under a
raise.

## Complexity self-assessment

**LOW** — and the verdict is unchanged by anything the delta pass found. The commission was fully
specified before dispatch (two nodes, one source change, one census re-stamp, two commits), the
modules split cleanly into DISJOINT file sets (tests + pack + PACKS.md | source), the merges were
clean (no conflict on either slot), and the whole cut verified inside the lane (RED proof, two
GREEN runs, both packs, static, live count) with no design decision and no new coupling. The
planning band was LOW at plan-open and remains LOW; no handover was raised, and no override
applies.
