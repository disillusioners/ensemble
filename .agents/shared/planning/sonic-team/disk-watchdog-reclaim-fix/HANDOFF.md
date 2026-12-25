# HANDOFF — sonic-team `disk-watchdog-reclaim-fix` — v0.32.146 (stage-only, NO promote)

HANDOFF_PATH = .agents/shared/planning/sonic-team/disk-watchdog-reclaim-fix/HANDOFF.md
ABS_PATH     = /home/nea/ensemble-src-wt-dwr-integrate/.agents/shared/planning/sonic-team/disk-watchdog-reclaim-fix/HANDOFF.md
BASE         = f3a8cb931d88b38973274d648bc381d5df2c5f9b   (= origin/latest at dispatch = the v0.32.145 tip)
BRANCH       = feature/dwr-integrate
TIP (code)   = 1f8d2a39c564de6359f8391a1bb9b21009a94c97   (the HANDOFF commit that follows it is DOC-ONLY)
DIFF RANGE   = f3a8cb931..1f8d2a39c — 22 files, +852 / −78
VERSION      = 0.32.146 (daemon/__init__.py:3, pyproject.toml:3, uv.lock:482, tests/test_api.py:231 — all four agree)
MERGES       = slots 1,2,3,4,5 — FIVE `merge --no-ff`, ZERO conflicts
MODULES      = A 96a87d14c · B 8c06f40c5 (bounced ONCE — see Known risks 12) · C b34724f1c · D 327606182 · E 9a9082576
COMPLEXITY   = medium
ARM STATE    = UNCHANGED — `ENSEMBLE_DISK_WATCHDOG_ENABLED=false` stays at the boot env. This cut is the CODE fix, NOT the re-arm.

## Files touched across modules

Read from git (`git diff --name-only f3a8cb931..1f8d2a39c`) = **22 files**. Every module stayed inside its
declared DISJOINT file set — that is why all five merges were conflict-free.

- **Module A — `owner-tap-floor`** (`fix/dwr-a-ownertap` @ `96a87d14c`):
  - `daemon/services/disk_watchdog/owner_tap.py`
  - `tests/unit/services/disk_watchdog/test_owner_tap_floor.py` (NEW)
- **Module B — `reclaim-same-fs-retired`** (`fix/dwr-b-samefs` @ `8c06f40c5`, TWO commits — the first was bounced, see Known risks 12):
  - `daemon/services/disk_watchdog/fences.py`
  - `agents/ari/skills-template/resource-threshold-response.md`
  - `agents/ari/skill-set.yaml`
  - `agents/maintenancer/skills-template/lane-disk-sweep.md`
  - `agents/maintenancer/skill-set.yaml`
  - `scripts/maintenance/disk_class_tmp_unattended.py`
  - `tests/fixtures/resource_threshold_response/v1.3.3.md` (NEW — frozen byte capture)
  - `tests/unit/test_resource_threshold_response_revision.py`
  - `tests/unit/test_ari_manifest_autoload_off.py`
  - `tests/unit/test_disk_sweep_fence.py`
  - `tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py` (NEW — the acceptance pin)
- **Module C — `wording-truth`** (`fix/dwr-c-wording` @ `b34724f1c`):
  - `daemon/services/schedule_fire_notify.py`
  - `.agents/shared/planning/sonic-team/ari-wedge-d7-d8-followup/HANDOFF.md`
- **Module D — `lane-credit-split`** (`fix/dwr-d-credit` @ `327606182`):
  - `daemon/services/disk_watchdog/lane_state.py`
  - `tests/unit/services/disk_watchdog/test_lane_state.py`
- **Module E — `release-vehicle`** (`fix/dwr-e-release` @ `9a9082576`):
  - `daemon/__init__.py` · `pyproject.toml` · `uv.lock` · `tests/test_api.py` · `CHANGELOG.md`

## What changed

