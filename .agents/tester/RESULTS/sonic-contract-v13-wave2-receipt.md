# SONIC TESTER RECEIPT — Sonic Contract Revision v1.3 (C1–C5) — WAVE #2 (C5 RE-VERIFY LEG)

- **tester instance id:** `66656371-bee9-4cbc-ac97-c1a99c37f7ff`
- **wave:** #2 — the C5 RE-VERIFY leg (the first verification wave's tester was `aa0d5426-8d50-402c-b27b-9ed046496954`, NOT reused)
- **tip tested:** `b13a2362f3e046fa98bfcc3813c599e5f937605f` · tag `v0.32.32`
- **re-dispatch:** yes — leader-initiated after wave #1's REVIEW: NEEDS-REVISION
- **date:** 2026-12-06

---

TEST: PASS

## Packs run + per-pack counts

| # | Pack / command | rc | Counts |
|---|---|---|---|
| 1 | `python3 test/packs/sonic_agent_defs_checks.py --static` | 1 | 25 PASS; FAIL = {A3, A9} (pre-existing) |
| 2 | `python3 test/packs/sonic_agent_defs_checks.py --self-test` | 0 | SELF-TEST: PASS; 97 RED legs; 0 VACUOUS |
| 3 | `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .` | 0 | OK — 217 artifacts match |
| 4 | `bash test/packs/sonic_agent_defs_unit_test.sh` (wrapper) | 1 | Layer A short-circuits on A3/A9 (recorded, not fixed) |
| 4a | `python test/packs/sonic_agent_defs_checks.py --real` (venv, direct) | 0 | PASS A2-real + A3-real |
| 4b | `python -m pytest tests/unit/test_ari_pm_terminology_pins.py -q` | 0 | 23 passed |
| 5 | `bash test/packs/sonic_contract_v13_integration_gate.sh` | 0 | RESULT: PASS (L1–L5) |
| 6 | `bash test/packs/sonic_model_preflight_unit_test.sh` | 0 | RESULT: PASS (other lane's pack — reported, not attributed) |
| 7 | `bash test/packs/sonic_preflight_mutation_proof.sh` | 0 | RESULT: PASS (other lane's pack) |

Failing node ids (NEW reds inside blast radius): none. The only reds are the pre-existing A3 + A9, attributed.

## Sensitivity proof (C5 bar)

(a) Bulk mutation (8 pre-edit artifacts from `a3c10b9ce`): A12, A24, A25, A26, A27, A29, A3, A8, A9 all RED; PASS 25→18. ✓
(b) Old §3 diagram line restored → A25 RED; leg `A25-restore-old-diagram` RED. ✓
(c) Old soul sentence restored → A29 RED; leg `A29-restore-soul-old-rule` RED. ✓
(d) v1.1 spec SUPERSEDED marker dropped → A29 RED; leg `A29-drop-v11-marker` RED. ✓
(e) v1 spec marker dropped → A29 RED; leg `A29-drop-v1-marker` RED. ✓
(f) Negative control (inert mutation, `PRE_EDIT_SHA=<tip>`) → gate RESULT: FAIL, rc 1, L3 reports "harness is INERT". ✓

## Positive control

Tree restored (`git reset --hard`), `git status` clean; `--static` re-run = 25 PASS, FAIL {A3, A9}, byte-identical to the tip run. ✓

## Release evidence (read-only)

- `git ls-remote --tags origin 'refs/tags/v0.32.32*'`: annotated `f7ff0fc5…`, peeled `b13a2362f3e046fa98bfcc3813c599e5f937605f` == tip. ✓
- `git ls-remote origin refs/heads/latest` = `b47351d9f…`; `b13a2362f` is an ancestor. ✓
- Staged release `/home/nea/agents-ensemble/releases/v0.32.32`: `source_commit` = `b13a2362f…`, `scripts_tree_sha256` = `01f76694…2dbe`, 22 scripts files, 0 `__pycache__`/`.pyc`, `retire_stage_trees.sh` = 25827 B, `resource-threshold-response.md` = v1.3.0, baseline = 217 rows. ✓
- Failed-wave record retained: `v0.32.29` (annotated `ab798992d…` → peeled `2d3474541…`) and `v0.32.31` (annotated `9c635a146…`). ✓

## Receipt

- Tip sha tested: `b13a2362f3e046fa98bfcc3813c599e5f937605f` (tag `v0.32.32`)
- Re-dispatch: this IS the re-verify leg — FRESH tester instance on the new tip (wave #1 tester `aa0d5426` not reused).
- NOT-VERIFIABLES: live prompt runtime effect; C2 MALFORMED handling and the C4 grant are prompt-enforced (not code-enforced); the preflight lane's behavioural interaction with the v1.3 prompts; the wrapper's Layer B as a whole; A3 + A9 unlanded; A29 residual (v1 spec §3 disposition string still prescribes the old flow on its face, neutralised by the pointer marker).

Full evidence written to `.agents/tester/RESULTS/sonic-contract-v13-results.md`.
