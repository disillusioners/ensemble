# HANDOFF — rag-census-unblock (sonic-developer)

Commission: sonic-leader → sonic-developer, STANDARD path — "UNBLOCK THE RELEASE PIPELINE:
move the RAG lane's 3 non-shipping files OUT of scripts/maintenance/ and DECLARE ONLY the runner".
Board: wi-871d05f7 (front-door order: blueprint token-cost commission; ari-room seq 501/503).
Base: `origin/latest` = `7e2000061d6ac33f5ab1008f06599cd262afecbf` (re-synced at merge time — UNMOVED).
Integration branch: `sonic/rag-census-unblock` — task worktree `/home/nea/ensemble-src-wt-rag-census-unblock`.
Module branches: `sonic/rag-census-unblock-moves` (`6afef7827` + revision `d63738400`), `sonic/rag-census-unblock-decl` (`fb21d535c`).
Merge commits: module A `0f19e3e1e`, module B `671d39cb6`, module-A revision `e6689abf9` (all `--no-ff`).
Front-door adjudication applied verbatim (option (i), not re-litigated): the RUNNER ships and is DECLARED;
the systemd unit pair + the mutation-proof harness do NOT ship and were MOVED OUT of `scripts/maintenance/`.

## Files touched across modules

UNION across modules (per-module grouping preserved):

- MODULE A — `rag-census-moves` (branch `sonic/rag-census-unblock-moves` @ `6afef7827` + revision `d63738400`, 6 paths):
  - `R scripts/maintenance/ensemble-rag-health-probe.service` → `tests/manual/rag-health-probe/ensemble-rag-health-probe.service` (93% similarity; header comment only)
  - `R scripts/maintenance/ensemble-rag-health-probe.timer` → `tests/manual/rag-health-probe/ensemble-rag-health-probe.timer` (89% similarity; header comment only)
  - `R scripts/maintenance/rag_health_probe_proof.py` → `tests/manual/rag-health-probe/rag_health_probe_proof.py` (98% similarity; self-paths + repo-root derivation)
  - `M tests/manual/rag-health-probe/rag_health_probe_proof.py` — repo-root walk-up + 3 self-path literals; REVISION `d63738400` (merged as `e6689abf9`): the stale `#: The runner this harness drives (sits next to this file).` comment now states the runner's real path
  - `M tests/manual/rag-health-probe/ensemble-rag-health-probe.service` — INSTALL lines + one NON-SHIPPING banner line (unit bodies byte-identical)
  - `M tests/manual/rag-health-probe/ensemble-rag-health-probe.timer` — INSTALL lines + one NON-SHIPPING banner line (unit bodies byte-identical)
  - `M docs/runbooks/rag-dependency-health-probe.md` — §2 paths table, the "ships under" sentence, the operator install block, one proof-harness line
  - `M test/packs/rag_health_probe_reverify.sh` — line 99 `PROOF_SCRIPT` path ONLY
  - `M .agents/tester/PACKS.md` — the `sonic_rag_health_probe_reverify` row, path string ONLY (one line; file line count 6942 → 6942)
- MODULE B — `rag-census-decl` (branch `sonic/rag-census-unblock-decl` @ `fb21d535c`, 2 paths):
  - `M scripts/upgrade/executor_family.sh` — `+1` heredoc line in `executor_family_paths()`; `+1` house-style commentary paragraph above the function
  - `M daemon/tools/upgrade_journal.py` — `+1` tuple line in `EXECUTOR_FAMILY_PATHS`; count comment 33 → 34
- INTEGRATION (sonic-developer): `.agents/shared/planning/sonic-team/rag-census-unblock/HANDOFF.md` (this file)

NOT TOUCHED (deliberately): `scripts/maintenance/rag_health_probe.py` — the RUNNER stays in place, bytes
UNCHANGED (`541fbba63e9a6151362608e056fb3911cfea309eec179df32328d797bc0626e9` before AND after).
Also untouched: `tests/unit/scripts/test_rag_health_probe_env.py`, `.agents/shared/planning/sonic-team/rag-dependency-health-probe/**`,
`.agents/shared/planning/sonic-team/blueprint-token-cost/HANDOFF.md`, `.agents/tester/RESULTS/sonic-rag-dependency-health-probe-results.md`,
`executor_family_exec_paths()`, the census allow-list, every version/pipeline pin, every tag.

