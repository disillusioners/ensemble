# HANDOFF — sonic-team `disk-watchdog-reclaim-fix` — R2 (fix attempt 1) — v0.32.147 (stage-only, NO promote)

HANDOFF_PATH = .agents/shared/planning/sonic-team/disk-watchdog-reclaim-fix/HANDOFF.md
ABS_PATH     = /home/nea/ensemble-src-wt-dwr-r2-integrate/.agents/shared/planning/sonic-team/disk-watchdog-reclaim-fix/HANDOFF.md
BASE         = dac9308ba0f5f1de0a6e51b581400cbedf5a86f6   (= origin/latest = the PUSHED v0.32.146 tip — never re-cut)
BRANCH       = feature/dwr-r2-integrate
TIP (code)   = e8b940702b2bef75cea597aad64e1635f2ac58be   (the HANDOFF commit that follows it is DOC-ONLY)
DIFF RANGE   = dac9308ba..e8b940702 — 12 files, +572 / −13
VERSION      = 0.32.147 (daemon/__init__.py:3, pyproject.toml:3, uv.lock:482, tests/test_api.py:231 — all four agree)
MERGES       = slots 1,2,3,4 — FOUR `merge --no-ff`, ZERO conflicts
MODULES      = B' fb8b7b3db · D' acbfa856c · E' 6cd72aac6 · F' 81d4b6d94
COMPLEXITY   = medium (unchanged from R1; no handover was raised)
ARM STATE    = UNCHANGED — `ENSEMBLE_DISK_WATCHDOG_ENABLED=false` stays at the boot env. STILL A CODE FIX, NOT THE RE-ARM.

VERDICTS ON THE R1 TIP (dac9308ba) — and the disposition of every finding

**REVIEW: NEEDS-REVISION** — sonic-reviewer `9d6ed661`, scope `f3a8cb931..dac9308ba` (23 files; the HANDOFF read
in full, all 7 sections present; every claim checked by `git show/diff/grep` and byte reconstruction, no pytest).
**TEST: FAIL** — sonic-tester `9e2b853e`: "the merged BEHAVIOUR is correct on every named clause (all five T3
clauses verified by direct call), but the brief's REQUIRED M3 sensitivity leg cannot go RED — T3's
`bytes_archived`-alone → 0 clause has NO acceptance node anywhere in the tree, so the whole scoped suite is blind
to it … this is an EVIDENCE failure, not a behavioural one."

