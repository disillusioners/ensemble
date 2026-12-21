# btcost round-2 verification legs (module btcost-r2-m5-verify)

Branch `sonic/btcost-r2-m5-verify`, base `3a63f270d4b38f4a0ecd728fd2b52c3bdf1f13c3`
(= M1+M2+M3 merged, the round-2 content tip). Worktree
`/home/nea/ensemble-src-wt-sonic-btcost-r2-m5-verify`.
Every command below was run from that worktree with
`/home/nea/ensemble-src/.venv/bin/python` (the worktree has no `.venv`), and
the DB env scrubbed per VARIABLE (`env -u POSTGRES_*` is a SILENT NO-OP).

## Leg 2a — the stub test, as named (PASSED as a zero-collection record)

Round 1's named not-verifiable was `tests/integration/test_shared_meta_kv_e2e.py`.
That file is a STUB: its own docstring says the helpers were deleted and
"there is nothing left to exercise here end-to-end at this layer"; it carries
`pytest.mark.integration` + a skipif on `OPENAI_API_KEY` and defines no test.

    cd /home/nea/ensemble-src-wt-sonic-btcost-r2-m5-verify && S=$(mktemp -d /home/nea/.ens-scratch/btcost-r2-m5-XXXXXX) && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u PGDATABASE -u PLANE_MCP_URL -u PLANE_MCP_API_KEY ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$S" TMPDIR="$S" PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest tests/integration/test_shared_meta_kv_e2e.py -q -rfE --tb=short -p no:cacheprovider -p no:randomly --basetemp="$S/pytest"

Observed: `no tests ran in 0.29s`, pytest rc **5** (no tests collected).
Verdict: **PASSED as a record** — the not-verifiable AS NAMED is closed by
proving it collects zero tests. The REAL surface it named is closed by leg 2b.

## Leg 2b — the new scratch-DB E2E of the KV plumbing (PASSED)

New file `tests/integration/test_shared_meta_kv_seam_e2e.py` (intentionally
NOT marked `integration`, so it runs under the default gate). It drives the
REAL `assemble_context_messages` with REAL repositories
(`SQLModelInstanceRepository`, `SQLModelProjectRepository`,
`SharedMetaKVRepository`) on a REAL file-backed SQLite at `tmp_path` with
the house recipe: `NullPool` (never `StaticPool`), `PRAGMA journal_mode=WAL`,
`busy_timeout=10000`, FK enforcement ON.

    cd /home/nea/ensemble-src-wt-sonic-btcost-r2-m5-verify && S=$(mktemp -d /home/nea/.ens-scratch/btcost-r2-m5-XXXXXX) && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u PGDATABASE -u PLANE_MCP_URL -u PLANE_MCP_API_KEY ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$S" TMPDIR="$S" PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest tests/integration/test_shared_meta_kv_seam_e2e.py -v -rfE --tb=short -p no:cacheprovider -p no:randomly --basetemp="$S/pytest"

Observed: `collected 3 items` → **`3 passed in 6.32s`**.

What the three pins cover:
- `test_holder_gets_compact_block_with_stable_id_and_no_decoy_leak` — the
  holder gets exactly ONE `shared_meta_kv` block; the read happened once at
  the tree-root partition; the body is the COMPACT render
  (`json.dumps(sort_keys=True, separators=(",", ":"))`); the id is
  `kv:{TREE_ROOT_ID}`; a decoy row under another partition key does not leak.
- `test_non_holder_gets_no_block_and_no_kv_read` — the non-holder gets NO
  block AND the KV repo records ZERO reads (the fetch is skipped).
- `test_budget_renders_per_key_marker_and_omitted_tail_key` — the per-key cap
  renders the truncation marker and the section cap renders the
  `_omitted_kv_keys` tail key; the emitted body stays parseable compact JSON.

Mutation proof (run from scratch plugin files OUTSIDE the repo, via
`PYTHONPATH` + `-p`, nothing in the tree mutated):
- gate forced True → the non-holder pin REDs (`a non-holder of
  shared_meta_kv must not receive the ambient KV block`), 1 failed / 2 passed;
