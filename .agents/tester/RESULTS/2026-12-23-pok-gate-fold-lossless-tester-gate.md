# POK write gate — lossless intentional-supersede fold — TESTER GATE

**Date:** 2026-12-23 (lane opened 2026-12-22 20:38Z)
**Branch:** `fix/pok-gate-fold-lossless` · **base:** `01b791659` (origin/latest)
**Worktree:** `/home/nea/ensemble-src-wt-pok-gate-fold-20261222`
**Commission:** lossless intentional-supersede path for the POK write gate (anomaly `90dd8f71`) — proof contract: a lossy fold REFUSED (RED), a lossless fold stored BYTE-FOR-BYTE (GREEN), the judge's `proposed_body` never persisted unless explicitly accepted.
**Tester role:** TEST leg only — added tests, ran them, proved discrimination. **No product code changed.** No push, no tag, no stage, no promote.

## 0. Scope decision

Full-suite was **not** run. Blast radius: 5 changed files (3 product modules `daemon/services/pok_service.py`, `daemon/tools/pok.py`, `daemon/services/pok_gate.py` + 2 test files), backend-only, **no Tier-2 core seam touched** (`daemon/{graph,manager,api}.py`, `daemon/services/{instance_messaging,task_processor,job_queue_service}.py` — mechanical list in `rules/ensure.md` §Gate Tiers) and no UI surface → **Tier 1** scoped blast-radius leg. Run: the 3 POK modules (reproduction), the POK unit sweep (`tests/unit/**/test_pok*.py`, 28 files), the new `pok_fold_lossless_unit_test` pack, plus 25 mutation cycles. Skipped: the whole-tree suite, e2e, concurrency pack (out of blast radius — reported in §6, not silently skipped).

## 1. Reproduction of the developer's figure — PASS (exact)

| Leg | Module | Result | Verbatim summary |
|---|---|---|---|
| A | `tests/unit/tools/test_pok_gate_tool_unit.py` | PASS | `107 passed in 5.79s` |
| B | `tests/unit/tools/test_slim_docstrings_pok.py` | PASS | `10 passed in 2.75s` |
| C | `tests/unit/services/test_pok_service_unit.py` | PASS | `78 passed in 2.18s` |
| D | all three, one invocation | PASS | `195 passed in 8.81s` |

A+B+C = 107+10+78 = **195**; combined = **195**; developer claim = **195** → exact match, **0 mismatch**. `grep -cE 'SKIPPED|XFAIL|XPASS|DESELECTED'` = **0** in every leg → no skip/xfail hiding inside the 195. Third module identified via `git ls-files 'tests/**/*pok*.py'` (exactly one `tests/unit/services/test_pok_service*.py`) and corroborated by the HEAD commit body: *"test_pok_gate_tool_unit + test_slim_docstrings_pok = 117 passed; + test_pok_service_unit = 195 passed (193 at HEAD + 2 new legs)"*.

Import proof (both layers, every leg): interpreter-level `daemon.__file__` + in-session plugin `[IMPORT-PROOF] daemon=/home/nea/ensemble-src-wt-pok-gate-fold-20261222/daemon/__init__.py` — **no leak**. The shared venv's editable `.pth` points at a DEAD worktree, so `cd $WT` + `PYTHONPATH=$WT` is load-bearing (`cwd` sits at `sys.path[0]`, ahead of `PYTHONPATH`).

## 2. Posture confirmation — fail-loud HOLDS (read-only)

The developer dropped the `hasattr(gate_outcome, "fold_target_body")` guard (pre-change `pok_service.py:775`) in favour of direct attribute access at `pok_service.py:771` (`gate_outcome.fold_target_body = prior.body`).

- The capture is immediately followed by `return gate_outcome` (:772) — **no intervening branch**; every `None` return of `_consult_gate` (:1029/:1043/:1046/:1050/:1102) occurs **before** the capture, and the capture is guarded by `if gate_outcome is not None:` (:764).
- The only non-`None` outcome the gate slot returns is an `AskUpsertOutcome` (constructed at `_consult_gate` :1060 ASK / :1086 MERGE; never an `UpsertOutcome`) → on this path the only non-`None` return is an `AskUpsertOutcome`. ✔
- `AskUpsertOutcome` is a plain `@dataclass` (:354) with `fold_target_body` declared (:383) and no `__getattr__` → a missing field raises `AttributeError` (**fail-loud**) instead of silently skipping the baseline capture (which would disable the `target_changed` guard = fail-open). ✔
- Backstop: the tool layer still refuses fail-closed when the baseline is absent (`daemon/tools/pok.py:3044` → `pok_fold_baseline_missing`, ledger `verdict="REJECT"`, phase `ASK_ANSWERED`).
- **Caveat (reviewer note, not a defect):** `_consult_gate`'s annotation `-> tuple[UpsertOutcome | AskUpsertOutcome | None, Any]` (:1010) and `upsert`'s own `-> UpsertOutcome` (:520) still *permit* a plain `UpsertOutcome` to reach :771 — "only an AskUpsertOutcome ever arrives" holds by construction, not by type contract.