| # | finding (verbatim where quoted) | owner | resolution in R2 |
|---|---|---|---|
| B1 | "The (c) credit split has ZERO producers, and three operator-facing texts claim otherwise." The lane skill still mandates the legacy keys (:130,:154); the FROZEN PD-4a schema is untouched; the only script producer emits legacy. "HANDOFF Known risk 1 … is FALSE … CHANGELOG … is FALSE against the merged tree." | B' (F3) + E' (F1) + this HANDOFF (F2) | **F3** — the lane skill now PRODUCES the split (one grammar line inside the ADDED block; the legacy mandate marked VOID/superseded). **F1** — the v0.32.146 CHANGELOG bullet corrected IN PLACE with a `(Corrected in v0.32.147.)` marker. **F2** — Known risk 1 and 13(b) of this document state the truth and name the grammar half as an OPEN leader-owned follow-up. |
| A | "RULING: legacy-only → credit verbatim (fail-open) is ACCEPTABLE for THIS release; do NOT fail-close." | D' | **HONOURED** — legacy-only stays fail-open, credited verbatim; the docstring records the ruling and its reason; the CHANGELOG states it. |
| E | "the shared `V1_3_2_LEGITIMATE_AMENDMENTS` (now 9) lost its EXACT-LENGTH assert … Test name/docstring/messages still say v1.3.2." | B' (F4) | **FIXED** — `assert len(V1_3_2_LEGITIMATE_AMENDMENTS) == 9` restored inside `test_v1_3_1_lineage_preserved_minus_named_exemptions`; the test is retitled `test_strict_superset_of_v1_3_3` (name, docstring, messages). |
| B, C, D, F, G | "VERIFIED" (2026-12-10 block byte-identical; the class script's 4 hunks; the version string; auto_load unchanged; the schedule-fire token-stream) | — | **CARRIED UNCHANGED** — no R2 edit touches any of them. |
| T3/M3 | "the FIFTH — `bytes_archived` ALONE must credit 0 — is exercised by NO shipped test anywhere in the tree, so the mutation `return int(archived)` … is a SURVIVING MUTANT against the whole shipped scoped suite." | D' (F5) | **FIXED** — shipped node `test_parse_archived_only_is_never_credited` (JSON + prose tiers), MUTANT-PROVEN at the tip (the planted mutant REDS it: `assert (500, []) == (0, [])`). |
| M1, M2, M4, M5a/b, M6 | the other five mutants — all discriminate | — | **CARRIED** — re-measured at the tip by the carried pack: all six mutants still discriminate (LEG 1 = 119 shipped nodes GREEN). |
| F1–F6 (leader) | the commission's fix list | B' / D' / E' / F' | all six applied; each fix's resolution is recorded under "What changed" below. |
| — | the two OUT-OF-SCOPE reds the tester flagged (`test_persona_neutrality`, `test_phase8_docs_gate`) | — | proven INHERITED: identical failures at the base and at this tip (Known risks 11). |

## Files touched across modules

Read from git (`git diff --name-only dac9308ba..e8b940702`) = **12 files**. Every module stayed inside its
declared DISJOINT file set — that is why all four merges were conflict-free.

- **Module B' — `reclaim-same-fs-retired` (R2)** (`fix/dwr-r2-b-samefs` @ `fb8b7b3db`, slot 1) — F3 + F4:
  - `agents/maintenancer/skills-template/lane-disk-sweep.md` (+2, −0 — purely additive inside the ADDED block)
  - `tests/unit/test_resource_threshold_response_revision.py`
- **Module D' — `lane-credit-split` (R2)** (`fix/dwr-r2-d-credit` @ `acbfa856c`, slot 2) — F5 + the semantics doc:
  - `daemon/services/disk_watchdog/lane_state.py` (+24, −0 — one hunk, inside the MODULE DOCSTRING only)
  - `tests/unit/services/disk_watchdog/test_lane_state.py` (+19, −0)
- **Module E' — `release-vehicle` (R2)** (`fix/dwr-r2-e-release` @ `6cd72aac6`, slot 3) — F1 + the vehicle:
  - `CHANGELOG.md` · `daemon/__init__.py` · `pyproject.toml` · `uv.lock` · `tests/test_api.py`
- **Module F' — `test-assets` (R2)** (`fix/dwr-r2-f-assets` @ `81d4b6d94`, slot 4) — F6:
  - `test/packs/sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh` (NEW, mode 100755)
  - `.agents/tester/RESULTS/sonic-disk-watchdog-reclaim-fix-results.md` (NEW)
  - `.agents/tester/PACKS.md` (+10, −0 — one block, the prior first block unmoved)

## What changed

**R1's content is IN this tree and unchanged** — the same-filesystem reclaim retirement, the owner-tap
measured-size floor, the lane credit split, the two wording corrections, the v0.32.146 vehicle. R2 changed FOUR
things on top of it, and nothing else.

**1. The CHANGELOG now tells the truth about the (c) split (F1).** The v0.32.146 bullet claimed "the PD-4a lane
report is split into deleted bytes and archived bytes" — FALSE against that merged tree: the CLASSIFIER was
split-ready, but NO producer emitted the split (the PD-4a schema is FROZEN, and the producer grammar lands
only here). That bullet is corrected IN PLACE with a visible `(Corrected in v0.32.147.)` marker; the pushed
`v0.32.146` tag is NOT re-cut (house rule) — the trunk CHANGELOG.md is corrected, the tag still carries the old
wording. The corrected bullet states: the classifier is split-ready; no producer emits the split yet; a
legacy-only report is credited VERBATIM and stays UNCORROBORATED — deliberately FAIL-OPEN; the credit
behaviour is UNCHANGED for every existing producer; the measured free-space delta was considered and declined
(this volume oscillates across the cap within minutes, so a plain `min(claimed, measured)` would manufacture
false no-ops).

**2. The lane skill now PRODUCES the split (F3) — the (c) companion's producer half.** One grammar line inside the
existing `BEGIN ADDED 2026-12-25` block of `agents/maintenancer/skills-template/lane-disk-sweep.md`: report
`bytes_deleted` AND `bytes_archived` (0 is a VALUE, never an omission) ALONGSIDE `bytes_reclaimed`; DEFINE
`bytes_reclaimed` = deleted + archived (the INCLUSIVE SUM); and the legacy-keys-only mandate earlier in the
same file (the `- metrics carries BOTH bytes_reclaimed AND inodes_reclaimed` bullet and the `df`-before/after
sentence) is hereby marked VOID/superseded. Pin-safe by construction: the marker-integrity chain strips that
whole block BY NAME, so the recovered v1.1.0 row is unchanged (23,563 B / sha256 `b7a23d94…`) and the file diff
is **+2 / −0** — the ported prose and the 2026-12-01/03/10 blocks are byte-untouched.

**3. The archived-only clause is now PINNED (F5) — the tester's EVIDENCE gap closed.** `bytes_archived` alone must
credit ZERO and was exercised by NO shipped test: the mutation `return int(archived)` in `_credit_from_values`
SURVIVED the whole scoped suite (the failure-set digest was byte-identical with the mutant applied). A shipped
node `test_parse_archived_only_is_never_credited` now pins it in the JSON and the prose tiers, and it is
MUTANT-PROVEN.

**4. The credit semantics are documented where the code lives.** The `lane_state.py` module docstring now records
the hazards the rule rests on: **INCLUSIVE vs DELTA** (the classifier credits `bytes_reclaimed − bytes_archived`,
correct only if `bytes_reclaimed` is INCLUSIVE — the lane's own `df`-before/after measurement is a free-space
DELTA in which a same-filesystem move contributes 0, so a producer reporting a DELTA and also reporting
`bytes_archived` would be UNDER-credited, fail-closed into the anti-runaway backoff); **df vs SUM** (the df delta
measures what was FREED, the sum measures what was TOUCHED — the two differ exactly for a same-filesystem move:
0 freed, full size touched); **FAIL-OPEN on legacy** (leader ruling A, verbatim in substance); and the **PD-4a
schema itself is FROZEN** with the split's producer grammar an OPEN leader-owned follow-up. The parser,
`_credit_from_values` and `classify_outcome` are byte-for-byte unchanged.

**5. The revision pin regained its exact-length assert and its title (F4).** `assert len(V1_3_2_LEGITIMATE_AMENDMENTS) == 9`
now sits inside `test_v1_3_1_lineage_preserved_minus_named_exemptions` (the test that CONSUMES the shared list
while its docstring claims "EXACT length"), and `test_strict_superset_of_v1_3_2` is retitled to
`test_strict_superset_of_v1_3_3` in its name, docstring and assertion messages.

**6. The tester assets are carried (F6).** The sonic tester's mutation-sensitivity gate pack, its RESULTS record
and its PACKS.md block are now IN the tree, byte-identical (pack sha256 `d7c9c80e…`, mode 100755; RESULTS
`de250dd5…`; the PACKS.md block `dd5ab34d…` = the source's lines 1-10, inserted at the TOP of a NEWEST-FIRST
ledger; +10 / −0, no other block touched). The source files in the MAIN CHECKOUT were READ, never staged,
never committed.

**7. The vehicle.** Version 0.32.146 → 0.32.147 at the four sites; the `## [v0.32.147]` entry sits above
`## [v0.32.146]`.

## What is UNTESTED

- **The live skill re-seed.** The seed service re-seeds a `skill_bank` row only when the MANIFEST version is
  strictly higher. The lane skill's manifest version was NOT bumped in R2 (the F3 line is body-only, inside the
  ADDED block), so the NEW producer grammar reaches the live agent only at the next manifest version bump — the
  grammar is IN THE TREE but NOT YET IN THE LIVE ROW. NOT verified here (a daemon restart is out of this lane).
  **This is the honest limit of F3 in this release: the grammar exists, the live row does not yet carry it.**
