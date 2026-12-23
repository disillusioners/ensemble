# sonic tester — fix-lane-corrections — INTEGRATION gate on the merged tip

- **Task id**: `fixlane-corrections` (lane `sonic-team/fixlane-corrections`)
- **Verdict**: `TEST: PASS` — every scoped leg green on the merged tree; both corrections proven
  INFORMATIVE (RED@base → PASS@HEAD) and the leak checks clean.
- **Merged tip tested**: `bf88faad8d0af49846f570f7185e71d5effabaa4` ("docs(handoff): author the
  fix-lane-corrections sonic-team HANDOFF-v2"); **base**: `2e45d516bdc88265c8db96a4d95e6b4f8572abf5`
  (v0.32.139)
- **Tree under test**: `/home/nea/ensemble-src-wt-sonic-fixlane-corrections` (detached @ `bf88faad8`,
  `git status --porcelain` clean at start)
- **Base tree** (sensitivity legs): `/home/nea/ensemble-src-wt-sonic-fixlane-base` (detached @
  `2e45d516b`, created with `git worktree add` — a REAL worktree, never `git archive`)
- **Handoff read from**: `.agents/shared/planning/sonic-team/fixlane-corrections/HANDOFF.md`
  (committed at the tip; read via `git show bf88faad8:…`)
- **Live daemon**: NOT touched, NOT booted, NOT restarted, NOT promoted. No `.env` read or written.
  No live DB, no live room, no live notification (the ari-room leg runs on a test SQLite engine).
- **Canonical checkout** `/home/nea/ensemble-src`: UNMODIFIED by this lane (no commits, no pushes,
  no product-code edits, no `.env` writes).

## 1 — the canonical predicate + gate set (expect 58)

```
cd /home/nea/ensemble-src-wt-sonic-fixlane-corrections
ENSEMBLE_SELF_ENV=dev timeout 300 ./scripts/run_tests_scrubbed.sh \
  tests/unit/test_maintenance_no_idle_trigger.py \
  tests/unit/services/test_maintenance_fast_tick.py \
  tests/unit/test_maintenance_idle_starvation.py -q
→ 58 passed in 46.96s          (rc 0)
```
Per-file collection counts: `test_maintenance_no_idle_trigger.py` **7** ·
`test_maintenance_fast_tick.py` **16** · `test_maintenance_idle_starvation.py` **35** = **58**.

## 2 — the delivery file (expect 27)

```
ENSEMBLE_SELF_ENV=dev timeout 300 ./scripts/run_tests_scrubbed.sh \
  tests/unit/services/test_rag_health_delivery.py -q
→ 27 passed in 21.37s          (rc 0)
```
Targeted (`-v`) re-run of the four load-bearing ids — all **PASSED**:

| node id | result |
|---|---|
| `test_ari_room_post_lands_in_the_system_room` | PASSED |
| `test_ari_room_without_a_system_room_degrades` | PASSED |
| `test_the_prod_room_fence_refuses_without_the_allow_flag` (NEW) | PASSED |
| `test_the_notify_kill_switch_gates_the_chat_leg_only` | PASSED |

## 3 — the Phase-0 enumerator gate (expect exit 0 / GREEN)

```
python3 -I tests/unit/services/_enumerate_maintenance_jobs.py <repo-root> \
  --check tests/unit/services/fixtures/maintenance_jobs_baseline.json --expect-added rag_health_probe
→ 10/10 rules GREEN  (i1_a_rows, i1_a_row_count, i1_a_name_set, i1_b_rows, i1_b_row_count,
   i1_registration_files, i1_policy_tables, i1_files_scanned, i1_ctor_defaults, i1_unresolved_clause)
   status: GREEN      GATE_RC=0
```
Live enumeration (`--out`), the `rag_health_probe` row VERBATIM:

```json
{
  "cadence_config_default": "0.016666667",
  "cadence_expr": "interval_s / 3600.0",
  "check_interval_seconds": "60",
  "file": "daemon/manager.py",
  "idle_policy": "un_gated",
  "idle_policy_source": "call-site",
  "line": 5596,
  "max_staleness_hours": "none",
  "name": "rag_health_probe",
  "staleness_source": "ctor-default"
}
```
`idle_policy` reads **`un_gated`** (UNQUOTED) with `idle_policy_source` = **`call-site`**.
The drifted form `'"un_gated"'` is NOT present ⇒ **no census drift**.

## 4 — SENSITIVITY: the green is informative, not vacuous

All RED@base legs ran in the REAL git worktree `/home/nea/ensemble-src-wt-sonic-fixlane-base`
(`git worktree add --detach … 2e45d516b`) — never `git archive`.

### 4a — correction 1 (`daemon/manager.py`)

| leg | command | observed |
|---|---|---|
| RED@base | `run_tests_scrubbed.sh tests/unit/test_maintenance_no_idle_trigger.py -q` | **1 failed, 6 passed** — offence `daemon/manager.py:5603 Name IdlePolicy` |
| OVERLAY | HEAD `daemon/manager.py` copied onto the base tree (diff = the 2 aliased lines only) | **7 passed** |
| RESTORE | base file restored, sha256 `5b457d239a9b82f4e1d9e068805c19c31d440113ce4cfe255251b9cc2de6de09` re-verified | **1 failed, 6 passed** again |

### 4b — correction 2 (the delivery test file)

| leg | command | observed |
|---|---|---|
| RED@base | BASE daemon + BASE test file | **3 failed, 23 passed** — `test_ari_room_post_lands_in_the_system_room`, `test_ari_room_without_a_system_room_degrades`, `test_the_notify_kill_switch_gates_the_chat_leg_only`, each carrying `refused: resolving to the production system ari room requires RAG_HEALTH_ALLOW_PROD_ROOM=1 (or capture mode)` |
| OVERLAY | HEAD test file only (`daemon/` stays at BASE, sha256 `5b457d23…` re-verified) | **27 passed** ⇒ the fix is TEST-ONLY and the armed path really posts |
| RESTORE | base test file restored, sha256 `42b7ff4a18d874725785cb28207401bdf9eb78e017ccef1dbf818fe425ae10a6` re-verified | the three named ids **FAIL again** (3 failed, 23 passed) |

### 4c — POSITIVE CONTROL (the fence is real; the armed path is real)

* Refused path (new pin, flag unset): `delivered is False`, the detail **byte-identical** to
  `"refused: resolving to the production system ari room requires RAG_HEALTH_ALLOW_PROD_ROOM=1
  (or capture mode)"`, and **ZERO** room messages written (`len(rows) == 0`).
* Armed path (`RAG_HEALTH_ALLOW_PROD_ROOM=1`): **exactly ONE** room message —
  `rows[0].text == MESSAGE`, `rows[0].author_name == delivery.ROOM_AUTHOR_NAME` (`"rag-health-probe"`),
  `rows[0].author_instance_id == delivery.ROOM_AUTHOR_INSTANCE_ID`
  (`"00000000-0000-0000-0000-r4gh34lthpr0b"`), `rows[0].kind == "message"`, `len(rows) == 1`.
* **NON-VACUITY of the new pin** (mutation, in the scratch BASE tree only): disabling the fence's
  refusal (`if False and not _truthy(…)`) with the HEAD test file in place ⇒
  `test_the_prod_room_fence_refuses_without_the_allow_flag` goes **RED** (1 failed, 26 passed;
  `assert True is False`, `detail='posted to the system ari room (seq 1)'`) while the three armed ids
  stay green ⇒ the pin BITES. The fence file was then restored byte-exactly
  (sha256 `f91292a97460b25294ca1e0f33e598f910839a7563324fa80b42c55f6e793c11`) and the base tree
  re-ran to its RED state.

## 5 — NO-OP / LEAK CHECKS

| check | expected | observed |
|---|---|---|
| `git diff --name-only 2e45d516b..bf88faad8` | exactly 3 files | **3**: `.agents/shared/planning/sonic-team/fixlane-corrections/HANDOFF.md`, `daemon/manager.py`, `tests/unit/services/test_rag_health_delivery.py` |
| LEAVE-ALONE suites (`tests/unit/test_worktree_retire.py`, `tests/test_chart_tools_reuse_integration.py`) | untouched | untouched — absent from the diff; `tests/test_chart_tools_reuse_integration.py` was additionally RUN at the tip: **11 passed** (12.18s) |
| `git diff 2e45d516b..bf88faad8 -- daemon/services/rag_health_delivery.py` | EMPTY | **EMPTY** (fence file byte-identical: blob `321cce6048d7b90814e37e320567e73480b97b7e` at base AND tip) |
| baseline fixture sha256 | `d6ddb35615608949b4eb639f4a209b157cd1d7a31210291c586a191e42aacc1e` | **matches** |
| `git ls-remote origin refs/heads/latest` | `bf88faad8d0af49846f570f7185e71d5effabaa4` | **`bf88faad8d0af49846f570f7185e71d5effabaa4`** |
| `git ls-remote --tags origin \| grep bf88faad8` | EMPTY | **EMPTY** (759 tags, none at the tip ⇒ no release cut) |

## 6 — regression on the touched production file

```
ENSEMBLE_SELF_ENV=dev timeout 300 ./scripts/run_tests_scrubbed.sh \
  tests/unit/services/test_maintenance_fast_tick.py tests/unit/services/test_rag_health_job.py -q
→ 47 passed in 42.89s          (rc 0)     (16 + 31)
```
**Effective policy at RUNTIME** (not merely the AST predicate): driving the real
`MaintenanceService.register()` with the call-site value from the merged `daemon/manager.py`:

```
alias resolves to class: True
IdlePolicy.UN_GATED literal: 'un_gated'
_IdlePolicy.UN_GATED (the call-site value): 'un_gated'
register() returned: True
registered job.idle_policy: 'un_gated'
runtime gate (job.idle_policy == IdlePolicy.IDLE_GATED): False
EFFECTIVE POLICY = un_gated: True
CONTROL default-policy job.idle_policy: 'idle_gated' -> gated: True
```
⇒ the registered job is **NOT idle-gated** (no starvation), and the CONTROL leg proves the explicit
value is what carries the policy (the same job name without it defaults to `idle_gated`).

## 7 — the registered RAG pack: the BASE→TIP progression (house evidence)

`test/packs/rag_health_probe_reverify.sh` (registered 2026-12-21) is a registered gate whose phase 1
runs `tests/unit/services/test_rag_health_delivery.py` — the file this lane changed. Its BASE→TIP
progression, measured leg by leg:

| leg | at BASE `2e45d516b` | at the merged tip `bf88faad8` |
|---|---|---|
| phase 0 · import guard | OK (`/home/nea/ensemble-src-wt-sonic-fixlane-base`) | OK (`/home/nea/ensemble-src-wt-sonic-fixlane-corrections`) |
| phase 1 · the unit suites | **FAIL — 3 failed, 236 passed** — `test_ari_room_post_lands_in_the_system_room`, `test_ari_room_without_a_system_room_degrades`, `test_the_notify_kill_switch_gates_the_chat_leg_only` (the fence refusal: `refused: resolving to the production system ari room requires RAG_HEALTH_ALLOW_PROD_ROOM=1 (or capture mode)`) | **PASS — 240 passed** |
| phase 2 · capture-only delivery safety | not reached (phase 1 aborted the pack) | **asserted OK** |
| phase 3 · the 7-leg live-host harness | not reached | **FAIL — rc=2**, `rag_health_probe_proof.py: error: the following arguments are required: --env-file` |
| phase 4 · `mutation-proof.json` | not reached | not reached |

**This lane moves that registered pack FORWARD**: it dies one phase EARLIER at base (phase 1, on the
very three ari-room ids this lane fixes) and reaches phase 3 at the tip. The phase-3 `--env-file`
defect is therefore **the next thing in front of that pack**, and it is **NOT this change's to fix**:

* it is **PRE-EXISTING and base-identical** — the pack script and the harness are byte-identical
  base↔tip (harness sha256 `3e2db5ed64dbf54af0162aabf98c60ed8990de9fcb91ad0bdc4cb6d0dd577962`), and
  the SAME invocation at BASE fails identically (rc=2, same argparse message);
* the merged diff touches **nothing** under `test/packs/`, `tests/manual/` or `scripts/maintenance/`;
* its remediation needs an **env file for the harness** — and this lane is **forbidden to write any
  `.env`** (and forbidden to boot a daemon). A remediation lane must either pass a fixture env file
  to the harness or re-specify the pack's phase-3 invocation; it is an operator/lane act, not a
  side-effect of this merge.

Consequence recorded for the front door: until that is landed, the pack's phase 3/4 legs (the 7-leg
live-host harness, `https://rag.mtri.app`, the machine-readable `mutation-proof.json`) remain
unreachable, so that gate's own historical evidence (235+ nodes / 7 legs / 97 checks /
`proof_complete=true`) can no longer be reproduced by the registered pack.
Anomaly raised to the nest: `1765d465`.

