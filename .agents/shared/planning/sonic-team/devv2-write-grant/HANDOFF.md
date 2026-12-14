# HANDOFF-v2 — devv2-write-grant

HANDOFF_PATH = .agents/shared/planning/sonic-team/devv2-write-grant/HANDOFF.md
Commission: grant `developer[v2]` its write tools (`edit_file` + `write_file`), STAGE ONLY.
Authority: Emperor decision 2026-12-14T02:12Z (v2 Q&A page Q1, verbatim): "Give it write tools (edit_file + write_file)".
Base: `origin/latest c06dedc20` · Integration branch: `sonic/devv2-write-grant` · Module branch: `sonic/devv2-write-grant-mod` @ `d8a00955e`.

## Files touched across modules

Module `devv2-write-grant` (single module, one coder, ONE tracked config file):

| File | Change |
|---|---|
| `agents/developer[v2]/meta.json` | +1/−1 — `tools.deny: ["edit_file","write_file"]` → `[]`. `tools.allow` BYTE-IDENTICAL; `recursion_limit_multiplier: 7` untouched; no version bump; no `team_members` change. |
| `tests/unit/tools/test_ephemeral_bash_tripwire.py` | +19/−12 — ceremony re-pin: `DESIGN_13` → `DESIGN_BASH_ONLY` (12 entries, `developer[v2]` dropped), test renamed `test_exactly_13_…` → `test_exactly_12_bash_only_writers`, attribution note in the constant + docstrings. Assertion body unchanged. |
| `.agents/shared/planning/sonic-team/devv2-write-grant/proof/prove_grant.py` | +168 (new) — the in-process proof harness. |
| `.agents/shared/planning/sonic-team/devv2-write-grant/evidence/01..08_*.txt` | +8 files (new) — set-diff, real tools, refusals, census, baseline, seal, Leg B, re-pin. |

Merged tip: `873d088e9` (`merge --no-ff`; merge-base == lane base, zero conflicts).

## What changed

- The operative grant is a **deny-list subtraction**, not an allow-list addition. `filesystem` was already in `allow`; `edit_file`/`write_file` are members of that category (`daemon/tools/filesystem.py`, six `@register_tool_category("filesystem")` tools). `resolve_tool_filter` expands allow categories (`daemon/tools/instance.py:570-577`) and subtracts deny LAST (`:579-587`, "deny wins"). Emptying `deny` therefore makes both tools operative with **zero bytes changed in the allow array** — which also keeps every allow-array/order pin byte-identical (the `GRANT_POST_TAIL` order pin is untouched).
- Measured resolved set for the REAL versioned meta (`get_registry().get_version("developer","v2")`): **20 → 22, ADDED exactly `['edit_file','write_file']`, REMOVED `[]`**.
- `meta.json` is **not** a prompt artifact: `VERSIONED_PROMPT_ARTIFACTS` (`daemon/tools/prompt_artifacts.py:119-140`) is soul/rule/workflow/tools_note/tools/skill/memory/growth only. `agents/.prompt-artifacts.sha256` (217 rows) contains **zero** `meta.json` rows, and the seal map `SEALED_SHA_BASELINES` (`tests/test_chart_image_delivery_e2e.py:1425`, 35 rows) seals `agents/developer[v2]/tools_note.md` but **not** `meta.json`. No prompt version, no Emperor-assent item, no seal value moves.
- Ceremony artifact: `developer[v2]` left the "bash-only writer" class (bash allowed, no effective write tool). The ephemeral-split roster pin asserted 13; it now asserts **12** with the grant named in the test. The pin was **re-pinned, never deleted or weakened**.

## What is UNTESTED

- **Live-daemon resolution is UNVERIFIED and unverifiable in this lane.** The live daemon is v0.32.72 reading `/home/nea/agents-ensemble/releases/v0.32.72/agents`; a live-spawn proof needs the Emperor's promote (fenced off). All runtime evidence is **in-process** against the merged tree.
- **Leg A was measured by the integrator, not re-run by the coder.** Base `c06dedc20` red set = 5 nodes (measured, see below); the coder trusted that set.
- **The re-pin's inverse mutation was not re-planted.** The test's M-ROSTER-1 signature ("a 13th agent gains the bash-only path") was not exercised; only the positive roster assertion was run.
- **The 5 pre-existing reds were not investigated** — they are outside this commission and untouched (see Known risks).
- **No daemon boot / no tool-factory boot** was run against the merged tree; `create_instance_tools` was not stood up. The filter path was proven directly (`resolve_tool_filter` + the real category map), and the tools themselves were executed for real.

## Known risks

