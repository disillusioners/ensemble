# ENSEMBLE-49 — staged verification of the Close-After-Merge prompt change

Date: 2026-12-04 (local, UTC+7) / 2026-12-03 UTC · Tester: tester · Commission: staged-change verification of
`feature/worktree-close-after-merge` (commits `03111ecfa` + `ba64d3da6` on top of `origin/latest` `0f63e145d`),
worktree `/home/nea/ensemble-src-wt-worktree-close-after-merge`.
Scope: STEP 1 seal · STEP 2 scoped pin surface · STEP 3 mechanical ACs · STEP 4 Close Gate dry-run · STEP 5 fenced env · STEP 6 verdict.

> This file is UNTRACKED evidence left in the lane worktree. The commit lane may include it pathspec-limited
> (the G2 quiescence clause names `.agents/tester/RESULTS/*` as repo-bound evidence) or the leader may relocate it.
> No tracked file was modified by this verification.

## Verdict summary

| Step | Verdict | Headline evidence |
|---|---|---|
| STEP 1 SEAL | **PASS** | `sha256sum -c agents/.prompt-artifacts.sha256` → 217/217 OK, 0 FAILED, tail `agents/worker/workflow.md: OK`; house generator `generate_prompt_artifact_baseline.py --check --tree .` → `PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256` (rc=0) |
| STEP 2 GATES | **PASS — no new red** | 9 gate surfaces; 5 green, 4 red-but-PRE-EXISTING with NEW=0 proven against base |
| STEP 3 MECHANICAL ACs | **PASS** | AC1 exact 15-path set (+295/−33) · AC4 16 `--force`/`-D` hits, 0 permissive · AC5 two copies 2321 B, sha `02386b9f…`, diff rc=0, identical to the spec's fenced block |
| STEP 4 CLOSE GATE DRY-RUN | **PASS (9/9 expectations)** | every protected class refuses; 1 genuine close candidate; `-d` trap proven read-only |
| STEP 5 FENCED ENV | **PASS (with a nuance)** | `.env` fence present (`ensemble_dev` / `8079`, mode 600); ambient `POSTGRES_*` unset by name; no env dump, no secret in any transcript |
| STEP 6 VERDICT | **PASS on evidence — 3 substantive prompt-text defects to fix before promote** | see Defects |

## Step 2 — gate surface (HEAD vs base)

| Gate | HEAD | Base | Verdict |
|---|---|---|---|
| `tests/unit/test_sonic_push_doctrine_pins.py` (registered row 5895) | `41 passed` rc=0 | `41 passed` rc=0 | **PASS** |
| `test/packs/sonic_agent_defs_unit_test.sh` (A8) | `RESULT: FAIL (static)` — `PASS A8`, `FAIL A3`, `FAIL A9`, `SELF-TEST: PASS`, Layer B green | identical leg set | pre-existing, NEW=0 |
| `tests/unit/tools/test_prompt_section_reference_integrity.py` | `17 failed, 1918 passed` | `17 failed, 1918 passed` — identical node ids **and** identical assertion messages | pre-existing, NEW=0 |
| `tests/unit/test_anomaly_report_duty_prompts.py` | `1 failed, 18 passed` | identical node + identical 4-row stale set | pre-existing, NEW=0 |
| `tests/unit/agents/test_aegis_security_family.py` | `556 passed` | — (green ⇒ base leg skipped) | **PASS** |
| `tests/unit/test_frontend_lane_agents_fence.py` | `1 failed, 11 passed` | base range already red (12 `agents/` offenders); green at `2ce62cb6` | pre-existing, NEW=0 |
| `tests/unit/tools/test_attestation_prompt_contract.py` | `52 passed` | — | **PASS** |
| prompt-artifact baseline surface (3 legs) | `19 passed` + `20 passed` + `36 passed` | — | **PASS** |
| `tests/test_chart_image_delivery_e2e.py` seal node | `1 failed, 27 deselected` | identical 4-row stale set | pre-existing, NEW=0 |

Pre-existence proofs that mattered: A3 — checker, pack and `agents/sonic-leader/meta.json` byte-identical base↔HEAD,
`room` allow entry present at base. A9 — residual 46 at base → 51 at HEAD, the +5 being exactly the declared files.
Fence leg 2 — base range 12 offenders at `origin/latest`; 8 later unrelated merges reddened it after the fence's own
recorded-green tip `2ce62cb6`. Chart seal — the 35-row `SEALED_SHA_BASELINES` table is untouched by this branch;
`agents/leader/rule.md` was already stale at base.

## Step 4 — Close Gate dry-run (read-only, 106-tree inventory)

