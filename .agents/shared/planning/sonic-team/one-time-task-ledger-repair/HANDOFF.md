# HANDOFF — one-time-task-ledger-repair (sonic-team, FROZEN [sonic-handoff-v2])

**Commission:** repair-or-retire the ONE-TIME-TASK LEDGER mechanism (ITEM 1) and fix the
evidence-template defect (ITEM 2). **Branch (a) RESTORE taken** — the mechanism was built and
merged (v0.32.33/v0.32.34); the defect was DELIVERY, not abandonment.

## Provenance

| Fact | Value |
|---|---|
| Integration base (`origin/latest` at lane open) | `db0c61521dd5e889d5449f7710cd5fb3ff1adc0a` (v0.32.39) |
| `origin/latest` at push time | **MOVED** to `310ec5ec6` (v0.32.40, memoir-fix3-total-bound) — merged in, gates re-run |
| **Integration / release tip** | `c90c93ab606c6abf72cfe16d7e1dce723602eeb5` |
| **Release tag** | **v0.32.41** (annotated `2ede065daf3dc26671037bf597b0507a68c843a4` -> peeled `c90c93ab6`) |
| Release slot | v0.32.40 was **taken on origin** by another lane while this lane was open; re-derived to **v0.32.41** — never re-cut an existing tag |
| Module tips | ini-check `b7b2cf8a9` · journald-task `51b4bf391` · receipt `ab0fa4101` · df-summary `c39b05532` · delivery `2fec73a8f` · payload-gate `14b7d1cbe` |
| Merge commits | `a0fd6b58c` (ini) · `2e873686a` (journald) · `3214d3d32` (receipt) · `176151b63` (df) · `f381e378c` (delivery) · `33c4bf9d6` (payload-gate) · `6f120a52f` (seam fix) · `1af2c9386` (origin/latest) · `c90c93ab6` (release) |
| Plan-open explore | **TIMED OUT at 300 s, twice**; `pok_query` refused (`pok_default_project`). No stored experience was consumed; the briefs carried source-derived findings. |
| Stage | `ENSEMBLE_UPGRADE_LIVE=1 ENSEMBLE_ROLLBACK_SAFE=1 VERSION=v0.32.41 bash scripts/upgrade/stage.sh live --skip-build <stage-tree>/dist/ensemble-prod` -> **STAGE_RC=0** |

## Files touched across modules

Union of every module's file list (per-module grouping preserved). **27 files** in the release delta.

- **M1 — otl-ini-check** (`b7b2cf8a9`): `daemon/services/maintenance_task_catalog.py` ·
  `daemon/services/maintenance_task_verifiers.py` ·
  `tests/unit/services/test_maintenance_task_catalog.py` ·
  `tests/unit/services/test_maintenance_task_verifiers.py`
- **M2 — otl-journald-task** (`51b4bf391`): `agents/maintenancer/one-time-tasks.yaml` ·
  `docs/runbooks/maintenance-task-ledger.md`
- **M3 — otl-delivery** (`2fec73a8f`): `scripts/upgrade/executor_family.sh` ·
  `daemon/tools/upgrade_journal.py` · `agents/maintenancer/skills-template/one-time-task-ledger.md` ·
  `agents/maintenancer/skill-set.yaml` · `tests/unit/test_maintenance_task_ledger_skill_pin.py` ·
  `tests/unit/test_disk_executor_family_declaration.py` · `tests/unit/test_one_time_tasks_cli_runnable.py` (NEW) ·
  `test/packs/maintenance_task_ledger_unit_test.sh`
- **M4 — otl-receipt** (`ab0fa4101`): `agents/maintenancer/evidence-receipt-template.md` (NEW) ·
  `scripts/maintenance/evidence_receipt_lint.py` (NEW) · `tests/unit/test_evidence_receipt_lint.py` (NEW)
- **M5 — otl-df-summary** (`c39b05532`): `scripts/maintenance/evidence_df_summary.py` (NEW) ·
  `tests/unit/test_evidence_df_summary.py` (NEW)
- **M6 — otl-payload-gate** (`14b7d1cbe`): `scripts/upgrade/executor_family.sh` ·
  `scripts/upgrade/stage.sh` · `tests/test_executor_family_payload.sh`
- **release choreography**: `pyproject.toml` · `daemon/__init__.py` · `tests/test_api.py` · `uv.lock` ·
  `scripts/upgrade/lib.sh` · `daemon/tools/upgrade_tools.py`

## What changed

