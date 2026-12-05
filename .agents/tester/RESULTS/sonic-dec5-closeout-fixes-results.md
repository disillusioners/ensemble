# SONIC TESTER RESULTS — DEC-5 close-out fixes (standard path)

**Task:** `dec5-closeout-fixes` · **Role:** sonic tester (integration) · **Date:** 2026-12-04
**Worktree:** `/home/nea/ensemble-src-wt-dec5-closeout` (branch `sonic/dec5-closeout-fixes`)
**Merged tip tested:** `86382d5764e1af33e6abeff55efd14e005108754` (= `origin/latest` = tag `v0.32.18` peeled)
**Diff range:** `d9db17884cb52980af2e072eec854b99a12a7d63..86382d5764e1af33e6abeff55efd14e005108754`
**HANDOFF:** `.agents/shared/planning/sonic-team/dec5-closeout-fixes/HANDOFF.md`

## VERDICT

```
TEST: PASS
```

No NEW red inside the declared blast radius. Nothing promoted, restarted, re-bound; no write to the live DB.

---

## Import fence (proved, not assumed)

The canonical venv's editable install points at the STALE `/home/nea/ensemble-src`. Fence proved from
INSIDE a pytest session (a `/tmp` plugin printing the resolved paths at collection finish):

```
SONIC-FENCE daemon         = /home/nea/ensemble-src-wt-dec5-closeout/daemon/__init__.py
SONIC-FENCE ens_db_tools   = /home/nea/ensemble-src-wt-dec5-closeout/daemon/tools/ens_db_tools.py
SONIC-FENCE sys.path[0:3]  = ['/home/nea/ensemble-src-wt-dec5-closeout', '/tmp', '...']
SONIC-FENCE under-worktree = True
13 passed
```

`python -m pytest` from the worktree puts cwd at `sys.path[0]`, which precedes the `.pth`-added
`/home/nea/ensemble-src`. Every leg below ran under the worktree.

---

## T1 — parity suite (FULL RUN)

```
cd /home/nea/ensemble-src-wt-dec5-closeout && ENSEMBLE_TEST_PG_URL= \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/tools/test_ens_db_pre_image_parity.py -v --no-header -p no:cacheprovider
```

**Collected 13 · PASSED 13 · SKIPPED 0 · FAILED 0** (1.49 s).

Nodes covering the two named obligations:

| Obligation | Node id | Result |
|---|---|---|
| (i) dry-run and commit take the SAME code path | `TestParityHelperInvokedOnBothPaths::test_same_statement_invokes_helper_on_dry_run_and_commit` | PASSED |
| (i) (scope pin) DDL never touches the helper | `TestParityHelperInvokedOnBothPaths::test_ddl_paths_never_invoke_the_helper` | PASSED |
| (ii) a failing statement leaves the tx usable | `TestTxSafetySavepoint::test_failed_shadow_select_uses_savepoint_and_leaves_tx_usable` | PASSED |
| (ii) (control leg) PG abort semantics | `TestTxSafetySavepoint::test_pg_abort_semantics_control` | PASSED |
| (ii) (degrade leg) no savepoint ⇒ `None` + warning | `TestTxSafetySavepoint::test_begin_nested_unavailable_degrades_to_none_with_warning` | PASSED |
| parse (4 nodes) | `TestParseTrailingReturning::{test_update_returning_not_captured_into_where, test_delete_from_returning_with_semicolon, test_no_where_with_returning_scans_table_only, test_returning_inside_quoted_literal_is_left_alone}` + `test_plain_update_without_returning_unchanged` | PASSED (5/5) |
| preview (3 nodes) | `TestPreviewCarriesPreImageLine::{test_dry_run_reports_captured_rows, test_dry_run_reports_unavailable_when_parse_finds_no_table, test_dry_run_survives_failed_shadow_select}` | PASSED (3/3) |

## T2 — regression (5 suites)

