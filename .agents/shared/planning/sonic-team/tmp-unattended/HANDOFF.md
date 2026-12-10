# HANDOFF — tmp-first-level-unattended (sweep first-level /tmp dirs untouched > 3 days)

HANDOFF_PATH = .agents/shared/planning/sonic-team/tmp-unattended/HANDOFF.md
ABSOLUTE     = /home/nea/ensemble-src-wt-tmp-unattended/.agents/shared/planning/sonic-team/tmp-unattended/HANDOFF.md
CLASS KEY    = tmp-first-level-unattended
BASE         = 1aa79f9f435db5f333a7c809b504d511ded2c8df (origin/latest at dispatch)
INTEG TIP    = 8cb013b0a556902d5e4872465b2fb6d7c4daaacd
DIFF RANGE   = 1aa79f9f4..8cb013b0a (19 files, +2105 / -45)

## Files touched across modules

Module 1 `tmpcls-row` (merge slot 1) — the class row + the policy body + the pinned tests:
- scripts/maintenance/disk_class_budget.py            (BUDGET_TABLE row, NO_OWNERSHIP_CLASSES, EXPECTED_POLICY_VERSION 1.3.2->1.3.3)
- agents/ari/skills-template/resource-threshold-response.md  (frontmatter 1.3.3, table row #3, `### Class 3` narrative, Classes 3-10 renumbered 4-11)
- agents/ari/skill-set.yaml                          (version 1.3.3 — test_versions_agree_and_bumped requires the pair)
- tests/unit/test_disk_class_budget.py               (pin bump + EXECUTABILITY_EXPECTED)
- tests/unit/test_resource_threshold_response_revision.py  (EXECUTABILITY_BY_CLASS, CLASS_ORDER, 11 rows, narrative range(1,12), new V1_3_2_LEGITIMATE_AMENDMENTS[8])
- tests/unit/test_disk_class_ephemeral.py            (COLLATERAL, forced: the renumbering moves `.ephemeral/` Class 8->9 and leak-detection 10->11)
- tests/unit/test_packs_row_citations.py             (COLLATERAL, forced: ARI_SKILL_TOKEN_CAP 8600->9300; independently measured body 9,120 tokens = 1.9% headroom, matching the file's own ~1-2% tripwire doctrine)

Module 2 `tmpcls-sweeper` (merge slot 2) — the instrument:
- scripts/maintenance/disk_class_tmp_unattended.py   (NEW, mode 100644, non-executable)
- tests/unit/test_disk_class_tmp_unattended.py       (NEW, 54 nodes)

Module 3 `tmpcls-decl` (merge slot 3) — the strict-census declarations:
- scripts/upgrade/executor_family.sh                  (executor_family_paths(), after disk_class_ephemeral.py; NOT in exec_paths)
- daemon/tools/upgrade_journal.py                     (EXECUTOR_FAMILY_PATHS, same index 20)
- tests/unit/test_disk_executor_family_declaration.py (NEW_MEMBERS + NON_EXEC_NEW)

Module 4 `tmpcls-pack` (merge slot 4) — evidence-grade paperwork:
- tests/packs/tmp_unattended_sweep_unit_test.sh       (NEW, mode 100755)
- .agents/tester/PACKS.md                             (one certified row)
- docs/guidelines/guideline-tmp-unattended-sweep.md   (NEW, 10 template sections)
- agents/maintenancer/skills-template/lane-disk-sweep.md (one appended block; version line and existing blocks untouched)
- .agents/shared/maintenance/holds/README.md          (NEW — the hold-marker convention)

Module 5 `tmpcls-floor` (merge slot 5, POST-MERGE — release obligation):
- scripts/upgrade/lib.sh                              (PIPELINE_SCRIPTS_REV -> 9ef06d6248d0bcc0a71b202c06a36693e3283102)
- daemon/tools/upgrade_tools.py                       (PIPELINE_SCRIPTS_FLOOR_COMMIT -> same sha)

## What changed

A new disk class, `tmp-first-level-unattended`, sweeps FIRST-LEVEL subdirectories of /tmp that have not been touched for more than 3*86400 s. It is a new module (`scripts/maintenance/disk_class_tmp_unattended.py`) that CONSUMES the existing maintenance siblings and re-implements none of them: the class row comes from `disk_class_budget`, the occupancy leg from `worktree_retire` (`capture_occupancy` / `occupancy_complete` / `occupancy_for` / `cwd_inside`), the verdict vocabulary is shared.

Behaviour:
- DEFAULT IS DRY-RUN. It emits `RETIRE`/`BLOCK reason=<token>` lines, a manifest into an evidence dir under `.agents/shared/planning/...` (never under /tmp), and a SUMMARY. In dry-run `DF_AFTER == DF_BEFORE` and the report says so.
- `--apply` requires `--confirm-tmp-sweep`; a non-/tmp root additionally requires `--allow-non-tmp-root` (test-only, loud). No over-budget gate: the AGE GUARD and the fence set are the bound.
- 18-token closed reason vocabulary, evaluated in the ruled order; structurally `not-first-level` first. The evaluation ORDER decides only WHICH reason is reported — every match BLOCKS.
- `.git`-marked dirs get their OWN verdict (`git-repo-may-be-investigation`) plus count and bytes. They are NEVER age-swept: the justification (open-source repos pulled for QnA / external-experience mining, work in progress, possibly the only local copy) is written into the module docstring, the class-row guard, the guideline §1/§4 and the maintenancer skill, so a future engineer cannot mistake it for an over-cautious pattern.
- Hold-by-name: `--hold-file` / `--hold-dir` (repeatable), default `<repo>/.agents/shared/maintenance/holds/`. Only an explicit, non-documentation file carrying a structured `path:` / `path=` line asserts a hold; `README*`/`*.md` are inert, and an explicitly passed `.md` refuses rc 2.
- Per-removal re-read (FACT 1): inside the removal loop, per path, re-read existence/type/bytes/owner/age/FRESH occupancy/registration; a candidate that became unsafe is SKIPPED+RECORDED and the pass exits 4 (failed removal 5).
- Age is DESCENDANT-INCLUSIVE and includes DIRECTORY mtimes at every depth.

Policy/doc surface: the class is row 3 of the per-class budget table in the machine table and in `resource-threshold-response.md` (v1.3.3), with a matching `### Class 3` narrative; the maintenancer lane skill names the class, the interlock and the `.git` rationale; a guideline is shipped.

Release: the executor family grew, so the single-writer provenance pair was re-pinned to the integration tip (D6-8). Without it `stage.sh` refuses (exit 78) on the stamp-coverage gate.

## What is UNTESTED

- **`--apply` has never run against the real /tmp.** By design (dry-run default), but it means the real removal path is exercised only by fixtures. The first real apply is an operator act with no rehearsal behind it.
- **The live occupancy sources on the real host.** Unit tests inject a synthetic census; the `auto` path (proc -> lsof merge) is exercised only by the live dry-run, and its INCOMPLETE branch on real /tmp was not deliberately provoked.
- **`--archive-dir`** (off by default) is exercised only implicitly; the manifest-only path is the tested one.
- **Steady-state behaviour over days.** The dry-run is a single snapshot. That /tmp can never again hold more than ~3 days of accumulation is the DESIGN claim, not an observed one.
- **Runtime SELECTION is not verified from this repo.** See Known risks — the class is declarative + instruction-driven; nothing in-repo enumerates BUDGET_TABLE to launch it.
- **The `.git` count/bytes trend.** We report 168 dirs / 20.31 GiB once; whether it grows week over week is unobserved (it is the Emperor's finding, not ours to collect).

## Known risks

1. **PRE-EXISTING RED, not introduced (net-new = 0).** `tests/unit/test_disk_executor_family_declaration.py::test_every_maintenance_file_declared` and `tests/unit/test_disk_class_ephemeral.py::TestCensusAndPolicy::test_strict_census_holds` fail on `scripts/maintenance/worktree_retire.py` being undeclared in the executor family. Reproduced by the developer on the UNTOUCHED base `1aa79f9f4` (1 failed, 30 passed). Deliberately NOT fixed: declaring it would start shipping a dev-only retire instrument in the release payload — a release-content decision above this commission.
2. **The class is NOT actuated by any in-repo selector.** `disk_class_budget.BUDGET_TABLE` / `CLASS_KEYS` are consumed ONLY by the per-class modules (each checks its own row exists) and by the packaging lists. `disk_inflight_detector.py` does not import the budget table. Actuation is instruction-driven: the maintenancer lane skill names the class, and the LIVE task message (a DB row, outside this repo) is the actuator. The commission's "the budget table selects it" holds as POLICY, not as code. If the live task message is not updated to name this class, the class is declared-but-inert, which will look like a quiet, working rule that never fires.
3. **`.git` population is large and is the investigation pipeline's footprint:** 168 first-level dirs / 21,812,761,604 B (~20.31 GiB) — about 85% of all first-level /tmp dirs. Reported, never collected. If it grows unboundedly the investigation pipeline needs its own teardown; that is a finding for the Emperor.
4. **Descendant-inclusive age is STRICTER than the literal ruling** (which names the directory mtime). A directory mtime LIES: the live run initially RETIRED `/tmp/v3236-fx-jb80wxm0` whose top mtime was 3 days old while a child directory was written two hours earlier. Strictly more conservative; it makes the day-one count smaller, never larger.
5. **Two additive verdict tokens** beyond the mandated closed list: `age-unreadable` (BLOCK) and `not-old-enough` (SKIP). A closed vocabulary that cannot express "unknown" forces a silent fail-open, which is the direction that deletes data.
6. **`byte_budget = 0` does NOT mean measure-only for this class** — the AGE GUARD is the bound. This deliberately diverges from the `ephemeral-dir` sibling's interlock; the rationale is in the class row and the module docstring so nobody copies the wrong interlock.
7. **The narrative renumbering required a new exemption list** (`V1_3_2_LEGITIMATE_AMENDMENTS`, exactly 8 heading lines) in the policy revision test. The list is length-asserted so it cannot silently widen. A future edit that removes the new class must also remove its exemptions.
8. **`ARI_SKILL_TOKEN_CAP` raised 8600 -> 9300** (measured 9,120; 1.9% headroom). Deliberate and measured, keeping the file's stated tripwire character; it is still a cost increase on a context-budgeted skill.
9. **Floor re-pin names `9ef06d624`**, an ancestor of the final tip. Ancestor semantics are recorded in docs/runbooks/upgrade-drills.md §A.8; later commits do not invalidate the stamp.
10. **Two integration-seam defects were caught ONLY at merge time** (green in both module trees): the `holds/README.md` being parsed as a hold marker, and tests writing evidence into the repo tree. Both fixed, both now have regression tests — but they show the class of seam this split can still hide.

### Doctrine divergences (recorded, not silently chosen)
- (i) AGE THRESHOLD: the hourly >=95% critical branch targets /tmp entries older than 24 h (`-mmin +1440`); THIS class is 72 h. Ours is STRICTLY MORE CONSERVATIVE.
- (ii) SECRET-BEARING: fence 11 is ADOPTED and default ON (`BLOCK reason=secret-bearing-content`, whole-candidate: `.env`, `.env.*`, `keystore*`, `local.properties`, `*.pem`, `*.key`, `id_rsa*`, `.netrc`), matching the hourly critical branch's refusal. Live evidence: 2 PyInstaller `_MEI*` dirs blocked for `certifi/cacert.pem`.
- (iii) MANIFEST-BEFORE-REMOVE: adopted and ALWAYS on (no archive by default), the same shape as the hourly critical branch's 95% behaviour.
- NOT RETRIEVED: the `disk-weekly-deep-sweep` (Sunday 03:00) task message was not found in the repo or the readable DB during this commission. The hourly doctrine and board item `wi-b2d72e7d` are the doctrine sources actually verified.

## How to verify

Run on the MERGED tree (never from the canonical checkout):

  # 1. the instrument, dry-run, on this box (read-only; default root is /tmp)
  env PYTHONPATH="$PWD" <venv>/bin/python scripts/maintenance/disk_class_tmp_unattended.py --root /tmp
  #    expect: RC=0, stderr EMPTY, SUMMARY retire=0 block=197 skip=34 non_directories=13596,
  #    GIT_REPOS count=168 bytes=21812761604, HOLDS count=0, DF_AFTER == DF_BEFORE.
  #    `RETIRE` on day one is a DEFECT signal, not a win: old scratch was already swept.

  # 2. the suite (deterministic; must be identical five times)
  for i in 1 2 3 4 5; do
    SCR=$(mktemp -d /dev/shm/v.XXXX); env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
    -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG \
    ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
    ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCR" PYTHONPATH="$PWD" \
    <venv>/bin/python -m pytest tests/unit/test_disk_class_tmp_unattended.py -q -p no:cacheprovider --timeout=300
    rm -rf "$SCR"
  done

  # 3. the registered pack
  bash tests/packs/tmp_unattended_sweep_unit_test.sh     # expect PACK OK, 54 passed, rc=0

  # 4. the policy/class pins and the declaration parity
  <venv>/bin/python -m pytest tests/unit/test_disk_class_budget.py \
      tests/unit/test_resource_threshold_response_revision.py \
      tests/unit/test_disk_executor_family_declaration.py \
      tests/unit/test_packs_row_citations.py -q

  # 5. the stage gate this release had to satisfy
  . scripts/upgrade/executor_family.sh; executor_family_verify_stamp_coverage "$PWD" \
      "$(sed -n 's/^PIPELINE_SCRIPTS_REV="\{0,1\}\([0-9A-Za-z._/-]*\)"\{0,1\}[[:space:]]*$/\1/p' scripts/upgrade/lib.sh | head -1)"
  #    expect: EMPTY output.

  # 6. prove the fences bite (the class must NOT be trusted on a green dry-run alone)
  #    a first-level dir written 1h ago must SKIP; a .git-marked dir must BLOCK with
  #    git-repo-may-be-investigation; a README in the holds dir must NOT hold anything.

## Bash-raises used

none — no command exceeded the 600 s default and no raise was requested from sonic-leader.

## Complexity self-assessment

**MEDIUM.** Substantial (19 files, a ~900-line safety-critical module, five declaration surfaces in exact-parity order, a release-obligation floor re-pin) but fully bounded: no architectural unknown, no daemon-runtime coupling (the module is a script the maintenance lane runs; nothing imports it from `daemon/`), a dry-run default with a triple interlock, and a backout that is deleting one table row + one file.

Not rated HIGH because every judgment call was delegated to this lane explicitly (secret-bearing, descendant-recency, additive tokens, floor bump) and each was resolved and recorded rather than discovered mid-flight. The residual HIGH-shaped risk is not the code but the ACTUATION gap in Known risk 2: a declared class that nothing in-repo selects.

Honest note on the process: the two module reports that were "green" hid a 13,536-line unusable report, a README parsed as a hold marker, a suite that dirtied the repo, a non-deterministic suite, and a RETIRE verdict on a tree written two hours earlier. Every one of those was found by verifying the merged tree against the real host, not by reading a module report. That is the seam this handoff exists to state.