**ITEM 1 — the ledger's delivery gap is closed (branch a, RESTORE).**

1. **The defect, measured.** `scripts/maintenance/one_time_tasks.py` existed in the repo but was
   NEVER added to the shipped set, so it was absent from every staged payload
   (`<install>/current/scripts/maintenance/` had no such file). The house's own pin
   `tests/unit/test_disk_executor_family_declaration.py::test_every_maintenance_file_declared`
   was **RED at `db0c61521`**: `undeclared maintenance files: ['scripts/maintenance/one_time_tasks.py']`.
   The executor-family census suite was **121 passed / 1 failed** on the same assertion.
2. **Declared in BOTH places** (`scripts/upgrade/executor_family.sh:121-123` and the byte-for-byte
   mirror `daemon/tools/upgrade_journal.py:5297-5299`), non-exec, after `promote_outcome.py`.
   The census is **130 passed / 0 failed — ALL PASS**.
3. **A real `ini` check kind** (loader `maintenance_task_catalog.py:109` `_CHECK_KINDS`,
   `:125` `_INI_CHECK_FIELDS`, `:398` `_collect_ini_issues`, `:605` the id value-guard;
   verifier `maintenance_task_verifiers.py:406` `_parse_ini`, `:565` the `ini` branch). A commented
   `#SystemMaxUse=` is NOT an assignment — the trap is test-pinned.
4. **The journald cap is a REAL task** — `agents/maintenancer/one-time-tasks.yaml:52` id
   `journald-vacuum-keep-1GiB`, `type: check-config`, ONE `ini` check (`:62`) on
   `/etc/systemd/journald.conf` §`Journal` `SystemMaxUse` expected `"1G"`, **no `apply` block**.
5. **The skill is v1.1.0** (`one-time-task-ledger.md:2`, `skill-set.yaml:69`) and documents
   **ONE place** (`cd "$REPO_CHECKOUT"` — a source checkout, `:48-54`), **ONE interpreter**
   (`.venv/bin/python`), and **ONE catalog path** (`agents/maintenancer/one-time-tasks.yaml`, `:64`),
   and states the installed-tree truth plainly (`:66`): the runner ships there, but the `daemon.*`
   package it imports is frozen into `ensemble-prod`, so it refuses with a typed
   `LedgerDependencyError`. **The documented command ACTUALLY RUNS** — pinned by
   `tests/unit/test_one_time_tasks_cli_runnable.py` (`catalog` + `plan` against a scratch SQLite).
6. **The task-id charset** was relaxed to `^[a-z0-9][A-Za-z0-9-]{2,63}$` (`:113`) so the
   commission's exact id (upper-case `GiB`) loads, **compensated by a narrowed guard** (`:120`,
   `:605`): an id composed only of the OLD charset `[a-z0-9-]` keeps its value-scan exemption
   (no id-space narrowing — a >=32 char kebab id still loads); an id carrying upper-case IS
   value-scanned in full and refused without echoing the value.
7. **PREVENTION — the census is wired into the payload builder.**
   `executor_family_verify_working_tree_census <root>` (`executor_family.sh:441`) is a tree->list
   anti-drift census: `scripts/maintenance/` **STRICT** (no allow-list), `scripts/upgrade/`
   declared-or-two-explicit-NON_SHIPPED-siblings, **non-vacuous** (an absent census directory is
   itself a refusal), every offending path printed. `stage.sh:731` runs it **immediately before
   `executor_family_install`** and on red does `_warn` + `rm -rf "$STAGE_TMP"` + `exit 1`.
   The tree censused is explicitly `$REPO_ROOT` (the tree being staged). The suite's tree-under-test
   is now explicit (`EXECUTOR_FAMILY_PAYLOAD_ROOT`) and its vacuity is closed (an absent
   `scripts/maintenance/` **FAILS**, not skips). **Why the payload builder:** the list is a per-FILE
   enumeration, so an undeclared file simply never ships — censusing at assembly turns that silent
   omission into a BUILD failure.

**ITEM 2 — the evidence-template defect is fixed.**

8. **The versioned template** `agents/maintenancer/evidence-receipt-template.md` (NEW, 70 lines):
   the canonical leg shape, a how-to-use preface, one READ-ONLY + two MUTATING legs filled in.
   Every MUTATING leg carries, in order, `command:` + captured stdout/stderr + an exit line.
