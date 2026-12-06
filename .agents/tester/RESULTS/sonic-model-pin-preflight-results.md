# RESULTS — commission `sonic-model-pin-preflight` (sonic-tester, integration verification)

**Verdict: `TEST: PASS`**

| field | value |
|---|---|
| commission | `sonic-model-pin-preflight` |
| merged tip tested | `91f99cdbd9347d8039cb414901ff58395945d47d` (== `origin/latest`) |
| tip parent (release tag target) | `56a1eea3852137b680bba590a55aad4d62425475` (`v0.32.30`) |
| commission base (for base-comparison) | `a3c10b9ce50d90539dea7164892cefa4c6a78fe9` |
| tester worktree | `/home/nea/ensemble-src-wt-sonic-tester-preflight` (detached @ `91f99cdbd`) |
| base worktree | `/home/nea/ensemble-src-wt-sonic-tester-preflight-base` (detached @ `a3c10b9ce`) |
| date | 2026-12-06 (UTC+07 lane) |
| handoff read from | `git -C /home/nea/ensemble-src show origin/latest:.agents/shared/planning/sonic-team/sonic-model-pin-preflight/HANDOFF.md` (145 lines, 7/7 `##` headers) |

**Environment hygiene (every leg).** Per-variable `POSTGRES_*` scrub (NEVER the `env -u POSTGRES_*` glob form — bash does not glob env names, so that idiom is a silent no-op); `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned EXPLICITLY; `PYTHONDONTWRITEBYTECODE=1`; no live-install contact; no daemon boot; no network (a tripwire over `sonic_preflight.httpx` raises on any attribute access); the canonical checkout `/home/nea/ensemble-src` was NOT used (stale detached `bf4bfde6e`, dirty) and no other lane's worktree was touched.

---

## ⚠️ BLAST-RADIUS CORRECTION — the stated DIFF RANGE under-states the change

The dispatch stated the commission's integrated delta as base `2d3474541` → `91f99cdbd` = **13 files, +589/−51**. **That range is only the LAST merge window.** Measured:

```
$ git merge-base --is-ancestor a3c10b9ce 2d3474541 && echo YES
YES
$ git log --oneline a3c10b9ce..2d3474541 -- daemon/services/sonic_preflight.py
c4b58240a fix(sonic): measured corrections C1-C3 to the pre-flight pass criterion
f330690f9 feat(sonic): pre-flight provider-permission gate before every sonic spawn
$ git diff --stat a3c10b9ce..91f99cdbd | tail -1
 28 files changed, 4811 insertions(+), 67 deletions(-)