### 7b — for the record: the load-dependent LEAVE-ALONE id was GREEN in this run

`tests/test_chart_tools_reuse_integration.py` → **11 passed** (12.18s) at the merged tip. The
handoff lists its load-dependent id `test_third_call_revives_revived_charter_unchanged` as a load
artefact, not a regression; in this run the whole file was green. Consistent with that finding —
recorded as an observation, no action taken (the file is untouched by the merge).

## 8 — forward-looking risk (NOT a red in this change)

The alias satisfies the canonical predicate by LETTER, not by intent: the AST walker matches
`Name.id ∈ {JOB_IDLE_POLICIES, IdlePolicy, _is_idle}` and `Attribute.attr ∈ {…}`, and the aliased
name `_IdlePolicy` is in neither set. Synthetic probe on the walker's own function:
`_IdlePolicy.UN_GATED` → 0 offenses, `_IdlePolicy.IDLE_GATED` → **0 offenses**. A future edit that
flipped the registered policy to `IDLE_GATED` under the alias would NOT trip the predicate — the
runtime value would have to catch it. (The handoff flags the same tension; the brief authorised the
alias.) The EFFECTIVE policy is proven un-gated today, so this is a forward blind spot, not a defect
in the merged change.

## 9 — NOT VERIFIED (named not-verifiables)