```
cd /home/nea/ensemble-src-wt-dec5-closeout && ENSEMBLE_TEST_PG_URL= \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/tools/test_ens_db_repair_audit.py \
  tests/unit/tools/test_ens_db_repair_idempotent.py \
  tests/unit/tools/test_ens_db_repair_refuses_non_idempotent.py \
  tests/unit/tools/test_ens_db_tools_select_only.py \
  tests/unit/tools/test_ens_db_repair_killswitch_r13.py -v --no-header -p no:cacheprovider
```

**Collected 66 · PASSED 62 · SKIPPED 4 · FAILED 0** (23.59 s). **No NEW red.**

The 4 skips are PG-gated and pre-existing (`ENSEMBLE_TEST_PG_URL` unset, no disposable PG):
`test_ens_db_repair_idempotent.py::{test_ddl_with_do_block_runs_twice_with_no_net_change,
test_upsert_idempotent_under_re_run}` and
`test_ens_db_tools_select_only.py::test_set_local_emitted_inside_tool_tx[pg-if-available]`,
`::test_select_only_guard_runs_on_either_engine[pg-if-available]`.

### Merged-tree gate (the HANDOFF's own 7-suite gate, re-run for integration coverage)

```
cd /home/nea/ensemble-src-wt-dec5-closeout && timeout 300 env ENSEMBLE_TEST_PG_URL= \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/tools/test_ens_db_pre_image_parity.py tests/unit/tools/test_ens_db_repair_idempotent.py \
  tests/unit/tools/test_ens_db_tools_select_only.py tests/unit/tools/test_dbpool_txn_hygiene.py \
  tests/unit/tools/test_ens_db_repair_audit.py tests/unit/tools/test_ens_db_repair_killswitch_r13.py \
  tests/unit/tools/test_ens_db_repair_refuses_non_idempotent.py -q --no-header -p no:cacheprovider
```

**84 passed, 4 skipped in 20.84 s** — reproduces the HANDOFF's claimed `84 passed, 4 skipped` EXACTLY.
(The `dbpool_txn_hygiene.py` leg is the ens_db↔dbpool seam: 9 nodes, all green.)

## T3 — mutation discrimination (a pin that cannot fail is a finding)

**Method (two independent harnesses, both on SCRATCH COPIES — the worktree file was never opened for writing):**

* **Harness A** — a full scratch tree (`/tmp/sonic-t3-scratch`, `daemon/` + `tests/` rsynced from the worktree,
  `.venv`/`.git` excluded); `PYTHONPATH=<scratch>` ⇒ `daemon` resolved under the scratch (fence asserted
  `m.__file__.startswith('/tmp/sonic-t3-scratch/')`).
* **Harness B** — the shipped pack `test/packs/ens_db_pre_image_mutation_sonic_test.sh`: the module is
  copied to a `mktemp` scratch dir and loaded under its REAL module name
  (`daemon.tools.ens_db_tools`) by a pytest plugin, so relative imports resolve against the real
  `daemon.tools` package while the test module imports the SHADOW.

Both harnesses produced **identical** RED node sets.

| # | Mutation (planted in the scratch copy) | Result | RED nodes |
|---|---|---|---|
| M-A | pre-fix RETURNING-swallowing WHERE regex (`where_clause = m.group(1).strip()`) | **5 failed / 8 passed** | `TestParityHelperInvokedOnBothPaths::test_same_statement_invokes_helper_on_dry_run_and_commit` · `TestParseTrailingReturning::test_update_returning_not_captured_into_where` · `::test_delete_from_returning_with_semicolon` · `::test_returning_inside_quoted_literal_is_left_alone` · `TestPreviewCarriesPreImageLine::test_dry_run_reports_captured_rows` |
| M-B | SAVEPOINT guard dropped (bare `session.execute`, no `begin_nested`, no rollback) | **2 failed / 11 passed** | `TestTxSafetySavepoint::test_failed_shadow_select_uses_savepoint_and_leaves_tx_usable` · `::test_begin_nested_unavailable_degrades_to_none_with_warning` |
| M-C | dry-run DML pre-image helper call removed (the pre-fix1 shape) | **4 failed / 9 passed** | `TestParityHelperInvokedOnBothPaths::test_same_statement_invokes_helper_on_dry_run_and_commit` · `TestPreviewCarriesPreImageLine::{test_dry_run_reports_captured_rows, test_dry_run_reports_unavailable_when_parse_finds_no_table, test_dry_run_survives_failed_shadow_select}` |

