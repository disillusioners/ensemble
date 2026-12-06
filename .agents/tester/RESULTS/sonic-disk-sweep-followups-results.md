# RESULTS — sonic commission `disk-sweep-followups`

TEST: PASS

- Branch: `feature/disk-sweep-followups` · tip `e2ca09d086986ec23f6997ce7f638910065f49f8` (code tip `8f61a1744`)
- Diff: `917c0bd52..e2ca09d08` (4 code files + the HANDOFF commit; full diff re-read, handoff claims re-derived from the bytes)
- Tree: `/home/nea/ensemble-src-wt-dsf-integration` (REGISTERED worktree; left clean, `.pytest-scratch` absent, as found)
- Date: 2026-12-06 · Tester: sonic-tester (independent, fresh)

## Verdict

Every number the handoff claims reproduced exactly. No NEW red inside the declared blast
radius. Two pre-existing / adjacent conditions are reported below, neither caused by this
change. Two tester-side registry writes were made and are itemised.

## Packs run (per-pack counts)

| Pack / leg | Count | rc |
|---|---|---|
| ITEM 1 — `tests/unit/test_worktree_reclaim_skill_pin.py` + `tests/unit/test_disk_inflight_census_caller_contract.py` (row-style direct run) | **17 passed** (6 + 11) | 0 |
| ITEM 1 — same two files, re-run after each mutation restore (GREEN gate) | **17 passed** × 3 | 0 |
| ITEM 2 — `tests/unit/test_disk_class_budget.py` | **45 passed, 0 skipped** | 0 |
| ITEM 2 — OLD (base `917c0bd52`) file on the SAME column-less policy copy | **44 passed, 1 skipped** | 0 |
| ITEM 2 — NEW file on the column-less policy copy | **1 failed, 44 passed** | **1** |
| ITEM 3 — `disk_sweep_fence_unit_test` row VERBATIM (registered integration worktree) | **83 passed** (39.77 s, re-run 34.56 s) | 0 |
| ITEM 3 — same row WITHOUT the env var (throwaway registered worktree) | **21 failed, 62 passed** | **1** |
| ITEM 3 — same row WITH the env var (same throwaway) | **83 passed** (28.54 s) | 0 |
| SEAM SET — 11 files reading the touched files (incl. `test_packs_row_citations.py`) | **373 passed, 1 skipped** (opt-in DB leg) | 0 |
| `disk_inflight_detector_unit_test` row 275 VERBATIM (throwaway, `HOME=$FAKE_HOME`) | **173 passed, 1 skipped** | 0 |
| `disk_class_budget` row 6394 VERBATIM (throwaway) | **45 passed, 0 skipped** | 0 |
| `sonic_worktree_reclaim_skill_pin` — NEW row, VERBATIM | **6 passed** | 0 |
| Collection — loose-unit glob `tests/unit/` | 32518/32521 collected, **3 deselected (not the pin test)**; the pin test's 6 ids all present | 0 |

Failing node ids: NONE in the declared blast radius. The only reds measured are deliberate
mutation-proof reds and the WITHOUT-env baseline reproduced on demand.

## Item 1 — the giter skill's detector citation

- `17 passed` (6 pin nodes + 11 census caller-contract nodes).
- **0 deselected** for both files under the repo's default `addopts = -m 'not integration
  and not postgres and not slow and not conformance'`; the pin test's 6 node ids are also
  collected by the loose-unit glob `tests/unit/` (the 3 repo-wide deselected belong to
  other files).
- **Binding re-derived independently:** `git show 00fda63df21fe2df0a99791eebf921cb6635ab82:scripts/maintenance/disk_inflight_detector.py | sha256sum` =
  `5193e6dfc0484f7388b5f50d22b0a125cdb149b4b3b1fabe370702d01a4b9f32` (matches the wrapper's
  live `:=` defaults at `run_disk_inflight_detector.sh:43-44`); also identical at base
  `917c0bd52`.
- The skill names that commit **exactly once**, that digest **exactly once**, and the STALE
  digest `7b7951c0…` **zero** times.
- `git diff 917c0bd52..8f61a1744 -- agents/giter/skills-template/worktree-reclaim.md` = **1
  added / 1 removed** (exactly ONE changed line, `:458`); `:462` byte-identical at both
  revisions (sha256 `9913cdb9869d72e673d96c9c8820dab2201a8dc6d0f47986cc0f8f33daa33ece`).
