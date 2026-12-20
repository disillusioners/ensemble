# HANDOFF — stage-tree-retire-s6-attestation (sonic commission, standard path)

HANDOFF_PATH = .agents/shared/planning/sonic-team/stage-tree-retire-s6-attestation/HANDOFF.md
Integration branch: `feature/stage-tree-retire-s6-attestation` (task worktree `/home/nea/ensemble-src-wt-stage-tree-retire-s6`)
Lane base `origin/latest` at plan-open = `7a8fb6660a4d4225e58156ac6a1c473618cd62a8`; `origin/latest` MOVED mid-lane to `a8c911db1d2335c85ecca903d811bbe3c21ca393` (the nonce-ttl-8h lane landed v0.32.113) and was merged into the integration branch as `113727a8b` — zero overlap with this lane's files.
Content tip (before this HANDOFF commit) = `66fbf52a01da9ebf19159eabfbca9ee9c72d62ed`; this HANDOFF commit lands on top of it; tag `v0.32.114` is cut at the HANDOFF-inclusive tip (= `origin/latest` after the push).
Release mode: STAGE ONLY — no promote, no restart, no live act. The maintenancer owns retire runs; this commission ran NO retire run and NO `--apply` against any host tree.
Self-test on the content tip `66fbf52a0`: pytest `tests/unit/test_retire_stage_trees.py` + `tests/unit/test_stage_tree_lifecycle_docs.py` → **139 passed in 130.77s** (baseline at lane base: 125 passed); `tests/test_api.py -k test_health_check` → **1 passed, 46 deselected** (the 0.32.114 version pin); `test/packs/disk_auto_mgmt_seam_probes.sh` → **9 passed, 0 failed** (baseline at lane base: 7/9 — N2+N6 red, see Known risks); `sha256sum -c agents/.prompt-artifacts.sha256` → 217 OK / 0 failed; `git diff --stat v0.32.113..HEAD -- daemon/migrations/versions/` → empty (ZERO migrations).

## Files touched across modules

**M1 `s6-attestation`** — branch `sonic/s6-attestation-capture` @ `73180251cb9787480c32e173fce42a8553e96583` (coder instance `d99d53bb-5a60-4406-9f5e-827bb32386f3`; merged `--no-ff` as `1fdafe2c7`)
- `scripts/maintenance/retire_stage_trees.sh` (+237/−4)
- `tests/unit/test_retire_stage_trees.py` (+424/−1) — 7 new tests + the `_PATH_FLAGS` addition
- `docs/runbooks/stage-tree-lifecycle.md` (+46) — the S6 ADDENDUM (2026-12-21) + the dated §4 pointer
- `tests/unit/test_stage_tree_lifecycle_docs.py` (+111) — 7 new pins
- `docs/runbooks/disk-stage-tree-retire.md` (+20) — `[--evidence-dir PATH]` Usage + dated NOTE
- `test/packs/disk_auto_mgmt_seam_probes.sh` (1 fixture line, see Known risks)

**M2 `s6-bump`** — branch `sonic/s6-bump-v0.32.114` @ `b45d92f2f` (same coder instance, revived; merged `--no-ff` as `66fbf52a0`)
- `CHANGELOG.md` (+10) — the v0.32.114 entry
- `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` — 0.32.113 → 0.32.114 via `scripts/bump_version.py patch` (the 5-file bump-commit convention)

