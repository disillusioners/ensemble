# HANDOFF — guideline-fail-closed-census-gate (sonic commission, PHASE 1: BUILD ONLY)

**Lane:** sonic-developer · **Commission:** write the missing `docs/guidelines/guideline-fail-closed-census-gate.md` with every pin re-derived at `origin/latest`.
**Base (re-verified via `git ls-remote origin refs/heads/latest`):** `917c0bd520a6c880df36acf9b15cca76a8074b07`.
**Feature branch:** `sonic/guideline-fail-closed-census-gate` · **Integration tip (after both module merges):** `8172fda0648c0b9754a5a89a634339bc78cbd360`.
**Diff range:** `917c0bd52..8172fda06` = 2 files, +1061, 0 deletions (this HANDOFF commit sits on top of that tip).
**Phase boundary honoured:** NO merge into `latest`, NO push, NO tag, NO stage, NO promote, NO version bump — the `--no-ff` merge into `latest` + push wait for the independent reviewer and the fresh tester.
**Authored:** 2026-12-06T14:40Z.

## Files touched across modules

- **Module A `census-gate-doc`** — branch `sonic/mod-census-gate-doc @ 28ab62cad`, merged `--no-ff` as `b9e0382ab` (slot 1):
  `docs/guidelines/guideline-fail-closed-census-gate.md` — NEW, +418.
- **Module B `census-gate-pins`** — branch `sonic/mod-census-gate-pins @ d1bd4fe63`, merged `--no-ff` as `8172fda06` (slot 2):
  `tests/unit/test_guideline_fail_closed_census_gate_pins.py` — NEW, +643, 27 nodes.
