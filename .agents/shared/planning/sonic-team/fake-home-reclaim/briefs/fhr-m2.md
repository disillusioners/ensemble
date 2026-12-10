SONIC-MODULE-BRIEF — fhr-m2-drivers

TASK: Pin the toolchain caches at every fake-HOME establishment point in these raw dbpool drivers and planning-scratch scripts (inline HOME=$(mktemp -d) command envs, minted _TMP_HOME/NEW_HOME vars, and Python env dicts).

FILES (edit ONLY these):
.agents/tester/RESULTS/raw/2026-10-29-dbpool-gate-key-evidence/fm/f4a/fm4a_driver.py
.agents/tester/RESULTS/raw/2026-10-29-dbpool-gate-key-evidence/fm/wholetree/driver-fmwt.sh
.agents/tester/RESULTS/raw/2026-10-29-dbpool-gate-key-evidence/mut2/leg1_fence_copy.sh
.agents/tester/RESULTS/raw/2026-10-29-dbpool-gate-key-evidence/mut2/leg1_ladder_baseline_copy.sh
.agents/tester/RESULTS/raw/2026-10-29-dbpool-wholetree-head/driver2.sh
.agents/tester/RESULTS/raw/2026-10-29-dbpool-wholetree-head/aggregate.py
.agents/shared/planning/central-metrics-v1/evidence/p3-scratch/adjudicate_diff_ids.py
.agents/shared/planning/central-metrics-v1/evidence/p3-scratch/prove_grouping_signature.py

MODULE NOTES:
- fm4a_driver.py (~27), driver-fmwt.sh (~31), driver2.sh (~33), aggregate.py (~7): inline HOME="$(mktemp -d)" in a command env (some inside heredoc command strings) — add the pins into that same env.
- leg1_fence_copy.sh: _TMP_HOME=$(mktemp -d) (~35); child env HOME="$_TMP_HOME" (~60).
- leg1_ladder_baseline_copy.sh: NEW_HOME=$(mktemp -d) (~54); an echoed run-form string (~104) AND a child env (~188) — pin both.
- adjudicate_diff_ids.py (~67) / prove_grouping_signature.py (~61): env["HOME"] = str(fake_home) — add pins to the env dict.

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

WORKTREE: /home/nea/ensemble-src-wt-fhr-m2 (absolute path), branch sonic/m2, base 674c0bdd66851590d098c88d8e7d1f36b287ac3b
MERGE ORDER: independent (disjoint files) — merge after none, before none.
REPORT: reply to sonic-developer with the FROZEN [sonic-module-report-v2] shape; include per file: path, setter line(s) found, form used (a-g), exact lines added, verification rc.