```

`2d3474541` (the `v0.32.29` release) ALREADY contains the gate module, the `spawn_instance` hook, the developer recursion ceiling AND the tester **re-pin** (`sonic-tester` → `agentic`). The merged tip `91f99cdbd` carries the map-hole closure (`agentic-mini`/`agentic-turbo`), the annotation-drift warning, the re-pin **REVERTED** back to `coding`, the deleted A4 tester leg, and the HANDOFF. The **full** commission delta vs its stated base `a3c10b9ce` is **28 files, +4811/−67**.

**Action taken:** the selection was WIDENED to the full commission delta (`a3c10b9ce..91f99cdbd`) and every base comparison below is against `a3c10b9ce`.

---

## 1. The spine — the commission's own pack (20 legs GREEN / 20 counter-mutations RED)

**Command** (from the tester worktree root; the worktree has no `.venv` of its own, so the canonical venv runs it while `daemon` resolves from the CWD):

```
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT DATABASE_URL ENSEMBLE_DB_DSN IMAGE_GEN_MODEL
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1
timeout 900 bash test/packs/sonic_model_preflight_unit_test.sh
```

**Actual output (base run — every leg green):**

```
RESULT: PASS — 20 legs green
LEG L1  training-gate on a member refuses, naming agent+model+member   RED    reason=member-permission-defect member=coding-free  [OK]
LEG L2  vision pinned for sonic-tester (a model for a DIFFERENT role)  RED    reason=tool-profile member=vision  [OK]
LEG L3  provider permits the model, the agent's tool profile does not  RED    reason=tool-profile member=vision2  [OK]
LEG L4  a warm-cache PASS never settles the verdict (the cold path wins) RED    reason=member-permission-defect member=coding-free  [OK]
LEG L5  a healthy agentic group passes                                 GREEN  probes=['agentic-Main', 'agentic-go', 'agentic-mini', 'agentic-turbo', '9router-sonnet', 'opendesign-flash']  [OK]
LEG L6  a non-sonic agent is skipped (NO probe)                        SKIPPED reason=agent-outside-configured-set probes=[]  [OK]
LEG L7  the kill-switch off skips the check (NO probe)                 SKIPPED reason=kill-switch-off probes=[]  [OK]
LEG L8  a poisoned member refuses even when the alias probe samples clean RED    reason=member-permission-defect member=coding-free  [OK]
LEG L9  a degraded BACKUP member warns but does NOT refuse             GREEN  probes=['agentic-Main', 'agentic-go', 'agentic-mini', 'agentic-turbo', '9router-sonnet', 'opendesign-flash']  [OK]
LEG L10 a purpose-bound model is refused (wrong role)                  RED    reason=purpose-bound member=vision  [OK]
LEG L11 a model outside allowed_models is refused                      RED    reason=not-allowed member=ultimate-tuyen  [OK]
LEG L12 an alias with NO member-map entry fails closed                 RED    reason=enumeration-unavailable member=ultimate-ha  [OK]
LEG L13 the overall pre-flight deadline fails closed                   RED    reason=preflight-deadline member=agentic-Main  [OK]
LEG L14 member-map drift vs the public catalog is LOUD                 GREEN  probes=[]  [OK]
LEG L15 a member returning 200 + EMPTY content is NOT refused (C1)     GREEN  probes=['agentic-Main', 'agentic-Main', 'agentic-go', 'agentic-mini', 'agentic-turbo', '9router-sonnet', 'opendesign-flash']  [OK]
LEG L16 the refusal names the member AND its resolved upstream (C2)    RED    reason=member-degraded member=agentic-Main  [OK]
LEG L17 the RECORDED upstream annotation never substitutes for the live probe RED    reason=member-permission-defect member=coding2  [OK]
LEG L18 the agentic group COVERS the two inferred members              GREEN  probes=[]  [OK]
LEG L19 a permission-defective INFERRED member refuses by name         RED    reason=member-permission-defect member=agentic-mini  [OK]
LEG H1  the hook sits between model resolution and _build_llm_config   GREEN  probes=[]  [OK]
```

**Actual output (counter-mutation matrix) — every leg RED, ZERO VACUOUS:**

```
MUTATION L1: RED (mutated run exited 1 as required)
MUTATION L2: RED (mutated run exited 1 as required)
MUTATION L3: RED (mutated run exited 1 as required)
MUTATION L4: RED (mutated run exited 1 as required)
MUTATION L5: RED (mutated run exited 1 as required)
MUTATION L6: RED (mutated run exited 1 as required)
MUTATION L7: RED (mutated run exited 1 as required)
MUTATION L8: RED (mutated run exited 1 as required)
MUTATION L9: RED (mutated run exited 1 as required)
MUTATION L10: RED (mutated run exited 1 as required)
MUTATION L11: RED (mutated run exited 1 as required)
MUTATION L12: RED (mutated run exited 1 as required)
MUTATION L13: RED (mutated run exited 1 as required)
MUTATION L14: RED (mutated run exited 1 as required)
MUTATION L15: RED (mutated run exited 1 as required)
MUTATION L16: RED (mutated run exited 1 as required)
MUTATION L17: RED (mutated run exited 1 as required)
MUTATION L18: RED (mutated run exited 1 as required)
MUTATION L19: RED (mutated run exited 1 as required)
MUTATION H1: RED (mutated run exited 1 as required)

RESULT: PASS
PACK_EXIT_CODE=0
```

**VACUOUS count: 0** (`grep -c 'VACUOUS' /tmp/sonic-preflight-pack-run2.log` → `0`).

**Non-vacuity independently re-proved** (not merely trusted): each mutated run was re-read to confirm it broke ITS OWN leg, not some other one. Verbatim samples:

```
LEG L1  ...  MUTATED-RED  (the counter-mutation broke the leg: L1 expected verdict 'red', got 'green' (message=''))
LEG L4  ...  MUTATED-RED  (the counter-mutation broke the leg: L4 expected refusal reason 'member-permission-defect', got 'cached-pass' ...)
LEG L14 ...  MUTATED-RED  (the counter-mutation broke the leg: L14 the drift detector did not name EXACTLY the unmapped catalog ids:
               expected ['9router-hydro', '9router-pool', 'deepseek', 'grok-latest', 'minimax-fast', 'title',
               'title-openrouter', 'ultimate-ha', 'ultimate-kha', 'ultimate-tuyen'], got [] ...)
