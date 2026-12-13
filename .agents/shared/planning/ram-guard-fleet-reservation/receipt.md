# RAM-guard fleet-reservation — landing receipt

**Gated commit:** `b68039b0ef52c4a82131bfe3aaf9196f5041f08f` (tree `683281d074d6a366d39077e3d5219c3db0358f9c`)
**Landing merge:** `a079259be2eeb97167e74b53b9eb2ae1437f7823` — parents `b68039b0e` (the gated commit) + `d9f740f1dc8651ef2a32495604d68ff01c3e4893`
**Exact base sha merged: `d9f740f1dc8651ef2a32495604d68ff01c3e4893`** (named so the release cut staged from it stays traceable)
**Landing tree:** `097756168316115a45cf35e031e7b30379cfec1b` — byte-identical to the merge-tree preview computed before the merge; it differs from the gated tree in exactly the 10 upstream paths, none of which is in the lane's set (intersection 0).
**Lane:** `fix/ram-guard-fleet-reservation` · gate base `56de0a817` · reviewed code tip `fd6bfa120` · evidence commit `f7eb66f38`
**Fingerprints:** post-rework `8973cdf9221538b8a631de75fc19a37fddf1b4ba3778105bd60035ef4a00980a` (14 paths, +1953/−109; per-path blob-identical at the gated tree and the landing) · pre-rework `1d6e5e1ae832cf126f79f43aefa6c71eb49dcb1c62affc7d88b9f8e33030742c` (142000 B / 2513 L, the production delta's authority).

## 1. The gate — FINAL

The gate result file is FINAL: `.agents/tester/RESULTS/2026-12-13-ram-guard-fleet-reservation-3leg-gate.md`, **sha256 `1295100f90e5c9f543e3cefb7f7a80cbd5e852423fd2afc6114d65e8ed6f8480`**, 776 lines, header `FINAL: GREEN`, gated commit `b68039b0e`, tree `683281d0`. Its header and status lines were corrected before shipping (header + interim status table replaced; seven status lines marked superseded; **no measurement, citation or evidence table altered**); `99e29a62…34c9` is **superseded** on two grounds (it predates the header correction and §26). The file deliberately does not carry its own sha — the hash lives in the tester's declaration and in this receipt.

**Verdict (as declared by the landing dispatch): GATE GREEN ACCEPTED — THE LANDING WORD IS YES.**

**Checkpoint count (quoted from the FINAL file, not from the row):** 23 before/after pairs = **46 observations**, every one reading the same tree hash; **24 distinct consecutive checkpoints**; **26 observations** including the post-pass restore check and the final identity pair; **0 divergence**; the restore-trap fired and the tree was already clean; `PACKS.md` untouched. The registry row's phrase *"sha identical at all six checkpoints"* refers to the LANE's grouped run and is **NOT** what this gate verified — this receipt does not repeat "six".

## 2. Before / after

**Before — the five committed readings** (2026-12-12T20:56:15Z → 2026-12-13T01:32:17.682Z; four at n = 20, one at n = 19): floor charge n × 268,435,456 = **5.10–5.37 GB**, inside `fleet_reserved_bytes` **5.12–5.40 GB**, against `fleet_measured_bytes` **15.1–30.9 MB — 99.43–99.70 % paper**. Refusals landed at `fleet_remaining_bytes` = **+170,802,380 / +250,797,260 / +180,389,478 / +230,832,537 / +78,707,916 B** — anywhere in `0 < remaining < 268,435,456`.

**The gate's own live refusals — a separate family, not in the committed datum:** `fleet_remaining` **203,535,974 B** (05:20:55Z) → **156,495,052 B** (06:53:13Z) → **40,978,022 B** (07:09:31.062Z), falling while `fleet_reserved` grew 19 → 20 floors. **The host was healthy throughout: 8,356–8,381 MB available** (the tester's `free -m`). *This is the evidence that the blocker was live during the gate, and it is labelled as its own family so it can never be read as datum.*

