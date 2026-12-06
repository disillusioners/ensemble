# HANDOFF — guideline-fail-closed-census-gate (sonic commission; PHASE 3 RELEASE — final)

**Lane:** sonic-developer · **Trigger:** REVIEW: PASS + TEST: PASS after re-dispatch #1; phase-3 precision round (N1–N4 + tester A/B/C/D) · **Authored:** 2026-12-06T22:08Z.
**TRUE BASE (re-verified against the REMOTE at the moment of the latest-merge, `git ls-remote origin refs/heads/latest`):** `69427d1eab9632e832b3bc32bbd0a093184c65bd`. The remote moved TWICE under this commission (`917c0bd52` → `7f2aaf960` → `69427d1ea`); each move was absorbed by a `--no-ff` merge into the feature branch BEFORE any edit, and every pin was re-derived against the merged tree.
**Feature branch:** `sonic/guideline-fail-closed-census-gate` · **Integration tip (this file's parent):** `c8473123494ef899ab8222a9b272c545b1ac739b` (2026-12-06T22:05Z). This HANDOFF commit is its child; the release merge commit and the `ls-remote` proof live in the release report (this file cannot contain the sha of a merge that includes it).
**Diff range:** `69427d1ea..c84731234` = 6 files, +1683/−0. **No version bump, no tag, no stage, no promote** (upstream's 0.32.35 is theirs; untouched).

## Files touched across modules

- **Round 1** (base `917c0bd52`): A `sonic/mod-census-gate-doc @ 28ab62cad` → guideline; B `sonic/mod-census-gate-pins @ d1bd4fe63` → test.
- **Base move #1** → `0084017f4` (`origin/latest 7f2aaf960` merged first). **Round 2:** A r2 `b71e6c9c5` → guideline (per-cause exit-3 table, 63 pins); B r2 `a5f7496f6` + `cfa1512a1` → test (exact-count 63) + PACKS gate block.
- **Base move #2 (round 3, slot 1):** B r3 `ca36650bb` = `git merge --no-ff origin/latest 69427d1ea` INTO the branch, `.agents/tester/PACKS.md` resolved KEEPING BOTH BLOCKS (ours on top; upstream's file verbatim below; `tail -n +13` == upstream byte-for-byte; the `disk_sweep_fence_unit_test` row byte-identical); then `a41c36b53` → test (`EXPECTED_PIN_COUNT`/`MIN_PINS` 66, item-D wording). **Slot 2:** A r3 `91ce6c488` → guideline (base `69427d1ea`, N2 granulation + 3 pins, C note).
- **Tester records, committed VERBATIM (not a byte edited):** `.agents/tester/RESULTS/sonic-census-gate-results.md` (round 1; sha256 `937964a1399d3a42e53e9e0fcd4f3a9ae4915b9cb7c08cff67cb80f3bcc1f901`, commit `350cf9503`) and `.agents/tester/RESULTS/sonic-census-gate-r2-results.md` (round 2; sha256 `8acc9fb4f561700db0d06c1dbf581719a960c8190c752eb8b676c83c66e9a740`, commit `d22e8d72e`).
- **PACKS re-stamp** `c84731234` (developer, under the leader's wedge authorization — see Known risks): our block's heading, one note and our row re-stamped from the round-2 63-pin text to the 66-pin truth; 3 lines changed inside our own block only.
- **This HANDOFF.** `agents/maintenancer/skills-template/lane-disk-sweep.md`, the fence/detector sources, and the `disk_sweep_fence_unit_test` row: untouched throughout.

## What changed

**The guideline (final).** Eight-point doctrine (reviewer-verified against its pinned sources). §2 exit-3 = FIVE rows, one per cause, each its own token and receipt outcome (unreadable-file case = NO receipt; receipt starts `disk_sweep_fence.sh:1421`). §4 names the three loud stderr lines (`:786`, `:1417`, `:1611`). §6 granulation (N2, round 3): the PER-CANDIDATE artifacts are ONLY the `reason=` rows (`:1273`, `:1277`) and the receipt counter (`:1423`); the STDERR diagnostics are PER CENSUS FILE (`:938`, `:970`) and PER PATH (`:989`) — one unreadable census file yields ONE stderr line however many candidates it refuses. §10: the six range cites are endpoint-pinned-only; "Existence-pin honesty (the six)" — existence pins assert EXISTENCE, not identity (C). Base `69427d1ea` in the Feature line, §9 and §10. No `vX.Y.Z`.

**The pin register — 66 pins, re-derived at the merged tree (`d22e8d72e`), 0 unresolved.** 58 line pins + 6 existence + 2 pack-name. HOW verified: a python checker reading each pinned line and asserting the anchor substring on THAT line (plus `grep -n`/`sed -n` reads), run at `38596f4ac`, at `69427d1ea` (via `git show <ref>:<path>`), and from the merged doc at `d22e8d72e`; every pin-target file at the merged tip is byte-identical to `origin/latest` (`git diff --name-only` → none). Prose cites: 86 atomic occurrences (48 distinct), every one a register pin; 16 range occurrences (12 distinct strings = the reviewer's six ranges in short and full path forms), every one with both endpoints pinned.

| Group (count) | Pins (path:line :: anchor) |
|---|---|
| fence doctrine header (3) | `disk_sweep_fence.sh:25` DEFAULT ON ANY DOUBT IS REFUSED · `:36` FAIL-CLOSED · `:102` enumeration error (exit 3), never exit 0 |
| fence HELP-text enum, documented NOT emission (2) | `:253` enumeration_error=empty_candidate_set · `:351` enumeration_error:root_discovery_failed |
| fence MISSING/UNREADABLE candidate file — loud line + exit 3, NO receipt (3) | `:785` `[ ! -r "$CANDIDATES_FILE" ]` · `:786` candidates file missing or unreadable · `:787` exit 3 |
| fence empty repo set + `--repos` listing failure (2) | `:1173` NO_REPO_SET=1 · `:1204` exit 3 |
| fence `reason=` EMISSION sites (7) | `:1266` no_repo_set · `:1273` census_unreadable · `:1277` census_unresolved · `:1311` git_missing · `:1316` not_root_attributed · `:1327` enumeration_failed · `:1329` root_discovery_failed |
| fence census stderr PER FILE / PER PATH — granulation pins, NEW r3 (3) | `:938` census unreadable: %s · `:970` census yields no parseable paths · `:989` census path is relative |
| fence empty-candidate-set token, both modes (3) | `:1416` HAS_ENUM_ERROR=1 · `:1417` stderr "candidates file is EMPTY…" · `:1418` `# enumeration_error=empty_candidate_set` |
| fence receipt first line + per-reason counter (2) | `:1421` `# candidates=%s` · `:1423` refused_by_reason: |
| fence digest + binding exit map (7) | `:1229` CAND_SET_DIGEST="sha256: · `:1433` `# candidate-set-digest=%s` · `:1610` HAS_ENUM_ERROR=1 · `:1611` stderr line (actions-lines) · `:1616` exit 3 · `:1618` exit 4 · `:1620` exit 0 |
| detector measurement contract + exit (7) | `disk_inflight_detector.py:428` ``measurement: "ok"`` · `:429` 2 failure / refusal · `:442` a REAL read · `:444` "capture" · `:448` EVERY blind path · `:456` measurement != "ok" · `:646` EXIT_FAILURE = 2 |
| detector emissions (5) | `:2932` def emit( · `:2950` payload.setdefault("measurement", "degraded") · `:2975` "measurement": "degraded" · `:3109` "measurement": "capture" · `:3283` "measurement": "ok", |
| detector naive predicate (3) | `:3227` action_needed = bool( · `:3229` ) and not in_flight · `:3230` relay_needed = bool( |
| wrapper NO-DB degraded contract (2) | `run_disk_inflight_detector.sh:196` == 'degraded' · `:197` NO-DB MODE |
| readers (3) | `agents/giter/skills-template/worktree-reclaim.md:462` UNKNOWN-IN-FLIGHT: refuse to act and report it as unknown-in-flight · `agents/ari/skill-set.yaml:7` consumers MUST gate on · `agents/ari/skills-template/resource-threshold-response.md:41` not in_flight and not action_needed |
| jq twin + naive predicates — DOCUMENTATION, never a control (6) | `tests/unit/test_disk_inflight_detector_degraded_measurement.py:49` are DOCUMENTATION · `:321` def sweep_may_proceed · `:329` def bare_truthiness_predicate · `:347` def jq_length_predicate · `:350` jq '.in_flight \| length == 0' · `:637` assert jq_length_predicate(sample) is True |
| guarding suites + skill + plan home — existence (6) | `tests/unit/test_disk_inflight_detector.py` · `tests/unit/test_disk_inflight_census_caller_contract.py` · `tests/unit/test_disk_sweep_fence.py` · `agents/maintenainer/skills-template/lane-disk-sweep.md` · `scripts/maintenance/run_disk_inflight_detector.sh` · `.agents/shared/planning/disk-cleanup-fence/README.md` |
| pack registry — pack NAMES only (2) | `.agents/tester/PACKS.md :: \`disk_sweep_fence_unit_test\`` · `:: \`disk_inflight_degraded_measurement_negative_control\`` |

Pins NOT verified: none. **The control (final):** 29 nodes; `EXPECTED_PIN_COUNT = 66` (exact `==`) + `MIN_PINS = 66`; M5 deletes every one of the 66 pins in memory (66/66 RED) and proves the ADD direction with a synthetic SURPLUS pin (item D: "dead weight" is DELETE-direction text only). Registered as the gate-verifiable pack `guideline_fail_closed_census_gate_pins_unit_test` (PACKS block `sonic-guideline-census-gate-20261206` at line 1, re-stamped at `c84731234`).

**Merged-tree evidence at `d22e8d72e` (developer-measured, each perturbation restored byte-identically, nothing committed):** guideline sha256 `2b24228703246c2982a587f6a4aeb2297746477607a7276a7439bbeb96a314c6`. GREEN **29 passed** (1.33 s) → RED-first (guideline removed) **9 failed / 20 passed in 0.48 s**, every Layer-2 node with `Failed: guideline absent: docs/guidelines/guideline-fail-closed-census-gate.md does not exist in this tree; the fail-closed census-gate pin register cannot be checked` → restored (sha256 == D0), GREEN 29 → DELETE the `:1421` register line: **3 failed / 26 passed**, `ships 65 pins; the register's shipped count is EXACTLY 66` (perturbed sha256 `bdd30290…8636`) → restored, GREEN 29 → ADD one duplicate resolving pin: **2 failed / 27 passed**, `ships 67 pins; … EXACTLY 66`, floor GREEN (perturbed `1b94c8ec…eabe`) → restored (sha256 == D0), GREEN 29. Exact-count proved in BOTH directions; the floor sees DELETE only — the exact-count control is what sees ADD.

## What is UNTESTED

- Round 3's merged-tree mutation evidence was run by the DEVELOPER (overlay-free, in the task tree, restored each time) because the owning coder's evidence bounce stayed queued (see Known risks). The tester's round-2 mutation classes (non-adjacent line re-point; symlink path-escape) were not re-run at the merged tree.
- Not run: the full `tests/unit` sweep (blast radius: one doc, one test, one PACKS block, two results files); no live-daemon boot; no release gate (no version bump).
- The two committed tester records reflect the ROUND-1 and ROUND-2 trees (27/59 and 29/63 pins). They are verbatim by instruction; the final numbers (29 nodes, 66 pins, merged tip) are in this file and in the PACKS row.
- The plan-open `explore()` timed out (anomaly `9c8f869d`); no stored-experience distillation reached any brief — every pin came from source.

## Known risks

- **(a) Fence-suite artefact — RESOLVED upstream, measured here.** The 21-red worktree artefact is fixed on latest (`3e28c59be` / `8f61a1744`, landing via `8f61a1744` → `e2ca09d08`; all three are ancestors of the merged tree). Measured at `d22e8d72e`'s parent state: with `ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"` → **83 passed**; without it → **21 failed / 62 passed**. Run that suite ONLY in its PACKS row's run mode. The tester's nest-anomaly id `43f28a2d` (an ANOMALY ID, not a git sha) covers the stale text in that row; the row is not this commission's and was not edited.
- **(b) degraded S7** (`test_the_disk_fields_never_read_a_degraded_payload_clean`) — 1 failed / 18 passed at the merged tree; this host's disk is at 91–100% (≥ the node's 90% assumption). Environment-coupled (nest anomaly `e3e6c157`), not this commission's.
- **Control families (disclosed):** count controls (`MIN_PINS`/`EXPECTED_PIN_COUNT`) see DELETE/ADD; a LINE SHIFT is invisible to them and caught only by the resolution legs — those remain load-bearing. Existence pins (6) prove existence, not identity — content drift in those six files is not caught.
- **Base-move hazard:** the remote moved twice during this commission; if it moves again before the release merge, merge FIRST, re-run the pin test on the result, and re-derive any moved pin. PACKS.md is contended: resolve by keeping BOTH blocks newest-first, never by dropping a row.
- **Queue wedge (process):** module B's evidence+re-stamp bounce sat queued/unprocessed for ~30 min (instance `b240cd0d`, `queued=1, running=0`). The developer performed the merged-tree evidence and the PACKS re-stamp (`c84731234`) under the leader's explicit wedge authorization, restoring every perturbation byte-identically and changing only our own PACKS block. If that bounce is processed later, its work is redundant — do not merge a second re-stamp.
- **Transient filesystem lookup failure:** tracked files in a registered worktree briefly returned ENOENT while git reported clean (mtimes unchanged; a 91,056-file sweep then found 0 missing) — nest anomaly `e3f47a04`. Re-checks were run immediately before and after each write-heavy step.
- **Host disk:** 22–23 GiB free at the release steps (floor 5 GiB); a full checkout is ~430 M; no clones were made.
- **Worktree lifecycle:** seven CLOSE-CANDIDATE trees (task + six module trees) — the Close Gate runs after the push; receipts in the release report. The coder's disposable scratch trees were all removed without `--force`.

## How to verify

On a scratch worktree at the released merge commit (or at `c84731234`), never the main checkout (detached at the stale `bf4bfde6e`):

1. Pin test — MUST be GREEN (29 passed):

    env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" timeout 300 /home/nea/ensemble-src/.venv/bin/pytest tests/unit/test_guideline_fail_closed_census_gate_pins.py --tb=short -q -p no:cacheprovider

2. RED-first (scratch copy only): remove the guideline → 9 failed / 20 passed, `guideline absent…`; `git checkout -- <guideline>`; `sha256sum` == `2b24228703246c2982a587f6a4aeb2297746477607a7276a7439bbeb96a314c6`; rerun → 29 passed.
3. DELETE direction (scratch copy only): delete the register line `scripts/maintenance/disk_sweep_fence.sh:1421 :: # candidates=%s` → 3 failed / 26 passed, `ships 65 pins; … EXACTLY 66`; restore; sha256 == the above.
4. ADD direction (scratch copy only): insert `agents/ari/skill-set.yaml:7 :: consumers MUST gate on` immediately before `<!-- pin-register: end -->` → 2 failed / 27 passed, `ships 67 pins`; restore; sha256 == the above.
5. Template: `grep -c '^## '` → 10, in order; `grep -c 69427d1eab9632e832b3bc32bbd0a093184c65bd` → 4; `grep -c '917c0bd52\|7f2aaf960\|v0\.[0-9]\+\.[0-9]\+'` → 0.
6. PACKS: `head -1 .agents/tester/PACKS.md` → our block marker; both pack-name tokens present; the `disk_sweep_fence_unit_test` row byte-identical to `69427d1ea`'s; everything below our block byte-identical to upstream's file.
7. Tester records: `git show HEAD:.agents/tester/RESULTS/sonic-census-gate-results.md | sha256sum` → `937964a1…f901`; `…/sonic-census-gate-r2-results.md` → `8acc9fb4…a740`.
8. Fence suite in its PACKS run mode → 83 passed (without the scratch root → 21F/62P, the artefact). Caller-contract suite → 11 passed.

## Bash-raises used

none — the longest single command was the fence-suite run (≈45 s) inside a 600 s-capped call; all worktree adds ran under a 300 s cap. No `proc` raise, no leader raise.

## Complexity self-assessment

**LOW** for the commission (verdict at §2.5 before the round-1 dispatch; unchanged through three rounds: docs + one test + one registry block, disjoint by construction, the register grammar the only coupling). Module self-ratings: r3 A medium (three source-verified fence lines), r3 B low; earlier rounds low/medium. No handover raised; no override applied.

**Phase-3 fix-list confirmation (the leader's items):**
- **N1 — DONE.** `43f28a2d` is now labelled a NEST ANOMALY ID (not a git sha) and the finding is made resolvable by the upstream commits that carry the fix — `e2ca09d08`, `3e28c59be`, `8f61a1744` — all verified ancestors of the merged tree.
- **N2 — DONE (option 2).** Granulation fixed in §6 and the three per-file/per-path stderr lines (`:938`, `:970`, `:989`) are pinned; register 63 → 66; count controls re-derived to 66; the 66-state GREEN and both-direction RED proven at the merged tree.
- **N3 — DONE.** "55 distinct cites" corrected: the register carries **58 line pins** (round 3); the document carries 86 atomic cite occurrences (48 distinct), all pinned.
- **N4 — DONE.** Commit counts replaced by tip shas (`c84731234`, `d22e8d72e`, `69427d1ea`) with dates; no rotting count is used as a reference.
- **A — DONE.** The tester's round-2 record committed VERBATIM (`d22e8d72e`; sha256 before == committed blob `8acc9fb4…a740`); the round-1 record likewise (`350cf9503`; `937964a1…f901`). Neither edited.
- **B — DONE.** This handoff states the tip sha AND the date (`c84731234`, 2026-12-06T22:05Z; merged tree `d22e8d72e`, 2026-12-06T21:30Z; base `69427d1ea`).
- **C — DONE.** §10 "Existence-pin honesty (the six)": existence pins assert existence, not identity.
- **D — DONE.** M5's ADD-direction message names a SURPLUS / unexpected pin; "dead weight" is DELETE-direction only (2 sites, both scoped).
- **Rebase + keep-both — DONE.** `origin/latest 69427d1ea` merged into the branch first (`ca36650bb`); PACKS keep-both proven two ways; every pin re-verified at the merged tree (66, 0 unresolved); the release merge + explicit-refspec push + Close Gate receipts are in the release report.