9. **The lint** `scripts/maintenance/evidence_receipt_lint.py` (NEW, 378 lines, stdlib only):
   splits on the leg-header regex; per MUTATING leg requires `^command: \S`, >=1 captured-output
   line, and an exit line; exit 0/1/2; **every violation printed against its leg name**; an empty
   receipt is a violation. Two documented tightenings: the exit line does not count as captured
   output, and a header-shaped near-miss is reported rather than silently merging two legs.
10. **FAILING-BEFORE, against the real receipt** the commission cites
    (`.../journald-cap-20261208T035155Z/journald-cap-evidence.txt`) -> **exit 1, 5 violations**:
    `[MUTATING LEG A: backup] missing the 'command:' line` ·
    `[MUTATING LEG C: restart systemd-journald] missing the 'command:' line` + `no captured output` ·
    `[MUTATING LEG D: verify] missing the 'command:' line` ·
    `[READ-ONLY LEG 5: df BEFORE] missing the exit line`.
    **PASSING-AFTER:** the shipped template -> `OK — 3 leg(s), 0 violation(s)`.
11. **The summary is now MECHANICAL** — `scripts/maintenance/evidence_df_summary.py` (NEW, 186
    lines) parses the raw evidence's `df` BEFORE/AFTER blocks and EMITS the summary (first line a
    `SUMMARY` marker so an appended summary can never mask a leg that captured nothing). On the
    real receipt: `used_delta_bytes=3139387392` · `available_delta_bytes=3139387392` ·
    `deltas_agree=true` · `before_used_ratio=0.978871`. **Answer to "can it be mechanical": YES**
    — the numbers are computed from the raw file, never retyped, and the script refuses (exit 2)
    rather than emit partial numbers.

**THE TWO TRANSPORTS (with receipt).** The executor-family list governs **`scripts/` +
`daemon/plugin_subsystem/` only**. The `agents/` tree is a WHOLESALE COPY (`stage.sh:639`; also
`frontend/` :641, `plugins/` :649, `docs/guidelines` :660). Measured: the installed release's
`agents/` tree vs `origin/latest`'s — **446 files each, `diff -r` clean (rc=0)**. So a skill
template CANNOT be omitted by a list on this path; the omission class does not extend to
skills/agent artifacts. This stage's walk counted **447** `agents/` files — the new
`evidence-receipt-template.md` rode in automatically. The list was **NOT** extended into `agents/`.

**THE SEED (local/test DB ONLY — fence honoured).** Target DB: **`/tmp/otl-seed-one-time-task-ledger-repair.sqlite`**
(a scratch SQLite file; never `ensemble_prod`). Exact command, run from the merged tree:

```
/home/nea/ensemble-src/.venv/bin/python scripts/maintenance/one_time_tasks.py seed \
    --db-url "sqlite:////tmp/otl-seed-one-time-task-ledger-repair.sqlite" \
    --allow-db /tmp/otl-seed-one-time-task-ledger-repair.sqlite
```

(the sqlite fence names the DB by its **absolute file path**, so `--allow-db` names that path).
`RC=0`. The rows:

- `journald-vacuum-keep-1GiB` | window `2026-12` | `check-config` | **`done`** | attempts 0 |
  `completed_at 2026-12-08T10:09:09.341867+00:00` | last_error empty |
  evidence `{"checks":[{"kind":"ini","target":"/etc/systemd/journald.conf","ok":true,"observed":"1G","source":"/etc/systemd/journald.conf","error":null}]}`
- `agent-browser-idle-timeout-2h` | window `once` | `run-once` | `unverified` | attempts 0 |
  `completed_at` NULL | last_error the measured gap (config.json absent; `daemon-env unresolvable: 4 candidates`)

`plan` against that seeded ledger then **SKIPs** the journald task
(`checked-recently: age=0.00 days`, window `2026-12`) and SELECTs the never-verified run-once —
the monthly-window logic proven end to end.

## What is UNTESTED

- **The Postgres-side seed.** The seed ran on local SQLite only. The Postgres path (the real
  ledger) was not exercised by this commission; the prior round proved `create_all` on a scratch
  Postgres DB, not this seed.
- **`stage.sh` end-to-end with a fresh binary build** — the binary was built once by the stage
  (`--skip-build` reused that provenance-stamped artifact on the re-runs), so a single-run
  build-then-assemble was not observed end to end.
- **The promote.** None was run; the flip belongs to the user. `current` still points at v0.32.38.
- **The `ini` kind's engine-side integration** beyond the merged-tree suites: the engine does not
  know the `ini` kind (masking is verifier-side only).
