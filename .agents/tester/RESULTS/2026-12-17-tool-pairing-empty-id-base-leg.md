# Tier-2 gate — PHASE A: the whole-tree BASE leg — tool-pairing-empty-id

Date: 2026-12-17 (leg ran 16:45:29Z → 18:05:21Z; evidence finalized 18:12Z)
Lane: `feature/tool-pairing-empty-id` @ base `f7149382f813725f63fcd339fa36940b70b636d9` (origin/latest = v0.32.82)
Plan: `.agents/shared/planning/tool-pairing-empty-id/` — `gate-and-release.md` T-3/T-4/T-6/T-13 (base side), `phase5-plan.md` T5.3/T5.4/T5.6, `test-plan.md` §4.1–§4.3
Tier: **Tier 2 (whole-tree dual-side)** — chosen BEFORE the run (diff touches `daemon/graph.py`); budget ≤ 90 min advisory
Tester instance: `f1d15d5b-423f-42c1-893d-1638a930cb31` · Execution worker: `e0a98f3c-2d39-4cda-ae78-f421fca777f3` (`tpei-base-leg`, skill `pf:tester:whole-tree-base-proven-diff`)

## Verdict: **PASS (COMPLETE)** — base red-set digest captured, accounting closed, non-vacuous

**Phase B (fix leg + rest of the gate) is NOT started — awaiting the leader's go.** This document covers the BASE side only.

### Per-leg table