- **Integration (this lane's ONE file write):** `.agents/shared/planning/sonic-team/guideline-fail-closed-census-gate/HANDOFF.md` — this file.
- **UNION vs base:** 2 files before this commit (one doc, one test), 3 after. `agents/` untouched (in particular `agents/maintenancer/skills-template/lane-disk-sweep.md` — owned by job `2d66d40b`, NOT edited, pointer only). `git merge` produced ZERO conflicts (disjoint file sets).

## What changed

A docs-only doctrine plus the control that keeps it honest. No runtime code, fence, detector, skill or config changed; zero behaviour change to anything that runs.

**The guideline** (TEMPLATE.md skeleton at base — all TEN `##` sections present, in template order, `**Status:**` draft, `**Audience:**` both, `**Feature:**` names the base sha and NOT a release). It encodes the eight-point doctrine: (1) a census guarding a destructive action may CLEAR only when it actually read the population — a census failure is a DISTINCT TOKEN, an unreadable ledger ⇒ refuse + report UNKNOWN-IN-FLIGHT; (2) the instrument is asymmetric — default on any doubt is REFUSED, never OK; (3) consumers branch on the POSITIVE token — no field asserts a clean reading (`not in_flight and not action_needed` is fooled: `not None → True`); (4) a jq twin is DOCUMENTATION, not a control; (5) the fence's exit codes are BINDING — non-zero ⇒ delete nothing; empty candidate set = `enumeration_error=empty_candidate_set` + exit 3 + a loud stderr line; (6) the receipt's `# candidate-set-digest=sha256:…` line is the reader-layer proof of "saw exactly this set"; (7) assert the POSITIVE refusal text, never an exclusion-only absence; (8) an unrun probe is an open risk, not a pass. §1 states the weekly sweep is FENCE-ONLY and never invokes the detector, with the POK pointer `sweep-path-01-weekly-sweep-fence-only` (re-verified ACTIVE 2026-12-06 via pok_query: status active, not disputed). §8 marks the detector-consumer FIELD refusal as NOT evidenced from the tree. §9 carries the honest gap line.

**The pin register** (§10 of the guideline, between `<!-- pin-register: begin -->` / `<!-- pin-register: end -->`, 59 pins = 51 line-pins + 6 existence + 2 pack-name tokens). Every pin was derived by THIS lane from source at base BEFORE any brief, and verified mechanically (a python checker read each pinned line and asserted the anchor substring; first pass caught 5 off-by-one anchors, corrected; final pass BAD=0). Re-verified from the shipped doc: byte-identical to the brief, 0 unresolved; 45 distinct prose `file:line` cites, 0 uncovered by a register pin. Verification per group (command: the checker above; read: `sed -n`/`grep -n` at the listed line):

| Group | Pins (path:line :: anchor) | How verified |
|---|---|---|
| fence doctrine header | `disk_sweep_fence.sh:25` DEFAULT…REFUSED · `:36` FAIL-CLOSED · `:102` enumeration error (exit 3), never exit 0 | header read + checker |
| fence HELP-text enum (documented, NOT an emission site) | `:253` enumeration_error=empty_candidate_set · `:351` enumeration_error:root_discovery_failed (last of the documented reason list) | `sed -n 236,262p` / `338,362p` + checker |
| fence unreadable census / empty repo set | `:785` `[ ! -r "$CANDIDATES_FILE" ]` · `:1173` NO_REPO_SET=1 · `:1203` --repos must not exit 0 | `sed -n 770,790p` / `1160,1210p` + checker |
| fence `reason=` EMISSION sites (classify mode) | `:1266` no_repo_set · `:1273` census_unreadable · `:1277` census_unresolved · `:1311` git_missing · `:1316` not_root_attributed · `:1327` enumeration_failed · `:1329` root_discovery_failed | `grep -n 'reason='` (25 hits) + `sed -n 1240,1335p` + checker |
| fence empty-candidate-set token (both modes) | `:1416` HAS_ENUM_ERROR=1 · `:1417` stderr "candidates file is EMPTY - nothing was checked (refusing)" · `:1418` `# enumeration_error=empty_candidate_set` · `:1610` HAS_ENUM_ERROR=1 · `:1611` stderr line | `sed -n 1400,1425p` / `1596,1621p` + checker |
| fence digest + binding exit map | `:1229` CAND_SET_DIGEST="sha256: · `:1433` `# candidate-set-digest=%s` · `:1616` exit 3 · `:1618` exit 4 · `:1620` exit 0 | `grep -n 'exit [0-9]'`, `grep -n candidate-set-digest` + checker |
| detector measurement contract + exit | `disk_inflight_detector.py:428` ``measurement: "ok"`` · `:429` 2 failure / refusal · `:442` a REAL read · `:444` "capture" · `:448` EVERY blind path · `:456` measurement != "ok" · `:646` EXIT_FAILURE = 2 | docstring `sed -n 418,470p` + checker |
| detector emissions | `:2932` def emit( · `:2950` payload.setdefault("measurement", "degraded") · `:2975` "measurement": "degraded" · `:3109` "measurement": "capture" · `:3283` "measurement": "ok", | `grep -n measurement` + `sed -n 2936,2955p` / `3278,3290p` / `3104,3112p` + checker |
| detector naive predicate (the trap) | `:3227` action_needed = bool( · `:3229` ) and not in_flight · `:3230` relay_needed = bool( | `sed -n 3218,3240p` + checker |
| wrapper NO-DB degraded contract | `run_disk_inflight_detector.sh:196` == 'degraded' · `:197` NO-DB MODE | `sed -n 186,200p` + checker |
| readers | `agents/giter/skills-template/worktree-reclaim.md:462` UNKNOWN-IN-FLIGHT: refuse to act… · `agents/ari/skill-set.yaml:7` consumers MUST gate on · `agents/ari/skills-template/resource-threshold-response.md:41` not in_flight and not action_needed | `grep -n` full-line read + checker |
| jq twin + naive predicates (documentation, not control) | `tests/unit/test_disk_inflight_detector_degraded_measurement.py:49` are DOCUMENTATION · `:321` def sweep_may_proceed · `:329` def bare_truthiness_predicate · `:347` def jq_length_predicate · `:350` jq '.in_flight \| length == 0' · `:637` assert jq_length_predicate(sample) is True | `grep -n 'def \|jq'` + `sed -n 36,52p` / `345,358p` / `628,640p` + checker |
| guarding suites + skill + plan home (existence) | `tests/unit/test_disk_inflight_detector.py` · `tests/unit/test_disk_inflight_census_caller_contract.py` · `tests/unit/test_disk_sweep_fence.py` · `agents/maintenancer/skills-template/lane-disk-sweep.md` · `scripts/maintenance/run_disk_inflight_detector.sh` · `.agents/shared/planning/disk-cleanup-fence/README.md` | `wc -l` / `ls` + checker |
| pack registry (pack NAMES only — PACKS.md line numbers rot) | `.agents/tester/PACKS.md :: \`disk_sweep_fence_unit_test\`` (row :75 at base) · `:: \`disk_inflight_degraded_measurement_negative_control\`` (row :286 at base) | `grep -n` + checker (token) |

Pins NOT verified: **none** — zero dropped, zero altered, zero renumbered; no UNVERIFIED marks were needed.

**The control** (`tests/unit/test_guideline_fail_closed_census_gate_pins.py`): pure parser for the register block (line / token / existence pins, exact ` :: ` separator, `#` comments skipped and uncounted, malformed lines rejected) + pure resolver (line beyond EOF fails, anchor must sit ON that line, token anywhere in the file, file must exist; absolute / `..` / root-escaping paths REJECTED), resolved against `Path(__file__).resolve().parents[2]`. Non-vacuity: `MIN_PINS = 30` floor plus in-suite assertions that deliberately bogus pins are rejected (missing path, `..`, absolute, beyond EOF, anchor off its line, malformed lines). Mutation legs MS1–MS4 (synthetic, always run) and M1–M4 (real register, in-memory perturbations only — no repo bytes touched).

## What is UNTESTED

- **Module A:** docs-only — no runtime test applies; the register's correctness is carried by module B's checker (which is the authoritative format test).
- **Module B:** the anchor-altered and path-renamed mutation legs were NOT re-run against the REAL document this round (they are proven in-suite as in-memory perturbations M2/M3 and as synthetic MS2/MS3; the LINE-SHIFT leg IS proven on the real document — see below). No full-suite regression sweep was run (v0.32.x unit suite untouched; the change is two additive files).
- **Integration seams:** the pin test WAS run on the merged tree (GREEN, 27 passed in 1.68s) — covered. Of the three guarding suites the guideline cites, run on the merged tree: caller-contract **11 passed**; fence suite **21 failed / 62 passed** and degraded negative control **1 failed / 18 passed** are PRE-EXISTING at base (control run at base+doc-only gave identical counts) — NOT seams of this merge, but see Known risks. The guideline's §8 detector-consumer field refusal is unevidenced (the guideline says so itself).
- **Gate registration:** the new test is NOT registered in `.agents/tester/PACKS.md` (shared surface; single-file module) — it is therefore UNGATED by the CI sweeps until a row is registered (precedent: `test_ari_pm_terminology_pins.py` is likewise ungated). Suggested row invocation is in How to verify.
- **Knowledge:** the ONE plan-open `explore()` TIMED OUT (300s; anomaly `9c8f869d`) and the one-call bound forbids a retry — NO stored-experience distillation rode into the briefs; nothing from the knowledge base was applied or tested.

## Known risks

- **Pre-existing REDs in two cited guarding suites (not this commission's):** (a) `tests/unit/test_disk_sweep_fence.py` is RED whenever pytest runs inside a linked worktree — its scratch candidates live under the checkout, so the fence's D1 `repo_working_tree` walk-up finds the enclosing `.git` entry and refuses (exit 4; `assert 4 == 0`); 21 failed / 62 passed, identical at base and merged (anomaly `235952d4`, major). (b) `test_disk_inflight_detector_degraded_measurement.py::test_the_disk_fields_never_read_a_degraded_payload_clean` asserts the host disk is < 90% (this host: 94.7%) — 1 failed / 18 passed, identical at base and merged (anomaly `e3e6c157`, minor). Consequence for THIS guideline: running §5's probe commands verbatim on this host shows those reds; the guideline's own pins stay GREEN. Route to the fence / detector lane — not fixed here (not mine to author).
- **Register coupling (intended):** line pins are exact-substring on exact lines of the fence, detector, wrapper, giter and ari files; any upstream edit there REDs the pin suite until the register is re-derived. PACKS.md is pinned by pack NAME only, by design.
- **Strict grammar (fail-closed):** separator must be exactly ` :: `; a path side containing `::`, a non-integer line, line 0, two blocks or an unterminated block are rejected as malformed. A future register edit that breaks the grammar REDs the suite rather than passing silently.
- **`MIN_PINS = 30` floor** vs 59 shipped: a legitimately smaller register (< 30) REDs by design — the floor must be lowered consciously.
- **§8 of the guideline:** the detector-consumer field refusal is not evidenced from the tree — do not read the ari/giter consumer contracts as field-proven.
- **`**Feature:**` line** names the base sha, not a release — correct for a no-bump commission; refresh it when the guideline lands in a release.
- **Worktree lifecycle:** three CLOSE-CANDIDATE trees remain registered (`/home/nea/ensemble-src-wt-census-gate`, `…-census-gate-doc`, `…-census-gate-pins`); the Close Gate cannot run in phase 1 (G1: their tips are not ancestors of `origin/latest` — nothing is pushed). They stay for the reviewer/tester revision loop and close in phase 3. The coder's two disposable scratch trees were removed (`git worktree remove`, no `--force`, rc=0; registry grep 0).
- **Conflicts / ordering:** none — disjoint file sets; both merges clean.

## How to verify

On a scratch worktree at the integration tip (never the main checkout, which is detached at the stale `bf4bfde6e`):

    git worktree add --detach <verify-wt> 8172fda0648c0b9754a5a89a634339bc78cbd360
    cd <verify-wt>

1. Pin test — MUST be GREEN (27 passed):

    env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 timeout 300 /home/nea/ensemble-src/.venv/bin/pytest tests/unit/test_guideline_fail_closed_census_gate_pins.py --tb=short -q -p no:cacheprovider

   (Never the `env -u POSTGRES_*` glob form — silent no-op; pin `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` explicitly.)

2. RED-first (scratch copy only): `rm docs/guidelines/guideline-fail-closed-census-gate.md` → rerun → 7 failed, 20 passed, message "guideline absent: … does not exist in this tree" (not a collection error). `git checkout -- docs/guidelines/guideline-fail-closed-census-gate.md`.

3. Real-document mutation (scratch copy only):

    sed -i 's#disk_sweep_fence.sh:1616 :: exit 3#disk_sweep_fence.sh:99999 :: exit 3#' docs/guidelines/guideline-fail-closed-census-gate.md

   → rerun → 2 failed, 25 passed; diagnostic `scripts/maintenance/disk_sweep_fence.sh:99999 beyond EOF (file has 1621 lines)`; context "1 of 59 pinned locations stopped resolving". Restore with `git checkout -- <that file>`; `sha256sum` MUST print `95674c282a3cdd0bef0b759225907dd37c6ab861647886d9dc3541ee732a1c4f`; rerun → 27 passed.

4. Template coverage: `grep -c '^## ' docs/guidelines/guideline-fail-closed-census-gate.md` → `10`; `grep '^## ' …` lists 1 Purpose … 10 Source-of-truth pointers in order. No `vX.Y.Z` token: `grep -n 'v0\.[0-9]\+\.[0-9]\+' …` → none.

5. Register integrity from the doc: extract the block between the two marker lines; count non-`#` lines → 59; resolve each (the test does this).

6. Range: `git log --oneline 917c0bd52..HEAD` (4 commits + this HANDOFF) and `git diff --stat 917c0bd52..HEAD` → only the two files + this HANDOFF.

7. Caller-contract suite (expected GREEN, 11 passed): same invocation on `tests/unit/test_disk_inflight_census_caller_contract.py`.

8. Suggested PACKS row (leader's call — the registry is shared by BOTH teams): pack `guideline_fail_closed_census_gate_pins_unit_test`, invocation = step 1's command, scope = `tests/unit/test_guideline_fail_closed_census_gate_pins.py` (27 nodes).

## Bash-raises used

none — every command ran under the default 600 s cap (longest single command: the fence-suite control runs, 41–52 s inside a 600 s-capped call; worktree adds under a 300 s cap). No `proc` raise, no leader raise.

## Complexity self-assessment

**LOW** (verdict at §2.5, BEFORE dispatch). Two disjoint files; zero source / behaviour / migration change; the only coupling was the frozen register grammar, specified byte-exactly in both briefs and proven compatible (module A's register parses in module B's checker: 59 pins, 0 parse errors, 0 unresolved). Module B self-assessed its own module medium (strict grammar + mutation legs); the commission band stays LOW. No handover raised, no override applied.
