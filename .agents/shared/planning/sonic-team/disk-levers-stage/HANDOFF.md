# HANDOFF — disk-levers-stage (sonic integration, STAGE ONLY)

- Commission: disk-levers-stage — two changes carried from the completed disk-levers investigation (job c9faee14). STAGE ONLY; no live promote.
- Base: origin/latest = ce13f29bb ("! New version 0.32.11", v0.32.11)
- Integration branch: sonic/disk-levers-stage (local; the release tip was pushed as origin latest)
- Integration merge tip M: 7cc13f00f284dc226c60839945929e68b48df76e
- Release tip (pushed + tagged + staged): 859a28382ce6679481207e7279740125e447f73a
- Tag: v0.32.12 (annotated, unsigned; object 29fc931afb85735a9e13b3a3d3565a05e3668c2a, peeled 859a28382ce6679481207e7279740125e447f73a)
- Staged release: /home/nea/agents-ensemble/releases/v0.32.12 — NO flip performed (current -> releases/v0.32.10, untouched)
- Memo locate: ONE bounded attempt (grep LOCK_TIMEOUT|pytest-of-nea across .agents/** and /tmp top-level + a name find) found NO investigation memo — only incidental hits (2026-10-29 tester chunk logs; unrelated /tmp scratch files). This handoff is authored from the commission brief + the 2026-12-03 receipt, as the brief directs.

## Files touched across modules

Module A — pytest-stale-lock (branch mod/disk-levers-pytest-stale-lock, commit 5f596efd2036a24ce6f74fc38052fc376319b394):
- scripts/run_tests_scrubbed.sh — PURE INSERTION (+82 lines, 0 minus-lines): `pytest_sweep_stale_locks()` invoked immediately before the final `exec .venv/bin/pytest "$@"`; the existing env-scrub / leak-gate behaviour is untouched.
- pyproject.toml — +3 lines in [tool.pytest.ini_options]: one comment + `tmp_path_retention_count = "3"` + `tmp_path_retention_policy = "all"` — these DOCUMENT pytest's existing defaults and are NOT a behaviour change.

Module B — maintainer-disk-skill (branch mod/disk-levers-maintainer-disk-skill, commit 82fcba2e644fd6ef576843948f3dbdf257564815):
- agents/maintenancer/skills-template/lane-disk-sweep.md — v1.1.0 -> v1.2.0 IN PLACE; ALL v1.1.0 content byte-preserved (five fence clauses, the 2026-12-01 block + its normalisation note, ground truths, dispatch grammar, weekly procedure); new `<!-- BEGIN ADDED 2026-12-03 ... -->` block with eight evidence-anchored sections. New file: 30,470 B, sha256 89ad9ec7155e0d57c4b68596b16cec7b592397e163d62e84795ab5007c952922.
- agents/maintenancer/skill-set.yaml — `lane-disk-sweep` row version "1.2.0" (original description sentence kept, extended). Skill set stays exactly 13 (in-place revision; no disk-cleanup.md created).
- tests/unit/test_disk_sweep_fence.py — SCOPE EXTENSION, flagged for the leader: `test_lane_disk_sweep_marker_integrity` extended to a proven three-step provenance chain (strip 2026-12-03 block -> revert 1.2.0->1.1.0 = b7a23d94…1e72 / 23,563 B; strip 2026-12-01 block = 8,482 B / 79dfd220…; revert 1.1.0->1.0.0 = base 64f02c5a…). The pre-existing two-step assertions cannot pass with a v1.2.0 frontmatter; the pin had to travel with the version bump.

Release choreography (integrator; outside the feature fileset, per the project's release-cut procedure):
- 362648566 — floor pair bumped: PIPELINE_SCRIPTS_REV (scripts/upgrade/lib.sh) + PIPELINE_SCRIPTS_FLOOR_COMMIT (daemon/tools/upgrade_tools.py) = M = 7cc13f00f284dc226c60839945929e68b48df76e, in ONE commit via scripts/bump-pipeline-floor.sh (release-cut-02: both equal the step-1 MERGE sha, not the bump sha).
- 859a28382 — "! New version 0.32.12": pyproject.toml, daemon/__init__.py, tests/test_api.py, uv.lock.
- agents/.prompt-artifacts.sha256 — UNTOUCHED: `generate_prompt_artifact_baseline.py --check --tree` reported 217 artifacts OK before and after; skills-template/*.md is depth-3 and not in VERSIONED_PROMPT_ARTIFACTS.
- NOT committed: the ~100 MB READ-ONLY receipt evidence dir (.agents/maintenancer/RESULTS/evidence/disk-cleanup-20261203T005441Z/).

## What changed

Module A behaviour: before pytest starts, the wrapper sweeps `<root>/pytest-<n>/.lock` files where root = `PYTEST_STALE_LOCK_ROOT` (default /tmp/pytest-of-nea). Only directories directly under the root named pytest-<digits> are considered; nothing else in the root is touched. A lock is removed ONLY when its whole trimmed content is a strict numeric PID (^[1-9][0-9]*$ — pytest writes exactly str(os.getpid()) with no newline; the strict gate means a foreign/corrupt lock is skipped, never deleted), the liveness probe fails, AND no live /proc cwd/exe reference to the dir is found. Removal deletes ONLY the .lock file (never a dir, never the root, never garbage-*/pytest-current); pytest's own keep-3 retention then prunes at session exit (its `ensure_deletable` treats a lock as dead only on 3-day lock-mtime — it never reads the PID). Errors warn to stderr and continue; the sweep never aborts the run or changes its exit code; a clean run (nothing to remove) prints nothing. The wrapper never sets PYTEST_DEBUG_TEMPROOT (the memo's optional Emperor decision is left out).

