# HANDOFF-v2 — devv2-write-grant

HANDOFF_PATH = .agents/shared/planning/sonic-team/devv2-write-grant/HANDOFF.md
Commission: grant `developer[v2]` its write tools (`edit_file` + `write_file`), STAGE ONLY.
Authority: Emperor decision 2026-12-14T02:12Z (v2 Q&A page Q1, verbatim): "Give it write tools (edit_file + write_file)".
Base: `origin/latest c06dedc20` · Integration branch: `sonic/devv2-write-grant` · Release: **v0.32.74** (staged, NOT promoted).

## Files touched across modules

Two modules, disjoint file sets, merged in order:

**Module 1 `devv2-write-grant`** (`d8a00955e`, one coder, ONE tracked config file):

| File | Change |
|---|---|
| `agents/developer[v2]/meta.json` | +1/−1 — `tools.deny: ["edit_file","write_file"]` → `[]`. `tools.allow` BYTE-IDENTICAL; `recursion_limit_multiplier: 7` untouched; no version bump; no `team_members` change. |
| `tests/unit/tools/test_ephemeral_bash_tripwire.py` | +19/−12 — ceremony re-pin: `DESIGN_13` → `DESIGN_BASH_ONLY` (12 entries, `developer[v2]` dropped), test renamed `test_exactly_13_…` → `test_exactly_12_bash_only_writers`, attribution in the constant + docstrings. Assertion body unchanged. |
| `.agents/shared/planning/sonic-team/devv2-write-grant/proof/prove_grant.py` | +168 (new) — in-process proof harness. |
| `.agents/shared/planning/sonic-team/devv2-write-grant/evidence/01..08_*.txt` | +8 files (new). |

**Module 2 `devv2-write-grant-pin`** (`0e359bba5`) — release-infrastructure obligation exposed by the ENSEMBLE-53 lane, NOT by the grant:

| File | Change |
|---|---|
| `daemon/tools/upgrade_tools.py` | +1/−1 — `PIPELINE_SCRIPTS_FLOOR_COMMIT` `f84502d3d…` → `873d088e9…` |
| `scripts/upgrade/lib.sh` | +1/−1 — `PIPELINE_SCRIPTS_REV` `f84502d3d…` → `873d088e9…` (D6-8: the pair travels together) |
| `.agents/shared/planning/sonic-team/devv2-write-grant/evidence/09_pipeline_pin.txt` | +34 (new) |

Merge commits: `873d088e9` (module 1), `dc72fc239` (module 2). Both `merge --no-ff`, zero conflicts (merge-base == lane base each time).

## What changed

- The operative grant is a **deny-list subtraction**, not an allow-list addition. `filesystem` was already in `allow`; `edit_file`/`write_file` are members of that category (`daemon/tools/filesystem.py`, six `@register_tool_category("filesystem")` tools). `resolve_tool_filter` expands allow categories (`daemon/tools/instance.py:570-577`) and subtracts deny LAST (`:579-587`, "deny wins"). Emptying `deny` makes both tools operative with **zero bytes changed in the allow array** — every allow-array/order pin stays byte-identical.
- Measured resolved set for the REAL versioned meta (`get_registry().get_version("developer","v2")`): **20 → 22, ADDED exactly `['edit_file','write_file']`, REMOVED `[]`**. Re-measured by the integrator on the merged tip and confirmed independently inside the staged payload: `releases/v0.32.74/tool-usage-artifacts/allowlists.json` carries `developer[v2].deny == []`.
- `meta.json` is **not** a prompt artifact: `VERSIONED_PROMPT_ARTIFACTS` (`daemon/tools/prompt_artifacts.py:119-140`) = soul/rule/workflow/tools_note/tools/skill/memory/growth only. `agents/.prompt-artifacts.sha256` (217 rows) has **zero** `meta.json` rows; the seal map `SEALED_SHA_BASELINES` (`tests/test_chart_image_delivery_e2e.py:1425`, 35 rows) seals `agents/developer[v2]/tools_note.md`, **not** `meta.json`. No prompt version, no Emperor-assent item, no seal value moves.
- Ceremony artifact: `developer[v2]` left the "bash-only writer" class (bash allowed, no effective write tool). The roster pin asserted 13; it now asserts **12** with the grant named in the test — re-pinned, never deleted or weakened.
- **Release-infrastructure re-pin (module 2).** `stage.sh live` refused (exit 78) with the ACTUAL captured text:
  `REFUSING TO STAGE: PIPELINE_SCRIPTS_REV=f84502d3d… does not COVER the shipped executor family. Not present at the stamped commit: scripts/systemd/ensemble-views / scripts/systemd/ensemble-views.service`
  Those units were added by the ENSEMBLE-53 lane (`54c43dc53`/`aa262c6c5`) after the floor was last bumped. The gate is fail-closed with no override; its stated remedy is the routine per-release re-pin (precedent: "chore(release): bump … (floor/stamp re-pinned to 96fff16ab)"). Both constants now name `873d088e9` — a merge commit containing the whole shipped family, an ancestor of the tree. Stage then reported: `stamp coverage validated: … contains every shipped executor-family path`.
