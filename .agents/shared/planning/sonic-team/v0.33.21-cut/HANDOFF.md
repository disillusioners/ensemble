# v0.33.21 — the FIVE house fixes land as ONE release

HANDOFF_PATH = .agents/shared/planning/sonic-team/v0.33.21-cut/HANDOFF.md
RELEASE TIP (the wave's sha) = named by RECIPE: `git rev-parse v0.33.21^{commit}` — the release-vehicle merge
  + the vehicle's CHANGELOG receipt tightening + this handoff commit (THREE FORWARD COMMITS: the first vehicle
  merge is already on origin/latest and is NEVER rewritten — the house push doctrine forbids force-push; the
  exact sha is reported to sonic-leader with this artifact's absolute path; the wave's range is base..<that tip>)
CONTENT MERGE = 4646f70cecc4234c7ff02fb33fcb562be9bf3fd1  (the five fixes + the forward correction of b8bd6f49f)
VEHICLE MERGE (V) = the release-vehicle merge on top of 4646f70ce (four version sites 0.33.20 -> 0.33.21,
  the floor pair re-pinned TOGETHER to 4646f70ce..., the ## [v0.33.21] CHANGELOG entry)
BASE = bf1bf71e01faa2d9ac39583e14972ebc0de87842 (= origin/latest at the lane's start)

## Files touched across modules

- module v03321-keepset (FIX 1) — scripts/maintenance/stage_tree_retention.py, scripts/maintenance/worktree_retire.py,
  scripts/maintenance/retire_stage_trees.sh, tests/unit/test_stage_tree_retention_keep_set.py (NEW),
  tests/unit/scripts/maintenance/test_stage_tree_retention.py (re-stamped to the new keep-set contract)
- module v03321-hold (FIX 2) — scripts/maintenance/disk_reclaim_eligibility.py, scripts/maintenance/disk_class_ephemeral.py,
  .agents/shared/maintenance/holds/reclaim-hold-20270202.hold (NEW), .agents/shared/maintenance/holds/README.md,
  tests/unit/test_reclaim_hold_first_class.py (NEW)
- module v03321-voidclass (FIX 3) — daemon/services/disk_watchdog/lane_state.py, daemon/services/disk_watchdog/config.py,
  tests/unit/services/disk_watchdog/test_lane_state_productivity.py (NEW),
  tests/unit/services/disk_watchdog/test_lane_state.py, tests/unit/services/disk_watchdog/test_trigger_matrix.py
- module v03321-settlecredit (FIX 4) — daemon/services/disk_watchdog/service.py, daemon/services/disk_watchdog/actuation.py,
  daemon/services/disk_watchdog/storage.py, agents/maintenancer/skills-template/lane-disk-sweep.md,
  docs/runbooks/disk-watchdog-lane-settle.md (NEW), tests/unit/services/disk_watchdog/test_lane_settle_credit_path.py (NEW)
- module v03321-rule (FIX 5) — docs/runbooks/upgrade-drills.md, agents/sonic-developer/workflow.md,
  agents/adaptive-developer/workflow.md, agents/.prompt-artifacts.sha256, tests/unit/test_upgrade_drills_override_semantics.py (NEW)
- module v03321-vehicle — daemon/__init__.py, pyproject.toml, daemon/tools/upgrade_tools.py, scripts/upgrade/lib.sh,
  uv.lock, tests/test_api.py, CHANGELOG.md

## What changed

THE RELEASE VEHICLE. The four version sites moved 0.33.20 -> 0.33.21 (daemon/__init__.py:3, pyproject.toml:3,
uv.lock:482, tests/test_api.py:231) by the house single writer scripts/bump_version.py; the FLOOR PAIR was
re-pinned TOGETHER to 4646f70cecc4234c7ff02fb33fcb562be9bf3fd1 by the house single writer
scripts/bump-pipeline-floor.sh (daemon/tools/upgrade_tools.py:5600 PIPELINE_SCRIPTS_FLOOR_COMMIT and
scripts/upgrade/lib.sh:108 PIPELINE_SCRIPTS_REV are EQUAL to each other, as lib.sh's own D6-8 gate compares them,
and that sha IS an ancestor of the release commit — the floor names the MERGE, never the bump). The
`## [v0.33.21]` CHANGELOG entry sits between the top-level `[Unreleased]` batch (line 9, UNTOUCHED) and
`## [v0.33.20]` (line 57).

THE FIVE FIXES — the file:line IN THE TREE THAT PROVES EACH ONE, AND THE COMMIT THAT INTRODUCED IT.

FIX 1 — the close gate's keep-set AND the per-tree selector.
  scripts/maintenance/stage_tree_retention.py:897 — parser.add_argument("--tree", action="append", default=[],
  metavar="PATH_OR_NAME") — THE SELECTOR: a repeatable flag naming the trees a run may touch (absolute path OR
  basename); :1004 "selector=NONE (blanket population)" and the blanket banner at :1150 — a blanket `--apply`
  with NO selector prints a LOUD banner and can never silently reach a HOLD tree.
  :116 KEEP_ROLE_STAGED = "keep-role:staged" — a version the journal shows STAGED and NOT PROMOTED keeps its
  tree at any age (the measured hazard: 4.41 GB — v0.33.9 and v0.33.11).
  :118 KEEP_ROLE_QUARANTINED = "keep-role:quarantined" + :78 QUARANTINE_FLOOR_HOURS = 48.0 — the journal's
  `quarantined` set with its age floor; :399 read_quarantined() returns a JOURNAL PROBLEM on a missing or
  unparsable key => no deletes, rc != 0 (the fail-closed path).
  :121 REASON_HELD_BY_NAME = "held-by-name"; :125/:534 the house hold-marker directory + its reader.
  :498 keep_set(current, staged, promoted=(), quarantined=()) — the keep-set's new shape.
  COMMIT 73a5c7794 (module v03321-keepset).

FIX 2 — the standing reclaim hold as a DURABLE first-class input, READ BY BOTH INSTRUMENTS.
  THE HOME: .agents/shared/maintenance/holds/reclaim-hold-20270202.hold — 810 `held path:` entries (the union of
  the two standing holds), `held until: 2027-02-02T00:00:00Z`, `cadence: weekly`, board item wi-5d91c60d; the
  convention documented in .agents/shared/maintenance/holds/README.md (a marker is an explicit NON-documentation
  file; the structured form is `path: <abs>`; a bare path in prose is NOT a hold; a missing directory means zero
  holds).
  THE READERS: scripts/maintenance/stage_tree_retention.py:125 + :535 (THE CLOSE GATE — the instrument that can
  actually take a HOLD tree), scripts/maintenance/worktree_retire.py:170 + :530 (the S1-S6 planner),
  scripts/maintenance/disk_reclaim_eligibility.py:4509 (the pure core — the hold is INJECTED, never an implicit
  filesystem read), scripts/maintenance/disk_class_tmp_unattended.py:369, scripts/maintenance/retire_stage_trees.sh:1212.
  COMMITS 937fe196 (module v03321-hold) and 73a5c7794 (the close gate's reader).

FIX 3 — the void classification measures ACTIVITY, not a byte threshold.
  daemon/services/disk_watchdog/lane_state.py:658 classify_outcome(...) — productive iff a byte figure is PRESENT
  AND above zero AND a real action ran; "reclaimed nothing" (no figure, or zero bytes) stays "no-op"; a real but
  SUB-1 GiB reclaim IS productive.
  THE DOWNGRADE THAT BOOKED TONIGHT'S REAL LANE AS A VOID IS GONE — the old
  `if normalized == "productive" and reclaimed < int(noop_threshold_bytes): normalized = "no-op"` no longer
  appears anywhere in the file (:237 states the old rule is GONE); :260 and :692 are `_ = noop_threshold_bytes` —
  the knob is RETAINED (name, managed key and default are read by files outside this package) but INERT for
  classification.
  :608 is_house_activity / :629 classify_action_list — the S1-S6 activity vocabulary (merged-into-latest,
  porcelain-empty, pushed, abandoned) named at :153-156 and recognised as an ALIGNMENT, not a narrowing.
  COMMIT 99089d236 (module v03321-voidclass).

FIX 4 — the settle's credit path, documented and reachable.
  daemon/services/disk_watchdog/storage.py:837 latest_dispatch_ledger_anchor + daemon/services/disk_watchdog/service.py:1453,
  :1470, :1473 (the call), :1495 anchor_source="dispatch-ledger" — the settle falls back to the dispatch ledger
  when the watchdog's own anchor row is absent, so a lane dispatched ANY other way is no longer a NULL WRITER.
  daemon/services/disk_watchdog/actuation.py:109 anchor_external_lane — the documented ONE-CALL anchor an
  authorised lane supplies; :106 ANCHOR_KINDS is the closed kind vocabulary; :163 an unknown kind is REFUSED
  fail-closed (returns None, writes nothing).
  WHERE THE LANE AUTHOR READS IT: docs/runbooks/disk-watchdog-lane-settle.md (NEW) and
  agents/maintenancer/skills-template/lane-disk-sweep.md:334-336 — `metrics.bytes_reclaimed` is the ONLY byte
  field the settle's parser credits (lane_state.py:235) and MUST be present even when it is zero, and a
  NON-EMPTY `actions_taken` is mandatory (an empty action list forces a no-op settle whatever the byte figure
  says). `bytes_freed` and `inodes_reclaimed` are NEVER read.
  COMMIT d41a82559 (module v03321-settlecredit).

FIX 5 — the house rule amended WITH ITS MEASUREMENT.
  docs/runbooks/upgrade-drills.md:671 — "**Amended semantics (measurement, not category).**" — the override is
  permitted IFF (a) the closure diff over the SHIPPED SET is EMPTY, (b) the review+test wave is green on a
  DESCENDANT of the tag (`git merge-base --is-ancestor <tag> <wave-sha>` exits 0), and (c) the install journal
  shows EXACTLY ONE `stage_freshness_override` row with reason=non-tip-tree.
  :673 — the shipped set (daemon/ agents/ frontend/ plugins/ scripts/ docs/guidelines/ config.yaml launcher.sh
  pyproject.toml .agents/shared/metrics/ .agents/shared/planning/tool-usage-metrics-p1/) and the standing claim
  "identical SOURCE CLOSURE" — NEVER "byte-identical" (PyInstaller embeds source mtimes, so two builds of
  identical content differ in sha256). The `non-tip-tree` token row (:656) and §A.6 carry the same wording.
  agents/sonic-developer/workflow.md:97 and agents/adaptive-developer/workflow.md:97 — the same three-clause wording.
  agents/.prompt-artifacts.sha256 — re-stamped in the SAME commit (253 entries; exactly 2 changed lines).
  COMMITS 2115de299 and 5a3d4a17b (module v03321-rule).

THE TWO RECEIPTS THE HOUSE NEEDS AFTER THIS CUT.
  (a) THE SETTLE-CREDIT LEG (d41a82559) is what makes the reclaim LEDGER credit bytes AT ALL: the settle falls
      back to the dispatch ledger when the watchdog's anchor row is absent; `anchor_external_lane` gives an
      authorised lane the documented one-call anchor; and a lane's report MUST carry `bytes_reclaimed` PRESENT
      AND a non-empty `actions_taken`.
  (b) THE VOID-CLASSIFICATION LEG (99089d236) means a productive lane can no longer be downgraded to a void
      below the 1 GiB floor, so real work stops growing the streak.

THE CORRECTION CHAIN. v0.33.18 -> v0.33.20 -> v0.33.21. 4646f70ce CORRECTS THE RECORD OF b8bd6f49f: that commit's
MESSAGE claimed all five fixes while its DIFF carried only two (FIX 2 and FIX 5). Its diff was never rewritten
(the house push doctrine forbids rewriting published history); the FORWARD commit 4646f70ce is the honest
correction and it names which commit carries which fix, with the file:line that proves each one.

THE MIGRATION DELTA (measured, not assumed). Versus the previous RELEASE tag v0.33.20: EMPTY
(`git diff --name-only ed72aea4b V -- daemon/migrations/versions/` returns nothing). Versus the LIVE release
v0.33.17: exactly ONE — daemon/migrations/versions/20270102_120000_add_board_quick_ref_columns.sql (two
`ALTER TABLE board_items ADD COLUMN ... TEXT` — nullable, no default, no constraint, no FK, no index; a DOWN
block that is NEVER executed on the apply path; ZERO positional readers in code). The live release's manifest
carries known_schema_gen = 20261221_000001_add_live_view_interactive_view_renderer.sql, source_commit =
1e24a5f873f596128e72e9efc5ba112226c10562, rollback_safe = True. => THE STAGE'S known_schema_gen FOR v0.33.21
MUST NAME 20270102_120000_add_board_quick_ref_columns.sql — ONE migration ahead of the live release while the
delta vs the previous RELEASE is ZERO. EXPAND-ONLY ADJUDICATION: the older binary reads board_items through
SQLModel with an explicit column list and ignores two unused nullable TEXT columns, so rollback to v0.33.17 is
compatible. The stage's own full-history grep matches the DOWN block => contains_contract_phase=true => the
stage exits 78 WITHOUT an explicit ENSEMBLE_ROLLBACK_SAFE=1, which is the OPERATOR-APPROVED adjudication on
expand-only grounds (the v0.33.18 / v0.33.20 precedent).

THE CLOSURE DIFF, re-measured against the shipping tip: EMPTY. `git diff --name-only v0.33.21 origin/latest`
over the shipped set returns nothing, and the FULL diff returns nothing — the tagged tree and origin/latest are
the same commit. NO `--allow-stale-stage`: the cut tree IS the trunk tip, so the `non-tip-tree` gate PASSES, no
override row is written, and no "identical SOURCE CLOSURE" adjudication is needed.

THE STAGE RECEIPT: PENDING — the stage runs AFTER the verification wave is green, from an isolated clean
worktree detached at the tag, with the free bytes MEASURED IMMEDIATELY BEFORE THE BUILD (>= 20 GiB => stage;
< 20 GiB => hold the tag, report the exact bytes, and wait for the front door). The manifest's source_commit
and both provenance sidecars are reported in the refreshed handoff. NO PROMOTE — the promote window is the
operator's.

## What is UNTESTED

- THE POST-PROMOTE RUNTIME READ-BACK (the probe's STEP 3) CANNOT be exercised by this lane. It needs a promote,
  and the promote is the front door's window. This is the not-verifiable with the MOST WEIGHT: it is the leg
  that settles whether the credit path books real bytes, and it is the leg tonight's run (7,887,798,272 B freed)
  could not settle. The MECHANISM'S SHAPE is statically assertable at the named file:line (the anchor
  vocabulary and its fail-closed refusal, the dispatch-ledger fallback and its anchor_source, the settle's
  byte-field parser, the action-list requirement, the lane_state row's three columns); the RUNTIME is not.
- No live watchdog run: no `run_now`, no live lane dispatch, no DB write, no daemon restart (all fences).
- The settle path was exercised only through the in-memory SQLite engine fixture (K4(a)) — never against the live
  PostgreSQL. The dispatch-ledger fallback's lexicographic `created_at` compare against tz-aware producer stamps
  is exercised only with naive stamps (pre-existing helper behaviour).
- The close gate was never run against the LIVE install root; no live tree was deleted by any test. Its
  dry-run default, the `--tree` selector, the `held-by-name` keep, the journal-problem fail-closed path and the
  48 h quarantine floor are exercised only against mktemp fixtures.
- The reclaim eligibility core was never exercised against the live volume; the hold set is read from the repo's
  marker directory, and the tmp-class census was not re-run end-to-end against the live /tmp population.
- The post-promote probe below is a PROCEDURE, not a result: it has never been exercised end to end.
- The prompt-artifact baseline re-stamp is verified (253 artifacts match) but the two amended depth-2 artifacts
  were only read, never re-loaded through the daemon's versioned-artifact loader.
- The migration was never APPLIED by this lane (no DB write) — its expand-only nature is adjudicated from the
  file and from the absence of positional readers, not from an applied run.

## Known risks

- THE QUARANTINE IS AN AGE FLOOR, NOT A HARD KEEP: a quarantined version's tree is kept while its age is below
  QUARANTINE_FLOOR_HOURS (48 h) and then falls through to the normal gate, while scripts/upgrade/lib.sh's
  release-dir retention protects a quarantined version UNCONDITIONALLY. If the house intent is a hard keep,
  QUARANTINE_FLOOR_HOURS is the single line to change (stage_tree_retention.py:78). This is the reading the
  commission's "honours the journal's `quarantined` set with its age floor" specifies, and it is the one
  deliberate reading in this cut.
- "PROMOTED" IS DERIVED FROM A `promote` EVENT'S TARGET ONLY: the journal's `commit` ("promote vX committed")
  and `intent_flip` rows are NOT read as promotions, so a staged row the journal still carries STAYS pinned.
  This is the conservative direction (it keeps the ~4.4 GB of v0.33.9 + v0.33.11 that the hold list forbids).
  The consequence is that the gate and the shell planner can disagree about WHICH staged rows are stale — the
  gate never deletes a tree the shell keeps; the reverse is possible.
- THREE SPELLINGS OF THE STAGED ROLE REMAIN IN THE HOUSE: `staged-release` (retire_stage_trees.sh),
  `keep-role:staged` (the planner and the gate), and the S1-S6 `keep-role:staged-release-void`. They agree in
  MEANING but not in spelling.
- THE HOLD CONVENTION IS PARSED IN THREE FILES BY A COPIED ONE-LINE REGEX (the gate, the planner, the shell
  executor): a change to the marker convention must be applied in three places, or the readers disagree.
- THE DISPATCH-LEDGER FALLBACK SETTLES ONLY THE NEWEST EXTERNAL LANE PER POPULATION PER TICK (the same
  newest-only posture as the anchor path): an older superseded in-window external lane is never settled
  separately.
- `anchor_external_lane` is a daemon-side Python API documented in the runbook, NOT a new agent-reachable
  tool: an authorised DISPATCHER calls it. No new agent-facing DB-write surface was introduced beyond the
  existing rule-6 anchor insert.
- THE BYTE FLOOR IS NOW REFERENCED BY NO CLASSIFIER: noop_threshold_bytes survives as a readable, inert
  reporting floor. A future reader who assumes it still gates productivity will be wrong — the docstrings say
  so, and this handoff says so.
- tests/unit/test_disk_sweep_fence.py and tests/unit/test_maintenance_acceptance_map.py are SENSITIVE TO RUNNING
  INSIDE A LINKED ENSEMBLE WORKTREE (candidates under the worktree resolve to the ensemble repo =>
  REFUSED_REGISTERED_WORKTREE): on the worktree-based run they read as a mass red (37/151) that is
  ENVIRONMENTAL, not a diff. They were measured IDENTICALLY at the pristine base in a throwaway detached
  worktree (a /tmp git-archive export without .git shows 3 failed / 185 passed).
- THREE PRE-EXISTING REDS REMAIN IN THE DISK-WATCHDOG PACKAGE (proven identical on the pristine base
  bf1bf71e0): test_measurement_age_chain.py::test_pin_c_the_operator_override_mint_carries_the_samples_stamp,
  test_service_no_fake_zero.py::test_pin7a_the_operator_override_mint_carries_the_samples_reading and
  ::test_pin7b_the_work_due_mint_carries_the_samples_reading. They are NOT this cut's.
- ONE PRE-EXISTING RED REMAINS IN tests/unit/test_worktree_retire.py (test_real_inventory_partition_canary) —
  live-host journal drift (v0.33.16 is `previous` => role=rollback-target while the canary expects
  staged-release). Proven IDENTICAL at the base.
- THE RECORD OF b8bd6f49f REMAINS IMPERFECT IN HISTORY (its message over-claims five fixes, its diff carries
  two). It is corrected FORWARD by 4646f70ce, not rewritten. A reader who reads that message WITHOUT reading
  forward will believe the wrong thing — which is why this handoff carries the receipt.
- AN INCIDENT WORTH THE HOUSE'S ATTENTION: during this lane, the PERIODIC worktree-retire lane retired the
  v03321-keepset module's own worktree at 16:06Z (receipt
  /home/nea/agents-ensemble/reports/reclaim/worktree-retire-20270102T160027Z-1744053.md) because that planner
  read NO lane-claim row and NO hold marker — exactly the gap FIX 2 closes. The lane's work was committed and
  intact (the branch survived), but a live lane's checkout is not protected by the current planner.

## How to verify

On the MERGED release tree (the release tip is named by RECIPE: `git rev-parse v0.33.21^{commit}`; its FIRST
PARENT is the content merge, and the floor pair names that same sha), with PYTHONPATH PINNED to the tree under
test and the house per-variable POSTGRES_* scrub
(`env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT`):

    # THE FIVE FIXES — each re-derivable from the tree, not from this document
    grep -n 'add_argument("--tree"' scripts/maintenance/stage_tree_retention.py     # FIX 1: the selector
    grep -n 'KEEP_ROLE_STAGED\|KEEP_ROLE_QUARANTINED\|QUARANTINE_FLOOR_HOURS\|REASON_HELD_BY_NAME' scripts/maintenance/stage_tree_retention.py
    grep -n 'def read_quarantined\|def keep_set' scripts/maintenance/stage_tree_retention.py
    grep -n 'HOLD_DIR_RELATIVE\|def default_hold_dir' scripts/maintenance/stage_tree_retention.py scripts/maintenance/worktree_retire.py
    grep -n '_default_hold_dir' scripts/maintenance/disk_reclaim_eligibility.py scripts/maintenance/disk_class_tmp_unattended.py
    grep -n '_HOLD_DIR_RELATIVE' scripts/maintenance/retire_stage_trees.sh
    grep -n 'def classify_outcome\|def is_house_activity\|def classify_action_list' daemon/services/disk_watchdog/lane_state.py
    grep -n 'reclaimed < int(noop_threshold_bytes)' daemon/services/disk_watchdog/lane_state.py   # MUST print NOTHING
    grep -n 'def latest_dispatch_ledger_anchor' daemon/services/disk_watchdog/storage.py
    grep -n 'def anchor_external_lane\|ANCHOR_KINDS' daemon/services/disk_watchdog/actuation.py
    grep -n 'anchor_source' daemon/services/disk_watchdog/service.py
    grep -n 'Amended semantics (measurement, not category)\|identical SOURCE CLOSURE' docs/runbooks/upgrade-drills.md
    grep -n 'identical SOURCE CLOSURE' agents/sonic-developer/workflow.md agents/adaptive-developer/workflow.md
    # the durable hold + its readers
    grep -c '^held path:' .agents/shared/maintenance/holds/reclaim-hold-20270202.hold   # 810
    # THE RELEASE VEHICLE
    grep -n '__version__' daemon/__init__.py ; grep -n '^version' pyproject.toml
    grep -n 'version"] ==' tests/test_api.py ; grep -n -A1 'name = "ensemble"' uv.lock | head -4
    grep -n '^PIPELINE_SCRIPTS_FLOOR_COMMIT' daemon/tools/upgrade_tools.py
    grep -n '^PIPELINE_SCRIPTS_REV' scripts/upgrade/lib.sh
    git rev-parse 'v0.33.21^{commit}^1'        # must print the floor sha (the content merge)
    git merge-base --is-ancestor 4646f70cecc4234c7ff02fb33fcb562be9bf3fd1 HEAD && echo "the floor is an ancestor"
    # THE SUITES (measured on the release tip)
    PYTHONDONTWRITEBYTECODE=1 python -m pytest tests/test_api.py::test_health_check \
      tests/unit/services/disk_watchdog/test_lane_state_productivity.py \
      tests/unit/services/disk_watchdog/test_lane_settle_credit_path.py \
      tests/unit/test_stage_tree_retention_keep_set.py tests/unit/test_reclaim_hold_first_class.py \
      tests/unit/test_upgrade_drills_override_semantics.py \
      tests/unit/scripts/maintenance/test_stage_tree_retention.py -q -p no:cacheprovider
    PYTHONDONTWRITEBYTECODE=1 python -m pytest tests/unit/services/disk_watchdog/ -q -p no:cacheprovider   # 3 base-reds only
    bash test/packs/stage_tree_retention_unit_test.sh                                                 # RESULT: PASS
    python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .                     # 253 artifacts
    # THE PUSHED REFS (readback)
    git ls-remote origin refs/heads/latest
    git ls-remote --tags origin refs/tags/v0.33.21 'refs/tags/v0.33.21^{}'    # the annotated object AND its peel
    # THE MIGRATION DELTA
    git diff --name-only v0.33.20 'v0.33.21^{commit}' -- daemon/migrations/versions/      # EMPTY
    git diff --name-only v0.33.17 'v0.33.21^{commit}' -- daemon/migrations/versions/      # exactly ONE
    # THE STAGED RELEASE (read-only; the manifest is stage.sh's write)
    python -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.33.21/manifest.json'));print(m['version'],m['source_commit'],m['rollback_safe'],m['known_schema_gen'],m['contains_contract_phase'],m['pipeline_scripts_floor_commit'],m['pipeline_scripts_rev'])"
    # NO FLIP WAS PERFORMED
    python -c "import json;print(json.load(open('/home/nea/agents-ensemble/releases/state.json'))['current'])"

## Bash-raises used

none — no bash command in this lane exceeded the 600 s default. The long steps were run under `proc`/as
background work rather than as blocking calls, and the house instrument's own scans are bounded internally.

## Complexity self-assessment

**medium** — the verdict assessed at plan-open (before any dispatch; no handover override, no softening).
Five bounded fixes with DISJOINT file sets (five parallel coder modules, zero merge conflicts, measured), one
mechanical release-vehicle module in a second wave (it needed the content-merge sha for the floor pair), and a
release path with real gates (the floor-pair equality + ancestor + executor-family-coverage triple, the
tip-identity L1 gate, the prompt-artifact baseline, the plugin-staleness check, the disk headroom floor). The
factors that kept it out of `high`: no schema change, no new dependency, no new architecture, every fix moves a
decision toward FAIL-CLOSED, and the release cycle's heaviest step (the stage) is gated on a measurement rather
than a judgement. Two module revisions were bounced by the integration layer (the hold's purity/API in
v03321-hold; the stale pins and the S1-S6 vocabulary in v03321-voidclass) — both cost one coder turn each and
both were proven before acceptance.

## THE RECEIPT (the section that makes this a record, not a narrative)

See "What changed" above for the full file:line + commit receipt of all five fixes, the two house receipts, the
correction chain, the migration delta and known_schema_gen, and the closure diff. The measured values:

- THE WAVE'S VERDICTS ON THE TIP THAT ACTUALLY SHIPS THE FIVE: PENDING — the leader dispatches a fresh
  reviewer AND a fresh tester in ONE wave on base..V2; the refreshed handoff carries both verdicts.
- THE STAGE RECEIPT (manifest source_commit, both provenance sidecars, the free-bytes reading immediately
  before the build, the measured stage footprint): PENDING — the stage runs after the wave is green.
- THE CLOSURE DIFF re-measured against the shipping tip: EMPTY (both the shipped-set diff and the full diff).
- THE MIGRATION DELTA: empty vs v0.33.20; exactly ONE vs the live v0.33.17
  (20270102_120000_add_board_quick_ref_columns.sql) — EXPAND-ONLY.

## THE RETIREMENT RECEIPTS (this lane's own trees, retired as the OWNER)

Every leg tree was retired by the house's sanctioned instrument (scripts/maintenance/worktree_retire.py —
`git worktree remove`, never rm -rf, never --force, never prune, never stash; the D4 protect invariant
asserted; the dirty count re-measured IMMEDIATELY BEFORE each removal; the census re-read before each
removal; every OTHER registered worktree path passed as --protect). Each receipt's class output was
`RETIRE ... class=merged-pushed held=unheld reasons=merged-into-latest,porcelain-empty,pushed` with
`removed: 1`:

  wt-close: path=/home/nea/ensemble-src-wt-v0.33.21-hold branch=feature/v0.33.21-hold tip=937fe196 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.v03321-hold
      receipt /home/nea/agents-ensemble/reports/reclaim/.worktree-retire-receipts/worktree-retire-20270102T163926Z-1899452.md
  wt-close: path=/home/nea/ensemble-src-wt-v0.33.21-rule branch=feature/v0.33.21-rule tip=2115de29 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.v03321-rule
      receipt .../worktree-retire-20270102T164648Z-1904118.md
  wt-close: path=/home/nea/ensemble-src-wt-v0.33.21-voidclass branch=feature/v0.33.21-voidclass tip=99089d23 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.v03321-voidclass
      receipt .../worktree-retire-20270102T165952Z-1920382.md
  wt-close: path=/home/nea/ensemble-src-wt-v0.33.21-settlecredit branch=feature/v0.33.21-settlecredit tip=d41a82559 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.v03321-settlecredit
      receipt .../worktree-retire-20270102T170220Z-1923039.md
  wt-close: path=/home/nea/ensemble-src-wt-v0.33.21-keepset branch=feature/v0.33.21-keepset tip=73a5c779 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.v03321-keepset
      receipt .../worktree-retire-20270102T171049Z-1928173.md

Two refusals worth the record (the gate working, not the lane failing): the FIRST execute attempt on the
keepset tree was BLOCKED by `process-census-incomplete(unreadable_after_merge=1)` and the FIRST attempt on the
hold tree by `measurement-unknown(du: cannot read directory .../.pytest-scratch/.../fd: Permission denied)` —
both because a coder had left a pytest scratch fixture inside MY OWN tree; resolved by removing that scratch by
EXPLICIT PATH (never `git clean`) and re-running, which is the house's quiescence rule.

## WHAT HAPPENS AFTER THIS RELEASE IS PROMOTED — THE POST-PROMOTE PROBE

The post-promote step has NEVER been exercised end-to-end — the house has carried "a live reclaim-lane
end-to-end" as a not-verifiable across cuts, and the settle-credit path is the leg the whole disk story rests
on. Every anchor below is verified present in the release tree. This probe is EXECUTABLE, not aspirational.

STEP 0 — PRE-STATE (capture BEFORE the lane runs):
  SELECT population, last_outcome, last_reclaimed_bytes, updated_at
    FROM disk_watchdog_lane_state WHERE population = '<the reclaim lane's population>';
  Record updated_at as T0. The table is ONE row per population (PK = population); created by migration
  20261217_120000_create_disk_watchdog_lane_state.sql; SQLModel at daemon/models/disk_watchdog.py:332
  (`last_outcome` :348 Text NOT NULL, `last_reclaimed_bytes` :355 BigInteger NOT NULL); accessors storage.py:887
  (read the row for a population) and storage.py:913 (upsert ONE row).

STEP 1 — DISPATCH THROUGH THE DOCUMENTED CREDITED PATH:
  The reclaim lane is dispatched with the ONE-CALL ANCHOR: `actuation.anchor_external_lane`
  (daemon/services/disk_watchdog/actuation.py:109) writes the rule-6 anchor for an authorised lane. `kind` MUST
  be in ANCHOR_KINDS (actuation.py:106 = tuple(KIND_TARGET_AGENT)); an unknown kind is REFUSED fail-closed
  (:163) — a refusal returns None and writes nothing. The kind is carried on the commission's final line as
  `kind=<token>` (the frozen grammar).

STEP 2 — TRIGGER:
  The lane's job reaches `admission_state='done'` AND `terminal_reason='completed'`
  (daemon/repositories/job_queue/models.py:25-26, 267 — admission_state is the SOLE write authority; :307-308 —
  terminal_reason is the Phase-7c discriminator, indexed for `WHERE terminal_reason = ...`).

STEP 3 — THE READ-BACK, ON THE NEXT WATCHDOG TICK AFTER THE TRIGGER (the assertion, NOT a claim):
  SELECT last_outcome, last_reclaimed_bytes, updated_at
    FROM disk_watchdog_lane_state WHERE population = '<population>';
  ASSERT ALL THREE:
    (a) last_outcome = 'productive'
    (b) last_reclaimed_bytes > 0
    (c) updated_at > T0   — i.e. it MOVED
  THE OUTCOME FIELDS SAY WHAT WAS DECIDED; THE TIMESTAMP SAYS WHETHER ANYTHING WAS DECIDED. A lane that
  reclaimed 7.89 GB and left `updated_at` untouched is THE VOID AGAIN — exactly as tonight's run was, which freed
  7,887,798,272 B and booked zero.

STEP 4 — THE EMIT SIDE (what makes the credit possible):
  The lane's report MUST carry `bytes_reclaimed` PRESENT (it is the ONLY byte field the settle's parser credits
  — lane_state.py:235 `_BYTES_RE`) AND a non-empty `actions_taken`. `bytes_freed` and `inodes_reclaimed` are
  NEVER READ. Empty actions force a no-op whatever the byte figure says. The settle resolves the anchor through
  `storage.latest_dispatch_ledger_anchor` (storage.py:837) over `_SETTLE_LEDGER_KINDS` (service.py:67 =
  tuple(ANCHOR_KINDS)); service.py:1473 the call, :1495 `anchor_source="dispatch-ledger"` — so a lane dispatched
  any other way is no longer a NULL WRITER.

STEP 5 — IF THE READ-BACK SHOWS no-op OR 0 bytes:
  THE CREDIT PATH IS STILL BROKEN AND THE CLASS'S BYTES ARE STILL INVISIBLE. Say that ON THE BOARD, where a
  later session will read it, and do not let another 7.89 GB go unbooked.
