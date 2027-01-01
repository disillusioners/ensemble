# sonic tester — FINAL GATE (fresh instance) — cut `op-instruments-cut`

**Task:** `op-instruments-cut` (agents-ensemble 83da04de) — release cut "THE OPERATOR'S TWO INSTRUMENTS".
**Verdict:** `TEST: PASS`
**Tree under test:** detached worktree `/tmp/wt-sonic-gate-opinstr` @ `b1d965075414f475a1add71f09b38c44954d815b`
(= `origin/latest`; `git merge-base --is-ancestor origin/latest HEAD` = TRUE; ahead/behind = 0/0).
**Isolation:** the shared cut worktree `/home/nea/ensemble-src-wt-op-instruments-int` was NEVER written to
and NEVER mutated; every run happened in a dedicated detached worktree, created for this run and removed at the end.

This artefact is a NEW file. The previously committed
`.agents/tester/RESULTS/sonic-op-instruments-cut-results.md` (which measures the PRE-merge ancestor tip
`4517feb66`) is left untouched and un-superseded.

## Scope actually executed

Per the dispatch: the GATE only. The base census, the pre-fix-RED check and the pre-existing-red
attribution were NOT re-run — they are proven twice and committed in the prior artefact. They are
reported below as NOT-VERIFIABLE *by this run* (not as failures).

## GATE item 1 — `test/packs/schedule_condition_edit_unit_test.sh`

Command (own worktree, `PYTHON_BIN` = the house venv symlinked into the worktree):

    cd /tmp/wt-sonic-gate-opinstr && PYTHON_BIN=/tmp/wt-sonic-gate-opinstr/.venv/bin/python \
      timeout 600 bash test/packs/schedule_condition_edit_unit_test.sh

Result: `RESULT: PASS` (exit 0)
- IMPORT GUARD: OK
- SLICING PROOF: OK (150 nodes collected, expected 150)
- LEG 1 (acceptance, `tests/unit/test_schedule_condition_edit.py`): **67 passed**
- LEG 2 (regression, 4 files): **83 passed**
- Total **150 nodes**, as specified.

## GATE item 2 — `test/packs/metrics_read_unit_test.sh`

Command: `cd /tmp/wt-sonic-gate-opinstr && timeout 600 bash test/packs/metrics_read_unit_test.sh`

Result: `RESULT: PASS (6 legs)` (exit 0) — 6 legs, all exit 0:
`metrics_read_registration` 31 · `metrics_read_tools` 51 · `metrics_read_personas` 15 ·
`metrics_read_docs_surface` 23 · `metrics_query_protocol_consumer` 28 ·
`metrics_read_ari_resolved_surface` 7 → **155 nodes**.

## GATE item 3 — the three named targets

Command: `python -m pytest tests/unit/agents/test_ari_metrics_read_resolved_surface.py
tests/test_api.py::test_health_check tests/unit/tools/test_tool_full_doc_scheduling.py -v --tb=short
-p no:randomly -p no:xdist --timeout=120` → **11 passed** (7 + 1 + 3), rootdir
`/tmp/wt-sonic-gate-opinstr`.

Version: the four sites read `0.33.12` — `daemon/__init__.py:3`, `pyproject.toml:3`, `uv.lock:482`,
`tests/test_api.py:231` (`assert data["version"] == "0.33.12"`), and `test_health_check` PASSED.

## GATE item 4 — the prompt-artifact seal

- `python3 scripts/protection/generate_prompt_artifact_baseline.py --check` →
  `PROMPT-BASELINE: OK — 253 versioned artifact(s) match .prompt-artifacts.sha256` (rc 0).
- `sha256sum -c agents/.prompt-artifacts.sha256` → **253 OK / 0 failed** (253 lines total).

## GATE item 5 — the mutation proof on the load-bearing gate

Mutant: `daemon/services/scheduling_service.py:2018`
- from: `_condition_present = "condition" in payload.model_fields_set`
- to:   `_condition_present = payload.condition is not None`   (the requested variant)

Result: **exactly 2 legs RED** (the pack's LEG 1: `2 failed, 65 passed`; LEG 2 stayed GREEN at 83;
pack `RESULT: FAIL (leg1 rc=1, leg2 rc=0)`).

RED node ids:
1. `tests/unit/test_schedule_condition_edit.py::TestAgentToolSetsAndReadsBack::test_the_tool_clear_channel_removes_the_stored_condition`
2. `tests/unit/test_schedule_condition_edit.py::TestOmittedLeavesTheStoredConditionUnchanged::test_the_service_payload_explicit_null_clears_the_condition`

(The variant reproduces this cut's own value-vs-field-set defect: EXPLICIT NULL becomes
indistinguishable from OMITTED, so a clear stops clearing.)