1. **No running daemon**: the `manager.py` alias is proven by static means + a runtime VALUE proof
   (register() read-back), NOT on a booted daemon; no boot/restart/promote was performed.
2. **No live production ari-room post**: the armed path is exercised against a test SQLite engine
   with a seeded room only.
3. **No production arming** of `RAG_HEALTH_ALLOW_PROD_ROOM=1` (the Emperor's operator act) — the
   fence stays UNARMED in production, exactly as before the merge.
4. **The `ari-seat` leg** is unchanged and is not exercised by the new refusal pin.
5. **No full-repository regression sweep** — only the 6 scoped suites (58 + 27 + 47 + 11 nodes).
6. **The registered RAG pack's phase 3/4** (the 7-leg live-host harness, the live good host
   `https://rag.mtri.app`, the `mutation-proof.json`) — NOT reached: the committed pack omits the
   harness's required `--env-file` (pre-existing, base-identical), and this lane writes no `.env`.
7. **`tests/unit/test_worktree_retire.py`** (8 ids) was NOT run: it is a LEAVE-ALONE suite by
   design (the handoff records a load-dependent `/dev/shm` positive-control artefact) and its
   subject is a worktree-RETIRE tool with delete capability; it imports neither `daemon.manager` nor
   the maintenance/rag surface, so the merged diff cannot reach it. Its ids were NOT adjudicated.