LEG L18 ...  MUTATED-RED  (the counter-mutation broke the leg: L18 the agentic group does not cover 'agentic-mini':
               ['agentic-Main', 'agentic-go', '9router-sonnet', 'opendesign-flash', 'coding-free2'])
```

---

## 2. THE GATE'S MUTATION-PROOF — an INDEPENDENT instrument (17 legs / 17 counter-mutations)

The dispatch asked for the seven failure shapes to be planted and proven. A pack that grades itself is not evidence, so the tester built a **second, independent** pack that shares **NO helper** with the commission's: a different fake provider, a different config construction (the **REAL** `daemon.config.SonicPreflightConfig`, so the **SHIPPED** member map is the object under test), and its own network tripwire.

**New pack** (registered in `.agents/tester/PACKS.md`, one row, tagged sonic):
`test/packs/sonic_preflight_mutation_proof.sh` + `test/packs/sonic_preflight_mutation_proof_checks.py`

**Command:**

```
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT DATABASE_URL ENSEMBLE_DB_DSN IMAGE_GEN_MODEL
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1
timeout 900 bash test/packs/sonic_preflight_mutation_proof.sh
```

**Actual output (base run — every leg green):**

```
LEG P1  GREEN  a permission-defective member refuses, naming the MEMBER + LIVE upstream
LEG P1b GREEN  a training-gate body returned with HTTP 200 STILL refuses
LEG P2  GREEN  a degraded BACKUP member warns and NEVER refuses
LEG P2b GREEN  an unhealthy DEFAULT member refuses
LEG P3  GREEN  HTTP 200 + EMPTY content is INCONCLUSIVE: re-probed ONCE, WARN, never a refusal
LEG P4  GREEN  the probe budget floor (>=128) is structural — a smaller budget false-positives
LEG P5  GREEN  a warm cached PASS never settles the verdict (the cold path wins)
LEG P6  GREEN  a member added to the proxy AFTER the map was written is NAMED (UNMAPPED)
LEG P6b GREEN  a mapped member ABSENT from the catalog is named STALE
LEG P7  GREEN  a purpose-bound model (a DIFFERENT role) is refused
LEG P8  GREEN  a model the provider permits but the tool-profile forbids is refused
LEG P9  GREEN  a model outside allowed_models is refused
LEG P10 GREEN  the hook precedes _build_llm_config and every instance-row write
LEG P11 GREEN  the operator kill-switch skips the gate entirely (NO probe)
LEG P12 GREEN  a DISABLED member is never probed
LEG P13 GREEN  the refusal message shape is frozen
LEG P14 GREEN  the SHIPPED member map is the one under test
RESULT: PASS — 17 legs green
```

**Actual output (counter-mutation matrix) — every leg RED, ZERO VACUOUS:**

```
MUTATION P1: RED (mutated run exited 1 as required)
MUTATION P1b: RED (mutated run exited 1 as required)
MUTATION P2: RED (mutated run exited 1 as required)
MUTATION P2b: RED (mutated run exited 1 as required)
MUTATION P3: RED (mutated run exited 1 as required)
MUTATION P4: RED (mutated run exited 1 as required)
MUTATION P5: RED (mutated run exited 1 as required)
MUTATION P6: RED (mutated run exited 1 as required)
MUTATION P6b: RED (mutated run exited 1 as required)
MUTATION P7: RED (mutated run exited 1 as required)
MUTATION P8: RED (mutated run exited 1 as required)
MUTATION P9: RED (mutated run exited 1 as required)
MUTATION P10: RED (mutated run exited 1 as required)
MUTATION P11: RED (mutated run exited 1 as required)
MUTATION P12: RED (mutated run exited 1 as required)
MUTATION P13: RED (mutated run exited 1 as required)
MUTATION P14: RED (mutated run exited 1 as required)
RESULT: PASS
PROOF_PACK_EXIT=0
```

**Mapping of the seven shapes the dispatch named → the leg that proves them:**

| dispatch shape | leg | what was proven |
|---|---|---|
| (a) PERMISSION-DEFECTIVE member ⇒ REFUSED, naming the MEMBER + resolved upstream | **P1** (+**P1b** for HTTP 200) | the refusal is `reason=member-permission-defect`, `member=coding3` (the MEMBER, not the alias), and the detail carries the **live** `resolved_upstream=glm-5.3-flash`; the string `coding-group` is asserted **absent** from the refusal |
| (b) DEGRADED backup ⇒ WARN only, NO refusal | **P2** | the spawn is ALLOWED; a warning naming `coding3` is present; no `SonicPreflightError` raised |
| (c) UNHEALTHY DEFAULT member ⇒ REFUSE | **P2b** | `reason=member-degraded`, `member=coding2` (the default member) |
| (d) HTTP 200 + EMPTY ⇒ INCONCLUSIVE ⇒ re-probe once ⇒ WARN, never a refusal | **P3** | each empty member is probed **exactly 2×** (1 + one bounded re-probe), the report carries an `INCONCLUSIVE` warning, and the spawn is ALLOWED |
| (d) probe with ≥128; a smaller budget would false-positive | **P4** | the config class **rejects** `probe_max_tokens=8` outright; `resolve_probe_max_tokens` floors a hand-built raw value to 128; every probe call used `max_tokens ≥ 128`; and a simulated reasoning member **does** return empty content at budget 8 — so the floor is load-bearing, not decorative |
| (e) warm cache must NEVER serve a PASS as a verdict | **P5** | a planted cached **PASS** (`ok=True`) is ignored — the cold path still probed and still REFUSED on `coding3`; separately, a cached **FAIL** *does* fail-fast (the probe count drops to 0), so the rule is "a cached PASS may never settle", not "the cache is broken" |
| (f) a member added AFTER the map was written ⇒ drift detector NAMES it | **P6** (+**P6b** for STALE) | `coding-brand-new-2026-12-06` is named with the `UNMAPPED` label; `coding2`/`coding3` are named with the `STALE` label. NOTE: the drift names are emitted to the **LOG**, not to `report.warnings` — asserting on the wrong surface is how a test proves nothing, so the leg captures the logger surface |
| (g) DIFFERENT role / purpose-bound, and provider-permits-but-tool-profile-does-not ⇒ REFUSED with the right slug | **P7**, **P8** (+**P9**) | `reason=purpose-bound` for `quick`; `reason=tool-profile` for `vision` on an agent with no `image` category — and the tool-profile refusal made **no provider probe** at all (a permission decision must not cost a network call) |

---

## 3. The defs pack — self-test green, static layer RED on exactly {A3, A9} (PRE-EXISTING, byte-identical to base)

**Commands (tip `91f99cdbd`):**

```
python3 test/packs/sonic_agent_defs_checks.py --self-test
python3 test/packs/sonic_agent_defs_checks.py --static
```

**Actual output (`--self-test`, tip):**

```
  RED    A23-audience-drop: FAIL A23 DEFAULT_AUDIENCE_SETS['operation'] actual=['ari', 'devops', 'leader', 'sonic-leader'] expec
