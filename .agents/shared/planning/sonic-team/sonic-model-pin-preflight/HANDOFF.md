# HANDOFF — sonic-model-pin-preflight

HANDOFF_PATH = .agents/shared/planning/sonic-team/sonic-model-pin-preflight/HANDOFF.md

Integration branch: `feature/sonic-model-pin-preflight` · release tag: `v0.32.30` · integration tip: `56a1eea3852137b680bba590a55aad4d62425475`
Base of the commission: `a3c10b9ce` (origin/latest at intake) · absorbed `origin/latest` `a21b1170c`, then `2d3474541` (v0.32.29), then `5609f62db` (v0.32.31). **Full commission range: `a3c10b9ce..91f99cdbd` — 28 files, +4811/−67.** The on-top-of-v0.32.29 slice `2d3474541..91f99cdbd` is only 13 files (+589/−51) and EXCLUDES the gate, the hook, the developer ceiling and the tester re-pin — all four are ancestors of `2d3474541`, which is exactly why those tags must not be promoted.

**Release evidence — STAGED ONLY, NOT PROMOTED.**
- Tag `v0.32.30` (annotated) -> release tip `56a1eea3852137b680bba590a55aad4d62425475`; `origin/latest` pointed at the same sha at push time.
- 4-WAY SHA EQUAL: `eb6fc8162e49ad05d4671c94bcef68030773fc423fd2c5007f13f5041c37a8a2` — release dir == `dist/` == `manifest.binary_sha256` == sidecar `artifact_sha256`.
- Backend provenance sidecar (`dist/ensemble-prod.build-provenance.json`): git_head `56a1eea38521...`, git_dirty `false`, build_at `2026-12-05T22:14:43Z`, build_tool `pyinstaller:ensemble.spec`, artifact_sha256 `eb6fc816...`.
- FE provenance sidecar (`frontend/dist/frontend/browser/index.html.build-provenance.json`): git_head `56a1eea38521...`, git_dirty `false`, build_at `2026-12-05T22:12:14Z`, build_tool `npm run build:frontend`, artifact_sha256 `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7`; manifest `frontend_tree_sha256` `f991ce6ec940153403f5e08b799808765fab30f570a1f043848c3d0c430a4f60`.
- Manifest: version `v0.32.30`, binary_version `0.32.30`, `rollback_safe=true` — source: the explicit `ENSEMBLE_ROLLBACK_SAFE=1` override, justified by an EMPTY tag-to-tag migration delta (`git diff --name-status v0.32.29 v0.32.30 -- 'daemon/migrations/versions/*.sql'` is empty; no new destructive DDL) — known_schema_gen `20261204_000000_add_chatrooms_uq_system_kind_active.sql`.
- Staged into the live install as `releases/v0.32.30`; **NO flip performed** (`promote.sh` owns `current`). The staged payload's daemon was never started.
- Stage-time validations that passed: the staleness predicate entry-check (`PLUGIN-STALENESS=fresh`), the pipeline-scripts floor/stamp coverage, and the prompt-artifact baseline ("PROMPT-BASELINE: OK — 217 versioned artifact(s) match").

## Files touched across modules

**Module 1 — sonic-pins-pack** (`sonic/model-pin-preflight-m1`, tip `27ef98dc432b91ef9ac38932783dcb1f11d12d65`)
- `agents/sonic-developer/meta.json` — `recursion_limit_multiplier: 7` (M3, the recursion ceiling)
- `agents/sonic-tester/meta.json` — restored to its base bytes (the re-pin is NOT executed; see "What changed")
- `test/packs/sonic_agent_defs_checks.py` — A5 re-pinned (multiplier 7 on coder AND developer), A4 left at `[sonic-llm-pins-v3]`
- `.agents/tester/PACKS.md` — two registry rows (the defs pack re-pin row; the module-2 pack registration row)

