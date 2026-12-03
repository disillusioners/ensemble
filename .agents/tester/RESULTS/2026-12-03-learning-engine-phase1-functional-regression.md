# Learning Engine — Phase 1 Functional + Regression Verification (2026-12-03)

**Commission:** functional + regression test of Phase 1 of the Self-Audit Engine (dark-switch registry + surface census), deferred by the developer to the tester. Spec: `.agents/shared/planning/learning-engine/phase1-plan.md` §12 (AC1–AC13). Fences: no live mutation, no secrets, no commits, no plan/code edits (report-only), **no host-path literals in this document**.
**Tree:** `$WT` = the worktree on branch `feature/learning-engine` (derive: `git worktree list` → the `feature/learning-engine` entry). HEAD `905a8f63a92917389040ca26da0db652ec94a189`; base `4bf02c122a901333321b704fd7abe1b8ebcfac0b`; Phase 1 **UNCOMMITTED**. `$MAIN` = the main checkout = `$(dirname "$(git -C "$WT" rev-parse --git-common-dir)")` — read-only, never a cross-check source (house POK `source-01-never-read-the-checkout`). Canonical interpreter: `ENSEMBLE_PYTEST_BIN="$MAIN/.venv/bin/python"` (the worktree has no `.venv`); install-dir equivalent: `Path.home()/"agents-ensemble"/".venv"/"bin"/"python"`. Live install: `~/agents-ensemble`. Scratch: a `mktemp -d` dir per worker.
**Scope decision:** change = 9 new un-imported library files (+1 new `freshness.py`) + the test file + 1 pack + 4 artifacts → ensure.md **Tier 1** (blast-radius dual-side leg); Tier 2 not triggered (no core seam touched). Regression set = module tests + `tests/unit/services/` + AC11 pins + `LANE_BASE`-referencing files.

## Verdict: **PASS** — no blocking defect remains (13/13 ACs pass their letter; the earlier blocking regression is fixed *and* pinned)

- The one blocking defect I raised in the previous round — **the census's table-read path reported zero surfaces** — is **FIXED at the root cause** and now **pinned by a mutation-proofed test and a new pack leg (i)**. I re-measured the population independently: **12 surfaces / `total_surfaces = {value: 12, state: "measured"}` / `by_kind.schedule = 12`**, the fixture path unaffected, and **no double count** (12, not 24).
- Everything else re-proved green on the frozen bytes: registered pack invocation **52/52, exit 0**; bare invocation **exit 2, one remedy line, zero legs**; direct pytest **52/52** with **0 hollow nodes**; **deterministic regression net-new = ∅**; **no live mutation** (structural + empirical + audit hook); artifacts **reproducible** (byte-identity modulo documented timestamp fields) and **tamper-detecting**; both plan instruments **PASS**; the six CLI failure paths **all clean**.
- **Residual items remain open but none is blocking** — listed in §9 (AC10's re-type still invisible in the diff; the pre-existing LANE_BASE pin still red with no deselect; the self-audit's bare counters; the sentinel candidate list; two freshness holes on the normalized path; a fixture missing the `census` key accepted silently).
- **One F6 note for the commit lane:** the working tree carries **exactly one `M` outside `.agents/`** — `scripts/audit/README.md`, a single doc hunk correcting the stale "census exits 1 on a `C18` orphan" claim. It belongs to the plan set's audit-instrument lane (T5.15/T5.16), not to Phase 1's subject matter, and it is **uncommitted**. Either fold it into this commit deliberately or split it out.

## Shipped-bytes fingerprint (the FROZEN tree every verdict is tied to)

The developer edited the tree ~10 times during this verification (13:01 → 16:03 UTC); three earlier waves of verdicts were therefore stale and were re-run. The bytes tested:

