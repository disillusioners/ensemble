# HANDOFF — ari-skill-autoload-off

Commission: disable skill auto-load on the Ari agent (`resource-threshold-response`).
Ruling: **Option D, split by authority** — repo-half executed; live-half NOT authorized (documented ready-to-fire only).
Base: `origin/latest d27c08bdf` (v0.32.86). Release vehicle: **staged v0.32.87 — NO promote.**
Released range under review: **`d27c08bdf..ad621e179`** (tag `v0.32.87` peels to `ad621e179`).

> **Refresh note.** This document was first committed at `bbd52837e`, BEFORE the release-bump module merged, and was therefore stale against the pushed tip. It was refreshed by a docs-only commit riding AFTER tag `v0.32.87` (which is never re-cut). The release content under review is unchanged: `d27c08bdf..ad621e179`. The staged release is unchanged (sidecars `git_head=ad621e179`).

## Files touched across modules

- **ari-autoload-manifest** (slot 1, tip `0ffac9a7c`)
  - `agents/ari/skill-set.yaml`
  - `tests/unit/test_ari_manifest_autoload_off.py` (new, 141 lines)
- **ari-autoload-durability** (slot 2, tip `b9b6aaa31`)
  - `tests/unit/test_ari_autoload_durability.py` (new, 564 lines)
- **ari-autoload-bump** (slot 3, tip `4e695383a`) — the house release vehicle, added mid-lane
  - `pyproject.toml` (line 3, `0.32.86 -> 0.32.87`)
  - `daemon/__init__.py` (line 3, `__version__`)
  - `tests/test_api.py` (line 227, version pin)
  - `uv.lock` (project version)
  - `CHANGELOG.md` (+11 lines, `## [v0.32.87] — 2026-12-18`)

**Integrated diff vs base `d27c08bdf`, at the released tip `ad621e179`: 9 files changed, 809 insertions(+), 5 deletions(-).**
That set is: the 2 module files + the 2 new guard suites + the bump's 5 files + this HANDOFF.md.
Still true: **no other agent's manifest, no `meta.json`, no `innate_skills`, no dynamic-skill grant, and the skill body `agents/ari/skills-template/resource-threshold-response.md` is NOT in the diff (its diff is EMPTY).**

## What changed

**1. The behavioural change is one semantic line:**

```diff
--- a/agents/ari/skill-set.yaml
+++ b/agents/ari/skill-set.yaml
@@ -2,7 +2,7 @@ agent_id: ari
   skills:
     - name: resource-threshold-response
       version: "1.3.3"
-    auto_load: true
+    auto_load: false
```

Version **stays 1.3.3** — no bump, therefore no ruling-gated four-file cascade and no body-frontmatter edit.

**2. Two guard suites land with it** (`test_ari_manifest_autoload_off.py`, `test_ari_autoload_durability.py`).

**3. The release-version bump 0.32.86 -> 0.32.87 is the RELEASE VEHICLE, not a behavioural change.** It touches only the 5 version-carrier files listed above; no `daemon/**` runtime file was modified beyond the `__version__` literal. It exists because this house's release requires a bump commit (`chore(release): bump version 0.32.85 -> 0.32.86` was the template, `6d61f6442`).

**Mechanism (verified on `origin/latest d27c08bdf`, NOT the stale dev checkout `bf4bfde6e`)**

- Manifest entry: `agents/ari/skill-set.yaml:3-5` — sole holder of this skill across every `agents/*/skill-set.yaml` (incl. `backup/`), so the lever is Ari-scoped, not global.
- Seed / W4 guard: `daemon/services/skill_seed_service.py:436` `elif _version_lt(existing.template_version, entry.version)` → the update arm carries `auto_load=entry.auto_load` at `:457`; otherwise `:466` `unchanged` (skip).
- Injection gate: `daemon/services/context_messages.py:1876 _fetch_auto_load_skills` → `daemon/services/skill_clone_service.py:341 ensure_auto_load_skills_sync` (`:371` `get_auto_load_by_agent`) → `daemon/repositories/skill/skill_bank_repository.py:311 get_auto_load_by_agent` (`agent_id == agent AND auto_load == True`) → `daemon/services/context_messages.py:2025 _build_auto_load_block`.

**EFFECT HONESTY:** this repo change is **INERT for the live skill_bank row** — the W4 guard skips a same-version (1.3.3) re-seed. Its job is the **durability guard**: a future content bump must not silently re-enable auto-load. **LIVE ARI BEHAVIOUR IS UNCHANGED** until either the promote or the runtime flip documented below.

**Evidence (a)–(f)**