| Leg | Command | Collected | Passed | Failed | Errors | Skipped | xfail/xpass | Digest (form, sha256) | Elapsed | Peak RSS | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **BASE** `f7149382f` (git-archive export + root `conftest.py`, venv 3.13.15 / pytest 9.0.2) | `timeout 1750 env -u <51 names> OPENAI_BASE_URL=http://127.0.0.1:9/v1 OPENAI_BASE_URL_BACKUP=http://127.0.0.1:9/v1 OPENAI_REQUEST_TIMEOUT=5 QUEUE_LLM_RETRY_TRANSIENT_ATTEMPTS=1 QUEUE_LLM_RETRY_TIMEOUT_ATTEMPTS=1 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=1 ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=1 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_PYTEST_SCRATCH_ROOT=$B/run/scratch-root TMPDIR=$B/run/tmp PYTHONPATH=$B/export .venv/bin/python -m pytest -p no:cacheprovider -p no:randomly "${NODEIDS[@]}" -q --tb=short -rEf -n 4 --basetemp=$B/run/pytest-tmp/pytest-$SHARD` — ONE physical line, no `#`, no continuations; 16 shards (766–3300 nodes), cwd `$B/export` | **48603** (1318 deselected) | 47334 | 693 | 139 | 429 | 8 / 0 | **GREP-FULL** `272b69f7bb52d864f6bad83f31ba7818c654ceac6c81258ef96bc8fdc69b3346` n=857 · **BARE-ID** `0157a111897b1216b6bbe665414de3094b5f7252ddfb7ffa9f39416745372ceb` n=857 · **NODE-ID-ONLY** `c664bba54a9f431e2b6560a58d3e88680fdd8a2d7265ce2d8879de06b5c3a291` n=832 | **4792 s = 1h19m52s** (advisory 90 min → no breach) | **3064.5 MB** (driver's descendant tree, 955 samples @5 s) | **COMPLETE** — closure delta 0, 0 residual nodes, 16/16 shards `OK` |

`$B=/home/nea/.ens-scratch/tool-pairing-empty-id/base-leg` · `B=/home/nea/.ens-scratch/tool-pairing-empty-id/base-leg` in the fence line.

### Slicing proof / accounting closure
- Re-collection at base: `48603/49921 tests collected (1318 deselected) in 175.28s` with `--ignore=tests/packs --ignore=tests/e2e/test_context_injection_hybrid.py`. vs developer `research/base-collected-nodes.txt`: **count delta 0; set diff base-only 0 / dev-only 0** (0 duplicate ids).
- Shards: 16 (`mkshards.py` logic, TARGET 3300, file-boundary) — `3300 3300 3295 3293 3242 3289 3296 3300 3264 3296 3296 3281 3255 1972 3158 766` = **48603**; 0 duplicate ids across shards.
- `progress.tsv`: **16 rows** (EMPTY in both prior in-lane attempts) — every row `status=OK`, `npar=4`, `rc=1` (tests failed — expected for a base leg). Format (no header): `shard|nodes|status|passed|failed|errors|skipped|xfailed|xpassed|dur_s|peak_rss_mb|npar|rc`.
- Closure: every shard `P+F+E+S+xfail+xpass == nodes` (per-shard `sum`/`closure` columns in `digest/totals.txt`); leg accounted **48603 == collected 48603, delta 0**; residuals: none. Bisection events 0, NPAR changes 0, RAM-guard refusals 0, OOM-kills 0.
- Tester re-verification (independent awk/sha256 over the evidence copies): sums P=47334 F=693 E=139 S=429 xf=8 xp=0, closure 48603; sha256 of `base.grepfull.txt` / `base.bareid.txt` recomputed identical to `digest/sha256sums.txt`.

### Digest forms (binding for Phase B)
| Form | Pipeline | n | sha256 |
|---|---|---|---|
| GREP-FULL | `cat out/*.out \| grep -E '^(FAILED\|ERROR)' \| LC_ALL=C sort -u` | 857 (693 `^FAILED` + 164 `^ERROR`) | `272b69f7bb52d864f6bad83f31ba7818c654ceac6c81258ef96bc8fdc69b3346` |
| BARE-ID (canon §4) | `grep -E '^(FAILED\|ERROR)' base.grepfull.txt \| sed -E 's/^(FAILED\|ERROR) //; s/ - .*$//' \| LC_ALL=C sort -u` (order: grep → sed → sort) | 857 | `0157a111897b1216b6bbe665414de3094b5f7252ddfb7ffa9f39416745372ceb` |
| **NODE-ID-ONLY (cross-leg comparison form)** | `grep '::' base.grepfull.txt \| sed -E 's/^(FAILED\|ERROR) //; s/ - .*$//' \| LC_ALL=C sort -u` | **832** | `c664bba54a9f431e2b6560a58d3e88680fdd8a2d7265ce2d8879de06b5c3a291` |

- **Correction to the canon pipeline (important for T-7/T-16):** 25 of the 857 GREP-FULL lines are NOT node ids — they are daemon LOG lines that start with `ERROR   ` (`ERROR    asyncio:…`, `ERROR    daemon.sources.mapper:… instance_id=<uuid> …`), and **5 of them carry per-run random UUIDs**. The canon §4 BARE-ID pipeline keeps them, so the §4 forms are **not reproducible run-to-run** and would produce false net-new entries on the fix leg. **The T-7 / T-16 set comparison MUST use the NODE-ID-ONLY form** (`grep '::'`, i.e. exactly the `bareid` form `sweep_digest_verdict.sh` derives). GREP-FULL/BARE-ID are recorded for provenance only. Base node-level reds = **832 (693 FAILED + 139 ERROR)** = the F/E columns above.
- Byte-order note: this leg's BARE-ID order is grep → sed → `sort`; the canon §4 prose shows grep → sort → sed. Same SET, different bytes ⇒ different sha. **Phase B must use THIS leg's pipelines verbatim** (recorded in `commands.txt` §"S5 DIGEST PIPELINES").

### Env fence (canonical, per-variable, ONE line)
- Scrub: 51 names — `POSTGRES_{HOST,PORT,DB,USER,PASSWORD,URL}`, `DATABASE_URL`, `DATABASE_PORT`, `DAEMON_PORT`, `PG{HOST,PORT,DATABASE,USER,PASSWORD,SERVICE,SERVICE_FILE,OPTIONS}`, `ENSEMBLE_SELF_ENV`, `ENSEMBLE_UPGRADE_{LIVE,SCRIPTS_DIR}`, `ENSEMBLE_RESTART_UNIT`, `ENSEMBLE_SKILL_{CAPTURE,EVOLUTION}_ENABLED`, `PORT`, plus the **whole `ENSEMBLE_AUTH_*` family derived at RUN TIME by grep — 30 names** (the plan's 7 are a subset; includes the decoy `ENSEMBLE_AUTH_TYPO_X`). Full list: `fence-names.txt` (names only). Builder: `fence.sh` (`build_fence`); emitted line recorded verbatim in `commands.txt` §S4.
- Assignments: dead LLM endpoint `OPENAI_BASE_URL=http://127.0.0.1:9/v1` (+ `_BACKUP`), `OPENAI_REQUEST_TIMEOUT=5`, `QUEUE_LLM_RETRY_{TRANSIENT,TIMEOUT}_ATTEMPTS=1`, `PYTHONDONTWRITEBYTECODE=1`, both lane switches pinned `=1` (T-13; inert at base), `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly, `ENSEMBLE_PYTEST_SCRATCH_ROOT` + `TMPDIR` + `--basetemp` all under `$B/run` (never `/tmp`).
- Verification: `survivor_count=0` for the scrubbed names inside a fenced process; `OPENAI_BASE_URL` assigned = 1 (`fence-verify.txt`; names only, no values). `grep -c '#'` on the driver's `env -u` lines = 0; 0 backslash continuations.

### Base tree provenance (POK base-leg-01 / base-leg-02)
- `git -C <worktree> archive --format=tar --prefix=export/ f7149382f813725f63fcd339fa36940b70b636d9 | tar -x -C $B` → 18,727 files (18,726 tracked + `.marker`), 439 MB; 0 `.git` dirs.
- Root `conftest.py` present: export sha `66911ba54e97c0c156493e59ffae8553df31ee12de093ff28db401201950ddc0` == `git show f7149382f:conftest.py` sha.
- venv: `uv venv --python 3.13` (CPython 3.13.15) → `uv sync --frozen` OK (full dependency set). In-tree import assertion: `daemon.__file__` = `$B/export/daemon/__init__.py`; pytest 9.0.2.
- **Export is KEPT (706 MB incl. `.venv` 227 MB) for Phase B's T-16 base side** — see "Phase B preconditions" below for the contamination caveat.

### Resources
- `df /dev/sda1` (root volume): before `avail 11013910528` B (10.26 GiB, 96% used) → after `avail 10564116480` B (9.84 GiB) → **Δ −449794048 B (−428 MiB)** (`df-before.txt`, `df-after.txt`). `du`: export 706M, run 87M, `$B` 792M.
- `free -m`: before used 2378 / avail 9574 → after used 2370 / avail 9582 (host, 11.9 GB).
- Peak RSS (driver descendant tree only — sibling lanes' pytest excluded): **3064.5 MB** (shard_001; shard_000 2983.5 MB). Proc-unit cgroup: `memory.max` 4 GiB, `memory.peak` 3.68 GB → no OOM. **The "~500 MB at -n 4" figure from `research/base-digest-meta.md` under-counts**: the 4 xdist workers + controller each import `daemon` (≈0.7 GB each) — plan ≈3.0–3.1 GB RSS for a whole-tree leg at `-n 4`.
- Projection guard: shard-0 rate 425.8 nodes/min → projected 114.1 min (shard_000 is the heaviest: 270 daemon-importing files); **actual 79.9 min** → no advisory breach (`projection.txt`).
- Shard durations (s): 465 319 304 246 364 313 254 309 218 247 422 691 216 255 89 79.

### Disk reclamation performed (task-scoped, disclosed)
pytest `--basetemp` accumulates per-worker `popen-gwN` scratch at ≈677 MB/shard; 16 shards ≈ 10.8 GB against ≈9.2 GB free → the leg would have hit ENOSPC around shard 12–13 with no digest. The worker deleted the completed shards' `$B/run/pytest-tmp/pytest-shard_NNN` dirs (15 dirs, ≈9.2 GB) — only after the shard was recorded `OK` in `progress.tsv`. Not touched: the export, the venv, the worktree, the evidence dir, `out/*.out`, `progress.tsv`. `reclaimed-disk.txt` + `reclaimed-disk.reason`. A `proc_stop` attempt on the worker's OWN driver was refused by the PID-marker guard (both graceful and forced); the driver was left to complete and the janitor bounded disk instead. No other process was touched.

### "Pristine export" check — literal check unsatisfiable, substantive invariant proven
`find $B/export -newer .marker -type f -not -path '*/.venv/*'` = 1213 ≠ 0, because cwd MUST be `$B/export` for the in-tree import and tests/hypothesis write scratch into cwd: **1212 NEW files created by the run** (`.hypothesis` 715, `daemon/**/__pycache__/*.pyc` 481–482 despite `PYTHONDONTWRITEBYTECODE=1` — subprocess-spawned interpreters, `.pytest_cache` 4, `.pytest-scratch` 3, `data/` 8 incl. `instances.db`, `ensemble.json`, `README.md`, `.gitignore`×2, `CACHEDIR.TAG`, `.sweep.lock`, 1 under `scripts/`) and **1 base-tracked path touched but byte-identical** (`agents/_prompt_system/innate-skills/test-pack/skill.md`). **Substantive invariant: 0 of 18,726 base files differ in content** (full `git hash-object` batch, `blob-compare.tsv`, 18,726 rows; tester re-count: 0 rows with base_sha ≠ local_sha, 0 missing).

### Not run / not verified (reported, not manufactured)
- The FIX leg, `cmp`/`comm -13`, the 3× flaky isolation (T-8), the stay-GREEN net (T-9), T-10, T-14, T-16, T-2 — all **Phase B** (not started by instruction).
- No per-node adjudication of the 832 base reds (the canon scopes adjudication to DIFF nodes only; there is no diff yet).
- `df-before.txt` / `free-before.txt` are a VERBATIM transcription of the 16:40:12Z pre-flight capture (the combined call that would have written the files was refused by the execution guard `git_path_unexpanded` before running); same values are in `commands.txt` §S0. `df-after`/`free-after` were written by the run.
- The worker's `nodes.summary.txt` carries a stray pytest hint line ("collected: 9 node ids across 3 files") from a small side collection probe; the binding line is `48603/49921 tests collected (1318 deselected)`.
- Not re-measured: a second whole-tree run to demonstrate run-to-run determinism of the base red set (the canon's §6 classification ladder covers that on DIFF nodes only, in Phase B).

### Pre-existing base reds of note (context for Phase B adjudication)
- Lane corpus (T-16, 9 files / **222 nodes** at base: 54+10+2+2+1+3+4+4+142): exactly **ONE** base red — `FAILED tests/integration/test_tool_pairing_original_symptom.py::TestG3OriginalSymptomClosure::test_s1_symptom_reproduction_w1_disabled`. The T-16 base digest is therefore NON-EMPTY (non-vacuity satisfied); HEAD with SW1=0/SW2=0 must reproduce exactly this set.
- `tests/performance/test_message_api_cost.py` — 6 `ERROR` nodes at base (`TestPerfMatrix::test_cell_runs_and_records_metrics[...]`); it is on the pre-exclusion registry (`regression_performance` pin) yet IS in the collected set — identical on both legs ⇒ no net-new expected; noted so a fix-leg difference there is attributable.
- Largest base-red files: `tests/unit/test_filesystem_walk_guardrails.py` 30F, `tests/unit/test_standalone_public_role.py` 30E, `tests/test_prompt_version_resolution.py` 25E, `tests/test_injection_api.py` 23F, `tests/test_spawn_team_members.py` 21F.

### Scope decision
Leader commissioned the BASE leg only (Phase A) → one leg, one worker, one recipe. Not reduced: the leg is whole-tree by Tier-2 contract. No lane packs were run (none apply to a base measurement); PACKS registration (T-2) is deferred to Phase B with the lane's packs. ensure.md § Gate Tiers resolves the pack-cap vs. gate-budget tension: shards carry their own explicit `timeout 1750`, leg ≤ 90 min advisory.

### Phase B preconditions carried from this leg (binding)
1. **Identical command**: the fence line and pytest args above, byte-for-byte; same 16-shard id→shard mapping from `$B/run/shards/`; HEAD-only nodes (new test files at the tip) go into ADDITIONAL shards (never re-mixed into the base shards). Leg must run via `proc_run` with the per-shard basetemp janitor from the start (disk headroom is now 9.84 GiB).
2. **Digest comparison form = NODE-ID-ONLY** (`grep '::'` → strip prefix/suffix → `LC_ALL=C sort -u`); `comm -13 base fix` = ∅ decides T-7; GREP-FULL/BARE-ID recorded for provenance with THIS leg's pipeline order.
3. **T-16 base side**: the kept export is content-identical to base (0/18,726 differ) but carries 1,212 test-created files — before T-16, delete exactly the files listed in `offenders-new.txt` (plus the then-empty scratch dirs) and re-run the pristine check, OR re-export fresh and reuse `.venv` with `PYTHONPATH=<new export>` (the venv has the project installed; PYTHONPATH wins the import race — assert `daemon.__file__`).
4. **Fix worktree venv**: the lane worktree has no `.venv` (lazy-venv rule) → `uv venv --python 3.13` + `uv sync --frozen` there (~227 MB), in-tree import assertion, before T-5.
5. Base node-level red set to beat: **832** (`digest/base.nodeid.txt`).

### Evidence paths
- **EVIDENCE LOCATION CORRECTED 2026-12-18 (ephemeral split):** `tester/RESULTS/evidence/**` is an ephemeral-routed class (`daemon/services/ephemeral_default_manifest.py` → `tester_results_evidence`); the router relocated the Phase A evidence to **`.ephemeral/tester/RESULTS/evidence/tool-pairing-empty-id/base-leg/`** (56 files; gitignored by `/.ephemeral/`). Only `shards.build.log` (`*.log`-ignored) stayed behind at `.agents/tester/RESULTS/evidence/…`. All paths below are relative to the `.ephemeral` root.
- Evidence copy (56 files, 16 MB): `.ephemeral/tester/RESULTS/evidence/tool-pairing-empty-id/base-leg/` — `digest/{base.grepfull.txt, base.bareid.txt, base.nodeid.txt, sha256sums.txt, sha256sums.nodeid.txt, totals.txt, log-lines-no-nodeid.txt, vacuous.txt}`, `progress.tsv` + `progress.format.txt`, `nodes.txt`, `nodes.summary.txt`, `shards/shard_000..015.txt`, `driver.sh`, `fence.sh`, `fence-names.txt`, `fence-verify.txt`, `commands.txt`, `failed_ids.txt` (902 raw lines), `bisected.txt` (zero events), `projection.txt`, `peak-rss.txt`, `rss-series.txt`, `rss_sampler.py`, `janitor.sh`, `reclaimed-disk.{txt,reason}`, `elapsed.txt`, `df-{before,after}.txt`, `free-{before,after}.txt`, `out-summaries.txt`, `blob-compare.tsv`, `base-blobs.tsv`, `offenders-{new,tracked}.txt`, `pristine-offenders.txt`, `mkshards_local.py`, `parse_summary.py`, `shards.build.log`.
- Run tree (kept): `/home/nea/.ens-scratch/tool-pairing-empty-id/base-leg/` — `export/` (+ `.venv`), `run/out/shard_000..015.out` (16 files, 4.0 MB), `run/digest/`.

### Code changes summary
None. No source, test, or `.agents/tester/rules/` file was modified. Writes: this document, `LESSONS/2026-12-17-tool-pairing-empty-id-base-leg.md`, the evidence directory above, and `digest/base.nodeid.txt` + `sha256sums.nodeid.txt` (tester-added). No git write operations were performed anywhere; these files are UNCOMMITTED in the lane worktree (the leader owns the commit with the Phase B evidence).
