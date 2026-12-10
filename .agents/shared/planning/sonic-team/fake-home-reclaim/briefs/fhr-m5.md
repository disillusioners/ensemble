SONIC-MODULE-BRIEF — fhr-m5-tests-sh

TASK: Pin the toolchain caches in these tests/*.sh scripts and drills (exported fake HOMEs, fixture-dir fake HOMEs, per-command HOME=).

FILES (edit ONLY these):
tests/test_agent_restart_sim.sh
tests/test_dev_sh_exit_trap_scope.sh
tests/test_journal_splice.sh
tests/test_release_journal.sh
tests/test_promote_plugin_staleness.sh
tests/test_guidelines_payload.sh
tests/test_launcher.sh
tests/test_install_root_layer1.sh
test/drills/post_restart_arm_notify_drill.sh

MODULE NOTES:
- test_agent_restart_sim.sh (~88/104) / test_dev_sh_exit_trap_scope.sh (~58/60): FAKE_HOME + export HOME=...
- test_journal_splice.sh: LIVE_HOME=$(mktemp -d) (~788) — pin after the fixture registration.
- test_release_journal.sh / test_guidelines_payload.sh / test_promote_plugin_staleness.sh / test_install_root_layer1.sh: the FIXTURE root is mktemp'd and the fake HOME lives under it — one pin block right after the fixture HOME is established covers all child runs; state the form.
- test_launcher.sh: LP_TEST_DIR is mktemp'd (~1493); many per-test HOME= sites — one export block after the fixture root is established covers all children; state the form.
- post_restart_arm_notify_drill.sh: per-command HOME="$home" (~52) — add pins to that command env.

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

WORKTREE: /home/nea/ensemble-src-wt-fhr-m5 (absolute path), branch sonic/m5, base 674c0bdd66851590d098c88d8e7d1f36b287ac3b
MERGE ORDER: independent (disjoint files) — merge after none, before none.
REPORT: reply to sonic-developer with the FROZEN [sonic-module-report-v2] shape; include per file: path, setter line(s) found, form used (a-g), exact lines added, verification rc.