- **A live receipt re-authored under the new template.** The lint was run against the REAL receipt
  (it fails, correctly); no corrected receipt was produced in this commission. The template is the
  shape going forward.
- **The full pytest tree.** Only the 11 commission files + `tests/test_api.py::test_health_check` +
  the acceptance pack + the executor-family census suite were run (266 + 130 + pack PASS).
- **The two new evidence scripts in the installed tree** — they are declared and now ship, but no
  installed-tree invocation was exercised (the installed tree cannot import `daemon.*` either).

## Known risks

- **Pre-existing red, NOT this lane's:** `tests/unit/services/test_service_tool_manager.py::test_stop_pid_already_dead_returns_pid_dead`
  fails with `KeyError` at `:603` (1 failed / 26 passed in that file). Verified untouched:
  `git diff --stat origin/latest..HEAD -- tests/unit/services/test_service_tool_manager.py` is
  empty. Anomaly reported (`report_id=1ab5ff19-...`).
- **The installed tree cannot run the DB commands.** `daemon.*` is frozen into `ensemble-prod`
  (only `daemon/plugin_subsystem` ships as source) and the system `python3` has no
  `sqlmodel`/`sqlalchemy`. The skill says so; the ACTUALLY-RUNS pin runs from a source checkout.
- **The id guard's residual:** an id composed only of `[a-z0-9-]` remains value-scan-exempt (the
  pre-existing house rule), so a purely lower-case credential-shaped id would load. The catalog is
  human-authored and reviewed; the ids the relaxation actually widened ARE scanned.
- **The lint is stricter than the commission asked:** it also requires an exit line on READ-ONLY
  legs and captured output on them — the real journald receipt is red on a read-only leg too.
- **`check_task` hardcodes `window_key="once"`** (`maintenance_task_engine.py:725`) for a
  `check-config` task. Informational only — `check` records nothing.
- **The `SUMMARY` marker convention:** a receipt that appends a summary WITHOUT a marker has it
  counted as the last leg's tail. The template documents this; `evidence_df_summary.py` emits the marker.
- **Inline/trailing comments are NOT stripped by the `ini` parser** (systemd-style, per the brief).
- **Merge-window reds (transient, closed):** with M4/M5 merged before M3,
  `test_every_maintenance_file_declared` was red until M3 declared their scripts; with M3 first the
  shell census would have been red on declared-but-absent members. The final tree is green on both.
- **`stage.sh` needs `ENSEMBLE_UPGRADE_LIVE=1`** (exit 78 otherwise) and an explicit
  `ENSEMBLE_ROLLBACK_SAFE`; `=1` was chosen on measured evidence — the migration delta
  `v0.32.40..v0.32.41` is **empty**, so v0.32.41 introduces no schema drift.

## How to verify

On the merged tree (`c90c93ab6`), with the house interpreter:

```
cd /home/nea/ensemble-src-wt-one-time-task-ledger-repair
# 1. the commission's unit suites + the ACTUALLY-RUNS pin  -> 266 passed
env -u POSTGRES_HOST -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u PORT -u DATABASE_URL \
  ENSEMBLE_SELF_ENV=dev /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/test_maintenance_task_catalog.py tests/unit/services/test_maintenance_task_engine.py \
  tests/unit/services/test_maintenance_task_verifiers.py tests/unit/repositories/test_maintenance_task_ledger_repository.py \
  tests/unit/test_maintenance_task_ledger_cli.py tests/unit/test_maintenance_task_ledger_skill_pin.py \
  tests/unit/test_maintenancer_skill_versions_consistent.py tests/unit/test_one_time_tasks_cli_runnable.py \
  tests/unit/test_disk_executor_family_declaration.py tests/unit/test_evidence_receipt_lint.py \
  tests/unit/test_evidence_df_summary.py tests/test_api.py::test_health_check \
  -q --override-ini="addopts=" -p no:cacheprovider
# 2. the executor-family census + the build gate -> 130 passed, 0 failed, ALL PASS
bash tests/test_executor_family_payload.sh
# 3. the registered acceptance pack -> RESULT: PASS
timeout 420 bash test/packs/maintenance_task_ledger_unit_test.sh
# 4. the catalog loads BOTH tasks
/home/nea/ensemble-src/.venv/bin/python scripts/maintenance/one_time_tasks.py catalog
# 5. the documented command runs from the documented place (a source checkout + the house venv)
/home/nea/ensemble-src/.venv/bin/python scripts/maintenance/one_time_tasks.py plan \
    --db-url "sqlite:////tmp/verify.sqlite" --allow-db /tmp/verify.sqlite
# 6. ITEM 2: the template passes, the real receipt fails
/home/nea/ensemble-src/.venv/bin/python scripts/maintenance/evidence_receipt_lint.py \
    agents/maintenancer/evidence-receipt-template.md                      # -> OK, 0 violations
/home/nea/ensemble-src/.venv/bin/python scripts/maintenance/evidence_receipt_lint.py \
    /home/nea/ensemble-src/.agents/maintenancer/RESULTS/evidence/journald-cap-20261208T035155Z/journald-cap-evidence.txt  # -> exit 1, 5 violations
# 7. the mechanical derivation (the numbers must come from the script, never a hand)
/home/nea/ensemble-src/.venv/bin/python scripts/maintenance/evidence_df_summary.py \
    /home/nea/ensemble-src/.agents/maintenancer/RESULTS/evidence/journald-cap-20261208T035155Z/journald-cap-evidence.txt
# 8. the stamp/floor pair + coverage
bash scripts/upgrade/executor_family.sh --stamp-coverage . 6f120a52f49319a7dae85a5ccd212c42a024e7a9  # -> empty, rc 0
```