**Module 2 — sonic-preflight** (`sonic/model-pin-preflight-m2`, tip `c3b87b32493fbe39da28c423187c31bf9b7b24db`)
- `daemon/services/sonic_preflight.py` — NEW: the gate
- `daemon/services/instance_lifecycle.py` — the hook (one import + one call site, 26 additive lines, no removals)
- `daemon/config.py` — NEW `SonicPreflightConfig` block + the shipped default member map
- `config.yaml` — the matching `sonic_preflight:` block
- `test/packs/sonic_model_preflight_checks.py` — NEW: the checker + the 20-leg mutation matrix
- `test/packs/sonic_model_preflight_unit_test.sh` — NEW: the pack wrapper

**Parallel lane (absorbed, not authored here)** — the sonic contract revision v1.3 landed on `origin/latest` during this commission and was merged in before the cut; its pins coexist with this commission's (`A12` reversal + `A24`-`A27` + its 28 legs in the defs pack; the prompt-artifact baseline regen). The defs pack's self-test at the final tip runs 91 legs RED with 0 VACUOUS.

**Integration-owned**
- `.agents/shared/planning/sonic-team/sonic-model-pin-preflight/HANDOFF.md` — this file
- `CHANGELOG.md`, `daemon/__init__.py`, `pyproject.toml`, `tests/test_api.py`, `uv.lock` — the release bump

## What changed

