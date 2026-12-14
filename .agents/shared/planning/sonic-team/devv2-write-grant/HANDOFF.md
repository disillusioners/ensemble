# HANDOFF-v2 — devv2-write-grant (REVISED after REVIEW: NEEDS-REVISION / TEST: PASS)

HANDOFF_PATH = .agents/shared/planning/sonic-team/devv2-write-grant/HANDOFF.md
ABSOLUTE (branch worktree): /home/nea/ensemble-src-wt-devv2-fix/.agents/shared/planning/sonic-team/devv2-write-grant/HANDOFF.md
Commission: grant `developer[v2]` its write tools (`edit_file` + `write_file`), STAGE ONLY. Authority: Emperor decision 2026-12-14T02:12Z (verbatim): "Give it write tools (edit_file + write_file)".
Fix tip: `409e874cca3e3de7a6487d80165d2b716b900b9a` · Release remains **v0.32.74** (staged in the previous round, untouched by this fix).
ALL CITES BELOW WERE RE-READ AT `409e874cc` unless a different sha is named.

## Files touched across modules

**Module 1 `devv2-write-grant`** (`d8a00955e`): `agents/developer[v2]/meta.json` (+1/−1, deny → `[]`); `tests/unit/tools/test_ephemeral_bash_tripwire.py` (+19/−12 roster re-pin); `…/proof/prove_grant.py` (+168 new); `…/evidence/01..08_*.txt` (+8 new).
**Module 2 `devv2-write-grant-pin`** (`0e359bba5`): `daemon/tools/upgrade_tools.py` (+1/−1), `scripts/upgrade/lib.sh` (+1/−1) — PIPELINE_SCRIPTS FLOOR+REV `f84502d3d…` → `873d088e9…`; `…/evidence/09_pipeline_pin.txt` (+34 new).
**Module 3 `devv2-write-grant-fix`** (`409e874cc`): `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` (+5/−8, REGENERATED); `tests/unit/tools/test_developer_v2_write_grant_pin.py` (+81 new); `…/evidence/10_allowlists_regen.txt` (+64 new).

Merges: `873d088e9`, `dc72fc239` (`merge --no-ff`, zero conflicts).

## What changed

- **The grant** is a deny-list subtraction: `tools.deny ["edit_file","write_file"]` → `[]`, allow array BYTE-IDENTICAL. Allow expansion is `daemon/tools/instance.py:595-601` and deny-wins is `:603-611` (subtraction at `:611`), both read at `409e874cc`. `write_file` is `daemon/tools/filesystem.py:2258`, `edit_file` is `:2718`, both under one of six `@register_tool_category("filesystem")` registrations (count verified = 6 at `409e874cc`).
- **`meta.json` is not a prompt artifact.** `VERSIONED_PROMPT_ARTIFACTS` is `daemon/tools/prompt_artifacts.py:119`; the write guard is `check_write` at `prompt_artifacts.py:265`, imported as `_check_prompt_artifact_write` (`filesystem.py:36`) and called at `write_file` `:2281` / `edit_file` `:2772` (all read at `409e874cc`). `agents/.prompt-artifacts.sha256` = 217 rows, **0** `meta.json` rows. Seal map `SEALED_SHA_BASELINES` is `tests/test_chart_image_delivery_e2e.py:1425`, 35 rows, sealing `agents/developer[v2]/tools_note.md` but not `meta.json`.
- **Roster re-pin** (module 1): `DESIGN_BASH_ONLY` at `tests/unit/tools/test_ephemeral_bash_tripwire.py:156`, test `test_exactly_12_bash_only_writers` at `:180` — 12 entries, `developer[v2]` dropped, assertion body preserved.
- **B1 — regenerated, never hand-edited.** `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` was stale (carried `developer[v2].deny == ["edit_file","write_file"]`). Regenerated with the artifact's own recorded command (`scripts/gen_tool_usage_allowlists.py`, `main` at `:366`, `--verify` at `:370`). sha256 **before `5c0ccf4f12e821d78a260768503dd3af1ab0b814fc27d9a455680cad7ac3dd88` → after `f66d8b360680928c43867cb332abb5e72b6d50446a7e9c7fb993d606986074e5`**. Regenerated artifact: `developer[v2].deny == []`, `developer.deny == ["edit_file","write_file"]`. **Integrator-run proof at the tip:** `python3 scripts/gen_tool_usage_allowlists.py --agents-dir agents --verify --out …/allowlists.json` → `verify: OK`, **rc=0**, at `409e874cc`.
- **B1 framing (do not absorb as the grant's defect):** this committed artifact is the same one `wi-1ca84e44` has been carrying — allow-list artifacts committed but never shipped into the payload. The grant TRIPPED a pre-existing staleness; the gate working is the point, and the mechanism (regeneration + `--verify`) is the cure.
- **B2 — the divergence is AUTHORIZED and now pinned.** `tests/unit/tools/test_developer_v2_write_grant_pin.py` (4 passed) asserts `developer[v2].tools.deny == []` while base `developer.tools.deny == ["edit_file","write_file"]`, naming the Emperor's decision. Per the caller's ruling, recorded in these words: **base keeps its deny because an orchestrator is not a writer; the grant is scoped to `developer[v2]` by the Emperor's ruling and the commission.** POK was NOT curated (not this lane's authority).
- **C-CITE correction:** the previous handoff's cites came off the detached `bf4bfde6e` checkout (the leader supplied four of them; I propagated them). Every cite in this revision was re-read at `409e874cc`.