Module A documentation: the two pyproject keys are pytest's own defaults (tmpdir.py: defaults "3" and "all"; reads at :89/:95). The count is written in STRING form `"3"` as type-faithful (the option is declared type="string"); both TOML int and string forms were proven to load identically and the ini probe reads count='3' / policy='all' with no error.

Module B content: the 2026-12-03 receipt is now operational knowledge in the skill — inclusive census (132 house / 427 tmp / 559 roots; 506 unique registered worktree paths; 375 /tmp-homed; 0.90 s inclusive read); the fence's scope (REGISTRY-INTEGRITY ONLY: 131/131 house paths refused, 112 git_is_file + 19 registered_worktree, FENCE_OK=0; a /tmp path is REFUSED_ENUMERATION_ERROR by construction so the fence authorises nothing in /tmp — guard (a) over the inclusive registry is the sole /tmp authority); manifest-before-remove + the unescaped multi-line rm stderr defect (16,081 rows / 9,644 garbage; rebuilt from guard logs 11 + 6,425 = 6,436 decision lines to 6,436 data rows); class exhaustion (5,405 dirs / 1,921,230,967 B = 1.79 GiB, largest dir 1.87 MB); df ceiling vs TRUE ratio (95->91 display vs 94.46%->90.17% true; the threshold rule is the true ratio, not df); whole-candidate secret refusal (113 dirs / 48,612,633,102 B = 45.27 GiB; 8-pattern union; any depth — a benign first hit does not narrow the scan); per-removal liveness (fresh inclusive registry re-read, 0.86-1.02 s, timeout 10/repo, + /proc scan) and the _MEI* PyInstaller dirs (one mapped by the running frozen daemon; guard-log-class2.txt:6548 `b=[EXCLUDE:live ref /tmp/_MEIkoruQe/base_library.zip]`; proc-references-class2.txt:28-30); and the run outcome (844 paths removed; 10.829 GiB gross / 9.846 GiB net; registry intersection 0/0 before and after; status degraded).

Integration/release: module branches merged --no-ff in order (a80132130 module A, 7cc13f00f module B; no conflicts; merged trees byte-identical to each module branch). Release cut: floor pair pinned to the merge sha; version 0.32.12 bumped; annotated tag at the bump; pushed `sonic/disk-levers-stage:latest` then `refs/tags/v0.32.12`; the stage worktree was created detached at the tag with dist/ and frontend/dist/ removed, npm ci + _build_frontend.sh run, and stage.sh live assembled releases/v0.32.12 (rc=0). The staged payload carries the v1.2.0 skill (frontmatter, registry row, and the 2026-12-03 block all verified in the payload) and the agents tree hash is bound in manifest.json. No flip: promote.sh still owns `current`.

## What is UNTESTED

- Module A's /proc cwd/exe branch is reasoned-not-forced: no gate manufactured a live-cwd-inside-dead-lock directory. It is a skip-only conservatism exercised implicitly as a no-match on every gate run.
- Gates 3 (xdist isolation, -n 2) and 4 (clean-run byte identity) were proven on module A's branch but NOT re-executed on the merged tree; the wrapper file was verified BYTE-IDENTICAL between branch and merged tree (sha256 0ab6e2fbff1f...), so the coverage is by content identity, not re-execution. Gates 1 (live-holder pin), 2 (dead-lock pruning + mutation) and the ini probe WERE re-executed on the merged tree.
- The staged release was NOT booted or smoked (stage-only commission; no promote, no boot sweep). Nothing verifies the frozen binary's runtime behaviour in this lane.
- PID recycling: a dead lock-PID later reused by an unrelated live process whose cwd/exe is elsewhere still defeats the liveness probe and the /proc check — undetected by design (would need lock-ownership semantics, out of scope).
- Stage-time informational WARN: tool-usage-artifacts drift between the committed dev-mode allowlists.json and the regenerated payload (key `agents`). The payload is regenerated from the staged tree (correct by construction); the committed artifact's drift was not investigated in this lane.
- The reconcile of the commission's "~744 registered /tmp worktree paths" against the receipt's 375 /tmp-homed is FLAGGED, not resolved (see Known risks).

## Known risks

