SONIC-MODULE-BRIEF — fhr-f1-shell-stragglers (REVISION-WAVE module)

TASK: Pin the toolchain caches at every fake-HOME establishment point in these 15 shell harness/pack scripts — including INSIDE every env -i invocation that carries a HOME (exported pins do not survive env -i).

FILES (edit ONLY these):
.agents/coder/RESULTS/2026-11-22-flipprep-mutations/f2/f2_boot.sh
test/packs/drill_ledger_unit_test.sh
test/packs/upgrade_alerting_unit_test.sh
test/packs/preflight_ceremony_readiness_test.sh
test/packs/preflight_watchdog_test.sh
test/packs/promote_soak_fail_fast_integration_test.sh
test/packs/promote_soak_never_green_test.sh
tests/test_adopt_unit.sh
tests/test_deploy.sh
tests/test_promote_launchd_survivorship.sh
tests/test_stage_freshness_guard.sh
tests/test_stage_plugins_tree.sh
tests/test_supervision_e2e.sh
tests/test_supervision_journal.sh
tests/test_watchdog_watcher.sh

MODULE NOTES:
- env -i sites (pins MUST go INSIDE the env -i): f2_boot.sh:41; preflight_ceremony_readiness_test.sh:359,383; preflight_watchdog_test.sh:669; test_watchdog_watcher.sh:196,209; test_promote_launchd_survivorship.sh:144.
- Per-command prefix sites (HOME="$FAKE_HOME" ...): drill_ledger_unit_test.sh:359 (+sweep); upgrade_alerting_unit_test.sh:882; test_deploy.sh:135,161; test_stage_freshness_guard.sh:300,304,319; test_stage_plugins_tree.sh:269,367,406; test_supervision_journal.sh:241,314,364,416; test_supervision_e2e.sh:361,457,532,595; test_adopt_unit.sh:432; promote_soak_fail_fast_integration_test.sh:230; promote_soak_never_green_test.sh:279.
- Preferred form for files with ONE fake HOME established early: a single export block immediately after the fake HOME is established (form a-placement) covers all prefix-assignment children; env -i sites ALWAYS need the pins inside. State the form per file.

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

WORKTREE: /home/nea/ensemble-src-wt-fhr-f1 (absolute path), branch sonic/f1, base 674c0bdd66851590d098c88d8e7d1f36b287ac3b
MERGE ORDER: independent (disjoint files) — merge after none, before none.
REPORT: reply to sonic-developer with the FROZEN [sonic-module-report-v2] shape; per file: path, setter line(s), form (a-g), exact lines added, verification rc.
