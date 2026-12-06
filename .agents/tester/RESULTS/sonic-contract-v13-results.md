# SONIC TESTER RESULTS — Sonic Contract Revision v1.3 (C1–C5) — INTEGRATION GATE

**Task:** `sonic-contract-v13` · **Role:** sonic tester (integration) · **Date:** 2026-12-05
**Scratch worktree (under test):** `/tmp/sonic-v13-git-DR7Ctl` — `git clone --shared --no-checkout` of the protected stage tree `/home/nea/ensemble-src-wt-stage-v0329`, checked out `--detach v0.32.29`. The stage tree was READ-ONLY throughout; `git status --porcelain` on it is EMPTY before and after (`git_dirty=false` holds).
**Merged tip tested:** `2d3474541e2322979d79e7a2fcfdd41ed3199dee` (tag `v0.32.29`, = `origin/latest`)
**Diff range (the commission's delta):** `4d173f652..2d3474541` — 18 files, +974/−56
**HANDOFF:** `.agents/shared/planning/sonic-team/sonic-contract-v13/HANDOFF.md` (read from the stage tree)
**Re-dispatch:** none (the handoff's own statement; this is the FIRST verification wave)

## VERDICT

```
TEST: PASS
```

No NEW red inside the declared blast radius. The pack exits rc=1 on the tip because of **two
PRE-EXISTING reds (A3 + A9)** that reproduce **byte-identically** at both range bases
(`4d173f652` and `a3c10b9ce`) — attributed, not counted against the commission.

The commission's four new contract assertions (`A24` C1, `A25` C2, `A26` C3, `A27` C5) and the
`A12` reversal (C4) are GREEN; the sensitivity leg proves they are not inert; the positive control
proves the green is real.

---

## C5 RECEIPT

```
re-verify: reviewer=<not-issued — no REVIEW verdict exists against this tip; this wave IS the
            leader's verification wave> tester=f1ad001c-0622-48c5-8321-20261548f198
            tip=2d3474541e2322979d79e7a2fcfdd41ed3199dee
            not-verifiables: <list — see §7 NOT-VERIFIABLES>
```

**Tip sha tested:** `2d3474541e2322979d79e7a2fcfdd41ed3199dee`

---

## 1 — PACKS RUN + PER-PACK RESULTS

| # | Pack / command | rc | Result |
|---|---|---|---|
| 1 | `python3 test/packs/sonic_agent_defs_checks.py --static` | 1 | **24 PASS**, FAIL = `{A3, A9}` — claim reproduced exactly |
| 2 | `python3 test/packs/sonic_agent_defs_checks.py --self-test` | 0 | **SELF-TEST: PASS** — 26 GREEN assertions, **92 RED legs, 0 VACUOUS**, 0 good-fixture failures |
| 3 | `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .` | 0 | **OK — 217 versioned artifact(s) match** `.prompt-artifacts.sha256` |
| 4 | `bash test/packs/sonic_agent_defs_unit_test.sh` (the wrapper) | 1 | `RESULT: FAIL (static)` — **Layer A short-circuits on the pre-existing A3/A9**; Layer B unreachable through the wrapper |
| 4a | Layer B leg 1 — `uv run python test/packs/sonic_agent_defs_checks.py --real` | 0 | **PASS A2-real + PASS A3-real, CHECKS: PASS** (run directly) |
| 4b | Layer B leg 2 — `uv run python -m pytest tests/unit/test_ari_pm_terminology_pins.py -q` | 0 | **23 passed** (run directly) |
| 5 | `bash test/packs/sonic_model_preflight_unit_test.sh` (the OTHER lane's pack — merge seam) | 0 | **RESULT: PASS** — 17/17 legs green, 17/17 counter-mutations RED, **0 VACUOUS** |
| 6 | `bash test/packs/persona_neutrality_pins_unit_test.sh` (another lane's known-red) | 1 | **1 failed, 3 passed** — PRE-EXISTING red, unchanged in kind (see §5) |
| 7 | `bash test/packs/sonic_contract_v13_integration_gate.sh` (NEW — registered by this lane) | 0 | **RESULT: PASS** — the C5 obligations, re-runnable |

### 1.1 — the developer's claims, one by one

| Claim | Verdict |
|---|---|
| `--static` → 24 PASS, FAIL only A3 + A9 | ✅ **REPRODUCED EXACTLY** (24 PASS / FAIL `{A3,A9}`) |
| `--self-test` → SELF-TEST PASS, 92 RED legs, 0 VACUOUS | ✅ **REPRODUCED EXACTLY** (92 RED / 0 VACUOUS) |
| baseline `--check` → rc 0, 217 rows | ✅ **REPRODUCED EXACTLY** (rc 0, 217) |
| 26 assertions; A12 rewritten in place (nothing removed) | ✅ **CONFIRMED** (26 GREEN; the set delta base→tip is exactly `+A24,+A25,+A26,+A27`, ∅ removed) |
| "the pack exits rc=1 on latest until those decisions land" | ✅ **CONFIRMED** (rc=1 at the tip) |
| Layer B was NOT run by the developer | ✅ **NOW RUN** (both legs green — §1 row 4a/4b) |

### 1.2 — the handoff's literal spot-checks

```
grep -c "EXPLORE-RETRY GATE"  agents/sonic-developer/rule.md      → 1
                             agents/sonic-developer/workflow.md  → 1
                             agents/sonic-leader/workflow.md    → 1
grep -c "REVIEW: WITHDRAWN"   agents/sonic-reviewer/rule.md      → 2
                             agents/sonic-reviewer/workflow.md  → 3
                             agents/sonic-leader/rule.md        → 3
                             agents/sonic-leader/workflow.md    → 4
grep -rn "NEVER writes experience|never writes experience" agents/sonic-*/  → EMPTY  ✅
```

---

## 2 — SENSITIVITY PROOF (the C5 bar: a green leg that cannot fail is vacuous)

### 2.1 — assertion-level (the pack's own self-test)

`--self-test` → **92 RED legs, 0 VACUOUS, 0 `VACUOUS-FIXTURE`**. Every counter-mutation drives its
target assertion RED; the good fixture is GREEN on all 26 assertions. The `A12` reversal is pinned
in **BOTH** directions (the grant required AND the never-experience sentences prohibited):

```
RED    A12-drop-grant-rule-md: FAIL A12 KNOWLEDGE-WRITE CONTRACT literal missing in agents/sonic-developer/rule.md
RED    A12-drop-grant-workflow-md: FAIL A12 KNOWLEDGE-WRITE CONTRACT literal missing in agents/sonic-developer/workflow.md
RED    A12-drop-grant-tools-note: FAIL A12 KNOWLEDGE-WRITE CONTRACT literal missing in agents/sonic-developer/tools_note.md
RED    A12-reinstate-never-experience: FAIL A12 reversed never-experience prohibition re-asserted in agents/sonic-developer/rule.md (v1.3 C...
RED    A12-drop-leader-no-duplicate: FAIL A12 LEADER-KNOWLEDGE-WRITE CONTRACT literal missing in agents/sonic-leader/rule.md
```

### 2.2 — TREE-LEVEL (the commission's mandated proof; the mutant that went RED)

`git checkout a3c10b9ce -- <the 8 pre-edit paths>` (leader rule+workflow, developer rule+workflow+
tools_note, reviewer rule+workflow, the spec), then `--static`:

```
FAIL A3  allow/deny drift: sonic-leader allow actual=[... 'room'] expected=[... 'guidelines']   <- PRE-EXISTING (unchanged)
FAIL A8  baseline row stale for agents/sonic-leader/rule.md: 4d0f7060... != actual 58bf0a0e...  <- expected extra
FAIL A9  unexpected agents/ edit: [... 51 non-sonic paths ...]                                   <- PRE-EXISTING (unchanged)
FAIL A12 KNOWLEDGE-WRITE CONTRACT literal missing in agents/sonic-developer/rule.md              <- C4  ✔ RED
FAIL A24 EXPLORE-RETRY GATE literal missing in agents/sonic-developer/rule.md                   <- C1  ✔ RED
FAIL A25 REVIEW VERDICT VOCABULARY (CLOSED) literal missing in agents/sonic-reviewer/rule.md   <- C2  ✔ RED
FAIL A26 MAINTENANCER INVOCATION CONTRACT literal missing in agents/sonic-leader/rule.md         <- C3  ✔ RED
FAIL A27 RE-VERIFY GATE literal missing in agents/sonic-leader/rule.md                         <- C5  ✔ RED
```

**A12, A24, A25, A26 and A27 ALL went RED.** PASS count fell 24 → 18.

The **C2 line quoted** (verbatim from the mutant run):
`FAIL A25 REVIEW VERDICT VOCABULARY (CLOSED) literal missing in agents/sonic-reviewer/rule.md`

**A8 is an honest EXTRA, not a contradiction.** Restoring pre-edit artifacts without regenerating
`.prompt-artifacts.sha256` also invalidates the baseline row. The handoff says A12/A24–A27 "must be
RED" (not "only these"); all five are red, and the sixth is a true positive of the same restoration.

### 2.3 — the GATE's own sensitivity (a pack that cannot fail is not a pass)

The newly registered gate was run against the **pre-v1.3 base tree** as a NEGATIVE CONTROL and it
correctly **exits 1**:

```
FAIL sonic_contract_v13_integration_gate: L1 required-green assertion A24 is NOT green on the tree under test
FAIL sonic_contract_v13_integration_gate: L1 required-green assertion A25 is NOT green on the tree under test
FAIL sonic_contract_v13_integration_gate: L1 required-green assertion A26 is NOT green on the tree under test
FAIL sonic_contract_v13_integration_gate: L1 required-green assertion A27 is NOT green on the tree under test
FAIL sonic_contract_v13_integration_gate: L3 A12 stayed GREEN under the pre-edit artifacts — the harness is INERT
   … (same for A24, A25, A26, A27)
```

---

## 3 — POSITIVE CONTROL

After `git checkout HEAD -- <the same 8 paths>`:

```
git status --porcelain              → EMPTY (tree clean)
--static                            → rc=1, 24 PASS, FAIL = {A3, A9}
diff <L1 output> <restored output>  → BYTE-IDENTICAL to the original tip run
```

The green is real and the harness is deterministic. The same positive control inside the registered
gate (L4) re-asserts the byte-identity and the clean tree on every run.

---

## 4 — PRE-EXISTING REDS: ATTRIBUTION (the FAIL set is UNCHANGED across the commission)

| Tree | pack used | PASS | FAIL set | A3/A9 message bytes |
|---|---|---|---|---|
| `a3c10b9ce` (commission base) | base pack | 20 | `{A3, A9}` | — |
| `4d173f652` (range base) | base pack | 20 | `{A3, A9}` | — |
| `2d3474541` (**tip**) | tip pack | **24** | `{A3, A9}` | — |

`diff` of the FAIL lines: **base == tip, byte-for-byte.** The set delta base→tip is exactly
`+A24 +A25 +A26 +A27` with **∅ removed** (A12 was rewritten in place — same id, reversed semantics).

- **A3** — `sonic-leader/meta.json` carries the `room` allow grant (another lane's) while the pack's
  `FROZEN_TOOLS` does not. `meta.json` is untouched by this commission.
- **A9** — the steady-team fence's base is `3f45cd6dd`, which PREDATES this commission's base; the
  residual is 51 non-sonic agent paths from upstream lanes. This commission's delta touches only
  `agents/sonic-*` + `agents/.prompt-artifacts.sha256`, both of which the fence explicitly allows.

Both reds are **pre-existing by construction** (the commission has zero reach into `meta.json` or
into the fence base), are documented in `.agents/tester/PACKS.md`, and are the reason the pack exits
rc=1 on latest. The wrapper `sonic_agent_defs_unit_test.sh` inherits them at Layer A and therefore
short-circuits before Layer B — **pre-existing, not introduced here** (its own PACKS.md row says so).

---

## 5 — MERGE-SEAM + KNOWN-RISK VERIFICATION

| Item | Claim | Verdict |
|---|---|---|
| Two lanes edited one pack file concurrently (`sonic_agent_defs_checks.py`, 78 lines) — auto-merged | clean merge, combined pack passes | ✅ **CONFIRMED** — the tip pack passes `--static` (24) and `--self-test` (92/0) with the other lane's `A4 v4` / `A5 v2` pins intact (`A4`/`A5` both PASS) |
| The other lane's `sonic_model_preflight_unit_test` pack (NOT run by this lane) | untested by the lane | ✅ **NOW RUN — PASS** (17/17 legs green, 17/17 mutations RED, 0 VACUOUS). It is hermetic (fake provider + httpx tripwire, no network/DB). |
| `persona_neutrality_pins_unit_test` — registered violating list cites `agents/sonic-leader/rule.md:19`; C3 moved it to `:27` | reported, not fixed (not this lane's pack) | ✅ **CONFIRMED** — the lore token (`emperor`) is at **`agents/sonic-leader/rule.md:19`** at `a3c10b9ce` and at **`:27`** at the tip. The pack re-scans, so the RED is unchanged in kind (`1 failed, 3 passed`) but the PACKS.md row's line reference is **STALE**. **Not fixed by this lane — the registration belongs to the persona lane.** |
| Stage receipt / sidecar | `git_head 2d3474541e23`, `git_dirty=false`, 4-way sha | ✅ `manifest.json` (`/home/nea/agents-ensemble/releases/v0.32.29/`): `source_commit = 2d3474541e2322979d79e7a2fcfdd41ed3199dee`, `scripts_pin_commit` = same, `rollback_safe = true`, `contains_contract_phase = true`, `staged_at = 2026-12-05T21:38:59Z`, plus `binary_sha256` / `config_sha256` / `agents_tree_sha256` / `frontend_tree_sha256` / `plugins_tree_sha256` / `scripts_tree_sha256` / `guidelines_tree_sha256` / `tool_usage_artifacts_tree_sha256` / `daemon_slice_tree_sha256`. `git_dirty` is **not a manifest field** — verified directly: the stage tree's `git status --porcelain` is EMPTY. |

### Release evidence (read-only)

```
$ git ls-remote --tags origin 'refs/tags/v0.32.29*'
ab798992d20dfb89ceeddf65b68a7e6904174320   refs/tags/v0.32.29            <- annotated tag OBJECT
2d3474541e2322979d79e7a2fcfdd41ed3199dee   refs/tags/v0.32.29^{}         <- peeled -> the tip tested ✅

$ git ls-remote origin refs/heads/latest
2d3474541e2322979d79e7a2fcfdd41ed3199dee                                      ✅
```

`git cat-file -t ab798992…` → `tag` (annotated, not lightweight) ✅

---

## 6 — WHAT THIS LANE ADDED (pack + registry row)

- **NEW PACK:** `test/packs/sonic_contract_v13_integration_gate.sh` — the C5 obligations as a
  re-runnable, gate-verifiable pack: L1 the v1.3 assertions are green · L2 the self-test has 0
  VACUOUS · L3 the pre-edit artifacts drive A12/A24/A25/A26/A27 RED (tree-level sensitivity) ·
  L4 restore → clean tree + byte-identical run (positive control) · L5 the base FAIL set == the tip
  FAIL set (pre-existing-red attribution). The tree under test is **cloned, never mutated** — so the
  protected stage tree is a legal target. An unreachable base sha is reported **NOT VERIFIABLE and
  exits 1** (never a degraded green).
- **REGISTRY:** exactly ONE row added to `.agents/tester/PACKS.md`, tagged `sonic`
  (`sonic_contract_v13_integration_gate`).
- **LANDING SITE (disclosed):** the stage tree `/home/nea/ensemble-src-wt-stage-v0329` is
  **write-protected** (`git_dirty=false` MUST hold for the ceremony), so the pack, the registry row
  and this RESULTS file land in the canonical checkout `/home/nea/ensemble-src`
  (`test/packs/`, `.agents/tester/PACKS.md`, `.agents/tester/RESULTS/`). The canonical checkout is
  the house landing spot for sonic tester evidence (e.g. `sonic-dec5-closeout-fixes-round2-results.md`
  lives there, untracked). **Consequence:** the new pack CANNOT be inside the frozen v0.32.29 tree,
  so it becomes gate-visible only in trees that carry the canonical checkout's change onward.

---

## 7 — NOT-VERIFIABLES (volunteered, not silent)

1. **Live prompt runtime effect (M1/M2/M3).** C1–C4 are TEXT edits to `rule.md` / `workflow.md` /
   `tools_note.md`. No executable test exercises a live agent CONSUMING the edited prompts; the pack
   pins their LITERALS, not their runtime effect. **The contract's behavioural claims are pinned, not
   demonstrated.**
2. **C2's MALFORMED-verdict handling and C4's knowledge-write grant are prompt-enforced, not
   code-enforced.** A live reviewer that mints an out-of-set token is caught by the leader's
   MALFORMED handling (a prompt rule); `A25`'s closed-set guard reds a minted token only in the
   ARTIFACTS. The pack cannot see a live mint.
3. **The other lane's `sonic_model_preflight` pack: RAN and PASSED**, but its BEHAVIOURAL interaction
   with the v1.3 prompts (does a pre-flight refusal interact with the new verdict vocabulary? does
   the maintenancer contract overlap the pre-flight refusal path?) is **untested** — no pack covers it.
4. **Layer B through the WRAPPER is unproven as a whole.** The wrapper exits at Layer A (pre-existing
   A3/A9), so the two Layer B commands were run DIRECTLY. A future fix of A3/A9 would re-enable the
   wrapper's end-to-end path; that path has never executed green.
5. **The persona-neutrality registration's stale line reference** (`agents/sonic-leader/rule.md:19`
   → now `:27`) is **confirmed stale and NOT fixed** — the registration belongs to the persona lane.
6. **`A3` and `A9` remain unresolved** and the pack will keep exiting rc=1 on latest until those two
   decisions land (the `room` allow re-pin; the A9 fence base). Neither is this lane's to fix.
7. **The a3c10b9ce..4d173f652 upstream range** (the other lane's work + the base merge) is **out of
   scope** per the commission; I verified only that it touched **none** of the 8 mutation paths, so
   the bulk mutation reverts exactly this commission's edits and nothing else.
8. **No live surface was contacted** — no promote, no live install, no DB, no daemon boot, no network.
   The `uv sync --frozen` for the Layer B legs resolved entirely from the local uv cache.
9. **The v0.32.29 stage ceremony itself** (promote/rollback) is the user's and was not exercised.

---

## 8 — COMMANDS + EXACT RESULTS (reproduction)

```bash
# scratch tree (read-only on the protected stage tree)
SCRATCH=$(mktemp -d); git clone --shared --no-checkout \
  /home/nea/ensemble-src-wt-stage-v0329 "$SCRATCH"; \
  git -C "$SCRATCH" checkout --detach v0.32.29

cd "$SCRATCH"
timeout 300 python3 test/packs/sonic_agent_defs_checks.py --static            # rc=1  24 PASS  FAIL{A3,A9}
timeout 300 python3 test/packs/sonic_agent_defs_checks.py --self-test          # rc=0  SELF-TEST: PASS  92 RED  0 VACUOUS
timeout 300 python3 scripts/protection/generate_prompt_artifact_baseline.py \
        --check --tree .                                                     # rc=0  217 artifacts match

# Layer B (the wrapper short-circuits at Layer A — run the two legs directly)
timeout 240 env -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_DB -u POSTGRES_USER \
  -u POSTGRES_PASSWORD -u POSTGRES_URL -u DATABASE_URL \
  uv run python test/packs/sonic_agent_defs_checks.py --real                   # rc=0  A2-real + A3-real PASS
timeout 300 env -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_DB -u POSTGRES_USER \
  -u POSTGRES_PASSWORD -u POSTGRES_URL -u DATABASE_URL \
  uv run python -m pytest tests/unit/test_ari_pm_terminology_pins.py -q        # rc=0  23 passed

# merge seam + known-risk
timeout 1500 bash test/packs/sonic_model_preflight_unit_test.sh                # rc=0  RESULT: PASS (17/17, 0 VACUOUS)
timeout 300  bash test/packs/persona_neutrality_pins_unit_test.sh              # rc=1  1 failed, 3 passed (pre-existing)

# the registered integration gate
timeout 300 bash test/packs/sonic_contract_v13_integration_gate.sh \
  /home/nea/ensemble-src-wt-stage-v0329                                      # rc=0  RESULT: PASS
timeout 300 bash test/packs/sonic_contract_v13_integration_gate.sh \
  /home/nea/ensemble-src-wt-sonic-contract-v13-base                            # rc=1  NEGATIVE CONTROL (inert tree)
```

Per-variable `POSTGRES_*` scrub used throughout (never the glob form `env -u POSTGRES_*`, which is a
silent no-op).