- **TEETH (mutate-then-restore on the REAL bytes):**
  - digest `5193e6df→6193e6df` ⇒ **2 failed / 4 passed**, naming "the giter skill cites blob
    sha256 6193e6df…, but the detector blob at the commit it names (00fda63df…) hashes to
    5193e6df… — the citation is STALE".
  - commit `00fda63d→10fda63d` ⇒ **4 failed / 2 passed**, naming "not a commit object in
    this repository (git cat-file -t: rc=128, out='')" and "does not carry
    scripts/maintenance/disk_inflight_detector.py".
  - Both restores re-asserted byte-identical via `sha256sum -c` (file sha256
    `7b3bbefeb9af17b505fcfac71e82eb6eb6d7ef53c535edeffb830fb3df620388`), `git status` clean,
    suite re-run **17 passed** GREEN.

## Item 2 — the drift tripwire now FAILS, never skips

- `45 passed, 0 skipped`, rc=0 on the live policy (v1.3.2 confirmed in frontmatter; the
  Executability column is present — header `:306`, 10 rows, closed vocabulary `:149`;
  `parse_policy_executability` = 10 classes on the live policy, 0 on the stripped copy).
- **Teeth on a COPY only** (live policy sha256 `75e6c13a141e0ff6d86db7c2ebeded2b20d1f5bb9571d93f9197a7a529c5ed2f`
  re-asserted unchanged before and after): the Executability column was stripped from a
  copy in a scratch tree, the test file run verbatim against it ⇒
  - NEW (converted) leg ⇒ **1 failed, 44 passed, rc=1**, message "POLICY TRIPWIRE
    DISARMED, NOT PASSING … this leg must FAIL, never SKIP";
  - OLD (base) file on the same copy ⇒ **44 passed, 1 skipped, rc=0** — the green-looking
    pass this conversion removes.