## What is UNTESTED

- **Live-daemon resolution remains UNVERIFIED** — no v0.32.74 boot; the running daemon is v0.32.72. All runtime evidence is in-process.
- **No promote** (fenced). `state.json current` is still `v0.32.72`.
- The new B2 pin was **not mutation-proven** (`agents/**` is fenced from editing in this module).
- `create_instance_tools` was never stood up; `prove_grant.py` resolves the filter directly.
- The F6 pre-fix RED was measured by the integrator (this round), not only inferred from the reviewer's finding.
- Module 2's `evidence/09` refusal fragment is labelled RECONSTRUCTED in the file; the actual captured text was quoted in the previous handoff revision.

## Known risks

1. **C-MEASURE — `20→22` is a PARTIAL-UNIVERSE count, not a full-universe one.** `proof/prove_grant.py` scans only the filesystem tool objects and calls `resolve_tool_filter` without `all_tool_names` / `expand_allow_for_innate_skills`. The DELTA (+2 / −0) is structurally sound and independently corroborated by the staged payload (`releases/v0.32.74/tool-usage-artifacts/allowlists.json` carries `developer[v2].deny == []`), but the absolute counts are not a whole-daemon count.
2. **C8 — the write surface is process-permitted, not workdir-confined.** `_resolve_within_workdir` is `daemon/tools/filesystem.py:920`; RELATIVE escapes are refused (`ERROR: Path escapes workdir boundary: …`), but the absolute-path branch (`:~949`) returns the path without a boundary check. The previous revision understated this: `developer[v2]` can write any process-permitted path, with versioned prompt artifacts the only tool-level refusal.
3. **Privilege expansion**: `agents/*/meta.json`, `daemon/**`, `tests/**` are writable (they are not prompt artifacts). That is the Emperor's decision, but it is an authority change.
4. **Ephemeral routing seam moved**: this agent now writes through `write_file`/`edit_file` (`_apply_ephemeral_redirect` runs before the prompt-artifact guard) as well as `bash`.
5. **Planning-doc drift DISCLOSED, NOT FIXED**: `.agents/shared/planning/ephemeral-split/**` still says "13 bash-only writers" (another lane's ruling artifacts).
6. **`v0.32.73` is a pushed tag with NO release** — superseded by v0.32.74; disposition belongs to the ceremony lane. No `releases/v0.32.73` directory ever existed.
7. **The regenerated artifact will drift again on the next grant** — its provenance fields now name this lane's commits (agents `d8a00955e`, scripts `0e359bba5`, tree `e957d1c7e`). The B2 pin hard-codes the divergence; a future intentional change to base `developer` would need that pin revisited (by design).
8. **5 pre-existing reds at `origin/latest`** — see the leg table; unchanged, not investigated.

## How to verify

```bash
# B1 freshness, proven at the tip (expect: verify: OK / rc=0)
python3 scripts/gen_tool_usage_allowlists.py --agents-dir agents --verify \
  --out .agents/shared/planning/tool-usage-metrics-p1/allowlists.json
sha256sum .agents/shared/planning/tool-usage-metrics-p1/allowlists.json
# f66d8b360680928c43867cb332abb5e72b6d50446a7e9c7fb993d606986074e5
./scripts/run_tests_scrubbed.sh -q tests/unit/tools/test_tool_usage_digest_registration.py   # F6
./scripts/run_tests_scrubbed.sh -q tests/unit/tools/test_developer_v2_write_grant_pin.py    # B2 pin
bash tests/test_pipeline_scripts_floor_stamp.sh      # PASS=48 FAIL=0
bash tests/test_executor_family_payload.sh           # 130 passed
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .   # 217 OK
```

**Declared leg set (F6 INSIDE the set):** `tests/test_tool_filter.py`, `tests/unit/test_mcp_tool_filter.py`, `tests/unit/test_mcps_gateway_tool_filter.py`, `tests/integration/test_maintenancer_spawn_resolves_tools.py`, `tests/unit/test_anomaly_report_grant_pins.py`, `tests/unit/tools/test_privileged_category_system_log.py`, `tests/unit/tools/test_ephemeral_bash_tripwire.py`, `tests/unit/test_filesystem_write_race_fix.py`, `tests/unit/test_filesystem_absolute_path.py`, `tests/unit/tools/test_tool_usage_digest_registration.py` (**F6**), `tests/test_chart_image_delivery_e2e.py::TestPhaseDDoesNotModifySealedArtifacts::test_phase_d_does_not_modify_sealed_artifacts`.

| Leg | Tree | Result (integrator env, F6 in set) | F6 |
|---|---|---|---|
| A base | `c06dedc20` | 5 failed / 238 passed / 2 skipped | GREEN |
| B pre-fix | `cb8f147d8` | 6 failed / 237 passed / 2 skipped | **RED** |
| C fix tip | `409e874cc` | 5 failed / 238 passed / 2 skipped | GREEN |

**Net-new reds at the fix tip vs base = 0** (set-difference over the red node ids, F6 inside). The pre-fix tree carried exactly ONE net-new red — `tests/unit/tools/test_tool_usage_digest_registration.py::test_committed_bundle_equals_generator_output` — which is the F6 node the reviewer found; it is now green.

**Figures / environment caveat (measured figures win):** the tester's environment measured **3 failed / 216 passed / 2 skipped on all three legs** for the pre-F6 10-file set; its red set was `test_maintenancer_spawn_resolves_tools…test_real_meta_allow_is_exact_category_set`, `test_anomaly_report_grant_pins…test_the_seal_map_is_zero_stale`, `test_chart_image_delivery_e2e…test_phase_d_does_not_modify_sealed_artifacts`. The integrator's earlier `5F/214P/2S` was **NOT REPRODUCED**: the two `test_filesystem_absolute_path.py::test_absolute_path_no_workdir[glob_files|grep_files]` nodes are environment-dependent (red here, green there) and are not part of the claim. The red SET is identical across all three legs in both environments; only those two env-dependent nodes differ.

## Bash-raises used

- This round: no raise consumed (all commands well under 600 s; legs ran ~15 s each).
- Prior rounds: two provisional raises on test legs (tool timeout 1700 s / 700 s, actual ≈10 s), two background `proc` jobs for FE build + stage. No force-push, no `git push --tags`, no `git add -A`, no `git stash`.

## Complexity self-assessment

**medium** (unchanged; no handover raised, no override consumed). A one-line deny subtraction whose weight is proof + ceremony: a runtime proof with a live registry trap, a 3-leg A/B whose base is already RED, baseline/seal identity, a roster re-pin, a release-infrastructure re-pin, a `rollback_safe` adjudication, a full cut/stage, and now a review round that added a regenerated artifact plus a divergence pin.