## 10 — artifacts created by this lane (disclosure) and their disposition

| artifact | path | note |
|---|---|---|
| pack script (NEW) | `test/packs/sonic_fixlane_corrections_gate.sh` | the reusable gate for this lane's shape; RUN end-to-end green before registration |
| registry row (ONE line block) | `.agents/tester/PACKS.md` (appended) | tagged `sonic`; the row references the COMMITTED script path (`test/packs/sonic_fixlane_corrections_gate.sh`), not a scratch location |
| results (this file) | `.agents/tester/RESULTS/sonic-fixlane-corrections-results.md` | the evidence file |

**Disposition:** the three artifacts are COMMITTED TOGETHER on the tester branch
**`sonic/fixlane-corrections-gate`** (the pack script and its registry row in the SAME commit — the
house rule that makes a registered pack gate-verifiable), and that branch is **PUSHED to origin as a
BRANCH push only**. **No** `latest` push, **no** tag, **no** stage, **no** promote — the verified
surface `bf88faad8` is unchanged, and landing these artifacts on `origin/latest` is a FRONT-DOOR
decision (it would change the verified surface).

**Trees retired through the Close Gate** (`git worktree remove` with NO `--force`; `git branch -d`,
never `-D`): `/home/nea/ensemble-src-wt-sonic-fixlane-corrections` (the merged tree, after the
commit) and `/home/nea/ensemble-src-wt-sonic-fixlane-base` (the sensitivity base tree — every
overlay restored byte-exactly, sha256-verified, `git status --porcelain` EMPTY before removal).