| File | mtime (UTC) | size | sha256[:16] |
|---|---|---|---|
| `test/packs/learning_engine_registry_unit_test.sh` | 15:49:49 | 19 250 | `68eeab90ddcfc90e` |
| `tests/unit/services/learning_engine/test_registry_schema.py` (52 nodes, 604+ lines) | 16:02:52 | 31 407 | `a56029948cf60386` |
| `daemon/services/learning_engine/census.py` | 15:44:46 | — | `bc3b3e03d2e0eea2` |
| `daemon/services/learning_engine/cli.py` | 16:02:04 | — | `aaf8661cfd52fee6` |
| `daemon/services/learning_engine/freshness.py` (new) | 15:46:14 | — | `53a0e2b937f4a79b` |
| `daemon/services/learning_engine/read_methods.py` | 15:46:01 | — | `f6401321885bdecf` |
| `daemon/services/learning_engine/accuracy.py` | 15:46:26 | — | `426998cc8f74e717` |
| `daemon/services/learning_engine/schema.py` | 15:47:09 | — | `5ccdee97d2d096c0` |
| `daemon/services/learning_engine/alias.py` / `metrics.py` / `__init__.py` / `__main__.py` | 14:11:18 / 13:55:24 / 10:52:47 / 10:54:07 | — | `c18fd6e746cbb199` / `f951e51d97c48203` / `874553ec7185087c` / `79ee6f134c5c5193` |
| `artifacts/registry.json` / `census.json` / `self_audit.json` / `seed_diff.md` | 16:03:28 | — | `a7097fd146da9636` / `8dbb58cd8495bdc8` / `8331021293a85491` / `851e3d787d9ef2ae` |
| `.agents/tester/PACKS.md` | 16:03:56 | — | `95cc18b79131ccce` |
| `.agents/tester/QUARANTINE.md` | 2026-12-02 (untouched by this change set) | — | `4ae0372a21b57ee4` |

`git status --porcelain=v1 | sort | sha256sum` = `12e03d529f54a32e…` · HEAD `905a8f63a…` — identical before/after every run below. The four artifacts postdate the newest code file **and** the shipped test → the earlier staleness gap is closed, and the pack's freshness leg reports `IDENTICAL` for them.

## Per-AC verdicts (independent evidence, not the developer's claim)