**After (Leg B)** — the saving is a function, **n × 201,326,592 B**; n is dynamic and not monotonic (20 → 13 → 19). Each instance is an observation at a named reading with its source: n = 20 → **3.75 GiB** (committed readings 1–4) · n = 19 → **3.5625 GiB** (committed reading 5, 01:32:17.682Z) · n = 13 → **2.4375 GiB** (leader-reported, 23:08Z) · n = 20 → **3.75 GiB** (the gate's 07:09:31.062Z refusal). The addendum records observations from n = 4 to n = 22; the leader cannot place either endpoint's reading, so both are stated as range endpoints, never as instances.

**The band:** Leg B reduces the per-record paper 4× (268,435,456 → 67,108,864 B; Δ 201,326,592 B per unmeasured record); for n floor-charged records the pool's remaining rises by n × 201,326,592 B; **the admission floor — and therefore the refusal band's width — is unchanged: the fix reduces occupancy, not the band.**

**The limit, unchanged: this fix reduces paper, not memory.** Measured bytes across the committed readings are **15.1–30.9 MB** either way, and the kernel's enforcement is untouched.

## 3. A note on the numbers

A NOTE ON THE NUMBERS: the before/after figures in this receipt were checked against the committed datum, and TWO versions of a claim about which refusals survive Leg B were withdrawn before publication — the giter's own (wrong on the count: three of the five readings are in verbatim-payload form and only the two markdown blocks had been parsed) and the leader's counter-claim (wrong on the field: `fleet_remaining_bytes` read as shortfalls). Neither version is in this receipt; the surviving numbers were verified by computation against the committed blob at `f7eb66f38`. The question both withdrawals came from is **SETTLED** by the merged tree's own code: the ADMISSION floor is 268,435,456 B (`budget.py:352`) and the PAPER floor is 67,108,864 B (`budget.py:131`, derived from the admission floor); the refusal charges the admission floor (`budget.py:667-669`, `:725`, `:729`, `:736-740`), and the paper floor is used only where paper is computed (`:756-760`). The fix reduces occupancy, not the refusal band's width. The 2-floor arithmetic (under the fix, 2 × 67,108,864 instead of 2 × 268,435,456 ⇒ that reading's remaining would be 466,279,628 B) is a **PREDICTION** about a fixed daemon — the live daemon was v0.32.62, UNFIXED, and still refused.

## 4. Citations and scope

- **Declaration:** `tests/unit/services/test_engine_diff_audit.py:73` — `EXPECTED_DAEMON_PATHS: frozenset[str] = frozenset({`, literal span 73–238; schema comment 62–72; `BASE_SHA` at `:60`; containment assertion at `:290–305`; HEAD-anchored range `8894f86a..HEAD -- daemon/`.
- **Sanctioning entry:** `:202` — `"daemon/sources/adapters/scheduler.py",  # central-maintenance scheduler adapter re-arm seam c191074b6 (stage-2 drift addendum 2026-11-23)` — the date is quoted from the BLOB.
- **Audit-literal pre-check (the sanity gate, report-only):** neither fence-fix production path (`daemon/services/live_view_interactive_service.py`, `daemon/tools/view_write.py`) is in `EXPECTED_DAEMON_PATHS` — expected to enlarge the already-red audit's message, **not a new red id**.
- **Scope closure:** neither upstream path is in the frozen 41 ⇒ **no re-gate leg is owed**.
- **The tester's transferability sentence, verbatim:** the "frozen 41 measured, 0 unmeasured" property is a property of the gated tree `683281d0…`, and it transfers to the landing tree `f4218d81…` on three grounds: (i) scope closure — neither new path is inside the frozen 41, so no unmeasured file enters the scope; (ii) content identity — every frozen-41 file is byte-identical and the 14-path fingerprint is byte-identical (`8973cdf9…00980a`); (iii) exercised-code identity — the RAM-guard modules the 38 ram-guard-scoped files exercise are byte-identical and the scheduler adapter has no behavioural path into the guard. (The landing tree is now `09775616…`, which carries `f4218d81` plus the later view-write delta; the same three grounds hold and the per-path 14 check was re-run at the landing with 0 mismatches.)
- **Ground (ii) is two independent measurements:** the tester's own, and the git owner's from git objects without touching the scratch.
- **Scope parse rule:** lines 167–207 of `evidence/tier1-scope.txt`; per line, if it is exactly two concatenated copies of a non-empty prefix, keep ONE copy; strip trailing whitespace; drop empty; each remaining line is one path; assert 41, all distinct, all existing. Verified by applying it literally: one line halved (167), 41 distinct, none missing, 38 node-bearing + 3 helpers.

## 5. Registry delta

At the gated tree: `PACKS.md` blob **`e0ee8faed3eda20b6bdf1116bd1d883adb4de4cc`** (6634 lines) vs base **`c6f3754e…`** (6633). **Exactly four rows differ** (verified: numstat 4/3; blocks 6017, 6580, 6585→(6585,6586)): row 6017 `ram_guard_mutation_matrix` (the 23-leg text added — the "23/23 DISCRIMINATING" phrasing is the gate's verified result, not a doc claim); 6580 `ram_guard_scope_real_test` (scope cell extended); 6585 `ram_guard_reservation_unit_test` (the 60-node / 43-base / +17 repair); 6586 `ram_guard_fleet_harness_unit_test` (NEW: 63/63 nodes, rc=0). Blob ids `57b13e94…` and `c37acd82…` circulated earlier are **unreproducible from any commit** and are **withdrawn** (the `bc69cf86` class).

## 6. The burst drain (carried item)

The bulk drain was the daemon's own `_liveness_sweep()` — unbounded per pass, bounded only by the floor-charged records present, emptiness-only decision (`guard.py:2238-2241`) — **not** the boot sweep: `boot_sweep` touches only systemd units (zero retire/release/reset calls, `:865-896`) and the ledger is in-memory and empty at boot (`budget.py:319-326`, which explicitly corrects the old claim). A foreign boot sweep can TRIGGER a burst cross-daemon (≤ 32 units), but the 32 cap bounds the trigger, never the drain. No retirement counter exists (`COUNTER_KEYS` = 22 keys, `guard.py:172-206`), so the cause of any given retirement is unrecoverable — the counter must be added. The burst retired records on an emptiness signal derived from the unit's cgroup-path resolution (`unit_alive`), which does not distinguish a failed unit read from a genuinely vanished unit; no provable-death test was applied on the path that ran, and no retirement-reason record was kept. The individual records' provability is therefore OPEN to the follow-up lane. Five paper-return sites exist; `_retire_vanished_units` (`guard.py:2027`) is the ONLY tri-state-gated retirement site — "only a provable GONE retires" is FALSE tree-wide and TRUE of Leg A only.

## 7. Open items (carried, not hidden)

1. **`tests/test_api.py`'s green nodes** — **carried at the gate; measured at the landing** (see §8): 36/36 green, the 11 reds are the baseline with the same node ids — **no new red id**. The FINAL gate file keeps the item as carried because it is bound to `b68039b0e`; this measurement is taken at `a079259b` and is stated here and in the sanity result — never retro-edited into the verdict.
2. **Registry row 6017 hygiene — OPEN, not fixed:** the "Last run" cell still reads `2026-11-12 @ 2f531319b` while its status describes the 2026-12-12 run, and its "six checkpoints" phrase is not what the gate verified. `PACKS.md` is inside the 14-path fingerprint set; the edit is deliberately not made in this landing.
3. **The scope list's line-167 format defect** — one physical line carries the harness path twice with no separator; the parse rule resolves it; the file is tester-authored evidence and was not edited.
4. **Leg E remains DECLARED, NOT RE-MEASURED**; the red-set claim stays scoped to the frozen 41 + the fence fix's three test files.

## 8. The sanity gate on the landing (a SANITY GATE, NOT A RE-GATE)

It does **not** re-establish "frozen 41 measured, 0 unmeasured, 20 reds"; it does **not** re-run the 41, Leg B's 23 mutants, Leg C's n-legab demo, or Leg A's tip measurement. Its output is a separate dated file: `.agents/tester/RESULTS/2026-12-13-ram-guard-sanity-gate-post-a079259b.md`.

- **T0 (mechanical, 0 admissions):** landing `a079259b`, tree `09775616`, parents `b68039b0e` + `d9f740f1`; enumerated sets — lane 29, fence 8, landing-added 10 — **every pairwise intersection 0** (the spec's literal `8990fffde..<landing>` runs through the lane's merge and necessarily contains the lane's own 29; the merge-aware set `b68039b0e..a079259b` is the composition set); 14-path per-path blob check at the landing vs the gated tree: **0 mismatches**; fingerprint **`8973cdf9…980a`**; audit-literal pre-check: both fence production paths absent (report-only); landing worktree clean.
- **T1 + T2 (ONE admission, one exec, no checkout, no materialisation):** `tests/test_api.py` + the fence fix's 3 test files enumerated from the diff — **185 collected, 11 failed, 174 passed**: all 11 failures are `test_api.py`'s baseline reds (identical node ids, no new red id); `test_api.py` **36/36 green**; the 3 fence test files **138/138 green**. The arithmetic closes: 36 green + 11 red = 47 = `test_api.py`'s node count; 174 − 36 = **138** = the fence fix's three files.

## 9. Post-gate documentation delta

This receipt, the corrected gate result file, and the sanity-gate result file are a **NAMED POST-GATE DOCUMENTATION DELTA on top of gated commit `b68039b0e` (tree `683281d0`)** — **exactly three docs paths**: `.agents/shared/planning/ram-guard-fleet-reservation/receipt.md`, `.agents/tester/RESULTS/2026-12-13-ram-guard-fleet-reservation-3leg-gate.md`, `.agents/tester/RESULTS/2026-12-13-ram-guard-sanity-gate-post-a079259b.md`. **No production path is in it.** The gate validated the production tree; the shipped tree carries this named docs-only delta.

## 10. What this receipt does not contain

The push receipts and the Close-Gate receipts — they happen after this file is written and live in the git owner's report message and the lane's final report.