Merged diff vs `origin/latest`: 9 paths — `3 R` + `5 M` + this HANDOFF (`1 A`), 274 insertions, 16 deletions (the CODE change alone: 8 paths, 74 insertions, 16 deletions).

## What changed

THE INTEGRATED BEHAVIOUR CHANGE: the build-time anti-drift census that refused EVERY release
assembled from `origin/latest` is now GREEN, and the ONE new artifact that legitimately belongs to the
release payload is declared.

- `scripts/maintenance/` is again a fully-declared directory. Before: 4 undeclared files (the census printed
  all 4 and returned rc=1). After: the census returns **rc=0 with no offending path**.
- The 3 NON-SHIPPING artifacts (systemd unit pair + mutation-proof harness) now live at
  `tests/manual/rag-health-probe/` — a home that is NEVER under `scripts/` and never in a payload:
  `stage.sh` stages only the binary, `agents/`, `frontend/dist/frontend/browser`, `plugins/`,
  `docs/guidelines` → `guidelines/`, the tool-usage artifacts, `config.yaml`, `launcher.sh`, the
  executor-family list and the daemon slice. No `tests/` path is a family member, and the strict census
  scans only `scripts/upgrade/` and `scripts/maintenance/`.
- DECLARE ONLY THE RUNNER: `scripts/maintenance/rag_health_probe.py` is now a member of BOTH declaration
  places, at the SAME index (29 — immediately after `scripts/maintenance/skill_store_consolidate.py`):
  `executor_family_paths()` in `scripts/upgrade/executor_family.sh` and the `EXECUTOR_FAMILY_PATHS` mirror
  in `daemon/tools/upgrade_journal.py`. Both lists are 34 long and byte-for-byte equal. The unit pair and
  the proof harness are declared NOWHERE (the 2026-12-20 payload pin: units and proof harnesses never ride
  a release payload).
- DECLARING == SHIPPING, so the release payload now carries the runner — the operator mechanism the release
  must carry (the user-bus timer executes it from the checkout/payload). The family GREW 33 → 34.
- The proof harness no longer depends on its old depth: `repo_root = Path(__file__).resolve().parents[2]`
  would now resolve to `tests/` (wrong), so it walks UP from `Path(__file__).resolve().parent` to the first
  directory holding BOTH `pyproject.toml` and `daemon/`, and fails CLOSED with a `ConfigError` naming the
  start path when no such ancestor exists (verified: a repo-less tmpdir yields
  `rag-health-probe-proof: CONFIG ERROR: cannot locate the repo root from /tmp/...` and rc=3).
  Its three self-path literals (receipt line, evidence `harness` field, self re-invocation argv) are now
  DERIVED from `__file__`, so a future move keeps them true.

## What is UNTESTED

- The 7-leg mutation proof was NOT executed end-to-end after the move: it drives the LIVE good host
  (`https://rag.mtri.app` — one health GET + the sanctioned dummy auto-test POST per cycle). The pack's
  Phase 3 (7 legs) and Phase 4 (evidence JSON: 7 legs / 97 checks / `safety_ok` / `proof_complete`) are
  UNTESTED post-move. The tester owns them (`test/packs/rag_health_probe_reverify.sh`).
- The pack's Phase 1 (the 235-node FLOOR unit suite: `tests/unit/rag/`,
  `tests/unit/services/test_rag_health_delivery.py`, `tests/unit/scripts/test_rag_health_probe_env.py`,
  `tests/unit/test_notify_user_tool.py`) was NOT run as a suite; only
  `tests/unit/scripts/test_rag_health_probe_env.py` (10 nodes) was run, in module A's worktree.
- The relocated systemd unit pair was NOT installed, enabled or run (no `systemctl`, no write under
  `~/.config`, no install dir) — the relocated files are UNTESTED as installable artifacts; only their
  bodies (byte-identical to base) and their install-command PATHS were checked.
- `stage.sh` itself was NOT run (fence: no release staged) — the census was exercised in the exact form
  `stage.sh` calls it (`stage.sh:804`), but a REAL payload assembly at the new family size (34) is UNTESTED.
- The daemon-side scripts-pin SELF-ADVANCE path (`upgrade_tools.py` whole-family coverage + manifest byte
  parity) was NOT exercised — only indirectly.
