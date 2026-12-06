# HANDOFF — guideline-fail-closed-census-gate (sonic commission; PHASE 1 BUILD — RE-DISPATCH #1, revision round 2)

**Lane:** sonic-developer · **Trigger:** REVIEW: NEEDS-REVISION + TEST: PASS on round 1 · **Authored (round 2):** 2026-12-06T16:40Z.
**TRUE BASE (re-verified against the REMOTE at the moment of the merge, not earlier in the turn):** `7f2aaf960c41d6cd0fc3c9a05d8340c78f29c759` — `git ls-remote origin refs/heads/latest` → `7f2aaf960…`; `git fetch origin latest` → `origin/latest` = same. The round-1 base `917c0bd52` had moved 9 commits / 6 files before the round-1 HANDOFF was authored; that false base line was blocking finding #1 and is corrected everywhere (this file, the guideline's `**Feature:**` line, §9, §10). Lesson absorbed: a base re-verified EARLIER IN A TURN is not a base re-verified NOW.
**Feature branch:** `sonic/guideline-fail-closed-census-gate` · **Integration tip (after the r2 module merges + the gate-record commit):** `350cf9503f07c46f8639441b4a3bb7ed2d9fb442` (this HANDOFF rewrite is committed on top of it).
**Diff range:** `7f2aaf960..350cf9503` = 5 files, +1453/−0 (the 104-line round-1 HANDOFF included; this rewrite changes that one file).
**Phase boundary honoured:** NO push, NO merge into `latest`, NO tag, NO stage, NO promote, NO version bump — phase 3 waits on a clean re-verify.

## Files touched across modules

**Round 1** (base `917c0bd52` → integration `8172fda06` → HANDOFF `9cb1f04aa`):
- Module A `sonic/mod-census-gate-doc @ 28ab62cad` (merged `--no-ff` as `b9e0382ab`): `docs/guidelines/guideline-fail-closed-census-gate.md` — NEW, +418.
- Module B `sonic/mod-census-gate-pins @ d1bd4fe63` (merged `--no-ff` as `8172fda06`): `tests/unit/test_guideline_fail_closed_census_gate_pins.py` — NEW, +643.