## 11 — ADDENDUM (2026-12-23, branch `sonic/fixlane-pin-a`): the P3b counter-mutation sub-leg

The forward blind spot in §8 is now CLOSED by a pack sub-leg (phase 3b, added to
`test/packs/sonic_fixlane_corrections_gate.sh`; P3's existing assertion is KEPT INTACT). In a
detached scratch worktree at `TIP_SHA` (`bf88faad8`), with the `IdlePolicy as _IdlePolicy` import
line UNTOUCHED, the ONLY change is `idle_policy=_IdlePolicy.UN_GATED` →
`idle_policy=_IdlePolicy.IDLE_GATED` (`daemon/manager.py:5603`):

| receipt | command | observed |
|---|---|---|
| A (the blind spot, proven) | `run_tests_scrubbed.sh tests/unit/test_maintenance_no_idle_trigger.py -q` | **7 passed, 0 failed** — the canonical walker matches only the identifier `IdlePolicy`, so the flip is INVISIBLE to it |
| B (the row catches it) | `python3 -I tests/unit/services/_enumerate_maintenance_jobs.py <mutwt> --out …` + the SAME P3 row assertion | **RED** — `mutated rag_health_probe idle_policy: 'idle_gated' source: call-site` (`AssertionError: idle_policy drifted: 'idle_gated'`) |
| RESTORE | `git show $TIP_SHA:daemon/manager.py > …` | sha256 back to `4d129a4c36b642e7f6482cc0d8641feee044ae1eec76fbd40020ce19b3e04316` (== BEFORE); row assertion **GREEN again** (`'un_gated'`, `call-site`); mutation worktree `git status --porcelain` EMPTY |

Fixture digest `sha256(tests/unit/services/fixtures/maintenance_jobs_baseline.json)`:
`d6ddb35615608949b4eb639f4a209b157cd1d7a31210291c586a191e42aacc1e` BEFORE == AFTER == the pinned value,
on both the defaults run and the `TIP_SHA=64b91eb5e` run. `daemon/manager.py` is NEVER committed
(scratch mutation only, byte-exact restore).

Both knob readings (pack re-run on `sonic/fixlane-pin-a` @ base `64b91eb5e`):

* **defaults** (`BASE_SHA=2e45d516b`, `TIP_SHA=bf88faad8`): **RESULT: PASS** (phases 0–7 green,
  incl. 3b) — P1 58 · P2 27 · P3 GREEN · P3b A GREEN / B RED / restore GREEN ·
  P4 `un_gated` (control `idle_gated`) · P5 1F/6P → 7P → 1F/6P · P6 3F/23P → 27P → 3F/23P · P7 green.
* **`TIP_SHA=64b91eb5e`** (the landing tip): phases 0–6 all green, then
  **`RESULT: FAIL (phase 7: the merged diff names 6 files (expected <= 3))`** /
  `PACK_EXIT=1` — EXPECTED: the range `2e45d516b..64b91eb5e` names 6 files because it includes
  other lanes' work (`.agents/shared/planning/sonic-team/{fixlane-corrections,suite-hardening-retire-chart}/HANDOFF.md`,
  `daemon/manager.py`, `tests/test_chart_tools_reuse_integration.py`,
  `tests/unit/services/test_rag_health_delivery.py`, `tests/unit/test_worktree_retire.py`). P7 is a
  correction-range leak check, NOT a pack defect; the pack was NOT changed to green this knob.