SELF-TEST: PASS
CHECKS: PASS
```

Leg tallies: **tip = 91 RED / 26 GREEN fixture legs / 0 VACUOUS**. **base `a3c10b9ce` = 64 RED / 22 GREEN / 0 VACUOUS** (same command in the base worktree → `SELF-TEST: PASS`, `CHECKS: PASS`). The commission **added 27 mutation legs** (64 → 91), none vacuous.

**Actual output (`--static`, tip):**

```
FAIL A3 allow/deny drift: sonic-leader allow actual=[...] expected=[...]
FAIL A9 unexpected agents/ edit: ['agents/approver/meta.json', ...]
PASS A1 ... PASS A27   (27 PASS lines)
CHECKS: FAIL
```

**PROVENANCE — the failing set is byte-identical to base, and this commission neither fixed nor weakened it:**

```
$ grep '^FAIL' /tmp/defs-static-tip.txt  > /tmp/f-tip.txt
$ grep '^FAIL' /tmp/defs-static-base.txt > /tmp/f-base.txt
$ wc -c /tmp/f-tip.txt /tmp/f-base.txt
 2199 /tmp/f-tip.txt
 2199 /tmp/f-base.txt
$ cmp -s /tmp/f-base.txt /tmp/f-tip.txt && echo "BYTE-IDENTICAL: YES"
BYTE-IDENTICAL: YES
$ grep -o '^FAIL A[0-9]*' /tmp/defs-static-tip.txt | sort
FAIL A3
FAIL A9
$ grep -o '^FAIL A[0-9]*' /tmp/defs-static-base.txt | sort
FAIL A3
FAIL A9
```

The FULL static outputs differ **only** in the PASS-line descriptions of checks the commission added/re-pinned (A5 wording, A12 wording, and the new A24–A27 lines) — the two FAIL lines are byte-for-byte identical:

```
$ diff /tmp/defs-static-base.txt /tmp/defs-static-tip.txt
6c6
< PASS A5 (multiplier 7 coder-only)
---
> PASS A5 (multiplier 7 on coder + developer; absent on leader/reviewer/tester)
11c11
< PASS A12 (developer never-experience boundary pinned in 3 artifacts)
---
> PASS A12 (v1.3 C4 knowledge-write contract pinned BOTH directions ...)
22a23,26
> PASS A24 (...)  PASS A25 (...)  PASS A26 (...)  PASS A27 (...)
```

**The pack is therefore NOT green — it is RED on exactly {A3, A9}, both PRE-EXISTING at base `a3c10b9ce`, and is reported as such.** (A3 = `sonic-leader`'s `room` allow entry never re-pinned into `FROZEN_TOOLS`; A9 = the fence base `3f45cd6dd` predates the lane base. Both are another commission's frozen grant / another lane's fence base — out of this commission's scope, NOT fixed and NOT weakened here.)

### 3b. A4 enforcement for the tester — re-proved independently (its dedicated plant leg was DELETED)

The commission deleted the `A4-tester-model-coding` counter-mutation leg ("the pin is unchanged, so that leg is meaningless"). That deletion removes the only plant that would prove A4 has teeth **for the tester specifically**, so the tester pin was re-proved by hand: plant `agentic` on the tester → the static layer must go RED on A4 → restore.

```
$ cp agents/sonic-tester/meta.json /tmp/tester-meta.bak
$ sed -i 's/"llm_model": "coding"/"llm_model": "agentic"/' agents/sonic-tester/meta.json
$ python3 test/packs/sonic_agent_defs_checks.py --static
FAIL A3 allow/deny drift: ...
FAIL A4 sonic-tester.llm_model=agentic expected=coding
FAIL A9 unexpected agents/ edit: ...
CHECKS: FAIL
$ cp /tmp/tester-meta.bak agents/sonic-tester/meta.json
$ sha256sum agents/sonic-tester/meta.json
57e0b1e4b4a599696ef4191d848fbaab9eb0351799a8c91572e0aa4f64cdd932  agents/sonic-tester/meta.json
$ python3 test/packs/sonic_agent_defs_checks.py --static
FAIL A3 ...
FAIL A9 ...
CHECKS: FAIL
```

**A4 is live for the tester** (`FAIL A4 sonic-tester.llm_model=agentic expected=coding`), the tree was restored byte-exactly (sha256 back to the base value), and the failing set returned to exactly {A3, A9}. The static layer's `a4_llm_model` iterates all five agents against `EXPECTED_LLM_MODEL` (`sonic-tester: "coding"`), so the pin is enforced even though the dedicated plant leg was removed.

---

## 4. Spawn-path regression — the SAME set as base (no new failure)

**Command (tip, then base — identical invocation, per-variable scrub):**

```
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
    -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DB_DSN \
    ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
    /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit -k "spawn or lifecycle" -q -p no:randomly --timeout=300