- **(a) Durability** — `tests/unit/test_ari_autoload_durability.py`: `test_higher_version_with_auto_load_false_flips_bank_row`, `test_runtime_bank_flip_survives_reseed_at_same_version`, `test_manifest_edited_back_to_true_does_not_revert_flip`. Mutation-proven: dropping `auto_load` from the bank update turns 4 nodes RED; `_version_lt` → `<=` turns the 2 same-version nodes RED.
- **(b) No collateral** — `test_other_agent_rows_untouched_when_one_agent_flips` + `test_manifest_entry_keeps_auto_load_true` (tester `test-strategy`, developer `dev-strategy`, canary, sweeper). The integrated diff touches no other agent's manifest.
- **(c) Repo pins green — count reconciled:** **157 passed** = the six pin suites at the PRE-BUMP merged tip `3933eefdf`. **158 passed** = the same six suites PLUS `tests/test_api.py::test_health_check` at the RELEASED tip `ad621e179` (the version pin, green at the new `0.32.87` literal). **The correct number for the released tree is 158.** The bump's own A/B showed `tests/test_api.py` carries 11 pre-existing quarantined reds identical at base; the only delta is `test_health_check` turning green.
- **(d) On-demand path (constraint 3)** — `skill_search` / `skill_list` / `skill_view` (`daemon/tools/skill_tools.py:858 / :967 / :1150`) do **not** filter on `auto_load` (zero `auto_load` hits in `skill_store_service.py` and `skill_tools.py`). `ensure_auto_load_skills_sync` never deletes clones; the clone refresh (`skill_clone_service.py:604`) copies bank `auto_load` onto the project row on next lookup but never removes it. **GAP (disclosed, not silently expanded): a NEW project scope will NOT materialize the skill for ari after a bank flip — clone-on-miss is bank-gated.** On-demand surfacing survives in `__system_default__` and `agents-ensemble`, where clones already exist.
- **(e) Single decider** — `SkillRepository.get_auto_load_skills` (project-wide, `daemon/repositories/skill/repository.py:913`) has **no production callers**: `test_no_production_callers` AST-scans every non-test `.py` and finds one definition plus one docstring mention, zero name/attribute references. Mutation-proven: injecting a fake caller turns the node RED. The bank row alone decides.
- **(f) Token cap** — the flip changes no prompt bytes (the skill body is untouched), so `ARI_SKILL_TOKEN_CAP = 9300` (`tests/unit/test_packs_row_citations.py`) is unaffected; no re-measurement required.

## What is UNTESTED

- **The runtime flip was NOT executed** (not authorized). "Ari no longer receives the auto-load block" is therefore **unproven on any live system** — evidence covers the code path and the seed semantics, not a live observation.
- The on-demand path (d) was verified by **code-reading, not executed** against a live DB; the clone rows in `__system_default__` + `agents-ensemble` come from the leader's read-only recon, not re-queried by this lane.
- No end-to-end boot/seed was run; the integration seam is exercised only by the merged-tree pytest run.
- The module worktrees had no `.venv`; tests ran with the main checkout's interpreter (`/home/nea/ensemble-src/.venv/bin/python`) from the worktree cwd. The tree has no enforced linter config. The bump module filed anomaly `4f5e4f69` (first pytest run in a freshly synced worktree diverged; stable on run 2).

## Known risks

- **LIVE BEHAVIOUR IS UNCHANGED.** Repo-half only; the user will not see the effect from this merge alone.
- **READY-TO-FIRE runtime lever — NOT EXECUTED, escalated to the front door:** `PUT /api/skill-bank/10814cd4-afa5-44f6-8073-2baae8b364f0` with body `{"auto_load": false}`. Row `10814cd4-afa5-44f6-8073-2baae8b364f0` (agent_id=ari, v1.3.3). Takes effect on the next system-prompt build (no reboot). **Durable:** the W4 same-version skip means re-seeding will NOT revert it (`test_runtime_bank_flip_survives_reseed_at_same_version`). **Auth note:** the route is plain REST CRUD (`daemon/routers/skill_bank.py`, `PUT /{item_id}`, `auto_load: bool | None`) with no scope dependency visible on the route — treat it as an operator action requiring front-door authorization. This lane did not fire it.
- **`rollback_safe=false` on the staged release (source=explicit).** The stage refused to derive it (exit 78). The `v0.32.86 -> v0.32.87` migration delta is NOT empty — two disk-watchdog migrations (`20261217_120000_create_disk_watchdog_lane_state.sql`, `20261217_120100_create_disk_watchdog_notice.sql`) carry `DROP TABLE` in their down sections — so `ENSEMBLE_ROLLBACK_SAFE=0` is the house rule's answer, not a guess. Consequence: rollback from v0.32.87 will be gated at the ceremony.
- **Residual:** the skill body frontmatter still reads `auto_load: true` — it is lineage-pinned verbatim by three fixture captures (v1.2.2 / v1.3.1 / v1.3.2) whose exemption lists are asserted at EXACT length. A future editor could misread it as truth. The manifest and the bank row are the honest levers; the new pin test documents the divergence deliberately.
- **Disk-watchdog consequence:** the hourly backstop wakes fresh Ari seats that currently rely on this skill arriving in context. After the flip those seats must load it on demand — `skill_list` / `skill_view` / `skill_search`, e.g. `skill_view` by id `1a005702-6c49-4e65-98a6-d6ae33e24154` in `__system_default__`.
- **Merge risk: none** — three clean `--no-ff` merges, disjoint file sets, no conflict resolution, no hand-edited source.

## How to verify

```bash
cd <tree at ad621e179>
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_ari_manifest_autoload_off.py \
  tests/unit/test_ari_autoload_durability.py \
  tests/unit/test_resource_threshold_response_revision.py \
  tests/unit/test_disk_class_budget.py \
  tests/unit/test_disk_class_ephemeral.py \
  tests/unit/test_skill_seeding.py \
  "tests/test_api.py::test_health_check" -q -p no:xdist
```

Expected: **158 passed** at the released tip `ad621e179` (157 without the `test_health_check` version-pin leg). (Prod fence: scrub `POSTGRES_*` per-variable — `env -u POSTGRES_*` is a silent no-op and is not a fence.)

## Bash-raises used

none

## Complexity self-assessment

**medium** — unchanged from the plan-open verdict. The constraint pause was adjudicated by sonic-leader (Option D, split by authority); no complexity handover, no expert-team reroute, no override of a raised verdict.