| tree | G1 | G2 | G3 | G4 | verdict |
|---|---|---|---|---|---|
| `…-wt-stage-v0.32.15` | 0 | 0 | (e) stage-* | 0 | REFUSE G3 |
| `…-wt-v3154-base` | 0 | 0 | (b) `-base` | 0 | REFUSE G3 |
| `…-wt-scripts-pin` | 0 | 0 | (c) scripts-pin | 0 | REFUSE G3 |
| `…-wt-tool-usage-digest` | 0 | 120 (62 `D`, 58 `M`) | (d) holds `latest` | 0 | REFUSE G2+G3 |
| `…-wt-pa-remedy-msg` | 0 | 0 | — | 0 | **CLOSE-CANDIDATE** |
| `…-wt-ari-managing-empyrea` | 0 | 1 (`??` evidence) | — | 0 | REFUSE G2 (passes after quiescence) |
| `…-wt-ifg-guard` | 1 | 0 | — | 0 | REFUSE G1 |
| `…-wt-rc-tg` | 1 | 0 | — | 0 | REFUSE G1 (tip in 0 refs) |
| `…-wt-ari-stop-int` | 0 | 5 (2 `D`, 2 `M`, 1 `??`) | — | 0 | REFUSE G2 |

`-d` trap (read-only, nothing deleted): `feature/ari-room-working-tags` — `HEAD..B = 2025` (no-upstream `-d` judges the
stale detached HEAD ⇒ refuses) and `origin/latest..B = 0` (upstream-judged `-d` succeeds); `branch.B.merge` unset.

## Defects (graded; none fixed here)

1. 🟠 `agents/giter/workflow.md:184`, `agents/leader/workflow.md:668` (and the pre-existing `giter/workflow.md:97`) still say
   `git branch -d … from a checkout on latest` — the exact form Amendment A replaced. Fix: mirror the set-upstream form, re-seal.
2. 🟠 Gate text: `<branch-tip>` / `<branch>` are unbound for detached worktrees (5 of 9 real trees are detached). Fix: G1
   "`<branch-tip>` = `rev-parse HEAD` for a detached tree"; VERBS "skip both branch verbs, receipt `branch=DETACHED`".
3. 🟠 G4: `/proc/*/exe` cannot see `.venv/bin/*` interpreters under uv's symlink layout; the literal `grep "^<tree>"` is
   prefix-unsafe (siblings `wt-ifg-guard-r2`, `wt-tool-usage-digest-base` exist). Fix: anchored cwd leg + cmdline leg, anchored grep.
4. 🟠 `agents/giter/rule.md:11,56,120` still instruct `git clean` while the new G2 says never. Fix: scope to "outside the Close Gate".
5. 🟠 `agents/leader/workflow.md:63` primary flow omits the Close Gate/receipt that :64 makes a DONE condition.
6. 🟢 `agents/giter/rule.md:115` lost the backticks every sibling table row keeps.
7. 🟢 Pre-existing permissive `-D`/`--force` entries: `giter/tools_note.md:73`, `giter/workflow.md:204-205` (outside the diff ⇒ AC4 legitimately passes).
8. 🟢 G1's "(explicit refspec)" label is imprecise; the command works.
9. 🟢 `lifecycle-spec.md` §10/§7 AC6 still describe the lane as uncommitted (now `ba64d3da6`); §6 gate-7 path attribution stale.
10. 🟡 Disclosed: DoD-token divergence `sonic-leader/rule.md:19` vs `workflow.md:65` — carried to the Emperor (spec §9).
11. 🟢 `tests/upgrade_test_lib.sh:42-48` — `assert_contains` success branch drops the label.

Out-of-branch debts tracked separately: A3 `room` re-pin; A9 `AGENTS_FENCE_BASE` advance; 4-row `SEALED_SHA_BASELINES`
re-pin; the frontend-fence fixed-base rule (anomaly `e4c2e811`); bare-md/odd-fence debt (15+2 nodes) in `charter/*` and
13 other prompt files; two worktrees holding `refs/heads/latest` (anomaly `9b95f950`).

## Scope decision

ensure.md **Gate Tier 0** applies ("Docs-only / `.agents/` / test-only diffs. Changed-pack PASS covers the gate"): the change
touches 12 prompt files + the seal + 2 planning docs and **zero** `daemon/` or `tests/` code (proved
`git diff --quiet origin/latest HEAD -- daemon/ tests/` ⇒ rc=0). The Core `concurrency_atomic_unit_test` and the `dev.sh`
static grep were therefore NOT run (out of blast radius). The scoped pin surface for the 12 touched files WAS run, plus the
A8 baseline pack and the seal tripwire. Full suite not warranted.

## Fenced env

`.env` (mode 600) carries `POSTGRES_DB=ensemble_dev`, `DAEMON_PORT=8079`, `ENSEMBLE_SELF_ENV=dev`; `POSTGRES_PASSWORD` present
(count only). pytest does **not** auto-load `.env` (no pydantic dotenv source; only `launcher.sh load_env_file` does), so the
scrubbed fence resolves `db=ensemble` (config default) / `port=8079`; with the launcher-equivalent env, `db=ensemble_dev`.
Ambient `POSTGRES_*`/`PG*`/`DATABASE_URL` unset by name. Nothing resolved to `ensemble_prod`; all packs are file-reading.

## Residual artifacts

`/tmp/ens49-base-snap.NEf04M` (414 MB base snapshot, retained for peer workers — safe to delete) and a stray
`/tmp/nothing-was-written-this-is-a-fd-trap` file (outside every tree; left in place by the dry-run worker).