- Integration seam I created and did NOT exercise: the merge of two module branches was conflict-free, but
  the merged tree's PAYLOAD (34 members, manifest + tree aggregate) was never assembled and re-hashed by
  a real stage run.
- Unchanged from the base lane's own disclosure (not re-tested here): real Discord transport, live
  notification delivery, a daemon-down drill, systemd activation, the live prod ari-room append path.

## Known risks

1. STAMP/FLOOR RE-PIN OWED BY THE CUTTER (not done here — fence). The runner is NOT in the current
   `PIPELINE_SCRIPTS_REV` (`229a0eb7d`): `executor_family_verify_stamp_coverage` prints
   `scripts/maintenance/rag_health_probe.py` and returns rc=1. Because the family GREW, the stamp must be
   re-pinned to a commit that contains the grown set (`scripts/bump-pipeline-floor.sh <merge sha>`) before
   v0.32.120 can stage; the same applies to the daemon-side coverage gate at the target commit T.
2. The next release's payload manifest changes: `scripts_manifest` gains one member and
   `scripts_tree_sha256` changes.
3. STALE COMMENT — RAISED, BOUNCED TO THE OWNER, AND FIXED (no debt remains). Module A flagged it itself
   (anomaly `76f3dc26`, minor): `tests/manual/rag-health-probe/rag_health_probe_proof.py:116` read
   `#: The runner this harness drives (sits next to this file).` — FALSE, because the runner did NOT move
   (it stays at `scripts/maintenance/rag_health_probe.py`). It was bounced to the OWNING coder, who committed
   the one-line truth fix on the module branch (`d63738400`, merged as `e6689abf9`); it now reads
   `#: The runner this harness drives (lives at scripts/maintenance/rag_health_probe.py).`
   The runner's bytes stayed unchanged (`541fbba6…`) and the pack's two phase-2 static `--capture-only`
   assertions still MATCH at the new path.
4. MODULE-ORDER RED WINDOW: on EITHER module branch alone the repo's own payload suite is 131 passed / 3 failed
   (the 3 are the sibling's files). The green state exists only on the MERGED tree — a reviewer running the
   suite on a single module branch must know that.
5. SHARED-FILE HAZARD: `.agents/tester/PACKS.md` carries UNCOMMITTED edits in 8 other lanes' worktrees (tester
   rows). Our row is a committed one-line path fix; a future lane touching PACKS.md must merge, not clobber.
6. The unit pair's `ExecStart` still points at `/home/nea/ensemble-src/scripts/maintenance/rag_health_probe.py`
   (the canonical checkout) — CORRECT and unchanged: the runner stays in `scripts/maintenance/` and now ships.
7. The sibling engine-conversion lane (`57ed7b70`, tree `ensemble-src-wt-rag-health-probe-engine-migration`,
   branch `feature/rag-health-probe-engine-migration`) may later REWRITE the runner. Our declaration is by
   PATH, so it survives a rewrite — but if that lane MOVES the runner again, the declaration and the census
   must be revisited (the census is STRICT: a file under `scripts/maintenance/` that nobody declared refuses
   every release).
8. The harness's runtime delivery-safety was not re-proven post-move (no live run): the STATIC `--capture-only`
   assertions were re-verified in-tree (both MATCH), the runtime legs were not.

## How to verify

All commands below were run in the task worktree `/home/nea/ensemble-src-wt-rag-census-unblock` at the
integration tip; outputs are the VERBATIM results. The whole set was RE-RUN after the module-A revision
merge (`e6689abf9`) and returned IDENTICAL outputs (census rc=0 · payload 134 passed / 0 failed ·
pytest 59 passed · runner sha unchanged).

1. Anti-drift census, exactly as `stage.sh` runs it before payload assembly (`stage.sh:804`):

   `bash -c 'source scripts/upgrade/executor_family.sh && executor_family_verify_working_tree_census "$PWD"'`
   → `census rc=0` (no offending path printed). At base this printed 4 paths and returned rc=1.

2. Release-payload layout pin:

   `bash tests/test_executor_family_payload.sh`
   → `executor family payload tests: 134 passed, 0 failed` / `ALL PASS` (rc=0). At base: `131 passed, 3 failed`
   (the 1b-bis strict-maintenance pin + the two census-green legs).