**1. THE BLOCKER — a same-filesystem move is no longer a reclaim action.** The watchdog's reclaim lanes MOVED
files into `/home/nea/reclaim-archive`, which lives on the SAME filesystem as everything else (`/dev/sda1` on `/`
— this host has NO other data volume), so a move freed ZERO bytes: `used_ratio` never changed, the cap leg's
sustained-breach verdict never cleared, the owner-tap notices kept firing, the hourly backstop kept spawning
ari, and the D8 trap kept re-arming. A same-filesystem move is now RETIRED as a reclaim action. An artifact
admissible under the Emperor's per-class rulings (2026-12-05), the registration fence and the 48h recency
floor is DELETED; anything not obviously garbage — or any class whose own ruling says archive — is LEFT IN
PLACE and REPORTED, never moved. The per-class rulings are NOT touched. The retirement covers four surfaces:
the fence text carried verbatim in every commission (`daemon/services/disk_watchdog/fences.py` `FENCE_TEXT` —
`/home/nea/reclaim-archive` REMAINS in `NEVER_RECLAIMABLE`, so the protected path is still named and the
containment pin `test_k4a_behavioral_pins.py::test_commission_ends_with_bare_kind_token` still passes); the ari
threshold-response skill (v1.3.3 → **v1.3.4**, frontmatter `auto_load: true` and the manifest `auto_load: false`
both unchanged); the maintenancer disk-sweep lane skill (v1.2.0 → **v1.3.0**, the new rule added as a
`BEGIN ADDED 2026-12-25` block that marks the "archive-first" gate VOID for this lane — the ported prose and the
2026-12-01/03/10 blocks are byte-identical to base); and the class script
`scripts/maintenance/disk_class_tmp_unattended.py`, whose `--archive-dir` branch used to `shutil.move` the
candidate into the archive — it now FAILS LOUDLY (named refusal, exit 2, NO removals performed) and the
default path DELETES after the manifest. The giter worktree-reclaim path is deliberately OUT OF SCOPE: its
`ARCHIVE_MODE` archives a diff + untracked tarball and REMOVES the checkout, so it already frees bytes.

**2. The owner-tap size floor now binds on the MEASURED size.** `_entry_record` skipped the floor check whenever
the bounded directory walk exhausted its entry/time budget (`size_exact=False`), so a directory of many SMALL
files qualified REGARDLESS of the 300 MB `owner_size_floor_bytes` — a 46 MB pytest scratch dir wedged a tester
(it was 944 KB by the time anyone looked). The gate is now `if size < floor_bytes: return None`: a truncated
walk yields a LOWER BOUND, a lower bound at or above the floor still qualifies (`size_exact=False`), a lower
bound below it does NOT — "unknown, at least X" must not earn the right to interrupt an owner. Both docstrings
(`_walk_size`, `scan_tmp_entries`) now state that contract.

**3. The lane classifier credits DELETED bytes only.** `daemon/services/disk_watchdog/lane_state.py`
`parse_reclaimed_bytes` now understands the split PD-4a report: `bytes_deleted` is credited, `bytes_archived` is
NEVER credited, `bytes_reclaimed` + `bytes_archived` credit the difference, and a report carrying ONLY the
legacy `bytes_reclaimed` key is credited exactly as before (uncorroborated — see Known risks 1). All four
parser tiers (JSON envelope, fenced block, embedded object, bare regex) read the split. `classify_outcome`'s
semantics are unchanged.

**4. Two wording corrections (zero behaviour change).** (a) `daemon/services/schedule_fire_notify.py`: the D8
BUSY-TARGET GUARD comment claimed "the notice is DEFERRED, never dropped … the next recurrence re-offers it",
while the code records `_metrics.record_dropped(...)` with `skipped_reason="instance-busy"` /
`dropped_reason="creator_busy:<status>"` and returns — the occurrence IS dropped and a ONE-SHOT fire is never
re-offered. The comment now matches the code exactly. (b) The prior commission's HANDOFF Known risk 13 is
corrected IN PLACE with a visible "(corrected 2026-12-25)" marker: the abort path's queued → done JobItem
transition is confirmed; the "the claim path only considers instances in the live set (running / paused /
waiting_children)" parenthetical is CORRECTED (the claim path EXCLUDES instances whose status is paused or
terminated — it does NOT whitelist a live set; the running/paused/waiting_children triple is the
`_LIVE_INSTANCE_NOT_EXISTS_GUARD` of `reconcile_turn_mirror`, a different site); and the "recovery sweep" that
cancels orphaned PENDING tasks is CONFIRMED to exist (`JobRecoveryService.reconcile_drift_states` Pattern (d),
`orphan_pending_terminal_job`, wired in `daemon/api.py`) — on the recovery cadence, not at abort time.