1. **Privilege expansion is real and broader than "two tools".** `developer[v2]` can now write any file inside its resolved workdir scope except versioned prompt artifacts (soul/rule/workflow/tools_note/tools/skill/memory/growth are refused by `_check_prompt_artifact_write`). `agents/*/meta.json`, `daemon/**` and `tests/**` are **not** prompt artifacts and are writable. This is the Emperor's decision, not a side effect — but it is a genuine authority change that reviewers should weigh.
2. **Ephemeral routing seam moved.** `developer[v2]` previously reached disk through `bash` (tripwire + post-call reconciler). It now also reaches disk through `write_file`/`edit_file`, which run `_apply_ephemeral_redirect` **before** the prompt-artifact guard. Both lanes are covered, but the coverage *instrument* for this agent changed; the router path was not separately exercised for this agent.
3. **Planning-doc drift is DISCLOSED, NOT FIXED.** `.agents/shared/planning/ephemeral-split/**` (design.md §2.8 R1', decisions.md :607/:901, test-strategy V-27, inventory.md, plan-overview.md, guideline-plan.md) still says "13 bash-only writers". Those are another lane's ruling artifacts and are out of this commission's fence; only the executable pin was re-pinned. The docs are now stale by exactly one agent (`developer[v2]` → write-capable).
4. **5 pre-existing reds at `origin/latest` remain** (identical on base and merged tip, net-new 0): `test_maintenancer_spawn_resolves_tools.py::TestRealMaintenancerMetaShape::test_real_meta_allow_is_exact_category_set` (the `maintenancer` deny entry `git_commit` is neither a known category nor a known tool — the boot-validation warning is the same defect), `test_anomaly_report_grant_pins.py::TestTheSealMapAfterTheGrant::test_the_seal_map_is_zero_stale`, `test_filesystem_absolute_path.py::test_absolute_path_no_workdir[glob_files]`, `…[grep_files]`, `test_chart_image_delivery_e2e.py::TestPhaseDDoesNotModifySealedArtifacts::test_phase_d_does_not_modify_sealed_artifacts`. The seal node's **4 mismatches are byte-identical** to base (`daemon/sources/registry.py`, `daemon/sources/adapters/discord/adapter.py`, `daemon/constants.py`, `agents/leader/rule.md`) — they are pre-existing drift, NOT caused by this grant, and no new row appeared.
5. **Commit provenance:** the module's first commit contained a net-new red (the roster pin). It was fixed by **amending the same commit**, so the grant and its re-pin are one commit (`d8a00955e`) — a reviewer diffing `c06dedc20..d8a00955e` sees the whole change, not a repair tail.

## How to verify

Run from the merged tree (`/home/nea/ensemble-src-wt-devv2-grant` or after `git checkout sonic/devv2-write-grant`):

```bash
git diff c06dedc20 HEAD --stat                 # 11 files, 3 classes; deny line + re-pin + proof pack
git diff c06dedc20 HEAD -- 'agents/developer[v2]/meta.json'   # exactly: deny ["edit_file","write_file"] -> []
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .   # PROMPT-BASELINE: OK, 217
sha256sum agents/.prompt-artifacts.sha256      # 1ea783c9…b5bf, identical to c06dedc20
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
# expect 5 failed / 214 passed / 2 skipped — the SAME 5 as base (net-new 0)
/home/nea/ensemble-src/.venv/bin/python .agents/shared/planning/sonic-team/devv2-write-grant/proof/prove_grant.py
```

Independent integrator measurement (repeated here, not the coder's harness): merged meta `deny == []`; resolved n=22; `edit_file`/`write_file` present; ADDED vs the pre-grant deny == exactly the two tools; baseline sha identical; tree clean.

## Bash-raises used

- Two provisional raises consumed on the test legs: tool timeout 1700 s (`timeout 1500` wrapper) on Leg A and 700 s on Leg C; **actual wall ≈10 s each**. No command approached the 600 s default; no raise was strictly needed.
- No `proc` background jobs. No force-push, no `--tags`, no `git add -A`, no `git stash`.

## Complexity self-assessment

**medium.** Routing by depth, not path: the edited config file sits in `agents/` (core-ish), but the change is a one-line deny-list subtraction with no daemon code, no schema, no migration. The weight is entirely proof + ceremony: a real in-process runtime proof (with a live trap — `list_tools_by_category()` is degenerate in a bare process and must be populated via `scan_tools_for_full_docs` on real tool objects), a 3-leg A/B test comparison whose base is already RED, baseline/seal identity, a pin that legitimately goes red and must be re-pinned, and the release cut. No handover raised; no override in play.