**Integration layer (this run)**
- `113727a8b` merge(origin/latest) — the moved base (24 files from the nonce-ttl lane; none of this lane's)
- this `HANDOFF.md`

## What changed

The stage-tree Close Gate S6 lost the sidecar attestation for a superseded release (anomaly 08a7b310): retention evicts `releases/<ver>` INSIDE the promote window — r4: the v0.32.112 promote committed 17:43:55Z and `releases/v0.32.109` was retention-evicted 17:44:12Z — so the just-superseded release's S6 "receipt first" source is ALREADY GONE when the post-promote close runs, the close proceeds on the sidecars-only leg, and the retire executor removed the tree WITHOUT copying the sidecar facts; `artifact_sha256` / `build_at` / `build_tool` / `git_head` became unrecoverable (r3: 4 trees; r4: 1 tree).

`scripts/maintenance/retire_stage_trees.sh` now CAPTURES the attestation BEFORE `git worktree remove` for every RETIRE tree whose receipt is ABSENT under S6's own predicate (missing file / unreadable / no `stage_provenance` block — read as absent unless the block is a NON-EMPTY object; the conservative direction: capture rather than skip). The capture sits in the `--apply` loop immediately AFTER the per-removal occupancy gate clears and BEFORE the removal subprocess. Per tree it writes `<evidence-dir>/<tree-basename>/s6-attestation.json` (schema `s6-attestation-v1`, atomic `.tmp` + rename) carrying the tree path + realpath, tag, full head + short head, the receipt {status, reason, path}, `build_identity=UNPROVEN` / `attribution=S2b` (the S2b classification is UNCHANGED — it just becomes evidenced), per sidecar {status captured|absent|unreadable, source, copy, sha256 of the sidecar FILE bytes, fields VERBATIM, key_set}, evidence_dir, attestation_path, captured_at, and the executor script's own path + sha256 — plus BOTH sidecar copies at their tree-relative paths (`dist/ensemble-prod.build-provenance.json`, `frontend/dist/frontend/browser/index.html.build-provenance.json` — the FE one FIVE levels deep). A MISSING sidecar is recorded `absent` and never blocks the removal; an UNREADABLE one is recorded `unreadable`.

Evidence dir: `--evidence-dir PATH` flag, env fallback `ENSEMBLE_RETIRE_EVIDENCE_DIR`; in `--apply` the default is DERIVED: `<install_root>/data/evidence/stage-tree-retire-<YYYYMMDD>/` (UTC date — beside the host convention `/home/nea/agents-ensemble/data/evidence/stage-tree-retire-<date>-r<N>/`; pass the flag for the `-r<N>` form). A receipt-absent RETIRE tree whose attestation cannot be WRITTEN in `--apply` is a named fail-closed refusal: `REFUSE(now-attestation-unwritable) <path> reason=<space-free>` on stderr, rc=4, remove NOTHING for that tree. A receipt-PRESENT tree is untouched (no capture, no output — unchanged behaviour).

Dry run: a PREVIEW record (apply=false) + an `s6-attestation-preview:` stderr line is written ONLY when the evidence dir is given EXPLICITLY (flag or env); with no explicit dir a dry run writes NOTHING (the real-inventory canary is a real dry-run and must stay read-only). Stdout is byte-identical with vs without the flag (pinned).

Output contracts deliberately UNCHANGED: zero new stdout prints in the embedded python (the 7-print AST pin stays green AS-IS), zero new top-level `--json` keys (the 15-key pin stays green AS-IS); every new line (`s6-attestation:`, `s6-attestation-preview:`, `s6-attestation-preview-failed:`, `REFUSE(now-attestation-unwritable)`) is stderr-only. `--help` prints `sed -n '1,359p'` (was `'1,325p'`) because the header gained the 34-line "S6 PRE-APPLY ATTESTATION CAPTURE (2026-12-21, anomaly 08a7b310)" block; the help still ENDS at the same line (`#   successor    (a later release proven promoted)`) and now names `--evidence-dir`.

Runbooks: `docs/runbooks/stage-tree-lifecycle.md` carries `### S6 ADDENDUM (2026-12-21) — RETENTION EVICTS THE RECEIPT INSIDE THE PROMOTE WINDOW; THE EXECUTOR CAPTURES PRE-APPLY` beside S6 (the ordering fact with the r4 timestamps, the executor's capture, the record layout, the evidence-dir rule, the fail-closed refusal — with S6's receipt predicate quoted so code and runbook agree character-for-character) plus a dated §4 pointer; `docs/runbooks/disk-stage-tree-retire.md` documents the flag and cross-references the addendum.

Release: `v0.32.114` — CHANGELOG entry + the 4-file bump; ZERO migrations vs v0.32.113; stage only.

## What is UNTESTED

- (module) `--apply` in `--json` mode WITH a receipt-absent capture: no dedicated test — the JSON payload is unchanged by construction (no key added), but the combination is not subprocess-exercised.
- (module) The dry-run `s6-attestation-preview-failed` path (an unwritable PREVIEW dir): implemented, not subprocess-covered (the apply-mode unwritable refusal IS covered by `test_apply_refuses_when_the_attestation_cannot_be_written`).
- (module) An end-to-end `--apply` leg with a chmod-000 RECEIPT: the unreadable-receipt predicate is covered function-level only (`test_s6_capture_records_absent_and_unreadable_sidecars_and_never_raises`).
- (module) The derived default dir's exact name at a UTC day boundary: the tests glob the day directory.
- (integration seam) The FIRST real post-release retire run on the live host is unexercised: the next maintenancer retire run will be the first to write a real attestation under `/home/nea/agents-ensemble/data/evidence/stage-tree-retire-<date>/`. Verify on that run: the `s6-attestation:` stderr line, the record file, the two sidecar copies, and that the `s6-attestation.json` `receipt.reason` matches what the close gate saw.
- (integration seam) The base-sync merge (`113727a8b`) brought the nonce-ttl lane's 24 files; only THIS lane's suites (the two retire/docs files, the version pin, the pack) were re-run on the merged tree — the nonce lane's own suites were not re-run here (they carry that lane's gate).
- (release) `stage.sh live` for v0.32.114 runs AFTER this HANDOFF is committed (the tag must exist before the stage); its receipt line is in the developer's report to sonic-leader, not in this file.
- The full pytest suite was NOT run — the two commission suites + the version pin + the pack were.

## Known risks