- **No producer adopts the split yet.** The only script producer (`scripts/maintenance/disk_class_ephemeral.py`)
  still emits the legacy keys, and the PD-4a schema is frozen — so the split is still UNEXERCISED end to end.
- **End-to-end reclaim-lane behaviour on the real volume.** No reclaim was executed, no candidate deleted, no lane
  dispatched, no owner notified. The pins prove the INSTRUCTION and the CLASSIFIER, not a lane that frees bytes.
- **The (c) credit split at the settle call site.** Parser-level only; no real PD-4a envelope flowed through
  `service._settle_completed_lane` → `classify_outcome` → `record_outcome`.
- **The fenced-block and embedded-object tiers are not separately asserted** with an archived-only report (they
  share the branch that the mutation kills) — a stated limit of the F5 node.
- **The stage and the promote.** The stage is a build; the promote is the OPERATOR's ceremony and was NOT done.
- **`deleted_open.py`** was read and deliberately left untouched (Known risks 5) — no leg exercises it.

## Known risks

1. **The (c) decision and its two residuals, named.** Shape (i) (bound the credit by the MEASURED free-space
   delta) stays **DECLINED** — the volume oscillates across the cap within minutes, so `min(claimed, measured)`
   would manufacture false no-ops and DOUBLE the anti-runaway backoff. Shape (ii) is ADOPTED and now has a
   PRODUCER GRAMMAR (F3). **Residual 1:** a legacy-only report is still credited VERBATIM and remains
   UNCORROBORATED — deliberately FAIL-OPEN per the leader's ruling A (fail-closing would classify every
   productive lane as a no-op and drive the backoff). **Residual 2 (the grammar follow-up, LEADER-OWNED):** the
   PD-4a schema itself is FROZEN (`.agents/shared/planning/maintenance-system/decisions.md:39-46`) — the split
   is stated in the LANE's own skill only; a schema-level change (and the script producer
   `scripts/maintenance/disk_class_ephemeral.py`, which still emits the legacy keys) is an OPEN follow-up, NOT
   fixed here. The F3 line defines `bytes_reclaimed` as the INCLUSIVE SUM precisely so that a future producer
   cannot under-credit itself; the inclusive-vs-delta semantics MUST be pinned in the schema before any
   producer adopts `bytes_archived`.
