SONIC-MODULE-BRIEF — fhr-f2-py-envdicts (REVISION-WAVE module)

TASK: Pin the toolchain caches in these 19 Python harness/test files at every fake-HOME establishment point (env dicts, monkeypatch setters, and documented run-forms). Exported pins do NOT reach a freshly built env dict.

FILES (edit ONLY these):
.agents/tester/harness/eventloop-phase0/child.py
.agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification/probes/G5_truth_table_driver.py
.agents/tester/RESULTS/2026-11-30-token-cost-phase1b-verification/probes/G5_truth_table_driver.py
tests/helpers/preflight_ceremony_probe.py
tests/support/wedge_smoke.py
tests/unit/test_disk_class_ephemeral.py
tests/unit/test_stage_ephemeral_tracked_leg.py
tests/unit/test_worktree_retire.py
tests/unit/tools/test_ephemeral_bash_reconciler.py
tests/unit/tools/test_ephemeral_consolidated_fixes.py
tests/unit/tools/test_git_commit_guard_agents_classification.py
tests/unit/tools/test_git_commit_guard_delta_parser.py
tests/unit/tools/test_git_commit_guard_probe_failclosed.py
tests/unit/tools/test_git_commit_guard_staging_verbs.py
tests/unit/tools/test_promote_launchd_survivorship_python.py
tests/unit/tools/test_upgrade_install_root_layer1.py
tests/unit/tools/test_upgrade_journal.py
tests/unit/tools/test_upgrade_preflight_daemon_side.py
tests/unit/tools/test_upgrade_tools.py

MODULE NOTES:
- env-dict sites (add GOMODCACHE/GOCACHE keys next to the HOME key): child.py:289; wedge_smoke.py:575; preflight_ceremony_probe.py:74; test_disk_class_ephemeral.py:468; test_stage_ephemeral_tracked_leg.py:36,60,90; test_worktree_retire.py:316; test_ephemeral_bash_reconciler.py:220; test_ephemeral_consolidated_fixes.py:70,186,256,271,296; test_git_commit_guard_agents_classification.py:50; test_git_commit_guard_delta_parser.py:125,157,239; test_git_commit_guard_probe_failclosed.py:43; test_git_commit_guard_staging_verbs.py:47; test_upgrade_journal.py:164,489,3161; test_upgrade_preflight_daemon_side.py:928; test_upgrade_tools.py:606,654,2446,2475; test_upgrade_install_root_layer1.py:326,629,660,680.
- monkeypatch sites in the SAME files (add monkeypatch.setenv GOMODCACHE/GOCACHE alongside): test_upgrade_journal.py:1416; test_upgrade_preflight_daemon_side.py:1040,1059; test_upgrade_install_root_layer1.py:561,588.
- test_promote_launchd_survivorship_python.py:81 is an env -i inside a shell string — pins go INSIDE that env -i.
- G5_truth_table_driver.py (both): docstring run-form HOME=<FAKE_HOME> (form f) — add the pins into the documented command.