- **`rollback_safe` was adjudicated on evidence, not assumed.** The first stage attempt refused to derive it (destructive DDL exists somewhere in the migrations tree). Measured: `v0.32.72` is an ancestor of the tip and `v0.32.72..HEAD` changes **zero** files under `daemon/migrations/versions`. The DDL is pre-existing and was already applied before this release, so the script's own rule makes `ENSEMBLE_ROLLBACK_SAFE=1` correct. Stage recorded `rollback_safe=true source=explicit=true`.

## What is UNTESTED

- **Live-daemon resolution remains UNVERIFIED** and is unverifiable without the Emperor's promote: the running daemon is v0.32.72 reading `releases/v0.32.72/agents`. All runtime evidence is in-process against the merged tree; the staged payload carries the right meta and the right derived allow-lists, but nothing has *booted* v0.32.74.
- **No promote was performed** (fenced). Staging never flips `current`: `releases/state.json` still reads `current = v0.32.72`.
- **Leg A was measured by the integrator, not re-run by the coder** (base `c06dedc20` red set, recorded below).
- **The re-pin's inverse mutation was not re-planted** (`M-ROSTER-1` signature not exercised); only the positive roster assertion ran.
- **The 5 pre-existing reds were not investigated** — outside this commission.
- `create_instance_tools` was never stood up; the filter path was proven directly and the real tools were executed, but no tool factory boot was simulated.
- Module 2's `evidence/09` refusal fragment is explicitly labelled RECONSTRUCTED in the file (the module did not capture the live run); the actual captured text is quoted above from the integrator's run.

## Known risks

1. **Privilege expansion is real and broader than "two tools".** `developer[v2]` can now write any file inside its resolved workdir scope except versioned prompt artifacts (soul/rule/workflow/tools_note/tools/skill/memory/growth → refused by `_check_prompt_artifact_write`). `agents/*/meta.json`, `daemon/**`, `tests/**` are **not** prompt artifacts and are writable. That is the Emperor's decision, but reviewers should weigh it as an authority change.
2. **Ephemeral routing seam moved.** `developer[v2]` previously reached disk through `bash` (tripwire + post-call reconciler); it now also writes through `write_file`/`edit_file`, which run `_apply_ephemeral_redirect` before the prompt-artifact guard. Both lanes are covered; the router path was not separately exercised for this agent.
3. **Planning-doc drift is DISCLOSED, NOT FIXED.** `.agents/shared/planning/ephemeral-split/**` still says "13 bash-only writers". Another lane's ruling artifacts, outside this fence; only the executable pin moved.
4. **`v0.32.73` is a pushed tag with NO release.** It was cut before the executor-family gate fired; `stage.sh` requires `HEAD == tag == origin/latest`, so it can never be staged. It was **not** moved or deleted (`never re-cut an already-pushed tag`) — its disposition belongs to the ceremony lane. No `releases/v0.32.73` directory was ever created (verified absent). `v0.32.74` supersedes it.
5. **Stage advanced the scripts pin**: `scripts pin advanced: T_old=1fa9a9458 T_new=cb8f147d8 (/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade)`. The ceremony's pinned scripts dir is now ≥ the new floor, which is what prevents a stale-scripts refusal at arm time.
6. **5 pre-existing reds at `origin/latest` remain** (identical base vs merged tip, net-new 0): `test_maintenancer_spawn_resolves_tools.py::TestRealMaintenancerMetaShape::test_real_meta_allow_is_exact_category_set` (the `maintenancer` deny entry `git_commit` is neither a known category nor a known tool — the boot warning is the same defect), `test_anomaly_report_grant_pins.py::TestTheSealMapAfterTheGrant::test_the_seal_map_is_zero_stale`, `test_filesystem_absolute_path.py::test_absolute_path_no_workdir[glob_files]`, `…[grep_files]`, `test_chart_image_delivery_e2e.py::TestPhaseDDoesNotModifySealedArtifacts::test_phase_d_does_not_modify_sealed_artifacts`. The seal node's **4 mismatches are byte-identical** to base (`daemon/sources/registry.py`, `daemon/sources/adapters/discord/adapter.py`, `daemon/constants.py`, `agents/leader/rule.md`) — pre-existing drift, no new row.
7. **Post-stage docs commit.** This HANDOFF refresh is committed after the release tag, so `origin/latest` advances by ONE docs-only file over `v0.32.74`. Disclosed for the ceremony's staleness check (S4 names exactly `.agents/shared/planning/sonic-team/devv2-write-grant/HANDOFF.md`).

