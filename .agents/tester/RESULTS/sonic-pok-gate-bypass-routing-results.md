# Sonic Tester Results — pok-gate-bypass-routing

TEST: PASS

## Scope

- **Worktree:** `/home/nea/ensemble-src-wt-pok-gate-bypass-routing`
- **Branch:** `sonic/pok-gate-bypass-routing`
- **Merged tip under test:** `1390984d1968ec14bf550fec3cc9096e761ffbd3` (the HANDOFF-v2 commit; it changes no code — the code tip is `fdfa59b74`)
- **Base:** `c11ab367f`
- **HANDOFF:** `.agents/shared/planning/sonic-team/pok-gate-bypass-routing/HANDOFF.md`
- **Blast radius (from the handoff + the full merged diff `c11ab367f..HEAD`, 7 files):** `daemon/services/pok_gate.py`, `daemon/services/pok_gate_timeout_resolver.py`, `daemon/tools/pok.py`, `tests/unit/services/test_pok_gate_unit.py`, `tests/unit/tools/test_pok_gate_tool_unit.py`, the HANDOFF. Byte-unchanged and verified: `daemon/services/pok_service.py`, every `.sql` / `daemon/migrations/**` file, `daemon/repositories/pok/models.py`, `daemon/services/board_service.py`, `daemon/models/board.py`, the registered pack script.

## Packs run (all on the MERGED tree)

| Pack / command | Result | Counts |
|---|---|---|
| `pytest tests/unit/services/test_pok_gate_unit.py tests/unit/tools/test_pok_gate_tool_unit.py tests/unit/tools/test_pok_tools_unit.py tests/unit/tools/test_pok_census_route_unit.py` | **PASS** | **260 passed, 0 failed** (9.20 s) — per file: gate 129 + gate-tool 71 + tools 41 + census-route 19 |
| `bash test/packs/pok_gate_heuristic_fallback_sonic_test.sh` (registered) | **RESULT: PASS** | **241 passed** (7.29 s) — the pack runs 3 of the 4 files; the census file's **19** nodes are the delta (241 + 19 = 260) |
| `bash test/packs/pok_gate_bypass_placement_sonic_test.sh` (**NEW**, registered by this report) | **RESULT: PASS** | **43/43 checks** — the PLACEMENT harness (see below) |
| `pytest tests/unit -k pok` (seam sweep, merged tree) | 2 failed, **729 passed** | 2 failures identical at base (see attribution) |

## The independent exercise (the lane's own tests are not enough)

`test/packs/pok_gate_bypass_placement_sonic_test.py` — **43 checks, all green**. Scratch in-memory `sqlite://` engine only; the judge seam is forced UNAVAILABLE (`POKGateUnavailable("unparsable")`); the guard is driven through the **real `pok_upsert` TOOL**, and the assertions are on **PLACEMENT**, not on admission.

- **H1 — `durability` under an unavailable judge ⇒ the BOARD, never POK.** POK rows = **0**, board items = **1** (`durability-01-sonic-placement-probe`); envelope `action=routed`, `store=board`, `route=board_or_kv`, `route_fired=true`, `family=durability`, `content_class=episode`, `board_item_id` set, `retained=true`, `unavailable_reason=unparsable`, `gate_id` set. The board body carries the routed provenance stamp (`routed by the POK write gate: family=durability, route=board_or_kv`).
- **H1b — an allow-listed family (`reason`) ⇒ POK.** POK rows = 1, board items = **0**; envelope `store=pok`, `route_fired=false`.
- **H1c — an UNREACHABLE destination ⇒ the PARK receipt.** POK rows = **0**, board items = **0**, a `park:` receipt in the ledger, envelope `store=park`, `destination_available=false`.
- **H2 — a family-less slug ⇒ REFUSED.** `code=pok_gate_bypass_no_family`; POK rows 0, board items 0, **ledger rows 0** (no admission row). The refusal envelope names the route/destination (both `None` — no home is invented) and the rename instruction.
- **H3 — an unmapped family ⇒ REFUSED.** `disk-census-03-missions-not-job-rows`, `artifact-01-digest-three-ways`, `pack-leg-01-leg1-count-flake` (the three families the live ledger shows mis-routed) ⇒ `code=pok_gate_bypass_family_unmapped` each; POK rows 0, board items 0, ledger rows 0 each.
- **H4 — the STORED ledger row alone tells the story.** The routed row's `judge_explanation` is
  `[heuristic-fallback] unavailable_reason=unparsable; model_alias=heuristic; rule_applied=heuristic-fallback; family=durability; route=board_or_kv; route_fired=true; store=board; …`
  and the POK-admission row's is
  `[heuristic-fallback] unavailable_reason=unparsable; … family=reason; route=pok; route_fired=false; store=pok; …`
  ⇒ a reader distinguishes them from the row alone (`store` + `route_fired`), no schema change, no new column. The `[heuristic-fallback]` prefix discriminator still holds.