- gate forced False → the holder + budget pins RED, 2 failed / 1 passed.

## Leg 1 — the booted-daemon run of the KV seam (PARTIAL: boot observed, block emission NOT observed)

An ISOLATED boot from this worktree was made: scratch data dir
`/tmp/btcost-r2-m5-leg1-data`, scratch SQLite (`instances.db`), free port
**19871** (nothing else bound), mock LLM on 19872 (from this worktree's
`tests/mock_llm_server.py`), `PORT=19871 HOST=127.0.0.1 DATA_DIR=ENSEMBLE_DATA_DIR=<scratch>
PERSISTENCE_DB_PATH=<scratch>/instances.db ENSEMBLE_PORT_CLAIMS_DIR=<scratch>/claims`,
with BOTH mandatory pins on the shell that started the daemon:
`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` AND `ENSEMBLE_RAM_GUARD=0`. The live
daemon on this host was never contacted (it is v0.32.114; no restart, no
config change, no promote).

Boot facts, measured from the daemon's own stdout:
- the pre-existing fresh-SQLite blocker `20260714_000001` (`ALTER TABLE
  job_queues DROP CONSTRAINT IF EXISTS` → `near "EXISTS": syntax error`) was
  hit and worked around exactly as the house documents it (the
  `tests/fakes/f1_premark_helper.py` ledger pre-mark with a documented
  `skip_reason`);
- `12:32:34 - daemon.services.bind_retry - INFO - Bound 127.0.0.1:19871 on attempt 1 after 0.0s`;
- `12:32:44 - daemon.services.boot_epoch - INFO - Boot epoch captured (DB clock): 2026-12-21T12:32:44`;
- `/readyz` returned `{"status":"ready", ...}` with `checked_at
  2026-12-21T12:32:48.018598+00:00` → **readyz green ~14 s after the bind**
  (and ~4 s after the boot epoch), well under the Emperor-set 120 s boot SLO
  (the boot wall clock was observed at a 2 s poll cadence);
- `12:32:42 - daemon.services.context_messages - INFO - Ambient KV freshness ENABLED (per-turn fresh)`;
- `12:32:39 - daemon.config - INFO - [ContextMessages] kv_ambient_system_default_enabled=True (env ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED)`.

What the booted daemon did NOT show, stated plainly: the holder-vs-non-holder
block emission was **NOT observed** in that boot. No live agent turn was
driven to completion, so no `[SYSTEM CONTEXT: Shared Meta KV]` block was
produced for either role, and the "non-holder makes no KV read" claim was not
observed there either. The scratch-DB integration test (leg 2b) IS the
surface that closes that gap: it observes the block for the holder, its
absence and the skipped read for the non-holder, through the real assembler
and real repositories.

The booted daemon (pid recorded in the scratch dir) and the mock LLM were
STOPPED before this module finished; no listener remains on 19871/19872.

## Leg 3 — the round-1 gate re-derivation and the round-2 gate (PASSED; the number is 1194, NOT 1198)

Round 1 recorded "1198 passed in 177 s" with NO invocation. No round-1 gate log
survives in the tree (a search for "1198 passed" finds only the HANDOFF line
itself), so the list below is MY reconstruction of the HANDOFF prose, not
round 1's real list. The prose decomposes into exactly 35 file slots, which is
what calibrated the reconstruction (7 pin files + harness unit + 10 named
singles + the SIX pok suites + 17 named singles = 35).