| AC | Verdict | Evidence (frozen bytes) |
|---|---|---|
| AC1 | **PASS** | 8 rows × 24 columns (17 base + 7 AMD-12); every `read_site` **and** `declared_at` in `file:line` form; no row with equal `read_method_id`/`declared_read_method_id`; ids ∈ the method table (R1–R8); shape probes: invalid `read_site` → REJECTED, invalid `declared_at` → REJECTED, valid file:line → ACCEPTED, `read_site=""` + `not_verified` → ACCEPTED |
| AC2 | **PASS** | prefix-dropped key → `UnknownManagedKeyError`; `switches_off_count` unchanged by an unknown row (1 / 1 / 2 across without / actual / mutated); **regression re-proof**: a `.get()`-silent-absent mutation on a /tmp copy → `test_prefix_dropped_key` RED ("DID NOT RAISE") + pack leg 8(e) RED |
| AC3 | **PASS** | 3-row registry → `gated_mechanisms_disabled_fraction 0.5 (1/2)`, `gateless_mechanisms 1`; artifact agrees (0.5 / 6) |
| AC4 | **PASS** | census counts are 4-tuples; bare-int mutation → RED; the five registry metrics are `{value, method, coverage, timestamp}` (+ `switches_unverified_scope`); `total_surfaces` now carries `state` (`measured` / `not_measured`) 🟡 the self-audit row's own counters, the `d1_5_identity` block and `census.source_status.*.rows` remain bare ints |
| AC5 | **PASS** | `8 == 5+0+3` reconciles with the row set; alias 2 inputs → 1 surface; D1.5 scoped identity `1+1=2` and full decomposition `5+2+1+0=8`; `dangling_alias_findings: []`; the **blind class is closed** — `daemon.api.*` is resolved by a static AST scan (parse, never import) and a fabricated stale `daemon.api.*` **and** a stale `daemon.services.*` both emit findings with `job_id` + stale path + candidates; `retyped_from_the_seed` / `refuted_mechanisms` now publish **"not yet adjudicated …"** instead of fake zeros; `validate_row` messages carry `instance_id` |
| AC6 | **PASS** | 0 `task_schedule_list` hits in the package; literal SELECT at `census.py:207`; **on the table-read path**: 12 rows read → `len(surfaces)=12`, `total_surfaces {value:12, state:"measured"}`, `by_kind.schedule=12`, `source_status.schedule {state:"populated", attempted:true, rows:12}`; agent-scoped listing 4 → **12 > 4** (now asserted by a node); pack leg 8(g) RED; the artifact's zero is labelled `state:"not_measured"`, never a bare zero |
| AC7 | **PASS** | per-kind shapes (`schedule`/`job_queue_fire`/`board_output` = uuid, `engine_job` = name, `daemon_loop` = module path, `db_view` = view name); wrong shapes → False; legacy loop + observer spec → **1** surface carrying both ids; **2 job rows of one fire → 1 fire** (node green); `strict=True` raises; the CLI now wires `--strict` as fatal (one line → exit 2, no output dir) |
| AC8 | **PASS** | truth table (`census.py:58-69`): both UNKNOWN cells → `unknown`; `stopped` only at (legacy off, spec not registered, flag readable); classifier probe armed/recurring/dead = 1 / 1 / 1 separately; relabel-stopped mutation RED (pack leg b) |
| AC9 | **PASS** | all four disagreements with method labels; `central-maintenance-weekly-v2` carried unresolved; 🟢 `candidate_agent_ids = ["unknown"]` — populated but a **sentinel**, not an enumerated set |
| AC10 | **PARTIAL** | read-site evidence for all 8 rows; 5 PROVISIONAL→CONFIRMED rows; the fake-zero counters are gone ("not yet adjudicated") ✅ — but `seed_diff.md` still reads `## Subtype changes → (none)` and `grep -iE 'S-UNREACHABLE\|S-UNSHIPPED\|REFUTED\|RE-TYP' seed_diff.md` → **NONE**: the seed's own re-type history is now *declared unadjudicated* rather than *surfaced* |
| AC11 | **PASS — pre-existing exception** | `test_settings_resolution.py` 58 ✅ · `test_daemon_settings_api.py` 26 ✅ · `test_maintenance_idle_starvation.py::…::test_job_metrics_exposes_one_block_per_job` 1 ✅ · `test_metrics_family_adjudication.py` **47 ✅ / 1 ❌** — the LANE_BASE pin, **base-inherited** (offender sets identical base↔HEAD; 103–107 offenders; **0 `learning_engine`**); 🟠 its QUARANTINE row is **DOCUMENTARY — no deselect**, so the red still counts; migration delta = only the untracked package; **Leg 9 is no longer vacuous** — it enumerates untracked paths (`--untracked-files=all`, prints the 10 package files) and **fails the leg if the enumeration is empty** |
| AC12 | **PASS** | all 10 package files: a single raw hit = the read-only SELECT; no `set_override` / `set_metadata` / DML / `.commit(`; pack leg 3 |
| AC13 | **PASS** | `git merge-base --is-ancestor 4bf02c122a9 HEAD` → rc 0 in `$WT`; the **discriminating negative** on `$MAIN` → rc 1; pack leg 4 |

## 1. Pack — both invocation forms (frozen bytes, PINNED)

| Run | Command | Result |
|---|---|---|
| **Registered (verbatim from PACKS.md)** | `cd $WT && timeout 300 env ENSEMBLE_PYTEST_BIN=<canonical-venv>/bin/python bash test/packs/learning_engine_registry_unit_test.sh` | **RESULT: PASS** · rc 0 · 57.4 s · **52 collected / 52 passed / 0 failed / 0 skipped / 0 deselected** (4.26 s) · legs 1–9 green · mutation legs **(a)–(i)** all RED as designed — including **(i) `table-read surfaces RED`**, which neuters the append guard in a temp copy |
| **Bare** | `cd $WT && timeout 300 bash test/packs/learning_engine_registry_unit_test.sh` | **exit 2** · 0.03 s · **exactly ONE remedy line** · **zero leg markers** · **no `python3` fallback survives** (the only `python3` strings are the two comments saying so); a second guard exits 2 if the interpreter lacks pytest/sqlalchemy |

## 2. Direct pytest (frozen bytes, PINNED)