EXISTING drivers changed (each named, with why):
- `test/packs/disk_auto_mgmt_seam_probes.sh` — ONE fixture line (the census `printf`). The pack was ALREADY RED at the lane base: 7 passed / 2 failed (N2 + N6), `census_scope_partition(scope marker missing -> the input is a single-partition read)`. Its census fixture predates the executor's N2 scope-marker gate (a bare JSON object is refused as a partitioned read), so the pack's independent witness of the `--apply` mechanics had been dead since that gate landed. Fixed to the documented whole-table shape `{"scope": "whole-table", "rows": {...}}` (`context_keys` omitted — a legacy census reproduces today's classification, which N9 relies on). Result 9/9. Filed as anomaly `dd661613`. N6 now also lands an attestation under `$SANDBOX/install/data/evidence/stage-tree-retire-<date>/wt-control/` (tmp; removed with the sandbox).
- `tests/unit/test_retire_stage_trees.py::_PATH_FLAGS` — `--evidence-dir` added so the W5 escape guard inspects the new path flag (additive; no assertion weakened).
- `--help` range `sed -n '1,325p'` → `'1,359p'` (header +34 lines; same final line; pinned by `test_help_names_the_evidence_dir_flag`).
- NOT changed, deliberately: `test_json_key_set_and_stdout_print_count_are_unchanged` (15 keys / 7 prints) and `test_stdout_is_byte_identical_across_runs` — both green UNCHANGED because the design adds no stdout print and no JSON key. No existing pin was re-pinned or weakened.

Integration / merge risks:
- `origin/latest` MOVED mid-lane (`7a8fb6660` → `a8c911db1`, nonce-ttl-8h / v0.32.113). Merged into the integration branch with ZERO overlap with this lane's files; v0.32.113 was taken, so this release is v0.32.114 (slot verified free before the bump and re-verified before the tag cut).
- argv positional contract: `--evidence-dir` is read as `sys.argv[15]` in the embedded python (appended LAST). A future CLI arg inserted before it must not shift positions.
- A real retire run now WRITES under `<install_root>/data/evidence/` by default in `--apply` (intended per design). An unwritable install root in `--apply` turns every receipt-absent RETIRE into `REFUSE(now-attestation-unwritable)` rc=4 — fail-closed by design; the operator passes `--evidence-dir` to redirect.
- The chmod-000 test legs assume a NON-ROOT runner (root reads through mode 000 and would red those pins).
- The function-level exec test pins the capture functions' SELF-CONTAINMENT (module globals + args only); a future closure over other script state reds it by design. `capture_s6_attestation` / `receipt_status` depend on the module globals `install_root`, `apply_mode`, `script_dir` in addition to the stdlib — the test provides them in its exec namespace.
- Stale `wt.claim.*` rows for retired trees are NOT this executor's job (it is DB-free) — unchanged; the per-row close stays with the operator lane.

## How to verify

On the merged/released tree (`<tree>` = the tip carrying this HANDOFF, tagged `v0.32.114`):
```
cd <tree> && PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT=/tmp/ens-pytest-scratch /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_retire_stage_trees.py tests/unit/test_stage_tree_lifecycle_docs.py -q -p no:cacheprovider
#   expected: 139 passed   (measured on 66fbf52a0: "139 passed in 130.77s")
cd <tree> && PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/test_api.py -q -p no:cacheprovider -k test_health_check
#   expected: 1 passed, 46 deselected   (the 0.32.114 /health version pin)
cd <tree> && PYTHONDONTWRITEBYTECODE=1 timeout 300 bash test/packs/disk_auto_mgmt_seam_probes.sh
#   expected: disk_auto_mgmt_seam_probes: 9 passed, 0 failed
cd <tree> && bash scripts/maintenance/retire_stage_trees.sh --help | tail -1
#   expected: "#   successor    (a later release proven promoted)"; and --help names --evidence-dir
cd <tree> && git diff --stat v0.32.114 -- daemon/migrations/versions/ | wc -l     # 0  (ZERO migrations)
cd <tree> && sha256sum -c agents/.prompt-artifacts.sha256 | grep -vc ': OK$'       # 0  (217 rows OK)
git ls-remote --tags origin refs/tags/v0.32.114                                    # the annotated object AND its ^{} peeled ref
```
Behavioural spot-check (THROWAWAY fixtures only — never a host tree; the pytest suite does exactly this): a receipt-absent RETIRE tree with both sidecars → `--apply --evidence-dir <tmp>` writes `<tmp>/<tree-basename>/s6-attestation.json` + both sidecar copies BEFORE `git worktree remove` (the PATH-shim ORDER pin `test_s6_attestation_is_captured_before_removal_when_the_receipt_is_absent` fails the removal otherwise); a receipt-present tree → no attestation file, unchanged removal; a chmod-0555 evidence dir → `REFUSE(now-attestation-unwritable)` rc=4 and the tree survives; dry-run + explicit dir → preview written, stdout byte-identical, tree untouched.

## Bash-raises used

none — every bash command stayed under the 600 s default (the pytest/pack runs were background `proc` runs, not raises).

## Complexity self-assessment

**medium** (assessed at workflow §2.5 after the explore + plan, before any dispatch). One self-contained module (6 files) plus a release-bump module (5 files); the executor change is additive (a pre-removal evidence capture + one fail-closed refusal leg) and touches no verdict/axis/occupancy logic; every pinned output contract was preserved by design rather than by re-pinning; no release-path change, no live act. No handover was raised; no override applies.