## Bash-raises used

none — every command ran under the 600 s default; the stage, the FE build and the long suites ran
under `proc` (background), never as a blocking bash call.

## Complexity self-assessment

**medium** — the §2.5 verdict. Six disjoint modules, one coder turn each; no cross-module file
overlap; the one architectural decision (where the CLI can physically run) was settled by hard
evidence (no `daemon` package and no `sqlmodel` in the installed tree) and pinned by a test. No
handover was raised and no override was consumed. The two re-briefs (M1's id guard, M1's
shipped-catalog seam) were integration corrections inside the wave, not complexity escalations.

## Release receipts

- **Push:** `git push origin feature/one-time-task-ledger-repair:latest` -> `310ec5ec6..c90c93ab6` (rc 0).
- **Tag:** `git push origin refs/tags/v0.32.41` -> `[new tag]`; `git ls-remote --tags origin` shows
  the annotated object `2ede065daf3dc26671037bf597b0507a68c843a4` AND the peeled
  `c90c93ab606c6abf72cfe16d7e1dce723602eeb5` — both refs present (a local-only tag is not a release).
- **Stage:** `STAGE_RC=0` — `staged release v0.32.41 at /home/nea/agents-ensemble/releases/v0.32.41
  (rollback_safe=true source=explicit=true known_schema_gen=20261206_013000_create_maintenance_task_ledger.sql
  contains_contract_phase=true) — NO flip performed (promote.sh owns current)`.
  - `floor validated: PIPELINE_SCRIPTS_FLOOR_COMMIT=6f120a52f… is an ancestor of the built tree (T6.15)`
  - `stamp validated: PIPELINE_SCRIPTS_REV=6f120a52f… == the floor (W-2/T6.4/D6-8)`
  - `stamp coverage validated: … contains every shipped executor-family path`
  - `scripts pin advanced: T_old=310ec5ec6 T_new=c90c93ab606c`
  - `prompt-artifact baseline clean for v0.32.41 (217 versioned artifact(s) match)`
- **Sidecar 1 — `dist/ensemble-prod.build-provenance.json`:** git_head `c90c93ab606c6abf72cfe16d7e1dce723602eeb5`,
  git_dirty **false**, build_at `2026-12-08T12:54:51Z`, build_tool `pyinstaller:ensemble.spec`,
  artifact_sha256 `16c26336350cd6536c26a330625c2f50665c897ee3be06d30e61724d2cc6a126`.
- **Sidecar 2 — `frontend/dist/frontend/browser/index.html.build-provenance.json`:** git_head
  `c90c93ab606c6abf72cfe16d7e1dce723602eeb5`, git_dirty **false**, build_at `2026-12-08T12:57:44Z`,
  build_tool `npm run build:frontend`, artifact_sha256
  `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7`.
- **Manifest:** version `v0.32.41`, rollback_safe `True` (source `explicit`),
  agents_tree_sha256 `303a8620a2e7bf4bccc05370c526edd92a2b68bdbdf40ea34dc5434e54d5d841`,
  frontend_tree_sha256 `f991ce6ec940153403f5e08b799808765fab30f570a1f043848c3d0c430a4f60`,
  scripts_tree_sha256 `ff0d3fab87f539b59b5f2b29f6406868231bd23a1c7ed85b3b2e1ac19f9555fc`.