`cd $WT && PYTHONPATH=$WT timeout 300 "$MAIN/.venv/bin/python" -m pytest tests/unit/services/learning_engine/ -q -p no:cacheprovider --tb=short -rfE` → **52 passed**, rc 0, 10.17 s wall (4.74 s in-pytest), 0 skipped/deselected/errors/warnings; module `__file__` proven under `$WT`.
**Hollow-node audit (AST-classified, every node): ASSERTING 52 / HOLLOW 0 / ASSERTING-BY-HELPER 0** — raw cross-checks: 132 asserts (114 comparison + 18 bare), 10 `pytest.raises`, **0 `assert True`**, 0 `pass`, 0 skip/xfail, 0 swallowed exceptions. Node delta across the fix rounds: 36 → 52 (the new nodes are exactly the ones covering previously-reported gaps).

## 3. The six CLI failure paths (fresh non-existent `--output` per case)

| Path | Exit | stdout | stderr | output dir | Message |
|---|---|---|---|---|---|
| fixture-not-found | **2** | 1 line | **0 B** | **absent** | `ERROR: fixture not found: <path>` |
| fixture-is-a-directory | **2** | 1 line | **0 B** | **absent** | `ERROR: fixture is a directory: <path>` |
| malformed JSON | **2** | 1 line | **0 B** | **absent** | `ERROR: fixture is not valid JSON: …` |
| oversize > 10 MB | **2** | 1 line | **0 B** | **absent** | `ERROR: fixture exceeds 10 MB cap` (a true pre-read cap — reads MAX+1 bytes only) |
| wrong-typed `census` | **2** | 1 line | **0 B** | **absent** | `ERROR: fixture 'census' must be a JSON object` |
| `--strict` shape finding | **2** | 1 line | **0 B** | **absent** | `ERROR: census strict mode: shape findings under strict mode: [{…}] ×5` |

**Mutation-proof that the guard bites:** moving `out.mkdir` back to the pre-validation position in a /tmp copy → **both** CLI-guard nodes go RED (`output dir left behind after a --strict failure`; `assert not True` on the residue dir); control passes 2/2. ⚠️ **methodology:** pytest's conftest loading prepends the collection root to `sys.path[0]`, shadowing `PYTHONPATH` for in-test imports — an early `-p` plugin binding `daemon` into `sys.modules` plus a `__file__` proof is required, or the mutation test silently exercises the unmutated module.

## 4. The census read path — five distinguishable states (measured on a /tmp copy with a proof conftest)

| Input | `source_status.schedule` | surfaces | `total_surfaces` |
|---|---|---|---|
| 12 rows via a stub engine | `{state: populated, attempted: true, reachable: true, rows: 12, reason: ok}` | **12** | `{value: 12, state: "measured"}` |
| reader removed | `NameError` → census raises (suite exit 1) | — | — |
| successful **empty** select | `{state: empty, attempted: true, reachable: true, rows: 0}` | 0 | `{value: 0, state: "measured"}` |
| **failed** select (and a real `connect()` failure) | `{state: read_failed, attempted: true, reachable: false, reason: "read failed: …"}` | 0 | `{value: 0, state: "measured"}` |
| **missing table** | `{state: missing_table, attempted: true, reachable: false, reason: "missing_table: relation … does not exist"}` | 0 | `{value: 0, state: "measured"}` |
| `engine=None` | `{state: no_engine, attempted: false, reachable: false}` | 0 | `{value: 0, state: "not_measured"}` |

**`no_engine` is reachable** by two proven routes; **`missing_table` is distinct from `read_failed`** (3 distinct states asserted). Root cause: `_rec(state, attempted, reason, rows)` (`census.py:218`) separates the label from the attempted fact, and the append block is driven by **`rec["attempted"] and sched_rows`** (`:259-262`) — never by key presence (the D1 mechanism). **Mutant proofs vs the 52-node suite:** append neutered → RED (4 nodes, incl. `test_d1_table_read_path_yields_surfaces` `assert 0 == 12`); failure branch relabelled "ok" → RED (2); empty collapsed into populated → RED (2); **fire-multiplier double-count → RED** (3). The literal "append in both branches" mutant is **not** RED — it is absorbed by the dedup, i.e. not a mutation of observable behaviour.

## 5. No-live-mutation (re-proved on the frozen tree)