**Restore discipline.** After each mutation the scratch copy was restored from the pristine copy and
asserted byte-identical (`sha256` before == after), then the suite was re-run **GREEN (13 passed)** —
three times (after M-A, after M-B, after M-C).

```
worktree module sha256 (before) : 4a32451fbb0aa722bb20acf8539fc2ca430917d888062bd597528a5e63de8d69
worktree module sha256 (after)  : 4a32451fbb0aa722bb20acf8539fc2ca430917d888062bd597528a5e63de8d69
git status --porcelain -- daemon/tools/ens_db_tools.py : (clean)
```

**Conclusion:** every load-bearing pin in the new suite CAN fail — none is vacuous. In particular the two
nodes the commission named are mutation-discriminating: (i) the same-code-path pin REDs under M-C, and
(ii) the tx-usable pin REDs under M-B.

### New pack (registered)

* Script: `test/packs/ens_db_pre_image_mutation_sonic_test.sh` (NEW, executable, `bash -n` clean).
* Registry: exactly **ONE** row appended to `.agents/tester/PACKS.md`, tagged `sonic`
  (`ens_db_pre_image_mutation_sonic_test`), block
  `<!-- sonic-ens-db-pre-image-mutation-test-pack-20261204 -->` … `-end`.
* Pack run on the merged tree: **`RESULT: PASS`, rc=0** (re-run twice — re-runnable; no residue: the
  `mktemp` scratch is trap-removed).
* Census pin: 13 collected nodes; a silent test removal ⇒ FAIL.
* Guard `tests/unit/test_packs_row_citations.py` (the PACKS.md row-citation guard): **3 passed** after the
  row was appended.

## T4 — release consistency (READ-ONLY)

```
cd /home/nea/ensemble-src-wt-dec5-closeout
git ls-remote --tags origin refs/tags/v0.32.18 refs/tags/v0.32.18^{}
git rev-parse origin/latest ; git rev-parse HEAD
```

| Item | Measured | Expected | ✓ |
|---|---|---|---|
| annotated tag object | `9fbf2d8d65adebebd12b51ecb9d8833e0e851c79` | matches `git rev-parse v0.32.18` | ✓ |
| peeled tag ref `v0.32.18^{}` | `86382d5764e1af33e6abeff55efd14e005108754` | == `origin/latest` tip | ✓ |
| `origin/latest` | `86382d5764e1af33e6abeff55efd14e005108754` | == merged tip | ✓ |
| `HEAD` | `86382d5764e1af33e6abeff55efd14e005108754` | == peeled ref | ✓ |
| `releases/v0.32.18/manifest.json` `source_commit` | `86382d5764e1af33e6abeff55efd14e005108754` | == peeled ref | ✓ |
| manifest `version` / `staged_at` | `v0.32.18` / `2026-12-04T20:48:20Z` | staged, not promoted | ✓ |
| manifest `pipeline_scripts_floor_commit` / `pipeline_scripts_rev` | both `925facf7ac50b1bd3c4a1088d942efea8b75a2d1` | both == the step-1 merge commit | ✓ |
| `lib.sh` `PIPELINE_SCRIPTS_REV` / `upgrade_tools.py` `PIPELINE_SCRIPTS_FLOOR_COMMIT` | both `925facf7ac50b1bd3c4a1088d942efea8b75a2d1` | equal | ✓ |
| `pyproject.toml` / `daemon/__init__.py` version | `0.32.18` / `0.32.18` | the bumped release | ✓ |