**1. A member-level provider-permission gate now runs before every sonic spawn** (`daemon/services/sonic_preflight.py`, hooked in `instance_lifecycle.py::spawn_instance` between the model-resolution block and `_build_llm_config` — so before any DB mutation or instance-row write). Three dimensions, all of which must hold:
- **PERMISSION** — the effective model is in `config.llm.allowed_models` and is not a purpose-bound model (the purpose-bound set is READ from the config object, so it cannot drift; `img-gen` and `decision` are purpose-bound even though they sit in the shipped default allowlist).
- **TOOL-PROFILE** — a vision-capable model requires the agent's `image` tool category; `sonic-tester` has none.
- **SERVABILITY** — checked at GROUP-MEMBER level, not alias level (a failover group's behaviour is its worst member). Every member of the serving group is probed DIRECTLY, because a direct member request API-reads that member's resolved upstream; a permission-defective member refuses the spawn BY NAME, with the resolved upstream in the refusal text.

**2. The empty-content trap is handled, and it is measured.** HTTP 200 with EMPTY content is INTERMITTENT on a healthy alias (2 of 5 probes on `coding`; `finish_reason=length` also occurs when reasoning consumes the budget). Empty content is therefore INCONCLUSIVE/DEGRADED — re-probe once, then WARN — and never a refusal on its own. `max_tokens` is floored at 128: at a smaller budget a reasoning model returns an empty body that would look like a failure (measured — this nearly became a fleet-wide false positive).

**2a. The sonic-tester built and landed a SECOND, INDEPENDENT instrument for this gate** — `test/packs/sonic_preflight_mutation_proof.sh` (+`_checks.py`), a different fake provider driving the REAL `SonicPreflightConfig` so the SHIPPED member map is the object under test: 17 legs GREEN, 17/17 counter-mutations RED, 0 VACUOUS. It also re-proved A4's teeth by hand after this commission removed the tester's plant leg (planting `agentic` on the tester => `FAIL A4 sonic-tester.llm_model=agentic expected=coding`). Evidence: `.agents/tester/RESULTS/sonic-model-pin-preflight-results.md`.

**2b. The gate was exercised against the LIVE provider twice, from the merged tree.** `sonic-tester`/`coding` -> PROCEED (4 members; `coding-free` empty content then non-empty on the bounded re-probe). `sonic-leader`/`agentic` -> PROCEED (6 members; `agentic-mini` and `agentic-turbo` each empty content then non-empty; `9router-sonnet` and `opendesign-flash` degraded -> WARN only). No false refusal, and the drift detector named exactly the 10 remaining unmapped catalog ids.

**3. The sonic developer's recursion ceiling rises to 7x** (300 -> 2100 steps), matching `sonic-coder`'s precedent; its own commit, droppable by a single revert.

**4. THE SONIC-TESTER RE-PIN IS PLANNED, NOT DONE — SEQUENCED, NOT CANCELLED.** The tester stays on `coding`; the frozen pin map stays `[sonic-llm-pins-v3]` with `EXPECTED_LLM_MODEL["sonic-tester"] = "coding"`; the A4 leg that planted `coding` on the tester was removed (the pin is unchanged, so that leg is meaningless) and no A4 mutation leg was added. It executes only when EITHER (a) the ZAI Coding Plan wallet is topped up or resets at `2026-12-08T11:43:43Z`, OR (b) the `agentic` group regains at least one healthy backup. Reason it waits: the destination's failover depth is 1 and that one member (`agentic-Main` -> `glm-5.4`) sits on the SAME Coding Plan wallet as the live fault, so the move buys no wallet independence today, while it costs depth (the `coding` group has four healthy default members + the poison-capable backup `coding-free`; the `agentic` group has one + two wallet-dead backups + one disabled). The 2026-12-03 training-gate fault that prompted the re-pin is HISTORICAL AND CLOSED — all 76 hits inside 07:45:45-07:48:13 on 2026-12-03, zero from 2026-12-03 10:55 through 2026-12-05 19:40, with the `coding` alias and the `coding-free` member both serving 200 today — so the re-pin is insurance against a provider re-arm, not a fix for a live fault.

**4b. The v0.32.29 -> v0.32.30 delta on the tester pin is `agentic` -> `coding`.** v0.32.29 carried the re-pin; v0.32.30 reverts it to the base mapping. That revert IS the sanctioned disclose-then-revert-fast exit for an emergency bridge, and the standing POK `model-vocabulary-01-canonical-aliases` is untouched — the NET mapping change against base `a3c10b9ce` is none.

**5. THE FIVE SONIC PINS, AS SHIPPED (census, verified at the tip)**
| agent | llm_model | group serving it | notes |
|---|---|---|---|
| `sonic-leader` | `agentic` | agentic-group | default member `agentic-Main` -> `glm-5.4` (Coding Plan wallet) |
| `sonic-developer` | `agentic` | agentic-group | + `recursion_limit_multiplier: 7` |
| `sonic-coder` | `coding` | coding-group | NOT re-pinned — re-pinning it was not authorized |
| `sonic-reviewer` | `agentic` | agentic-group | |
| `sonic-tester` | `coding` | coding-group | re-pin PLANNED/SEQUENCED — not executed |

**Fleet census (16 BOUND is not 16 POISONED).** `coding` 10: canary, coder, cracker, hacker, sonic-coder, sonic-tester, sweeper, worker (direct) + blueprinter and doc-maintainer (weighted pools). `quick` 6: experiencer, explorer, image-reader, kb-importer, kb-writer (direct) + `watcher` (nested `watchover.snapshot_llm_model` / `builder_llm_model`). `agentic` 4 pinned + 34 unpinned inheriting the global default; `vision` 4 (critic, designer, image-comparator, sketcher). OBSERVED HARM in the retained window: 5 instances — worker x3 + sonic-tester x1 on `coding`, kb-writer x1 on `quick`; the wallet fault's observed casualty is 1 instance (coder). "No observed harm" is not "proven immune".

**6. Member fingerprints (measured by this lane, 2026-12-05 ~19:4x-19:5x UTC, direct member requests)**
| member | resolved upstream | wallet family |
|---|---|---|
| `coding-free`, `coding2`, `quick-main`, `agentic-mini`, `agentic-turbo` | `glm-5.3-flash` | ZAI Coding Plan |
| `agentic-Main` | `glm-5.4` | ZAI Coding Plan (same wallet) |
| `coding3` | `hy4-flash` | different provider |
| `coding4` | `MiniMax-M3.1-Flash` | MiniMax |
| `agentic-go` | `deepseek-v4.1-flash` | opencode-go gateway |
| `9router-sonnet`, `opendesign-flash` | — | their OWN wallets, 502 `insufficient_balance` (generic message, distinct from the Coding Plan text) |

**A member's resolved upstream is NOT STABLE across requests — this table is a SNAPSHOT.** Measured on live data: `coding2` resolved to `glm-5.3-flash` on one probe and to `MiniMax-M3.1-Flash` (a different wallet family) on another. The gate caught exactly that as a stale annotation and warned — INFORMATION ONLY, the verdict unchanged. That is why the recorded annotation can never gate a verdict: only the LIVE probe does.

## What is UNTESTED

- **The daemon-boot path with the gate armed.** No daemon was booted with the gate ON; the gate was exercised in-process (the pack) and against the live provider from the merged tree, but not through a live `spawn_instance` call from a booted daemon.
- **The `config.yaml` member-map override end-to-end.** Only the shipped default map and the ENV-over-YAML scalar precedence were exercised; an operator's custom member map was not driven through the YAML path.
- **A live spawn refusal.** The gate's REFUSE path is proven by the pack's fake provider and by counter-mutation, but no live refusal was induced (the live members are currently healthy or degraded, never permission-defective).
- **The live HTTP probe path WAS exercised against the real provider** (twice, by the integration owner, from the merged tree: 21.3 s and 15.7 s for the `coding` group, 6.1 s and 19.1 s for the `agentic` group) — so this seam is CLOSED, not open. What remains unexercised is only the daemon-boot path above.
- **The two members added to the `agentic` group (`agentic-mini`, `agentic-turbo`) are mapped on an INFERENCE tier** — response-body upstream fingerprints plus error provenance, NOT a store read. Their MEMBERSHIP in that group carries the same tier. The definitive read needs the proxy's credential metadata (OAuth-gated) or a pod-direct store dump.
- **The staged release payload was built and staged but never promoted** — no promote, no live-install flip, and the staged payload's daemon was never started.
- **The defs pack's static layer is RED at every tip** (below) — a green run was never achieved for that layer, so "the pack is green" cannot be claimed for it.
- Module 1's own scope: no live daemon boot/spawn with the new ceiling; no whole-repo suite (scoped pack + terminology pins only).

## Known risks

1. **The member map is operator belief, not authority — and the gate's coverage of the `agentic` group was a MEASURED HOLE until this release closed it.** Group membership is unreadable from every public surface: the public model catalog (27 ids) is NOT scope-filtered (three different tokens return identical id sets), no member-identifying header is returned on a group response, and the admin model API is OAuth-gated. A member added to the proxy AFTER the map was written is invisible to the check. The boot drift detector names what it cannot place (it reported 12 unmapped catalog ids; two of them — `agentic-mini`, `agentic-turbo` — are `agentic`-group members on the SAME Coding Plan wallet, and are now mapped). The USER-OWNED completion is a read-scoped proxy read (or a public membership endpoint), which would make the map provably current instead of merely loud.
2. **"Degraded => WARN only" is a PRE-FLIGHT POLICY, NOT A RUNTIME GUARANTEE.** A member still killed a turn on 2026-12-04 14:59:38 (instance `775569b9`, coder on `coding`, `[code=insufficient_balance]`), with the same terminal, non-retryable shape as the training gate: provider error -> "Non-retryable API error" -> "Unexpected error after retries" -> `task_failed` -> the instance is finalized FAILED and the in-flight work in that turn is lost. **ATTRIBUTION CORRECTED:** that death is caught by the gate's DEFAULT-member REFUSE branch (the `coding` group's default pool is ZAI-backed and the wallet was exhausted), so it illustrates the RUNTIME gap — a turn dying at first token because no gate was armed — and NOT the WARN-only gap. The WARN-only gap is the narrower, different case: a degraded BACKUP the group cannot fail over to at runtime.
3. **The gate fails CLOSED on an unhealthy DEFAULT member — so a provider outage or an exhausted wallet becomes a spawn-time refusal for every agent whose serving group's DEFAULT is the failing member**, instead of a mid-turn death. That is the intended trade (loud at spawn time, not dead at first token), and the operator lever is the kill-switch (`sonic_preflight.enabled: false`). **DISCLOSED OVER-REFUSAL — a real cost, not a hypothetical:** `member_failure_action` justifies the refusal with "the group cannot serve", which is FALSE for a multi-default group. The `coding` group has THREE default-pool members (`coding2` ZAI, `coding3` hy4, `coding4` MiniMax — the latter two wallet-independent), yet an unhealthy `coding2` ALONE refuses the spawn even though `coding3`/`coding4` could serve. So a ZAI wallet outage refuses every `coding`-alias spawn (10 agents) that the group could actually have served. The map models one `default_member` per group while the proxy's default pool is wider; closing that means modelling the default POOL, which is a product change and is therefore NOT made in this artifact-only pass.
4. **The live fault is USER-OWNED and is a BILLING STOP, not a rate limit:** the ZAI Coding Plan wallet (`pkg/providers/factory.go:69`, `api.z.ai/api/coding/paas/v4`) has a HARD CAP on balance — "Coding Plan quota is exhausted and wallet balance is insufficient ... quota resets at 2026-12-08T11:43:43Z; this does not replenish your wallet" — non-retryable, recurring (2026-11-05, 2026-11-12 anomaly `15daba64`, 2026-12-04). Only a top-up fixes it.
5. **CORRECTED — the `agentic` destination DOES have a wallet-independent healthy member, so the "depth-1 / buys no wallet independence" rationale is FALSIFIED as originally stated.** Measured asymmetry of wallet-INDEPENDENT healthy members per group: `coding` **2** (`coding3` -> `hy4-flash`, `coding4` -> `MiniMax-M3.1-Flash`), `agentic` **1** (`agentic-go` -> `deepseek-v4.1-flash`, opencode-go gateway — a DIFFERENT provider, probed clean in both live runs), `quick` **0 CONFIRMED** (membership unreadable). The `agentic` group's GLM membership (`agentic-Main`, `agentic-mini`, `agentic-turbo`) is indeed all on the Coding Plan wallet and its other backups are dead of their own wallets — but `agentic-go` is a healthy, wallet-independent member on a DIFFERENT model, and what is UNMEASURED is whether that model suits the tester role. **Consequence for the sequencing:** condition (b) ("the `agentic` group regains at least one healthy backup") is ARGUABLY MET on a different model. The re-pin stays PLANNED and un-executed because the ruling is the Emperor's, not this lane's — this correction records the fact and does NOT re-open the re-pin.
6. **The defs pack's static layer is RED AT BASE and RED AT THIS TIP on exactly two legs — `A3` and `A9`** (pre-existing, documented in `PACKS.md`): `A3` = `sonic-leader`'s `room` allow entry was never re-pinned into `FROZEN_TOOLS`; `A9` = the fence base `3f45cd6dd` predates the branch base. They were NOT fixed and NOT weakened by this commission (fixing them means re-pinning another lane's frozen grant and moving another lane's fence base). Consequence: the registered wrapper exits 1 at every tip, on those two legs alone. This commission's own legs (`A4`, `A5`) are green and mutation-proven, and the failing set is byte-identical to base. FOLLOW-UP: a one-line commission to re-pin `room` and move the `A9` base would turn that pack green.
7. **The recorded per-member upstream annotation can be stale, and the gate says so.** Measured live: `coding2` served a different upstream family than the map records. The gate warns and keeps the live probe as the only verdict input (leg L17 pins that), but an operator reading the map must treat it as a dated snapshot, not a current truth.
8. **Per-spawn cost.** A cold check probes every member of the serving group (plus one bounded re-probe per empty-content member) and may fetch the public catalog once per 300 s; the whole check is bounded by a 30 s deadline and fails closed with `preflight-deadline` rather than hanging a spawn. The negative cache (60 s) can only ever short-circuit a FAIL, never serve a PASS as a verdict — the cold path always wins.
9. **PROMOTION HAZARD — BOTH `v0.32.28` AND `v0.32.29` CARRY THE TESTER RE-PIN AND MUST NEVER BE PROMOTED.** Verified at the tags: `v0.32.28` -> `4d173f652` and `v0.32.29` -> `2d3474541` both ship `agents/sonic-tester/meta.json` with `llm_model = "agentic"` (the re-pin the Emperor sequenced away). `v0.32.30` -> `56a1eea38` is THIS commission's release and reverts the tester to `coding`. `origin/latest` has since moved to `5609f62db` (`v0.32.31`, tagged `9c635a14`, with a staged release dir at the live install) — the v1.3 lane's re-dispatch, which also carries `coding`. **The choice of promotion candidate is the Emperor's; a promoter must not select `v0.32.28` or `v0.32.29`.** The correction lands in this document and in the CHANGELOG, never in a tag.
10. **THE STANDING POK IS UNTOUCHED.** POK `model-vocabulary-01-canonical-aliases` (Emperor 2026-11-23) says "per-agent mapping is intentional — never change an agent's model as workaround ... emergency bridges: disclose + revert fast". This release changes NO agent's model: the re-pin is planned, not executed, and the `recursion_limit_multiplier` is a step-quota, not a mapping. No override was needed and none is recorded.