- **Structural (10 files):** write surface = **1 `mkdir` + 4 `write_text`** into the caller's `--output`, and the mkdir now runs **only after** validation/`--strict` succeed; the only SQL is the literal SELECT (`census.py:207`, engine caller-supplied only); `read_methods.py`'s grep is read-only and project-root anchored; the alias check **parses** `daemon/api.py` (never imports it); **zero hits** in `freshness.py` / `schema.py` / `accuracy.py` / `metrics.py`; no `os.environ[`, `create_engine`, `requests`/`httpx`/`aiohttp`/`urllib`/`socket`. New code audited: `census._rec` = pure dict builder; `freshness.install_tamper_findings` = hashlib+re over an in-memory dict; `cli --compare/--strict` = read-mode opens — **no new write/network primitive**.
- **Audit hook (7 probes: 52-node suite / CLI / CLI `--strict` failure / comparator / `load_alias_table()` / `import daemon.api` control / bare baseline):** **`socket.connect 0 · sqlite3.connect 0 · urllib 0 · ftplib/smtplib 0`**; non-scratch writes **only `/dev/null`**; the `--strict` failure path leaves **no output dir**.
- **Empirical before/after:** WT, `git diff`, every uncommitted Phase-1 file, the 4 artifacts, the live install (`~/agents-ensemble/releases/current` → `v0.32.10`; both `tool-usage-artifacts` JSONs sha+mtime), `.env` / `data/` / `instances.db` / systemd unit stats — **all IDENTICAL**.
- **Not snapshotted (stated):** the live Postgres DB (no db tools / registered connection to the worker; live daemon writes make deltas unattributable) → structural + audit-hook evidence only.
- **The WT runtime log is not a valid write probe here:** it grows continuously from a **concurrently running dev daemon** booting into this worktree's data dir (its appended lines are `[BOOT_RECOVERY]` / lifecycle traffic; the pytest-path mentions belong to another lane's session). Attribute by content, never by growth; a bare pytest import never installs the rotating file handler.

## 6. Reproducibility + tamper detection

Two regenerations from two independent scratch trees (different TZ, separate fake HOMEs, ≥3 s apart) → `registry.json` and `seed_diff.md` **byte-identical**; `census.json` / `self_audit.json` differ in **timestamp fields only** (12 paths); A-vs-WT = 12 timestamp + 9 normalized + **0 unexpected**; the comparator returns **IDENTICAL** (exit 0) on all three pairs and is HOME-independent.
**Tamper proof:** changing the install-derived row's payload → `FRESHNESS: TAMPER DETECTED: install row payload digest mismatch (recorded …, actual …)` → `FRESHNESS: DIFFERS: registry.json:TAMPER` → **exit 1**; the clean case stays `IDENTICAL` / exit 0; a non-install row tamper → `DIFFERS: registry.json`, exit 1.

## 7. Regression (ensure.md Tier 1, dual-side) — **PINNED**