**NO PROMOTE.** `/home/nea/agents-ensemble/current -> releases/v0.32.15` (symlink, mtime 2026-12-03 20:42);
`current/manifest.json` = `v0.32.15` / source_commit `0f63e145d8d363754cc1e78285a0839917130a23`.
`releases/state.json`: `current=v0.32.15`, `previous=v0.32.10`, `in_flight=None`, `pending_op=None`.
The last state.json history event for this release is `staged` ("release v0.32.18 staged at …
awaiting ceremony (promote.sh owns …)") — **no `promoted` event**. `grep -rl v0.32.18 releases/journal-history/`
⇒ no hits.

**NO RESTART.** `systemctl show ensemble-main.service` ⇒ `MainPID=2205610`,
`ExecMainStartTimestamp=Thu 2026-12-03 20:42:51 UTC`, `NRestarts=0`, `ActiveState=active`.
Elapsed 1-00:46:53 at 2026-12-04T21:29:44Z ⇒ the daemon has been up since **before** the
2026-12-04T20:48:20Z stage. No restart evidence.

**Plan-home claim (fix2) independently re-verified.** `git diff --stat 8406f494^1 8406f494 --
.agents/shared/planning/disk-cleanup-fence/` and the same vs `^2` are **both empty** ⇒ the HANDOFF's
Known-Risks statement ("8406f494 carries it but introduced nothing on that path") is TRUE.
`8406f494` exists, is a 2-parent merge (`c23c28ca` + `82c00c38`). The plan home IS present in
`origin/latest` (`FINALIZE-RUNBOOK.md`, `README.md`, `decisions.md`, `history-check.md`, `investigation.md`).
The 4 fix2 doc files in the worktree are **byte-identical to `origin/latest`**:

```
FINALIZE-RUNBOOK.md ae89cfb8e8478abe24d9a952a58c18eac541523214652bb321f8e0685d948d95  (318 lines)
README.md            02e59287881d24a6e782c287d7e6ccc2031f9c1abe2c8afee4ccca9479541296
decisions.md         862a9d3e55df800e9b2100384a515a1466786eca47ffb0bc1706011f62796306
history-check.md     2bbe648a464de88b2a60aa067228ad9c882b587c9ce67d7caf83e9c3e3c784b5
```

## T5 — live-row probes (READ-ONLY, NO writes)

Read-only connection to the live PG (`ensemble_prod` @ the live host), **session pinned to
`READ ONLY`** (`SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY`), SELECT-only, transaction
rolled back. The live `.env` was parsed **per line** (never `source`d; no value printed — the password
was only ever shown as a sha256 prefix).

Row: `source_configs.source_id=34464b40-d1c1-42c7-9fee-78fed75610a5`, `name=central-maintenance-weekly-v2`.

| Probe | Measured | Expected | ✓ |
|---|---|---|---|
| `message` sha256 | `0a8824ed06e13d68584f8c44f52764ac9eeb4c17ec12b2c949983a598ecb05e4` | HANDOFF's claimed value | ✓ |
| message bytes | 59 450 | — | — |
| line count (`split '\n'`) | **799** | 799 | ✓ |
| **L303** | `MERGE_SHA=8406f49474b73a7ae030fd81eb1a0a24aa45e0e4` | byte-identical | ✓ |
| **L304** | `EXPECTED_BLOB_SHA256=01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0` | byte-identical | ✓ |
| L303/L304 contain `<PENDING-FINALIZE>` | False / False | bound | ✓ |
| `MUST STAY UNRESOLVED` occurrences | **0** | 0 | ✓ |
| `UNRESOLVED PLACEHOLDERS` occurrences | **0** | 0 | ✓ |
| `<PENDING-FINALIZE>` occurrences | **8** — lines 337, 339, 341, 360, 374, 597, 599, 601 | exactly the HANDOFF's lines | ✓ |
| value sites (bare `KEY=<PENDING-FINALIZE>` assignments) | **0** | 0 | ✓ |
| command-template slots | **8** | 8 | ✓ |
| stray (non-bound) 40-hex merge shas | **0** | 0 | ✓ |

The 8 residuals are COMMAND-TEMPLATE SLOTS, not value sites — each placeholder sits inside a larger
command/prose line whose parameter must be substituted at run time (the runner substitutes L303/L304):

```
L337  git -C /home/nea/ensemble-src cat-file -t MERGE_SHA=<PENDING-FINALIZE>
L339  git -C /home/nea/ensemble-src cat-file -e MERGE_SHA=<PENDING-FINALIZE>:scripts/maintenance/...
L341  git -C /home/nea/ensemble-src cat-file -t MERGE_SHA=<PENDING-FINALIZE>:scripts/maintenance/...
L360  git -C /home/nea/ensemble-src show MERGE_SHA=<PENDING-FINALIZE>:scripts/maintenance/disk_s...
L374  -> must equal EXPECTED_BLOB_SHA256=<PENDING-FINALIZE> — WHILE THAT VALUE ...
L597  git -C /home/nea/ensemble-src cat-file -t MERGE_SHA=<PENDING-FINALIZE>
L599  git -C /home/nea/ensemble-src cat-file -e MERGE_SHA=<PENDING-FINALIZE>:scripts/maintenance/...
L601  git -C /home/nea/ensemble-src cat-file -t MERGE_SHA=<PENDING-FINALIZE>:scripts/maintenance/...
```

Exactly ONE bound `MERGE_SHA` occurrence (L303) and ONE bound `EXPECTED_BLOB_SHA256` occurrence (L304);
every other occurrence is the placeholder. The row's prose flip is therefore complete and the residual
command templates still fail CLOSED if run verbatim.

---

## Widening beyond the named legs (integration coverage)

**Foreign / parallel-lane files carried by the merged base** (`tests/test_prompt_approval_service.py`,
`tests/test_prompt_version_resolution.py` — disclosed by the HANDOFF as foreign content, byte-identical
to `origin/latest`, verified here):

```
sha256 tests/test_prompt_approval_service.py  = b26ae8d18edba1c0e53b3c31f638261faf9db680d9a3addd6b4a25fc083e5ae0  == origin/latest
sha256 tests/test_prompt_version_resolution.py = 023f4ab194ca660a5d43a4931a3ff2f70679fa87df5a799496609cfe644434b4  == origin/latest
```

Measured: **100 passed, 39 errors** (66.97 s), `ENSEMBLE_TEST_PG_URL=` and `PG_TEST_PASSWORD` unset.

**Attribution (pre-existing, NOT lane-caused, NOT a defect):** 100 = the SQLite legs (approval 46 +
resolution 54) and 39 = the PG legs. The owning lane's HANDOFF records exactly these two legs —
"**C** SQLite legs, var UNSET: approval 46 passed; resolution 54 passed; 139 collected" and
"**D** error-on-use, var UNSET (`-k postgres`): 14 errors, all `ERROR at setup`, verbatim
`RuntimeError: PG_TEST_PASSWORD is not set`" — and its "**A**" leg ran the PG legs green with
`PG_TEST_PASSWORD=ensemble_<dev>`. The 39 errors are the **documented, intended** fail-loud gate of a
change that is NOT this lane's work and is byte-identical to shipped `origin/latest` content.

The PG legs were **not** re-run here: the default `PG_TEST_HOST=127.0.0.1` `PG_TEST_PORT=5432` listener
exists on this host and a local listener does not prove it is a dev-only server, so running them would
have CREATED/DROPPED scratch databases on a PG server I was not authorised to write to. The dispatch
forbids DB writes. Evidence for the PG legs is owned by the parallel lane.

---

## Findings / anomalies

1. **No blocker.** No NEW red inside the declared blast radius on the merged tree.
2. **Pack registration delivered** — `test/packs/ens_db_pre_image_mutation_sonic_test.sh` + ONE `sonic`
   row in `.agents/tester/PACKS.md`. Both are **uncommitted working-tree changes** on the integration
   branch (the tester does not commit): the pack is registered and runnable NOW, but the row only becomes
   repo-visible to other gates once the leader/dev commits it. Neither path is part of the staged release
   payload (`stage.sh` ships `agents, config.yaml, ensemble-prod, frontend, launcher.sh, manifest.json,
   plugins, guidelines, tool-usage-artifacts, scripts/upgrade, daemon/plugin_subsystem` — not `test/` and
   not `.agents/`), so the v0.32.18 stage is unaffected by the pack's existence.
3. **Declared, still-untested residuals (from the HANDOFF, not closed by this lane, none is a red):**
   (a) real-psycopg PG abort/recovery of the SAVEPOINT guard — modelled by the PG-abort-semantics stub
   plus the empirical SQLAlchemy/SQLite `begin_nested` probe; my T3 proves the pin can fail, not that a
   real PG behaves the same; (b) the envelope's own STEP 1/STEP 2 fence run (destructive sweep) —
   deliberately not executed by a tester; (c) the live-row flip's effect on an actual weekly sweep run;
   (d) the foreign promptver PG legs (see above).
4. **Anomaly — foreign commit on the integration branch** (already filed by the developer as
   `1deb3c9c-a4ac-4e33-979f-492d7993dd88`): `31baef832` touched two `tests/` files on this branch that
   this lane did not commission. Verified benign here — both files are byte-identical to `origin/latest`
   (the finalize merge was clean) and their measured behaviour matches the owning lane's recorded legs
   exactly. No new anomaly raised.
5. **Anomaly — release-slot collision** (already filed as `4d1d87a3` by giter): the parallel lane
   published `v0.32.17` at a PRE-BUMP tree, so this lane cut `v0.32.18`. Confirmed in the tree:
   `v0.32.18` is annotated, peeled, pushed, and staged; `v0.32.17` exists as a staged release dir but
   was never promoted (`current` = v0.32.15). No action taken by the tester.
6. **Note (not an anomaly) — `.agents/tester/PACKS.md` grew by exactly one table row** for this pack; the
   row-citation guard (`tests/unit/test_packs_row_citations.py`) was re-run afterwards: **3 passed**.

## Fence state

Hermetic. No promote, no restart, no re-bind, no write to the live DB (the only live-DB contact was a
`READ ONLY` session with an explicit rollback). Product code was not modified: the only worktree writes
are the new pack script and the one PACKS.md row, both inside the tester's permitted surface. The
mutation work ran entirely on scratch copies under `/tmp` (now removed). The live `.env` was parsed
per line and never sourced; no secret was printed.

---

## ADDENDUM (2026-12-05) — re-dispatch #1 + the live-row template substitution (sonic-developer)

- **Re-dispatch #1 (review findings 1–6) landed and shipped as `v0.32.19`** (annotated `e4a5a1a1555e56408d9f8fa9d7689e16422c28f0` → peeled `c11ab367f4a6e33b353811c6153531aee6b52229`). This RESULTS file documents the ORIGINAL tip `86382d5764e1af33e6abeff55efd14e005108754` — that is **history, not a superseded verdict**: every result above was true of the tree it tested, and the r2 tree is a superset of it.
- **Suite census moved 13 → 17 nodes** (the 4 LIMIT-immunity pins, review finding 1). Merged-tree gate at `04472ccd5`: **88 passed / 4 skipped** (was 84/4).
- **Mutation pack re-run on the re-dispatch merged tree: `RESULT: PASS`** — baseline 17 passed; M-A 9F/8P; M-B 2F/15P; M-C 4F/13P; each restored to 17 passed; worktree module sha256 `c315f6bd46f1565f1cf8ffe555e24f1d342a5670849850164905388ebdf11b4d` unchanged. Registry row refreshed (`.agents/tester/PACKS.md`, 17 nodes). **Runner rule:** run the pack ONLY on a quiescent tree — one spurious FAIL was produced by launching it concurrently with a merge (it read a partially checked-out tree).
- **Post-flip and post-substitution evidence are now committed beside the plan home** (`evidence/post-flip-message-2026-12-04.txt`, `evidence/post-substitution-message-2026-12-05.txt`), so the byte-identity claims are self-evidencing from the tree alone.
- **The live-row template substitution** (8 `<PENDING-FINALIZE>` slots → the bound values; post-write body sha256 `8798b455c9bac0388a639bdb18a96d14a905ecb0c21255903d702098130654ac`, 0 placeholders, L303/L304 unchanged) was verified from the live body by the integrator: all 7 extracted commands PASS (`commit` / rc=0 / `blob`; STEP 2 digest == the bound digest). The fence-binding chain now RUNS; the weekly sweep at 2026-12-05 20:30 UTC is no longer degraded by the placeholder slots.
