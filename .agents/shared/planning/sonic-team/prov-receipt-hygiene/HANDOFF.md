# HANDOFF — release-machinery hygiene after a provenance loss

Task: `prov-receipt-hygiene` · commission: STAGE ONLY (no live promote, no promote.sh, no
nonce, no pointer flip) · base: `origin/latest` = `872cafc8cd3e3a9ec3a2fd98514fd28c94883365`
· integration tip (pre-bump): `f84502d3d` · release slot: `v0.32.57`
· REVISION 1 (review fixes F1-F4, leader ruling): merged and PUSHED to `origin/latest`,
  NO new tag and NO re-stage — `v0.32.57` remains the staged release at `986dbd10b`
  (see Known risks for the residual).

WHY: v0.32.56 was promoted+committed 2026-12-11T11:10:33Z (run `r-20261211-105644-7f5a`)
and its ceremony-lane close was REFUSED at S2 (`refuse-unverifiable`): no tree on the host
is both DETACHED at the v0.32.56 tag AND carrying build-provenance sidecars, and the
shipped `releases/v0.32.56/ensemble-prod` DOES match the manifest `binary_sha256`
`023ff47afc5626f027c162b387f736ad7dba9fa4958946da0e348562fc25a15f`. Its build
provenance is UNRECOVERABLE (anomaly `95aa57b7`) — the second release in the v0.25.2 gap
class. ROOT SHAPE: both sidecars live ONLY in the stage worktree; the payload deliberately
carries none (stage.sh deletes the FE sidecar so the FE container cannot serve a
per-deployment hash+HEAD). Tree goes → provenance goes.

## Files touched across modules

Module `stage-provenance-receipt` (slot 1, branch `feature/sonic/prov-stage-receipt`):
- `scripts/upgrade/stage.sh`
- `tests/unit/test_stage_provenance_receipt.py` (new)

Module `close-clause` (slot 2, branch `feature/sonic/prov-close-clause`):
- `docs/runbooks/stage-tree-lifecycle.md`
- `agents/ari/tools_note.md`
- `agents/.prompt-artifacts.sha256` (row 32 only)
- `CHANGELOG.md`
- `tests/unit/test_stage_tree_lifecycle_docs.py` (new)

Module `retire-predicate` (slot 3, branch `feature/sonic/prov-retire-predicate`):
- `scripts/maintenance/retire_stage_trees.sh`
- `test/packs/disk_auto_mgmt_seam_probes.sh`
- `tests/unit/test_retire_stage_trees.py`

Module `keep-crosscheck` (slot 4, branch `feature/sonic/prov-keep-crosscheck`):
- `scripts/maintenance/worktree_retire.py`
- `tests/unit/test_worktree_retire.py`

Union: 12 files, +1550 / −80 vs base. No file is touched by two modules.

## What changed

**(A) DURABLE PROVENANCE AT STAGE TIME.** `scripts/upgrade/stage.sh` now captures BOTH
build-provenance sidecars into a durable receipt that survives the stage worktree: a new
top-level `stage_provenance` key in the release manifest, `be` and `fe` each carrying
`git_head`, `git_dirty`, `artifact_sha256`, `build_at`, `build_tool`, `artifact_path`,
copied VERBATIM from the sidecars (read from the SOURCE tree via lib.sh's
`_provenance_path`/`_provenance_read`, never from the staged payload). A missing,
unreadable or malformed sidecar REFUSES the stage (exit 78, `rm -rf "$STAGE_TMP"` before
the swap-in) — never a half receipt, never an empty value. The receipt is written into
`$STAGE_TMP/manifest.json`, so "receipt exists" ⇔ "release dir exists".
HOME CHOSEN: the release manifest (`releases/<v>/manifest.json`), NOT a journal event —
the journal is a rotating, byte-ceilinged document whose `staged` row format is FROZEN and
greppable by lib.sh `_retention_staged_line`, and the manifest already carries the
canonical non-rotating read path the close gate uses (§7). THE PROPERTY THAT NO
PER-DEPLOYMENT HASH/HEAD IS SERVED TO BROWSERS IS PRESERVED: the FE-sidecar payload
deletion (`stage.sh` FE-sidecar `rm -f`) is untouched, the payload still carries NO FE
provenance sidecar, and the receipt is a manifest field at the release-dir root — never
under `frontend/dist/`.