- **H5 — the judge parser on the real captured shape.** `{"verdict":"ACCEPT","family":null,…}` ⇒ **PARSED**, family `None`; `{"verdict":"REJECT","family":null,…}` ⇒ **REFUSED** (`unparsable`); `{"verdict":"ACCEPT","family":"vibes",…}` ⇒ **REFUSED** (`unparsable`). A null family never borrows the BOUNDARY template: the finalized explanation stays the judge's own text (`'a durable rule'`), family `None`.
- **H8 — the `boundary` family ⇒ REFUSED** with `pok_gate_bypass_route_unsupported`, route `rag`, destination `the knowledge base (RAG)`; nothing written.
- **H9 — the allow-list is DERIVED.** `POK_BYPASS_ADMISSIBLE_FAMILIES == {reason, redundancy, scope}` and equals the set derived from `REFUSAL_FAMILY_CLASSES` × `CONTENT_CLASS_ROUTES`; mutating the route table MOVES the derived set (not frozen).

### Mutation evidence (the pack is load-bearing, not decorative)

Applied to a **scratch copy** of the merged tree (`git archive HEAD` → `/tmp/mut-tree`); the worktree file is never opened for writing.

| Mutation | Result |
|---|---|
| **M1** re-hard-code `family="reason"` (the bug being fixed) | **RED — 17/43**, `RESULT: FAIL` |
| **M2** disable the board landing (the routed fact silently drops) | **RED — 40/43**, `RESULT: FAIL` (H1.c / H1.g / H1.h) |
| **M3** disable the unmapped-family refusal | **RED — 39/43**, `RESULT: FAIL` (H2.a / H3.a-c) |

### Acceptance greps (on the merged tree)

- `grep -rn 'family="reason"' daemon/tools/pok.py daemon/services/pok_gate.py` → **no hits** (the base had it at `daemon/tools/pok.py:406`).
- `git diff --stat c11ab367f..HEAD -- daemon/services/pok_service.py` → **empty** (byte-unchanged).
- `git diff --stat c11ab367f..HEAD -- '*.sql' daemon/migrations` → **empty** (no migration).
- The only `fallback.{0,12}reason` hits in `daemon/tools/pok.py` are the **pre-existing** local `fallback_reason = gate_state.get("unavailable")` (present identically at base `c11ab367f:1909`, moved only by the diff) — it carries the *unavailable* reason, not a default family.

## Two seams REPORTED (pre-existing, NOT new reds — attributed, not counted against the change)

Both were **measured identically at base `c11ab367f`** (the base tree was extracted with `git archive` and the same harness was run against it), and neither is inside the changed files' behaviour:

1. **The D5 no-op echo short-circuit.** A `durability` write whose body **exactly** matches an existing POK row short-circuits BEFORE the gate slot (`daemon/services/pok_service.py:585-588` — byte-unchanged vs base) ⇒ the fact stays in POK and the route never fires (`action=no-op`, `last_verified` refreshed, board items 0). **Base: identical.** This is the one path where a durability fact can still land in POK; the HANDOFF discloses it under *What is UNTESTED → Integration seams the merges created*.
2. **The SHADOW posture.** The GUARD is **enforce-mode only**: under SHADOW (the daemon's build default — the two gate switches default OFF) an unmapped family (`disk-census-03-missions-not-job-rows`) **still lands in POK** (POK rows 1, board items 0). **Base: identical.** The HANDOFF discloses this (*SHADOW stays advisory*). **Operational consequence: until the enforcement switch is flipped, the live mis-route the commission targets is still live** — the fix is the load-bearing half only once the switch is on.

Both are **pre-existing, byte-attributed, and disclosed by the developer** — no NEW red inside the declared blast radius.

## Pre-existing failures (attributed, not caused by this change)

`pytest tests/unit -k pok`:

| Tree | Result |
|---|---|
| base `c11ab367f` (extracted to `/tmp/base-tree`) | **2 failed, 704 passed** |
| merged `1390984d1` | **2 failed, 729 passed** |

Identical failure set on both legs:
- `tests/unit/test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant` (also red in isolation on both legs)
- `tests/unit/tools/test_pok_explicit_scope_unit.py::test_audit_line_names_the_read_tool` (passes in isolation on both legs ⇒ a sweep-ordering artifact, red in the `-k pok` sweep on both legs)

Neither node is in the quarantine ledger (`.agents/tester/QUARANTINE.md`); both are documented in the prior lane's RESULTS (`sonic-pok-gate-heuristic-fallback-results.md`) as red at base — **base-identical, not lane-caused**.

## What this run did NOT cover (honest gaps)

- The **live** judge path: no live gate call (the daemon was never restarted). The parser fix is proven against the captured real shape offline, not against the live provider end-to-end.
- The **8192 → 32768** clamp and the **16384** escalated cap are proven against fakes only — live latency and live answer quality are unmeasured.
- The `daemon/services/pok_gate_timeout_resolver.py` change was exercised only through `test_pok_gate_unit.py`; no live proxy was available.
- No boot / `livez` sweep, no promote, no PG round-trip, no daemon restart.

## Landing state

**Nothing landed beyond the tester's own artifacts.** Written in the worktree only, pathspec-limited:
- `test/packs/pok_gate_bypass_placement_sonic_test.py` (**NEW** — the placement harness)
- `test/packs/pok_gate_bypass_placement_sonic_test.sh` (**NEW** — the pack wrapper)
- `.agents/tester/PACKS.md` — the existing `pok_gate_heuristic_fallback_sonic_test` row **re-stamped** (216 → **241** nodes, tip → `1390984d1`) and **ONE** new row for `pok_gate_bypass_placement_sonic_test`
- `.agents/tester/RESULTS/sonic-pok-gate-bypass-routing-results.md` (**NEW** — this file)

**NOT performed:** push, promote, daemon restart, tag, release cut, stage, any schedule row, any live store write, any code edit. No production file was modified by this run.

## Re-dispatch #1 re-run — the F1 fix merged

Measured on the MERGED tree `671f056f1` (the integration tip carrying the F1 board-authorization fix; base `8fed4bbcb`).

| Leg | Result | Counts |
|---|---|---|
| the 4 no-regression files (`test_pok_gate_unit.py` + `test_pok_gate_tool_unit.py` + `test_pok_tools_unit.py` + `test_pok_census_route_unit.py`) | **PASS** | **267 passed** — gate 129 + gate-tool 75 + tools 41 + census-route 22 |
| `bash test/packs/pok_gate_heuristic_fallback_sonic_test.sh` (registered pack; runs 3 of the 4 files: 129 + 75 + 41) | **RESULT: PASS** | **245 passed** (node count moved 241 → 245 with the F1 fix's four new gate-tool pins) |
| `bash test/packs/pok_gate_bypass_placement_sonic_test.sh` (the placement pack) | **RESULT: PASS** | **56 passed / 0 failed / 56 checks** |

**RED → GREEN evidence (the load-bearing pins).** The 6 authorization pins — `PIN1.a`, `PIN1.c`, `PIN1.d`, `PIN1.e`, `PIN2.d`, `PIN3.b` — were **RED against the pre-fix base** (50 pass / 6 RED) and are **GREEN on the merged tree** (56/56): the board landing now requires the EXPLICIT `board` grant AND board authority, so a `shared_meta_kv`-only agent parks the fact, an authorized agent lands it, and `created_by_instance` carries the instance id — **the F1 bug itself is the mutation that reds them**.

## Result

TEST: PASS