```

**Actual output — TIP `91f99cdbd`:**

```
16 failed, 906 passed, 40 skipped, 31355 deselected, 4 warnings in 422.55s (0:07:02)
```

**Actual output — BASE `a3c10b9ce`:**

```
16 failed, 906 passed, 40 skipped, 31355 deselected, 4 warnings in 425.05s (0:07:05)
```

**The failing NODE-ID SET is byte-identical (pytest's own `lastfailed` cache, both worktrees):**

```
$ cmp -s $TIP/.pytest_cache/v/cache/lastfailed $BASE/.pytest_cache/v/cache/lastfailed && echo "BYTE-IDENTICAL: YES"
BYTE-IDENTICAL: YES
```

The 16 failing node ids (identical at tip and base):

```
tests/unit/services/test_bash_spawn_reaper.py::TestHardGuards::test_ladder_fires_for_gate_passing_row
tests/unit/services/test_bash_spawn_reaper.py::TestSweepRows::test_killed_row_closed_with_lane_label
tests/unit/services/test_bash_spawn_reaper.py::TestShutdownSweepService::test_self_owned_current_boot_row_swept
tests/unit/services/test_bash_spawn_reaper_boot.py::TestBootReconcileLeg::test_m5_previous_boot_burner_killed
tests/unit/test_governor_recursion_guard.py::TestLifecycleGovernorChainGuard::test_legit_leader_governor_councilors_passes
tests/unit/test_governor_recursion_guard.py::TestLifecycleGovernorChainGuard::test_root_position_governor_spawn_allowed
tests/unit/test_governor_recursion_guard.py::TestLifecycleGovernorChainGuard::test_k_zero_disables_guard
tests/unit/test_governor_recursion_guard.py::TestLifecycleGovernorChainGuard::test_kill_switch_env_zero_disables
tests/unit/test_governor_recursion_guard.py::TestChildRequestTemplateFix::test_convene_council_message_names_spawn_councilor
tests/unit/test_governor_recursion_guard.py::TestChildRequestTemplateFix::test_convene_council_with_skill_message_names_spawn_councilor
tests/unit/test_governor_recursion_guard.py::TestSpawnCouncilorGovernorBlocked::test_spawn_councilor_targeting_governor_hits_lifecycle_guard
tests/unit/test_mapper_e1_stranger_spawn_refusal_pin.py::TestE1RefusesStrangerSpawn::test_rebuilt_mapping_preserves_binding_keys
tests/unit/test_phase4_manager_decomposition.py::TestFacadeDelegationPattern::test_manager_terminate_instance_delegates_to_lifecycle_service
tests/unit/test_spawn_instance_input.py::test_spawn_instance_docstring_mentions_model_tier_and_high
tests/unit/test_spawn_instance_input.py::test_spawn_instance_docstring_mentions_asymmetry
tests/unit/test_spawn_instance_input.py::test_spawn_instance_docstring_covers_snapshot_gate_and_dispatch
```

**Attribution: all 16 are PRE-EXISTING at base `a3c10b9ce` — ZERO branch-attributable failures.** (None is in the gate's blast radius; none is in `daemon/services/sonic_preflight.py`, `daemon/services/instance_lifecycle.py` or `daemon/config.py`.)

---

## 5. The pin facts at the tip

**Command:**

```
grep -n '"llm_model"' agents/sonic-*/meta.json
grep -n 'recursion_limit_multiplier' agents/sonic-developer/meta.json
```

**Actual output:**

```
agents/sonic-coder/meta.json:8:  "llm_model": "coding",
agents/sonic-developer/meta.json:8:  "llm_model": "agentic",
agents/sonic-leader/meta.json:8:  "llm_model": "agentic",
agents/sonic-reviewer/meta.json:8:  "llm_model": "agentic",
agents/sonic-tester/meta.json:8:  "llm_model": "coding",