2. **The df-vs-sum AMBIGUITY, named.** The df delta measures what was FREED; the sum measures what was TOUCHED.
   The two differ exactly for a same-filesystem move (0 freed, full size touched). The lane's weekly procedure
   still measures with `df` before/after, so a future producer that reports a df DELTA alongside
   `bytes_archived` would be UNDER-credited. The F3 grammar forbids that by definition (inclusive sum) — but the
   SCHEMA still has to say it.
3. **The lane skill's manifest version was not bumped in R2**, so the live `skill_bank` row does not yet carry the
   F3 grammar (see What is UNTESTED). The next manifest bump carries it.
4. **The v0.32.146 tag is IMMUTABLE and carries the false wording.** Its CHANGELOG bullet was corrected IN PLACE
   in the trunk only; the pushed tag still says "the PD-4a lane report is split". **v0.32.146 is SUPERSEDED** by
   this vehicle and must never be promoted — its stage tree is reported as a stray (see the release report) and
   stays registered, G3-protected, until the ceremony/reclaim lane disposes of it.
5. **`deleted_open.py` was NOT touched** — its `size_exact` is a /proc fd-size concept (no `floor_bytes` in that
   module), so the owner-tap floor-bypass defect is not present there.
6. **The busy-status triplication is CARRIED** (not fixed here): the busy status set is still duplicated in
   `owner_tap.py`, `alerts.py` and `schedule_fire_notify.py`; `daemon/constants.py` is SHA256-sealed.
7. **F2 is OPEN BY DESIGN.** No `--f2-verified-closed` attestation was produced, implied or fabricated.
8. **The watchdog stays DISABLED.** `ENSEMBLE_DISK_WATCHDOG_ENABLED=false` is unchanged and no code change flips
   the arm default. THIS CUT IS THE ENABLER, NOT THE ENABLEMENT — re-arming before the promote of this vehicle
   brings the notice storm back.
9. **Stage-only.** NOT promoted; the live daemon still carries the pre-fix code; `releases/current` untouched.
10. **PACK HYGIENE DEFECT (anomaly 7157392a, minor; recorded, NOT fixed here).** Every successful run of the
    carried pack leaves a STALE prunable worktree registration in the shared git registry: its `worktree remove`
    is refused because the pack mints an untracked pack-owned pin into the mutant tree, and the `|| true` swallows
    the refusal. The one-line fix belongs in the pack (`worktree remove --force`); the carry fence made the pack
    byte-identical, so it was NOT applied here. Each run's stale registration was pruned; the count of
    registrations is reported in the release report.
11. **The two OUT-OF-SCOPE reds are proven INHERITED, not chased:** `tests/unit/test_persona_neutrality.py::test_the_shipped_trees_carry_no_persona_lore_titles`
    and `tests/test_phase8_docs_gate.py::test_changelog_has_unreleased_section_naming_commission` fail IDENTICALLY
    at the base `dac9308ba` and at this tip (measured: 2 failed / 11 passed on both legs). The CHANGELOG's
    'Emperor' hit count is unchanged by this cut (44 at base, 44 at tip).