- **Disclosed sibling confirmed as reported:** `test_drift_tripwire`'s `if not policy_exec:
  pass` still passes silently on the column-less copy — **1 passed, rc=0** in isolation.
  Unchanged by this branch, as the handoff discloses.

## Item 3 — the fence pack row no longer pins the basetemp inside the worktree

- PACKS row VERBATIM (only `cd <worktree>` substituted) from the registered integration
  worktree ⇒ **83 passed, 39.77 s, rc=0**; re-run ⇒ 83 passed, 34.56 s.
- `.pytest-scratch` **ABSENT before and after** in the integration worktree (verified after
  both fence runs).
- The conftest session dir `session-20261206T122107-4017977-cd784d` (`.session-pid` =
  4017977, **83 basetemp dirs** inside) materialised under the mktemp root
  `/tmp/tmp.RbwenrJ5U4` ⇒ the basetemp is provably NOT the worktree's `.pytest-scratch`.
- **A/B in a throwaway registered worktree I created** (`/home/nea/ensemble-src-wt-sonic-dsf-ab`,
  detached at `e2ca09d08` — NOT under /tmp, NOT the integration tree):
  - WITHOUT `ENSEMBLE_PYTEST_SCRATCH_ROOT` ⇒ **21 failed / 62 passed, rc=1** — the
    worktree-artefact baseline reproduced exactly; the failure messages show the sandbox
    living at `<worktree>/.pytest-scratch/session-…/` and the fence refusing it (rc=4).
  - WITH the env var ⇒ **83 passed, rc=0** — same tree, same tip. The env var is the
    load-bearing difference.
- **Removal receipt:** plain `git worktree remove` (NO `--force`) ⇒ **rc=0** for both
  throwaways (`…-sonic-dsf-ab`, `…-sonic-dsf-ab2`); path gone and `git worktree list` row
  gone for both; `.pytest-scratch` is gitignored so the plain remove accepted the tree.

## Pre-existing / adjacent (attributed, NOT counted against the change)

1. **PRE-EXISTING, host-state.** `tests/unit/test_disk_inflight_detector_degraded_measurement.py::test_the_disk_fields_never_read_a_degraded_payload_clean`
   — 1 failed / 18 passed on this host. Failure message names `disk_pct_measured: 91.5`
   against the 90 threshold; host `/` is at 92%. The change touches no detector code and no
   byte of this test — the red is the host's live statvfs reading, exactly as the handoff
   discloses (it now reads 92%, not 91%).
2. **ADJACENT FINDING (new, reported — refines item 3, does not contradict it).** The
   scratch-root override does NOT reach a NESTED pytest session: `tests/unit/test_disk_inflight_detector.py:3726`
   runs a `--collect-only` census child with `env=_census_child_env()`, whose allowlist
   (`CENSUS_CHILD_ENV_ALLOWLIST`, `:1442-1445`) deliberately carries only
   `PATH HOME LANG LC_ALL LC_CTYPE TMPDIR TZ PYTHONDONTWRITEBYTECODE PYTHONHASHSEED VIRTUAL_ENV`
   — no `ENSEMBLE_PYTEST_SCRATCH_ROOT`. Isolation proof: with `.pytest-scratch` deleted from
   a worktree and the OUTER session carrying the env var, running ONLY
   `test_packs_md_row_count_matches_the_collect_only_census` re-created
   `<repo>/.pytest-scratch` with two empty session dirs. Consequence: the
   `disk_inflight_detector_unit_test` pack (PACKS row 275) still re-materialises the
   directory inside a registered worktree even when its invocation carries the env var. The
   FENCE pack row itself is clean (proven twice), because `test_disk_sweep_fence.py` spawns
   no census child. Fix belongs to the lane owning the census allowlist — adding the var to
   that allowlist is safe (the name is not secret-shaped; the value is an operator path).
   NOT FIXED here: out of the commission's edit scope, and the file is not in this change.
3. **Row 6394 `disk_class_budget` carries none of the four fences** the fence row carries:
   no `ENSEMBLE_PYTEST_SCRATCH_ROOT` (re-creates the artefact in a registered worktree),
   no per-variable `POSTGRES_*` scrub, no `ENSEMBLE_SELF_ENV=dev` — and the ambient
   `ENSEMBLE_SELF_ENV` on this host is **`live`** — and no command-level timeout. Measured
   VERBATIM: 45 passed, 0 skipped (the file reads no DB, so no live contact occurred). Same
   class as item 3's lesson; reported, not fixed.

## Tester-side writes made (disclosed)

All inside `.agents/tester/PACKS.md` (the shared registry) and this RESULTS file. No code
edited; the integration tree's git state is unchanged (`git status` clean, HEAD
`e2ca09d08`).

1. **NEW gate-verifiable pack row** `sonic_worktree_reclaim_skill_pin` (+ its sonic block,
   NEWEST-FIRST at the top of PACKS.md). Before this row the NEW pin test file existed in the
   standard tree but had NO registered row — not gate-verifiable. Run VERBATIM ⇒ 6 passed,
   `.pytest-scratch` absent after. One row, sonic-tagged, invocation carries the env-var +
   per-variable scrub + `ENSEMBLE_SELF_ENV=dev` + `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`
   + `timeout 300`, matching the fence row's four fences.
2. **RE-STAMP of the `disk_sweep_fence_unit_test` row** (Last run + Status cells only —
   this is the re-stamp the handoff assigns to the tester). The invocation cell is NOT
   modified.
3. **RE-STAMP of the `disk_class_budget` row** (Last run + Status cells only), carrying the
   observed fence gaps in the Status text. The invocation cell is NOT modified.

## Not verified / limits

- The full `tests/unit` suite was not executed (32,521 nodes): the change is scoped
  (4 files), so I ran the blast-radius set plus every test file that READS a touched file
  (373 passed). The 3 repo-wide deselected nodes were not opened — they are not in the
  blast radius and pre-date the change.
- No live-system behaviour exercised: the detector wrapper was never executed against a
  live DB (its opt-in DB leg skipped by design; receipt: "db: NOT reached"). All item-1
  evidence is object-db level by design.
- The pin test's CLAIM-6 cross-check (skill ↔ wrapper live pin) is a NEW red surface: a
  future wrapper re-pin turns this test RED until the skill is re-pinned. That is an
  intended tripwire, disclosed by the handoff; I confirm it is load-bearing (mutation b
  proves it fires).
- Env-var inheritance into nested pytest sessions is NOT covered by the change (see
  finding 2 above).