11. **THE VERIFICATION FRAME WAS PARTIAL — the record must state the instrument's reach.** The reviewer's frame was the 13-file slice `2d3474541..91f99cdbd` (+589/−51). It did NOT see, **as diffs**: `daemon/services/instance_lifecycle.py` (**THE HOOK**), `agents/sonic-developer/meta.json` (the M3 ceiling), `test/packs/sonic_model_preflight_unit_test.sh`, `test/packs/sonic_agent_defs_unit_test.sh`, `agents/.prompt-artifacts.sha256`, and 11 files of the absorbed v1.3 contract lane (that lane's own work, with its own verification). It read the hook and the developer meta **at the tip**, but never as changes. The tester's base-comparison **was** widened to the full range `a3c10b9ce..91f99cdbd` — **28 files, +4811/−67, the figure for this commission** (a "30 files / +5404" figure that appeared in earlier messages was measured against the MOVED tip `5609f62db` and is stale) — and every comparison was based on `a3c10b9ce`; but its instruments are **13 SCOPED packs/legs**: they exercise the gate's BEHAVIOUR at the tip, and are not a line-level review of the uncovered set. **Consequence, stated plainly: the ~15 uncovered files were NOT diff-reviewed by this commission's verification wave.** The re-verification wave runs the FULL range `a3c10b9ce..<new tip>`; until then this is a named limitation, not a settled whole.

**USER-OWNED (proxy-side; unfixable in this repo — the repo guard fails loudly, it does not repair the proxy):**
1. The OpenCode Console privacy toggle "Allow paid endpoints that train on request data" (`https://opencode.ai/console/org_01M76PPR38ZKX6G04B17Z5B0RA/settings/privacy#training`) — the killer of the 2026-12-03 turns (tasks 56753, 56768 and five sibling instances). The gate does not fix it; it fails loudly instead of letting the spawn die at first token.
2. The deprecated `coding-free` proxy row (POK-documented; ~210 deprecation errors/day — PROXY-SIDE, and NOT observable in the daemon logs: all 11 `deprecat` lines in the retained 5-day window are `daemon.checkpoint_metrics` metric-alias warnings, zero provider/model deprecation errors).
3. Proxy group hygiene: opencode-backed backup members (`coding-free`, `coding-free2`, `agentic-go`) in the coding/quick/agentic groups.
4. The ZAI Coding Plan wallet top-up (hard cap, resets 2026-12-08T11:43:43Z).
5. The constraint: the proxy's model-detail API is OAuth-gated, so the ensemble cannot read a member->provider map; the pre-flight probes behaviorally instead, and a read-scoped token for the admin endpoint would close the enumeration gap.
6. **The release set, stated as facts — this lane names NO candidate.** `v0.32.28` (annotated `c7e5484b3` -> `4d173f652`) is **TAG-ONLY** — no release dir at the live install; `v0.32.29` (`2d3474541`) has been **retired from `releases/`**; **BOTH carry the tester re-pin and must never be promoted nor re-cut.** `v0.32.30` (`56a1eea38`) is THIS commission's release and reverts the tester to `coding`. `v0.32.31` (`5609f62db`, tagged `9c635a14`) is the v1.3 lane's re-dispatch, **IS staged** at the live install, and also carries `coding`. **The candidate choice is the Emperor's ceremony; this lane names none.**

## How to verify

```sh
# 1. the gate's own pack (20 legs GREEN, 20 counter-mutations RED) - the spine
cd $WT && timeout 900 bash test/packs/sonic_model_preflight_unit_test.sh      # -> RESULT: PASS

# 1b. the sonic-tester's INDEPENDENT instrument (a different fake provider; the REAL shipped member map)
cd $WT && timeout 900 bash test/packs/sonic_preflight_mutation_proof.sh   # -> PASS 17 legs / 17 mutations

# 2. the defs pack: self-test green; the STATIC layer is RED on A3+A9 by design
python3 test/packs/sonic_agent_defs_checks.py --self-test                    # -> SELF-TEST: PASS (91 legs RED, 0 VACUOUS at the final tip: 66 from this commission + the parallel v1.3 lane's legs)
python3 test/packs/sonic_agent_defs_checks.py --static                       # -> CHECKS: FAIL, failing set EXACTLY {A3, A9}

# 3. the spawn-path regression selection (the gate's integration seam)
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
    -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DB_DSN \
    ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
    .venv/bin/python -m pytest tests/unit -k "spawn or lifecycle" -q -p no:randomly --timeout=300
#    -> 16 failed / 906 passed / 40 skipped, the SAME set as base a3c10b9ce (measured at the tip twice and at base once)

# 4. the pins and the ceiling
grep -n '"llm_model"' agents/sonic-*/meta.json            # tester=coding coder=coding leader/developer/reviewer=agentic
grep -n 'recursion_limit_multiplier' agents/sonic-developer/meta.json   # -> 7

# 5. the hook placement
grep -n 'run_sonic_preflight\|_build_llm_config(override_model' daemon/services/instance_lifecycle.py
#    -> the gate call MUST precede the _build_llm_config call

# 6. the release
git ls-remote --tags origin refs/tags/v0.32.30 refs/tags/v0.32.30^{}        # the annotated object AND the peeled ref
sha256sum $INSTALL_DIR/releases/v0.32.30/ensemble-prod $WT/dist/ensemble-prod   # must equal the manifest + sidecar value
```

## Bash-raises used

none — every foreground command stayed inside the 600 s default. The long steps went to background processes rather than blocking calls: the PyInstaller/FE build and `uv sync` (`proc`), the two full `pytest tests/unit -k "spawn or lifecycle"` selections (base comparison and tip re-run, `proc`, ~6.5 min each), and `npm ci` in the stage tree (`proc`).

## Complexity self-assessment

**medium** — the verdict I assessed at plan-open (before dispatch) and it stands unchanged; no handover was raised and no override was recorded. Basis: module 1 was two one-line meta edits plus a frozen-pack re-pin; module 2 was one new service module plus a surgical hook in a contended file plus config plus a mutation-proven pack. The mid-course corrections (the measured C1/C2/C3 changes to the pass criterion and the member instrument, the declined-then-sequenced re-pin, and the map-hole closure) were absorbed inside the medium band; none of them changed the file partition, which stayed disjoint by construction.