FENCES (binding):
- COMMISSION: Emperor's direct order 2026-12-10T03:1xZ ("Yes, fix it (also clean up fake homes)") — Part 2 root-cause fix. House harnesses set HOME=$(mktemp -d) for hermeticity; Go derives GOMODCACHE=$HOME/go/pkg/mod and GOCACHE=$HOME/.cache/go-build, so every run silently buys a fresh module cache (network+disk) and a fresh build cache (recompile everything). The shared caches are healthy and bypassed: /home/nea/go/pkg/mod (2,070,781,122 B; holds the go1.26.0 toolchain), /home/nea/.cache/go-build (1,391,584,428 B), uv cache /home/nea/.cache/uv (319,048,101 B).
- RULE (verbatim): "A HERMETIC FAKE HOME MUST NOT CAPTURE THE TOOLCHAIN CACHES — pin GOMODCACHE and GOCACHE (and PIP_CACHE_DIR/UV_CACHE_DIR where relevant) to shared, content-addressed paths; a fresh $HOME silently buys a fresh module cache, costing disk, network and compile time on every run."
- FIX VALUES (exact): GOMODCACHE=/home/nea/go/pkg/mod ; GOCACHE=/home/nea/.cache/go-build ; where the harness or its children run pip/uv or install Python deps also PIP_CACHE_DIR=/home/nea/.cache/pip ; UV_CACHE_DIR=/home/nea/.cache/uv.
- XDG NOTE: XDG_CACHE_HOME also redirects Go's default GOCACHE (os.UserCacheDir), so an explicit GOCACHE pin is required even where XDG_* is already overridden.
- FORMS (use the file's own shape; state which form per file in your report):
  (a) shell `export HOME="$FAKE_HOME"` -> immediately after: `export GOMODCACHE=/home/nea/go/pkg/mod` and `export GOCACHE=/home/nea/.cache/go-build` (+PIP/UV where relevant);
  (b) shell per-command env (`HOME="$X" cmd` / `env -u ... HOME="$X" cmd`) -> add the pin assignments into that same command env;
  (c) shell sourced helper that exports HOME at source time -> export the pins right after so every consumer inherits;
  (d) Python env dict (`env["HOME"]=...`, `env={...}`) -> add the same keys right after / inside the dict;
  (e) Python in-process session fixture (`os.environ["HOME"]=...`) -> also set os.environ["GOMODCACHE"]/["GOCACHE"];
  (f) docstring "Run (house form)" that documents `HOME="$(mktemp -d)" ...` -> add the pins into the documented command (it IS the house harness form operators run);
  (g) where the file already captures TRUE_HOME (or a real-home variable), a TRUE_HOME-derived pin resolving to the same shared paths is acceptable — state which form you used per file.
- HERMETICITY PRESERVED: HOME stays the fake dir; ONLY the caches are pinned. Do not change any other env var; do not touch config/credentials/state paths; do not alter escape guards, fences, or cleanup logic.
- SCOPE: harness/test scripts only — no production code, no config outside the harnesses, no service restart. Never touch /home/nea/reclaim-archive, Android system.img, Android AVD qcow2. Do NOT run go/pip/uv/builds/tests — this is an edit + syntax-check task only.
- FILES: edit ONLY your listed files (disjoint partition). If a listed file has NO fake-HOME setter on inspection, report it as NO-OP with evidence — do not invent a change. Never edit a file outside your list.
- VERIFY (mandatory, report each): `bash -n <file>` for every edited .sh (rc must be 0); `python3 -m py_compile <file>` for every edited .py (rc must be 0).
- COMMIT: in your worktree only, pathspec-limited: `git add -- <your files>` ; `git commit -m "..." -- <your files>`. NEVER `git add -A`, NEVER `git stash`, NEVER push, NEVER touch other worktrees.
- STYLE: match the file's existing style; minimal diff — only the pin lines (a short trailing comment is fine where the file's style has comments).

REVISION-WAVE ADDENDUM (binding):
- This module exists because an integration review found fake-HOME establishment points OUTSIDE the original census. Your job is the same one-line pin-append class — no refactoring.
- REACHABILITY RULE: exported pins do NOT survive 'env -i' or a freshly built env dict or a scrub list. Any env -i / fresh env-dict / env-scrub builder that carries a fake HOME must carry the pins INSIDE it.
- SWEEP: after fixing the named sites, sweep EVERY file in your list for any other fake-HOME establishment point (shell export, per-command env, env -i, sourced helper, Python env dict, os.environ/monkeypatch setter, documented house run-form) and pin those too. Report every site you found and every site you pinned.
- If a site's HOME is a REAL-home passthrough (e.g. os.environ.get("HOME")) or a test-data string, leave it and report why.

WORKTREE: /home/nea/ensemble-src-wt-fhr-f2 (absolute path), branch sonic/f2, base 674c0bdd66851590d098c88d8e7d1f36b287ac3b
MERGE ORDER: independent (disjoint files) — merge after none, before none.
REPORT: reply to sonic-developer with the FROZEN [sonic-module-report-v2] shape; per file: path, setter line(s), form (a-g), exact lines added, verification rc.