**(B) CLOSE-RULE CLAUSE.** The runbook gains gate leg **S6 PROVENANCE EVIDENCE PRESENT —
else VOID-BY-ABSENCE**: if the promoted release's sidecars are absent, the close is REFUSED
(`wt-stage-refuse: path=<path> guard=S6 reason=void-by-absence`) and the release's
provenance is declared VOID-BY-ABSENCE (`wt-stage-void: version=<v> tag=<tag>
reason=void-by-absence`). The §4 attestation now reads the DURABLE RECEIPT FIRST and the
SIDECARS SECOND (the receipt wins — it is the stage-time record; the sidecar is the
tree-local copy), and the refusal fires ONLY when BOTH sources are absent: the receipt
alone suffices to close, and the sidecars alone still serve a release staged before the
receipt landed. The same clause and ordering are in the ari ceremony-lane prompt line
(`agents/ari/tools_note.md`, S1-S6, prohibitions and the after-the-promote trigger
unchanged). The runbook's new **§10 PROVENANCE REGISTER** records **v0.32.56** as
VOID-BY-ABSENCE with its evidence.

**(C) RETIRE-RULE DECISION POINTS — DEFAULTS KEPT, NOTHING WIDENED.** DP-1 criterion (b):
**BOTH sidecars** kept (at-least-one NOT applied — it would admit the FE-only
`ensemble-src-wt-stage-v0.32.43` / `-v0.32.44`). DP-2 criterion (a): **detached at a release
tag** kept (branch-attached NOT applied — it would admit `ensemble-src-wt-stage-v0.32.16`,
the in-flight release's stage tree). DP-3: the removal verb for standalone clones that are
class members with no applicable verb (`ensemble-src-wt-stage-bgqpg` v0.32.50 detached
1,434,890,240 B; `ensemble-src-wt-bgqpg-fix` v0.32.53 on branch `sonic/bgqpg-handoff-fix`)
is a **PROPOSAL ONLY** — archive-move into `/home/nea/reclaim-archive/<ts>-<label>/` with
a manifest (the existing archive-first rule), NEVER bare deletion; it executes NOTHING
here (reclaim decisions stay with the typed reclaim lanes; a stage-tree reclaim lane is
barred until 2026-12-12T11:29:45Z). The code was WIDER than the runbook before this
release (BE-sidecar-only; detachment not required) — it is now narrowed to the runbook's
predicate, which is the conservative direction (a narrower class ⇒ fewer removals).

**(D) JOURNAL HYGIENE — THE EVICTION → STAGED-ROW PATH.** Route chosen: **make the keep
rule cross-check that `releases/<v>` exists** (the READ-side repair), NOT clearing or
annotating the `staged` row on eviction (the WRITE-side alternative), because that row's
format is FROZEN and greppable (lib.sh `_retention_staged_line`) and a write-side repair
can only annotate rows written AFTER it lands — the evictions that already happened
carried no annotation, so the historical pins need the read-side repair. **The eviction
path is NOT inert**: the live journal carries **9** `retention_evict` rows as of
2026-12-11 (v0.32.46, v0.32.47, v0.32.42, v0.32.48, v0.32.50, v0.32.51, v0.32.52,
v0.32.53, v0.32.54) — including v0.32.51 and v0.32.52, the very rows this cross-check
repairs. (An earlier draft of the module brief asserted "zero eviction rows"; that was
measured at an older commit and is false today.) The `staged-release` keep role is now granted ONLY while
`<install_root>/releases/<tag>` exists; when it is ABSENT the tag is recorded with the
label `staged-release-void` and the reason token `staged-release-dir-absent` and the tree
falls through to the NORMAL ladder (the ladder's own verdict stands — this change only
un-pins; it removes nothing). An UNKNOWN/unreadable install root never drops a keep role
(the safe direction is to keep). Implemented in BOTH keep-rule implementations with
identical tokens: `scripts/maintenance/retire_stage_trees.sh` and
`scripts/maintenance/worktree_retire.py`.

## What is UNTESTED

- **The receipt's functional paths ARE covered by automated tests as of revision 1.**
  `tests/unit/test_stage_provenance_receipt.py` now runs 5 cases — 2 source pins plus
  receipt content byte-for-byte for BE+FE, missing-sidecar refusal, malformed-sidecar
  refusal — and NONE is skipped. Two caveats, stated rather than hidden: (i) the
  missing-sidecar case must pass `--allow-stale-stage`, because the PRE-EXISTING stage
  freshness guard refuses a missing sidecar BEFORE the receipt capture, so without the
  override the receipt's absent-sidecar branch is unreachable and the case would pass for
  the WRONG reason (the freshness guard's own refusal stays covered by
  tests/test_stage_freshness_guard.sh scenario (iv)). The case asserts on the receipt's own
  refusal WORDING and on no `stage_provenance` being written — never on the exit code
  alone, because a floor refusal exits 78 too. (ii) Each sandbox stage takes ~85 s (an
  orphaned `sleep 15` inherits the command-substitution pipe inside lib.sh
  `_stage_tree_walk`), so the file needs a per-test `@pytest.mark.timeout(300)`;
  pyproject.toml's GLOBAL 30 s timeout otherwise kills the cases. The file takes ~4 min.
  The scratch repo re-pins BOTH floor/stamp constants to its own HEAD with a regex (the
  release-bumper simulation), so a future change to the constants' format makes the re-pin
  a no-op and the cases fail VISIBLY with a floor refusal.
- **No `--apply` run against a real void-staged tree on the live host** (dry-run only).
  The three previously pinned trees now depend on the ordinary ladder plus a complete
  ownership/proc census; nothing was removed by this change.
- **The "at a RELEASE TAG" half of criterion (a)** is enforced only as DETACHMENT: an
  untagged detached tree with both sidecars remains a candidate (base behaviour, not
  widened) and the successor gate refuses it as `tag-not-version-comparable`.
- **No live ceremony-lane close was exercised** against a host tree (docs+prompt only).
- **The §3 S6 leg is not machine-enforced anywhere** — it is a runbook clause + a prompt
  line, by design.
- **Not verified by this lane:** the two BASE-RED legs (`test_persona_neutrality.py`,
  `test_anomaly_report_duty_prompts.py::TestTheSealRePin`) — reproduced IDENTICALLY at
  the base commit `872cafc8c` (1 failed/3 passed and 1 failed/18 passed) and NOT caused by
  this lane; `tests/unit/tools/test_prompt_section_reference_integrity.py` (17 failed at
  base ⇒ 17 failed on the merged tree, NEW=0).
- The stage of v0.32.57 (the first run of this code) is performed by the developer after
  this handoff; its results are in the developer's release report, not in this file.

## Known risks

- **PACK blast radius (closed, verified):** the registered pack `disk_auto_mgmt_seam_probes`
  (`PACKS.md` row 6510) builds BE-only fixtures, so DP-1 took its four fixture trees out
  of the class (3 passed / 6 failed). The FIX went into the FIXTURE (the pack's `add_wt`
  now also writes the FE sidecar at its exact five-level path); the PREDICATE was not
  widened and the pack's N1-N9 assertions are byte-identical to base. Re-verified by the
  developer on the merged tree: **9 passed, 0 failed**.
- **A stale `staged` row can now un-pin a tree whose payload is the only copy.** The
  cross-check drops the `staged-release` role for a release dir that was retention-evicted.
  The reclaim path's §9(iv) carry rule (a class tree's `dist/` + `frontend/dist/` must be
  carried/archived) is the mitigation; it is the reclaim lane's obligation, not this
  lane's. This lane removed nothing.