**Base move (fix-list item A, FIRST — before any edit):** `git merge --no-ff origin/latest` → `0084017f4` (clean; my 3 files disjoint from latest's 6; the one pin target latest touched — `agents/giter/skills-template/worktree-reclaim.md`, edited at :458 — kept my `:462` anchor intact).

**Round 2** (both branched from `0084017f4`):
- Module A r2 `sonic/mod-census-gate-doc-r2 @ b71e6c9c5` (merged `--no-ff` as `83d367d06`): the guideline, +69/−24 (now 463 lines).
- Module B r2 `sonic/mod-census-gate-pins-r2 @ cfa1512a1` = `a5f7496f6` (test) + `cfa1512a1` (PACKS) (merged `--no-ff` as `f677d164e`): the test, +92/−8 (now 719 lines, 29 nodes); `.agents/tester/PACKS.md`, **+13/−0** (additions only).
- **Tester's gate record** `.agents/tester/RESULTS/sonic-census-gate-results.md` — committed **VERBATIM** as `350cf9503` (+154). sha256 of the untracked file == sha256 of the committed blob == `937964a1399d3a42e53e9e0fcd4f3a9ae4915b9cb7c08cff67cb80f3bcc1f901`. Not a byte edited.
- This HANDOFF rewrite (this lane's one file write).

**UNION vs the true base:** 5 files — the guideline, the test, PACKS.md, the gate record, this HANDOFF. `agents/maintenancer/skills-template/lane-disk-sweep.md` untouched (job `2d66d40b` owns it). Every merge clean (disjoint files); zero conflicts.

## What changed

**The guideline (round-2 state).** The eight-point doctrine is unchanged in substance (verified by the reviewer against its pinned sources). Round 2 changed: (i) the base line names `7f2aaf960…`; (ii) **§2's exit-3 state is now ONE ROW PER CAUSE — five rows**, each with ITS OWN token and receipt outcome: empty candidate set → `enumeration_error=empty_candidate_set` in the receipt (`disk_sweep_fence.sh:1418`) + loud stderr (`:1417`); missing/unreadable candidate file → loud stderr ONLY (`:786`), `exit 3` at `:787`, **NO RECEIPT AT ALL** (the receipt's first line is `:1421`); census unreadable/unresolved → per-candidate `reason=` (`:1273`/`:1277`) + the receipt counter (`:1423`); empty repo set → `reason="enumeration_error:no_repo_set"` (`:1266`) + counter (`:1423`); `--repos` listing failure → `exit 3` (`:1204`), no receipt in that mode. The exit-3 row says the state "is NOT one shape". (iii) §4 names the THREE loud stderr lines individually (`:786`, `:1417`, `:1611`) — the census cases are per-candidate reasons, not run-level loud lines. (iv) `:1203` (a comment) is no longer pinned; the behaviour line `:1204` (`exit 3`) is. (v) §10 states that the six RANGE cites are endpoint-pinned-only while every atomic cite IS a pin. (vi) The register is 63 pins (55 line + 6 existence + 2 pack-name). §8 keeps the detector-consumer FIELD refusal marked as not evidenced; §9 carries the gap line; §10 names module B's pack by NAME only.

**The pin register — 63 pins, re-derived at the merged tip by this lane, BAD=0.** HOW verified: a mechanical python checker that, for each pin, reads the pinned line and asserts the anchor substring is present ON THAT LINE (first pass in round 1 caught 5 off-by-one anchors; the frozen set then passed at `917c0bd52`, again at `0084017f4`, and again from the shipped doc at `350cf9503`: 63 parsed = 55 line / 2 token / 6 existence, 0 unresolved); plus `grep -n` / `sed -n` reads at each cited line. Full list (path:line :: anchor):

| Group | Pins | How verified |
|---|---|---|
| fence doctrine header | `scripts/maintenance/disk_sweep_fence.sh:25` DEFAULT ON ANY DOUBT IS REFUSED · `:36` FAIL-CLOSED · `:102` enumeration error (exit 3), never exit 0 | header read + checker |
| fence HELP-text enum (documented, NOT an emission site) | `:253` enumeration_error=empty_candidate_set · `:351` enumeration_error:root_discovery_failed | `sed -n 236,262p` / `338,362p` + checker |
| fence MISSING/UNREADABLE candidate file — loud line + exit 3, NO receipt (NEW in r2) | `:785` `[ ! -r "$CANDIDATES_FILE" ]` · `:786` candidates file missing or unreadable · `:787` exit 3 | `sed -n 784,788p` + checker |
| fence empty repo set + `--repos` listing failure (behaviour line) | `:1173` NO_REPO_SET=1 · `:1204` exit 3 (replaces the `:1203` comment pin) | `sed -n 1202,1206p` + checker |
| fence `reason=` EMISSION sites (classify mode) | `:1266` no_repo_set · `:1273` census_unreadable · `:1277` census_unresolved · `:1311` git_missing · `:1316` not_root_attributed · `:1327` enumeration_failed · `:1329` root_discovery_failed | `grep -n 'reason='` + `sed -n 1240,1335p` + checker |
| fence empty-candidate-set token (both modes) | `:1416` HAS_ENUM_ERROR=1 · `:1417` stderr "candidates file is EMPTY - nothing was checked (refusing)" · `:1418` `# enumeration_error=empty_candidate_set` · `:1610` HAS_ENUM_ERROR=1 · `:1611` the same stderr line (actions-lines mode) | `sed -n 1400,1425p` / `1596,1621p` + checker |
| fence receipt — FIRST line + per-reason counter (NEW in r2) | `:1421` `# candidates=%s` · `:1423` refused_by_reason: | `sed -n 1419,1424p` + checker |
| fence digest + binding exit map | `:1229` CAND_SET_DIGEST="sha256: · `:1433` `# candidate-set-digest=%s` · `:1616` exit 3 · `:1618` exit 4 · `:1620` exit 0 | `grep -n 'exit [0-9]'`, `grep -n candidate-set-digest` + checker |
| detector measurement contract + exit | `scripts/maintenance/disk_inflight_detector.py:428` ``measurement: "ok"`` · `:429` 2 failure / refusal · `:442` a REAL read · `:444` "capture" · `:448` EVERY blind path · `:456` measurement != "ok" · `:646` EXIT_FAILURE = 2 | docstring `sed -n 418,470p` + checker |
| detector emissions | `:2932` def emit( · `:2950` payload.setdefault("measurement", "degraded") · `:2975` "measurement": "degraded" · `:3109` "measurement": "capture" · `:3283` "measurement": "ok", | `grep -n measurement` + section reads + checker |
| detector naive predicate (the trap) | `:3227` action_needed = bool( · `:3229` ) and not in_flight · `:3230` relay_needed = bool( | `sed -n 3218,3240p` + checker |
| wrapper NO-DB degraded contract | `scripts/maintenance/run_disk_inflight_detector.sh:196` == 'degraded' · `:197` NO-DB MODE | `sed -n 186,200p` + checker |
| readers | `agents/giter/skills-template/worktree-reclaim.md:462` UNKNOWN-IN-FLIGHT: refuse to act and report it as unknown-in-flight (held through latest's edit at :458 — re-read at the merged tip) · `agents/ari/skill-set.yaml:7` consumers MUST gate on · `agents/ari/skills-template/resource-threshold-response.md:41` not in_flight and not action_needed | full-line reads + checker |
| jq twin + naive predicates (DOCUMENTATION, never a control) | `tests/unit/test_disk_inflight_detector_degraded_measurement.py:49` are DOCUMENTATION · `:321` def sweep_may_proceed · `:329` def bare_truthiness_predicate · `:347` def jq_length_predicate · `:350` jq '.in_flight \| length == 0' · `:637` assert jq_length_predicate(sample) is True | `grep -n 'def \|jq'` + section reads + checker |
| guarding suites + skill + plan home (existence) | `tests/unit/test_disk_inflight_detector.py` · `tests/unit/test_disk_inflight_census_caller_contract.py` · `tests/unit/test_disk_sweep_fence.py` · `agents/maintenancer/skills-template/lane-disk-sweep.md` · `scripts/maintenance/run_disk_inflight_detector.sh` · `.agents/shared/planning/disk-cleanup-fence/README.md` | `ls` / `wc -l` + checker |
| pack registry (pack NAMES only — PACKS.md line numbers rot) | `.agents/tester/PACKS.md :: \`disk_sweep_fence_unit_test\`` · `:: \`disk_inflight_degraded_measurement_negative_control\`` | `grep -n` + checker (token) |

Pins NOT verified: **none** — 63/63 resolve; no UNVERIFIED mark was needed. Range cites: 16 occurrences in the document, every one with BOTH endpoints pinned.

**The control (round-2 state, 29 nodes).** Round-1 parser/resolver/non-vacuity/mutation legs unchanged in substance. Round 2 added: `EXPECTED_PIN_COUNT = 63` asserted with `==` (deleting OR adding a pin goes RED), `MIN_PINS = 63`, and the **M5** leg that deletes EVERY one of the 63 pins in memory one at a time and asserts the exact-count control AND the floor break per deletion (63/63 proven RED; no repo bytes touched). Registered as the gate-verifiable pack **`guideline_fail_closed_census_gate_pins_unit_test`** (PACKS.md block `sonic-guideline-census-gate-20261206` at line 1, house shape, additions-only).

**Fix-list confirmation — A through I (the re-report's item 7):**

- **A — DONE.** `git ls-remote` → `7f2aaf960` at merge time; `git merge --no-ff origin/latest` → `0084017f4` BEFORE any edit (PACKS.md was edited only afterwards, on the r2 branch, on top of latest's version). Every pin re-derived at the merged tip: 63, BAD=0. Base references rewritten in the guideline (Feature line, §9, §10) and in this file.
- **B — DONE.** Known risks (a) rewritten against the true tip with MEASURED numbers (83 passed with the outside-repo scratch root; 21F/62P without). The stale "route to the fence lane" line is gone.
- **C — DONE.** §2: one row per cause (five), each naming its own token; the unreadable-file case produces NO receipt (the receipt starts at `disk_sweep_fence.sh:1421`). §4's loud-line over-generalization fixed; `:786` cited.
- **D — DONE.** `:1203` dropped; `:1204` (`exit 3`) pinned; zero `1203` tokens remain in the document.
- **E — DONE.** `MIN_PINS = 63` + `EXPECTED_PIN_COUNT = 63` (`==`) + the M5 delete-any-single-pin leg (63/63 RED). Disclosed finding: a line shift is invisible to the count controls — the resolution legs catch it.
- **F — DONE.** §10 states the six range cites are endpoint-pinned-only and every atomic cite is a pin (measured: 16 range occurrences, both endpoints pinned; 55 distinct cites).
- **G — DONE.** PACKS.md block `sonic-guideline-census-gate-20261206` at the top in the house shape; row `guideline_fail_closed_census_gate_pins_unit_test`; census 29 measured at `a5f7496f6`; the exact invocation (per-variable scrub, `ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` explicit); the RED record; last-run date + tip; additions-only (13/0); the fence row byte-identical to base.
- **H — DONE.** The tester's gate record committed VERBATIM (`350cf9503`); sha256 before == committed blob `937964a1…`; not a byte edited.
- **I — DONE.** At the merged tip (overlay of the exact merged blobs in B's r2 worktree — disk-forced, no new checkout; blob identity verified: tip guideline blob == A r2's `b71e6c9c5` blob): RED-first **9F/20P** with the verbatim message; a NEW class (line shift `:1418` → `:1417`) → **2F/27P** with the diagnostic above; sha256 before `222c44b9…` == the merged-tip digest this lane measured, perturbed `b339c151…`, restored `222c44b9…`; GREEN 29 restored; B's worktree clean and its tip unchanged (`cfa1512a1`).

## What is UNTESTED

- **Module A r2:** docs-only; the control is the format authority.
- **Module B r2 / item I:** the anchor-altered and path-renamed mutation classes were NOT re-run on the REAL document by this lane's round-2 bounce — they were proven on the real document by the TESTER in round 1 (ari anchor → 2F/25P; detector beyond-EOF → 2F/25P; token → 2F/25P; path → 2F/25P; restore sha256 `95674c28…` == before). Round 2 added the **LINE-SHIFT** class on the real document at the merged tip (`:1418` → `:1417`, a VALID line whose anchor is absent) → 2F/27P. The beyond-EOF class was proven on the real document in round 1 by the author (`:1616` → `:99999`).
- **NEW FINDING (module B, disclosed):** the line-shift class is caught ONLY by the resolution legs (`test_every_register_pin_resolves_against_the_tree` + the M4 green control). The COUNT controls (`MIN_PINS` / `EXPECTED_PIN_COUNT`) stayed GREEN because the pin count is unchanged — so FIX 1's count control ALONE would not see a line shift; the resolution legs remain load-bearing. Count controls see delete/add; resolution controls see drift.
- **Not run:** the full `tests/unit` sweep (blast radius = one doc, one test, one PACKS block, one results file); the tester covered the 8 neighbouring disk suites in round 1 (base ≡ tip). No live-daemon boot, no release gate (no version bump; docs + test + registry).
- **The tester's gate record reflects the ROUND-1 tree** (`9cb1f04aa`: 27 nodes, 59 pins). It is committed VERBATIM by instruction (item H) — its numbers are NOT the round-2 numbers. The round-2 numbers are in this handoff and in the PACKS row (29 nodes, 63 pins, tip `a5f7496f6`).
- **Knowledge:** the ONE plan-open `explore()` timed out (anomaly `9c8f869d`); not retried per the leader's instruction. No stored-experience distillation rode into any brief; every pin came from source.

## Known risks

- **(a) REWRITTEN against the true tip (was stale in round 1).** The "21-red fence artefact" is FIXED on latest (`3e28c59be` / `8f61a1744`; the `disk_sweep_fence_unit_test` PACKS row now pins the pytest scratch root OUTSIDE the repo). **MEASURED by this lane at the merged tip `350cf9503`:** with `ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"` → **83 passed in 45.20 s**; WITHOUT it → **21 failed / 62 passed** (the artefact reproduces exactly: pytest's scratch under the worktree ⇒ the fence's D1 `repo_working_tree` clause refuses the test's own candidates, exit 4). Rule for anyone running that suite: run it ONLY in the PACKS row's run mode. The stale row text the tester flagged (`43f28a2d`) is not this commission's and was not edited.
- **(b) degraded S7** (`test_the_disk_fields_never_read_a_degraded_payload_clean`): **1 failed / 18 passed at the merged tip** — this host's disk sits at 98–100% (≥ the node's 90% assumption). Environment-coupled (anomaly `e3e6c157`), not fixed by latest, not this commission's.
- **Register coupling (intended):** line pins are exact-substring on exact lines of the fence, detector, wrapper, giter and ari files; any upstream edit there REDs the suite until the register is re-derived. PACKS.md is pinned by pack NAME only.
- **Count controls vs drift:** see the NEW FINDING above — a line shift is invisible to `MIN_PINS`/`EXPECTED_PIN_COUNT` and caught only by the resolution legs.
- **Strict grammar (fail-closed):** separator exactly ` :: `; malformed lines rejected.
- **§8 of the guideline:** the detector-consumer field refusal is not evidenced from the tree — do not read the ari/giter consumer contracts as field-proven.
- **`**Feature:**` line** names the base sha `7f2aaf960`, not a release — refresh it when the guideline lands in a release.
- **Base-move hazard:** latest moved once during this commission (`917c0bd52` → `7f2aaf960`). If it moves again before phase 3, merge it FIRST, re-run the pin test on the result, and re-derive any pin whose target moved (the giter skill did move once; `:462` held).
- **PACKS.md is a contended shared surface:** the block was added at the TOP (newest-first, additions-only 13/0). A phase-3 merge may conflict if another lane edits the top — resolve by keeping BOTH blocks newest-first, never by dropping a row.
- **Worktree lifecycle:** five CLOSE-CANDIDATE trees remain registered (`/home/nea/ensemble-src-wt-census-gate`, `…-doc`, `…-pins`, `…-doc-r2`, `…-pins-r2`). The Close Gate cannot run in phase 1 (G1: tips are not ancestors of `origin/latest` — nothing is pushed); they close in phase 3. The coder's disposable scratch trees were all removed (`git worktree remove`, no `--force`; registry grep 0). The tester's gate record is no longer untracked (committed verbatim).
- **Host disk:** 98–100% full during this round (1.2 G–6.4 G free, fluctuating; anomalies `fb8d1ab4` / `c5c13d47` filed by the coders). A new full checkout (~418 M) is at risk — the item-I evidence used an overlay of the exact merged blobs for that reason. `/tmp` holds ≈4.5 G of other lanes' scratch; not touched.
- **Conflicts / ordering:** none — every merge clean (disjoint file sets).

## How to verify

On a scratch worktree at the tip (never the main checkout, which is detached at the stale `bf4bfde6e`):

    git worktree add --detach <verify-wt> 350cf9503f07c46f8639441b4a3bb7ed2d9fb442     # or HEAD after this HANDOFF commit
    cd <verify-wt>

1. Pin test — MUST be GREEN (29 passed):

    env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" timeout 300 /home/nea/ensemble-src/.venv/bin/pytest tests/unit/test_guideline_fail_closed_census_gate_pins.py --tb=short -q -p no:cacheprovider

   (Never the `env -u POSTGRES_*` glob form — a silent no-op; pin `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` explicitly; the scratch root must be OUTSIDE the repo.)

2. RED-first (scratch/overlay copy only): move the guideline aside → rerun → **9 failed / 20 passed**, every Layer-2 node failing with `Failed: guideline absent: docs/guidelines/guideline-fail-closed-census-gate.md does not exist in this tree; the fail-closed census-gate pin register cannot be checked` (not a collection error). Restore; `sha256sum` of the guideline MUST print `222c44b9bae7d819deaf4e6eb6e35cb7211d06f3fcca117bcf563ddfc9f7682c`; rerun → 29 passed.

3. Mutation, LINE-SHIFT class (scratch/overlay copy only): change the register line `scripts/maintenance/disk_sweep_fence.sh:1418 :: # enumeration_error=empty_candidate_set` so `:1418` reads `:1417` (exactly one occurrence; leave the prose and the separate `:1417` pin alone). Rerun → **2 failed / 27 passed**; diagnostic `scripts/maintenance/disk_sweep_fence.sh:1417 anchor not on that line (expected '# enumeration_error=empty_candidate_set'): …` with context "1 of 63 pinned locations stopped resolving" (failed nodes: `test_every_register_pin_resolves_against_the_tree`, `test_M4_unperturbed_register_is_green_control`). Restore with `git checkout -- <that file>`; sha256 == `222c44b9…` (the perturbed file's sha256 was `b339c1514306a0a3dd717d6b1b99338f574e86e3f4e46645a8341acde77c8645`); rerun → 29 passed.

4. Delete-any-pin: in-suite (M5) — part of the 29; 63/63 pins proven RED in memory.

5. Template: `grep -c '^## ' docs/guidelines/guideline-fail-closed-census-gate.md` → `10`, in order 1 Purpose … 10 Source-of-truth pointers; `grep -c '917c0bd52' …` → `0`; `grep -n 'v0\.[0-9]\+\.[0-9]\+' …` → none.

6. Register: 63 non-`#` lines between `<!-- pin-register: begin -->` and `<!-- pin-register: end -->`; all resolve (step 1 proves it).

7. Range: `git log --oneline 7f2aaf960c41d6cd0fc3c9a05d8340c78f29c759..HEAD` (12 commits + this HANDOFF commit); `git diff --stat 7f2aaf960..HEAD` → 5 files.

8. PACKS: `head -1 .agents/tester/PACKS.md` → `<!-- sonic-guideline-census-gate-20261206-begin -->`; `grep -c '`guideline_fail_closed_census_gate_pins_unit_test`' .agents/tester/PACKS.md` → `1`; the `disk_sweep_fence_unit_test` row byte-identical to `7f2aaf960`'s (`cmp` of the extracted rows; 14257 bytes).

9. Gate record: `git show HEAD:.agents/tester/RESULTS/sonic-census-gate-results.md | sha256sum` → `937964a1399d3a42e53e9e0fcd4f3a9ae4915b9cb7c08cff67cb80f3bcc1f901`.

10. Fence suite in the PACKS run mode (with the outside-repo scratch root) → **83 passed**; without it → **21 failed / 62 passed** (the artefact). Caller-contract suite → **11 passed**.

## Bash-raises used

none — the longest single command was the fence-suite run (40–45 s) inside a 600 s-capped call; worktree adds ran under a 300 s cap. No `proc` raise, no leader raise.

## Complexity self-assessment

**LOW** (verdict at §2.5 before the round-1 dispatch; unchanged for round 2). Round 2 was a one-file doctrine revision plus a two-file control/registry change, disjoint by construction; the register grammar (exactly 63) was the only coupling and held (A's register parses in B's control: 63, 0 errors). Both modules self-rated low. No handover raised; no override applied.