## How to verify

```bash
git diff c06dedc20 v0.32.74 --stat          # 2 modules: deny line, roster re-pin, 2-line floor/stamp re-pin, proof pack
git diff c06dedc20 v0.32.74 -- 'agents/developer[v2]/meta.json'   # exactly: deny ["edit_file","write_file"] -> []
bash tests/test_pipeline_scripts_floor_stamp.sh     # PASS=48 FAIL=0 (floor==stamp==873d088e9, ancestor)
bash tests/test_executor_family_payload.sh          # 130 passed, 0 failed
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .   # PROMPT-BASELINE: OK, 217
sha256sum agents/.prompt-artifacts.sha256           # 1ea783c9…b5bf (identical to c06dedc20)
./scripts/run_tests_scrubbed.sh -q --tb=no \
  tests/test_tool_filter.py tests/unit/test_mcp_tool_filter.py \
  tests/unit/test_mcps_gateway_tool_filter.py \
  tests/integration/test_maintenancer_spawn_resolves_tools.py \
  tests/unit/test_anomaly_report_grant_pins.py \
  tests/unit/tools/test_privileged_category_system_log.py \
  tests/unit/tools/test_ephemeral_bash_tripwire.py \
  tests/unit/test_filesystem_write_race_fix.py \
  tests/unit/test_filesystem_absolute_path.py \
  "tests/test_chart_image_delivery_e2e.py::TestPhaseDDoesNotModifySealedArtifacts::test_phase_d_does_not_modify_sealed_artifacts"
# 5 failed / 214 passed / 2 skipped — the SAME 5 as base (net-new 0)
```

Gate legs (numbers):

| Leg | Tree | Reds |
|---|---|---|
| A (base) | `c06dedc20` | 5 failed / 214 passed / 2 skipped |
| B (module) | `d8a00955e` (post re-pin) | 5 failed / 214 passed / 2 skipped |
| C (merged) | `dc72fc239` then `cb8f147d8` | 5 failed / 214 passed / 2 skipped |

**Net-new reds = 0 on all three legs.**

Release receipts:

| Item | Value |
|---|---|
| Version | `v0.32.74` (derived at stage time from the live census: releases dir max was `v0.32.72`; `v0.32.73` cut then abandoned) |
| Tag (annotated) | object `3e03ad61f2d9bc21e1acd046c3fc60a2fb252311`, peeled `^{}` = `cb8f147d8295ae528097f8882d6e30ff74d08785` |
| `origin/latest` after push | `cb8f147d8295ae528097f8882d6e30ff74d08785` (read back via `git ls-remote`) |
| Staged tree | `/home/nea/agents-ensemble/releases/v0.32.74` (180M) |
| BE provenance | git_head `cb8f147d8…`, git_dirty `false`, artifact_sha256 `d688d1e7…98cf9`, build_at `2026-12-14T04:16:28Z`, tool `pyinstaller:ensemble.spec` |
| FE provenance | git_head `cb8f147d8…`, git_dirty `false`, artifact_sha256 `77586ecd…45fa7`, build_at `2026-12-14T04:12:42Z`, tool `npm run build:frontend` |
| rollback_safe | `true`, `source=explicit=true` (empty migration delta `v0.32.72..v0.32.74`), known_schema_gen `20261212_000004_create_live_view_interactive_commits.sql` |
| Flip | NONE — `state.json current` still `v0.32.72`; history rows `stage-scripts-advance` + `staged` |

## Bash-raises used

- Provisional raises on the test legs (tool timeout 1700 s / 700 s; actual wall ≈10 s each).
- Two background `proc` jobs (FE build, 2× PyInstaller stage builds) — no blocking waits.
- No force-push, no `git push --tags` (explicit refspecs only), no `git add -A`, no `git stash`.

## Complexity self-assessment

**medium.** The grant itself is a one-line deny-list subtraction in one config file, with no daemon code, no schema, no migration — but the commission carries real weight: a runtime proof with a live trap (`list_tools_by_category()` is degenerate in a bare process and must be populated through `scan_tools_for_full_docs` on real tool objects), a 3-leg A/B comparison whose base is already RED, baseline/seal identity, a pin that legitimately goes red and must be re-pinned, a release-infrastructure re-pin forced by another lane's files, a `rollback_safe` adjudication, and a full cut/stage cycle. No handover was raised; no override was consumed.