- **The (D) repair's reach is PER IMPLEMENTATION — the two differ by exactly one tree.**
  The SHELL EXECUTOR `scripts/maintenance/retire_stage_trees.sh` derives a tree's version
  from its TAG (`git describe --tags --exact-match`), so `ensemble-src-wt-stage-v03247`
  resolves to `v0.32.47` and IS reached; measured with `du -B1`, its set is
  {v0.32.51, v0.32.52, v03247} = **4,896,174,080 B** — the commission's headline figure
  exactly. The PYTHON PLANNER `scripts/maintenance/worktree_retire.py` derives the version
  from the NAME (`STAGE_GLOB = "*wt-stage-*"` + `stage_version_tag(base)`), so `v03247`
  parses as `v03247` (≠ the journal's `v0.32.47`) and it is NOT reached there; its set is
  {v0.32.42, v0.32.51, v0.32.52} = **4,888,072,192 B** (3 of 121 candidates change). So the
  executor reaches all three trees the commission named and the planner misses v03247 by
  its name-derived version (anomaly `c1b141c5`) — an earlier draft of this handoff
  claimed v03247 was "not staged-pinned at all", which is true only of the planner.
- **The revision-1 fixes are NOT in the staged artifact (leader ruling).** The four review
  findings are merged to `origin/latest` and PUSHED with NO new tag and NO re-stage:
  `docs/` is not in the release payload, the HANDOFF is not shipped, tests are not shipped;
  the only finding that touches shipped bytes is F4 — a COMMENT in
  `scripts/maintenance/retire_stage_trees.sh`, which IS pinned by `scripts_tree_sha256`.
  So `v0.32.57` remains the staged release at `986dbd10b` and carries the pre-F4 comment
  (its "zero eviction rows" sub-claim); a full rebuild + ~1.5 GiB second stage tree to
  re-cut a release over one comment was ruled disproportionate on a disk-pressured host,
  and an untagged `v0.32.58` with no staged artifact would be a dangling release. The
  residual is disclosed by the leader, not silently absorbed here.
- **The two keep-rule implementations differ in how they derive a tree's version**
  (tag-derived in the shell executor, name-derived in the python planner). They now agree
  on the cross-check and its tokens, but the class derivation still differs.
- **The FE receipt target is pinned to `browser/index.html`** while stage.sh's FE VERIFIER
  falls back to the first file under `browser/`. The divergence is unreachable in a
  sanctioned build (`scripts/upgrade/_build_frontend.sh` refuses to stamp a sidecar for a
  build that produced no `browser/index.html`) and is documented in `stage.sh`; do not
  "fix" it by generalising the receipt to the verifier's target.
- **The FE sidecar is now load-bearing for class membership**: a stage tree whose FE
  sidecar was never built (or was pruned) silently leaves the class and will never be
  reclaimed by this executor.
- **Planning-doc drift (not authority):** `.agents/shared/planning/d2-reclaim-census-helper/`
  still says "S1–S5" after the runbook moved to S1–S6. It is a planning artifact, outside
  every module's FILES.
- **`PACKS.md` row 6510's "Last run" cell still reads `2026-12-05 @ 772d1e8cb`** — it
  asserts a merged-tree claim; the re-stamp belongs to the tester's lane.
- **Executor-family stamp/floor:** this release changes executor-family paths
  (`scripts/upgrade/stage.sh`, `scripts/maintenance/retire_stage_trees.sh`,
  `scripts/maintenance/worktree_retire.py`), so the release bump re-pins the
  `PIPELINE_SCRIPTS_REV` / `PIPELINE_SCRIPTS_FLOOR_COMMIT` pair to the integration-tip
  merge sha (POK `release-01`, D6-8 cadence). The stage-time gates would also pass without
  the re-pin (the old floor stays an ancestor), so this is the belt that makes the
  scripts-pin advance meaningful.
- **Live-side effect of the sanctioned stage seat:** the live `.env` pins
  `ENSEMBLE_UPGRADE_SCRIPTS_DIR=/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade`,
  so the stage's own pin-advance moves that pin tree's HEAD to the new tip. That is the
  stage seat's behaviour, not a hand edit.
- **Ordering hazard:** the receipt (A) and the clause that reads it (B) are separate
  modules; the seam was checked on the MERGED tree — `stage.sh` writes
  `stage_provenance.{be,fe}{git_head, git_dirty, artifact_sha256, build_at, build_tool,
  artifact_path}` and the runbook + ari prompt name exactly that path and those six fields.

## How to verify

On the merged tree (integration tip `f84502d3d`, pre-bump):

    cd /home/nea/ensemble-src-wt-sonic-prov-integ
    V=/home/nea/ensemble-src/.venv/bin/python
    $V -m pytest tests/unit/test_stage_provenance_receipt.py tests/unit/test_retire_stage_trees.py \
        tests/unit/test_worktree_retire.py tests/unit/test_stage_tree_lifecycle_docs.py -q
    timeout 300 bash test/packs/disk_auto_mgmt_seam_probes.sh
    python3 scripts/protection/generate_prompt_artifact_baseline.py --check
    sha256sum -c agents/.prompt-artifacts.sha256 | grep -c ': OK'

Expected on the merged tree (the revision-1 fix tip): 126 passed + 1 skipped (the opt-in
read-only real canary) in the unit leg, `9 passed, 0 failed` for the pack,
`PROMPT-BASELINE: OK — 217` and `217`, and `PASS=48 FAIL=0` from the floor/stamp gate
(`bash tests/test_pipeline_scripts_floor_stamp.sh`).

After the release vehicle (tag `v0.32.57`, staged only — no promote):

    python3 -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.32.57/manifest.json'));print(json.dumps(m['stage_provenance'],indent=2))"
    ls /home/nea/agents-ensemble/releases/v0.32.57/frontend/dist/frontend/browser/ | grep -c build-provenance   # expect 0
    ls /home/nea/ensemble-src-wt-stage-v0.32.57/dist/ensemble-prod.build-provenance.json                     # expect present
    python3 -c "import json;d=json.load(open('/home/nea/agents-ensemble/releases/state.json'));print(d['current'],d['previous'],d['in_flight'],d['pending_op'],len(d['history']))"

Expected: the receipt carries all five commissioned fields for BOTH `be` and `fe`; the
payload carries NO FE provenance sidecar; the live fence still reads
`current=v0.32.56 previous=v0.32.49 in_flight=None pending_op=None` (the history row count
GROWS by the stage rows — the pointer must not move).

## Bash-raises used

none. Every merge/bump/tag/push/stage command ran under the 600 s default; the long
steps (the merged unit suite, the pack, `npm ci && npm run build`, the M4 unit file) ran
in `proc` (background), not as blocking calls.

## Complexity self-assessment

`medium` — the commission's complexity verdict, assessed after the plan-open explore and
the module split and BEFORE the dispatch. Four bounded deliverables with disjoint file
sets, each a one-coder one-shot; no migration, no schema change, no new subsystem. The
coupling that kept it out of `low` was the release vehicle itself (the first run of new
code on the live install dir, the L1 tip-identity gate, the scripts-pin advance) and the
two keep-rule implementations that had to move together. No handover was raised and no
verdict was softened: the modules that turned out harder than briefed (M3's registered-pack
blast radius, M1's pytest-environment hang) were handled as scoped re-briefs and fix-turns
to the owning coder, not as a widening of the commission.
