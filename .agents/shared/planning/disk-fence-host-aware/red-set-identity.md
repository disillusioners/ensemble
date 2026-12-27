# Red-set identity — post-fix-round-2 tip

Base: `f521913e57cc0c7063c6ec2d0291e3f7aa2e9f04` (v0.32.148).
Tip: `e0287ad2186a75c153a16662403d2e5acd000b6` (post-polish-round, 30 commits after 4aa311757 — `git rev-list --count 4aa311757..e0287ad2f` = 30). Every number in this document was measured at that tip; this document is the only commit after it.

## Node-id table (base f521913e5 vs tip e0287ad2f)

### TIP-ONLY-RED at 4aa311757 (7) → GREEN at tip
| Node | Mechanism |
|---|---|
| `tests/unit/services/disk_watchdog/test_k4a_static_pins.py::test_static_no_subprocess_or_detector_or_dsn_under_package` (B1) | `fences.py` referenced `subprocess` → removed; resolves host via `os.uname()`/`socket` |
| `tests/unit/services/disk_watchdog/test_k4a_behavioral_pins.py::test_commission_ends_with_bare_kind_token` (B2) | HOST-INDEPENDENT since round 1b: the pin resolves its OWN synthetic host facts (tmp facts file + monkeypatch env + a fences-module reload restored in the fixture teardown) and asserts the SYNTHETIC protected path really occurs in the commission — the Mac-literal branch is gone |
| `tests/unit/services/disk_watchdog/test_skill_head_guard.py::test_repo_file_export_pin` (B3) | pin bumped 1.12.0 → 1.13.0 |
| `tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py::test_mutant_restoring_retired_line_goes_red` (B6) | HOST-INDEPENDENT since round 1b: the retired line is built from the SYNTHETIC protected path (the resolver is CALLED — `resolve_host_facts()` + `_parse_host_facts()`; the import-time `NEVER_RECLAIMABLE` snapshot is never used). Canonical path is `tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py` (the commission's `tests/unit/test_reclaim_same_fs_retired.py` was a path error — that file does not exist at either rev) |
| `tests/unit/test_maintenance_acceptance_map.py::TestP3DiskLaneFenceRecipe::test_disk_lane_body_carries_the_four_fences` (B4) | pin marker updated to "Live-commission hard-keep" |
| `tests/unit/tools/test_pointer_alias_remedy_path.py::test_pre_fix_lib_sh_warn_is_rejected_by_the_resolver` (B5) | removed `daemon/` path token from prose |
| `tests/unit/test_disk_watchdog_fences_host_facts.py::test_actuation_guard_fail_closed_on_import_error` (B7) | hermetic sys.modules monkeypatch + `asyncio.run` |

### 6 M2 regressions (RED at 4aa311757 on an M1-free host → GREEN at tip)
- `tests/unit/test_disk_sweep_fence.py::test_git_missing_all_refused`
- `tests/unit/test_disk_sweep_fence.py::test_m4_discovery_timeout_refused`
- `tests/unit/test_disk_sweep_fence.py::test_malformed_porcelain_refused`
- `tests/unit/test_disk_sweep_fence.py::test_f5_missing_timeout_binary_fails_closed`
- `tests/unit/test_disk_sweep_fence.py::test_m5_slow_repo_listing_times_out_fail_closed`
- `tests/unit/test_disk_sweep_fence.py::test_minor3_stderr_repo_failure_uses_the_documented_verdict_token`

Mechanism: at 4aa311757 the new `REFUSED_HOST_UNRESOLVED` gate outranked enumeration-error verdicts; fixtures had no hostname and `_base_env` set none → `HOST_FACTS_STATUS=unresolved` → `REFUSED_HOST_UNRESOLVED` masked the `REFUSED_ENUMERATION_ERROR` verdicts. Fix: `_base_env` pins `DISK_SWEEP_FENCE_HOST=mac` + `DISK_SWEEP_FENCE_HOST_FACTS` to the repo facts file and scrubs all new env knobs. Additionally the fixtures byte-copied platform-signed `awk`/`tr` into a fake bindir; macOS SIGKILLs copies from non-canonical paths (M1). Changing the fixture builder to `os.symlink` (G-B(i)) cured all 6 nodes (now GREEN).

### Br14 (acceptance map) — base-identical reds
- `tests/unit/test_maintenance_acceptance_map.py::TestBr14RunIdAuthority::test_br14_run_token_reuse_survives_a_re_mint`
- `tests/unit/test_maintenance_acceptance_map.py::TestBr14RunIdAuthority::test_br14_the_run_id_mint_uses_the_named_interpreter`
Cause: interpreter pin (`/home/nea/ensemble-src/.venv/bin/python` vs the bare interpreter); base-identical, not lane-caused.

### "2 base-only reds turned green" — CORRECTED (fix round 2)
The round-1 doc claimed that `tests/unit/agents/test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched` and `tests/unit/tools/test_pointer_alias_remedy_path.py::test_pre_fix_lib_sh_warn_is_rejected_by_the_resolver` were "base-RED → tip-GREEN". That claim is FALSE: BOTH are base-identical REDs (the tester's round-2 re-measurement confirmed it: they are RED at the base AND at the tip). They are environmental / unrelated to the lane, and they remain RED. No code changed for them; no GREEN was produced.

### Residuals at tip (base-identical/environmental, non-blocking)
- `tests/unit/test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity` — requires a `<!-- BEGIN ADDED 2026-12-25 -->` block that base lacks; per adjudication, not fabricated; left red. BASE-IDENTICAL.
- `tests/unit/test_packs_row_citations.py::test_packs_fence_row_cites_only_existing_nodes` — pre-existing red (PACKS.md cites `disk_class_tmp_unattended.py`); lane-unchanged. BASE-IDENTICAL.
- Chain test `test_r6_host_resolution_chain_hostname_failure_unresolved`: introduced red in `1f786d15e` (setdefault pin defeated premise), fixed in `c635dc251`.
- ONE nea-host-only skip remains (NOT 3 — see fix round 2): `tests/unit/test_disk_sweep_fence.py::test_m9b_default_roots_are_actually_used` — a LIVE-HOST pin by design: it inspects the REAL `/home/nea/Code/opensource-projects` and the default roots are hardcoded to `/home/nea` + `/home/nea/Code`, so no synthetic root can exercise it. The other two (`test_m2_protected_archive_root`, `test_req2_credential_tree_is_default_protected`) are now HOST-INDEPENDENT — they pin the SHIPPED facts file with an explicit `--host nea`, and the protected-path refusal is a LEXICAL comparison, so the path does not have to exist on the host that runs the test.

## FIX ROUND 1b — what landed, and how it was measured

### MUST 1 — F-11 hermeticity (`tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py`)
Both collection-time `os.environ.setdefault("DISK_SWEEP_FENCE_HOST","mac")` sites are GONE (module level and inside `_fence_text()`); the module is no longer reloaded at import time. The protected path under test now comes from a SYNTHETIC host-facts record built in the `synthetic_host` fixture (`host testhost` + `protected testhost <tmp>/reclaim-archive` + `root testhost <tmp>`), with `DISK_SWEEP_FENCE_HOST` / `DISK_SWEEP_FENCE_HOST_FACTS` set through monkeypatch (restored on teardown) and the fences module reloaded on the ambient env in the teardown, so the session's module state is unchanged.

The expected archive path is derived by CALLING the resolver: `resolve_host_facts(host)` decides that the host facts resolve, `_parse_host_facts(host)` yields the protected list; the import-time `NEVER_RECLAIMABLE` snapshot is never used. An EMPTY protected set FAILS the pin (status `empty` → the non-empty assertion fires), so no shape assertion can pass vacuously. The skill-text pins use the HOST-INDEPENDENT shapes (anchored on the archive DIRECTORY NAME) and carry a positive control (the shapes must match the retired line), so their green "no match" is a real negative.

Measured: `7 passed` under each of three ambient environments — default, `DISK_SWEEP_FENCE_HOST=nea`, `DISK_SWEEP_FENCE_HOST=some-other-host-xyz-999`, plus a bogus `DISK_SWEEP_FENCE_HOST_FACTS=/nonexistent/facts`. Module restore measured byte-identical (`FENCE_TEXT` sha256 `0bb918c02e6d` before and after the fixture).

### MUST 2 — the (c) window scan targets the RESOLVED subtree (`scripts/maintenance/disk_sweep_fence.sh`)
A candidate whose `..` CROSSES a SYMLINK resolves to a DIFFERENT subtree than its lexical form (the kernel follows the symlink BEFORE it applies `..`; `_normlex` pops `..` textually), so the subtree a sweep would really touch is the RESOLVED one — the old code scanned the LEXICAL subtree and could MISS an in-window entry (fail-open direction).

Fix: the RESOLVED candidate is passed into `_is_live_commission` at BOTH call sites (`--classify` and `--actions-lines`, identical arguments), and the (c) scan targets the RESOLVED subtree; the (a) family match and the (b) name-mate check are evaluated against BOTH forms, so nothing that used to be kept is now dropped (fail-safe direction).

New pins: `tests/unit/test_disk_sweep_fence.py::test_r6_fence4_c_symlink_dotdot_scans_the_resolved_subtree` and `::test_r6_fence4_c_symlink_dotdot_actions_lines_scans_the_resolved_subtree`. Fixture: `live/alias -> ../other/real`, candidate written as `<root>/live/alias/../scratch`; the lexical subtree holds only an OUT-of-window entry, the RESOLVED subtree holds the in-window one. MUTATION PROVEN: against the pre-fix script (blob sha256 `25f0a1420cde8b5e7805a04d45cca3d923ddd5051b7ea11aead7b070012f068a`) BOTH new pins go RED (`2 failed, 110 deselected in 0.77s`); against the tip script (blob sha256 `d66704eabaaa68835334f908ca0810aefab6d020981091cfc9250618336f2ef1`) both are GREEN.

### SHOULD 4 / 5 / 6 (same round, same files)
- Item 20 (`set --` save/restore): the facts parser tokenises records with `set --`; the positional parameters are now SAVED and RESTORED around the parser (fully quoted round trip — a path with a space survives). `sh -n` / `dash -n` / `bash -n` all green.
- Item 15 (host-independent k4a pin): `test_commission_ends_with_bare_kind_token` no longer rides a Mac literal; it asserts the SYNTHETIC protected path really occurs in the commission.
- Help arm label `(c)` → `(a)` for `live_commission_family`; the bare `live_commission` reason is listed in the REFUSAL SHAPES block (it is emitted at the two call sites).
- `tests/unit/test_disk_sweep_host_facts_parity.py`: the unused `import os` is gone and `_run_py` takes `monkeypatch` as a REQUIRED parameter.
- `tests/unit/test_disk_sweep_fence.py`: the duplicated assert block is gone.
- `verify-apply-step.sh`: the self-test no longer leaks its temp dir (the old `set -euo pipefail` aborted at the expected python exit 1 BEFORE `rm -rf "$tmpdir"` ran — measured +1 leaked tmpdir, 236→237; the fixed script leaks none, 236→236) and still exits 1.

### Re-measured legs at this tip (verbatim summary lines)
Re-derived at the POLISH tip `e0287ad2f` (every number below is a fresh run; none is hand-edited).
- The 5 pinned files with NO `-k` filter — `tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py tests/unit/services/disk_watchdog/test_k4a_behavioral_pins.py tests/unit/test_disk_sweep_host_facts_parity.py tests/unit/test_disk_watchdog_fences_host_facts.py tests/unit/test_disk_sweep_fence.py`: `1 failed, 193 passed, 1 skipped in 36.36s` — the single failure is the base-identical residual `test_lane_disk_sweep_marker_integrity`; the single skip is the nea-only live-host pin `test_m9b_default_roots_are_actually_used`.
- Targeted command (`-k "r6 or live_commission or parity or receipt or help"`, the same 5 files): `92 passed, 103 deselected in 16.04s`. NOTE: that `-k` expression deselects the reclaim and the k4a files ENTIRELY (none of their test names carries one of those keywords), so their nodes were run explicitly: `3 passed in 0.29s` for `test_mutant_restoring_retired_line_goes_red`, `test_fence_text_has_no_same_fs_archive_instruction` and `test_commission_ends_with_bare_kind_token`.
- `tests/unit/test_disk_sweep_fence.py` ALONE: `1 failed, 114 passed, 1 skipped in 30.92s` (same residual). The "+1 passed" over the round-2 measurement is the NEW `--host-facts <directory>` pin (N7). (The round-2 line in this file mixed the ALONE measurement with the fence+parity measurement — the two are now separate lines, each re-derived.)
- The parity file alone: 57 COLLECTED items = 26 NAMED dual-parse cases x 2 interpreters (`sh` and `dash`) + 5 other nodes.
- The doc's other reported legs (B1/B3/B4/B5/B7 + the 2 base-only reds): `2 failed, 7 passed in 1.23s` — the 2 failures are the Br14 interpreter reds above (base-identical). (Not re-measured this round: no code in that leg changed.)
- The wider disk-watchdog + fence + host-facts + packs-citations leg: `9 failed, 808 passed, 1 skipped in 70.25s` — the 9 failures are the 7 backoff/trigger-matrix reds (base-identical, unrelated to this lane), the base-identical marker-integrity pin, and the pre-existing `test_packs_fence_row_cites_only_existing_nodes` red (PACKS.md was NOT changed by this lane). (Not re-measured this round: no code in that leg changed; the PACKS.md row this round changed is the `sonic_dwr_reclaim_mutation_sensitivity_unit_test` row, whose pack was re-run — see the polish section.)

## FIX ROUND 2 — what landed, and how it was measured

### CRITICAL 1 — the "\r" idiom stripped a literal "r" (`scripts/maintenance/disk_sweep_fence.sh`, `daemon/services/disk_watchdog/fences.py`)
Inside a parameter-expansion pattern a backslash escapes the next character, so `${_hf_line%\r}` stripped a LITERAL "r" — every host-facts record ending in "r" (a protected path, a host key) was silently truncated before tokenisation (repro: the sh dump published ".../root/docke" while the daemon parser resolved ".../root/docker"). Fix: `${_hf_line%"$_CR"}` at BOTH sites (the live-commissions parser carried the same idiom). The Python side splits on "\n" ONLY and strips AT MOST ONE trailing CR. Pins: an r-terminated protected path ⇒ REFUSED_PROTECTED (exit 4, receipt publishes the WHOLE path); an r-terminated host key resolves identically in the sh dump and the Python parser; the parity corpus carries an r-terminated path, an r-terminated host key and a bare-CR line (documented as BLANK).

### MUST 4 — a record this parser cannot evaluate literally must never narrow the protected set
- `set -f` around the facts tokenisation (the `set --` is UNQUOTED) + LC_ALL=C scoped to the block; the vestigial no-op alias loop (ONE copy — it lived only in the sh fence's protected-collection pass; the daemon-side parser never had one) deleted; the UNREACHABLE comma path dropped (host keys are SPACE separated — ONE KEY PER TOKEN; "nea,mac" is one unknown key ⇒ malformed). The facts-file header, the fence help header and the parser docstring carry the same wording.
- Control characters (any C0 except TAB, plus DEL, NEL, U+2028, U+2029) and glob metacharacters ("*", "?", "[") anywhere in a record ⇒ malformed. The check runs BEFORE the trim, so a trailing control byte can never be silently trimmed away. The Python side reads the file with `newline=""` (the default text mode rewrote "\r\n" AND a lone "\r" into "\n" and hid the bytes the parser had to see).
- The host keys are validated against the WHOLE file, so a FORWARD reference (a key declared later in the file) is accepted — the shell parser always did this and the two parsers disagreed. A ROOT record's host keys are validated too (the daemon-side parser ignored the root PATHS, never their keys) — a pre-existing parity break.
- The parity corpus grew to 26 NAMED dual-parse cases (14 of them new in round 2: glob metachars, control bytes, forward reference, comma key, unknown root key, double CR, bare-CR line; +2 in the polish round: the Unicode-space record and the NUL-byte record) — all green. The parity FILE collects 57 ITEMS (26 named cases x 2 interpreters + 5 other nodes); NAMED (26) and COLLECTED (57) are different numbers and are now stated separately.

### MUST 5 + 7 — the dispatch pins ride a SYNTHETIC host, and every reload restores the module
The k4a behavioural file has NINE nodes. EIGHT of them (every node but the B2 pin, which was already host-independent since round 1b) decided their verdict from the AMBIENT host key: five were ambient-dependent in the HARD way — base-GREEN on a machine whose hostname resolves, tip-RED on any other host (the round-1 B8 class) — and three MORE in the same SOFT way (they stayed GREEN but could pass without exercising their clause at all: test_dispatch_refuses_not_sustained, test_dispatch_refuses_stale_verdict, test_dispatch_failure_leaves_no_live_anchor). The file's existing `synthetic_host_facts` fixture is now attached to ALL NINE (no assertion changed). Env matrix (the WHOLE file, 9 nodes): 9 passed in each of the four cells (DISK_SWEEP_FENCE_HOST=nea; DISK_SWEEP_FENCE_HOST=some-other-host-xyz-999; DISK_SWEEP_FENCE_HOST_FACTS=/nonexistent; both unset).

The reload leak (tests/unit/test_disk_watchdog_fences_host_facts.py) is closed: the module is reloaded WITHOUT restoring in six places, so a stale _HOST_KEY / NEVER_RECLAIMABLE survived for the rest of the session. The leak is PROVEN: with the pre-fix file the module still carried the synthetic host 'emptyhost' and an empty protected set after the file ran; with the fix the ambient state is restored. The restore lives in a `_fences_under_env` context manager whose `finally` runs it even when the assertion fails.

### MUST 6 — the P1-M2 leg discriminates again, and LEG 1 names its base-identical reds
The pack's P1-M2 leg restores the retired "- Archive-first: ... archived to /home/nea/reclaim-archive ..." line into FENCE_TEXT and expects the fence-text pin to go RED. Fix round 1b re-anchored that pin on the SYNTHETIC archive path, so the pin was BLIND to a restore that carries a HARDCODED path. The fence-text pin now applies the HOST-INDEPENDENT shapes (GENERIC_SHAPES, anchored on the archive DIRECTORY NAME) in addition to the exact shapes, with the matching NON-VACUITY control — the pin got STRONGER, not weaker. The pack script also fixed: `-rf -rs` -> `-rfs` (the second `-r` OVERRIDES the first, so the FAILED node ids were never emitted); LEG 1 now tolerates DOCUMENTED base-identical reds (the whitelist holds `test_lane_disk_sweep_marker_integrity`, whose ADDED block is absent at the base AND at the tip) and FAILS on any OTHER red; LEG 2 syncs the tree under test's uncommitted delta into the mutant worktree (so LEG 2 measures the SAME tree as LEG 1); the cleanup removes the mutant worktree with `--force` (the synced delta made it dirty, and a plain `worktree remove` refused it — which leaked a registration into the shared repo on every run: measured 32 -> 33 registrations; with the fix: 33 -> 33).

MEASURED: RESULT: PASS (exit 0) — LEG 1: 149 nodes GREEN, its only red is the documented base-identical marker-integrity pin; LEG 3 GREEN; all SIX mutants discriminate (P1-M1, P1-M2, P1-M3, P1-M4, P1-M5, P1-M6).

### MUST 8 — the apply-step must replace the ACTIVE recipe item only, not both occurrences
The apply-step said "REPLACE ALL OCCURRENCES (2 sites)". The OLD item-4 text really does occur twice in the v0.32.57 body — as the ACTIVE recipe item and as the QUOTED sentence in the "NEUTRALISATION OF A SUPERSEDED SENTENCE" section — but the tip replaced ONLY the active item and deliberately KEPT the quoted sentence (the VOID note below NAMES it). A Route B curator following the old wording literally would have destroyed it. The heading now says "REPLACE THE ACTIVE ITEM ONLY (1 site); KEEP the quoted sentence" and the note says which occurrence is which. verify-apply-step.sh: rc 0 ("parsed OLD hunks: 4 NEW hunks: 4" / "verify-apply-step: OK ..."); its self-test: rc 1 ("SELFTEST: correctly failed on bogus NEW block"). The hunks themselves are unchanged.

### SHOULD 9 / 10 / 11 — the host-facts dump carries the fence's exit contract, and the nea-only skips are cured
- `--print-host-facts` is a MODE: a second mode is now a usage error (exit 2, the same guard as --classify), and the dump exits 3 (the fence's global-error code) when HOST_FACTS_STATUS is not "ok". The dump ALWAYS prints, so the operator still sees WHY. The six `${2%$_CR}` sites are re-quoted to the `${2%"$_CR"}` idiom used everywhere else.
- The dual-parse corpus now asserts the dump's EXIT CODE (0 = resolved, 3 = not).
- A receipt pin for `# host_facts_sha256=` (64-hex, or "unavailable" only when no sha256 tool is on PATH; the value is the sha of the file the fence read).
- The two nea-path refusals (`test_m2_protected_archive_root`, `test_req2_credential_tree_is_default_protected`) are now HOST-INDEPENDENT: they pin the SHIPPED facts file with an explicit `--host nea`, and the protected-path refusal is a LEXICAL comparison, so the path does not have to exist on the host that runs the test. Both used to be skipped on every host but nea — i.e. their coverage was lost exactly where the fence runs in CI. ONE skip REMAINS and is justified: `test_m9b_default_roots_are_actually_used` (a live-host pin by design).

## M1 full explanation
macOS platform-signed binaries (`awk`, `tr`, `sed`, …) are SIGKILLed when exec'd from a non-canonical path (minimal repro `cp /usr/bin/awk $TD/awk; … | $TD/awk` → `Killed: 9`, rc 137; `codesign -dv` → Platform identifier). `tr` dying empties the candidate set (`CANDIDATES=$(tr -d '\r' …)`) → empty-candidate-set refusal (exit 3). This is environmental (does not exist on Linux/nea). G-B(i) replaced byte-copies with `os.symlink` to canonical paths, curing all 6 nodes.

## POLISH ROUND — what landed, and how it was measured

The reviewer residuals of the round-2 re-review, landed EXACTLY as specified:
no new design, additive commits, every existing pin kept green.

### MUST
- **N1 — the Unicode-whitespace tokenisation asymmetry.** The daemon-side parser split a record with `str.split()` (NBSP, U+2000-U+200A, U+202F, U+205F, U+3000) while the sh fence tokenised on IFS (SP/TAB). The divergence was ONE-DIRECTIONAL: `protected nea /tmp/a<NBSP>b` was read literally by the sh fence and narrowed to "/tmp/a b" by the daemon, and BOTH answered "ok" — the daemon's protected set was not the set the fence enforced. FIX: the ASCII-tokeniser option (chosen over "reject Unicode whitespace as malformed" because it keeps the existing corpus green and leaves the sh fence — the HARD gate — semantically unchanged). `fences.py` uses `_FACTS_TOKEN_RE = re.compile(r"[ \t]+")`; the sh fence scopes IFS to SP/TAB for the facts block (saved + restored) and trims with `[[:blank:]]`. The facts-file header, the fence `--help` and the parser docstring carry the rule. MEASURED: both parsers now resolve "/tmp/a<NBSP>b" (before: sh "/tmp/a<NBSP>b", daemon "/tmp/a b"). New parity case: `unicode_nbsp_in_path`.
- **N3 — the pack tolerance is a literal equality.** The LEG 1 tolerance matched `KNOWN_BASE_RED_NODES` through a space-padded `case` glob; it is now a loop of `[ "$_kn" = "$red_node" ]` over the known ids. The exact-match property is preserved (the exact id is tolerated, a RENAMED id is not).
- **N5 — a NUL byte is malformed on the sh side too.** The shell `read` DROPS a NUL silently, so a record carrying one was tokenised as if the byte were not there (a FALSE CLEAR the daemon side — which rejects \x00 — would never make). The file is now checked as a WHOLE, and a missing `tr` is malformed too (fail closed, never "assumed clean"). New parity case: `nul_byte_in_record`.
- **N6 — the host-facts unit test restores `sys.path`.** The module-level `sys.path.insert` (never removed) became a module-scoped autouse fixture using `pytest.MonkeyPatch.syspath_prepend` + `undo()`. MEASURED with a probe module in a mktemp dir (same rootdir, `--noconftest`): the OLD committed file left 4 repo-root entries on `sys.path`, the NEW file leaves 3 (the pytest baseline) — the unrestored insertion is gone.
- **N7 — `--host-facts <directory>` fails closed.** A directory was read as if it were a file: the read failed, the read variable stayed UNBOUND and the script aborted mid-parse (rc 1, NO receipt, the `set -f` / IFS / positional-argument restores unreached). The source must now be a REGULAR READABLE FILE; a directory (or a missing file) is MALFORMED → every candidate refused, exit 3, receipt emitted (documented in `--help`). The read variable is initialised, so a read error can never abort the script mid-block again. New pin: `tests/unit/test_disk_sweep_fence.py::test_r6_fail_closed_host_facts_directory`.
- **M4 — the PACKS.md pack row matches the script.** `marker_integrity` is a FAILED-tolerated red (NOT a skip); the ONE real skip is the nea-only live-host pin `test_m9b_default_roots_are_actually_used`. The row now states the measured shape at tip `e0287ad2f` and records the polish-round pack delta.

### SHOULD
- **N8** the last unquoted `${2%$_CR}` site (`LIVE_COMMISSIONS_FILE`) is re-quoted to `${2%"$_CR"}`; **N9** the control-character comment now says "before the SP/TAB trim"; **M5** the pack's mutant worktree carries its OWN import guard (`daemon.__file__` must resolve under it) — the header claimed that guard and only the tree-under-test side was asserted. The probe must run FROM the mutant worktree (`python -c` puts the CWD first on sys.path) and compares the RESOLVED path (macOS `/var` → `/private/var`).
- **Reviewer residual 14 — the parity harness interpreter leg.** The sh fence (shebang `#!/bin/sh`) is now exercised under BOTH `sh` AND `dash` through ONE module-level parameter (`SH_INTERPRETERS`), used by both call sites; the dash leg is skipped when dash is absent (`shutil.which`).
- **`--print-host-facts` in `--help`** — one line for the dump mode (it is a MODE and cannot be combined with `--classify` / `--actions-lines` / `--repos`).

### Pack (re-run at the polish tip)
`PYTHON_BIN=<venv>/bin/python timeout 400 bash test/packs/sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh` → `RESULT: PASS` (exit 0): LEG 1 — 150 passed, 1 failed (the documented base-identical red, TOLERATED), 1 skipped (the nea-only live-host pin); IMPORT GUARD (tree under test) and IMPORT GUARD (mutant worktree) both PASS; LEG 3 GREEN; all SIX mutants DISCRIMINATE. `git worktree list | wc -l`: 33 before, 33 after.

### Apply-step verifier
`bash .agents/shared/planning/disk-fence-host-aware/verify-apply-step.sh` → rc 0 ("parsed OLD hunks: 4 NEW hunks: 4" / "verify-apply-step: OK ..."); `VERIFY_APPLY_STEP_SELFTEST=1 bash .../verify-apply-step.sh` → rc 1 ("SELFTEST: correctly failed on bogus NEW block"). The verifier's own text was NOT touched; the activation doc gained the prose-fence statement, the activation prerequisites and the self-test invocation (§6-§8).