Reconstructed round-1 list (35 files, exactly the order run):

    tests/unit/tools/test_slim_docstrings_pok.py
    tests/unit/tools/test_slim_docstrings_image_views.py
    tests/unit/tools/test_slim_docstrings_ctx_kv_logs.py
    tests/unit/tools/test_slim_docstrings_blueprint.py
    tests/unit/tools/test_slim_docstrings_misc.py
    tests/unit/tools/test_slim_doc_swap_marker.py
    tests/unit/tools/test_slim_marker_inherit.py
    tests/unit/test_injected_context_harness.py
    tests/test_loader.py
    tests/unit/test_tool_selection_golden.py
    tests/unit/test_phase0_quick_wins.py
    tests/unit/tools/test_schema_registry.py
    tests/unit/tools/test_pok_tools_unit.py
    tests/unit/tools/test_pok_gate_tool_unit.py
    tests/unit/tools/test_pok_census_route_unit.py
    tests/unit/tools/test_pok_explicit_scope_unit.py
    tests/unit/tools/test_pok_reslug_tool_unit.py
    tests/unit/tools/test_pok_curate_basis_unit.py
    tests/unit/tools/test_live_views_tool.py
    tests/test_image_tools.py
    tests/unit/services/test_tmp_image_substrate_phase1.py
    tests/unit/tools/test_context_tools.py
    tests/test_system_log_tools.py
    tests/unit/test_shared_meta_kv_tool.py
    tests/unit/tools/test_privileged_category_system_log.py
    tests/unit/test_blueprint_tools.py
    tests/test_chart_image_delivery_audit.py
    tests/unit/tools/test_image_gen_tool.py
    tests/unit/test_skill_feedback_by_name.py
    tests/unit/tools/test_critical_notes.py
    tests/unit/tools/test_board_link_tool.py
    tests/unit/tools/test_view_write_tool.py
    tests/unit/tools/test_kms_attach_env_ref.py
    tests/test_chart_tools.py
    tests/test_prompt_artifact_baseline.py

Command (background proc; the per-VARIABLE scrub as in every leg above):

    cd /home/nea/ensemble-src-wt-sonic-btcost-r2-m5-verify && S=$(mktemp -d /home/nea/.ens-scratch/btcost-r2-m5-XXXXXX) && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u PGDATABASE -u PLANE_MCP_URL -u PLANE_MCP_API_KEY ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$S" TMPDIR="$S" PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest <the 35 files above> -q -rfE --tb=line -p no:cacheprovider -p no:randomly --basetemp="$S/pytest"

Observed: **`1194 passed, 39 warnings in 189.93s (0:03:09)`**, rc 0, wall 203 s.

**My number is 1194, NOT round 1's 1198.** Why, plainly: round 1 never recorded
its file list, so my 35 files are a DIFFERENT SET by construction. The 4-test
difference is consistent with set drift, not a regression: the harness unit
`test_injected_context_harness.py` has 24 nodes today (the HANDOFF itself says
18 in round 1), and the pok suite members are my guess among the ~20 pok
files that exist (their node counts today: tools 42, gate 87, census 23,
explicit_scope 11, reslug 19, curate_basis 15; the 7th, heuristic_fallback,
16). Any of those pick differences moves the count.

Round-2 gate = the round-1 list PLUS four new pins
(`tests/unit/test_injected_context_harness.py` is already in the list):

    + tests/unit/test_category_gate.py
    + tests/unit/test_kv_ambient_tool_gate.py
    + tests/unit/test_ari_tools_note_budget.py
    + tests/unit/test_sonic_leader_dedupe_pins.py

Same command with the four appended (39 files total). Observed:
**`1311 passed, 39 warnings in 205.63s (0:03:25)`**, rc 0, wall 218 s.
The four additions collect 23 + 41 + 42 + 11 = 117 nodes, and
1194 + 117 = 1311 exactly.

## Summary of the three legs

| Leg | What | Verdict |
|---|---|---|
| 1 | Booted-daemon run of the KV seam (isolated scratch boot, port 19871) | PARTIAL — boot observed (readyz ~14 s, under the 120 s SLO), holder/non-holder block emission NOT observed (no live agent turn driven); the scratch-DB test is the surface that closes it |
| 2 | The stub test (zero tests) + the new scratch-DB E2E | PASSED — stub collects 0 (rc 5); new file 3 passed, mutation-proven both gate directions |
| 3 | Round-1 figure re-derivation + round-2 gate | PASSED as a re-derivation — reconstructed round-1 = 1194 passed (not 1198; different set), round-2 gate = 1311 passed |