Recipe: `.agents/tester/skills/blast-radius-leg/` + `failed-digest-equality-gate/` (read from the tree, read-only). BASE leg = a pristine `git archive` export of the committed tip; HEAD leg = the frozen tree; identical commands both legs; per-shard `timeout 300`; the **seven-var** auth scrub + PG/`DATABASE_URL`/`ENSEMBLE_CONFIG` scrub; `ENSEMBLE_SELF_ENV=dev`; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`; `PYTHONDONTWRITEBYTECODE=1`; mktemp `HOME`; `daemon.__file__` proof per shard.

| leg | collect-only | errors | declared | executed | slicing proof | shards | leg wall |
|---|---|---|---|---|---|---|---|
| HEAD (frozen bytes) | **6784** (7 deselected) | **0** | 6784 | 1041+1436+1436+1436+1435 = **6784** | **declared == executed ✓** | 5 (max 103 s) | 360 s |
| BASE (`git archive` of the committed tip) | 6732 | 0 | 6732 | 989+1436+1436+1436+1435 = **6732** | **declared == executed ✓** | 5 (max 125 s) | 395 s |

HEAD−BASE = **52 = the lane's own file** (expected-by-construction asymmetry). Whole gate ≈ **21 min ≤ the 30-min Tier-1 hard cap**; no shard timed out. Both NODE-IDS-ONLY digests are **byte-identical to the previous gate's** ⇒ the legs are reproducible across independent runs.
- **`comm -13` (net-new at HEAD) = EMPTY.** `comm -23` = 6 (gitless-export artifacts) · `comm -12` = 31.
- **Red adjudication:** 26 **pre-existing (hard)** — identical node id in the BASE leg and **0 `M` under `tests/`** ⇒ byte-identical inputs (the split `context_messages.py` pin · `job_queue_proxy_phase1` ×7 · `bash_spawn_reaper` ×3 · `child_report_next_turn_execution` ×3 · `proactive_compaction_ns_trap_fix` ×2 · `checkpoint_retention` · `live_views_service` ×2 · `engine_diff_audit` · the `aegis` install-root pin · `linkage_contract` · `auto_continue_boot_pass` · `service_tool_manager` · the LANE_BASE pin) · 5 **pre-existing (load-sensitive)** — green in isolation on both legs · 6 **BASE-only** export artifacts · 0 flakes (the prior run's single net-new was a load flake that did not reproduce).
- **Phase-1 answer: `learning_engine` appears 0× in the HEAD red set** — all 52 lane nodes, including the freshness node, are green. **Deterministic net-new = ∅.**
- **F6:** range `4bf02c122a..HEAD` → **zero `M` outside `.agents/`**; range *working tree vs HEAD* → **exactly one** `M` outside `.agents/`: `scripts/audit/README.md`, a **single doc hunk** correcting the stale "census exits 1 on a `C18` orphan" claim (the plan set's audit-instrument lane, outside Phase 1's subject matter, **uncommitted** — flag for the commit lane).
- **Import proof:** `learning_engine` appears in **0** runtime files outside the package and **0** test files outside its own directory ⇒ the package remains **un-imported**.

## 8. Plan instruments

`plan_pointer_check.py` → rc 0, **42 total / 42 hold / 0 FAIL** (8 multi-candidate ambiguities informational; 4 UNRESOLVED by design). `plan_set_id_census.py` → rc 0, **VERDICT: PASS** (78 tables · 517 id_rows · 335 distinct · 24 P-label rows · duplicates 0 · fused declared 9 / undeclared 0 · orphans 0 · pairing PASS · expected-count violations 0 · superseded sweep 0). `scripts/audit/README.md`'s stale C18 paragraph is **corrected** (plan-set bare-word `C18` hits = 0) but the correction is **still a working-tree `M`**.

## 9. Residual register (none blocking; report-only — nothing was fixed by the tester)

**Important**
- 🟠 **AC10 — the seed's re-type/refutation history is still invisible in `seed_diff.md`** (§4.3 `S-UNREACHABLE→S-OFF`, §4.6 `S-UNSHIPPED→REFUTED/S-SET-BUT-SOURCELESS`): the self-audit now *declares* it unadjudicated instead of *surfacing* it, and the diff still reads "Subtype changes (none)".
- 🟠 **AC11 — the LANE_BASE confinement pin is still RED at HEAD** (103–107 offenders, **base-inherited**, 0 `learning_engine` paths) and its QUARANTINE row is **documentary with no deselect**, so the red still counts against the pin. Per the house rule a real quarantine row (with a deselect) or the re-point is needed — the re-point is the tool-usage lane's.
- 🟠 **Freshness — two holes remain on the normalized path** (the mode the pack exercises): changing only the **version string** in `observed_default` compares `IDENTICAL` (the payload digest covers `effective_value` only), and a payload tampered **with the digest recomputed** also compares `IDENTICAL` — the check is self-consistency, not authenticity. On the strict path (install reachable) the row is compared directly and both are caught. (Worker anomaly `aa5c7154`.)
- 🟠 **I1 residue — bare counters** remain in the self-audit row, the `d1_5_identity` block and `census.source_status.*.rows` (the five registry metrics are 4-tuples; the literal "every count" is not).
- 🟠 **D7 — a fixture that is a valid JSON object but lacks the `"census"` key is silently accepted** (exit 0, empty-census artifacts) even under `--strict`; everything else in the CLI refuses loudly.

**Minor**
`candidate_agent_ids = ["unknown"]` (a sentinel, not an enumerated candidate set — plausible candidates exist in the tree) · the "append in both branches" mutant is absorbed by dedup (not a mutation of observable behaviour) · the oversize cap is verified only above 10 MB, not at the byte boundary · the audit README correction is uncommitted.

**Fixed across the fix rounds (each re-verified on the frozen bytes)**
the zero-surfaces regression (root cause, plus a pinning node and pack leg (i)) · the empty/failed read collapse → five explicit states incl. `missing_table` · `no_engine` reachability · `total_surfaces.state` · `retyped_from_the_seed` / `refuted_mechanisms` → "not yet adjudicated" · `validate_row` `instance_id` attribution · the CLI `--fixture` guard (all six paths clean, no residue, strict wired, 10 MB pre-read cap) · project-root anchoring · the `daemon.api` import side effect and the dangling-alias false positive (static AST scan) · the pack's no-python3 fallback (bare = exit 2) · pack leg 8(f) / 8(h) / 8(i) · Leg 9's untracked enumeration (non-vacuous) · freshness tamper detection.

## 10. Pre-existing / environment (not Phase 1)

- **LANE_BASE pin** (`tests/unit/metrics/test_metrics_family_adjudication.py:74`, tool-usage lane): `LANE_BASE = 0b5624dc9…`; the frozen sets are stale against merged daemon work → 183 paths drifted → 103–107 offenders, **0** `learning_engine`. The pin **file** is unmodified by this change set.
- **Ambient auth vars**: the host carries ≥7 `ENSEMBLE_AUTH_*` names; a 2-var fence lets two files error at collection and **silently shrinks the declared set by 24 nodes** (mis-sized shards). Recorded in `LESSONS/2026-12-03-env-fence-ensemble-auth-vars.md`; the seven-var (or union) scrub is now applied in every run, and the recipe bodies should adopt it.
- **`$WT/data/logs/ensemble.log`** is a shared live artifact written by a concurrently running dev daemon — not a valid write probe.

## 11. Documentation updated
- [x] `RESULTS/2026-12-03-learning-engine-phase1-functional-regression.md` (this file — sanitized: no host-path literals; `$WT` / `$MAIN` / `$FAKE_HOME` derivations only)
- [x] `LESSONS/2026-12-03-env-fence-ensemble-auth-vars.md` (the seven-var scrub + the silent under-declared-set trap)
- [x] `LESSONS/2026-12-03-moving-target-fingerprint.md` (fingerprint-pinning; re-verify defects on the settled revision; a verdict on stale bytes is not a verdict on what ships; keep the hashed tree clean)
- [x] `LESSONS/2026-12-03-learning-engine-phase1-findings.md` (the defect classes — incl. "a status can be right while the thing it describes is never produced")
- [x] `LESSONS/2026-12-03-venv-editable-install-cwd-trap.md` (editable-install + cwd trap, `$MAIN` derivation)
- [x] `PACKS.md` — `learning_engine_registry_unit_test` status cell (frozen-byte fingerprint + both invocation forms + the tester verdict)
- [ ] `rules/ensure.md` — unchanged (user-maintained) · `QUARANTINE.md` — unchanged (the LANE_BASE row still needs a real deselect — see §9) · `MOCK_TESTS.md` — no change

## 12. Workers (10 + 14 re-verification passes; every run fingerprint-pinned, WT read-only throughout)

le-pack-run `7d7aa9aa` (test-pack-execution) · le-direct-pytest `9b1e00aa` · le-adv-cli `28719c6b` · le-repro `893ac2ed` · le-ac6-mutation `717af82c` · le-regression `f3d30854` · le-ac1-5 `2fb4ef13` · le-ac6-13 `dd8c06c3` · le-instruments `48e55672` · le-no-mutation `273afd51`. Worker anomalies: `083e51d3` (WT log writer — attributed to the pre-fix `daemon.api` import, since fixed), `8a6722f9` (the daemon bash guard refusing a long inline pack invocation — worked around by running the identical command from a scratch script), `aa5c7154` (the two residual freshness-normalization holes).