12. **PROCESS RISK, disclosed (mine).** The R2 HANDOFF is the R1 HANDOFF's replacement at the SAME path: the
    R1 record of the same-filesystem retirement, the owner-tap floor, the lane credit split and the two wording
    corrections is carried FORWARD in this document rather than left in the tree — a reader of the R2 tree sees
    one handoff, and the R1 detail survives only in the `v0.32.146` commit history.

## How to verify

Run from the integration worktree `/home/nea/ensemble-src-wt-dwr-r2-integrate` (or any checkout at
`e8b940702`). ALWAYS the canonical venv with `PYTHONPATH=$PWD`; scratch root OUTSIDE the tree; both sweep pins;
per-variable env scrub (never `env -u POSTGRES_*`); import guard first.

    cd /home/nea/ensemble-src-wt-dwr-r2-integrate
    PYTHONPATH=$PWD /home/nea/ensemble-src/.venv/bin/python -c "import daemon; print(daemon.__file__)"
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
      ENSEMBLE_SELF_ENV=dev /home/nea/ensemble-src/.venv/bin/python -m pytest -p no:cacheprovider \
      --basetemp=/tmp/dwr-r2-verify -q --timeout=120 -rf \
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

MEASURED at this tip `e8b940702` with that exact command (out-of-repo `--basetemp`): **16 failed / 822 passed
(152.77 s)** — the 16 inherited ids, unchanged; the +1 over the base is module D's new node, GREEN.

The carried gate pack (registered in `.agents/tester/PACKS.md`):

    cd /home/nea/ensemble-src-wt-dwr-r2-integrate && PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python timeout 600 bash test/packs/sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh

MEASURED at this tip: **`RESULT: PASS`** (exit 0) — LEG 1 = **119** shipped acceptance nodes GREEN (the base's
118 + module D's new node), LEG 3 = the pack-owned archived-only pin GREEN (not vacuous), and **all SIX mutants
DISCRIMINATE** (P1-M1 owner-tap floor · P1-M2 FENCE_TEXT · P1-M3 archived-only credits 0 · P1-M4 the archived
subtraction · P1-M5 the marker-integrity strip chain · P1-M6 the class script's same-fs move).

The R2 self-proofs, as measured by the developer at this tip:

| self-proof | result |
|---|---|
| **M3** — `return int(archived)` planted in `_credit_from_values` | the new node `test_parse_archived_only_is_never_credited` goes **RED** (`assert (500, []) == (0, [])`) — the blind spot is closed |
| `assert len(V1_3_2_LEGITIMATE_AMENDMENTS) == 9` | holds (the shared list carries exactly 9 entries) |
| the marker-integrity pin with the F3 line inside the ADDED block | **GREEN** — the recovered v1.1.0 row is still 23,563 B / sha256 `b7a23d94…`; the F3 line is stripped with its block |
| the delta | BASE `dac9308ba` 16 failed / 821 passed, set sha256 `dfc08b7d0c621eed8e55d66846e0e04ee4541d51d5fa81faccba3789a3546676` → TIP 16 failed / 822 passed, the SAME set sha256 — **COMMON 16, FIXED 0, NET-NEW 0**, every new node green |

## Bash-raises used

NONE. The frozen `[sonic-bash-rule-v1]` default (≤600 s per command) was never exceeded by a blocking call. The
three long legs (the R2 base 151.81 s, the R2 tip 152.77 s, and the gate pack) ran as BACKGROUND `proc_run` jobs,
never as blocking bash calls. The stage's FE build + PyInstaller legs are recorded in the release report, not
here.

## Complexity self-assessment

**medium** — unchanged from R1, and it stays `medium`; it was never raised to `high`, so there is no override to
disclose. R2's weight was NOT in code volume (12 files, +572 / −13, four small modules) but in THREE couplings
that had to be got right at once: (1) the F3 grammar line must land INSIDE the ADDED block so the sha-pinned
marker-integrity chain still recovers the v1.1.0 row byte-for-byte — a line one position too high or too low
reddens a pin that has been green since 2026-12-10; (2) the F5 node must be MUTANT-PROVEN, because the whole
point of the round is that a green leg which cannot distinguish broken from working is not a pass — a node that
merely restates the implementation would have re-created the very blindness the tester measured; (3) the CHANGELOG
correction lands on an ALREADY-PUSHED release, so the truth has to be stated in the trunk without re-cutting the
tag. The lane-credit split itself was deliberately left at "classifier + lane grammar", with the FROZEN PD-4a
schema named as an OPEN leader-owned follow-up rather than quietly edited.