Restore: BYTE-IDENTICAL, from a byte copy (never `git checkout --`).
`git status --porcelain` empty, `git diff --stat` empty, sha256
`2825c2799f6ea74e1867bd5ef8576a6a73fcf7bbe7ae3f6673c9d3e7c0392789` — identical to the pre-mutation value.

## Positive control — load-bearing, not vacuous

Receipt (the REAL strings, from the shipped test module's own fixture provider and the REAL spawn path):
- **POSITIVE** — a freshly spawned `ari` resolves `metrics_families`/`metrics_snapshot`/`metrics_history`
  and CALLS `metrics_families`: a REAL answer — `families[0].id = job_queue`,
  `read_status.registry_read_ok = True`, `matched_count/returned_count = 1/1`,
  and `metrics-unavailable` **absent**; the provider was actually read (`['families']`).
- **NEGATIVE (i) CATEGORY layer** — agent `coder` resolves **NONE** of the three; `## Metrics` absent
  from its rendered tools doc.
- **NEGATIVE (ii) IN-BODY layer** — the tool HANDED to `coder`:
  `Error: metrics_families REFUSED — reason=not-authorized: the metrics registry is readable by
  maintenancer, devops, wanderer and ari only` — the AUTHORIZATION token `not-authorized` is present,
  the substrate refusal `metrics-unavailable` is **absent**, and the provider reads are **empty**
  (the gate fired before any substrate read).

Load-bearing proofs (three further mutants, each restored byte-identically):
- **A1** `METRICS_AUTHORIZED_AGENTS` drops `"ari"` → **3 RED** (both positive "real answer" legs +
  `test_ari_passes_the_body_gate_and_reads_the_substrate`); the category legs stayed GREEN.
- **A2** `METRICS_AUTHORIZED_AGENTS` admits `"coder"` → **1 RED**
  (`test_the_handed_tool_is_refused_by_token_not_by_crash`) — the in-body negative leg can fail.
- **B** `agents/coder/meta.json` `tools.allow` gains `"metrics-read"` → **2 RED**
  (`test_an_agent_outside_the_set_does_not_resolve_the_tools`,
  `test_the_outside_agent_tools_doc_carries_no_metrics_section`) — the category negative legs can fail.

So no leg of the positive control is green because it cannot fail.

## Isolation

- My worktree: created detached at `b1d965075414f475a1add71f09b38c44954d815b`, removed at the end
  (`git worktree remove`, membership asserted via `git worktree list --porcelain` before removal).
- The shared cut worktree `/home/nea/ensemble-src-wt-op-instruments-int` was read-only throughout:
  `git status --porcelain` empty, `git diff --stat` empty, and
  `daemon/tools/metrics_read.py` / `daemon/services/scheduling_service.py` carry the SAME sha256 as
  the tree under test (never mutated).
- Fences: `ENSEMBLE_SELF_ENV=dev`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, `ENSEMBLE_RAM_GUARD=0`,
  `PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH=$PWD`, per-variable env scrub (never the `env -u POSTGRES_*`
  glob idiom), pytest scratch root OUTSIDE the tree. No promote, no arming, no live DB, no daemon boot.

## not-verifiables (volunteered)

- The base census, the pre-fix-RED check and the pre-existing-red attribution were NOT re-run (out of
  scope by dispatch; committed in the prior artefact). Not-verifiable *by this run* — not a failure.
- No live-daemon / live-DB end-to-end fire of a schedule condition (the cut's own known gap).
- `metrics_read_mutation_legs.sh` / `metrics_read_mutation_matrix_test.py` NOT run (the dispatch
  exempted it; `MT-VQ01` is the documented inert leg). The three metrics mutants above were planted by
  this lane's own harness instead.
- The whole `tests/unit/tools/` directory was NOT run (it hangs — pre-existing).
- The REST re-arm against a REAL adapter and the DB-tier survival across a real boot seeder are
  exercised only by the lane's own hermetic legs (the cut's own "untested" list).

## Gate summary

| # | Item | Expected | Measured | Verdict |
|---|------|----------|----------|---------|
| 1 | `schedule_condition_edit_unit_test.sh` | 150 nodes (67/83), PASS | 67 + 83 = 150, PASS | ✅ |
| 2 | `metrics_read_unit_test.sh` | PASS, 6 legs | PASS, 6 legs (155 nodes) | ✅ |
| 3 | 3 named targets | 7 / 1 / 3, version 0.33.12 | 7 / 1 / 3 = 11 passed, 0.33.12 | ✅ |
| 4 | prompt-artifact seal | OK 253; 253 OK / 0 failed | OK 253; 253 OK / 0 failed | ✅ |
| 5 | mutation proof | variant, 2 legs RED | 2 legs RED, byte-identical restore | ✅ |
| + | positive control | real answer; both refusals | receipt + 3 load-bearing mutants | ✅ |

**`TEST: PASS`** — this verdict authorises the TAG for `b1d965075414f475a1add71f09b38c44954d815b`.