agents/sonic-developer/meta.json:12:  "recursion_limit_multiplier": 7,
agents/sonic-coder/meta.json:12:  "recursion_limit_multiplier": 7,
```

→ tester=`coding`, coder=`coding`, leader/developer/reviewer=`agentic`; developer multiplier = **7** (300 → 2100). Matches the handoff's census table exactly.

**THE RE-PIN DID NOT SHIP — the tester meta is BYTE-IDENTICAL to base:**

```
$ sha256sum $TIP/agents/sonic-tester/meta.json $BASE/agents/sonic-tester/meta.json
57e0b1e4b4a599696ef4191d848fbaab9eb0351799a8c91572e0aa4f64cdd932  $TIP/agents/sonic-tester/meta.json
57e0b1e4b4a599696ef4191d848fbaab9eb0351799a8c91572e0aa4f64cdd932  $BASE/agents/sonic-tester/meta.json
```

**Full per-agent meta diff base → tip:**

```
--- sonic-leader ---    (identical)
--- sonic-developer --- 7c7  < "version": "1.0.1"   > "version": "1.0.2"
                       11a12 > "recursion_limit_multiplier": 7,
--- sonic-coder ---     (identical)
--- sonic-reviewer ---  (identical)
--- sonic-tester ---    (identical)
```

Only the developer's version string and the M3 multiplier changed. **No agent's `llm_model` changed** — consistent with the handoff's standing-POK note (risk 10).

---

## 6. The hook ORDER in the merged tree

**Command:**

```
grep -n 'run_sonic_preflight\|_build_llm_config(override_model\|session.add(new_instance)' daemon/services/instance_lifecycle.py
```

**Actual output:**

```
82:from .sonic_preflight import run_sonic_preflight
2284:        run_sonic_preflight(
2286:            model=resolved_model,
2294:        llm_config = self._build_llm_config(override_model=resolved_model)
5990:            session.add(new_instance)
```

**Source block (2284–2294):**

```python
        run_sonic_preflight(
            agent_id=resolved_agent_id,
            model=resolved_model,
            metadata=metadata,
            config=self._config,
        )

        # Build LLM config. The caller (this function) has already done the
        # full resolution chain — _build_llm_config is a pure config-builder
        # with no RNG and no resolution logic.
        llm_config = self._build_llm_config(override_model=resolved_model)
```

**PROVEN:** the pre-flight call (`2284`) PRECEDES `_build_llm_config` (`2294`) and precedes EVERY instance-row write (`session.add(new_instance)` at `5990`, inside `_spawn_instance_db_sync`). The gate therefore fires **before any DB mutation and before any instance row exists** — the refusal path cannot leave a half-written instance. This is independently re-proved by the independent pack's leg **P10** (a source-text reorder mutation turns P10 RED).

---

## 7. Release lane (read-only facts, not a gate-verdict)

```
$ git ls-remote --tags origin refs/tags/v0.32.28 refs/tags/v0.32.28^{} refs/tags/v0.32.29 refs/tags/v0.32.30 refs/tags/v0.32.30^{}
c7e5484b3588f067dcf4a058d64f7d501cd93eded7	refs/tags/v0.32.28
4d173f65275e1688ccc420a09e6a3880667ecbcd	refs/tags/v0.32.28^{}
ab798992d20dfb89ceeddf65b68a7e6904174320	refs/tags/v0.32.29
275f330ce0d5c46c150ee0671c06da1e63159a03	refs/tags/v0.32.30
56a1eea3852137b680bba590a55aad4d62425475	refs/tags/v0.32.30^{}
```

`v0.32.30^{}` == `56a1eea38` == the merged tip's parent. `v0.32.28^{}` == `4d173f652` (the tag that carries the re-pin and must never be staged/promoted). `v0.32.29^{}` == `2d3474541` — the dispatch's stated "base", which is itself the release that ALREADY carried the gate (see the blast-radius correction above). **The staged-binary 4-way sha (`dist/` == `releases/v0.32.30/` == manifest == sidecar) was NOT re-verified — the staged payload lives in the live install and the live install was not touched** (release-lane, not the tester's gate).

---

## Summary table

| # | leg / pack | command | result |
|---|---|---|---|
| 1 | commission spine pack | `timeout 900 bash test/packs/sonic_model_preflight_unit_test.sh` | ✅ **PASS** — 20 legs GREEN, 20/20 mutations RED, 0 VACUOUS, exit 0 |
| 2 | tester independent pack | `timeout 900 bash test/packs/sonic_preflight_mutation_proof.sh` | ✅ **PASS** — 17 legs GREEN, 17/17 mutations RED, 0 VACUOUS, exit 0 |
| 3 | defs pack self-test (tip) | `python3 test/packs/sonic_agent_defs_checks.py --self-test` | ✅ `SELF-TEST: PASS` — 91 RED / 26 GREEN / 0 VACUOUS |
| 4 | defs pack self-test (base) | same, base worktree | ✅ `SELF-TEST: PASS` — 64 RED / 22 GREEN / 0 VACUOUS |
| 5 | defs pack static (tip) | `python3 test/packs/sonic_agent_defs_checks.py --static` | ⚠️ **`CHECKS: FAIL` on EXACTLY {A3, A9}** — PRE-EXISTING at base, FAIL lines byte-identical (2199 B, cmp-equal). The pack is **NOT** green |
| 6 | defs pack static (base) | same, base worktree | ⚠️ `CHECKS: FAIL` on exactly {A3, A9} — the attribution anchor |
| 7 | A4 tester enforcement re-proof | plant `agentic` on the tester → static → restore | ✅ `FAIL A4 sonic-tester.llm_model=agentic expected=coding`; restored byte-exactly; back to {A3, A9} |
| 8 | spawn-path regression (tip) | `pytest tests/unit -k "spawn or lifecycle" -q -p no:randomly --timeout=300` | ⚠️ 16 failed / 906 passed / 40 skipped — **identical to base** |
| 9 | spawn-path regression (base) | same, base worktree | ⚠️ 16 failed / 906 passed / 40 skipped — the attribution anchor; `lastfailed` **byte-identical** to tip |
| 10 | pin facts | `grep -n '"llm_model"' agents/sonic-*/meta.json` | ✅ tester=coding, coder=coding, leader/developer/reviewer=agentic; developer multiplier=7 |
| 11 | re-pin not shipped | `sha256sum` tip vs base tester meta | ✅ **byte-identical** (`57e0b1e4…`) — the re-pin did NOT ship |
| 12 | hook order | `grep -n 'run_sonic_preflight\|…'` | ✅ pre-flight `2284` < `_build_llm_config` `2294` < `session.add(new_instance)` `5990` |
| 13 | release tags | `git ls-remote --tags origin …` | ✅ `v0.32.30^{}` == `56a1eea38` == tip parent |

**Failing node ids in this run: NONE.** The only reds are the two PRE-EXISTING base-red static legs (A3, A9) — byte-identically red at base and at tip, neither fixed nor weakened by this commission — and the 16 PRE-EXISTING base-red pytest nodes, likewise byte-identical.

---

## What remains UNTESTED

1. **The daemon-boot path with the gate armed.** No daemon was booted with `sonic_preflight.enabled: true` and no live `spawn_instance` call was driven from a booted daemon. The gate was exercised in-process (both packs) and, per the handoff, twice against the live provider from the merged tree by the integration owner — but the boot→spawn seam is still unproven.
2. **A live spawn REFUSAL.** The REFUSE path is proven against a fake provider and by counter-mutation only; no live refusal was induced (the live members are healthy or degraded, never permission-defective). The refusal message shape (P13) is proven against the real code, not the real provider.
3. **The `config.yaml` member-map override end-to-end.** Only the shipped default map and the ENV-over-YAML scalar precedence were exercised. An operator's custom member map was NOT driven through the YAML path. (Note: `config.yaml` ships NO `member_map` block — the shipped map comes from the `daemon.config` default — so the YAML override path is entirely untested.)
4. **Group membership is operator belief, not authority.** The map cannot be proven current from any public surface; the drift detector names what it cannot place but cannot prove absence. `agentic-mini`/`agentic-turbo` remain on an INFERENCE tier. A member added to the proxy and NOT present in the public catalog is invisible to the detector.
5. **The live HTTP probe path was exercised by the integration owner, not by this lane.** The tester deliberately made NO live provider call (no network, no credential use). The live-probe seam is closed on the handoff's evidence, not on this lane's.
6. **The staged-binary 4-way sha** (`dist/` == `releases/v0.32.30/` == manifest == sidecar) was not re-verified — the live install was not touched.
7. **The whole-repo test suite** was not run — the selection was scoped to the blast radius (`-k "spawn or lifecycle"` plus the two packs plus the defs pack), per the scoped-by-blast-radius doctrine. The commission is a focused gate + config + pins change, so the full suite was not warranted; it is noted as not-run rather than green.
8. **The `agentic` group's INCOMPLETE enumeration flag** is exercised as a warning surface only; no test drives a spawn where the enumeration gap itself changes a verdict (by design it never does — the verdict is per-member).
9. **Runtime behaviour of a WARN-only degraded member** is out of scope for a pre-flight gate (the handoff's risk 2 records the measured runtime kill on instance `775569b9`); nothing here claims a runtime guarantee.

---

## Artifacts landed by this lane

| artifact | path | note |
|---|---|---|
| independent pack (script) | `test/packs/sonic_preflight_mutation_proof.sh` | new, registered |
| independent pack (checker) | `test/packs/sonic_preflight_mutation_proof_checks.py` | new, 17 legs + 17 counter-mutations |
| registry row | `.agents/tester/PACKS.md` | ONE row + block, tagged sonic, at the top (NEWEST-FIRST) |
| this results file | `.agents/tester/RESULTS/sonic-model-pin-preflight-results.md` | — |

**Landing note.** These landed in the **tester worktree** `/home/nea/ensemble-src-wt-sonic-tester-preflight` (detached @ the merged tip `91f99cdbd`), NOT in the canonical checkout `/home/nea/ensemble-src` — that checkout is a stale detached `bf4bfde6e` with dirty files and was explicitly out of bounds for this lane. The pack is worktree-portable (it resolves `daemon` from the CWD and uses the canonical venv, exactly like the commission's own pack), so it runs from any checkout of the merged tip. If the house convention requires the canonical checkout as the house home of sonic tester evidence, the leader may relocate the three artifacts there.

**No code was edited.** The tester never modified `daemon/`, `agents/`, `config.yaml`, `pyproject.toml` or any product file; the only writes are the two new pack scripts, one PACKS.md registry row, and this RESULTS file. The one transient mutation (the A4 tester plant) was restored byte-exactly and verified by sha256.