## 3. Bounded regression (Tier 1 scoped) — change-set surface GREEN

- **POK unit sweep** (`tests/unit/**/test_pok*.py`): 28 files · 920 nodes collected == 920 executed · **917 passed, 3 failed, 0 skipped, 0 errors** (61 s, single shard, no xdist).
- The 3 reds are `tests/unit/test_pok_grant_pins.py::test_ari_tail_is_preserved_after_the_grant` · `::test_vocabulary_version_is_eleven` (`assert 13 == 11`) · `::test_artifact_carries_66_categories_with_pok` (`assert 69 == 66`) — **pre-existing, base-identical, NOT lane-caused**: an out-of-tree base leg at `01b791659` (`git archive`) under identical fences produced the **same failing node-id set** (`comm -13` and `comm -23` both EMPTY) and `git log 01b791659..d3bee5eb0 -- tests/unit/test_pok_grant_pins.py` is EMPTY. → **QUARANTINED** (ledger row added to `.agents/tester/QUARANTINE.md`; the owning lanes own the re-pin, not this gate).
- Change-set surface fully green, including the tester modules and the expanded `test_pok_gate_tool_unit.py`.
- PRE==POST sha256 over 7 branch files; porcelain empty before/after; ignored-path count 73 == 73; bounded mtime sweep empty.
- Import proof: path **and** tip-symbol (`intentional_supersede`, `expected_target_body`, `fold_target_body`, `check_fold_lossless`, `fold_normalize`, `body_choice`).
- Web-automation leg: **NOT APPLICABLE** — the diff is `daemon/services` + `daemon/tools` + tests + a pack script; no UI surface in range.

## 4. Mutation receipts — every added leg proven to discriminate

**Round 1 — 9 tester legs (a–f)** + the developer's fold legs measured under the same mutants: **11/11 cycles VALID RED → GREEN after restore**, sha256 PRE==POST on all three product files after every cycle, porcelain empty, no mutation marker left, final baseline 14/14 green.

| Cycle | Mutant (file:line) | Node(s) | RED |
|---|---|---|---|
| M-a | `pok_service.py:734-735` divergence check → `and False` | a · D c1_grown · e1 | 3 failed (no `code`) |
| M-b | `pok_service.py:639-641` carries guard → `if False:` | b (3 params) | 3 failed (2× DID NOT RAISE, 1× wrong code) |
| M-c | `pok_service.py:253` containment → `.split()` | c | 1 failed (prefix carry now refused) |
| M-d | `pok.py:2239` `expected_target_body` → `None` | d · D auto_policy · D l1 | 2 failed; L1 GREEN |
| M-e1 | `pok.py:3126` `expected_target_body` → `None` | e1 · D c1_grown · D c1b | 2 failed; c1b GREEN |
| M-e2 | `pok_service.py:719` losslessness guard → `pass` | e2 · D l1 | 2 failed |
| M-f | `pok.py:2264-2266` re-introduce the old contradictory clause | f · D merge_ask | 2 failed |