**5. The release vehicle.** Version 0.32.145 → 0.32.146 at the four version sites; the `## [v0.32.146]`
CHANGELOG entry sits above `## [v0.32.145]`. **No code change flips the arm default** — the watchdog stays
DISABLED at the boot env, and re-arming is the operator's call after the promote.

## What is UNTESTED

- **The live skill re-seed.** `daemon/services/skill_seed_service.py` re-seeds a `skill_bank` row only when the
  MANIFEST version is strictly higher (a same-version re-seed is skipped). Both skills were bumped (ari
  1.3.4, maintenancer 1.3.0) so the new bodies WILL reach the live agent — but only at the next daemon boot.
  Until then the live rows still carry the old body. NOT verified here (a daemon restart is out of this lane).
- **End-to-end reclaim-lane behaviour on the real volume.** No reclaim was executed, no candidate was deleted, no
  lane was dispatched, no owner was notified. The pin proves the INSTRUCTION is gone; it does not prove a lane
  now frees bytes.
- **The (c) credit split at the settle call site.** `service.py` reads the parse result and then calls
  `classify_outcome`; the split is verified at PARSER level only (26 tests in `test_lane_state.py`), not against
  a real PD-4a envelope flowing through the service.
- **The owner-tap interruption path end-to-end.** The floor gate is unit-pinned (negative + positive control,
  mutant-proven); no live owner was ever notified, and the 46 MB incident shape was not reproduced against a
  running daemon.
- **The stage and the promote.** The stage is a build, not a test; the promote is the OPERATOR's ceremony and
  was NOT performed here.
- **`deleted_open.py`** was read and deliberately left untouched (Known risks 2) — no leg exercises it.

## Known risks

