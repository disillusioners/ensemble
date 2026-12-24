# Satellites roll-repair — cycle 3 (F1 restore + the D/S/F items) — RECEIPT

**Lane:** `feature/satellites-roll-repair` in `/home/nea/ensemble-src-wt-satellites-roll-repair`
**FINAL COMMITTED TREE: `206b5d05a141b0b771b50a0a4a69e59d0a69fbdd`** (working tree clean, `dirty=0`)
**Base:** `b31737328` (cycle 1) → cycle 2 `d2a0e5aff`/`35469a899`/`7ba8078fb`/`d7e13a047` →
cycle 3 `a132c364f`/`71366d2a0`/`ac79a99b2`/`4974bc7e7`/`d1d38abbe`/**`206b5d05a`**. Unpushed — the giter cuts.

## The critical I owned: F1 (my split OVERWROTE a pre-existing file)

`tests/unit/satellites/test_probe.py` ALREADY EXISTED before my split. At `d7e13a047` I wrote
the new listener-probe pins under that path (126/304) and destroyed **24 pre-existing test
functions / 76 items** pinning `is_living_body` (`probe.py:93`) and `probe_liveness`
(`probe.py:300`) — the ensure lane's DEFAULT probe (`ensure.py:313`, wired `:402`), which had
ZERO coverage anywhere.

**Restore (both parts):**
1. The working-tree listener pins moved to the NEW path `tests/unit/satellites/test_probe_listener.py`
   (two subjects must never share a path again).
2. `git checkout 7ba8078fb -- tests/unit/satellites/test_probe.py` → the pre-split original.

**F1 PROOF on the committed tree:**
```
=== F1 RESTORED FILE (test_probe.py) ===   76 passed    24 test functions
```
`is_living_body` + `probe_liveness` re-pinned (the original file's own section headers and
pins, recovered verbatim — not reconstructed). `test_probe_listener.py` = 6 passed.

**The same clobber class, second instance (found and fixed this cycle):** my cycle-2 leg
relocation cut a line range in `test/packs/satellites_promote_handback_test.sh` that swallowed
**case 2's setup** (the `echo inactive` / `run_check` / `assert_contains` lines) — case 2 never
ran and its leftover `assert_journal` compared the PREVIOUS case's journal against
`unit-inactive`. Recovered VERBATIM with `git show 7ba8078fb` (a deleted-lines audit against
that commit confirmed case 2 was the ONLY unintended loss; the rest were the intentionally
relocated R-legs).

## Per-item table

| Item | What landed | Where |
|---|---|---|
| **F1** | the pre-split `test_probe.py` restored (24 fns / 76 items); the listener pins re-homed to `test_probe_listener.py` | `tests/unit/satellites/test_probe.py`, `test_probe_listener.py` |
| **F3/F2** | all eleven files committed in ONE sequence (`a132c364f` + the follow-ups); every receipt number below is against a COMMITTED sha, not a working tree | `a132c364f` … `206b5d05a` |
| **D1** | the cooldown is consulted INSIDE the health-unknown branch (the terminal sets `cycle.cooldown_until` but the ladder's check sat AFTER the branch returned ⇒ a persistently-unknown verdict alarmed every ~5 reads ≈150 s, not every 600 s). Pinned: `test_d1_a_persistently_unknown_health_alarms_once_per_cooldown` — 5 ticks ⇒ alarm #1; ticks 6–24 (t=30…570) ⇒ still ONE alarm; ticks 25–29 (t≥600) ⇒ a FRESH ladder ⇒ alarm #2 | `daemon/satellites/monitor.py`, `tests/unit/satellites/test_monitor.py` |
| **S1** | the Python lock twin: `lock.mkdir(mode=0o700)` (no default-mode window), the chmod re-assertion now fails LOUD (`logger.error` + errno) instead of `pass`, and the same-uid-owner comment mirroring `lib.sh` | `daemon/tools/upgrade_journal.py` |
| **S2** | the pack cases: **R4** `'v0.32.131 '` (trailing space) ⇒ trimmed ⇒ `ok`; **R5** `'v0.32.131-rc1'` (a suffix) ⇒ `release-unknown` (and `assert_absent stale-release` + `assert_absent 'satellite rolled: ok'`) | `test/packs/satellites_promote_handback_test.sh` |
| **S3** | caseP7 is self-contained: it OWNS its port state (an explicit `stop_listeners` before the check and after) and its poll interval (0.2 s) + budget (4 s) ⇒ poll 2 always lands inside the deadline ⇒ the verdict is deterministic | `test/packs/satellites_promote_handback_test.sh` |
| **D3** | the ASYNC twin's mutation leg (`test_mutation_c_async_the_async_listener_probe_is_load_bearing`): the mutant kills the async connect, a live listener must read False against it while the sync twin in the same mutant stays True | `tests/unit/satellites/test_probe_listener.py` |
| **F4** | the dead `_load_mutant` deleted from `test_monitor.py` + the orphaned `importlib.util` / `sys` / `pathlib.Path` imports removed | `tests/unit/satellites/test_monitor.py` |
| **F5** | BOTH skip-stubs dropped (the c2 stub and the (e) stub — the (e) stub's slot now carries the D1 pin; the moved legs live in `test_monitor_mutation.py`). Consequence: **0 skipped** in the unit dir | `tests/unit/satellites/test_monitor.py` |
| **D2** | the `__init__.py` bullet now names the probe surface: the six-shape liveness probe (`is_living_body` / `probe_liveness`, the ensure lane's default) + the MAIN-listener probes + the importable lane gate `satellites_main_up` | `daemon/satellites/__init__.py` |
| **D4** | moot — the stubs are gone (no stub names left to align) | — |
| **S4** | `import hashlib` moved to module level (the function-local `as _hashlib` alias is gone) | `daemon/tools/upgrade_tools.py` |
| **S5** | the release-unresolved verdict names the EFFECTIVE proc root (`proc_root=…`), via a new `_satellite_handback_proc_root` helper that mirrors the TEST-ONLY seam gate (the place that WARNS) without warning itself. Measured in the pack: `proc_root=/tmp/satellites_handback_pack_sVIIWF/proc` | `scripts/upgrade/lib.sh` |

### Two code changes I had to make to deliver S2 (the landed code did not do what its own comment promised)

1. **`lib.sh:15565` — the promoted-version shape.** The landed validation was `case "$promoted" in v[0-9]*)`,
   whose own comment promised that "a suffix … must yield the NAMED UNDETERMINED verdict
   (release-unknown)". A suffixed operator value (`v0.32.131-rc1`) PASSES that glob ⇒ it compared
   unequal ⇒ a **false `FAILED stale-release`** (a false alarm on a healthy satellite). Now a
   POSIX ERE: `^v[0-9]+\.[0-9]+\.[0-9]+$` (a bash glob cannot express multi-digit digits-only
   segments: `v[0-9]*.[0-9]*.[0-9]` demands a ONE-digit patch, so `v0.32.131` never matched ⇒ a
   false `release-unknown` — measured and fixed in `ac79a99b2`). Verified on six shapes:
   `'v0.32.131 '`⇒`v0.32.131`, `v0.32.131`⇒kept, `v0.32.131-rc1`⇒empty, `v0.32`⇒empty,
   `V0.32.131`⇒empty, `v1.2.3`⇒kept.
2. **the mutation pack's caps follow the measurement** (`206b5d05a`): the per-inner-run cap
   defaults to **120 s** (the pack's OWN documented/measured configuration — its header already
   said "MEASURED 2026-12-22 with SATHM_RUN_TIMEOUT=120: 234 s total", while the default was
   60 s) and the Layer-2 total to **420 s** (six inner runs at the measured **43 s** per fast
   run on today's loaded host no longer fit 280 s ⇒ M-E never ran ⇒ `RESULT: TIMEOUT`).
   **The per-leg hang rail is UNCHANGED** (an inner run is still cut at 120 s ⇒ INCONCLUSIVE,
   never RED); only the total allowance grew.

### S3 — the deviation, stated plainly

The triage said "a self-contained **listener** + explicit cleanup". Measured: a listener UP on
the probed port makes caseP7 read **`ok`** (count=1 + livez 200 ⇒ the check completes at poll 1
and never reaches the failing state read) — the case would then pass for the WRONG reason.
CaseP7's premise is a PRIOR observation of `listener-count=0`. The delivered fix is therefore
the INTENT of "self-contained, not reordered": the case owns its port state (an explicit
`stop_listeners` before the check and after), owns its poll interval (0.2 s) and owns its
budget (4 s) ⇒ poll 2 always lands ⇒ deterministic, and the case no longer depends on any
earlier case's listener.

## The executed receipt (committed tree `206b5d05a`, working tree clean)

```
=== UNIT DIR ===                       510 passed in 12.02s
=== F1 RESTORED FILE (test_probe.py) ===  76 passed   (24 test functions)
=== LISTENER PINS (test_probe_listener.py) === 6 passed
=== MUTATION MODULE (test_monitor_mutation.py, plain pytest) === 2 passed
=== SYNTAX + COMPILE ===               SHELL_SYNTAX_ALL_OK / COMPILE_OK
pack=satellites_promote_handback_test.sh           rc=0  RESULT: PASS (97 assertions)
pack=satellites_monitor_pins_test.sh               rc=0  RESULT: PASS
pack=satellites_promote_handback_mutation_test.sh  rc=0  RESULT: PASS  (6 of 6 legs, 302 s)
        MUTATION BASE (control): GREEN   M-A: RED   M-B: RED   M-C: RED   M-D: RED   M-E: RED
```

**Count reconciliation vs the reviewer's targets:** 508 (the F1-restored baseline) + 1 (D3's
async leg) + 1 (D1's pin) = **510 passed**, and **0 skipped** (F5's two stubs are dropped, so
the "508/0" variant is the one that applies) — the target was "508 passed / 2 skipped … 508/0
if the F5 stubs are dropped; +1 with D3".

## Notes for the reviewer / tester

* **The three pytest pins that became shell-text pins** (b1/b2/(f)): they live in the hand-back
  pack as cases S1/S2/S3 — the (f) ceremony-scoped C4 waiver leg is S3 (a `journal_splice.py`
  round-trip with this ceremony's `run_id` accepted and a foreign one refused).
* **The mutation legs that READ the shipped monitor source cannot live in `test_monitor.py`** —
  the monitor-pins pack OVERLAYS that file, so a mutation under the overlay breaks the leg's
  anchor and the pack sees a foreign failure. They live in `test_monitor_mutation.py` (2 passed,
  plain pytest, no overlay/marker/env) ✓.
* **The (c2) leg's own anchor guard caught my D1 edit** (the anchor text no longer existed after
  the cooldown consult was inserted between the cycle lookup and the increment) — the leg's
  `assert anchor in source` fired, exactly as designed; the anchor was re-anchored on the
  post-D1 shape (`71366d2a0`).
* **caseP7's verdict needs TWO polls** (an observation, then an unreadable state read). With the
  shared 2 s budget and a 1 s poll interval, a slow `ss` census read (>1 s on a busy host) pushes
  poll 2 past the deadline ⇒ the verdict becomes poll 1's `listener-count=0`. That is the
  certification-flake mechanism; the case now owns its poll interval and budget.
* **S6 (the (g) sha `cb2c4b12…`)**: NOT verified here — the tester confirms it against a
  recorded arm row at certification.
* **The RAM gate** refused many admissions during this cycle (verbatim in the report): the
  `budget-reservation-saturated` / `budget-exhausted` refusals are a PAPER budget oscillating
  with the sonic lane's runs. `proc.exec` was tried ONCE as a second documented surface and was
  refused by the SAME ledger (it is not a bypass — the proc holders appear in the same budget);
  it was not used again.