**C2 re-verification (leader's literal claim) — resolves to the LEDGER-verdict reading.**
- **Reading 1 (fold-refusal LEDGER verdict) reproduces it byte-for-byte**: `pok.py:3144` (`verdict="REJECT"` → `None`, phase `ASK_ANSWERED`) ⇒ **C1-GROWN RED** (`assert None == 'REJECT'`); `pok.py:2514` (phase `ADMISSION`) ⇒ **L1 RED** (`assert None == 'REJECT'`). Both restored → GREEN.
- **Reading 2 (JUDGE verdict) does NOT reproduce it**: forcing the consulted verdict to `None` at `pok_service.py:1060-1100` leaves L1 + e2 GREEN; forcing `pending.verdict = None` at the answer site leaves C1-GROWN + e1 GREEN. Structural reason: the fold guard runs **outside and before** the gate slot (`pok_service.py:719` losslessness, :732-742 divergence) and the answer-time refusal is driven by the pending's **baseline + carries** (`pok.py:3044`, :3126) — never by a verdict object. **The fold refusal is verdict-INDEPENDENT and fails closed regardless of the verdict.** The two readings are not interchangeable.

**Round 2 — 11 ORIGINAL-SCENARIO legs**: 9/11 discriminate (M-os-0/2/3/4/8/9/11/12/13); M-os-1 stayed GREEN because the clause is still named in the next line of the same message (the leg pins the CODE, not the prose — acceptable); **M-os-5/6/7 (the byte-for-byte legs) stayed GREEN because their fixtures were already normalized** — `normalize_body(body) == body` and `body.lower() == body` made both mutants no-ops, and the service strip at `pok_service.py:652` is **masked** by the TOOL-layer strip at `pok.py:1914` (so the disclosed deviation is produced by the TOOL strip, not the service strip); M-os-10 stayed GREEN because the `body_choice="candidate"` branch (`pok.py:3094-3095`) precedes the branch the recipe mutated. → **Round 3 closed this gap** (§4b): the byte-for-byte legs were re-authored on a provably non-normalized fixture and the corrected mutant re-run.

### 4b. Round 3 — the byte-for-byte legs re-authored to discriminate (commit `7728cea43f`)

Round 2's OS-GREEN legs were **vacuous** against their own mutants (fixtures already normalized; the service strip masked by the tool strip). Round 3 added `tests/unit/tools/test_pok_fold_byte_for_byte_tester.py` — 3 legs on a **provably non-normalized** fixture (mixed case + two internal double spaces; measured `normalize_body(b) != b`, `b.lower() != b`, `" ".join(b.split()) != b`, `sha256(b) != sha256(normalize_body(b))`).

| Cycle | Mutant | Nodes | RED |
|---|---|---|---|
| M-r3-1 | `pok_service.py:652` `body = body.strip()` → `body = body.lower()` | BB-A + BB-C | 2 failed (`assert 'the deploy g…' == 'The Deploy G…'`) · BB-B + OS-GREEN-a GREEN |
| M-r3-2 | `pok_service.py:1251` (unique ctor block) `content_hash(body)` → `content_hash(normalize_body(body))` | BB-A + BB-C | 2 failed (digest mismatch) · measures GREEN |
| M-r3-3 | **BOTH strips in one cycle**: `pok.py:1914` `body=body.strip(),` → `body=body,` **AND** `pok_service.py:652` `body = body.strip()` → `body = body` | BB-B (+ BB-C control) | BB-B RED (trailing spaces now reach storage); **BB-C stayed GREEN** = true control |
| M-r3-4 | `pok.py:3094-3095` candidate branch → `body = pending.proposed_body or pending.body` | N-b target · N-a/N-d/N-e measures | **OS-NEVER-e RED** (stored body became the judge's proposal); **N-b stayed GREEN** |
| M-r3-5 | `pok_service.py:518` `intentional_supersede` → `intentional_supersede_renamed` | BB-A | session ERROR — the tip-symbol proof fails **loud** (by design) |

**Aggregate discrimination verdict: 21 of 23 tester node ids RED→GREEN under a mutant** (round 1: 9/9 · round 2: **9/11** · round 3: 3/3). The two that do NOT discriminate are named, not hidden:
- **OS-NEVER-b** — a *marker* pending carries `proposed_body=None` (`pok.py:2105`), so the corrected mutant collapses to `pending.body` on the fold path: the leg is a legitimate but **redundant restatement** of the behaviour OS-NEVER-e pins independently (OS-NEVER-e REDs under the same mutant). To make N-b itself discriminating it would need a mutant that changes the candidate branch **for a marker pending**.
- **OS-GREEN-a** — its fixture is already lowercase/single-spaced, so it cannot reach the case-folding or hash sites; **the contract it states is now covered by BB-A/BB-C, which RED**. The gap is closed by the round-3 module, not by that leg.

**Byte-for-byte contract, final measured truth:** `stored.body == submitted` **exactly** and `stored.content_sha256 == sha256(submitted)` hold for a body with no leading/trailing whitespace (mixed case and internal double spaces survive verbatim — proven by BB-A/BB-C REDing under case-folding and hash-of-normalized mutants). With trailing whitespace the submitted body is **stripped** before storage and the hash covers the **stripped** string (`hash == sha256(stored)`, `hash != sha256(submitted)`) — BB-B pins both, and REDs only when **both** strips are defeated (the tool strip `pok.py:1914` and the service strip `pok_service.py:652` compensate for each other).

## 5. ensure.md Core gate ledger — PASS (quarantine-aware)

Gate tier **Tier 1** (stated before running): `git diff --name-only 01b791659..HEAD` = 9 paths (3 product modules + 4 test files + 1 pack script + 3 tester modules) — **no file matches the mechanical core-seam list** (`daemon/{graph,manager,api}.py`, `daemon/services/{instance_messaging,task_processor,job_queue_service}.py`) and the gate is **not** promote-blocking → Tier 1 (scoped blast-radius leg: changed pack + bounded POK sweep).

| Req | Requirement (short) | Validation used | Verdict | Evidence |
|---|---|---|---|---|
| C1 (Critical) | No regressions in changed packs | registered pack `pok_fold_lossless_unit_test` + bounded POK sweep (ad-hoc) | **PASS** | pack: `RESULT: PASS`, exit 0, `218 passed in 11.83s` (elapsed 21 s) · sweep: 934 collected → `3 failed, 931 passed in 55.14s` (wall 65 s, 0 errors, 0 skips) · **change-set failures 0 · quarantined 3** |
| C2 (Critical) | Deadlock/concurrency integrity + no sync DB calls on the event loop | **static check on the diff** (pack `concurrency_atomic_unit_test` NOT run) | **PASS-by-out-of-scope** | `git diff -- daemon/ \| grep -nE "to_thread\|asyncio\|def .*_db\|session\.execute\|commit()\|rollback()"` → **no output**; the diff adds only pure functions (`fold_normalize`, `check_fold_lossless`), new kwargs, and dataclass fields — no DB helper, no async conversion |
| C3 (Critical) | `dev.sh` includes `--timeout-graceful-shutdown 10` | static grep | **PASS** | `dev.sh:159` (comment at :156) |
| C4 (Important) | converted async functions awaited (`_get_system_prompt_tokens`, `_compute_context_usage`, `get_queue_stats`) | static check on the diff | **PASS-by-not-applicable** | the same diff grep → **no output**; zero async conversions, zero references to the three symbols |
| C5 (Important) | original deadlock scenario (parent→child→complete) | covered by the concurrency pack | **PASS-by-out-of-scope** | no instance-messaging / task-processor / job-queue surface touched |
| C6 (Nice-to-have) | no dead code from the fix | def-diff + caller counts | **PASS** | ADDED `fold_normalize` (:234, 5 in-tree refs) and `check_fold_lossless` (:239, 1 production caller :719); the REMOVED `hasattr(gate_outcome,"fold_target_body")` guard has **no remaining reference** (the field is DECLARED on `AskUpsertOutcome` :376 and `PendingGate` :2437; readers use plain access or a defensive `getattr(..., None)`) |
| Release Gate | full non-integration suite + 4 E2E cells | — | **OUT OF SCOPE** | 3 POK modules + test files: no core seam, no migration, no release/promote ceremony, not architecture-level |

**Methods**: all in-scope requirement methods are SOUND — pack-mapped, dual-layer timeout, no `-x`, static checks where static checks belong. **No IMPROVEMENT NOTICE required** (no contradiction with the house rules). One optional suggestion for the ensure.md owner: register a **bounded POK sweep pack** so C1's second leg is a named pack instead of an ad-hoc file list.

**Known gap in this ledger (reported, not papered over):** the ensure worker's POST-run import-proof and POST-run porcelain re-check could NOT be executed — the fleet RAM guard refused `bash.exec` (`budget-reservation-saturated`, fleet remaining negative, 7–8 other lanes' holdings) for ~4 attempts. The refusals are **pre-arming** (`containment: none`), so no subprocess was started and nothing was mutated; PRE-run proofs are on record and the worker made no writes. The independent mutation worker had already proven the tree byte-identical after its last cycle (`git diff --quiet HEAD -- daemon/ tests/ test/` exit 0 + the 3 product sha256) at this same HEAD.

## 6. Product findings (REPORTED, NOT FIXED)

- **D1 — a ledger-chain collision is mis-reported as `pok_slug_conflict`** (`daemon/services/pok_service.py:405-431` `_is_slug_unique_violation` + the raise at :1273-1281; unique index `uq_pok_ledger_gate_chain` on `(project_id, gate_id, phase)` — `daemon/repositories/pok/models.py:533-541`). A second fold reusing a `gate_id` aborts the supersede transaction and surfaces as *"a concurrent supersede landed on the same active slug — re-read via pok_query and retry"*. Real cause: `IntegrityError: UNIQUE constraint failed: pok_write_gate_ledger.project_id, pok_write_gate_ledger.gate_id, pok_write_gate_ledger.phase`. The mis-classification is the heuristic `"UNIQUE" in msg and "SLUG" in msg` (:429) — SQLite embeds the INSERT statement, whose column list contains `candidate_slug`/`target_slug` → the substring `SLUG` is present → false positive. Fail-closed (nothing written, no corruption) but **the named cause AND the named cure are wrong, and the retry can never succeed**. Repro in the round-2 report (`/tmp/probe_conflict.py`).
- **D2 — `carries` semantics are the OPPOSITE of the brief's model** (`pok_service.py:239-268`; tool prose: *"each declared carry MUST survive into `body`"*). `carries` declares the **TARGET clauses that must survive**, not "the facts the candidate adds". The guard is therefore **loss-only**: a candidate that GAINS an undeclared fact (a superset) is **not** refused by the fold guard — it asks instead. Pinned in R-c, disclosed in the report; the commission's phrase "lossy **superset** fold" conflates superset with lossy.
- **D3 — the byte-for-byte contract is subject to a strip** (`daemon/services/pok_service.py:652`, pre-existing write-path rule "strip FIRST, then the fence"; the strip actually observed end-to-end on this path is the TOOL-layer `body=body.strip()` at `pok.py:1914`). A submitted body with trailing whitespace is stored **stripped**, so `content_sha256 == sha256(submitted)` holds only for a body with no leading/trailing whitespace. Pinned (BB-B) with both the integrity assert (`hash == sha256(stored)`) and the deviation assert (`hash != sha256(submitted)`).
- **D4 — the NEVER claim's boundary.** On the **fold path** it holds in its strictest form: the marker pending carries no proposal and `body_choice="proposed"` is **refused** (`pok_fold_body_choice_forbidden`, `pok.py:2968`). On an **ordinary unmarked merge ASK** the legacy default (no `body_choice`) still persists the judge's proposal (`pok.py:3098-3099`) — disclosed in the tool prose and pinned in N-e.
- **D5 — a literal `None` verdict does NOT fail closed (pre-existing, base-identical).** The consult site returns `(None, None)` for a `None` judge result and for a verdict object whose token is `None` (`pok_service.py:1042-1046`) → the write proceeds **unjudged**; at the answer site `pending.verdict` is read only for the ledger explanation/confidence, so a pending that lost its verdict still executes on a confirm. Byte-identical at base `01b791659` — **not a fold-branch regression**. The fold-losslessness property is unaffected (it is verdict-independent, §4), but the JUDGE dimension is fail-open. If the C2 finding intends "a `None` verdict must refuse", that is an implementation decision for the developer/leader (two sites).
- **D6 — stale precedence comment** (`pok_service.py:730-731`): the fold precedence chain lists up to `pok_fold_fact_loss` but omits `pok_fold_target_changed`, which the code raises immediately below. Cosmetic.

## 7. Live write-gate events observed during this lane (3 lossy merge proposals — all DECLINED)

| Gate | Target row | Judge's proposal | Call |
|---|---|---|---|
| `142d10b1` | `pytest-01-per-session-basetemp` | replaced "never /tmp" + "volatile basetemp false-reds volatile-path tests" with `$(mktemp -d)` | **declined** — drops 2 facts, installs a contradiction |
| `68be0917` | `verify-baseleg-01-pin-pythonpath` | kept the path proof, dropped "a DEAD/STALE .pth needs a NEW-SYMBOL check" | **declined** — silent fact loss |
| `f234e2d9` | `pok-curation-05-fold-gate-delta-trap` | kept the delta-ASK clause, dropped "or invert facts" + "the answer cannot carry a body" + "a no-loss fold cannot pass when the judge sees a duplicate" | **declined** — drops 3 carried facts |

Each fact was re-upserted under a **distinct** slug (`pytest-scratch-outside-worktree`, `worktree-import-proof-path-and-symbol`, `pok-gate-decline-lossy-merge-proposal`). **This is the commission's exact bug class observed live**: the pre-branch gate ASKS a human to accept a lossy merge, and an unexamined accept silently drops carried constraints.

## 8. Fence notes

- In-memory SQLite only (`sqlite://` + `StaticPool`); no PostgreSQL; no daemon boot; no process killed; port 8088 untouched; nothing touched `ensemble_prod`.
- Per-variable env scrub only (6 names) — the `env -u POSTGRES_*` glob idiom is a silent no-op and was never used.
- `HOME=$(mktemp -d)` FAKE_HOME on every run; `ENSEMBLE_PYTEST_SCRATCH_ROOT=$(mktemp -d)` (the root conftest otherwise writes `<worktree>/.pytest-scratch`); `PYTHONDONTWRITEBYTECODE=1`.
- Pre-existing fence finding (reported, not fixed): `tests/unit/test_pok_gate_embedded_stream_migration.py` mutates the **real tracked** `daemon/services/pok_gate.py` (:824/:859) inside a nested pytest subprocess and restores it in a `finally` (sha256-asserted) — transient, self-restoring, PRE==POST bytes proven.
- The fleet bash/proc surface was intermittently refused for ~4 min (RAM guard, other lanes' holders at 5.2-5.5 GB vs a ~3.3 GB limit); the refusal is pre-arming and no partial execution was possible — one restore was done with the filesystem tool and re-verified byte-exact (`206ad5b5…`).

## 9. Test artifacts added (committed on the branch, no push)

- `tests/unit/tools/test_pok_fold_lossless_tester.py` — 9 legs (a–f) + in-session import proof (commit `d3bee5eb0`).
- `tests/unit/tools/test_pok_fold_original_scenario_tester.py` — 11 legs (OS-RED/GREEN/NEVER) (commit `f9d9f01b`).
- `tests/unit/tools/test_pok_fold_byte_for_byte_tester.py` — round-3 discriminating byte-for-byte legs (commit recorded in §4b).
- `test/packs/pok_fold_lossless_unit_test.sh` — the pack (dual-layer timeout, per-variable scrub, FAKE_HOME, scratch-root carve-out, `RESULT: PASS|FAIL|TIMEOUT`).
- `.agents/tester/QUARANTINE.md` — 1 new row (the 3 pre-existing stale pins, base-attributed).
- `.agents/tester/PACKS.md` — 1 new pack row (registered by this lane).

## 10. Final verdict

```
### Unit tests:        PASS   (pack 218/218 · sweep 931/934 · 3 quarantined pre-existing reds · 0 change-set failures)
### Mutation receipts: PASS   (30 cycles · 21 of 23 tester node ids proven RED→GREEN · the 2 exceptions named & justified)
### ensure.md:         PASS   (Core: Critical 4/4 · Important 2/2 · Nice-to-have 1/1 · Release Gate out of scope)
### Overall status:    READY for the branch — with 2 IMPORTANT findings to triage (D1, D5) and 4 informational (D2, D3, D4, D6)
```

**D1 (🟠 important, REPORTED — not fixed):** a reused `gate_id` on a second fold hits the ledger-chain unique index and is **mis-reported as `pok_slug_conflict`**; fail-closed (nothing written) but the named cause and the named cure are both wrong and the suggested retry can never succeed. This blocks a legitimate second fold in the fold path's own error surface.
**D5 (🟠 important, REPORTED — pre-existing, base-identical):** a literal `None` verdict is **fail-open** — the consult site returns `(None, None)` and the write proceeds unjudged; at the answer site a pending that lost its verdict still executes. The fold-losslessness property is unaffected (it is verdict-independent, §4), but the JUDGE dimension is fail-open. If the C2 review finding intends "a `None` verdict must refuse", the fix belongs to the developer (2 sites: `pok_service.py:1042-1046` + an answer-path `pending.verdict is None` guard).
**D2/D3/D4/D6 (🟢 informational, disclosed + pinned):** `carries` semantics are loss-only (not "facts the candidate adds"); the byte-for-byte contract is strip-sensitive (two compensating strips, tool `pok.py:1914` + service `pok_service.py:652`); the NEVER claim holds on the fold path only (the ordinary merge path keeps the legacy default that persists the judge's proposal); a stale precedence comment omits `pok_fold_target_changed`.

## 11. The commissioned proof contract, clause by clause (legs cited by name + line)

| Clause | Status | Legs (file:line) |
|---|---|---|
| **RED** — a lossy fold is REFUSED with a typed code and nothing is written | PROVEN (mutant-discriminating) | `test_os_red_a_lossy_fold_is_refused_with_pok_fold_fact_loss` (original-scenario module:378) · `test_os_red_b_the_refusal_is_ledgered_as_reject_and_not_executed` (:428) · `test_os_red_c_the_carries_contract_declares_target_clauses` (:462) · round-1 `test_a_rewritten_target_is_refused_with_pok_fold_target_changed` (lossless-tester module:306) · `test_b_carries_refusals_are_pinned` (:365, 3 params) · codes observed: `pok_fold_fact_loss`, `pok_fold_target_changed`, `pok_fold_carries_required`, `pok_fold_carry_not_in_target`; ledger `verdict="REJECT"`, `executed=False`, store untouched (row count + body + digest asserted) |
| **GREEN** — a lossless fold is stored BYTE-FOR-BYTE (`stored == submitted` AND `content_sha256 == sha256(body)`) | PROVEN (mutant-discriminating, incl. the case-fold and hash-of-normalized sites) | `test_bb_a_a_non_normalized_body_is_stored_byte_for_byte` (byte-for-byte module:347) · `test_bb_c_canonical_no_whitespace_case_stays_exact` (:505) · `test_bb_b_trailing_whitespace_is_stripped_with_correct_attribution` (:427 — the deviation case: `hash == sha256(stored)` AND `hash != sha256(submitted)`, RED only when BOTH strips are defeated) · round-2 `test_os_green_a_a_lossless_fold_is_stored_byte_for_byte` (original-scenario module:516) · `test_os_green_b_the_stored_hash_is_sha256_of_the_exact_stored_string` (:553) · `test_os_green_c_only_the_body_and_its_hash_change_on_the_fold` (:618) |
| **NEVER** — the judge's `proposed_body` is never persisted unless `body_choice` explicitly selects it | PROVEN on the fold path (strictest form: `body_choice="proposed"` is REFUSED there) | `test_os_never_a_the_candidate_path_never_persists_the_proposal` (original-scenario module:679) · `test_os_never_b_body_choice_candidate_persists_the_candidate_body` (:711) · `test_os_never_c_body_choice_proposed_is_refused_on_a_marker_gate` (:743 — `pok_fold_body_choice_forbidden`) · `test_os_never_d_the_proposed_body_is_reachable_only_by_an_explicit_choice` (:800 — the exception is real and reachable only by explicit selection; the parameter default is `None`, never `"proposed"`) · `test_os_never_e_the_ordinary_merge_ask_legacy_default_is_disclosed` (:846 — the disclosed legacy default on the ORDINARY path, D4) |

**Two honest caveats on the NEVER clause** (both pinned, neither hidden): on the **fold path** the clause holds in its strictest form (`body_choice="proposed"` is refused outright, and the marker pending carries no proposal at all); on an **ordinary unmarked merge ASK** the legacy default (no `body_choice`) still persists the judge's proposal (`pok.py:3098-3099`, disclosed in the tool prose, pinned by N-e). And `OS-NEVER-b` is a redundant restatement rather than an independent discriminator (the marker pending carries `proposed_body=None`, so the corrected mutant is a no-op there) — the behaviour it names is independently discriminated by `OS-NEVER-e`.

## 12. Commits on the branch (no push, no tag, no stage, no promote)

| Commit | Content |
|---|---|
| `d3bee5eb0` | round-1 legs (a–f) + `test/packs/pok_fold_lossless_unit_test.sh` |
| `f9d9f01b9` | round-2 ORIGINAL-SCENARIO legs (11) + pack registration |
| `7728cea43` | round-3 discriminating byte-for-byte legs (3) + pack registration |
| (this archive commit) | `.agents/tester/RESULTS/2026-12-23-pok-gate-fold-lossless-tester-gate.md` · `.agents/tester/PACKS.md` (pack row) · `.agents/tester/QUARANTINE.md` (3 pre-existing stale pins, base-attributed) |

**Product code: UNTOUCHED by the tester** — `git diff --name-only 01b791659..HEAD` shows the 3 product modules exactly as the developer wrote them; the tester changed only test files, one pack script, and this lane's own tester ledger.