- PID-recycling residual (above) and sweep cost: the /proc pass runs once per dead-lock candidate, O(candidates × processes); at the real root's scale (23 entries today) this is cheap.
- Gate 4's byte-identity comparison is modulo pytest's own wall-clock duration token (2.54s vs 2.61s), normalized on both sides before cmp; the coder states this plainly.
- Receipt-prose arithmetic slip, independently re-measured: the receipt says the manifest is "6,444 lines = 7 header + 1 column + 6,436 data"; the artifact is 6,442 lines = 5 header + 1 column + 6,436 data (NF histogram clean, 0 malformed; the load-bearing 6,436 / 844 / 187 / 5,405 are exact). The skill text carries only the load-bearing figures.
- CONTRADICTION FLAGGED (not reconciled): the commission says "~744 registered /tmp worktree paths"; the receipt says 375 /tmp-homed, 506 unique total, 559 roots. The skill text writes the receipt's numbers.
- Wording delta flagged: the commission's "a keystore.properties deeper in the same candidate" example does not appear anywhere in the receipt; the receipt carries `keystore*` in the pattern union and states whole-candidate refusal at any depth. The skill text uses the receipt's actual wording.
- Citation nudge recorded: the commission cited tmpdir.py:89 as the default; :89 is the READ. The count default measures at :228 (not :227 — :227 is the help= line), policy default :238.
- Policy deviation on the pyproject count: string form `"3"` rather than bare int, chosen as type-faithful; both forms proven to load; getini returns '3'.
- Release-cadence coupling: the floor pair now names the integration merge 7cc13f00f, so a future merge that lands ceremony-relevant scripts/upgrade semantics must re-pin the pair. stage.sh also ADVANCED the pinned scripts checkout (/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade) from ce13f29bb to 859a28382 — expected stage machinery.
- The HANDOFF commit sits on the local feature branch ABOVE the tagged/pushed tip (intentional: the release tip must equal the tag). origin/latest = the tag = 859a28382; the handoff commit is not pushed.

## How to verify

On the merged tree (/home/nea/ensemble-src-wt-disk-levers-stage):

    cd /home/nea/ensemble-src-wt-disk-levers-stage
    git log --oneline ce13f29bb..HEAD          # 2 module commits + 2 merges + pair bump + version bump
    git diff --name-only ce13f29bb HEAD        # exactly 5 feature files (pre-release)
    bash -n scripts/run_tests_scrubbed.sh
    ENSEMBLE_SELF_ENV=dev .venv/bin/pytest -q -p no:cacheprovider \
      tests/unit/test_disk_sweep_fence.py tests/unit/test_maintenancer_skill_versions_consistent.py \
      tests/unit/test_skill_dispatch_grammar.py tests/unit/test_maintenance_acceptance_map.py \
      tests/unit/test_maintenancer_team_members_within_team.py tests/unit/test_maintenance_results_root_equivalence.py   # 216 passed
    ENSEMBLE_SELF_ENV=dev .venv/bin/pytest -q -p no:cacheprovider tests/unit/agents/test_aegis_security_family.py -k baseline   # 12 passed
    python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree "$PWD"   # 217 OK, rc=0

Gate recipes (SCRATCH ONLY — never invoke the wrapper without BOTH overrides on mktemp sandboxes; the real /tmp/pytest-of-nea has live entries):
- live-holder pin: write a live `sleep 300` PID into <sandbox>/pytest-of-nea/pytest-0/.lock, run `ENSEMBLE_SELF_ENV=dev PYTEST_STALE_LOCK_ROOT=<sandbox>/pytest-of-nea PYTEST_DEBUG_TEMPROOT=<sandbox> scripts/run_tests_scrubbed.sh --version` -> rc=0, lock survives, silent; end the holder process -> lock removed with one stderr line.
- dead-lock pruning: six verified-dead-PID locks pytest-0..5, run a tiny tmp_path test through the wrapper -> six removal lines, exactly pytest-4/5/6 remain (keep-3). Mutation: point PYTEST_STALE_LOCK_ROOT at an empty sandbox -> 0 removals, 7 dirs, locks intact.

Release/remote (read-only):

    git -C /home/nea/ensemble-src ls-remote origin latest refs/tags/v0.32.12 'refs/tags/v0.32.12^{}'
    # latest = 859a28382… = ^{} ; annotated object 29fc931a…
    ls /home/nea/agents-ensemble/releases/v0.32.12
    python3 -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.32.12/manifest.json'));print(m['version'],m['binary_sha256'][:16],m['rollback_safe'])"
    readlink -f /home/nea/agents-ensemble/current     # must still be releases/v0.32.10 (no flip)
    grep -m1 '^version:' /home/nea/agents-ensemble/releases/v0.32.12/agents/maintenancer/skills-template/lane-disk-sweep.md   # 1.2.0

## Bash-raises used

none — every foreground command stayed within the default 600 s rule; the long stage build (npm ci + FE build + PyInstaller + staging) ran as a background process (proc-559bf134, exit 0), not as a raised bash call.

## Complexity self-assessment

medium — two small, byte-disjoint modules (a deletion-adjacent bash sweep gated with mutation legs, and an evidence-driven skill revision), plus one necessary test-pin extension and a standard stage-only release cut. No handover was raised; no module failed or was dropped.