1. **The (c) decision, and its residual.** Shape (i) — bound the lane credit by the MEASURED free-space delta
   across the lane — was **DECLINED**: on this box the volume OSCILLATES across the cap within minutes (the
   team's own scratch: ~4 GB `/tmp/sonic-d7d8` plus several GB more), so a plain `min(claimed, measured)` would
   manufacture FALSE no-ops and DOUBLE the watchdog's anti-runaway backoff — worse, not better. Shape (ii) is
   ADOPTED (deleted bytes vs archived bytes). **The residual, named not hidden:** a lane report that carries ONLY
   the legacy `bytes_reclaimed` key is still credited verbatim — it is UNCORROBORATED, and a lane that only
   MOVED files could still claim a large `bytes_reclaimed`. The split keys must be reported for the credit to be
   trustworthy; the grammar side of the split is stated in the lane skill (module B).
2. **`deleted_open.py` was NOT touched** — its `size_exact` is a /proc fd-size concept (there is NO
   `floor_bytes` in that module), so the owner-tap floor-bypass defect is NOT present there. Its `size_exact`
   readers (:233, :257, :271, :350) are formatting/ordering uses, not a qualification path. The `owner_tap.py`
   readers at :1053 / :1393 / :1484 were READ and confirmed to be formatting helpers — no bypass.
3. **The busy-status triplication is CARRIED** (not fixed here): the busy status set is still duplicated in
   `owner_tap.py`, `alerts.py` and `schedule_fire_notify.py`, and `daemon/constants.py` is SHA256-sealed. Module
   C touched `schedule_fire_notify.py` COMMENT-ONLY and changed no behaviour.
4. **F2 is OPEN BY DESIGN.** No `--f2-verified-closed` attestation was produced, implied or fabricated.
5. **The watchdog stays DISABLED.** `ENSEMBLE_DISK_WATCHDOG_ENABLED=false` is unchanged at the boot env and no
   code change flips the arm default. THIS CUT IS THE ENABLER, NOT THE ENABLEMENT: re-arming before the
   promote of this vehicle brings the notice storm back.
6. **Stage-only.** NOT promoted. The live daemon still carries the pre-fix code; nothing here is live until the
   operator runs the promote ceremony (`releases/current` untouched by this cut).
7. **The base→tip test delta is a FIX, not a wash** — and the reason matters. BASE: 17 failed / 807 passed
   (failure-id set sha256 `bbafe39711e6644d10001b16ae8974e12e4beb5475a84a85b8c707c165cff1af`); TIP: 16 failed /
   821 passed (set sha256 `dfc08b7d0c621eed8e55d66846e0e04ee4541d51d5fa81faccba3789a3546676`); COMMON 16,
   FIXED 1, **NET-NEW 0**. The single FIXED id is
   `tests/unit/test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity` — it was RED AT BASE (the
   2026-12-10 lane added an ADDED block to `lane-disk-sweep.md` without adding the chain's strip step for it:
   base recovered 25,089 B / sha256 `bc643fae…` against the pin's expected 23,563 B / `b7a23d94…`) and this cut
   repairs it HONESTLY, by adding the missing strip step (each ADDED block must be stripped TOGETHER WITH the
   one blank line preceding its BEGIN marker). The pin's expected values were NOT retuned. The remaining 16 are
   inherited: 14 `tests/test_api.py` ids (async fixture / event-loop drift) + the 2 known terminal-write census
   ids. (The prior commission measured a 13-id set, sha256 `e55a33f1…`, over a different 36-file blast scope;
   the census pair is common to both measurements.)
8. **The scratch root changes the fence suite's result.** With pytest's DEFAULT scratch root (inside the repo)
   `tests/unit/test_disk_sweep_fence.py` shows 21 ENVIRONMENTAL failures at base AND at tip — the fence refuses
   any candidate that lives under a REGISTERED worktree, and the fixture's candidates live inside the worktree
   (rc 4 instead of rc 0). Both legs of the delta above ran with an OUT-OF-REPO `--basetemp`; the tip tree shows
   0 failures in that file with the same setting. This is a scratch-root interaction, not a defect.
9. **The giter worktree-reclaim path still carries the old archive-first wording** (out of scope by instruction).
   It is SAFE there — that path archives a diff + tarball and REMOVES the checkout, so it frees bytes — but an
   operator grepping the repo for "archive-first" will still find it, and `/home/nea/reclaim-archive` stays
   PROTECTED in `scripts/maintenance/disk_sweep_fence.sh` (unchanged, by instruction).
10. **The frozen fixtures were BUMPED, never edited.** `tests/fixtures/resource_threshold_response/v1.2.2.md`,
    `v1.3.1.md` and `v1.3.2.md` are byte-untouched; the NEW `v1.3.3.md` captures the v1.3.3 body, and the three
    lineage pins each gained a NAMED, EXACT-LENGTH amendment for the one line the v1.3.4 edit legitimately
    changed. The ari skill's frontmatter `auto_load: true` and the manifest's `auto_load: false` are unchanged.
11. **The skill-version bump is the delivery mechanism and it is load-bearing.** The seed service compares the
    MANIFEST version; a same-version re-seed is SKIPPED. Both manifests were bumped (ari 1.3.4, lane-disk-sweep
    1.3.0) so the new bodies reach the live agent; the manifest `auto_load` flags are untouched, so the re-seed
    cannot re-enable auto-load.
12. **PROCESS RISK, disclosed (mine).** Module B's FIRST commit deleted the `2026-12-10` ADDED block from
    `lane-disk-sweep.md` — the lane's operator-facing recipe for the `tmp-first-level-unattended` class, i.e.
    the very class whose script the same module changed — to make the marker-integrity digest land. That was
    wrong and was NOT in the brief. I bounced it (the instance was revived, one revision, no re-dispatch of any
    other module); the block is now restored BYTE-FOR-BYTE (sha256 `6b14bbc33458499790bb427a9a2f9f78b994c24f505871fd0283ebca2b6406e8`
    at base lines 269-279) and the pin is fixed by the missing strip step instead. A pin must never be satisfied
    by deleting content — and the recovered v1.1.0 row is again byte-identical to the pin's expectation.
13. **Integration seams created by the merge, all unexercised:** (a) the two skill bodies and the daemon's
    `FENCE_TEXT` now carry the same rule in three places — a future edit to one does not update the others (no
    cross-artifact parity pin exists); (b) the lane skill's metrics grammar and the classifier's credit rule are
    two halves of one contract (module B's text, module D's parser) with no shared pin; (c) the CHANGELOG entry
    describes the merged result and was authored against the briefs, not re-read against the merged tree.
14. **No `--f2-verified-closed` attestation, no promote, no daemon restart, no live contact** — by instruction.

## How to verify

Run from the integration worktree `/home/nea/ensemble-src-wt-dwr-integrate` (or any checkout at `1f8d2a39c`).
ALWAYS the canonical venv with `PYTHONPATH=$PWD`; scratch root OUTSIDE the tree; both sweep pins; per-variable
env scrub (never `env -u POSTGRES_*`); import guard first.

    cd /home/nea/ensemble-src-wt-dwr-integrate
    PYTHONPATH=$PWD /home/nea/ensemble-src/.venv/bin/python -c "import daemon; print(daemon.__file__)"   # must print THIS tree
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
      ENSEMBLE_SELF_ENV=dev /home/nea/ensemble-src/.venv/bin/python -m pytest -p no:cacheprovider \
      --basetemp=/tmp/dwr-verify -q --timeout=120 -rf \
      tests/unit/services/disk_watchdog \
      tests/unit/test_resource_threshold_response_revision.py \
      tests/unit/test_ari_manifest_autoload_off.py \
      tests/unit/test_disk_sweep_fence.py \
      tests/unit/test_maintenance_acceptance_map.py \
      tests/unit/test_maintenancer_skill_versions_consistent.py \
      tests/unit/test_disk_inflight_census_caller_contract.py \
      tests/unit/test_disk_class_tmp_unattended.py \
      tests/test_api.py \
      tests/job_queue/test_terminal_write_census.py

MEASURED on the merged tree `1f8d2a39c` with that exact command (out-of-repo `--basetemp`): **16 failed / 821
passed (163.99 s)** — the same 16 inherited ids as the base, NET-NEW 0.

The three NEW pins, and their mutants:

| Pin | File | Mutant that must go RED |
|---|---|---|
| owner-tap floor (negative + positive control) | `tests/unit/services/disk_watchdog/test_owner_tap_floor.py` | restore `size_exact and ` in `_entry_record` → the NEGATIVE test goes RED |
| no same-fs archive instruction (fence text + both lane skills + the script) | `tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py` | restore the old `"- Archive-first: anything not obviously garbage is archived to /home/nea/reclaim-archive (never deleted in the same pass).\n"` line into `FENCE_TEXT` → the pin goes RED |
| lane credit split (deleted vs archived) | `tests/unit/services/disk_watchdog/test_lane_state.py` | credit `bytes_archived` → the archived-bytes cases go RED |

Also check by eye: `grep -rn "Archive-first\|archived to\|archived into" daemon/services/disk_watchdog/fences.py
agents/ari/skills-template/resource-threshold-response.md agents/maintenancer/skills-template/lane-disk-sweep.md`
must return nothing that instructs a move; `/home/nea/reclaim-archive` must STILL be named in
`NEVER_RECLAIMABLE` and in the skills' PROTECTED PATHS tables.

## Bash-raises used

NONE. The frozen `[sonic-bash-rule-v1]` default (≤600 s per command) was never exceeded by a blocking call. The
two long test legs (base 163.65 s, tip 163.99 s) ran as BACKGROUND `proc_run` jobs, never as blocking bash
calls, and neither reached the 600 s bound — no raise was consumed. The stage's FE build + PyInstaller legs are
recorded in the release report, not here.

## Complexity self-assessment

**medium** — and it stays `medium`; it was never raised to `high`, so there is no override to disclose. The
weight was in the COUPLING of module B, not in the volume of code: the same-filesystem retirement has to land in
FOUR artifacts that are pinned to each other (the daemon's `FENCE_TEXT`, two skill bodies whose versions drive a
live re-seed, a script that performed the move, and a frozen-fixture lineage whose exemption lists are asserted
at EXACT length) — one wrong move there and the pins either redden or, worse, go green by deleting content
(which is exactly what module B's first commit did, and what the bounce undid). The second weight was the
owner-tap floor fix, which is small in code but is a BEHAVIOURAL narrowing of a notice path that has already
wedged a tester once. The lane-credit split was deliberately scoped to the classifier only, with the (c) shape
(i) declined on measured grounds (Known risks 1) rather than shipped on judgement.