3. Per-name declaration gates (both, in one run):

   `env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u PGDATABASE -u PLANE_MCP_URL -u PLANE_MCP_API_KEY ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_executor_family_declarations.py tests/unit/test_disk_executor_family_declaration.py -q -p no:cacheprovider`
   → `49 passed in 0.75s` (at base: 1 failed / 58 passed — `test_every_maintenance_file_declared`).

4. Runner env gate (the runner did not move):

   same scrub + `... -m pytest tests/unit/scripts/test_rag_health_probe_env.py -q -p no:cacheprovider`
   → `10 passed in 0.47s`.

5. The moved harness still resolves:

   `python3 -m py_compile tests/manual/rag-health-probe/rag_health_probe_proof.py` → OK
   `python3 tests/manual/rag-health-probe/rag_health_probe_proof.py --help` → usage text; exit code 2 (PRE-EXISTING
   quirk: `main()` returns `int(exc.code or EXIT_USAGE)`, so argparse's 0 becomes 2 — not a red).
   The pack's Phase-2 static assertions, re-run at the new path:
   `grep -Eq 'REQUIRED_FLAGS\s*=.*capture_only' <new path>` → MATCH; `grep -Eq '"capture_only":\s*\("--capture-only",\)' <new path>` → MATCH;
   `bash -n test/packs/rag_health_probe_reverify.sh` → OK.

6. Two-sided mirror parity, in-tree:

   `bash -c 'source scripts/upgrade/executor_family.sh && executor_family_paths | grep -c .'` → `34`
   `PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -c 'from daemon.tools.upgrade_journal import EXECUTOR_FAMILY_PATHS as P; print(len(P)); print(P.index("scripts/maintenance/rag_health_probe.py"))'` → `34` / `29`
   `executor_family_exec_paths | grep -c rag_health_probe` → `0` (a .py runner is not an exec-bit member).

7. Runner bytes unchanged:

   `sha256sum scripts/maintenance/rag_health_probe.py` → `541fbba63e9a6151362608e056fb3911cfea309eec179df32328d797bc0626e9` (identical to base).

8. Tree hygiene:

   `git status --porcelain` → empty; `git diff --stat -M origin/latest` → the 8 paths above (3 R + 5 M).

9. (Owner-side, for the cutter) `bash scripts/upgrade/executor_family.sh --stamp-coverage . <current PIPELINE_SCRIPTS_REV>`
   → prints `scripts/maintenance/rag_health_probe.py`, rc=1 — the re-pin obligation in Known risk 1.

## Bash-raises used

none. Every command ran inside the default ≤600 s per-command budget (the longest was the payload pin suite at
~60 s); no raise was consumed, so nothing is listed here.

ENVIRONMENT (not raises, never counted as reds): the bash seam was intermittently REFUSED by the RamGuard while
this lane ran — `ram_limit_exceeded` with `budget-reservation-saturated` at `2026-12-21T18:57:27.683Z`,
`budget-exhausted` at `18:58:49.987Z`, `19:01:29.457Z` and `19:01:29.457Z` (fleet ~4.3 GiB reserved against a
~3.7 GiB limit, held by two other lanes' proc units at 2.1 + 1.9 GiB). Each refusal is quoted with its
timestamp, was retried a bounded number of times with spacing, and none was treated as a test result.
Separately, the bash git-path guard refused `git -C "$VAR"` (an unexpanded shell variable) twice — the
commands were reshaped to literal paths / `cd`-scoped status; no worktree was mutated by that guard.

## Complexity self-assessment

`low` — the verdict assessed BEFORE dispatch and unchanged. Two small DISJOINT modules: 3 `git mv`s plus a
minimal path-reference fix set (module A) and a one-line two-sided declaration plus a comment paragraph
(module B); no behaviour change beyond a robust repo-root derivation; every seam is covered by existing pins
(strict census, 1b-bis, §7b byte parity, per-name declaration tests). The stakes are pipeline-wide (the fleet
is blocked on this census), but the DEPTH of the change is mechanical and fully adjudicated by the front door,
which is what the band measures. NOT escalated: no handover was raised and no override was applied.
Carried to the cutter, NOT to this lane: the family grew 33 → 34, so the scripts-pin floor pair must be
re-pinned (`scripts/bump-pipeline-floor.sh`) before v0.32.120 can stage — this lane bumped no version and no
pipeline pin (hard fence).
